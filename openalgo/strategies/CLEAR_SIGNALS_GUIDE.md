# How to Clear In-Memory Signals Before Live Trading

## Problem
You have signals stored in Redis from testing/development that will execute tomorrow when you turn on live mode.

## Solution
Use the `clear_signals.py` utility script to clean up all pending signals before going live.

## Quick Start

### 1. Check what signals exist (Dry Run - Safe)
```bash
cd /Users/yash_2111825/Downloads/OPenAlgo/openalgo/strategies
python3 clear_signals.py --dry-run
```
This will show you:
- Active signals in signal_store
- Signal metadata
- Processed signals tracking
- Stream messages (if any)

### 2. Clear only signals (Recommended - keeps stream history)
```bash
python3 clear_signals.py
```
This clears:
- ✅ Active signals (`signal:*`)
- ✅ Signal metadata (`signal_metadata:*`)
- ✅ Processed signals tracking (`processed_signals_zset`)
- ✅ Last processed ID watermark
- ❌ Stream messages (kept for history)

### 3. Clear signals AND stream (Complete wipe)
```bash
python3 clear_signals.py --clear-stream
```
This clears everything including the raw stream messages.

## What Gets Cleared

### Option 1: `python3 clear_signals.py` (Safe)
- **signal:*** → All active/pending orders being monitored
- **signal_metadata:*** → Metadata about processed signals
- **processed_signals_zset** → Deduplication tracking
- **processed_signals:last_id** → Stream resume watermark
- **Stream messages** → ❌ NOT cleared (kept for audit trail)

### Option 2: `python3 clear_signals.py --clear-stream` (Full wipe)
- Everything from Option 1 PLUS:
- **raw_trade_signals** → All stream messages deleted

## When to Use

**Before going live tomorrow:**
```bash
# 1. First, check what you have
python3 clear_signals.py --dry-run

# 2. Clear signals (recommended)
python3 clear_signals.py

# 3. Verify cleanup
python3 clear_signals.py --dry-run
```

**After a testing session:**
```bash
# Keep stream for history, clear only signals
python3 clear_signals.py
```

**Complete reset (fresh start):**
```bash
# Nuclear option - clear everything
python3 clear_signals.py --clear-stream
```

## Manual Redis Commands (Alternative)

If you prefer direct Redis commands:

```bash
# Connect to redis-cli
redis-cli

# Delete all active signals
KEYS signal:*
# Then for each key: DEL signal:xyz

# Delete all signal metadata
KEYS signal_metadata:*
# Then for each key: DEL signal_metadata:xyz

# Delete processed signals tracking
DEL processed_signals_zset
DEL processed_signals:last_id

# Delete stream (optional)
DEL raw_trade_signals
```

## Safety Notes

1. **Dry run first**: Always run with `--dry-run` to see what will be deleted
2. **Stream history**: By default, stream messages are kept for audit trail
3. **No undo**: Once deleted, signals cannot be recovered
4. **Stop bot first**: Ideally stop `redis_trader.py` before cleanup
5. **Price watcher**: Signals are also monitored by price_watcher - cleanup removes them from there too

## Verification

After cleanup, verify all is clear:

```bash
# Should show 0 signals
python3 clear_signals.py --dry-run

# Or check Redis directly
redis-cli
> KEYS signal:*
(empty array)
> KEYS signal_metadata:*
(empty array)
```

## What Happens After Cleanup?

When you restart `redis_trader.py`:
- ✅ Fresh start with no pending signals
- ✅ Will process new signals from stream (based on `REDIS_START_FROM` env var)
- ✅ No risk of executing old test signals
- ✅ Stream position can be controlled:
  - `REDIS_START_FROM=new` → Only new messages (recommended for live)
  - `REDIS_START_FROM=resume` → Resume from last processed (default)
  - `REDIS_START_FROM=0` → Process all from beginning

## Recommended Workflow for Tomorrow

```bash
# Tonight (before sleep):
cd /Users/yash_2111825/Downloads/OPenAlgo/openalgo/strategies

# 1. Check what's in memory
python3 clear_signals.py --dry-run

# 2. Clear all test signals
python3 clear_signals.py

# 3. Verify clean
python3 clear_signals.py --dry-run

# Tomorrow morning (before market open):
# 4. Update .env to only process NEW signals
echo "REDIS_START_FROM=new" >> .env

# 5. Start bot
python3 redis_trader.py

# Now only fresh signals from tomorrow onwards will be processed!
```

## Environment Variables

Control stream processing behavior in `.env`:

```bash
# Only new messages (recommended for going live)
REDIS_START_FROM=new

# Resume from last processed
REDIS_START_FROM=resume

# Process all from beginning (dangerous for live!)
REDIS_START_FROM=0
```
