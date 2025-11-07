# Redis Trader - Enhanced Version# Redis Auto Trader for OpenAlgo



## What's NewThis strategy monitors Redis streams for trading signals and automatically executes them through OpenAlgo/Upstox.



This enhanced version addresses all your requirements:## Features



### 1. ✅ **Broker-Level Status Verification**- ✅ Monitors Redis streams in real-time

   - After OpenAlgo API returns "success", the script now polls the broker's actual status- ✅ Parses complex trading signals automatically

   - Console shows **two distinct statuses**:- ✅ Executes trades via Upstox through OpenAlgo

     - 📡 **OpenAlgo API Response**: What OpenAlgo returned (success/error)- ✅ Smart order execution with Stop Loss and Targets

     - 🏦 **Broker Status**: What the broker actually reported (pending/open/complete/rejected/cancelled)- ✅ Supports Indian index options (NIFTY, BANKNIFTY, SENSEX, etc.)

   - Only registers signals for monitoring if broker accepts them- ✅ Automatic symbol mapping and validation

   - Clear decision logging: "✅ DECISION: Order accepted" or "❌ DECISION: Order REJECTED"

## Prerequisites

### 2. ✅ **Human-Readable Metadata in Redis**

   - Each processed signal now stores comprehensive metadata in Redis hash1. **OpenAlgo Setup**

   - New metadata structure (`signal_metadata:<message_id>`):   - OpenAlgo installed and running

     ```   - Upstox broker connected

     - message_id: Stream entry ID   - API key generated from OpenAlgo dashboard

     - processed_at: ISO timestamp when processed

     - signal_summary: "BUY SENSEX 84700PE" (human readable)2. **Redis Server**

     - underlying, strike, option_type, action, expiry   - Redis server running at `127.0.0.1:6379`

     - openalgo_status: What OpenAlgo API returned   - Redis stream named `raw_trade_signals` (configurable)

     - broker_status: What broker reported (pending/open/rejected/etc)

     - order_id: Broker order ID3. **Python Dependencies**

     - completion_flag: completed/failed/pending/unknown   ```bash

     - entry_range, targets: Trade parameters   pip install redis python-dotenv requests

     - signal_data: Full signal JSON   ```

     ```

   - Use helper script to view: `python view_signal_metadata.py`## Configuration



### 3. ✅ **Smart Replay Logic**### 1. Update `.env` file

   - Signals are now **reprocessed only if**:

     - Never processed before, ORAdd the following to your `.env` file:

     - Previously failed/rejected at broker level

   - **Skips** signals that were:```bash

     - Already completed successfully# Redis Configuration

     - Currently being monitored (not yet exited)REDIS_HOST = '127.0.0.1'

   - This prevents duplicate entries after restartREDIS_PORT = '6379'

   - Reason A (your test case): Successfully accepted orders won't replayREDIS_STREAM_NAME = 'raw_trade_signals'



### 4. ✅ **Daily Cleanup at Midnight**# OpenAlgo API Key (get this from OpenAlgo dashboard after login)

   - Background thread runs cleanup job at 00:00 every dayOPENALGO_API_KEY = 'your-api-key-here'

   - Removes:```

     - Stream messages older than today

     - Processed signal metadata older than 1 day### 2. Get OpenAlgo API Key

     - Completed signals from signal_store

   - When you restart today, yesterday's messages won't be there1. Start OpenAlgo:

   - Automatic, no manual intervention needed   ```bash

   cd /path/to/openalgo

### 5. ✅ **Enhanced Console Logging**   python app.py

   - **Clear visual structure** with separators   ```

   - **Entry metadata** from your stream:

     ```2. Login to dashboard at `http://127.0.0.1:5000`

     📨 Processing Stream Entry ID: 1730123456-0

        📋 Priority: high | Group: group1 | Message ID: msg123 | Sender: trader13. Navigate to API section and copy your API key

     ```

   - **Status flow**:4. Add it to `.env` file as `OPENALGO_API_KEY`

     ```

     📊 Signal: BUY SENSEX 84700PE## Signal Format

     📤 Submitting order to OpenAlgo...

     ──────────────────────────────────────────────────────────────────────────────The Redis trader expects signals in the following format:

     📡 OpenAlgo API Response: SUCCESS

        Order ID: 240123000001234```

     🔍 Verifying order status with broker...BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER

        Poll #1: Broker status = OPEN```

     ──────────────────────────────────────────────────────────────────────────────

     🏦 Broker Status: OPEN### Signal Components:

     ✅ DECISION: Order accepted - Registering for monitoring (status: pending)

     👁️  Monitoring: BFO:SENSEX06NOV2583800CE- **Action**: `BUY` or `SELL`

        Entry: 230.0 | SL: 90.0 | Target: 260.0- **Underlying**: `SENSEX`, `NIFTY`, `BANKNIFTY`, `FINNIFTY`, etc.

     ```- **Strike + Type**: `84700PE` (strike price + CE/PE)

- **Entry Range**: `Range 230 to 240` (entry price range)

## Redis Data Structure Explained- **Targets**: `TARGETS 260/340/450` (multiple targets separated by /)

- **Expiry**: `EXPIRY 6th NOVEMBER` (expiry date)

### processed_signals_zset (Sorted Set)

- **Member**: Stream message ID (e.g., "1730123456-0")### Example Signals:

- **Score**: Unix timestamp when processed

- **Purpose**: Track which signals have been processed and when```bash

