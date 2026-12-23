#!/usr/bin/env python3
"""redis_ticket_guard.py — Redis(:6379) ticket claim lock & short-TTL cache."""
import json
import redis

_R = redis.Redis(host="127.0.0.1", port=6379, db=0, decode_responses=True, socket_timeout=0.5)

def acquire_claim_lock(ticket_id: str, worker: str, ttl_sec: int = 1800) -> bool:
    return bool(_R.set(f"mw:lock:ticket:{ticket_id}", worker, nx=True, ex=ttl_sec))

def release_claim_lock(ticket_id: str) -> None:
    _R.delete(f"mw:lock:ticket:{ticket_id}")

def get_cached(key: str):
    raw = _R.get(f"mw:cache:{key}")
    return json.loads(raw) if raw else None

def set_cached(key: str, value, ttl_sec: int = 15) -> None:
    _R.set(f"mw:cache:{key}", json.dumps(value, ensure_ascii=False), ex=ttl_sec)

if __name__ == "__main__":
    assert _R.ping() is True
    assert acquire_claim_lock("SMOKE-1", "gemini_auto", 10) is True
    assert acquire_claim_lock("SMOKE-1", "gemini_auto_2", 10) is False
    release_claim_lock("SMOKE-1")
    set_cached("smoke", {"ok": True}, 10)
    assert get_cached("smoke") == {"ok": True}
    _R.delete("mw:cache:smoke")
    print("REDIS_GUARD_OK")
