# Test Suite

Comprehensive test suite for the Telegram Signal Parser system.

## Test Organization

### Parser Tests
- **`test_parser_expiry_logic.py`** - Tests instrument-specific expiry calculation (NIFTY/BANKNIFTY → Tuesday, SENSEX → Thursday)
- **`test_parser_reentry_behavior.py`** - Verifies RE-ENTRY signals generate unique hashes and bypass deduplication
- **`test_parser_comprehensive.py`** - 93 edge cases covering all parsing scenarios (94% pass rate)
- **`test_parser_critical_fixes.py`** - Validates critical customer fixes (comma formatting, verbose patterns, CE/PE validation)
- **`test_parser_failure_analysis.py`** - Customer impact analysis of failed test cases
- **`test_parser_integration.py`** - Real-world Telegram message scenarios (100% pass rate)

### AI Parser Tests
- **`test_ai_parser_integration.py`** - Tests Gemini-powered AI parser vs Regex parser (requires GEMINI_API_KEY)

### Deduplication Tests
- **`test_deduplication_expiry.py`** - Ensures different expiry dates create unique signals (weekly/monthly rollover support)

### Production Tests
- **`test_production_readiness.py`** - Final production readiness assessment with complete system validation

## Running Tests

```bash
# Run all tests (quick)
cd tests
./run_all_tests.sh

# Individual tests
python test_parser_comprehensive.py      # Full edge case suite
python test_parser_integration.py        # Real-world scenarios
python test_deduplication_expiry.py      # Expiry-based dedup
python test_parser_expiry_logic.py       # Expiry calculation
python test_parser_reentry_behavior.py   # RE-ENTRY detection

# AI Parser test (requires GEMINI_API_KEY in .env)
python test_ai_parser_integration.py

# Production readiness
python test_production_readiness.py
```

## Test Coverage

- **94% pass rate** on comprehensive suite (88/93 tests)
- **100% pass rate** on real-world integration scenarios
- All critical customer-impacting issues resolved
- Ready for production deployment

## Key Test Scenarios

### Parser Features
✅ Indian number formatting (24,000 with commas)  
✅ Verbose/conversational language ("targets are...", "stop loss at...")  
✅ Multiple target formats (T1/T2/T3, slash, comma, emoji 🎯)  
✅ Various stoploss patterns (STOP LOSS, SL, SL:, SL@)  
✅ Instrument variations (NF→NIFTY, BNF→BANKNIFTY)  
✅ Option type formats (CALL→CE, PUT→PE)  
✅ RE-ENTRY signal detection  
✅ Noise filtering (ORDER ACTIVATED, PREMIUM SERVICE, etc.)  

### Deduplication
✅ Expiry-based uniqueness (weekly/monthly rollover)  
✅ RE-ENTRY bypass (same signal, different hash)  
✅ Hash stability across format variations  

### Edge Cases
✅ Unicode & special characters  
✅ Malformed inputs  
✅ Boundary values  
✅ Missing components validation
