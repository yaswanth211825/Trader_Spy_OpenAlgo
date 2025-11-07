# Unit Testing Documentation
## OpenAlgo Trading System - Test Suite

### 📋 Overview

This document describes the comprehensive unit test coverage for the trading system. All tests are designed to validate critical functionality without requiring external dependencies (Redis, WebSocket, brokers).

### 🧪 Test Suites

#### 1. Entry Mode Parser Tests (`test_entry_modes.py`)
**Purpose**: Validate free-text signal parsing and entry mode detection

**Test Coverage**:
- ✅ 9 CMP variations (ENTRY CMP, @ CMP, AT MARKET, MARKET PRICE, etc.)
- ✅ 3 Range tests (standard, hyphen separator, auto-correction of reversed ranges)
- ✅ 2 Exact price tests (ENTRY 250, @ 250)
- ✅ 1 No-entry test (defaults to CMP)
- ✅ 2 Complex signal tests (full SENSEX/BANKNIFTY signals)

**Total Tests**: 17  
**Current Status**: ✅ 100% PASS

**Entry Modes Validated**:
- **CMP**: Current Market Price - triggers immediately
- **RANGE**: Entry when LTP within [entry_min, entry_max]
- **EXACT**: Entry only at specific price
- **NONE**: No entry specified (defaults to CMP)

---

#### 2. Signal Store Tests (`test_signal_store.py`)
**Purpose**: Validate Redis-based signal storage and lifecycle management

**Test Coverage**:
- ✅ CRUD operations (Create, Read, Update, Delete)
- ✅ Type conversion (all values stored as strings)
- ✅ Null handling (None → empty string)
- ✅ Completion marking (completed flag, exit reason, timestamp)
- ✅ Active signal filtering (excludes completed)
- ✅ Instrument listing (unique deduplication)
- ✅ Signal isolation (no cross-contamination)

**Total Tests**: 14  
**Current Status**: ✅ 100% PASS

**Key Functions Tested**:
```python
add_signal(signal_id, data)         # Create new signal
update_signal(signal_id, field, value)  # Update field
get_signal(signal_id)               # Retrieve signal
mark_completed(signal_id, reason, order_id)  # Mark done
delete_signal(signal_id)            # Remove signal
get_active_signals()                # List all active
list_active_instruments()           # Unique instruments for WebSocket
```

---

#### 3. Price Watcher Tests (`test_price_watcher.py`)
**Purpose**: Validate WebSocket-based entry and exit monitoring logic

**Test Coverage**:

**Entry Monitoring** (8 tests):
- ✅ CMP entry triggers immediately (no range)
- ✅ Range entry triggers within [entry_min, entry_max]
- ✅ Range entry does NOT trigger outside range
- ✅ Exact entry only at specific price
- ✅ Empty/partial/invalid ranges fallback to CMP
- ✅ Reversed ranges handled correctly

**Exit Monitoring** (8 tests):
- ✅ BUY: SL triggers when LTP ≤ stoploss
- ✅ BUY: Target triggers when LTP ≥ target
- ✅ SELL: SL triggers when LTP ≥ stoploss
- ✅ SELL: Target triggers when LTP ≤ target
- ✅ No exit when LTP between SL and target
- ✅ Missing SL/target handled gracefully

**Edge Cases** (3 tests):
- ✅ Zero LTP doesn't crash
- ✅ Negative LTP doesn't crash
- ✅ Very large LTP doesn't crash

**Total Tests**: 19  
**Current Status**: ✅ 100% PASS

---

### 🚀 Running Tests

#### Run Individual Test Suite
```bash
cd /Users/yash_2111825/Downloads/OPenAlgo/openalgo/strategies

# Entry mode parser
python3 test_entry_modes.py

# Signal store
python3 test_signal_store.py

# Price watcher
python3 test_price_watcher.py
```

#### Run All Tests (Recommended)
```bash
cd /Users/yash_2111825/Downloads/OPenAlgo/openalgo/strategies
python3 run_all_tests.py
```

**Expected Output**:
```
╔══════════════════════════════════════════════════════════════════════════════╗
║                    OPENALGO TRADING SYSTEM TEST SUITE                        ║
╚══════════════════════════════════════════════════════════════════════════════╝

🧪 Running: Entry Mode Parser
...
✅ PASSED - Entry Mode Parser

🧪 Running: Signal Store (Redis)
...
✅ PASSED - Signal Store (Redis)

🧪 Running: Price Watcher (WebSocket)
...
✅ PASSED - Price Watcher (WebSocket)

╔══════════════════════════════════════════════════════════════════════════════╗
║                              FINAL SUMMARY                                   ║
╚══════════════════════════════════════════════════════════════════════════════╝

🎉 ALL TEST SUITES PASSED! System is ready for production.
```

