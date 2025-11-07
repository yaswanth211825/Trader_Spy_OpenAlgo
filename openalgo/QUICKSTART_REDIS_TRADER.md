# Quick Start Guide - Redis Auto Trader

This guide will help you get the Redis Auto Trader up and running quickly.

## ✅ Setup Complete!

Your environment has been configured with:
- ✅ Redis server running at 127.0.0.1:6379
- ✅ Redis Python package installed
- ✅ Configuration file (.env) created
- ✅ Strategy file (redis_trader.py) ready

## 🚀 Getting Started (5 Steps)

### Step 1: Start OpenAlgo Server

```bash
cd /Users/yash_2111825/Downloads/OPenAlgo/openalgo
python3 app.py
```

Wait for the message: `Running on http://127.0.0.1:5000`

### Step 2: Login to OpenAlgo Dashboard

1. Open browser: http://127.0.0.1:5000
2. Login or create an account
3. Navigate to **Broker Settings**
4. Connect your **Upstox** account with credentials from `.env`:
   - API Key: `ae117e0b-f2e1-44d8-b3bf-36d825f23f61`
   - API Secret: `nd4jp4bunv`

### Step 3: Get Your OpenAlgo API Key

1. In OpenAlgo dashboard, go to **API Keys** section
2. Generate or copy your API key
3. Add it to your `.env` file:

```bash
# Open .env file
nano .env

# Add this line (replace with your actual key):
OPENALGO_API_KEY='your-api-key-from-dashboard'

# Save: Ctrl+O, Enter, Ctrl+X
```

### Step 4: Start the Redis Trader

Open a **new terminal window** (keep OpenAlgo running in the first one):

```bash
cd /Users/yash_2111825/Downloads/OPenAlgo/openalgo
python3 strategies/redis_trader.py
```

You should see:
```
================================================================================
🚀 Redis Auto Trader Started at 2025-11-03 10:30:15
================================================================================
📊 Monitoring Redis stream: raw_trade_signals
🔗 OpenAlgo Host: http://127.0.0.1:5000
💼 Strategy: Redis Auto Trader
================================================================================
✅ OpenAlgo API client initialized

⏳ Waiting for signals from Redis stream...
```

### Step 5: Send a Test Signal

Open a **third terminal window** and test with a sample signal:

```bash
redis-cli XADD raw_trade_signals * message "BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER"
```

## 📊 Monitoring Your Trades

### Check Redis Trader Output

In the terminal running `redis_trader.py`, you'll see:
- 📨 Signal received
- ✅ Signal parsed
- 🔍 Symbol lookup
- 💰 Current price
- 📈 Order placement
- ✅ Execution confirmation

### Check OpenAlgo Dashboard

1. Go to http://127.0.0.1:5000
2. Navigate to **Orders** section
3. View your executed orders
4. Check **Positions** for open positions

## 🧪 Testing Tips

### 1. Test with Paper Trading First

Before real trading, test in **Sandbox Mode**:
- In `.env`, set: `SANDBOX_MODE='TRUE'` (if available)
- Or use small quantities for testing

### 2. Monitor Redis Stream

See all messages in your stream:
```bash
# View all messages
redis-cli XREAD COUNT 10 STREAMS raw_trade_signals 0-0

# Monitor new messages in real-time
redis-cli MONITOR
```

### 3. Test Different Signal Formats

```bash
# NIFTY Call Option
redis-cli XADD raw_trade_signals * message "BUY NIFTY 24500CE Range 150 to 160 TARGETS 180/200/250 EXPIRY 7th NOVEMBER"

# BANKNIFTY Put Option
redis-cli XADD raw_trade_signals * message "SELL BANKNIFTY 51000PE Range 200 to 210 TARGETS 180/150/120 EXPIRY 6th NOVEMBER"
```

## 🔧 Customization

### Adjust Lot Size/Quantity

Edit `strategies/redis_trader.py` around line 360:

```python
quantity = 15  # Change to your desired lot size
```

### Modify Stop Loss %

Edit `strategies/redis_trader.py` around line 351:

```python
sl_price = signal['entry_min'] * 0.8  # 0.8 = 20% SL, change as needed
```

### Change Product Type (Intraday/Delivery)

Edit `strategies/redis_trader.py` around line 365:

```python
product="MIS",  # MIS=Intraday, NRML=Delivery/Positional
```

## 📝 Important Configuration

Your current setup:

### Broker: Upstox
- API Key: `ae117e0b-f2e1-44d8-b3bf-36d825f23f61`
- API Secret: `nd4jp4bunv`
- Callback URL: `http://127.0.0.1:5000/upstox/callback`

### Redis:
- Host: `127.0.0.1`
- Port: `6379`
- Stream: `raw_trade_signals`

### OpenAlgo:
- Host: `http://127.0.0.1:5000`
- WebSocket: `ws://127.0.0.1:8765`

## 🛑 Stopping the Trader

To stop the Redis trader safely:

1. Go to terminal running `redis_trader.py`
2. Press `Ctrl+C`
3. Wait for "🛑 Stopping Redis Auto Trader..." message

## 📊 Production Deployment

For running in production:

### 1. Run as Background Service

```bash
# Start in background
nohup python3 strategies/redis_trader.py > logs/redis_trader.log 2>&1 &

# Check process
ps aux | grep redis_trader

# Stop
pkill -f redis_trader.py
```

### 2. Use Process Manager (Recommended)

Create `redis_trader.service` file for systemd:

```ini
[Unit]
Description=Redis Auto Trader for OpenAlgo
After=network.target redis.service

[Service]
Type=simple
User=your-username
WorkingDirectory=/Users/yash_2111825/Downloads/OPenAlgo/openalgo
Environment="PATH=/usr/local/bin:/usr/bin:/bin"
ExecStart=/usr/bin/python3 strategies/redis_trader.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

### 3. Monitor Logs

```bash
# Real-time logs
tail -f logs/redis_trader.log

# View with colors
less -R logs/redis_trader.log
```

## 🆘 Troubleshooting

### Issue: "OPENALGO_API_KEY not set"
**Fix**: Follow Step 3 above to get and add API key

### Issue: "Failed to connect to Redis"
**Fix**: 
```bash
# Start Redis
redis-server

# Or as service
brew services start redis
```

### Issue: "Could not connect to Upstox"
**Fix**: Re-authenticate in OpenAlgo dashboard

### Issue: "Symbol not found"
**Fix**: Check expiry date format and ensure contract exists

### Issue: Orders not executing
**Check**:
1. Is price in entry range?
2. Is market open?
3. Do you have sufficient margin?
4. Check OpenAlgo dashboard for errors

## 📚 Additional Resources

- **OpenAlgo Docs**: https://docs.openalgo.in
- **Upstox API Docs**: https://upstox.com/developer/api-documentation
- **OpenAlgo GPT**: https://chatgpt.com/g/g-WK6vMYtbS-openalgo
- **Full README**: See `REDIS_TRADER_README.md`

## ⚠️ Risk Disclaimer

**Trading involves substantial risk:**
- Always test thoroughly before live trading
- Start with small quantities
- Use stop losses
- Monitor positions actively
- Never invest more than you can afford to lose

## 📞 Support

If you encounter issues:
1. Check logs in terminal
2. Verify .env configuration
3. Test Redis connection
4. Check OpenAlgo dashboard for errors
5. Refer to OpenAlgo documentation

---

**Ready to trade?** Follow the 5 steps above and you're all set! 🚀
