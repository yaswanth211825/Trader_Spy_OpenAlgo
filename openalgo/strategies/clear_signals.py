#!/usr/bin/env python3
"""
Clear All In-Memory Signals
----------------------------
Use this script to clear all pending/active signals from Redis before going live.

This clears:
1. Active signals in signal_store (signal:*)
2. Signal metadata (signal_metadata:*)
3. Processed signals tracking (processed_signals_zset)
4. Last processed ID watermark (processed_signals:last_id)
5. Optionally: Redis stream messages (raw_trade_signals)

Usage:
    # Clear only signals (keep stream messages for history)
    python3 clear_signals.py

    # Clear signals AND stream messages
    python3 clear_signals.py --clear-stream

    # Dry run (show what would be deleted without deleting)
    python3 clear_signals.py --dry-run
"""

import os
import sys
import argparse
from dotenv import load_dotenv

# Load environment
load_dotenv()

try:
    import redis
except Exception as e:
    print("❌ Error: redis-py not installed. Run: pip install redis")
    sys.exit(1)

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_STREAM = os.getenv("REDIS_STREAM_NAME", "raw_trade_signals")
PROCESSED_ZSET = os.getenv("PROCESSED_SIGNALS_ZSET", "processed_signals_zset")
LAST_ID_KEY = os.getenv("LAST_PROCESSED_ID_KEY", "processed_signals:last_id")

# Connect to Redis
try:
    redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)
    redis_client.ping()
    print(f"✅ Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
except Exception as e:
    print(f"❌ Failed to connect to Redis: {e}")
    sys.exit(1)


def count_keys_by_pattern(pattern):
    """Count keys matching a pattern"""
    keys = list(redis_client.keys(pattern))
    return len(keys), keys


def clear_signals(dry_run=False):
    """Clear all active signals from signal_store"""
    count, keys = count_keys_by_pattern("signal:*")
    
    if count == 0:
        print("✅ No active signals found in signal_store")
        return
    
    print(f"\n📊 Found {count} active signals:")
    for key in keys[:10]:  # Show first 10
        data = redis_client.hgetall(key)
        signal_id = key.split(":", 1)[1]
        symbol = data.get("symbol", "N/A")
        side = data.get("side", "N/A")
        completed = data.get("completed", "false")
        print(f"   • {signal_id}: {side} {symbol} (completed: {completed})")
    
    if count > 10:
        print(f"   ... and {count - 10} more")
    
    if not dry_run:
        deleted = redis_client.delete(*keys)
        print(f"✅ Deleted {deleted} active signals")
    else:
        print(f"🔍 DRY RUN: Would delete {count} signals")


def clear_signal_metadata(dry_run=False):
    """Clear all signal metadata"""
    count, keys = count_keys_by_pattern("signal_metadata:*")
    
    if count == 0:
        print("✅ No signal metadata found")
        return
    
    print(f"\n📊 Found {count} signal metadata records:")
    for key in keys[:5]:  # Show first 5
        data = redis_client.hgetall(key)
        msg_id = key.split(":", 1)[1]
        summary = data.get("signal_summary", "N/A")
        state = data.get("state", "N/A")
        print(f"   • {msg_id}: {summary} (state: {state})")
    
    if count > 5:
        print(f"   ... and {count - 5} more")
    
    if not dry_run:
        deleted = redis_client.delete(*keys)
        print(f"✅ Deleted {deleted} metadata records")
    else:
        print(f"🔍 DRY RUN: Would delete {count} metadata records")


def clear_processed_zset(dry_run=False):
    """Clear processed signals tracking"""
    count = redis_client.zcard(PROCESSED_ZSET)
    
    if not count:
        print("✅ No processed signals tracking found")
        return
    
    print(f"\n📊 Found {count} entries in processed signals tracking")
    
    # Show first few
    first_few = redis_client.zrange(PROCESSED_ZSET, 0, 4, withscores=True)
    if first_few:
        print("   First few entries:")
        for member, score in first_few:
            from datetime import datetime
            dt = datetime.fromtimestamp(score).strftime("%Y-%m-%d %H:%M:%S")
            print(f"   • {member} (processed at: {dt})")
    
    if not dry_run:
        redis_client.delete(PROCESSED_ZSET)
        print(f"✅ Deleted processed signals tracking")
    else:
        print(f"🔍 DRY RUN: Would delete processed signals tracking")


def clear_last_id(dry_run=False):
    """Clear last processed ID watermark"""
    last_id = redis_client.get(LAST_ID_KEY)
    
    if not last_id:
        print("✅ No last processed ID found")
        return
    
    print(f"\n📊 Found last processed ID: {last_id}")
    
    if not dry_run:
        redis_client.delete(LAST_ID_KEY)
        print(f"✅ Deleted last processed ID watermark")
    else:
        print(f"🔍 DRY RUN: Would delete last processed ID")


def clear_stream(dry_run=False):
    """Clear all messages from Redis stream"""
    try:
        # Get stream length
        length = redis_client.xlen(REDIS_STREAM)
        
        if length == 0:
            print("✅ Stream is empty")
            return
        
        print(f"\n📊 Found {length} messages in stream: {REDIS_STREAM}")
        
        # Show first few messages
        entries = redis_client.xrange(REDIS_STREAM, '-', '+', count=3)
        if entries:
            print("   First few entries:")
            for entry_id, data in entries:
                signal = data.get("message") or data.get("signal") or str(data)
                print(f"   • {entry_id}: {signal[:80]}...")
        
        if not dry_run:
            # Delete the entire stream
            redis_client.delete(REDIS_STREAM)
            print(f"✅ Deleted {length} stream messages")
        else:
            print(f"🔍 DRY RUN: Would delete {length} stream messages")
    
    except Exception as e:
        print(f"⚠️  Stream cleanup error: {e}")


def main():
    parser = argparse.ArgumentParser(
        description="Clear all in-memory signals from Redis",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 clear_signals.py                    # Clear signals only (safe)
  python3 clear_signals.py --clear-stream     # Clear signals AND stream
  python3 clear_signals.py --dry-run          # Show what would be deleted
        """
    )
    parser.add_argument(
        "--clear-stream",
        action="store_true",
        help="Also clear the Redis stream messages (not just signals)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be deleted without actually deleting"
    )
    
    args = parser.parse_args()
    
    print("=" * 80)
    print("🧹 Redis Signal Cleanup Utility")
    print("=" * 80)
    
    if args.dry_run:
        print("\n⚠️  DRY RUN MODE - Nothing will be deleted\n")
    
    # Always clear these
    clear_signals(args.dry_run)
    clear_signal_metadata(args.dry_run)
    clear_processed_zset(args.dry_run)
    clear_last_id(args.dry_run)
    
    # Optionally clear stream
    if args.clear_stream:
        clear_stream(args.dry_run)
    else:
        print("\n💡 Stream messages NOT cleared (use --clear-stream to clear)")
    
    print("\n" + "=" * 80)
    if args.dry_run:
        print("🔍 DRY RUN COMPLETE - No changes made")
        print("   Run without --dry-run to actually delete")
    else:
        print("✅ CLEANUP COMPLETE")
        print("   All in-memory signals cleared!")
        print("   You can now safely start live trading tomorrow")
    print("=" * 80)


if __name__ == "__main__":
    main()
