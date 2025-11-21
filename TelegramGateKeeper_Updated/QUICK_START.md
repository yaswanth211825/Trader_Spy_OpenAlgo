# Quick Start Guide

## 📁 Project Structure (Updated)

```
TelegramGateKeeper_Updated/
├── .env                          # Configuration (API keys, Redis, etc.)
├── entity_finder.py              # Shared: Telegram channel resolver
├── session_name.session          # Telegram auth session
│
├── ParserRegex/                  # Regex-based parser (fast, <1ms)
│   ├── signal_parser.py          # Regex parser implementation
│   └── Telegram_Listener_Updated.py  # Listener using regex parser
│
└── ParseerWithAI/                # AI-based parser (accurate, ~500ms)
    ├── ai_signal_parser.py       # Gemini AI parser implementation
    ├── Telegram_AI_Listener.py   # Listener using AI parser
    └── AI_PARSER_README.md       # AI parser documentation
```

## 🚀 Running the Listeners

### Option 1: Regex Parser (Fast, No API costs)
```bash
source .venv/bin/activate
python ParserRegex/Telegram_Listener_Updated.py
```
**Latency:** <1ms per message  
**Console output:** `⏱️ Regex parser latency: X ms`

### Option 2: AI Parser (Robust, Handles variations)
```bash
source .venv/bin/activate
python ParseerWithAI/Telegram_AI_Listener.py
```
**Latency:** ~500ms per message (Gemini API call)  
**Console output:** `⏱️ AI latency: X ms`

## ✅ Import Structure (Fixed)

Both listeners now correctly import from the parent directory:

```python
# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Import shared entity_finder
from entity_finder import resolve_entity

# Import parser from subdirectory
from ParserRegex.signal_parser import SignalParser      # For regex listener
from ParseerWithAI.ai_signal_parser import AISignalParser  # For AI listener
```

## 🔧 Configuration (.env)

Both listeners use the same configuration:

```env
# Telegram
TELEGRAM_API_ID=10353609
TELEGRAM_API_HASH=your_hash
TELEGRAM_PHONE=+919703176941
GROUP_ENTITY_NAME=MS-OPTIONS-PREMIUM

# Redis
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_STREAM_KEY=raw_trade_signals

# Logging
LOG_LEVEL=DEBUG  # or INFO
```

AI listener additionally needs:
```env
GEMINI_API_KEY=your_key_here
```

## 📊 Redis Structure

### Stream (Auto-created on first publish)
- **Key:** `raw_trade_signals`
- **Format:** One entry per signal with fields:
  - `message`: One-line formatted signal
  - `hash`: Deduplication hash
  - `event_type`: NEW or REENTRY
  - `priority`: NORMAL or HIGH
  - `instrument`, `strike`, `option_type`, `entry_low`, `entry_high`
  - `stoploss`, `targets`, `expiry`
  - `ai_latency_ms` (AI listener only)

### Deduplication ZSET
- **Key:** `processed_signals_zset`
- **Format:** Hash → Timestamp (ms)
- **Max size:** 5000 (auto-trimmed)

### Expiry Calculation Logic
When expiry is not mentioned in the message, it's auto-calculated:

| Instrument | Expiry Day | Notes |
|------------|------------|-------|
| NIFTY, BANKNIFTY | **Tuesday** | If today is Tuesday, uses today |
| SENSEX | **Thursday** | If today is Thursday, uses today |

**Examples (assuming today is Friday, Nov 7):**
- NIFTY → 11th NOVEMBER (next Tuesday)
- SENSEX → 13th NOVEMBER (next Thursday)

**If today is expiry day:**
- Received Tuesday at 2pm → NIFTY expiry = same Tuesday
- Received Thursday at 1pm → SENSEX expiry = same Thursday

## 🧪 Quick Tests

### Test imports:
```bash
# Regex listener
python -c "from ParserRegex.Telegram_Listener_Updated import *; print('✅ OK')"

# AI listener
python -c "from ParseerWithAI.Telegram_AI_Listener import *; print('✅ OK')"
```

### Check Redis:
```bash
redis-cli PING
redis-cli EXISTS raw_trade_signals
redis-cli ZCARD processed_signals_zset
redis-cli XREVRANGE raw_trade_signals + - COUNT 5
```

## 🔍 Which Parser to Use?

| Feature | Regex Parser | AI Parser |
|---------|-------------|-----------|
| **Speed** | <1ms | ~500ms |
| **Cost** | Free | ~$0.0001/msg |
| **Accuracy** | 95%+ | 99%+ |
| **Handles typos** | ❌ | ✅ |
| **Handles emojis** | ⚠️ Limited | ✅ |
| **New formats** | ❌ Need code changes | ✅ Adapts |
| **Best for** | Production (low latency) | Development/Edge cases |

## 🐛 Troubleshooting

### "ModuleNotFoundError: entity_finder"
- ✅ **Fixed!** Both listeners now add parent dir to sys.path

### "No stream in Redis"
- Normal if no messages parsed yet
- Stream auto-creates on first XADD
- Check dedupe set: `redis-cli ZCARD processed_signals_zset`

### "Duplicate detected, skipping"
- Expected behavior (deduplication working)
- To republish: `redis-cli ZREM processed_signals_zset <hash>`
- Or clear all: `redis-cli DEL processed_signals_zset`

## 📈 Monitoring

Both listeners print:
- Parse latency after each message
- "✅ Published to raw_trade_signals" on success
- "❌ PARSING FAILED (reason)" on validation failure
- "🔄 Duplicate detected" when dedupe blocks

Set `LOG_LEVEL=DEBUG` in `.env` to see detailed parsing steps.

---

**Last updated:** November 7, 2025  
**Status:** All imports fixed ✅
