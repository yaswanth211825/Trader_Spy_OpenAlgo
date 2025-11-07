#!/usr/bin/env python3
"""
Master Test Runner - Run All Unit Tests
========================================
Runs all unit test suites for the trading system:
- Entry mode parsing (test_entry_modes.py)
- Signal storage (test_signal_store.py)
- Price monitoring (test_price_watcher.py)

Usage:
    python3 run_all_tests.py
"""

import sys
import subprocess
import os

TESTS = [
    ("Entry Mode Parser", "test_entry_modes.py"),
    ("Signal Store (Redis)", "test_signal_store.py"),
    ("Price Watcher (WebSocket)", "test_price_watcher.py"),
]

def run_test_file(name, filename):
    """Run a single test file and return results"""
    print("=" * 80)
    print(f"🧪 Running: {name}")
    print("=" * 80)
    
    try:
        result = subprocess.run(
            ["python3", filename],
            cwd=os.path.dirname(__file__) or ".",
            capture_output=False,
            timeout=30
        )
        return result.returncode == 0
    except subprocess.TimeoutExpired:
        print(f"❌ {name} timed out!")
        return False
    except Exception as e:
        print(f"❌ {name} failed to run: {e}")
        return False


def main():
    """Run all tests and report overall status"""
    print("\n")
    print("╔" + "=" * 78 + "╗")
    print("║" + " " * 20 + "OPENALGO TRADING SYSTEM TEST SUITE" + " " * 24 + "║")
    print("╚" + "=" * 78 + "╝")
    print("\n")
    
    results = {}
    
    for name, filename in TESTS:
        success = run_test_file(name, filename)
        results[name] = success
        print("\n")
    
    # Print overall summary
    print("╔" + "=" * 78 + "╗")
    print("║" + " " * 30 + "FINAL SUMMARY" + " " * 35 + "║")
    print("╚" + "=" * 78 + "╝")
    print()
    
    all_passed = True
    for name, success in results.items():
        status = "✅ PASSED" if success else "❌ FAILED"
        print(f"  {status:12} - {name}")
        if not success:
            all_passed = False
    
    print()
    print("=" * 80)
    
    if all_passed:
        print("🎉 ALL TEST SUITES PASSED! System is ready for production.")
        print()
        print("✅ Validated Components:")
        print("   - Entry mode parsing (CMP, RANGE, EXACT)")
        print("   - Signal storage and lifecycle management")
        print("   - Entry monitoring via WebSocket")
        print("   - Exit monitoring (SL/Target triggers)")
        print()
        return 0
    else:
        print("❌ SOME TEST SUITES FAILED. Review errors above.")
        print()
        return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