- **Now with metadata**: Each member has a corresponding hash with full details# SENSEX Put Option

BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER

### signal_metadata:<message_id> (Hash)

- **Human-readable details** about each signal# NIFTY Call Option

- See structure above in section 2BUY NIFTY 24500CE Range 150 to 160 TARGETS 180/200/250 EXPIRY 7th NOVEMBER

- Use `view_signal_metadata.py` to inspect

# BANKNIFTY Put Option

### Example viewing metadata:SELL BANKNIFTY 51000PE Range 200 to 210 TARGETS 180/150/120 EXPIRY 6th NOVEMBER

```bash```

# View all recent signals

python strategies/view_signal_metadata.py## Running the Strategy



# View specific signal### Method 1: Direct Execution

python strategies/view_signal_metadata.py "1730123456-0"

``````bash

cd /path/to/openalgo/strategies

Output example:python redis_trader.py

``````

================================================================================

📨 Signal ID: 1730123456-0### Method 2: Background Process

📊 Summary: BUY SENSEX 84700PE

⏰ Processed At: 2025-11-04T14:30:15.123456```bash

────────────────────────────────────────────────────────────────────────────────# Start in background

   Underlying: SENSEXnohup python redis_trader.py > redis_trader.log 2>&1 &

   Strike: 84700

   Option Type: PE# View logs

   Action: BUYtail -f redis_trader.log

   Expiry: 6th NOVEMBER

   Entry Range: 230-240# Stop the process

   Targets: [260, 340, 450]pkill -f redis_trader.py

────────────────────────────────────────────────────────────────────────────────```

📡 OpenAlgo Status: SUCCESS

🏦 Broker Status: OPEN## Testing

🔖 Order ID: 240123000001234

✅ Completion Flag: PENDING### 1. Test Redis Connection

   → ⏳ Order accepted by broker, monitoring in progress

``````bash

redis-cli ping

## How It Works Now# Should return: PONG

