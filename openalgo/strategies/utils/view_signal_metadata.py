#!/usr/bin/env python3
"""
Helper script to view signal metadata from Redis.
Shows human-readable information about processed signals.

Usage:
    python view_signal_metadata.py                    # Show all recent signals
    python view_signal_metadata.py <message_id>      # Show specific signal
"""

import sys
import os
import redis
import json
from datetime import datetime

# Add parent directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
SIGNAL_METADATA_PREFIX = "signal_metadata:"
PROCESSED_ZSET = "processed_signals_zset"

redis_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)


def format_metadata(metadata):
    """Format metadata for display"""
    if not metadata:
        return "No metadata found"
    
    lines = []
    lines.append("=" * 80)
    lines.append(f"📨 Signal ID: {metadata.get('message_id', 'N/A')}")
    lines.append(f"📊 Summary: {metadata.get('signal_summary', 'N/A')}")
    lines.append(f"⏰ Processed At: {metadata.get('processed_at', 'N/A')}")
    lines.append("-" * 80)
    lines.append(f"   Underlying: {metadata.get('underlying', 'N/A')}")
    lines.append(f"   Strike: {metadata.get('strike', 'N/A')}")
    lines.append(f"   Option Type: {metadata.get('option_type', 'N/A')}")
    lines.append(f"   Action: {metadata.get('action', 'N/A')}")
    lines.append(f"   Expiry: {metadata.get('expiry', 'N/A')}")
    lines.append(f"   Entry Range: {metadata.get('entry_range', 'N/A')}")
    lines.append(f"   Targets: {metadata.get('targets', 'N/A')}")
    lines.append("-" * 80)
    lines.append(f"📡 OpenAlgo Status: {metadata.get('openalgo_status', 'N/A').upper()}")
    lines.append(f"🏦 Broker Status: {metadata.get('broker_status', 'N/A').upper()}")
    lines.append(f"🔖 Order ID: {metadata.get('order_id', 'N/A')}")
    lines.append(f"✅ Completion Flag: {metadata.get('completion_flag', 'N/A').upper()}")
    
    # Completion legend
    completion = metadata.get('completion_flag', '').lower()
    if completion == 'completed':
        lines.append("   → ✅ Order successfully executed and monitoring may be complete")
    elif completion == 'failed':
        lines.append("   → ❌ Order failed or was rejected by broker")
    elif completion == 'pending':
        lines.append("   → ⏳ Order accepted by broker, monitoring in progress")
    elif completion == 'unknown':
        lines.append("   → ❓ Broker status could not be verified, monitoring anyway")
    
    lines.append("-" * 80)
    lines.append(f"📋 Full Signal Data:")
    try:
        signal_data = json.loads(metadata.get('signal_data', '{}'))
        lines.append(json.dumps(signal_data, indent=2))
    except:
        lines.append(metadata.get('signal_data', 'N/A'))
    lines.append("=" * 80)
    
    return "\n".join(lines)


def view_signal(message_id):
    """View metadata for a specific signal"""
    key = f"{SIGNAL_METADATA_PREFIX}{message_id}"
    metadata = redis_client.hgetall(key)
    print(format_metadata(metadata))


def view_all_signals(limit=10):
    """View all recent signals from processed_zset"""
    try:
        # Get most recent signals (highest scores = most recent timestamps)
        signal_ids = redis_client.zrevrange(PROCESSED_ZSET, 0, limit-1, withscores=True)
        
        if not signal_ids:
            print("No processed signals found in Redis")
            return
        
        print(f"\n📊 Showing {len(signal_ids)} most recent signals:\n")
        print("=" * 80)
        print(f"{'Signal ID':<40} {'Timestamp':<20} {'Status':<15}")
        print("=" * 80)
        
        for signal_id, timestamp in signal_ids:
            # Get metadata for each signal
            key = f"{SIGNAL_METADATA_PREFIX}{signal_id}"
            metadata = redis_client.hgetall(key)
            
            # Format timestamp
            ts_str = datetime.fromtimestamp(timestamp).strftime('%Y-%m-%d %H:%M:%S')
            
            # Get completion status
            completion = metadata.get('completion_flag', 'N/A') if metadata else 'N/A'
            
            # Status emoji
            if completion == 'completed':
                status_emoji = '✅'
            elif completion == 'failed':
                status_emoji = '❌'
            elif completion == 'pending':
                status_emoji = '⏳'
            else:
                status_emoji = '❓'
            
            summary = metadata.get('signal_summary', 'N/A') if metadata else 'N/A'
            
            print(f"{signal_id:<40} {ts_str:<20} {status_emoji} {completion:<14}")
            print(f"   └─ {summary}")
        
        print("=" * 80)
        print(f"\n💡 To view details of a specific signal, run:")
        print(f"   python {sys.argv[0]} <message_id>\n")
        
        print("Legend:")
        print("  ✅ completed - Order executed successfully, monitoring may be complete")
        print("  ❌ failed    - Order failed or rejected by broker")
        print("  ⏳ pending   - Order accepted, monitoring in progress")
        print("  ❓ unknown   - Broker status not verified\n")
        
    except Exception as e:
        print(f"Error: {e}")


def main():
    try:
        redis_client.ping()
    except:
        print("❌ Failed to connect to Redis at {}:{}".format(REDIS_HOST, REDIS_PORT))
        sys.exit(1)
    
    if len(sys.argv) > 1:
        message_id = sys.argv[1]
        view_signal(message_id)
    else:
        view_all_signals()


if __name__ == "__main__":
    main()
