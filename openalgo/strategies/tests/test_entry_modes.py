#!/usr/bin/env python3
"""
Test Cases for Entry Mode Detection
====================================
Professional QA Test Suite for Redis Trading Strategy

Run this file to test all entry mode variations and identify bugs.

Usage:
    python3 test_entry_modes.py
"""

import sys
import os
import re
import json

# ANSI Colors for test output
GREEN = '\033[92m'
RED = '\033[91m'
YELLOW = '\033[93m'
BLUE = '\033[94m'
RESET = '\033[0m'


# Inline copy of parse_free_text_signal for testing
def parse_free_text_signal(text):
    """
    Fallback parser for free-text like your example:
    "BUY SENSEX 84700PE Range 230 to 240 TARGETS 260/340/450 EXPIRY 6th NOVEMBER"
    """
    s = {"original": text}
    # Handle optional RE-ENTRY prefix before BUY/SELL
    s["action"] = re.search(r'(?:RE-?ENTRY\s+)?(BUY|SELL)', text, re.I)
    s["action"] = s["action"].group(1).upper() if s["action"] else None

    under = re.search(r'(?:RE-?ENTRY\s+)?(?:BUY|SELL)\s+([A-Z0-9_]+)', text, re.I)
    s["underlying"] = under.group(1).upper() if under else None

    opt = re.search(r'(\d+)\s*(CE|PE)', text, re.I)
    if opt:
        s["strike"] = int(opt.group(1))
        s["option_type"] = opt.group(2).upper()

    # Check for CMP/MARKET entry keywords first (takes precedence)
    # Patterns: "ENTRY CMP", "ENTRY @ CMP", "ENTRY AT MARKET", "ENTRY MARKET", 
    #           "@ CMP", "@ CURRENT MARKET PRICE", "AT CMP", etc.
    cmp_pattern = r'\b(?:ENTRY\s+)?(?:@\s*)?(?:AT\s+)?(?:CURRENT\s+)?(?:MARKET(?:\s+PRICE)?|CMP)\b'
    if re.search(cmp_pattern, text, re.I):
        # Explicitly mark as CMP entry - leave entry_min/entry_max empty
        s["entry_mode"] = "CMP"
        # Don't set entry_min/entry_max - this signals CMP entry to price_watcher
    else:
        # Check for entry range (e.g., "Range 248 to 251")
        rng = re.search(r'Range\s+(\d+\.?\d*)\s*(?:to|-)\s*(\d+\.?\d*)', text, re.I)
        if rng:
            val1 = float(rng.group(1))
            val2 = float(rng.group(2))
            # Auto-correct reversed ranges
            s["entry_min"] = min(val1, val2)
            s["entry_max"] = max(val1, val2)
            s["entry_mode"] = "RANGE"
        else:
            # Check for single entry price (e.g., "ENTRY 250" or "@ 250")
            entry_single = re.search(r'(?:ENTRY|@)\s*(\d+\.?\d*)', text, re.I)
            if entry_single:
                # Treat single price as exact entry point (range with same min/max)
                price_val = float(entry_single.group(1))
                s["entry_min"] = price_val
                s["entry_max"] = price_val
                s["entry_mode"] = "EXACT"

    # Also check for "price" keyword (legacy support)
    price_single = re.search(r'\bprice\s*[:=]?\s*(\d+\.?\d*)', text, re.I)
    if price_single and "entry_min" not in s:
        s["price"] = float(price_single.group(1))

    targets = re.search(r'TARGETS?\s+([\d\/,\. ]+)', text, re.I)
    if targets:
        raw = re.sub(r'[^0-9/,\.\s]', '', targets.group(1))
        s["targets"] = [float(x) for x in re.split(r'[\/,]\s*', raw) if x.strip()]

    # stoploss patterns: SL 210 or STOPLOSS 210 or SL 205-210
    sl1 = re.search(r'\b(?:SL|STOPLOSS)\s*(\d+\.?\d*)', text, re.I)
    if sl1:
        s["stoploss"] = float(sl1.group(1))
    else:
        slrng = re.search(r'\b(?:SL|STOPLOSS)\s*(\d+\.?\d*)\s*(?:to|-|~)\s*(\d+\.?\d*)', text, re.I)
        if slrng:
            a = float(slrng.group(1)); b = float(slrng.group(2))
            s["stoploss"] = min(a, b)

    expiry = re.search(r'EXPIRY\s+(.+)$', text, re.I)
    if expiry:
        s["expiry"] = expiry.group(1).strip()

    # Quantity in lots or units: support "LOTS 2" or "QTY 150"
    m_lots = re.search(r'\bLOTS?\s*(\d+)\b', text, re.I)
    if m_lots:
        s["lots"] = int(m_lots.group(1))
    m_qty = re.search(r'\bQTY\s*(\d+)\b', text, re.I)
    if m_qty:
        s["quantity"] = int(m_qty.group(1))

    return s


