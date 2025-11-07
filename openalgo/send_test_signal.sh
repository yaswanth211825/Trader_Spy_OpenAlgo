#!/bin/bash

# Redis Signal Sender - Easy test signal generation
# Usage: ./send_test_signal.sh

echo "=========================================="
echo "Redis Signal Sender for Testing"
echo "=========================================="
echo ""

# Check if Redis is running
if ! redis-cli ping &> /dev/null; then
    echo "❌ Redis is not running!"
    echo "Start Redis with: redis-server"
    exit 1
fi

echo "✅ Redis is running"
echo ""

# Menu
echo "Select a test signal to send:"
echo ""
echo "1. SENSEX PUT Option (BUY)"
echo "2. NIFTY CALL Option (BUY)"
echo "3. BANKNIFTY PUT Option (SELL)"
echo "4. Custom signal (manual entry)"
echo "5. Exit"
echo ""
read -p "Enter your choice (1-5): " choice

case $choice in
    1)
        SIGNAL="BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER"
        ;;
    2)
        SIGNAL="BUY NIFTY 24500CE Range 150 to 160 TARGETS 180/200/250 EXPIRY 7th NOVEMBER"
        ;;
    3)
        SIGNAL="SELL BANKNIFTY 51000PE Range 200 to 210 TARGETS 180/150/120 EXPIRY 6th NOVEMBER"
        ;;
    4)
        echo ""
        echo "Format: ACTION UNDERLYING STRIKE+TYPE Range MIN to MAX TARGETS T1/T2/T3 EXPIRY DATE"
        echo "Example: BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER"
        echo ""
        read -p "Enter your signal: " SIGNAL
        ;;
    5)
        echo "Exiting..."
        exit 0
        ;;
    *)
        echo "❌ Invalid choice!"
        exit 1
        ;;
esac

echo ""
echo "📨 Sending signal to Redis stream 'raw_trade_signals':"
echo "   $SIGNAL"
echo ""

# Send to Redis
RESULT=$(redis-cli XADD raw_trade_signals '*' message "$SIGNAL" 2>&1)

if [ $? -eq 0 ]; then
    echo "✅ Signal sent successfully!"
    echo "   Message ID: $RESULT"
    echo ""
    echo "Check the redis_trader.py terminal for execution details"
else
    echo "❌ Failed to send signal"
    echo "   Error: $RESULT"
fi

echo ""
echo "=========================================="
echo ""

# Ask if user wants to send another
read -p "Send another signal? (y/n): " again
if [ "$again" = "y" ] || [ "$again" = "Y" ]; then
    exec $0
fi
