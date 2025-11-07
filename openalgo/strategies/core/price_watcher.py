"""
Price Watcher
-------------
Connects to OpenAlgo WebSocket feed, subscribes to active instruments, and
triggers exit orders when target/stoploss thresholds are reached. It updates
the signal_store state and unsubscribes completed signals.
"""

import threading
import time
import logging
from typing import Dict, List

from openalgo import api as openalgo_api  # type: ignore

from . import signal_store

# Logger setup for clear, line-by-line logs
logger = logging.getLogger("price_watcher")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    _handler.setFormatter(_formatter)
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)


class PriceWatcher:
    def __init__(self, api_key: str, host: str, ws_url: str | None = None):
        self.api_key = api_key
        self.host = host
        self.ws_url = ws_url
        self.client = openalgo_api(api_key=api_key, host=host)
        # FeedAPI is part of the same openalgo api client class
        self.feed = openalgo_api(api_key=api_key, host=host, ws_url=ws_url)
        self._lock = threading.Lock()
        self._running = False
        self._thread = None
        self._subscribed = {}  # key: "EXCH:SYMBOL" -> True

    def start(self):
        with self._lock:
            if self._running:
                return
            self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self):
        with self._lock:
            self._running = False
        try:
            self.feed.disconnect()
        except Exception:
            pass

    def _ensure_connected(self) -> bool:
        try:
            result = self.feed.connect()
            return result
        except Exception as e:
            logger.warning(f"⚠️ PriceWatcher connection attempt failed: {e}")
            return False

    def _refresh_subscriptions(self):
        instruments = signal_store.list_active_instruments()
        # build desired set
        desired = {f"{i['exchange']}:{i['symbol']}" for i in instruments}

        # Subscribe to new
        to_add = [
            {"exchange": i.split(":")[0], "symbol": i.split(":")[1]}
            for i in desired if i not in self._subscribed
        ]
        if to_add:
            self.feed.subscribe_ltp(to_add, on_data_received=self._on_ltp_update)
            for i in to_add:
                self._subscribed[f"{i['exchange']}:{i['symbol']}"] = True

        # Unsubscribe removed
        to_remove = [
            {"exchange": k.split(":")[0], "symbol": k.split(":")[1]}
            for k in list(self._subscribed.keys()) if k not in desired
        ]
        if to_remove:
            self.feed.unsubscribe_ltp(to_remove)
            for i in to_remove:
                self._subscribed.pop(f"{i['exchange']}:{i['symbol']}", None)

    def _run_loop(self):
        # Try to connect - don't abort if it returns False; it can be async
        try:
            self._ensure_connected()
        except Exception as e:
            logger.warning(f"⚠️ PriceWatcher connection error: {e}")

        # initial subscription
        self._refresh_subscriptions()
        # periodic refresh
        while self._running:
            try:
                self._refresh_subscriptions()
            except Exception as e:
                logger.warning("⚠️ PriceWatcher refresh error: %s", e)
            time.sleep(2)

    def _on_ltp_update(self, msg: Dict):
        try:
            if msg.get("type") != "market_data":
                return
            data = msg.get("data", {})
            ltp = float(data.get("ltp") or 0)
            symbol = msg.get("symbol")
            exchange = msg.get("exchange")
            if not symbol or not exchange:
                return

            # Evaluate all active signals for this instrument
            for sig in signal_store.get_active_signals():
                if sig.get("symbol") != symbol or sig.get("exchange") != exchange:
                    continue
                
                # PHASE 1: Entry monitoring (if not yet entered)
                if sig.get("entry_confirmed") == "watching":
                    self._handle_entry_monitoring(sig, ltp, symbol, exchange)
                    continue  # Don't check exits until entry confirmed
                
                # PHASE 2: Exit monitoring (only after entry confirmed)
                if sig.get("entry_confirmed") == "true":
                    self._handle_exit_monitoring(sig, ltp, symbol, exchange)
                    continue  # Already monitoring exits
                
                # Skip if entry not yet confirmed (legacy flow with entry_verifier)
                # This handles old signals that may still have entry_confirmed="false"
                
        except Exception as e:
            logger.warning("⚠️ PriceWatcher callback error: %s", e)

    def _handle_entry_monitoring(self, sig: Dict, ltp: float, symbol: str, exchange: str):
        """
        Monitor LTP for entry conditions and place MARKET order when condition met.
        
        Entry logic:
        - If entry_min and entry_max are specified: Only enter when LTP is within [entry_min, entry_max] (inclusive)
        - If no range specified (CMP/current market price): Enter immediately at current LTP
        """
        try:
            side = (sig.get("side") or sig.get("action") or "BUY").upper()
            entry_min_str = sig.get("entry_min", "")
            entry_max_str = sig.get("entry_max", "")

            # Check if both entry_min and entry_max are provided and valid
            has_valid_range = False
            entry_min: float | None = None
            entry_max: float | None = None
            
            try:
                if entry_min_str and entry_min_str != "":
                    entry_min = float(entry_min_str)
                if entry_max_str and entry_max_str != "":
                    entry_max = float(entry_max_str)
                    
                if entry_min is not None and entry_max is not None:
                    has_valid_range = True
            except (ValueError, TypeError):
                pass
            
            # If no valid range specified, place order immediately at CMP (current market price)
            if not has_valid_range:
                logger.info(f"📍 Entry at CMP (Current Market Price) - placing MARKET order immediately at LTP {ltp}")
                self._place_entry_order(sig, ltp, symbol, exchange, side)
                return

            # Entry range specified - only enter if LTP is within [entry_min, entry_max] (inclusive)
            # Type narrowing: we know both are not None because has_valid_range is True
            assert entry_min is not None and entry_max is not None
            if entry_min <= ltp <= entry_max:
                logger.info(f"✅ Entry condition met: LTP {ltp} is within entry range [{entry_min}, {entry_max}]")
                self._place_entry_order(sig, ltp, symbol, exchange, side)
            else:
                # Log waiting status (only occasionally to avoid spam)
                if not hasattr(self, '_entry_wait_logged'):
                    self._entry_wait_logged = {}
                sig_id = sig.get('id', 'unknown')
                if sig_id not in self._entry_wait_logged:
                    logger.info(f"⏳ Waiting for LTP to be within entry range [{entry_min}, {entry_max}] for {symbol}. Current LTP: {ltp}")
                    self._entry_wait_logged[sig_id] = True
        except Exception as e:
            logger.error(f"❌ Entry monitoring error for {exchange}:{symbol}: {e}")

    def _place_entry_order(self, sig: Dict, ltp: float, symbol: str, exchange: str, side: str):
        """Place MARKET entry order and update signal state"""
        try:
            qty = int(sig.get("quantity") or 0)
            product = sig.get("product", "NRML")
            
            logger.info("=" * 80)
            logger.info(f"📤 PLACING ENTRY ORDER")
            logger.info(f"   Symbol: {exchange}:{symbol}")
            logger.info(f"   Action: {side}")
            logger.info(f"   Quantity: {qty}")
            logger.info(f"   Type: MARKET")
            logger.info(f"   LTP: {ltp}")
            
            # Place MARKET order
            resp = self.client.placeorder(
                strategy="RedisSignalExecutor",
                symbol=symbol,
                action=side,
                exchange=exchange,
                price_type="MARKET",
                product=product,
                quantity=qty
            )
            
            if not resp or resp.get("status") != "success":
                logger.error(f"❌ Entry order FAILED: {resp}")
                # Keep in watching state - will retry on next tick
                return
            
            order_id = str(resp.get("orderid") or "")
            logger.info(f"✅ Entry order placed successfully - Order ID: {order_id}")
            logger.info(f"   MARKET orders typically fill immediately")
            logger.info(f"   Now activating SL/Target monitoring...")
            
            # Update signal state to confirmed (MARKET orders fill immediately)
            signal_store.update_signal(sig["id"], "entry_order_id", order_id)
            signal_store.update_signal(sig["id"], "entry_confirmed", "true")
            signal_store.update_signal(sig["id"], "average_price", str(ltp))
            
            # Update redis_trader metadata
            try:
                import sys
                sys.path.append("/Users/yash_2111825/Downloads/OPenAlgo/openalgo/strategies")
                from redis_trader import update_signal_state
                update_signal_state(
                    sig["id"],
                    'monitoring',
                    completion_flag='pending',
                    entry_order_id=order_id,
                    broker_status='complete',
                    average_price=str(ltp)
                )
            except Exception as update_err:
                logger.warning(f"⚠️ Failed to update redis_trader metadata: {update_err}")
            
            logger.info("=" * 80)
            
        except Exception as e:
            logger.exception(f"❌ Failed to place entry order for {exchange}:{symbol}:")

    def _handle_exit_monitoring(self, sig: Dict, ltp: float, symbol: str, exchange: str):
        """
        Monitor LTP for exit conditions (SL/Target) - existing logic
        """
        try:
            side = (sig.get("side") or sig.get("action") or "BUY").upper()
            qty = int(sig.get("quantity") or 0)
            sl = None
            if sig.get("stoploss") not in (None, ""):
                sl = float(sig.get("stoploss"))  # type: ignore[arg-type]
            tgt = None
            if sig.get("target") not in (None, ""):
                tgt = float(sig.get("target"))  # type: ignore[arg-type]
        except Exception:
            return

        exit_reason = None
        if side == "BUY":
            if sl is not None and ltp <= sl:
                exit_reason = "stoploss"
            elif tgt is not None and ltp >= tgt:
                exit_reason = "target"
        else:  # SELL entry
            if sl is not None and ltp >= sl:
                exit_reason = "stoploss"
            elif tgt is not None and ltp <= tgt:
                exit_reason = "target"

        if exit_reason and qty > 0:
            opposite = "SELL" if side == "BUY" else "BUY"

            # Place exit order with retry mechanism
            resp = None
            max_retries = 3
            for attempt in range(max_retries):
                try:
                    resp = self.client.placeorder(
                        strategy="RedisSignalExecutor",
                        symbol=symbol,
                        action=opposite,
                        exchange=exchange,
                        price_type="MARKET",
                        product="NRML",
                        quantity=qty
                    )
                    if resp and resp.get("status") == "success":
                        break
                    logger.warning(f"⚠️ Exit order attempt {attempt+1} failed: {resp}")
                except Exception as place_err:
                    logger.error(f"❌ Exit order attempt {attempt+1} exception: {place_err}")
                    if attempt < max_retries - 1:
                        time.sleep(0.1)  # 100ms between retries

            if not resp or resp.get("status") != "success":
                logger.critical(f"🔥 CRITICAL: Failed to place exit order after {max_retries} attempts!")
                return  # Don't mark as completed - keep monitoring

            order_id = str(resp.get("orderid") or "")

            # Mark signal as completed (removes from active list)
            signal_store.mark_completed(sig["id"], exit_reason=exit_reason, exit_order_id=order_id)

            # Update redis_trader metadata to mark as completed
            try:
                import sys
                sys.path.append("/Users/yash_2111825/Downloads/OPenAlgo/openalgo/strategies")
                from redis_trader import update_signal_state
                update_signal_state(
                    sig["id"],
                    'completed',
                    completion_flag='completed',
                    exit_reason=exit_reason,
                    exit_price=str(ltp),
                    exit_order_id=order_id
                )
            except Exception as update_err:
                logger.warning(f"⚠️ Failed to update redis_trader metadata: {update_err}")

            logger.info(f"✅ Exit {exit_reason} triggered for {exchange}:{symbol} @ {ltp} (order {order_id})")
            
            # Immediately unsubscribe from WebSocket (don't wait for periodic refresh)
            try:
                key = f"{exchange}:{symbol}"
                if key in self._subscribed:
                    self.feed.unsubscribe_ltp([{"exchange": exchange, "symbol": symbol}])
                    self._subscribed.pop(key, None)
                    logger.info(f"🔕 Unsubscribed from {key} WebSocket feed (exit completed)")
            except Exception as unsub_err:
                logger.warning(f"⚠️ Failed to unsubscribe from {key}: {unsub_err}")


_instance: PriceWatcher | None = None


def ensure_running(api_key: str, host: str, ws_url: str | None = None) -> PriceWatcher:
    global _instance
    if _instance is None:
        _instance = PriceWatcher(api_key, host, ws_url)
        _instance.start()
    return _instance
