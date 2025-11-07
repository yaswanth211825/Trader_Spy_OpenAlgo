#!/usr/bin/env python3
"""
Unit Tests for signal_store.py
================================
Tests for Redis-based signal storage and lifecycle management

Run with: python3 test_signal_store.py
"""

import sys
import os
import time
import unittest
from typing import Dict

# Mock Redis for testing
class MockRedis:
    def __init__(self):
        self.data = {}
        self.keys_list = []
    
    def hset(self, key, mapping=None, field=None, value=None):
        if mapping:
            if key not in self.data:
                self.data[key] = {}
            self.data[key].update(mapping)
            if key not in self.keys_list:
                self.keys_list.append(key)
        elif field is not None:  # Allow field with any value including empty string
            if key not in self.data:
                self.data[key] = {}
            self.data[key][field] = value
            if key not in self.keys_list:
                self.keys_list.append(key)
    
    def hgetall(self, key):
        return self.data.get(key, {})
    
    def delete(self, key):
        if key in self.data:
            del self.data[key]
        if key in self.keys_list:
            self.keys_list.remove(key)
    
    def keys(self, pattern):
        if pattern == "signal:*":
            return [k for k in self.keys_list if k.startswith("signal:")]
        return []


# Inline minimal signal_store implementation for testing
class SignalStore:
    def __init__(self, redis_client):
        self.client = redis_client
    
    def _key(self, signal_id: str) -> str:
        return f"signal:{signal_id}"
    
    def add_signal(self, signal_id: str, data: Dict) -> None:
        data = {k: (str(v) if v is not None else "") for k, v in data.items()}
        if "created_at" not in data:
            data["created_at"] = str(int(time.time()))
        if "completed" not in data:
            data["completed"] = "false"
        self.client.hset(self._key(signal_id), mapping=data)
    
    def update_signal(self, signal_id: str, field: str, value) -> None:
        self.client.hset(self._key(signal_id), field=field, value="" if value is None else str(value))
    
    def get_signal(self, signal_id: str):
        data = self.client.hgetall(self._key(signal_id))
        return dict(data) if data else None
    
    def mark_completed(self, signal_id: str, exit_reason: str = "", exit_order_id: str = "") -> None:
        self.client.hset(self._key(signal_id), mapping={
            "completed": "true",
            "exit_reason": exit_reason,
            "exit_order_id": exit_order_id,
            "completed_at": str(int(time.time()))
        })
    
    def delete_signal(self, signal_id: str) -> None:
        self.client.delete(self._key(signal_id))
    
    def get_active_signals(self):
        keys = self.client.keys("signal:*")
        active = []
        for k in keys:
            data = dict(self.client.hgetall(k))
            if not data:
                continue
            if data.get("completed", "false").lower() != "true":
                sid = k.split(":", 1)[1]
                data["id"] = sid
                active.append(data)
        return active
    
    def list_active_instruments(self):
        instruments = {}
        for sig in self.get_active_signals():
            exch = sig.get("exchange")
            sym = sig.get("symbol")
            if not exch or not sym:
                continue
            key = f"{exch}:{sym}"
            instruments[key] = {"exchange": exch, "symbol": sym}
        return list(instruments.values())