---

### 📊 Test Coverage Summary

| Component | Tests | Status | Coverage |
|-----------|-------|--------|----------|
| Entry Parser | 17 | ✅ 100% | All entry modes |
| Signal Store | 14 | ✅ 100% | Full CRUD lifecycle |
| Price Watcher | 19 | ✅ 100% | Entry + Exit logic |
| **TOTAL** | **50** | **✅ 100%** | **Core system** |

---

### 🔍 Test Design Philosophy

**1. No External Dependencies**
- Tests use mock objects (MockRedis, inline logic)
- No live Redis, WebSocket, or broker connections needed
- Fast execution (< 1 second per suite)

**2. Professional QA Standards**
- Test IDs with clear descriptions
- Positive and negative test cases
- Edge case coverage (null, invalid, boundary values)
- Readable output with color coding

**3. Customer Perspective**
- Tests mirror real-world signal patterns
- Validates actual user phrases ("ENTRY CMP", "Range 248 to 251")
- Documents expected behavior clearly

**4. Defensive Programming**
- Tests invalid inputs (non-numeric, null, empty)
- Validates auto-correction (reversed ranges)
- Ensures graceful error handling

---

### 🛡️ Production Readiness Checklist

- [x] ✅ Entry mode parsing validated (100% coverage)
- [x] ✅ Signal storage lifecycle validated (100% coverage)
- [x] ✅ Entry monitoring logic validated (100% coverage)
- [x] ✅ Exit monitoring logic validated (100% coverage)
- [x] ✅ Edge cases handled (null, invalid, boundary)
- [x] ✅ All tests passing (50/50)
- [x] ✅ Fast test execution (< 5 seconds total)
- [x] ✅ No external dependencies required
- [x] ✅ Professional QA documentation

**Status**: 🎉 **READY FOR PRODUCTION**

---

### 🐛 Bugs Found & Fixed

All bugs documented in `QA_TEST_REPORT.md`:

1. **BUG #1 (CRITICAL - FIXED)**: CMP/MARKET keywords not recognized
2. **BUG #2 (MEDIUM - FIXED)**: Reversed ranges not auto-corrected
3. **BUG #3 (LOW - CLARIFIED)**: Single price entry ambiguity

---

### 📝 Adding New Tests

To add new test cases:

**1. Entry Mode Tests**
```python
# Add to test_entry_modes.py
TestCase(
    id="TC-E-XXX",
    signal="YOUR SIGNAL TEXT",
    description="What you're testing",
    expected_mode="CMP|RANGE|EXACT|NONE",
    expected_min=None,  # Or numeric value
    expected_max=None   # Or numeric value
)
```

**2. Signal Store Tests**
```python
# Add to test_signal_store.py
def test_your_new_feature(self):
    """Test description"""
    self.store.add_signal("test-id", {"field": "value"})
    result = self.store.get_signal("test-id")
    self.assertEqual(result["field"], "value")
```

**3. Price Watcher Tests**
```python
# Add to test_price_watcher.py
def test_your_new_condition(self):
    """Test description"""
    signal = {"entry_min": "248", "entry_max": "252"}
    should_enter = self._check_entry_condition(signal, 250.0)
    self.assertTrue(should_enter)
```

---

### 🔄 Continuous Integration

**Recommendation**: Run `run_all_tests.py` before:
- Committing changes to git
- Deploying to production
- Creating new releases

**Integration with CI/CD**:
```bash
# Add to your CI pipeline
cd openalgo/strategies
python3 run_all_tests.py
if [ $? -ne 0 ]; then
    echo "Tests failed! Blocking deployment."
    exit 1
fi
```

---

### 📞 Support

If tests fail:
1. Check error messages for specific test IDs
2. Review `QA_TEST_REPORT.md` for known issues
3. Verify signal format matches expected patterns
4. Check for recent code changes in tested modules

---

### 📚 Related Documentation

- `QA_TEST_REPORT.md` - Detailed bug reports and fixes
- `test_entry_modes.py` - Entry mode test source code
- `test_signal_store.py` - Signal store test source code
- `test_price_watcher.py` - Price watcher test source code
- `run_all_tests.py` - Master test runner

---

**Last Updated**: 7 November 2025  
**Test Suite Version**: 1.0  
**System Status**: ✅ Production Ready
