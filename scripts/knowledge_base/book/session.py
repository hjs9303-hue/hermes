"""Book 대화 상태의 공통 영속 저장소."""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
import fcntl
from pathlib import Path
from threading import Lock
from typing import Iterator

_PATH = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes")) / "runtime" / "book_sessions.json"
_LOCK = Lock()
SESSION_TTL_SECONDS = 900
DURABLE_ACTION_TTL_SECONDS = {
    "await_material": 30 * 24 * 60 * 60,
    "retry_ready": 7 * 24 * 60 * 60,
    "delivery_failed": 7 * 24 * 60 * 60,
}


def scope_key(profile: str, platform: str, chat_id: str | int) -> str:
    """Return the v2 Book state key shared by direct and gateway adapters."""
    profile_name = str(profile or "").strip()
    platform_name = str(platform or "").strip().casefold()
    chat = str(chat_id).strip()
    if not profile_name or not platform_name or not chat:
        raise ValueError("book state scope requires profile, platform, and chat_id")
    return f"book:v2:{profile_name}:{platform_name}:{chat}"


@contextmanager
def _process_lock() -> Iterator[None]:
    """Serialize the shared JSON store across all bot processes."""
    lock_path = _PATH.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _load() -> dict:
    try:
        return json.loads(_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save(state: dict) -> None:
    _PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = _PATH.with_suffix(f".{os.getpid()}.tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(_PATH)


def get(state_key: str, legacy_key: str | None = None) -> dict:
    with _LOCK:
        with _process_lock():
            state = _load()
            key = str(state_key)
            item = dict(state.get(key, {}))
            if item and item.get("expires_at", 0) < time.time():
                state.pop(key, None)
                _save(state)
                item = {}
            if not item and legacy_key is not None:
                old_key = str(legacy_key)
                legacy = dict(state.get(old_key, {}))
                if legacy and legacy.get("expires_at", 0) >= time.time():
                    legacy["schema_version"] = 2
                    legacy["migrated_from"] = old_key
                    state[key] = legacy
                    state.pop(old_key, None)
                    _save(state)
                    item = legacy
            return item


def put(state_key: str, **values) -> dict:
    with _LOCK:
        with _process_lock():
            state = _load()
            current = state.setdefault(str(state_key), {})
            current.update(values)
            current["schema_version"] = 2
            action = str(current.get("action") or "")
            ttl = DURABLE_ACTION_TTL_SECONDS.get(action, SESSION_TTL_SECONDS)
            current["expires_at"] = time.time() + ttl
            _save(state)
            return dict(current)


def clear(state_key: str, legacy_key: str | None = None) -> None:
    with _LOCK:
        with _process_lock():
            state = _load()
            state.pop(str(state_key), None)
            if legacy_key is not None:
                state.pop(str(legacy_key), None)
            _save(state)
