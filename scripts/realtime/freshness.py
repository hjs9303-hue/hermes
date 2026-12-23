"""Freshness verification loop for realtime data."""
from __future__ import annotations

from typing import Any
from datetime import datetime, timezone, timedelta
import threading

from realtime.hub import hub
from realtime.db import ensure_table, save_market_data


_stale_threshold_seconds = 300
_verification_interval_seconds = 60
_running = False
_timer = None


def _verify() -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    stale = []
    stale_symbols = []
    fresh = []
    for key, result in hub._cache.items():
        meta = result.get("meta", {})
        collected_at = meta.get("collected_at")
        status = meta.get("status", "unknown")
        if collected_at is None or status != "ok":
            stale.append({"key": key, "reason": "missing collected_at or not ok"})
            stale_symbols.append(meta.get("symbol"))
            continue
        try:
            collected_dt = datetime.fromisoformat(collected_at)
            if collected_dt.tzinfo is None:
                collected_dt = collected_dt.replace(tzinfo=timezone.utc)
            age = (now - collected_dt).total_seconds()
            if age > _stale_threshold_seconds:
                stale.append({"key": key, "age_seconds": age})
                stale_symbols.append(meta.get("symbol"))
            else:
                fresh.append({"key": key, "age_seconds": age})
        except Exception:
            stale.append({"key": key, "reason": "invalid collected_at"})
            stale_symbols.append(meta.get("symbol"))
    return {
        "checked": len(hub._cache),
        "fresh": len(fresh),
        "stale": len(stale),
        "stale_symbols": stale_symbols,
        "stale_details": stale,
        "threshold_seconds": _stale_threshold_seconds,
        "verified_at": now.isoformat(),
    }


def start_loop(interval_seconds: int = _verification_interval_seconds, stale_threshold_seconds: int = _stale_threshold_seconds) -> None:
    global _running, _timer, _stale_threshold_seconds
    _stale_threshold_seconds = stale_threshold_seconds
    _running = True
    ensure_table()

    def _loop():
        if not _running:
            return
        report = _verify()
        if report["stale"] > 0:
            for sym in report["stale_symbols"]:
                try:
                    parts = [k for k in hub._cache.keys() if sym in k]
                    for part in parts:
                        hub.get(sym, refresh=True)
                except Exception:
                    pass
        _timer = threading.Timer(interval_seconds, _loop)
        _timer.daemon = True
        _timer.start()

    _loop()


def stop_loop() -> None:
    global _running
    _running = False
    if _timer:
        _timer.cancel()


def verify_once() -> dict[str, Any]:
    return _verify()
