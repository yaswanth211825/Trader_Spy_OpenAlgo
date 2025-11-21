#!/bin/bash
# Run all test suites for the Telegram Signal Parser

echo "========================================"
echo "Running All Parser Tests"
echo "========================================"
echo ""

cd "$(dirname "$0")/.."

echo "📋 Test 1: Parser Expiry Logic"
echo "----------------------------------------"
python tests/test_parser_expiry_logic.py
echo ""

echo "📋 Test 2: Parser Re-Entry Behavior"
echo "----------------------------------------"
python tests/test_parser_reentry_behavior.py
echo ""

echo "📋 Test 3: Expiry-Based Deduplication"
echo "----------------------------------------"
python tests/test_deduplication_expiry.py
echo ""

echo "📋 Test 4: Parser Critical Fixes"
echo "----------------------------------------"
python tests/test_parser_critical_fixes.py
echo ""

echo "📋 Test 5: Comprehensive Parser Test (93 test cases)"
echo "----------------------------------------"
python tests/test_parser_comprehensive.py | tail -15
echo ""

echo "📋 Test 6: Real-World Integration Test"
echo "----------------------------------------"
python tests/test_parser_integration.py
echo ""

echo "========================================"
echo "✅ All Tests Complete"
echo "========================================"
echo ""
echo "For detailed analysis, run:"
echo "  python tests/test_parser_failure_analysis.py"
echo "  python tests/test_production_readiness.py"