class TestCase:
    """Represents a single test case"""
    def __init__(self, test_id, signal_text, expected_mode, expected_min=None, expected_max=None, description=""):
        self.test_id = test_id
        self.signal_text = signal_text
        self.expected_mode = expected_mode
        self.expected_min = expected_min
        self.expected_max = expected_max
        self.description = description
        self.passed = False
        self.actual_mode = None
        self.actual_min = None
        self.actual_max = None
        self.error = None


def run_test(test_case):
    """Execute a single test case"""
    try:
        signal = parse_free_text_signal(test_case.signal_text)
        
        # Extract actual values
        test_case.actual_mode = signal.get('entry_mode', 'NONE')
        test_case.actual_min = signal.get('entry_min')
        test_case.actual_max = signal.get('entry_max')
        
        # Check if test passed
        mode_match = test_case.actual_mode == test_case.expected_mode
        
        if test_case.expected_mode == 'CMP':
            # For CMP, entry_min and entry_max should be None or empty
            range_match = (test_case.actual_min is None or test_case.actual_min == '') and \
                         (test_case.actual_max is None or test_case.actual_max == '')
        elif test_case.expected_mode == 'RANGE' or test_case.expected_mode == 'EXACT':
            # For RANGE/EXACT, check min and max values
            range_match = (test_case.actual_min == test_case.expected_min and 
                          test_case.actual_max == test_case.expected_max)
        else:  # NONE
            range_match = True
        
        test_case.passed = mode_match and range_match
        
    except Exception as e:
        test_case.passed = False
        test_case.error = str(e)


def print_test_result(test_case):
    """Pretty print a test result"""
    status = f"{GREEN}✅ PASS{RESET}" if test_case.passed else f"{RED}❌ FAIL{RESET}"
    
    print(f"\n{BLUE}[{test_case.test_id}]{RESET} {status}")
    print(f"  📝 Signal: {test_case.signal_text}")
    if test_case.description:
        print(f"  📋 Description: {test_case.description}")
    
    print(f"  Expected: Mode={test_case.expected_mode}", end="")
    if test_case.expected_min is not None:
        print(f", Min={test_case.expected_min}, Max={test_case.expected_max}", end="")
    print()
    
    print(f"  Actual:   Mode={test_case.actual_mode}", end="")
    if test_case.actual_min is not None:
        print(f", Min={test_case.actual_min}, Max={test_case.actual_max}", end="")
    print()
    
    if test_case.error:
        print(f"  {RED}Error: {test_case.error}{RESET}")


