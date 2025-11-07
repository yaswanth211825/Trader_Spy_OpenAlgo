# OpenAlgo Strategies – Low‑Level Design & Runbook

This README gives a practical, low‑level guide to the trading strategy layer you’re running under `openalgo/strategies`. It explains the core files, end‑to‑end data flow, 3‑tier de‑duplication, entry/exit logic, Redis data shapes, and how everything coordinates with OpenAlgo (as the API/WebSocket gateway). You don’t need to know OpenAlgo internals—treat it as the entity that provides REST and WebSocket market access.

---

## What’s inside

- Production‑ready WebSocket entry and exit monitoring
- CMP, RANGE, and EXACT entry modes (robust free‑text parsing)
- Client‑managed exit logic (no OCO races)
- 3‑tier de‑duplication (in‑memory, Redis ZSET, metadata state)
- Crash‑safe monitoring and daily cleanup
- Unit tests for core logic (50 tests, 100% pass)

---

## Directory layout

```
strategies/
├── README.md                  # This document
├── redis_trader.py            # Main orchestrator (only root script)
│
├── core/                      # Core modules
│   ├── signal_store.py        # Redis signal lifecycle
│   ├── price_watcher.py       # WebSocket LTP monitoring (entry/exit)
│   └── entry_verifier.py      # Optional broker status poller
│
├── tests/                     # Unit tests (100% pass core)
│   ├── test_entry_modes.py    # Entry parsing (17 tests)
│   ├── test_signal_store.py   # Redis storage (14 tests)
│   ├── test_price_watcher.py  # Entry/exit logic (19 tests)
│   └── run_all_tests.py       # Master test runner
│
├── utils/                     # Utilities
│   └── view_signal_metadata.py
│
└── docs/                      # Extra docs and reports
    ├── QA_TEST_REPORT.md
    ├── UNIT_TESTING_GUIDE.md
    ├── TEST_SUITE_SUMMARY.md
    └── DIRECTORY_STRUCTURE.md
```

---

## System at a glance

<details>
<summary><strong>System at a glance (ASCII diagram if Mermaid not supported)</strong></summary>

```
Telegram/Producer
    |
    |  XADD raw_trade_signals
    v
+----------------------+          +--------------------------+
| Redis Stream         |          | redis_trader.py          |
| raw_trade_signals    |--------->| (consume + parse +       |
|                      |          |  dedupe + queue)         |
+----------------------+          +-----------+--------------+
                                              |
                                              | add_signal
                                              v
                                 +---------------------------+
                                 | signal_store.py (Redis)   |
                                 | signal:<id> hash records  |
                                 +-----------+---------------+
                                             | list_active_instruments
                                             v
                    +-----------------------------------------------+
                    | price_watcher.py (WebSocket LTP monitoring)   |
                    |  - entry logic (CMP/RANGE/EXACT)              |
                    |  - exit logic (SL/Target)                     |
                    +-----------+---------------+------------------+
                                    |               |
                                    | orders (REST) | LTP ticks (WS)
                                    v               v
                            +-------------------------------+
                            | OpenAlgo (REST + WebSocket)   |
                            +-------------------------------+

Additional data structures:
  Redis Hash: signal_metadata:<id>
  Redis ZSET: processed_signals_zset (dedupe)
```

</details>

OpenAlgo is the API/WebSocket entity in this picture. It serves quotes (LTP) over WebSocket and executes orders via REST.

---

## More architecture diagrams (Mermaid + ASCII fallbacks)

If Mermaid does not render in your environment, use the ASCII sequences below.

<details>
<summary><strong>Entry sequence (ASCII)</strong></summary>

```
Producer -> Redis Stream -> redis_trader
redis_trader: parse + dedupe + symbol resolve
redis_trader -> signal_store (add_signal)
price_watcher -> signal_store (list_active_instruments)
price_watcher -> OpenAlgo WS (subscribe)
OpenAlgo WS -> price_watcher (LTP ticks)
price_watcher: check entry condition
price_watcher -> OpenAlgo REST (entry order)
price_watcher -> signal_store (entry_confirmed=true)
price_watcher: switch to exit monitoring
```
</details>

<details>
<summary><strong>Exit sequence (ASCII)</strong></summary>

```
price_watcher: for each tick evaluate BUY/SELL thresholds
IF threshold hit -> OpenAlgo REST (exit order)
OpenAlgo REST -> price_watcher (orderid)
price_watcher -> signal_store (mark_completed)
price_watcher -> OpenAlgo WS (unsubscribe)
```
</details>

<details>
<summary><strong>Signal state machine (ASCII)</strong></summary>

