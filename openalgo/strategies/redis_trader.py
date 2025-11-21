"""
Redis Streams -> OpenAlgo Strategy
Drop this file into your OpenAlgo strategies folder or run standalone.

Expected Redis stream messages (recommended JSON):
{
  "id": "optional-signal-id",
  "action": "BUY",                 # BUY / SELL
  "underlying": "SENSEX",         # NIFTY, SENSEX, BANKNIFTY, etc
  "strike": 84700,                # integer strike
  "option_type": "PE",            # PE or CE
  "entry_min": 230,               # entry range min (optional)
  "entry_max": 240,               # entry range max (optional)
  "price": 235,                   # optional desired limit price
  "quantity": 20,                 # quantity (default uses lot size)
  "expiry": "6th NOVEMBER",       # human readable or "06NOV25"
  "targets": [260, 340, 450],     # optional list of TPs
  "signal_ts": "2025-11-03T09:15:02"
}
"""

import os
import json
import time
import re
import logging
from datetime import datetime, timedelta
from dotenv import load_dotenv
from typing import Any, Dict, cast

# OpenAlgo client
from openalgo import api as openalgo_api  # type: ignore

# Environment
load_dotenv()
PRINT_DEBUG = True

# Logger setup (one line per log entry)
logger = logging.getLogger("redis_trader")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    _handler.setFormatter(_formatter)
    logger.addHandler(_handler)
logger.setLevel(logging.DEBUG if PRINT_DEBUG else logging.INFO)

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_STREAM = os.getenv("REDIS_STREAM_NAME", "raw_trade_signals")
# Start position policy:
#   - "$" or "tail" or "new" -> only new messages
#   - "0" or "head" -> from beginning
#   - "resume" (default) -> resume from last processed watermark if available, else "$"
REDIS_START_FROM = os.getenv("REDIS_START_FROM", "resume")

# Cross-restart dedupe keys
PROCESSED_ZSET = os.getenv("PROCESSED_SIGNALS_ZSET", "processed_signals_zset")
LAST_ID_KEY = os.getenv("LAST_PROCESSED_ID_KEY", "processed_signals:last_id")
PROCESSED_ZSET_MAX = int(os.getenv("PROCESSED_ZSET_MAX", "10000"))

# Human-readable metadata storage
SIGNAL_METADATA_PREFIX = "signal_metadata:"  # Stores detailed info about each processed signal

# Signal states
SIGNAL_STATES = {
    "new": "Signal just received",
    "entry_pending": "Entry order placed, waiting for fill",
    "entry_filled": "Entry filled, SL/Target orders placed",
    "monitoring": "Actively monitoring exits",
    "completed": "Exit triggered (SL or Target hit)",
    "failed": "Order rejected or error"
}

OPENALGO_API_KEY = os.getenv("OPENALGO_API_KEY", "")
OPENALGO_HOST = os.getenv("HOST_SERVER", "http://127.0.0.1:5000")

STRATEGY_NAME = os.getenv("STRATEGY_NAME", "RedisSignalExecutor")

# Default lot-sizes (fallback only). We'll prefer database lot size via search results.
# As of November 2025:
# - NIFTY: 25 (changed from 50)
# - BANKNIFTY: 15 (changed from 30)
# - FINNIFTY: 25
# - SENSEX: 10
# - BANKEX: 15
# - MIDCPNIFTY: 50
LOT_SIZES = {
    "NIFTY": 75,
    "BANKNIFTY": 35,
    "FINNIFTY": 65,
    "SENSEX": 20,      # Updated to 20
    "BANKEX": 30,
    "MIDCPNIFTY": 140,
    "NIFTYNXT50": 25,
}

# === start banner required by your environment ===
logger.info("🔁 OpenAlgo Python Bot is running.")
# ===================================================

# lazy import redis to fail early
try:
    import redis
    import threading
except Exception as e:
    raise RuntimeError("Please install redis-py (pip install redis)") from e

# Redis client
redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
try:
    redis_client.ping()
    if PRINT_DEBUG:
        logger.info(f"✅ Connected to Redis {REDIS_HOST}:{REDIS_PORT}, stream={REDIS_STREAM}")
except Exception as e:
    raise SystemExit(f"Failed to connect to Redis: {e}")

# OpenAlgo client
if not OPENALGO_API_KEY:
    raise SystemExit("OPENALGO_API_KEY not set in environment/.env")

client = openalgo_api(api_key=OPENALGO_API_KEY, host=OPENALGO_HOST)
if PRINT_DEBUG:
    logger.info(f"✅ OpenAlgo client initialized against {OPENALGO_HOST}")


# ----------------- Metadata and Cleanup Helpers -----------------

def store_signal_metadata(message_id, signal, openalgo_status, broker_status, order_id, completion_flag, state="new"):
    """
    Store human-readable metadata for each processed signal in Redis hash.
    Makes it easy to understand what happened with each signal.
    
    States:
    - new: Just received
    - entry_pending: Entry order placed
    - entry_filled: Entry confirmed, exits placed
    - monitoring: Price watcher active
    - completed: Exit triggered
    - failed: Error occurred
    """
    try:
        key = f"{SIGNAL_METADATA_PREFIX}{message_id}"
        
        # Extract and format targets for display
        targets = signal.get('targets', [])
        target_str = str(targets) if targets else "N/A"
        if isinstance(targets, list) and targets:
            target_str = f"{targets} (using {min(targets)})"
        
        metadata = {
            "message_id": message_id,
            "processed_at": datetime.now().isoformat(),
            "signal_summary": f"{signal.get('action')} {signal.get('underlying')} {signal.get('strike')}{signal.get('option_type')}",
            "underlying": signal.get('underlying', ''),
            "strike": str(signal.get('strike', '')),
            "option_type": signal.get('option_type', ''),
            "action": signal.get('action', ''),
            "openalgo_status": openalgo_status,  # What OpenAlgo API returned
            "broker_status": broker_status,  # What broker actually reported
            "order_id": order_id or '',
            "completion_flag": completion_flag,  # completed/failed/pending
            "state": state,  # NEW: Track current state
            "expiry": signal.get('expiry', ''),
            "entry_range": f"{signal.get('entry_min', 'N/A')}-{signal.get('entry_max', 'N/A')}",
            "targets": target_str,
            "signal_data": json.dumps(signal),
            "sl_order_id": "",  # Will be filled when SL placed
            "target_order_id": "",  # Will be filled when Target placed
            "exit_reason": "",  # "stoploss" or "target" when completed
            "exit_price": "",  # Actual exit price
            "exit_time": ""  # When exit triggered
        }
        redis_client.hset(key, mapping=metadata)
        # Set expiration to 2 days to avoid unbounded growth
        redis_client.expire(key, 2 * 24 * 3600)
        
        if PRINT_DEBUG:
            logger.debug(f"📝 Stored metadata for {message_id}: state={state}, completion={completion_flag}")
    except Exception as e:
        logger.warning(f"⚠️ Failed to store signal metadata: {e}")


def update_signal_state(message_id, new_state, **extra_fields):
    """Update just the state field of signal metadata"""
    try:
        key = f"{SIGNAL_METADATA_PREFIX}{message_id}"
        updates = {"state": new_state}
        updates.update(extra_fields)
        redis_client.hset(key, mapping=updates)
        logger.info(f"🔄 Updated {message_id} state: {new_state}")
    except Exception as e:
        logger.warning(f"⚠️ Failed to update signal state: {e}")


