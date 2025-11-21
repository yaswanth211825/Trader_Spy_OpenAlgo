"""
AI-Powered Telegram Signal Listener
Uses Google Gemini API for robust signal parsing
"""
from dotenv import load_dotenv
import os
import sys
import asyncio
import logging
from telethon import TelegramClient, events

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from entity_finder import resolve_entity
from ParseerWithAI.ai_signal_parser import AISignalParser

import time
import redis.asyncio as redis
import traceback

# --- Configuration ---
load_dotenv()
TELEGRAM_API_ID = int(os.getenv("TELEGRAM_API_ID", "0"))
TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH")
TELEGRAM_PHONE = os.getenv("TELEGRAM_PHONE")
GROUP_ENTITY_NAME = os.getenv("GROUP_ENTITY_NAME", "MS-OPTIONS-PREMIUM")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_STREAM_KEY = os.getenv("REDIS_STREAM_KEY", "raw_trade_signals")

# Configure logging
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format='%(asctime)s - %(levelname)s - %(message)s'
)

redis_client = None

async def connect_to_redis():
    """Establishes persistent Redis connection"""
    global redis_client
    try:
        redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
        await redis_client.ping()
        logging.info("✅ Redis connection established")
        return redis_client
    except Exception as e:
        logging.critical(f"❌ Failed to connect to Redis: {e}")
        return None

async def main():
    if not all([TELEGRAM_API_ID, TELEGRAM_API_HASH, TELEGRAM_PHONE]):
        logging.critical("Missing Telegram credentials in .env")
        return
    
    if not GEMINI_API_KEY:
        logging.critical("Missing GEMINI_API_KEY")
        return
    
    # 1. Connect to Redis
    r = await connect_to_redis()
    if not r:
        return
    
    # 2. Initialize Telegram Client
    client = TelegramClient('session_name', TELEGRAM_API_ID, TELEGRAM_API_HASH)
    try:
        await client.start(phone=TELEGRAM_PHONE)
        logging.info("✅ Telegram client connected")
    except Exception as e:
        logging.critical(f"❌ Error starting Telegram: {e}")
        return
    
    # 3. Resolve target group/channel
    try:
        group = await resolve_entity(client, GROUP_ENTITY_NAME)
        if not group:
            logging.critical(f"Could not find group: {GROUP_ENTITY_NAME}")
            await client.disconnect()
            return
        logging.info(f"📡 Monitoring: {getattr(group, 'title', GROUP_ENTITY_NAME)} ({group.id})")
    except Exception as e:
        logging.critical(f"❌ Error resolving group: {e}")
        await client.disconnect()
        return
    
    # 4. Initialize AI Parser
    parser = AISignalParser(api_key=GEMINI_API_KEY)
    
    # Redis deduplication settings
    DEDUPE_ZSET = os.getenv("REDIS_DEDUPE_KEY", "processed_signals_zset")
    MAX_DEDUPE = int(os.getenv("REDIS_MAX_DEDUPE", "5000"))
    
    @client.on(events.NewMessage(chats=group))
    async def signal_handler(event):
        """
        Event handler for new messages from the target group.
        
        Flow:
        1. Quick regex pre-filter (avoid unnecessary LLM calls)
        2. AI parsing with Gemini (extracts structured data)
        3. Validation (checks stoploss + targets present)
        4. Deduplication (Redis sorted set with hash)
        5. Publish to Redis stream
        """
        message_text = event.message.text
        if not message_text:
            return
        
        # Quick pre-filter: skip if doesn't look like a trading signal
        if not parser.should_process(message_text):
            logging.debug("Message filtered (not a signal)")
            return
        
        try:
            # Parse signal using AI
            signal = parser.parse(message_text)
            
            if not signal:
                # Parser already logged the failure reason
                return
            
            # Print AI latency if available
            try:
                if getattr(signal, 'ai_latency_ms', None) is not None:
                    logging.info(f"⏱️ AI parse latency: {signal.ai_latency_ms:.0f} ms")
            except Exception:
                pass

            # Log parsed signal details
            logging.debug({
                'one_line': signal.to_one_line(),
                'instrument': signal.instrument,
                'strike': signal.strike,
                'option_type': signal.option_type,
                'entry_price': signal.entry_price,
                'stoploss': signal.stoploss,
                'targets': signal.targets,
                'expiry': signal.expiry,
                'event_type': signal.event_type,
                'hash': signal.signal_hash
            })
            
            # Deduplication check
            now_ms = int(time.time() * 1000)
            try:
                added = await r.zadd(DEDUPE_ZSET, {signal.signal_hash: now_ms}, nx=True)
            except Exception as e:
                logging.error(f"Dedupe check failed: {e}")
                added = 1  # Optimistic: allow if dedupe fails
            
            if added == 0:
                logging.info(f"🔄 Duplicate detected, skipping: {signal.to_one_line()}")
                return
            
            # Trim dedupe set to bounded size
            try:
                count = await r.zcard(DEDUPE_ZSET)
                if count > MAX_DEDUPE:
                    remove_count = int(count - MAX_DEDUPE)
                    await r.zremrangebyrank(DEDUPE_ZSET, 0, remove_count - 1)
            except Exception:
                pass
            
            # Prepare Redis stream payload
            cleaned = signal.to_one_line()
            stream_payload = {
                'timestamp': str(int(time.time())),
                'message': cleaned,
                'hash': signal.signal_hash,
                'event_type': signal.event_type,
                'priority': 'HIGH' if signal.event_type == 'REENTRY' else 'NORMAL',
                'action': signal.action,
                'instrument': signal.instrument,
                'strike': signal.strike,
                'option_type': signal.option_type,
                'entry_low': str(int(signal.entry_price[0])) if signal.entry_price else '',
                'entry_high': str(int(signal.entry_price[1])) if signal.entry_price else '',
                'stoploss': str(int(signal.stoploss)) if signal.stoploss is not None else '',
                'targets': "/".join(str(int(t)) for t in signal.targets) if signal.targets else '',
                'expiry': signal.expiry or '',
                'group_id': str(group.id),
                'message_id': str(event.message.id),
                'sender_id': str(event.message.sender_id or '')
            }
            
            # Publish to Redis stream
            try:
                msgid = await r.xadd(REDIS_STREAM_KEY, stream_payload)
                logging.info(f"✅ Published to {REDIS_STREAM_KEY}: {cleaned}")
                logging.info(f"   Redis ID: {msgid}")
                print(f"✅ SIGNAL PUBLISHED: {cleaned}")
            except Exception as e:
                logging.error(f"❌ Failed to publish to Redis: {e}")
                logging.error(f"Raw message: {message_text}")
                logging.error(traceback.format_exc())
        
        except Exception as e:
            logging.error(f"Unexpected error in handler: {e}")
            logging.error(traceback.format_exc())
    
    logging.info("🚀 AI-Powered Telegram Gateway running...")
    logging.info("   Pre-filtering messages with regex")
    logging.info("   Parsing signals with Gemini AI")
    logging.info("   Publishing to Redis stream")
    await client.run_until_disconnected()

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("🛑 Gateway shutting down")
    except Exception as e:
        logging.critical(f"Fatal error: {e}")
        logging.critical(traceback.format_exc())