```
 new
  |--> entry_watching --> entry_filled --> monitoring --> completed
  |--> failed
  (legacy branch) entry_watching -> entry_pending -> entry_filled
```
</details>

<details>
<summary><strong>Redis data model (ASCII)</strong></summary>

```
raw_trade_signals (Redis Stream)
   -> signal_metadata:<id> (Hash: state, targets, entry_range,...)
   -> processed_signals_zset (ZSET: message_id scores for dedupe)
signal:<id> (Hash: runtime tracking: stoploss, target, entry_confirmed,...)
```
</details>

> Tip: To view Mermaid diagrams locally in VS Code, install a Mermaid preview extension or open in GitHub which natively renders them.

---

## End‑to‑end flow

1) Source pushes a message into the Redis Stream `raw_trade_signals`.
2) `redis_trader.py` consumes, de‑duplicates, parses (JSON or free‑text), and normalizes the signal.
3) It stores human‑readable metadata and a runtime record in `signal_store` (Redis Hash `signal:<id>`).
4) `price_watcher.py` subscribes (via OpenAlgo WebSocket) to instruments from `signal_store` and:
   - places entry order when entry condition meets (CMP, RANGE, EXACT),
   - then monitors for exit (SL/Target) and places exit order.
5) Completion updates the `signal_store` record and unsubscribes immediately.
6) A daily cleanup job removes old stream entries, metadata, and completed signals.

---

## 3‑tier de‑duplication

- Tier 1 – In‑memory set (fast session‑local): skip if `message_id` already seen.
- Tier 2 – Redis Sorted Set: `processed_signals_zset` stores processed IDs with timestamps; cleaned daily.
- Tier 3 – Redis Hash metadata: `signal_metadata:<id>` includes state/completion; completed signals won’t re‑process.

These three together provide both speed and persistence across restarts.

---

## Entry modes (how we enter)

- CMP (Current Market Price): enter immediately at current LTP (no range specified).
- RANGE: wait until `entry_min <= LTP <= entry_max`.
- EXACT: wait until `LTP == price` (single price parsed as both min and max).

Robust parsing handles customer phrases such as:
- "ENTRY CMP", "ENTRY @ CMP", "ENTRY AT MARKET", "@ CURRENT MARKET PRICE", "MARKET PRICE" …
- "Range 248 to 251", "Range 248-251" (auto‑corrects reversed ranges)
- "ENTRY 250", "@ 250" → exact price entry

See `tests/test_entry_modes.py` for 17 validated scenarios.

---

## Exit modes (how we exit)

Client‑managed exit (no broker‑side OCO) driven by WebSocket LTP:
- BUY: Stoploss triggers when `LTP <= SL`, Target triggers when `LTP >= Target`.
- SELL: Stoploss triggers when `LTP >= SL`, Target triggers when `LTP <= Target`.
- Exactly one exit is placed; we unsubscribe immediately on completion.

See `tests/test_price_watcher.py` for comprehensive exit logic tests.

---

## Redis data shapes

- Stream: `raw_trade_signals`
  - Entries like: `{ message: "BUY SENSEX 83000CE Range 350 to 360 ..." }` or structured JSON.

- Metadata Hash: `signal_metadata:<message_id>`
  - Fields: `state`, `completion_flag`, `underlying`, `symbol`, `exchange`, `order_id`, `entry_range`, `targets`, `exit_reason`, timestamps, etc.

- Runtime Hash: `signal:<message_id>` (managed by `core/signal_store.py`)
  - Example fields: `symbol`, `exchange`, `side`, `quantity`, `entry_min`, `entry_max`, `entry_price`, `stoploss`, `target`, `entry_order_id`, `entry_confirmed`, `completed`.

- Sorted Set: `processed_signals_zset`
  - Members: `message_id` with score=`timestamp` for cross‑restart de‑duplication.

---

## Core modules – low‑level design

### 1) `redis_trader.py` (main orchestrator)

Responsibilities:
- Connect to Redis and OpenAlgo
- Consume Redis Stream with configurable start policy (`resume`, `tail`, `head`)
- 3‑tier de‑duplication and metadata management
- Free‑text parser → normalized signal dict
- Symbol resolution and lot‑size determination
- Queue signals to `signal_store` for WebSocket‑based entry/exit (no immediate order)
- Daily cleanup: old stream entries, stale metadata, completed signals

