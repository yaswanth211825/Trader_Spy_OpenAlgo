"""
Core modules for Redis-based trading strategy execution.

Modules:
- signal_store: Redis-based signal persistence and lifecycle management
- price_watcher: WebSocket-based LTP monitoring for entry/exit triggers
- entry_verifier: Optional broker order status verification (legacy)
"""

__version__ = "1.0.0"
__all__ = ["signal_store", "price_watcher", "entry_verifier"]