from typing import Dict

def get_signal_metadata(message_id: str) -> dict | None:
    """Retrieve human-readable metadata for a signal"""
    try:
        key = f"{SIGNAL_METADATA_PREFIX}{message_id}"
        data = cast(Dict[str, str], redis_client.hgetall(key))
        return data if data else None
    except Exception:
        return None


def should_reprocess_signal(message_id):
    """
    Check if a signal should be reprocessed based on its state.
    
    Reprocess if:
    - New signal (no metadata)
    - Entry pending (waiting for fill)
    - Entry filled (SL/Target orders placed, monitoring needed)
    - Monitoring (need to resume price watch)
    
    Skip if:
    - Completed (exit already triggered)
    - Failed (permanent error)
    """
    try:
        metadata = get_signal_metadata(message_id)
        if not metadata:
            return True  # New signal, process it
        
        state = metadata.get('state', '')
        completion_flag = metadata.get('completion_flag', '')
        
        # Skip only if truly completed (exit triggered)
        if state == 'completed' and completion_flag == 'completed':
            if PRINT_DEBUG:
                logger.info(f"⏭️  Skipping {message_id}: Signal fully completed (exit triggered)")
            return False
        
        # Skip if permanently failed
        if state == 'failed' and completion_flag == 'failed':
            broker_status = metadata.get('broker_status', '')
            if broker_status in ('rejected', 'cancelled'):
                if PRINT_DEBUG:
                    logger.info(f"⏭️  Skipping {message_id}: Order permanently rejected")
                return False
        
        # Reprocess if entry is filled but monitoring not started
        if state in ('entry_filled', 'monitoring'):
            if PRINT_DEBUG:
                logger.info(f"🔄 Reprocessing {message_id}: Entry filled, need to resume monitoring")
            return True
        
        # Reprocess if entry pending (check if it filled)
        if state == 'entry_pending':
            if PRINT_DEBUG:
                logger.info(f"🔄 Reprocessing {message_id}: Entry pending, checking status")
            return True
        
        # Default: reprocess
        return True
    except Exception:
        return True  # On error, process the signal


def daily_cleanup_job():
    """
    Background job that runs at midnight to clean old Redis data.
    Removes:
    1. Stream messages from previous days
    2. Processed signals metadata older than 1 day
    3. Signal store entries that are completed
    """
    try:
        logger.info("🧹 Starting daily cleanup job...")
        
        # Get current date boundary (midnight today)
        today_midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_ts_ms = int(today_midnight.timestamp() * 1000)
        
        # 1. Remove old stream entries (keep only today's)
        try:
            # Get all entries before today
            from typing import List, Tuple
            old_entries_list = cast(List[Tuple[str, dict]], redis_client.xrange(REDIS_STREAM, '-', f'{today_ts_ms}-0')) or []
            if old_entries_list:
                # Delete old entries
                for entry_id, _ in old_entries_list:
                    redis_client.xdel(REDIS_STREAM, entry_id)
                logger.info(f"🗑️  Removed {len(old_entries_list)} old stream entries from {REDIS_STREAM}")
        except Exception as e:
            logger.warning(f"⚠️ Stream cleanup error: {e}")
        
        # 2. Remove old processed signal metadata (older than 1 day)
        try:
            yesterday_ts = int((today_midnight - timedelta(days=1)).timestamp())
            old_members_list = cast(list[str], redis_client.zrangebyscore(PROCESSED_ZSET, '-inf', yesterday_ts)) or []
            if old_members_list:
                # Remove metadata hashes
                for member_id in old_members_list:
                    key = f"{SIGNAL_METADATA_PREFIX}{member_id}"
                    redis_client.delete(key)
                # Remove from sorted set
                redis_client.zremrangebyscore(PROCESSED_ZSET, '-inf', yesterday_ts)
                logger.info(f"🗑️  Removed {len(old_members_list)} old processed signal records")
        except Exception as e:
            logger.warning(f"⚠️ Metadata cleanup error: {e}")
        
        # 3. Clean up completed signals from signal_store
        try:
            from core import signal_store
            completed_signals = []
            for sig in signal_store.get_active_signals():
                if sig.get('completed', 'false').lower() == 'true':
                    completed_signals.append(sig.get('id'))
            
            for sig_id in completed_signals:
                signal_store.delete_signal(sig_id)
            
            if completed_signals:
                logger.info(f"🗑️  Removed {len(completed_signals)} completed signals from signal_store")
        except Exception as e:
            logger.warning(f"⚠️ Signal store cleanup error: {e}")
        
        logger.info("✅ Daily cleanup completed")
    except Exception as e:
        logger.error(f"❌ Daily cleanup job failed: {e}")


def start_daily_cleanup_scheduler():
    """
    Start background thread that runs cleanup at midnight daily.
    Also runs cleanup immediately on startup to remove old data.
    """
    def scheduler_loop():
        from datetime import timedelta
        import time as time_module
        
        # Run cleanup immediately on startup to remove yesterday's data
        try:
            logger.info("🧹 Running initial cleanup on startup...")
            daily_cleanup_job()
        except Exception as e:
            logger.error(f"❌ Initial cleanup failed: {e}")
        
        while True:
            try:
                # Calculate seconds until next midnight
                now = datetime.now()
                tomorrow = now + timedelta(days=1)
                next_midnight = tomorrow.replace(hour=0, minute=0, second=0, microsecond=0)
                seconds_until_midnight = (next_midnight - now).total_seconds()
                
                logger.info(f"⏰ Next cleanup scheduled in {seconds_until_midnight/3600:.1f} hours at midnight")
                
                # Sleep until midnight
                time_module.sleep(seconds_until_midnight)
                
                # Run cleanup
                daily_cleanup_job()
                
                # Sleep a bit to avoid double trigger
                time_module.sleep(60)
            except Exception as e:
                logger.error(f"❌ Scheduler error: {e}")
                time_module.sleep(3600)  # Sleep 1 hour on error
    
    scheduler_thread = threading.Thread(target=scheduler_loop, daemon=True, name="DailyCleanup")
    scheduler_thread.start()
    logger.info("✅ Daily cleanup scheduler started")




def parse_message_to_signal(raw_message):
    """
    Accepts either JSON string / dict or free-text signal. Returns a dict normalized.
    """
    # If already a dict (passed from xread with mapping), try to get 'message' field
    if isinstance(raw_message, dict):
        # some Redis clients give a mapping directly
        if "message" in raw_message:
            msg = raw_message["message"]
        elif "signal" in raw_message:
            msg = raw_message["signal"]
        else:
            # maybe the producer pushed JSON fields directly
            # try to merge fields into signal dict
            try:
                # cast numeric strings to numbers where appropriate could be done later
                return {k: _try_cast(raw_message[k]) for k in raw_message}
            except Exception:
                msg = json.dumps(raw_message)
    else:
        msg = raw_message

    # if looks like JSON, parse
    try:
        parsed = json.loads(msg)
        if isinstance(parsed, dict):
            # cast numeric strings
            return {k: _try_cast(parsed[k]) for k in parsed}
    except Exception:
        # not JSON, fallthrough to free text parse
        text = str(msg).strip()
        return parse_free_text_signal(text)

    return None


def _try_cast(v):
    if isinstance(v, str):
        # int?
        if re.fullmatch(r"\d+", v):
            return int(v)
        # float?
        if re.fullmatch(r"\d+\.\d+", v):
            return float(v)
        # bool?
        if v.lower() in ("true", "false"):
            return v.lower() == "true"
    return v