```

### On Startup:

1. Connects to Redis and OpenAlgo### 2. Send Test Signal

2. Starts daily cleanup scheduler (runs at midnight)

3. Determines start position:```bash

   - REDIS_START_FROM=new → Only new messages# Send a test signal to Redis stream

   - REDIS_START_FROM=resume → Continue from last processed ID (default)redis-cli XADD raw_trade_signals * message "BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER"

   - REDIS_START_FROM=head → Process all from beginning```



### For Each Signal:### 3. Verify in Logs

1. **Read** from stream with your metadata (priority, group_id, message_id, sender_id)

2. **Check** if already completed (skip if yes)Check the terminal output or log file to see if the signal was received and processed.

3. **Parse** signal

4. **Submit** to OpenAlgo API → Get OpenAlgo status## How It Works

5. **Verify** with broker → Get actual broker status

6. **Decide**:1. **Connects to Redis** stream at configured host/port

   - If broker rejected → Log and skip2. **Monitors** the stream for new messages

   - If broker accepted → Register for monitoring3. **Parses** each message to extract trading parameters

7. **Store** metadata in Redis hash4. **Validates** the symbol and gets current market price

8. **Update** processed_zset and watermark5. **Checks** if price is within entry range

6. **Places order** through OpenAlgo API with:

### Example Decision Tree:   - Stop Loss (calculated as 20% below entry)

```   - Target price (first target from signal)

Signal arrives   - Proper symbol mapping for the exchange

    ├─> Already completed? → Skip

    ├─> OpenAlgo returns error? → Log as failed, skip## Symbol Mapping

    ├─> OpenAlgo returns success

        ├─> Broker rejects? → Log as failed, skipThe trader automatically maps signals to proper exchange symbols:

        └─> Broker accepts/pending? → Register for monitoring ✅

```- `SENSEX`, `BANKEX` → BFO (BSE Options)

- `NIFTY`, `BANKNIFTY`, `FINNIFTY`, `MIDCPNIFTY` → NFO (NSE Options)

## Environment Variables

Example transformations:

```bash- `SENSEX 84700PE 6th NOV` → `SENSEX06NOV2584700PE` on BFO

# Start position policy- `NIFTY 24500CE 7th NOV` → `NIFTY07NOV2524500CE` on NFO

REDIS_START_FROM=resume   # resume (default), new, or head

## Risk Management

# Redis connection

REDIS_HOST=127.0.0.1### Default Settings (Adjustable in code):

REDIS_PORT=6379

REDIS_STREAM_NAME=raw_trade_signals- **Product Type**: MIS (Intraday)

- **Order Type**: MARKET

# Processed signals storage- **Quantity**: 15 (standard lot size)

PROCESSED_SIGNALS_ZSET=processed_signals_zset- **Stop Loss**: 20% below entry minimum

LAST_PROCESSED_ID_KEY=processed_signals:last_id- **Target**: First target from signal

PROCESSED_ZSET_MAX=10000

```### Customize Quantity



## Running the ScriptEdit `redis_trader.py` line ~360:



```bash```python

# Normal mode (resumes from last position)quantity = 15  # Change this value

python strategies/redis_trader.py```



# Process only new signals (ignore backlog)### Adjust Stop Loss Percentage

REDIS_START_FROM=new python strategies/redis_trader.py

Edit `redis_trader.py` line ~351:

# View processed signals

python strategies/view_signal_metadata.py```python

```sl_price = signal['entry_min'] * 0.8  # Change 0.8 to adjust SL %

```

## Troubleshooting

## Monitoring

### Q: Why is a signal being replayed?

**A:** Check its completion_flag:The trader provides detailed console output:

```bash

python strategies/view_signal_metadata.py "<message_id>"```

```================================================================================

- If `failed` or `rejected`: It will be retried🚀 Redis Auto Trader Started at 2025-11-03 10:30:15

- If `completed`: It won't replay (unless you deleted metadata)================================================================================

📊 Monitoring Redis stream: raw_trade_signals

### Q: How do I manually mark a signal as completed?🔗 OpenAlgo Host: http://127.0.0.1:5000

**A:** Connect to Redis and update:💼 Strategy: Redis Auto Trader

```bash================================================================================

redis-cli

HSET signal_metadata:<message_id> completion_flag completed⏳ Waiting for signals from Redis stream...

```

================================================================================

### Q: How do I clear all processed signals?📨 New signal received at 10:31:22

**A:**📝 Message: BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER

```bash================================================================================

redis-cli

DEL processed_signals_zset✅ Parsed signal successfully:

KEYS signal_metadata:* | xargs redis-cli DEL   Action: BUY

```   Underlying: SENSEX

   Strike: 84700

