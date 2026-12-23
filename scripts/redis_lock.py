#!/usr/bin/env python3
"""redis_lock.py — Redis(:6379) 분산 락 + 429 서킷 브레이커 헬퍼 (261223-CORE-REDIS-CF).

- 락: SET NX EX (redis_lock_cache.py 재사용, 표준 socket RESP). Redis 불통 시 flock 폴백.
- 429 서킷 브레이커: 무료 LLM 429 가 잇달으면 모델별로 TTL 동안 열림(open).
  Redis 키 `mw:cb:{model}` 에 until 타임스탬프를 EX 로 저장, 불통 시 JSON 파일 폴백.
- 의존: redis_lock_cache (있으면), 아니면 자체 RESP 최소 구현.
"""
import argparse
import fcntl
import json
import os
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

try:
    import redis_lock_cache as _RLC  # noqa: E402
except Exception:  # pragma: no cover
    _RLC = None

FALLBACK_DIR = Path(os.environ.get("HERMES_REDIS_FALLBACK_DIR", str(Path.home() / ".hermes/runtime/redis_fallback")))
FALLBACK_DIR.mkdir(parents=True, exist_ok=True)
CB_JSON = FALLBACK_DIR / "circuit_breaker.json"
CB_KEY = "mw:cb:{}"
CB_DEFAULT_TTL = int(os.environ.get("HERMES_429_CB_TTL", "180"))
CB_DEFAULT_THRESHOLD = int(os.environ.get("HERMES_429_CB_THRESHOLD", "2"))


def _redis_alive() -> bool:
    try:
        return bool(_RLC and _RLC.ping())
    except Exception:
        return False