def parse_free_text_signal(text):
    """
    Fallback parser for free-text like your example:
    "BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER"
    """
    s = {"original": text}
    # Handle optional RE-ENTRY prefix before BUY/SELL
    s["action"] = re.search(r'(?:RE-?ENTRY\s+)?(BUY|SELL)', text, re.I)
    s["action"] = s["action"].group(1).upper() if s["action"] else None

    under = re.search(r'(?:RE-?ENTRY\s+)?(?:BUY|SELL)\s+([A-Z0-9_]+)', text, re.I)
    s["underlying"] = under.group(1).upper() if under else None

    opt = re.search(r'(\d+)\s*(CE|PE)', text, re.I)
    if opt:
        s["strike"] = int(opt.group(1))
        s["option_type"] = opt.group(2).upper()

    # Check for CMP/MARKET entry keywords first (takes precedence)
    # Patterns: "ENTRY CMP", "ENTRY @ CMP", "ENTRY AT MARKET", "ENTRY MARKET", 
    #           "@ CMP", "@ CURRENT MARKET PRICE", "AT CMP", etc.
    cmp_pattern = r'\b(?:ENTRY\s+)?(?:@\s*)?(?:AT\s+)?(?:CURRENT\s+)?(?:MARKET(?:\s+PRICE)?|CMP)\b'
    if re.search(cmp_pattern, text, re.I):
        # Explicitly mark as CMP entry - leave entry_min/entry_max empty
        s["entry_mode"] = "CMP"
        # Don't set entry_min/entry_max - this signals CMP entry to price_watcher
    else:
        # Check for entry range (e.g., "Range 248 to 251")
        rng = re.search(r'Range\s+(\d+\.?\d*)\s*(?:to|-)\s*(\d+\.?\d*)', text, re.I)
        if rng:
            val1 = float(rng.group(1))
            val2 = float(rng.group(2))
            # Auto-correct reversed ranges
            s["entry_min"] = min(val1, val2)
            s["entry_max"] = max(val1, val2)
            s["entry_mode"] = "RANGE"
        else:
            # Check for single entry price (e.g., "ENTRY 250" or "@ 250")
            entry_single = re.search(r'(?:ENTRY|@)\s*(\d+\.?\d*)', text, re.I)
            if entry_single:
                # Treat single price as exact entry point (range with same min/max)
                price_val = float(entry_single.group(1))
                s["entry_min"] = price_val
                s["entry_max"] = price_val
                s["entry_mode"] = "EXACT"

    # Also check for "price" keyword (legacy support)
    price_single = re.search(r'\bprice\s*[:=]?\s*(\d+\.?\d*)', text, re.I)
    if price_single and "entry_min" not in s:
        s["price"] = float(price_single.group(1))

    targets = re.search(r'TARGETS?\s+([\d\/,\. ]+)', text, re.I)
    if targets:
        raw = re.sub(r'[^0-9/,\.\s]', '', targets.group(1))
        s["targets"] = [float(x) for x in re.split(r'[\/,]\s*', raw) if x.strip()]

    # stoploss patterns: SL 210 or STOPLOSS 210 or SL 205-210
    sl1 = re.search(r'\b(?:SL|STOPLOSS)\s*(\d+\.?\d*)', text, re.I)
    if sl1:
        s["stoploss"] = float(sl1.group(1))
    else:
        slrng = re.search(r'\b(?:SL|STOPLOSS)\s*(\d+\.?\d*)\s*(?:to|-|~)\s*(\d+\.?\d*)', text, re.I)
        if slrng:
            a = float(slrng.group(1)); b = float(slrng.group(2))
            s["stoploss"] = min(a, b)

    expiry = re.search(r'EXPIRY\s+(.+)$', text, re.I)
    if expiry:
        s["expiry"] = expiry.group(1).strip()

    # Quantity in lots or units: support "LOTS 2" or "QTY 150"
    m_lots = re.search(r'\bLOTS?\s*(\d+)\b', text, re.I)
    if m_lots:
        s["lots"] = int(m_lots.group(1))
    m_qty = re.search(r'\bQTY\s*(\d+)\b', text, re.I)
    if m_qty:
        s["quantity"] = int(m_qty.group(1))

    return s


def format_expiry(expiry_raw):
    """
    Convert various expiry forms to OpenAlgo style: '06NOV25'
    If the user already passed '06NOV25' we return it.
    Accepts '6th NOVEMBER', '06 NOV 2025', '06NOV25', '06NOV2025', etc.
    """
    if not expiry_raw:
        return None
    expiry_raw = str(expiry_raw).strip().upper()
    # if already matches DDMMMYY or DDMMMYYYY
    if re.match(r'^\d{2}[A-Z]{3}\d{2,4}$', expiry_raw):
        # normalize to DDMMMYY
        day = expiry_raw[:2]
        mon = expiry_raw[2:5]
        year = expiry_raw[5:]
        if len(year) == 4:
            year = year[2:]
        return f"{day}{mon}{year}"
    # try parsing english date
    try:
        cleaned = re.sub(r'(ST|ND|RD|TH)', '', expiry_raw)
        # if no year specified, append current year
        if not re.search(r'\d{4}', cleaned):
            cleaned = f"{cleaned} {datetime.now().year}"
        dt = datetime.strptime(cleaned, "%d %B %Y")
        return dt.strftime("%d%b%y").upper()
    except Exception:
        try:
            # Try short month format
            dt = datetime.strptime(cleaned, "%d %b %Y")
            return dt.strftime("%d%b%y").upper()
        except Exception:
            return None


def build_option_symbol(underlying, strike, opt_type, expiry):
    """Construct symbol like SENSEX06NOV2584700PE or NIFTY06NOV2584700PE — follow OpenAlgo symbology."""
    expiry_fmt = format_expiry(expiry)
    if not expiry_fmt:
        return None
    return f"{underlying}{expiry_fmt}{strike}{opt_type}"


def _parse_expiry_to_date(expiry_str):
    """Parse DB expiry like '31-JUL-25' or '31-JUL-2025' to datetime for sorting."""
    if not expiry_str:
        return None
    for fmt in ("%d-%b-%y", "%d-%b-%Y"):
        try:
            return datetime.strptime(expiry_str, fmt)
        except Exception:
            continue
    return None


def map_option_exchange_from_underlying(underlying: str) -> str:
    """Map underlying to options exchange."""
    idx_underlyings_bse = {"SENSEX", "BANKEX", "SENSEX50"}
    if underlying.upper() in idx_underlyings_bse:
        return "BFO"
    # default to NSE derivatives
    return "NFO"