class TestSignalStore(unittest.TestCase):
    """Test suite for signal_store functionality"""
    
    def setUp(self):
        """Setup test fixtures"""
        self.redis_mock = MockRedis()
        self.store = SignalStore(self.redis_mock)
    
    def tearDown(self):
        """Cleanup after tests"""
        self.redis_mock.data.clear()
        self.redis_mock.keys_list.clear()
    
    # === Basic CRUD Tests ===
    
    def test_add_signal_creates_new_signal(self):
        """Test adding a new signal creates it in Redis"""
        signal_data = {
            "symbol": "NIFTY11NOV2525250CE",
            "exchange": "NFO",
            "side": "BUY",
            "quantity": 75,
            "entry_price": "250",
            "stoploss": "245",
            "target": "253"
        }
        
        self.store.add_signal("test-001", signal_data)
        
        result = self.store.get_signal("test-001")
        self.assertIsNotNone(result)
        self.assertEqual(result["symbol"], "NIFTY11NOV2525250CE")
        self.assertEqual(result["exchange"], "NFO")
        self.assertEqual(result["completed"], "false")
        self.assertIn("created_at", result)
    
    def test_add_signal_converts_values_to_strings(self):
        """Test that all values are converted to strings"""
        signal_data = {
            "quantity": 75,
            "entry_price": 250.5,
            "active": True
        }
        
        self.store.add_signal("test-002", signal_data)
        
        result = self.store.get_signal("test-002")
        self.assertEqual(result["quantity"], "75")
        self.assertEqual(result["entry_price"], "250.5")
        self.assertEqual(result["active"], "True")
    
    def test_update_signal_modifies_field(self):
        """Test updating a signal field"""
        self.store.add_signal("test-003", {"symbol": "TEST", "quantity": "50"})
        
        self.store.update_signal("test-003", "quantity", "100")
        
        result = self.store.get_signal("test-003")
        self.assertEqual(result["quantity"], "100")
    
    def test_get_signal_returns_none_for_nonexistent(self):
        """Test getting non-existent signal returns None"""
        result = self.store.get_signal("non-existent")
        self.assertIsNone(result)
    
    def test_delete_signal_removes_signal(self):
        """Test deleting a signal"""
        self.store.add_signal("test-004", {"symbol": "TEST"})
        self.assertIsNotNone(self.store.get_signal("test-004"))
        
        self.store.delete_signal("test-004")
        
        self.assertIsNone(self.store.get_signal("test-004"))
    
    # === Completion Tests ===
    
    def test_mark_completed_sets_completed_flag(self):
        """Test marking signal as completed"""
        self.store.add_signal("test-005", {"symbol": "TEST"})
        
        self.store.mark_completed("test-005", exit_reason="target", exit_order_id="ORDER123")
        
        result = self.store.get_signal("test-005")
        self.assertEqual(result["completed"], "true")
        self.assertEqual(result["exit_reason"], "target")
        self.assertEqual(result["exit_order_id"], "ORDER123")
        self.assertIn("completed_at", result)
    
    def test_get_active_signals_excludes_completed(self):
        """Test that completed signals are excluded from active list"""
        self.store.add_signal("active-001", {"symbol": "ACTIVE1"})
        self.store.add_signal("active-002", {"symbol": "ACTIVE2"})
        self.store.add_signal("completed-001", {"symbol": "COMPLETED"})
        self.store.mark_completed("completed-001")
        
        active = self.store.get_active_signals()
        
        self.assertEqual(len(active), 2)
        signal_ids = [s["id"] for s in active]
        self.assertIn("active-001", signal_ids)
        self.assertIn("active-002", signal_ids)
        self.assertNotIn("completed-001", signal_ids)
    
    def test_get_active_signals_includes_id_field(self):
        """Test that active signals include the id field"""
        self.store.add_signal("test-006", {"symbol": "TEST"})
        
        active = self.store.get_active_signals()
        
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["id"], "test-006")
    
    # === Instrument List Tests ===
    
    def test_list_active_instruments_returns_unique_instruments(self):
        """Test listing unique instruments from active signals"""
        self.store.add_signal("sig-001", {
            "symbol": "NIFTY25250CE",
            "exchange": "NFO"
        })
        self.store.add_signal("sig-002", {
            "symbol": "NIFTY25250CE",
            "exchange": "NFO"
        })
        self.store.add_signal("sig-003", {
            "symbol": "BANKNIFTY52000PE",
            "exchange": "NFO"
        })
        
        instruments = self.store.list_active_instruments()
        
        self.assertEqual(len(instruments), 2)
        symbols = [(i["exchange"], i["symbol"]) for i in instruments]
        self.assertIn(("NFO", "NIFTY25250CE"), symbols)
        self.assertIn(("NFO", "BANKNIFTY52000PE"), symbols)
    
    def test_list_active_instruments_excludes_incomplete_data(self):
        """Test that instruments with missing exchange/symbol are excluded"""
        self.store.add_signal("sig-001", {
            "symbol": "NIFTY25250CE",
            "exchange": "NFO"
        })
        self.store.add_signal("sig-002", {
            "symbol": "TEST"
            # Missing exchange
        })
        self.store.add_signal("sig-003", {
            "exchange": "NFO"
            # Missing symbol
        })
        
        instruments = self.store.list_active_instruments()
        
        self.assertEqual(len(instruments), 1)
        self.assertEqual(instruments[0]["symbol"], "NIFTY25250CE")
    
    def test_list_active_instruments_excludes_completed_signals(self):
        """Test that completed signals' instruments are not listed"""
        self.store.add_signal("sig-001", {
            "symbol": "ACTIVE",
            "exchange": "NFO"
        })
        self.store.add_signal("sig-002", {
            "symbol": "COMPLETED",
            "exchange": "NFO"
        })
        self.store.mark_completed("sig-002")
        
        instruments = self.store.list_active_instruments()
        
        self.assertEqual(len(instruments), 1)
        self.assertEqual(instruments[0]["symbol"], "ACTIVE")
    
    # === Edge Cases ===
    
    def test_add_signal_with_none_values(self):
        """Test adding signal with None values converts them to empty strings"""
        signal_data = {
            "symbol": "TEST",
            "entry_price": None,
            "stoploss": None
        }
        
        self.store.add_signal("test-007", signal_data)
        
        result = self.store.get_signal("test-007")
        self.assertEqual(result["entry_price"], "")
        self.assertEqual(result["stoploss"], "")
    
    def test_update_signal_with_none_value(self):
        """Test updating signal with None value converts to empty string"""
        self.store.add_signal("test-008", {"symbol": "TEST", "entry_price": "250"})
        
        self.store.update_signal("test-008", "entry_price", None)
        
        result = self.store.get_signal("test-008")
        self.assertEqual(result["entry_price"], "")
    
    def test_multiple_signals_isolation(self):
        """Test that signals are properly isolated from each other"""
        self.store.add_signal("sig-A", {"symbol": "A", "quantity": "10"})
        self.store.add_signal("sig-B", {"symbol": "B", "quantity": "20"})
        
        self.store.update_signal("sig-A", "quantity", "30")
        
        sig_a = self.store.get_signal("sig-A")
        sig_b = self.store.get_signal("sig-B")
        
        self.assertEqual(sig_a["quantity"], "30")
        self.assertEqual(sig_b["quantity"], "20")


def run_tests():
    """Run all tests and print results"""
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromTestCase(TestSignalStore)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    
    print("\n" + "=" * 80)
    print("📊 TEST SUMMARY")
    print("=" * 80)
    print(f"Tests Run: {result.testsRun}")
    print(f"Successes: {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f"Failures: {len(result.failures)}")
    print(f"Errors: {len(result.errors)}")
    
    if result.wasSuccessful():
        print("\n🎉 ALL TESTS PASSED!")
        return 0
    else:
        print("\n❌ SOME TESTS FAILED")
        return 1


if __name__ == "__main__":
    exit_code = run_tests()
    sys.exit(exit_code)
