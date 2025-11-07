"""
Signal Store
------------
Persistent storage for active trading signals using Redis Hashes.

Key format: signal:{signal_id}
Fields stored:
  symbol, exchange, entry_price, stoploss, target, quantity,
  side, completed, entry_order_id, entry_confirmed, filled_quantity, average_price,
  sl_order_id, target_order_id, exit_order_id, exit_reason, created_at

Additionally provides helpers to list active signals and manage lifecycle.
"""

import os
import time
from typing import Dict, List

try:
    import redis
except Exception as e:
    raise RuntimeError("Please install redis-py (pip install redis)") from e

REDIS_HOST = os.getenv("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))

_client = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)


def _key(signal_id: str) -> str:
    return f"signal:{signal_id}"


def add_signal(signal_id: str, data: Dict) -> None:
    data = {k: (str(v) if v is not None else "") for k, v in data.items()}
    if "created_at" not in data:
        data["created_at"] = str(int(time.time()))
    if "completed" not in data:
        data["completed"] = "false"
    _client.hset(_key(signal_id), mapping=data)


def update_signal(signal_id: str, field: str, value) -> None:
    _client.hset(_key(signal_id), field, "" if value is None else str(value))


def get_signal(signal_id: str):
    data = _client.hgetall(_key(signal_id))
    # Ensure plain dict
    return dict(data) if data else None  # type: ignore[arg-type]


def mark_completed(signal_id: str, exit_reason: str = "", exit_order_id: str = "") -> None:
    _client.hset(_key(signal_id), mapping={
        "completed": "true",
        "exit_reason": exit_reason,
        "exit_order_id": exit_order_id,
        "completed_at": str(int(time.time()))
    })


def delete_signal(signal_id: str) -> None:
    _client.delete(_key(signal_id))


def get_active_signals() -> List[Dict[str, str]]:
    keys = list(_client.keys("signal:*"))  # type: ignore[arg-type]
    active = []
    for k in keys:
        data = dict(_client.hgetall(k))  # type: ignore[arg-type]
        if not data:
            continue
        if data.get("completed", "false").lower() != "true":  # type: ignore[call-arg]
            # attach id
            sid = k.split(":", 1)[1]
            data["id"] = sid  # type: ignore[index]
            active.append(data)
    return active


def list_active_instruments() -> List[Dict[str, str]]:
    """Return unique list of instruments to subscribe: [{exchange, symbol}]"""
    instruments = {}
    for sig in get_active_signals():
        exch = sig.get("exchange")
        sym = sig.get("symbol")
        if not exch or not sym:
            continue
        key = f"{exch}:{sym}"
        instruments[key] = {"exchange": exch, "symbol": sym}
    return list(instruments.values())