def resolve_symbol_and_lotsize(signal):
    """
    Resolve exact option symbol and lotsize from DB using search.
    If signal has expiry, construct symbol and verify via search; else pick nearest expiry.

    Returns: (symbol, exchange, lotsize) or (None, None, None)
    """
    underlying = signal.get("underlying")
    strike = signal.get("strike")
    opt_type = signal.get("option_type")
    expiry = signal.get("expiry")
    if not (underlying and strike and opt_type):
        return None, None, None

    options_exch = map_option_exchange_from_underlying(underlying)

    # Path A: explicit expiry provided -> build and verify
    if expiry:
        symbol = build_option_symbol(underlying, strike, opt_type, expiry)
        if symbol:
            sr = client.search(query=symbol, exchange=options_exch)
            if sr and sr.get("status") == "success" and sr.get("data"):
                # Choose exact match
                for item in sr["data"]:
                    if item.get("symbol") == symbol and item.get("exchange") == options_exch:
                        return symbol, options_exch, int(item.get("lotsize") or LOT_SIZES.get(underlying, 1))
            # Fallback: try without verify, still return symbol and fallback lotsize
            return symbol, options_exch, LOT_SIZES.get(underlying, 1)

    # Path B: No expiry -> search by terms and choose nearest expiry
    query = f"{underlying} {strike}{opt_type}"
    sr = client.search(query=query, exchange=options_exch)
    if not sr or sr.get("status") != "success" or not sr.get("data"):
        return None, None, None

    # Filter by exact strike and type if present in results and pick nearest expiry >= today
    today = datetime.now().date()

    def _candidate_key(item):
        dt = _parse_expiry_to_date(item.get("expiry"))
        # Put past expiries slightly later than today to de-prioritize
        if dt is None:
            return datetime.max
        # Prefer expiries from today forward; past dates get a penalty
        return dt if dt.date() >= today else (dt.replace(year=dt.year + 100))

    # Ensure we only consider correct strike and type
    candidates = []
    for it in sr["data"]:
        # instrumenttype may be CE/PE or OPT*; rely on symbol suffix
        sym = it.get("symbol", "")
        if sym.endswith(str(strike) + opt_type):
            candidates.append(it)

    if not candidates:
        candidates = sr["data"]

    best = sorted(candidates, key=_candidate_key)[0]
    return best.get("symbol"), options_exch, int(best.get("lotsize") or LOT_SIZES.get(underlying, 1))


# ----------------- Order helpers -----------------

def get_current_spot_price(underlying):
    """
    Fetch current spot/LTP for underlying index.
    
    Args:
        underlying: NIFTY, BANKNIFTY, SENSEX, etc.
    
    Returns:
        float: Current spot price or None if unavailable
    """
    try:
        # Map to index symbols and exchanges
        index_map = {
            "NIFTY": ("NIFTY 50", "NSE_INDEX"),
            "BANKNIFTY": ("NIFTY BANK", "NSE_INDEX"),
            "SENSEX": ("SENSEX", "BSE_INDEX"),
            "BANKEX": ("BANKEX", "BSE_INDEX"),
            "FINNIFTY": ("NIFTY FIN SERVICE", "NSE_INDEX"),
            "MIDCPNIFTY": ("NIFTY MIDCAP SELECT", "NSE_INDEX"),
        }
        
        underlying_upper = underlying.upper()
        if underlying_upper not in index_map:
            if PRINT_DEBUG:
                logger.warning(f"⚠️ Unknown underlying {underlying}, cannot fetch spot price")
            return None
        
        symbol, exchange = index_map[underlying_upper]
        
        # Fetch quote via OpenAlgo
        quote_resp = client.quotes(symbol=symbol, exchange=exchange)
        
        if quote_resp and quote_resp.get("status") == "success":
            data = quote_resp.get("data", {})
            ltp = data.get("ltp")
            if ltp:
                return float(ltp)
        
        if PRINT_DEBUG:
            logger.warning("⚠️ Failed to fetch spot price for %s: %s", underlying, quote_resp)
        return None
    except Exception as e:
        if PRINT_DEBUG:
            logger.exception(f"⚠️ Exception fetching spot price for {underlying}:")
        return None


def calculate_strike_offset(signal, current_spot_price=None):
    """
    Calculate strike offset (ATM, ITM1-50, OTM1-50) from absolute strike vs current spot.
    
    Args:
        signal: Parsed signal dict with strike, option_type, underlying
        current_spot_price: Current spot/LTP of underlying (fetch if None)
    
    Returns:
        str: Offset like "ATM", "ITM1", "OTM2", etc.
    """
    underlying = signal.get("underlying")
    strike = signal.get("strike")
    option_type = signal.get("option_type")
    
    if not (underlying and strike and option_type):
        if PRINT_DEBUG:
            logger.warning("⚠️ Missing underlying/strike/option_type, defaulting to ATM")
        return "ATM"
    
    # Get current spot price if not provided
    if current_spot_price is None:
        current_spot_price = get_current_spot_price(underlying)
    
    if current_spot_price is None:
        if PRINT_DEBUG:
            logger.warning(f"⚠️ Could not fetch spot price for {underlying}, defaulting to ATM")
        return "ATM"
    
    # Get strike interval for this underlying
    strike_int = get_strike_interval(underlying)
    
    # Calculate difference from spot
    diff = strike - current_spot_price
    
    if PRINT_DEBUG:
        logger.info(
            "🔍 Calculating offset: %s spot=%s, strike=%s, diff=%s, interval=%s",
            underlying, current_spot_price, strike, diff, strike_int,
        )
    
    # For Call Options (CE)
    if option_type.upper() == "CE":
        if abs(diff) < strike_int / 2:
            return "ATM"
        elif diff < 0:  # Strike below spot = ITM for calls
            steps = abs(int(round(diff / strike_int)))
            offset = f"ITM{min(steps, 50)}"
            if PRINT_DEBUG:
                logger.info(f"📊 CE: Strike {strike} < Spot {current_spot_price} = {offset}")
            return offset
        else:  # Strike above spot = OTM for calls
            steps = int(round(diff / strike_int))
            offset = f"OTM{min(steps, 50)}"
            if PRINT_DEBUG:
                logger.info(f"📊 CE: Strike {strike} > Spot {current_spot_price} = {offset}")
            return offset
    
    # For Put Options (PE)
    elif option_type.upper() == "PE":
        if abs(diff) < strike_int / 2:
            return "ATM"
        elif diff > 0:  # Strike above spot = ITM for puts
            steps = int(round(diff / strike_int))
            offset = f"ITM{min(steps, 50)}"
            if PRINT_DEBUG:
                logger.info(f"📊 PE: Strike {strike} > Spot {current_spot_price} = {offset}")
            return offset
        else:  # Strike below spot = OTM for puts
            steps = abs(int(round(diff / strike_int)))
            offset = f"OTM{min(steps, 50)}"
            if PRINT_DEBUG:
                logger.info(f"📊 PE: Strike {strike} < Spot {current_spot_price} = {offset}")
            return offset
    
    return "ATM"


def get_strike_interval(underlying):
    """Get strike interval for underlying (50 for NIFTY, 100 for BANKNIFTY/SENSEX, etc.)"""
    intervals = {
        "NIFTY": 50,
        "BANKNIFTY": 100,
        "SENSEX": 100,
        "BANKEX": 100,
        "FINNIFTY": 50,
        "MIDCPNIFTY": 25,
        "NIFTYNXT50": 50,
        "MIDCAP": 25
    }
    return intervals.get(underlying.upper(), 50)


def map_exchange_for_options(underlying):
    """Map underlying to correct options exchange"""
    underlying_upper = underlying.upper()
    if underlying_upper in ["SENSEX", "BANKEX"]:
        return "BFO"
    return "NFO"