# ---------- 분산 락 ----------
def acquire_lock(resource: str, owner: str, ttl: int = 300) -> bool:
    """Redis SET NX EX. Redis 불통이면 flock 폴백(같은 호스트 한정)."""
    if _redis_alive():
        try:
            if _RLC.acquire_lock(resource, owner, ttl):
                return True
            return False
        except Exception:
            pass
    # flock 폴백: 파일 잠금을 비블로킹으로 시도하고 성공 시 유지(해제 전까지).
    lp = FALLBACK_DIR / ("lock_%s.flock" % _safe(resource))
    try:
        fd = os.open(str(lp), os.O_CREAT | os.O_RDWR, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.ftruncate(fd, 0)
        os.write(fd, ("%s|%d" % (owner, int(time.time()) + ttl)).encode())
        _HELD_LOCKS[resource] = fd
        return True
    except Exception:
        try:
            os.close(fd)
        except Exception:
            pass
        return False


_HELD_LOCKS = {}


def release_lock(resource: str, owner: str = None) -> bool:
    if _redis_alive():
        try:
            if _RLC.release_lock(resource, owner):
                return True
        except Exception:
            pass
    fd = _HELD_LOCKS.pop(resource, None)
    if fd is not None:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
            return True
        except Exception:
            pass
    return False


def _safe(s: str) -> str:
    return "".join(c if c.isalnum() or c in "-_." else "_" for c in s)[:80]


# ---------- 429 서킷 브레이커 ----------
def _cb_file_load() -> dict:
    try:
        return json.loads(CB_JSON.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _cb_file_save(d: dict) -> None:
    try:
        CB_JSON.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def circuit_open(model: str, ttl: int = None, threshold: int = None) -> bool:
    """모델 서킷이 지금 열려(차단) 있는가."""
    ttl = CB_DEFAULT_TTL if ttl is None else ttl
    now = time.time()
    if _redis_alive():
        try:
            raw = _RLC._resp_cmd("GET", CB_KEY.format(model))
            if raw:
                try:
                    until = float(json.loads(raw).get("until", 0))
                except Exception:
                    until = 0
                if until > now:
                    return True
        except Exception:
            pass
    d = _cb_file_load().get(model) or {}
    return float(d.get("until", 0)) > now


def record_429(model: str, ttl: int = None, threshold: int = None) -> bool:
    """429 발생 기록. 임계치 넘으면 서킷을 ttl 초 동안 연다. 열렸으면 True."""
    ttl = CB_DEFAULT_TTL if ttl is None else ttl
    threshold = CB_DEFAULT_THRESHOLD if threshold is None else threshold
    now = time.time()
    fails = 1
    if _redis_alive():
        try:
            key = CB_KEY.format(model)
            raw = _RLC._resp_cmd("GET", key)
            if raw:
                try:
                    fails = int(json.loads(raw).get("fails", 0)) + 1
                except Exception:
                    fails = 1
            payload = json.dumps({"fails": fails, "until": now + ttl if fails >= threshold else 0})
            _RLC._resp_cmd("SET", key, payload, "EX", str(max(ttl, 60)))
            if fails >= threshold:
                return True
        except Exception:
            pass
    d = _cb_file_load()
    r = d.get(model) or {"fails": 0, "until": 0}
    if r.get("until", 0) and r["until"] <= now:
        r = {"fails": 0, "until": 0}
    r["fails"] = int(r.get("fails", 0)) + 1
    if r["fails"] >= threshold:
        r["until"] = now + ttl
    d[model] = r
    _cb_file_save(d)
    return r.get("until", 0) > now


def record_success(model: str) -> None:
    """성공하면 서킷을 닫는다(리셋)."""
    if _redis_alive():
        try:
            _RLC._resp_cmd("DEL", CB_KEY.format(model))
        except Exception:
            pass
    d = _cb_file_load()
    if model in d:
        d.pop(model, None)
        _cb_file_save(d)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Redis 분산락 + 429 서킷 브레이커")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("ping")
    p = sub.add_parser("lock"); p.add_argument("resource"); p.add_argument("owner"); p.add_argument("--ttl", type=int, default=300)
    p = sub.add_parser("unlock"); p.add_argument("resource"); p.add_argument("--owner", default=None)
    p = sub.add_parser("cb-open"); p.add_argument("model")
    p = sub.add_parser("cb-429"); p.add_argument("model"); p.add_argument("--ttl", type=int, default=None)
    p = sub.add_parser("cb-ok"); p.add_argument("model")
    sub.add_parser("smoke")
    a = ap.parse_args(argv)
    if a.cmd in (None, "ping"):
        print("PONG" if _redis_alive() else "FALLBACK")
        return 0 if _redis_alive() else 1
    if a.cmd == "lock":
        print("ACQUIRED" if acquire_lock(a.resource, a.owner, a.ttl) else "BUSY"); return 0
    if a.cmd == "unlock":
        print("RELEASED" if release_lock(a.resource, a.owner) else "FAILED"); return 0
    if a.cmd == "cb-open":
        print("OPEN" if circuit_open(a.model) else "CLOSED"); return 0
    if a.cmd == "cb-429":
        print("OPEN" if record_429(a.model, a.ttl) else "COUNTED"); return 0
    if a.cmd == "cb-ok":
        record_success(a.model); print("RESET"); return 0
    if a.cmd == "smoke":
        ok = _redis_alive()
        r = "SMOKE-%d" % os.getpid()
        assert acquire_lock(r, "t1", 10) is True
        assert acquire_lock(r, "t2", 10) is False, "double-lock must fail"
        assert release_lock(r, "t1") is True
        m = "smoke-model-%d" % os.getpid()
        record_success(m)
        assert circuit_open(m) is False
        assert record_429(m, ttl=30, threshold=2) is False
        assert record_429(m, ttl=30, threshold=2) is True
        assert circuit_open(m) is True
        record_success(m)
        assert circuit_open(m) is False
        print("REDIS_LOCK_SMOKE_OK redis=%s" % ok)
        return 0


if __name__ == "__main__":
    sys.exit(main())