def main():
    """Run all test cases"""
    print("=" * 80)
    print("🧪 ENTRY MODE TEST SUITE - Professional QA Testing")
    print("=" * 80)
    
    # Define all test cases
    test_cases = [
        # Test Suite 1: CMP Entry Variations
        TestCase(
            "TC-E-001",
            "BUY NIFTY 25250CE ENTRY CMP SL 245 TARGET 253",
            "CMP",
            description="Standard CMP entry"
        ),
        TestCase(
            "TC-E-002",
            "BUY NIFTY 25250CE ENTRY @ CMP SL 245 TARGET 253",
            "CMP",
            description="CMP with @ symbol"
        ),
        TestCase(
            "TC-E-003",
            "BUY NIFTY 25250CE ENTRY AT MARKET SL 245 TARGET 253",
            "CMP",
            description="ENTRY AT MARKET"
        ),
        TestCase(
            "TC-E-004",
            "BUY NIFTY 25250CE ENTRY @ CURRENT MARKET PRICE SL 245",
            "CMP",
            description="Full phrase: @ CURRENT MARKET PRICE"
        ),
        TestCase(
            "TC-E-005",
            "BUY NIFTY 25250CE ENTRY MARKET SL 245 TARGET 253",
            "CMP",
            description="ENTRY MARKET"
        ),
        TestCase(
            "TC-E-006",
            "BUY NIFTY 25250CE @ CMP SL 245 TARGET 253",
            "CMP",
            description="Just @ CMP without ENTRY keyword"
        ),
        TestCase(
            "TC-E-007",
            "BUY NIFTY 25250CE AT CMP SL 245 TARGET 253",
            "CMP",
            description="AT CMP without ENTRY keyword"
        ),
        TestCase(
            "TC-E-008",
            "BUY NIFTY 25250CE MARKET PRICE SL 245 TARGET 253",
            "CMP",
            description="Just MARKET PRICE"
        ),
        TestCase(
            "TC-E-009",
            "BUY NIFTY 25250CE CURRENT MARKET PRICE SL 245",
            "CMP",
            description="CURRENT MARKET PRICE phrase"
        ),
        
        # Test Suite 2: Range Entry
        TestCase(
            "TC-E-010",
            "BUY NIFTY 25250CE Range 248 to 251 SL 245 TARGET 253",
            "RANGE",
            248.0,
            251.0,
            description="Standard range entry"
        ),
        TestCase(
            "TC-E-011",
            "BUY NIFTY 25250CE Range 248-251 SL 245 TARGET 253",
            "RANGE",
            248.0,
            251.0,
            description="Range with hyphen separator"
        ),
        TestCase(
            "TC-E-012",
            "BUY NIFTY 25250CE Range 251 to 248 SL 245 TARGET 253",
            "RANGE",
            248.0,
            251.0,
            description="Reversed range (should auto-correct)"
        ),
        
        # Test Suite 3: Exact Price Entry
        TestCase(
            "TC-E-013",
            "BUY NIFTY 25250CE ENTRY 250 SL 245 TARGET 253",
            "EXACT",
            250.0,
            250.0,
            description="Single entry price (exact)"
        ),
        TestCase(
            "TC-E-014",
            "BUY NIFTY 25250CE @ 250 SL 245 TARGET 253",
            "EXACT",
            250.0,
            250.0,
            description="@ symbol with price"
        ),
        
        # Test Suite 4: No Entry Specified (Default to CMP)
        TestCase(
            "TC-E-015",
            "BUY NIFTY 25250CE SL 245 TARGET 253",
            "NONE",
            description="No entry specified (should default to CMP in price_watcher)"
        ),
        
        # Test Suite 5: Complex Signals
        TestCase(
            "TC-E-016",
            "BUY SENSEX 83000CE Range 350 to 360 STOPLOSS 345 TARGETS 390/450/574 EXPIRY 13th NOVEMBER",
            "RANGE",
            350.0,
            360.0,
            description="Full complex signal with range"
        ),
        TestCase(
            "TC-E-017",
            "SELL BANKNIFTY 52000PE ENTRY CMP STOPLOSS 180 TARGET 150 EXPIRY 06NOV25",
            "CMP",
            description="SELL signal with CMP entry"
        ),
    ]
    
    # Run all tests
    passed = 0
    failed = 0
    
    for test in test_cases:
        run_test(test)
        print_test_result(test)
        
        if test.passed:
            passed += 1
        else:
            failed += 1
    
    # Summary
    print("\n" + "=" * 80)
    print(f"📊 TEST SUMMARY")
    print("=" * 80)
    print(f"Total Tests: {len(test_cases)}")
    print(f"{GREEN}Passed: {passed}{RESET}")
    print(f"{RED}Failed: {failed}{RESET}")
    
    success_rate = (passed / len(test_cases)) * 100
    print(f"Success Rate: {success_rate:.1f}%")
    
    if failed == 0:
        print(f"\n{GREEN}🎉 ALL TESTS PASSED! System is ready for production.{RESET}")
        return 0
    else:
        print(f"\n{RED}⚠️  {failed} TEST(S) FAILED. Please review and fix bugs.{RESET}")
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