def place_option_order(client, signal):
    """
    Place option order using OpenAlgo's /api/v1/optionsorder endpoint.
    Uses offset-based strikes (ATM, ITM1, OTM1, etc.) instead of absolute strikes.
    
    Required fields:
    - apikey: auto-handled by client
    - strategy: STRATEGY_NAME
    - underlying: NIFTY, BANKNIFTY, SENSEX, etc.
    - exchange: NFO or BFO
    - strike_int: 50 for NIFTY, 100 for BANKNIFTY/SENSEX
    - offset: ATM, ITM1-50, OTM1-50
    - option_type: CE or PE
    - action: BUY or SELL
    - quantity: must be multiple of lot size
    
    Optional fields:
    - expiry_date: DDMMMYY format (e.g., 06NOV25)
    - pricetype: MARKET/LIMIT/SL/SL-M (default: MARKET)
    - product: MIS/NRML (default: MIS)
    - price: limit price for LIMIT orders
    - trigger_price: for SL orders
    """
    underlying = signal.get("underlying")
    if not underlying:
        logger.error("❌ Missing underlying in signal")
        return None
    
    # Get exchange and strike interval
    exchange = map_exchange_for_options(underlying)
    strike_int = get_strike_interval(underlying)
    
    # Calculate offset (for now using ATM; can enhance to calculate ITM/OTM based on strike)
    offset = calculate_strike_offset(signal)
    
    # Quantity: default to 1 lot
    lots = signal.get("lots", 1)
    if not isinstance(lots, (int, float)):
        lots = 1
    lots = int(lots)
    
    # Get lot size for underlying
    db_lotsize = LOT_SIZES.get(underlying.upper(), 1)
    qty = signal.get("quantity")
    if qty is None:
        qty = lots * db_lotsize
    else:
        # If explicit quantity provided, use it (but ensure it's an integer)
        qty = int(qty)
    
    # Price type and optional price
    price = None
    if signal.get("price"):
        price_type = "LIMIT"
        price = str(float(signal["price"]))
    elif signal.get("entry_min") and signal.get("entry_max"):
        # Entry: choose minimum in the given range (as required)
        price_type = "LIMIT"
        price = str(min(float(signal["entry_min"]), float(signal["entry_max"])))
    else:
        price_type = "MARKET"
    
    # Format expiry if provided
    expiry_date = None
    if signal.get("expiry"):
        expiry_date = format_expiry(signal["expiry"])
    
    # Build request payload - match OptionsOrderSchema exactly
    payload = {
        "apikey": os.getenv("OPENALGO_API_KEY"),
        "strategy": STRATEGY_NAME,
        "underlying": underlying.upper(),
        "exchange": exchange,
        "strike_int": int(strike_int),  # Must be integer per schema
        "offset": offset,
        "option_type": signal.get("option_type", "").upper(),
        "action": signal.get("action", "").upper(),
        "quantity": int(qty),  # Must be integer per schema
        "pricetype": price_type,
        "product": "NRML"  # Using NRML (normal/carry forward) instead of MIS (intraday)
    }
    
    # Add optional fields
    if expiry_date:
        payload["expiry_date"] = expiry_date
    if price_type == "LIMIT" and price:
        payload["price"] = float(price)  # Must be float per schema
    else:
        payload["price"] = 0.0  # Default value
    
    # Add defaults for other optional fields
    payload["trigger_price"] = 0.0
    payload["disclosed_quantity"] = 0
    
    try:
        # Use optionsorder endpoint
        import requests
        url = f"{OPENALGO_HOST}/api/v1/optionsorder"
        
        if PRINT_DEBUG:
            logger.info("🔍 Posting to %s with payload:\n%s", url, json.dumps(payload, indent=2, sort_keys=True))
        
        resp = requests.post(url, json=payload, timeout=10)
        
        if PRINT_DEBUG:
            try:
                headers_json = json.dumps(dict(resp.headers), indent=2, sort_keys=True)
            except Exception:
                headers_json = str(dict(resp.headers))
            logger.info("🔍 Response status: %s", resp.status_code)
            logger.debug("🔍 Response headers:\n%s", headers_json)

        result = resp.json() if resp.headers.get('content-type', '').startswith('application/json') else {"raw": resp.text}
        
        if resp.status_code != 200:
            return {
                "status": "error",
                "message": f"HTTP {resp.status_code}: {result}",
                "code": resp.status_code,
                "error_type": "http_error",
                "quantity": qty
            }
        
        # Attach metadata for downstream processing
        if isinstance(result, dict):
            result["quantity"] = qty  # type: ignore
            result["underlying"] = underlying.upper()  # type: ignore
            result["exchange"] = exchange  # type: ignore
            result["offset"] = offset  # type: ignore
        
        return result
    except Exception as e:
        logger.exception("❌ Error calling optionsorder:")
        return None


def place_target_and_sl(client, exec_response, signal):
    """
    After an order succeeds, place TP and SL (if provided).
    Approach:
      - For a BUY exec, we place SELL limit orders at target prices (post-only).
      - Also place a SL as STOP LOSS SELL (if supported by backend).
    This is simplified — adapt to your broker capabilities.
    """
    # Deprecated: immediate TP/SL orders are not placed anymore. Exit is managed by price_watcher.
    return None


# ----------------- Main loop -----------------

def resume_monitoring_for_signal(message_id, metadata):
    """
    Resume monitoring for a signal that was entry_filled or monitoring when app restarted.
    Reconstructs order_info from metadata and resumes price watching.
    """
    try:
        logger.info(f"🔄 RESTART RECOVERY: Resuming monitoring for {message_id}")
        
        # Extract order details from metadata
        order_id = metadata.get('order_id')
        if not order_id:
            logger.error(f"❌ No order_id in metadata for {message_id}, cannot resume")
            return
        
        # Parse signal data
        signal_data_str = metadata.get('signal_data', '{}')
        signal = json.loads(signal_data_str)
        
        # Parse stored thresholds
        entry_range = metadata.get('entry_range', 'N/A-N/A').split('-')
        entry_price = None
        if entry_range[0] != 'N/A':
            try:
                entry_price = float(entry_range[0])
            except:
                pass
        
        # Parse targets
        targets_str = metadata.get('targets', 'N/A')
        target_price = None
        if '[' in targets_str:
            try:
                # Parse "[260, 340, 450] (using 260)"
                import ast
                targets_list = ast.literal_eval(targets_str.split('(')[0].strip())
                target_price = min(targets_list) if targets_list else None
            except:
                pass
        
        # Get stoploss
        sl = signal.get('stoploss')
        
        # Reconstruct order_info
        underlying = metadata.get('underlying', '')
        strike = metadata.get('strike', '')
        option_type = metadata.get('option_type', '')
        symbol = f"{underlying}{strike}{option_type}"
        exchange = "NFO" if underlying not in ['SENSEX', 'BANKEX'] else 'BFO'
        
        order_info = {
            "symbol": symbol,
            "exchange": exchange,
            "action": metadata.get('action'),
            "quantity": signal.get('quantity', 0),
            "product": signal.get('product', 'NRML'),
            "entry_price": entry_price,
            "stoploss": sl,
            "target": target_price,
            "signal_id": message_id
        }
        
        logger.info(f"📋 Resuming with:")
        logger.info(f"   Order ID: {order_id}")
        logger.info(f"   Symbol: {exchange}:{symbol}")
        logger.info(f"   Entry: {entry_price or 'N/A'} | SL: {sl or 'N/A'} | Target: {target_price or 'N/A'}")
        
        # Resume monitoring via signal_store and price_watcher
        from core import signal_store
        
        # Check if entry was already confirmed before crash
        broker_status = metadata.get('broker_status', 'pending')
        entry_confirmed = "true" if broker_status == "complete" else "false"
        
        signal_data = {
            "symbol": symbol,
            "exchange": exchange,
            "side": metadata.get('action'),  # BUY or SELL
            "quantity": signal.get('quantity', 0),
            "product": signal.get('product', 'NRML'),
            "entry_price": entry_price or "",
            "stoploss": sl or "",
            "target": target_price or "",
            "entry_order_id": order_id,
            "entry_confirmed": entry_confirmed,  # Restore confirmation status
            "filled_quantity": metadata.get('filled_quantity', ''),
            "average_price": metadata.get('average_price', ''),
            "sl_order_id": "",
            "target_order_id": "",
            "exit_order_id": "",
            "exit_reason": "",
            "completed": "false"
        }
        signal_store.add_signal(message_id, signal_data)
        
        if entry_confirmed == "true":
            logger.info("✅ Signal restored with CONFIRMED entry - monitoring ACTIVE")
            logger.info("   🔴 Price watcher will immediately track SL/Target via WebSocket")
        else:
            logger.info("✅ Signal restored with PENDING entry")
            logger.info("   ⏳ Entry verifier will continue checking broker status")
            logger.info("   🔴 SL/Target monitoring will activate after broker confirms")
        
        logger.info(f"   Tracking: {exchange}:{symbol}")
        
        # Update state to monitoring
        update_signal_state(message_id, 'monitoring')
        
    except Exception as e:
        logger.exception(f"❌ Failed to resume monitoring for {message_id}:")


