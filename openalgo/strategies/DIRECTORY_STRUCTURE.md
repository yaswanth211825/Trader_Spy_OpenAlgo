# OpenAlgo Trading System - Strategies Directory Structure

## 📁 Directory Organization

```
strategies/
├── redis_trader.py          # Main signal consumer (ONLY file in root)
│
├── core/                    # Core trading modules
│   ├── __init__.py
│   ├── signal_store.py      # Redis signal persistence
│   ├── price_watcher.py     # WebSocket LTP monitoring
│   └── entry_verifier.py    # Optional order verification
│
├── tests/                   # Unit test suite
│   ├── __init__.py
│   ├── test_entry_modes.py      # Entry parser tests (17 tests)
│   ├── test_signal_store.py     # Signal storage tests (14 tests)
│   ├── test_price_watcher.py    # Price monitoring tests (19 tests)
│   └── run_all_tests.py         # Master test runner
│
├── docs/                    # Documentation
│   ├── QA_TEST_REPORT.md        # Bug reports and fixes
│   ├── UNIT_TESTING_GUIDE.md    # Testing documentation
│   ├── TEST_SUITE_SUMMARY.md    # Test suite overview
│   ├── REDIS_TRADER_README.md   # Redis trader guide
│   └── SYSTEM_BREAKING_POINTS_ANALYSIS.md
│
├── utils/                   # Utility scripts
│   ├── __init__.py
│   └── view_signal_metadata.py  # Redis metadata viewer
│
├── examples/                # Example strategies
│   └── ...
│
└── scripts/                 # Helper scripts
    └── ...
```

---

## 🚀 Quick Start

### Run Main Trading System
```bash
cd /path/to/openalgo/strategies
python3 redis_trader.py
```

### Run All Tests
```bash
cd /path/to/openalgo/strategies/tests
python3 run_all_tests.py
```

### View Signal Metadata
```bash
cd /path/to/openalgo/strategies/utils
python3 view_signal_metadata.py
```

---

## 📦 Module Descriptions

### **redis_trader.py** (Root Level)
Main signal consumer that:
- Reads signals from Redis Streams
- Parses free-text or JSON signals
- Manages entry/exit queue
- Coordinates with core modules

**Import pattern:**
```python
from core import signal_store, price_watcher, entry_verifier
```

---

### **core/** - Core Trading Modules

#### **signal_store.py**
Redis-based signal persistence:
- `add_signal()` - Create new signal
- `update_signal()` - Update signal field
- `get_signal()` - Retrieve signal
- `mark_completed()` - Mark as done
- `delete_signal()` - Remove signal
- `get_active_signals()` - List active
- `list_active_instruments()` - Get WebSocket subscriptions

#### **price_watcher.py**
WebSocket-based LTP monitoring:
- Subscribes to active instruments
- Monitors entry thresholds (CMP/RANGE/EXACT)
- Monitors exit thresholds (SL/Target)
- Places orders when conditions met
- Updates signal_store state

#### **entry_verifier.py** (Optional)
Legacy broker order verification:
- Polls broker for order status
- Updates signal_store on confirmation
- Only needed for limit order flow

---

### **tests/** - Unit Test Suite

**Total Coverage: 50 tests, 100% pass rate**

#### **test_entry_modes.py** (17 tests)
Tests entry mode parsing:
- CMP variations (9 tests)
- Range entry (3 tests)
- Exact price (2 tests)
- Complex signals (3 tests)

#### **test_signal_store.py** (14 tests)
Tests signal storage:
- CRUD operations (5 tests)
- Type conversion (2 tests)
- Completion marking (2 tests)
- Active filtering (2 tests)
- Instrument listing (3 tests)

#### **test_price_watcher.py** (19 tests)
Tests price monitoring:
- Entry logic (8 tests)
- Exit logic (8 tests)
- Edge cases (3 tests)

#### **run_all_tests.py**
Master test runner - executes all test suites

---

### **docs/** - Documentation

- **QA_TEST_REPORT.md** - Professional bug report (3 bugs fixed)
- **UNIT_TESTING_GUIDE.md** - Complete testing documentation
- **TEST_SUITE_SUMMARY.md** - Executive summary
- **REDIS_TRADER_README.md** - Redis trader usage guide
- **SYSTEM_BREAKING_POINTS_ANALYSIS.md** - System analysis

---

### **utils/** - Utility Scripts

#### **view_signal_metadata.py**
Redis metadata viewer for debugging:
- View signal states
- Check order statuses
- Debug entry/exit flow

---

## 🔧 Import Patterns

### From redis_trader.py (root level):
```python
from core import signal_store
from core import price_watcher
from core import entry_verifier
```

### Within core modules (relative imports):
```python
# price_watcher.py or entry_verifier.py
from . import signal_store
```

### From tests (absolute imports):
```python
# Tests use inline implementations or mocks
# No imports from core needed
```

---

## 📊 Benefits of This Structure

### ✅ **Clean Separation**
- Main script isolated at root
- Core logic in dedicated folder
- Tests completely separate
- Documentation organized

### ✅ **Professional Layout**
- Follows Python package standards
- Easy to navigate
- Clear module boundaries
- Scalable structure

### ✅ **Easy Maintenance**
- Related files grouped together
- Clear import hierarchy
- No circular dependencies
- Easy to locate files

### ✅ **Testing Friendly**
- All tests in one folder
- Easy to run all tests
- No interference with prod code

---

## 🎯 Development Workflow

### Adding New Features
1. Create module in `core/` if needed
2. Write tests in `tests/`
3. Update imports in `redis_trader.py`
4. Document in `docs/`

### Running Tests
```bash
cd tests/
python3 run_all_tests.py  # All tests
python3 test_entry_modes.py  # Individual suite
```

### Debugging
```bash
cd utils/
python3 view_signal_metadata.py  # View Redis data
```

---

## 📝 Migration Notes

**Changed import statements:**

**Before:**
```python
import signal_store
import price_watcher
import entry_verifier
```

**After (in redis_trader.py):**
```python
from core import signal_store
from core import price_watcher
from core import entry_verifier
```

**Within core modules:**
```python
from . import signal_store  # Relative import
```

---

## 🚀 Production Deployment

### Deploy Main System
```bash
cd /path/to/openalgo/strategies
python3 redis_trader.py
```

### Verify Tests Before Deploy
```bash
cd tests/
python3 run_all_tests.py
# Ensure 100% pass rate before deploying
```

---

**Last Updated**: 7 November 2025  
**Structure Version**: 1.0  
**Status**: ✅ Production Ready
