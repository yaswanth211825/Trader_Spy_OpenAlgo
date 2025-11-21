from dotenv import load_dotenv
import os
import sys
import asyncio
import re
import logging
from telethon import TelegramClient, events
from telethon.tl.types import Channel, Chat

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from entity_finder import EntityFinder, resolve_entity
from ParserRegex.signal_parser import SignalParser

import time
import redis.asyncio as redis
import json
import traceback # Import for detailed error logging

# --- Configuration ---
load_dotenv()
TELEGRAM_API_ID = int(os.getenv("TELEGRAM_API_ID", "0"))
TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH")
TELEGRAM_PHONE = os.getenv("TELEGRAM_PHONE")
# Default search term to locate the target channel/group. Override with env var GROUP_ENTITY_NAME if desired.
# Private channels may have emojis or extra symbols in their visible title; the finder normalizes titles.
GROUP_ENTITY_NAME = os.getenv("GROUP_ENTITY_NAME", "MS-OPTIONS-PREMIUM")
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_STREAM_KEY = os.getenv("REDIS_STREAM_KEY", "raw_trade_signals")

# Configure basic logging for visibility (allow override with LOG_LEVEL env var)
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(level=getattr(logging, LOG_LEVEL, logging.INFO),
                    format='%(asctime)s - %(levelname)s - %(message)s')

# Regex for robust filtering: looks for common trading terms with BUY or SELL
# Example: "BUY NIFTY 21500CE" or "SELL BANKNIFTY OPTION"
SIGNAL_REGEX = re.compile(r'\b(buy|sell|long|short|ce|pe|sensex|nifty)\b', re.IGNORECASE)
redis_client = None # Global variable to hold the Redis connection

async def connect_to_redis():
    """Establishes an asynchronous, persistent connection to Redis."""
    global redis_client
    try:
        # Use decode_responses=True so we get strings back (easier to log and push fields)
        redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
        await redis_client.ping()
        logging.info("✅ Redis connection established and ping successful.")
        return redis_client
    except Exception as e:
        logging.critical(f"❌ FATAL: Failed to connect to Redis at {REDIS_HOST}:{REDIS_PORT}. Trading cannot proceed. Error: {e}")
        return None