def start_stream_consumer():
    logger.info("=" * 80)
    logger.info(f"🚀 Redis -> OpenAlgo Stream Consumer started at {datetime.now().isoformat()}")
    logger.info("=" * 80)
    
    # Start daily cleanup scheduler
    start_daily_cleanup_scheduler()
    
    # Start price_watcher (WebSocket-based entry and exit monitoring)
    try:
        from core import price_watcher
        ws_url = os.getenv("OPENALGO_WEBSOCKET_URL", None)  # Optional WebSocket URL override
        watcher = price_watcher.ensure_running(OPENALGO_API_KEY, OPENALGO_HOST, ws_url)
        logger.info("✅ Price Watcher started - monitoring entry and exit via WebSocket")
    except Exception as e:
        logger.error(f"❌ Failed to start Price Watcher: {e}")
        logger.error("   ⚠️  Without price_watcher, signals will NOT be monitored!")
    
    # Start entry verifier (optional - only for legacy limit order flow)
    try:
        from core import entry_verifier
        verifier = entry_verifier.ensure_running()
        if verifier:
            logger.info("✅ Entry Verifier ENABLED - will poll broker for order confirmation")
        else:
            logger.info("⏭️  Entry Verifier DISABLED - using WebSocket-based entry monitoring")
    except Exception as e:
        logger.error(f"❌ Failed to start Entry Verifier: {e}")
    
    # Determine starting ID based on policy
    start_policy = (REDIS_START_FROM or "").strip().lower()
    if start_policy in ("$", "tail", "new"):
        last_id = "$"
        logger.info("📍 Starting position: Only NEW messages (tail of stream)")
    elif start_policy in ("0", "head"):
        last_id = "0-0"
        logger.info("📍 Starting position: From BEGINNING of stream")
    else:  # resume
        last_id = redis_client.get(LAST_ID_KEY) or "$"
        logger.info(f"📍 Starting position: RESUME from last processed ID: {last_id}")

    processed_ids = set()       # minimal in-process dedupe

    while True:
        try:
            entries = redis_client.xread({REDIS_STREAM: last_id}, count=10, block=5000)
            # entries format: [(streamname, [(id, {field: value}), ...])]
            if not entries:
                # no messages
                continue

            for stream_name, messages in entries:
                for message_id, message_kv in messages:
                    logger.info("=" * 80)
                    logger.info(f"📨 Processing Stream Entry ID: {message_id}")
                    
                    # Log entry metadata from stream
                    priority = message_kv.get('priority', 'N/A')
                    group_id = message_kv.get('group_id', 'N/A')
                    msg_id = message_kv.get('message_id', 'N/A')
                    sender_id = message_kv.get('sender_id', 'N/A')
                    
                    logger.info(f"   📋 Priority: {priority} | Group: {group_id} | Message ID: {msg_id} | Sender: {sender_id}")
                    
                    # message_kv is a dict of fields
                    # pick the best field: "message" or "signal" or full dict
                    raw_data = None
                    if "message" in message_kv:
                        raw_data = message_kv["message"]
                    elif "signal" in message_kv:
                        raw_data = message_kv["signal"]
                    else:
                        # message_kv may contain JSON-like fields or single JSON string
                        raw_data = message_kv

                    # Cross-restart dedupe using ZSET and in-process set
                    if message_id in processed_ids:
                        logger.info(f"⏭️  Already processed in THIS session - Skipping")
                        last_id = message_id
                        continue
                    
                    # Check if we should reprocess this signal
                    metadata = get_signal_metadata(message_id)
                    
                    # If entry_filled or monitoring, resume monitoring instead of reprocessing
                    if metadata and metadata.get('state') in ('entry_filled', 'monitoring'):
                        resume_monitoring_for_signal(message_id, metadata)
                        processed_ids.add(message_id)
                        last_id = message_id
                        continue
                    
                    if not should_reprocess_signal(message_id):
                        logger.info(f"⏭️  Signal already completed successfully - Skipping")
                        last_id = message_id
                        continue
                    
                    try:
                        if redis_client.zscore(PROCESSED_ZSET, message_id) is not None:
                            # Check metadata to see if we should reprocess
                            metadata = get_signal_metadata(message_id)
                            if metadata and metadata.get('completion_flag') == 'completed':
                                logger.info(f"⏭️  Found in processed_zset and marked COMPLETED - Skipping")
                                last_id = message_id
                                continue
                            else:
                                logger.info(f"🔄 Found in processed_zset but NOT completed - Will reprocess")
                    except Exception:
                        # If Redis op fails, fall back to in-memory only
                        pass

                    processed_ids.add(message_id)

                    # parse
                    signal = parse_message_to_signal(raw_data)
                    if not signal:
                        logger.error(f"❌ Could not parse signal from {raw_data}")
                        store_signal_metadata(message_id, {}, 'parse_error', 'N/A', None, 'failed', 'failed')
                        last_id = message_id
                        continue

                    logger.info(f"📊 Signal: {signal.get('action')} {signal.get('underlying')} {signal.get('strike')}{signal.get('option_type')}")
                    
                    # Log entry mode clearly
                    entry_mode = signal.get('entry_mode', 'NONE')
                    if entry_mode == 'CMP':
                        logger.info(f"   💰 Entry Mode: CMP (Current Market Price)")
                    elif entry_mode == 'RANGE':
                        logger.info(f"   📏 Entry Mode: RANGE [{signal.get('entry_min')} to {signal.get('entry_max')}]")
                    elif entry_mode == 'EXACT':
                        logger.info(f"   🎯 Entry Mode: EXACT PRICE @ {signal.get('entry_min')}")
                    else:
                        logger.info(f"   ⚠️  Entry Mode: NOT SPECIFIED (will default to CMP)")
                    
                    if PRINT_DEBUG:
                        try:
                            logger.debug(f"   Full signal data:\n{json.dumps(signal, indent=2, sort_keys=True)}")
                        except Exception:
                            logger.debug(f"   Full signal data: {str(signal)}")

                    # validate minimal fields
                    if not signal.get("action") or not signal.get("underlying") or not signal.get("strike") or not signal.get("option_type"):
                        logger.error("❌ Signal missing required fields (action/underlying/strike/option_type)")
                        store_signal_metadata(message_id, signal, 'validation_error', 'N/A', None, 'failed', 'failed')
                        last_id = message_id
                        continue

                    # Decide CMP immediate or WebSocket-based monitoring
                    cmp_immediate = (entry_mode == 'CMP') or (
                        not signal.get('entry_min') and not signal.get('entry_max') and not signal.get('price')
                    )

                    if cmp_immediate:
                        logger.info("⚡ CMP mode detected - placing immediate MARKET order (no WebSocket wait)")

                        # Place immediate MARKET order
                        exec_resp = place_option_order(client, signal)

                        # Parse response shape safely
                        is_error = False
                        openalgo_status = "unknown"
                        order_id = None
                        broker_status = "pending"

                        if not exec_resp:
                            is_error = True
                        elif isinstance(exec_resp, dict):
                            openalgo_status = str(exec_resp.get("status", "unknown")).lower()
                            if openalgo_status in ("error", "fail", "failed"):
                                is_error = True
                            data = exec_resp.get("data", {}) if isinstance(exec_resp.get("data", {}), dict) else {}
                            order_id = data.get("order_id") or data.get("orderid") or exec_resp.get("order_id")
                            broker_status = str(data.get("status") or exec_resp.get("broker_status") or "pending").lower()
                        else:
                            # Unexpected type
                            is_error = True

                        if is_error:
                            logger.error("❌ Immediate CMP order failed or returned error - falling back to WebSocket entry monitoring")

                            # Fall back to existing WebSocket-driven entry path (original logic preserved)
                            logger.info("─" * 80)
                            logger.info(f"✅ Signal queued for entry monitoring")

                            # Mark as entry_watching (not entry_pending!)
                            store_signal_metadata(
                                message_id, signal,
                                'pending_entry', 'watching', None,
                                'watching',
                                'entry_watching'
                            )

                            try:
                                from core import signal_store

                                # Determine thresholds per spec
                                targets = signal.get("targets") or []
                                target_price = None
                                if isinstance(targets, list) and targets:
                                    target_price = min(float(x) for x in targets)

                                entry_price = None
                                if signal.get("price"):
                                    entry_price = float(signal.get("price"))
                                elif signal.get("entry_min") and signal.get("entry_max"):
                                    entry_price = min(float(signal["entry_min"]), float(signal["entry_max"]))

                                sl = signal.get("stoploss")
                                if sl is None and entry_price is not None:
                                    if signal.get("action") == "BUY":
                                        sl = round(entry_price * 0.8, 2)
                                    else:
                                        sl = round(entry_price * 1.2, 2)

                                # Resolve symbol
                                symbol, exchange, lotsize = resolve_symbol_and_lotsize(signal)
                                if not symbol:
                                    # Fallback to a best-effort symbol
                                    underlying = signal.get("underlying", "")
                                    strike = signal.get("strike", "")
                                    opt_type = signal.get("option_type", "")
                                    symbol = f"{underlying}{strike}{opt_type}"
                                    exchange = map_option_exchange_from_underlying(underlying or "NFO")
                                    lotsize = LOT_SIZES.get((underlying or "NIFTY").upper(), 1)

                                # Determine quantity
                                lots = signal.get("lots", 1)
                                if not isinstance(lots, (int, float)):
                                    lots = 1
                                lots = int(lots)

                                quantity = signal.get("quantity")
                                if quantity is None:
                                    quantity = lots * int(lotsize)
                                else:
                                    quantity = int(quantity)

                                product = signal.get("product", "NRML")

                                logger.info("🔍 Preparing signal for entry monitoring via WebSocket...")
                                logger.info(f"   Symbol: {exchange}:{symbol}")
                                logger.info(f"   Quantity: {quantity}")

                                if signal.get("entry_min") and signal.get("entry_max"):
                                    logger.info(f"   Entry Range: {signal.get('entry_min')} to {signal.get('entry_max')}")
                                    logger.info("   ⏳ Price watcher will place MARKET order when LTP is within entry range")
                                else:
                                    logger.info("   Entry Mode: CMP (Current Market Price)")
                                    logger.info("   📍 Price watcher will place MARKET order immediately at current LTP")

                                logger.info(f"   Stop Loss: {sl or 'N/A'}")
                                logger.info(f"   Target: {target_price or 'N/A'}")

                                signal_id = message_id
                                signal_data = {
                                    "symbol": symbol,
                                    "exchange": exchange,
                                    "side": signal.get("action"),
                                    "quantity": quantity,
                                    "product": product,
                                    "entry_min": signal.get("entry_min", ""),
                                    "entry_max": signal.get("entry_max", ""),
                                    "entry_price": entry_price or "",
                                    "stoploss": sl or "",
                                    "target": target_price or "",
                                    "entry_order_id": "",
                                    "entry_confirmed": "watching",
                                    "filled_quantity": "",
                                    "average_price": "",
                                    "sl_order_id": "",
                                    "target_order_id": "",
                                    "exit_order_id": "",
                                    "exit_reason": "",
                                    "completed": "false"
                                }
                                signal_store.add_signal(signal_id, signal_data)

                                logger.info(f"✅ Signal added to entry monitoring queue")
                                logger.info(f"   Signal ID: {signal_id}")
                                logger.info(f"   🔍 Price watcher will track: {exchange}:{symbol}")
                                logger.info(f"   🔴 WebSocket will monitor LTP and place order when threshold crossed")

                                update_signal_state(message_id, 'entry_watching')

                            except Exception:
                                logger.exception("⚠️ Failed to setup entry monitoring:")
                                store_signal_metadata(message_id, signal, 'error', 'unknown', None, 'failed', 'failed')

                        else:
                            # Success path: Record and begin exit monitoring
                            logger.info("✅ Immediate CMP order placed via OpenAlgo")

                            # Resolve symbol and quantity for monitoring
                            symbol, exchange, lotsize = resolve_symbol_and_lotsize(signal)
                            if not symbol:
                                underlying = signal.get("underlying", "")
                                strike = signal.get("strike", "")
                                opt_type = signal.get("option_type", "")
                                symbol = f"{underlying}{strike}{opt_type}"
                                exchange = map_option_exchange_from_underlying(underlying or "NFO")
                                lotsize = LOT_SIZES.get((underlying or "NIFTY").upper(), 1)

                            lots = signal.get("lots", 1)
                            if not isinstance(lots, (int, float)):
                                lots = 1
                            lots = int(lots)

                            quantity = signal.get("quantity")
                            if quantity is None:
                                quantity = lots * int(lotsize)
                            else:
                                quantity = int(quantity)

                            # Determine exit thresholds
                            targets = signal.get("targets") or []
                            target_price = None
                            if isinstance(targets, list) and targets:
                                target_price = min(float(x) for x in targets)

                            sl = signal.get("stoploss")
                            entry_price = signal.get("price")
                            if entry_price is None and signal.get("entry_min") and signal.get("entry_max"):
                                entry_price = min(float(signal["entry_min"]), float(signal["entry_max"]))

                            # Default SL from entry if provided and SL missing
                            if sl is None and entry_price is not None:
                                if signal.get("action") == "BUY":
                                    sl = round(float(entry_price) * 0.8, 2)
                                else:
                                    sl = round(float(entry_price) * 1.2, 2)

                            # Store metadata as entry_pending or entry_filled
                            completion_flag = 'pending'
                            state_val = 'entry_pending'
                            if broker_status in ("complete", "filled", "done", "success"):
                                state_val = 'entry_filled'
                                completion_flag = 'pending'

                            store_signal_metadata(
                                message_id,
                                signal,
                                openalgo_status,
                                broker_status,
                                order_id,
                                completion_flag,
                                state_val
                            )

                            # Add to signal_store for exit monitoring
                            try:
                                from core import signal_store
                                product = signal.get("product", "NRML")
                                entry_confirmed = "true" if broker_status in ("complete", "filled", "done", "success") else "pending"
                                signal_store.add_signal(
                                    message_id,
                                    {
                                        "symbol": symbol,
                                        "exchange": exchange,
                                        "side": signal.get("action"),
                                        "quantity": quantity,
                                        "product": product,
                                        "entry_min": "",
                                        "entry_max": "",
                                        "entry_price": entry_price or "",
                                        "stoploss": sl or "",
                                        "target": target_price or "",
                                        "entry_order_id": order_id or "",
                                        "entry_confirmed": entry_confirmed,
                                        "filled_quantity": "",
                                        "average_price": "",
                                        "sl_order_id": "",
                                        "target_order_id": "",
                                        "exit_order_id": "",
                                        "exit_reason": "",
                                        "completed": "false"
                                    }
                                )

                                logger.info("📡 Price watcher will now monitor EXITS (SL/Target)")
                                update_signal_state(message_id, 'monitoring')
                            except Exception:
                                logger.exception("⚠️ Failed to add signal for exit monitoring:")
                                update_signal_state(message_id, state_val)

                    else:
                        # Original WebSocket-based entry monitoring path
                        logger.info("� Skipping immediate order placement - will monitor entry via WebSocket")
                        logger.info("   ⏳ Waiting for LTP to cross entry threshold...")

                        # Store signal for price_watcher to monitor
                        exec_resp = None
                        openalgo_status = "pending_entry"
                        order_id = None

                        # Store signal for entry monitoring (no order placed yet)
                        logger.info("─" * 80)
                        logger.info(f"✅ Signal queued for entry monitoring")

                        # Mark as entry_watching (not entry_pending!)
                        store_signal_metadata(
                            message_id, signal,
                            'pending_entry', 'watching', None,  # No order_id yet
                            'watching',  # completion_flag
                            'entry_watching'  # state
                        )

                        try:
                            # Add to signal_store for price_watcher monitoring
                            from core import signal_store

                            # Determine thresholds per spec
                            # target: choose minimum from targets
                            targets = signal.get("targets") or []
                            target_price = None
                            if isinstance(targets, list) and targets:
                                target_price = min(float(x) for x in targets)

                            # entry price: from signal (entry_min or price)
                            entry_price = None
                            if signal.get("price"):
                                entry_price = float(signal.get("price"))
                            elif signal.get("entry_min") and signal.get("entry_max"):
                                entry_price = min(float(signal["entry_min"]), float(signal["entry_max"]))

                            # stoploss: if provided; else fallback 20% from entry
                            sl = signal.get("stoploss")
                            if sl is None and entry_price is not None:
                                if signal.get("action") == "BUY":
                                    sl = round(entry_price * 0.8, 2)
                                else:
                                    sl = round(entry_price * 1.2, 2)

                            # Resolve symbol using our existing logic
                            symbol, exchange, lotsize = resolve_symbol_and_lotsize(signal)
                            if not symbol:
                                logger.error("❌ Could not resolve symbol from signal data")
                                store_signal_metadata(message_id, signal, 'error', 'symbol_resolution_failed', None, 'failed', 'failed')
                                last_id = message_id
                                continue

                            # Determine quantity
                            lots = signal.get("lots", 1)
                            if not isinstance(lots, (int, float)):
                                lots = 1
                            lots = int(lots)

                            quantity = signal.get("quantity")
                            if quantity is None:
                                quantity = lots * lotsize
                            else:
                                quantity = int(quantity)

                            product = signal.get("product", "NRML")

                            logger.info("🔍 Preparing signal for entry monitoring via WebSocket...")
                            logger.info(f"   Symbol: {exchange}:{symbol}")
                            logger.info(f"   Quantity: {quantity}")

                            # Log entry mode (CMP or range)
                            if signal.get("entry_min") and signal.get("entry_max"):
                                logger.info(f"   Entry Range: {signal.get('entry_min')} to {signal.get('entry_max')}")
                                logger.info("   ⏳ Price watcher will place MARKET order when LTP is within entry range")
                            else:
                                logger.info("   Entry Mode: CMP (Current Market Price)")
                                logger.info("   📍 Price watcher will place MARKET order immediately at current LTP")

                            logger.info(f"   Stop Loss: {sl or 'N/A'}")
                            logger.info(f"   Target: {target_price or 'N/A'}")

                            # Add signal to signal_store for WebSocket-based entry AND exit monitoring
                            signal_id = message_id  # Use Redis message_id as signal_id
                            signal_data = {
                                "symbol": symbol,
                                "exchange": exchange,
                                "side": signal.get("action"),  # BUY or SELL
                                "quantity": quantity,
                                "product": product,
                                "entry_min": signal.get("entry_min", ""),  # Pass entry range to price_watcher
                                "entry_max": signal.get("entry_max", ""),  # Pass entry range to price_watcher
                                "entry_price": entry_price or "",
                                "stoploss": sl or "",
                                "target": target_price or "",
                                "entry_order_id": "",  # Will be filled when entry order placed
                                "entry_confirmed": "watching",  # Special state: watching for entry
                                "filled_quantity": "",
                                "average_price": "",
                                "sl_order_id": "",
                                "target_order_id": "",
                                "exit_order_id": "",
                                "exit_reason": "",
                                "completed": "false"
                            }
                            signal_store.add_signal(signal_id, signal_data)

                            logger.info(f"✅ Signal added to entry monitoring queue")
                            logger.info(f"   Signal ID: {signal_id}")
                            logger.info(f"   🔍 Price watcher will track: {exchange}:{symbol}")
                            logger.info(f"   🔴 WebSocket will monitor LTP and place order when threshold crossed")

                            # Update state to entry_watching
                            update_signal_state(message_id, 'entry_watching')

                        except Exception:
                            logger.exception("⚠️ Failed to setup entry monitoring:")
                            store_signal_metadata(message_id, signal, 'error', 'unknown', None, 'failed', 'failed')

                    # update last id to acknowledge progress and record processed id for cross-restart dedupe
                    last_id = message_id
                    try:
                        now_ts = int(time.time())
                        redis_client.zadd(PROCESSED_ZSET, {message_id: now_ts})
                        redis_client.set(LAST_ID_KEY, message_id)
                        # Trim ZSET size if too large
                        zcount = redis_client.zcard(PROCESSED_ZSET)
                        if isinstance(zcount, int) and zcount > PROCESSED_ZSET_MAX:
                            # remove oldest extras
                            redis_client.zremrangebyrank(PROCESSED_ZSET, 0, zcount - PROCESSED_ZSET_MAX - 1)
                    except Exception:
                        pass
                    
                    logger.info("=" * 80)

        except KeyboardInterrupt:
            logger.info("🛑 Stopping consumer.")
            break
        except Exception as e:
            logger.exception("❌ Main loop error:")
            time.sleep(2)


if __name__ == "__main__":
    start_stream_consumer()
