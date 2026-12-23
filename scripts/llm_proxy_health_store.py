"""Restart-safe health state for the local NVIDIA proxy.

The proxy is intentionally a single host service.  A tiny atomic JSON store
is enough here and avoids adding a database service just to retain model
quarantine across a controlled restart.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any


def _path() -> Path:
    home = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
    return home / "runtime" / "state" / "llm_proxy_health.json"


def _read() -> dict[str, Any]:
    path = _path()
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {"models": {}}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {"models": {}}


def _write(value: dict[str, Any]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".llm_proxy_health.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass


def _key(provider: str, model: str) -> str:
    return f"{provider.strip().lower()}::{model.strip().lower()}"


def load_active() -> dict[str, dict[str, Any]]:
    now = time.time()
    data = _read()
    models = data.get("models") if isinstance(data.get("models"), dict) else {}
    active = {
        key: value for key, value in models.items()
        if isinstance(value, dict) and float(value.get("cooldown_until", 0) or 0) > now
    }
    if len(active) != len(models):
        _write({"version": 1, "models": active})
    return active


def get(provider: str, model: str) -> dict[str, Any] | None:
    return load_active().get(_key(provider, model))


def quarantine(provider: str, model: str, *, cooldown_until: float, failures: int, error: str | None) -> None:
    models = load_active()
    models[_key(provider, model)] = {
        "provider": provider,
        "model": model,
        "cooldown_until": cooldown_until,
        "failures": failures,
        "last_error": error,
        "updated_at": time.time(),
    }
    _write({"version": 1, "models": models})


def clear(provider: str, model: str) -> None:
    models = load_active()
    if models.pop(_key(provider, model), None) is not None:
        _write({"version": 1, "models": models})