Key functions:
- `parse_message_to_signal(raw_message)` – JSON or free‑text → dict
- `parse_free_text_signal(text)` – CMP/RANGE/EXACT detection (+ robust regex)
- `resolve_symbol_and_lotsize(signal)` – builds symbol, maps exchange, finds lotsize
- `start_stream_consumer()` – main loop and lifecycle
- `daily_cleanup_job()` / `start_daily_cleanup_scheduler()` – retention & hygiene

OpenAlgo usage: treated as an entity for search/quotes/order REST; no internal details required.

---

### 2) `core/price_watcher.py` (WebSocket LTP monitor)

Responsibilities:
- Subscribe to active instruments from `signal_store`
- Entry logic:
  - CMP → place MARKET order immediately
  - RANGE → wait for `min <= LTP <= max`
  - EXACT → wait for `LTP == price`
- Exit logic:
  - BUY: SL at/below, Target at/above
  - SELL: SL at/above, Target at/below
- Update `signal_store` on entry confirmation, exit completion; unsubscribe on completion
- Auto‑reconnect WS, refresh subscriptions

OpenAlgo usage: WebSocket entity for quotes; we subscribe/unsubscribe instruments and handle tick callbacks.

---

### 3) `core/signal_store.py` (Redis lifecycle)

Responsibilities:
- CRUD over `signal:<id>` Redis Hashes
- `get_active_signals()` – filter out completed
- `list_active_instruments()` – `[{exchange, symbol}, ...]` to drive WebSocket subscriptions
- `mark_completed()` – set exit reason/order and completion timestamp

This module is intentionally simple and string‑based for fault tolerance and portability.

---

### 4) `core/entry_verifier.py` (optional)

Responsibilities:
- Legacy broker polling (limit‑order flows)
- In WebSocket entry mode, this can be disabled; file is kept for backward compatibility.

OpenAlgo usage: optional backend status checks via REST if you enable it.

---

## Unsubscribe / delete a signal

If you see logs like:
```
LTP BFO:SENSEX13NOV2583200CE: 458.9 | Time: 1762508445289
```
And you want to stop tracking the signal with ID `1762508444245`:

- Remove from the runtime store (stops monitoring and prompts unsubscribe):
```python
from core import signal_store
signal_store.delete_signal("1762508444245")
```
- Optional: clean metadata
```bash
redis-cli DEL signal_metadata:1762508444245
```
Price watcher periodically refreshes subscriptions and will unsubscribe; on exit completion it unsubscribes immediately.

---

## Daily cleanup & recovery

- On startup and midnight, we:
  - trim yesterday’s stream entries
  - remove stale metadata from `processed_signals_zset` + `signal_metadata:*`
  - delete completed signals from `signal_store`
- Crash‑safety:
  - If entry was pending: resume entry watching
  - If entry filled: resume exit monitoring

---

## Quality gates and tests

- 50 tests total (see `tests/`)
  - Entry parser: 17
  - Signal store: 14
  - Price watcher: 19
- Run all tests:
```bash
cd openalgo/strategies/tests
python3 run_all_tests.py
```
- Current status: PASS across suites (recorded in docs)

---

## Configuration (env)

Environment variables recognised by the strategy layer (subset):

- Redis: `REDIS_HOST`, `REDIS_PORT`, `REDIS_STREAM_NAME`, `REDIS_START_FROM`
- OpenAlgo: `OPENALGO_API_KEY`, `HOST_SERVER`, `OPENALGO_WEBSOCKET_URL`
- Dedupe/metadata: `PROCESSED_SIGNALS_ZSET`, `LAST_PROCESSED_ID_KEY`, `PROCESSED_ZSET_MAX`

These are read by `redis_trader.py`; OpenAlgo is the external entity providing quotes and order endpoints.

---

## Performance notes (practical)

- WebSocket entry/exit avoids polling and reduces latency
- Typical end‑to‑end times (non‑binding, environment dependent):
  - Entry trigger after LTP breach to order placement: ~100–300ms
  - Exit trigger after threshold breach to order placement: ~100–300ms
- Multiple instruments per single WS connection; subscriptions are refreshed automatically

---

## Quick start

- Start the consumer:
```bash
cd openalgo/strategies
python3 redis_trader.py
```
- Run all tests before deploy:
```bash
cd openalgo/strategies/tests
python3 run_all_tests.py
```

---

## FAQ

- Do I need to understand OpenAlgo internals? No. Treat it as the gateway for orders and quotes.
- Why client‑managed exits? It avoids broker OCO race conditions and keeps behavior consistent across brokers.
- Can I scale horizontally? Yes—migrate to Redis consumer groups and run multiple consumers.

---

If you read this README end‑to‑end, you can operate, debug, and extend the strategy layer confidently without digging into OpenAlgo internals. Enjoy building! 🎯