### Q: When does cleanup happen?   Type: PE

**A:** Automatically at 00:00 (midnight) every day. Check logs for:   Entry Range: 230.0 - 240.0

```   Targets: [260.0, 340.0, 450.0]

🧹 Starting daily cleanup job...   Expiry: 6th NOVEMBER

✅ Daily cleanup completed

```🔍 Constructed symbol: SENSEX06NOV2584700PE on BFO

✅ Symbol verified: SENSEX06NOV2584700PE

## Benefits💰 Current price for SENSEX06NOV2584700PE: ₹235.50



1. **No Duplicate Entries**: Completed signals won't replay after restart📈 Placing BUY order:

2. **Clear Status Tracking**: Always know if broker accepted or rejected   Symbol: SENSEX06NOV2584700PE

3. **Automatic Cleanup**: Old data removed daily   Exchange: BFO

4. **Easy Debugging**: View signal history with helper script   Quantity: 15

5. **Retry Failed Orders**: Only failed orders are retried, not successful ones   Entry Range: ₹230.0 - ₹240.0

   Target: ₹260.0

## Status Flags Explained   Stop Loss: ₹184.00



| Flag | Meaning | Will Retry? |✅ Order Response: {'status': 'success', 'orderid': 'xxxxx'}

|------|---------|-------------|

| `completed` | Order successful, monitoring may be done | ❌ No |🎉 Trade executed successfully!

| `pending` | Order accepted by broker, being monitored | ❌ No |```

| `failed` | Order failed or rejected by broker | ✅ Yes |

| `unknown` | Broker status unclear, monitored anyway | ❌ No |## Troubleshooting



## Notes### Issue: "OPENALGO_API_KEY not set"



- Metadata hashes expire after 2 days (auto-cleanup)**Solution**: 

- Daily cleanup keeps only current day's stream data1. Login to OpenAlgo dashboard

- processed_zset trimmed to PROCESSED_ZSET_MAX (default 10,000)2. Get API key

- Broker status verification polls for ~8 seconds with 1.5s intervals3. Add to `.env` file: `OPENALGO_API_KEY='your-key-here'`


### Issue: "Failed to connect to Redis"

**Solution**:
1. Check if Redis is running: `redis-cli ping`
2. Verify Redis host/port in `.env`
3. Start Redis if needed: `redis-server`

### Issue: "Symbol not found"

**Solution**:
1. Check expiry date format
2. Verify strike price is correct
3. Ensure underlying symbol is correct (SENSEX/NIFTY/etc.)
4. Check if contract exists in market

### Issue: "Price not in range"

**Solution**:
- This is normal - the trader waits for price to enter the specified range
- The order will only execute when market price is within entry range

## Safety Features

1. **Price Validation**: Only executes when price is in specified range
2. **Symbol Verification**: Validates symbols before placing orders
3. **Error Handling**: Gracefully handles errors and continues monitoring
4. **Detailed Logging**: All actions are logged for audit trail
5. **API Key Protection**: Credentials stored securely in `.env` file

## Advanced Configuration

### Change Redis Stream Name

Update in `.env`:
```bash
REDIS_STREAM_NAME = 'your_stream_name'
```

### Process Historical Messages

In `redis_trader.py`, change line ~420:
```python
last_id = '0-0'  # Process all messages from start
# instead of
last_id = '$'  # Only new messages
```

### Enable Debug Logging

Set in `.env`:
```bash
LOG_LEVEL='DEBUG'
```

## Support

For issues or questions:
1. Check OpenAlgo documentation: https://openalgo.in
2. Refer to OpenAlgo GPT: https://chatgpt.com/g/g-WK6vMYtbS-openalgo
3. Check Upstox API docs: https://upstox.com/developer/api-documentation/

## License

This strategy is provided as-is for personal use with OpenAlgo.

## Disclaimer

⚠️ **Trading involves risk. This software is provided for educational purposes only.**
- Always test in sandbox/paper trading first
- Monitor your trades actively
- Use appropriate position sizing
- Never trade with money you can't afford to lose
