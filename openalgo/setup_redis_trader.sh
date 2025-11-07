#!/bin/bash

# Redis Auto Trader Setup Script
# This script helps set up the Redis auto trader for OpenAlgo

echo "=========================================="
echo "Redis Auto Trader Setup for OpenAlgo"
echo "=========================================="
echo ""

# Check if Redis is installed
echo "1. Checking Redis installation..."
if command -v redis-cli &> /dev/null; then
    echo "   ✅ Redis is installed"
    
    # Check if Redis is running
    if redis-cli ping &> /dev/null; then
        echo "   ✅ Redis server is running"
    else
        echo "   ⚠️  Redis is installed but not running"
        echo "   Start Redis with: redis-server"
    fi
else
    echo "   ❌ Redis is not installed"
    echo "   Install with: brew install redis"
fi

echo ""

# Check Python version
echo "2. Checking Python installation..."
if command -v python3 &> /dev/null; then
    PYTHON_VERSION=$(python3 --version)
    echo "   ✅ $PYTHON_VERSION"
else
    echo "   ❌ Python 3 is not installed"
    exit 1
fi

echo ""

# Check if .env file exists
echo "3. Checking configuration files..."
if [ -f ".env" ]; then
    echo "   ✅ .env file exists"
    
    # Check if OPENALGO_API_KEY is set
    if grep -q "OPENALGO_API_KEY.*=.*'.*'" .env && ! grep -q "OPENALGO_API_KEY = ''" .env; then
        echo "   ✅ OPENALGO_API_KEY is configured"
    else
        echo "   ⚠️  OPENALGO_API_KEY is not set in .env"
        echo "   You need to:"
        echo "   1. Start OpenAlgo: python3 app.py"
        echo "   2. Login at http://127.0.0.1:5000"
        echo "   3. Get your API key from dashboard"
        echo "   4. Add to .env: OPENALGO_API_KEY='your-key-here'"
    fi
    
    # Check Redis configuration
    if grep -q "REDIS_HOST" .env; then
        echo "   ✅ Redis configuration found"
    else
        echo "   ⚠️  Redis configuration missing in .env"
    fi
else
    echo "   ❌ .env file not found"
    echo "   Copy .sample.env to .env and configure it"
    exit 1
fi

echo ""

# Install Python dependencies
echo "4. Installing Python dependencies..."
echo "   Installing redis package..."

# Try different installation methods
if python3 -m pip install --user redis &> /dev/null; then
    echo "   ✅ redis package installed (user mode)"
elif python3 -m pip install redis --break-system-packages &> /dev/null; then
    echo "   ✅ redis package installed (system-wide)"
else
    echo "   ℹ️  If installation failed, you may need to:"
    echo "      - Create a virtual environment"
    echo "      - Or install manually: python3 -m pip install --user redis"
fi

echo ""

# Test Redis connection
echo "5. Testing Redis connection..."
if python3 -c "import redis; r = redis.Redis(host='127.0.0.1', port=6379); r.ping(); print('   ✅ Successfully connected to Redis')" 2>/dev/null; then
    :
else
    echo "   ❌ Could not connect to Redis"
    echo "   Make sure Redis is running: redis-server"
fi

echo ""
echo "=========================================="
echo "Setup Complete!"
echo "=========================================="
echo ""
echo "Next steps:"
echo "1. Make sure OpenAlgo is running: python3 app.py"
echo "2. Login to http://127.0.0.1:5000 and get API key"
echo "3. Add API key to .env file"
echo "4. Start the Redis trader: python3 strategies/redis_trader.py"
echo ""
echo "For testing, send a signal to Redis:"
echo "redis-cli XADD raw_trade_signals * message \"BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER\""
echo ""
