"""
Entry Order Verifier
--------------------
Polls broker-level order status to verify entry execution before enabling
SL/Target monitoring via price_watcher.

Only marks entries as "confirmed" when broker reports status as "complete".

NOTE: This module is now OPTIONAL. With WebSocket-based entry monitoring,
      entries are placed as MARKET orders that fill immediately.
      Set ENABLE_ENTRY_VERIFIER=false to disable this module.
"""

import os
import time
import threading
import logging
from typing import Dict
from datetime import datetime

try:
    import redis
    import requests
except Exception as e:
    raise RuntimeError("Please install redis and requests") from e

from . import signal_store

logger = logging.getLogger("entry_verifier")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    _handler.setFormatter(_formatter)
    logger.addHandler(_handler)
logger.setLevel(logging.INFO)

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
OPENALGO_HOST = os.getenv("HOST_SERVER", "http://127.0.0.1:5000")
OPENALGO_API_KEY = os.getenv("OPENALGO_API_KEY", "")
STRATEGY_NAME = os.getenv("STRATEGY_NAME", "RedisSignalExecutor")

# Flag to enable/disable entry verifier (default: disabled with WebSocket entry)
ENABLE_ENTRY_VERIFIER = os.getenv("ENABLE_ENTRY_VERIFIER", "false").lower() == "true"

redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)


class EntryVerifier:
    """
    Monitors pending entry orders and verifies broker-level execution.
    Only activates price monitoring after broker confirms "complete" status.
    """
    
    def __init__(self):
        self._running = False
        self._thread = None
        self._lock = threading.Lock()
    
    def start(self):
        """Start the verification loop"""
        with self._lock:
            if self._running:
                return
            self._running = True
        
        self._thread = threading.Thread(target=self._verification_loop, daemon=True, name="EntryVerifier")
        self._thread.start()
        logger.info("✅ Entry Verifier started")
    
    def stop(self):
        """Stop the verification loop"""
        with self._lock:
            self._running = False
    
    def _get_broker_order_status(self, order_id: str) -> tuple[str | None, dict | None]:
        """
        Query broker-level order status via OpenAlgo API.
        
        Returns:
            (status, response_data) where status is lowercase: "complete", "open", "rejected", etc.
        """
        try:
            url = f"{OPENALGO_HOST}/api/v1/orderstatus"
            payload = {
                "apikey": OPENALGO_API_KEY,
                "strategy": STRATEGY_NAME,
                "orderid": str(order_id)
            }
            
            resp = requests.post(url, json=payload, timeout=10)
            if resp.status_code != 200:
                logger.warning(f"⚠️ Order status API returned {resp.status_code} for order {order_id}")
                return None, None
            
            result = resp.json()
            if result.get("status") != "success":
                logger.warning(f"⚠️ Order status failed for {order_id}: {result}")
                return None, None
            
            data = result.get("data", {})
            broker_status = (data.get("order_status") or "").lower()
            
            return broker_status, data
            
        except Exception as e:
            logger.warning(f"⚠️ Error checking order status for {order_id}: {e}")
            return None, None
    
    def _verification_loop(self):
        """Main loop: Check pending entries and verify broker status"""
        logger.info("🔍 Entry verification loop started")
        
        while self._running:
            try:
                # Get all active signals
                active_signals = signal_store.get_active_signals()
                
                for sig in active_signals:
                    # Skip if already confirmed or no entry order
                    if sig.get("entry_confirmed") == "true":
                        continue
                    
                    entry_order_id = sig.get("entry_order_id")
                    if not entry_order_id:
                        continue
                    
                    signal_id = sig.get("id")
                    if not signal_id:
                        continue
                    
                    # Check broker status
                    broker_status, data = self._get_broker_order_status(entry_order_id)
                    
                    if broker_status is None:
                        continue
                    
                    logger.info(f"📊 Signal {signal_id}: Entry order {entry_order_id} status = {broker_status.upper()}")
                    
                    # Handle different statuses
                    if broker_status == "complete":
                        # Entry filled at broker! Activate monitoring
                        info = data or {}
                        filled_qty = info.get("filled_quantity", sig.get("quantity", "0"))
                        avg_price = info.get("average_price", sig.get("entry_price", "0"))
                        
                        signal_store.update_signal(str(signal_id), "entry_confirmed", "true")
                        signal_store.update_signal(str(signal_id), "filled_quantity", str(filled_qty))
                        signal_store.update_signal(str(signal_id), "average_price", str(avg_price))
                        
                        logger.info(f"✅ 🎯 ENTRY CONFIRMED at broker for signal {signal_id}")
                        logger.info(f"   Order ID: {entry_order_id}")
                        logger.info(f"   Filled Qty: {filled_qty}")
                        logger.info(f"   Avg Price: ₹{avg_price}")
                        logger.info(f"   🔴 SL/Target monitoring now ACTIVE via WebSocket")
                        
                        # Update redis_trader metadata
                        try:
                            from redis_trader import update_signal_state
                            update_signal_state(
                                str(signal_id),
                                'entry_filled',
                                broker_status='complete',
                                filled_quantity=str(filled_qty),
                                average_price=str(avg_price)
                            )
                        except Exception:
                            pass
                    
                    elif broker_status in ("rejected", "cancelled", "canceled"):
                        # Entry rejected! Mark as failed
                        logger.error(f"❌ Entry order {entry_order_id} REJECTED by broker for signal {signal_id}")
                        signal_store.mark_completed(str(signal_id), exit_reason="entry_rejected", exit_order_id="")
                        
                        # Update redis_trader metadata
                        try:
                            from redis_trader import update_signal_state
                            update_signal_state(
                                str(signal_id),
                                'failed',
                                completion_flag='failed',
                                broker_status=broker_status
                            )
                        except Exception:
                            pass
                    
                    elif broker_status in ("open", "pending", "trigger pending"):
                        # Still pending, keep polling
                        pass
                    
                    else:
                        logger.warning(f"⚠️ Unknown broker status '{broker_status}' for order {entry_order_id}")
                
                # Sleep before next poll
                    time.sleep(0.5)  # Poll every 500ms for faster entry confirmation
                
            except Exception as e:
                logger.exception("❌ Error in verification loop:")
                time.sleep(5)


# Global instance
_verifier_instance: EntryVerifier | None = None


def ensure_running() -> EntryVerifier | None:
    """
    Ensure the entry verifier is running (if enabled).
    
    Returns None if ENABLE_ENTRY_VERIFIER=false.
    """
    if not ENABLE_ENTRY_VERIFIER:
        logger.info("⏭️  Entry Verifier DISABLED (using WebSocket entry monitoring)")
        return None
    
    global _verifier_instance
    if _verifier_instance is None:
        _verifier_instance = EntryVerifier()
        _verifier_instance.start()
        logger.info("✅ Entry Verifier ENABLED - will poll broker for order status")
    return _verifier_instance