async def main():
    if not all([TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_PHONE]):
        logging.critical("Missing TELEGRAM_API_ID, HASH, or PHONE in environment variables.")
        return

    # 1. Initialize Redis Connection
    r = await connect_to_redis()
    if not r:
        return

    # 2. Initialize Telegram Client
    client = TelegramClient('session_name', TELEGRAM_API_ID, TELEGRAM_API_HASH)
    try:
        await client.start(phone=TELEGRAM_PHONE)
        logging.info("✅ Telegram client connected.")
    except Exception as e:
        logging.critical(f"❌ Error starting Telegram client: {e}")
        return

    # 3. Discover dialogs (channels/groups) and select the target entity
    # The EntityFinder and resolve_entity have been moved to entity_finder.py and are imported above.

    try:
        logging.debug(f"Resolving group using GROUP_ENTITY_NAME='{GROUP_ENTITY_NAME}'")
        group = await resolve_entity(client, GROUP_ENTITY_NAME)
        if not group:
            logging.critical(f"No entity resolved for '{GROUP_ENTITY_NAME}'. Exiting.")
            await client.disconnect()
            return
        logging.info(f"Monitoring group: {getattr(group, 'title', str(GROUP_ENTITY_NAME))} ({group.id})")
    except Exception as e:
        logging.critical(f"❌ Could not find or access group '{GROUP_ENTITY_NAME}'. Check name and bot access. Error: {e}")
        logging.critical(traceback.format_exc())
        await client.disconnect()
        return

    # Setup parser and Redis dedupe keys
    parser = SignalParser()
    DEDUPE_ZSET = os.getenv("REDIS_DEDUPE_KEY", "processed_signals_zset")
    MAX_DEDUPE = int(os.getenv("REDIS_MAX_DEDUPE", "5000"))

    @client.on(events.NewMessage(chats=group))
    async def signal_handler(event):
        """Processes new messages from the target group."""
        message_text = event.message.text
        if not message_text:
            return

        # quick regex filter to skip irrelevant chatter
        if not SIGNAL_REGEX.search(message_text):
            logging.debug("Message did not match signal regex; skipping")
            return

        try:
            # Capture validation output to detect missing fields
            import io
            import sys
            
            # Measure parse latency and temporarily redirect stdout to capture validation messages
            old_stdout = sys.stdout
            sys.stdout = validation_capture = io.StringIO()

            t0 = time.perf_counter()
            signal = parser.parse(message_text)
            parse_ms = (time.perf_counter() - t0) * 1000.0
            
            # Restore stdout and get validation message
            sys.stdout = old_stdout
            validation_msg = validation_capture.getvalue().strip()
            
            # Print parser latency to console
            try:
                print(f"⏱️ Regex parser latency: {parse_ms:.0f} ms")
                logging.info(f"⏱️ Regex parser latency: {parse_ms:.0f} ms")
            except Exception:
                pass

            if not signal:
                # Check if validation failed (message contains "Signal inaccurate")
                if "Signal inaccurate" in validation_msg:
                    # Extract what's missing from the validation message
                    # Format: "Signal inaccurate (stoploss/target missing)"
                    missing_info = validation_msg.replace("Signal inaccurate", "").strip()
                    logging.warning(f"❌ Parsing failed {missing_info} - Message skipped")
                    print(f"❌ PARSING FAILED {missing_info}")
                else:
                    logging.debug("Parser returned no signal for message; skipping")
                return

            # Debug visibility: log exactly what we parsed and will publish
            try:
                logging.debug({
                    'one_line': signal.to_one_line(),
                    'action': getattr(signal, 'action', ''),
                    'instrument': getattr(signal, 'instrument', ''),
                    'strike': getattr(signal, 'strike', ''),
                    'option_type': getattr(signal, 'option_type', ''),
                    'entry_price': getattr(signal, 'entry_price', None),
                    'stoploss': getattr(signal, 'stoploss', None),
                    'targets': getattr(signal, 'targets', []),
                    'expiry': getattr(signal, 'expiry', ''),
                    'event_type': getattr(signal, 'event_type', 'NEW'),
                    'hash': getattr(signal, 'signal_hash', '')
                })
            except Exception:
                pass

            # Try persistent dedupe using a Redis sorted set (ZADD NX)
            now_ms = int(time.time() * 1000)
            try:
                added = await r.zadd(DEDUPE_ZSET, {signal.signal_hash: now_ms}, nx=True)
            except Exception as e:
                logging.error(f"Error checking dedupe zset: {e}")
                added = 1  # be optimistic if Redis dedupe check fails

            if added == 0:
                logging.info(f"Duplicate signal (redis) detected, skipping: {signal.to_one_line()}")
                return

            # Trim zset to keep it bounded
            try:
                count = await r.zcard(DEDUPE_ZSET)
                if count > MAX_DEDUPE:
                    # remove oldest entries
                    remove_count = int(count - MAX_DEDUPE)
                    await r.zremrangebyrank(DEDUPE_ZSET, 0, remove_count - 1)
            except Exception:
                logging.debug("Could not trim dedupe zset; continuing")

            # Prepare payload for Redis stream
            cleaned = signal.to_one_line()
            # Include structured fields for downstream consumers in addition to the one-line message
            stream_payload = {
                'timestamp': str(int(time.time())),
                'message': cleaned,
                'hash': signal.signal_hash,
                'event_type': getattr(signal, 'event_type', 'NEW'),
                'priority': 'HIGH' if getattr(signal, 'event_type', 'NEW') == 'REENTRY' else 'NORMAL',
                'instrument': getattr(signal, 'instrument', ''),
                'strike': getattr(signal, 'strike', ''),
                'option_type': getattr(signal, 'option_type', ''),
                'entry_low': str(int(signal.entry_price[0])) if getattr(signal, 'entry_price', None) else '',
                'entry_high': str(int(signal.entry_price[1])) if getattr(signal, 'entry_price', None) else '',
                'stoploss': str(int(getattr(signal, 'stoploss'))) if getattr(signal, 'stoploss', None) is not None else '',
                'targets': "/".join(str(int(t)) for t in getattr(signal, 'targets', []) ) if getattr(signal, 'targets', None) else '',
                'expiry': getattr(signal, 'expiry', ''),
                'group_id': str(group.id),
                'message_id': str(event.message.id),
                'sender_id': str(event.message.sender_id or '')
            }

            try:
                msgid = await r.xadd(REDIS_STREAM_KEY, stream_payload)
                logging.info(f"✅ Published to Stream: {REDIS_STREAM_KEY}. Redis ID: {msgid}")
            except Exception as e:
                logging.error(f"❌ CRITICAL: Failed to publish signal to Redis. Error: {e}")
                logging.error(f"Raw Message: {message_text}")
                logging.error(traceback.format_exc())

        except Exception as e:
            logging.error(f"Unexpected error parsing/handling message: {e}")
            logging.error(traceback.format_exc())

    logging.info("🚀 Telegram Gateway running... Waiting for signals.")
    await client.run_until_disconnected()

if __name__ == '__main__':
    try:
        # We need a longer timeout for the authentication process
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Gateway shutting down gracefully.")
    except Exception as e:
        logging.critical(f"An unhandled fatal error occurred in the gateway: {e}")
        logging.critical(traceback.format_exc())