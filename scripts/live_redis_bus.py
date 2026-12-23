#!/usr/bin/env python3
"""N100 Redis(:6379) 실시간 상태 SSOT · 15초 TTL 하트비트 · Pub/Sub · 긴급 지시 훅 (0토큰, 의존성 0)."""
import json
import os
import re
import socket
import threading
import time

ALIVE_TTL_SEC = 15
HEARTBEAT_INTERVAL_SEC = 10
EVENT_CHANNEL = "board:events"
RECENT_KEY = "board:events:recent"
RECENT_MAX = 100
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379/0")
_SECRET_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{20,}|sk-[0-9A-Za-z\-_]{16,}|nvapi-[0-9A-Za-z\-_]{16,})")
REDIS_HOST = os.environ.get("HERMES_REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.environ.get("HERMES_REDIS_PORT", "6379"))


def enabled() -> bool:
    return os.environ.get("REDIS_LIVE_V1", "1") != "0"


def _resp_cmd(*args: str, timeout: float = 0.5):
    """의존성 없는 초경량 Redis RESP 클라이언트 (0.5초 타임아웃)."""
    buf = [f"*{len(args)}\r\n".encode()]
    for a in args:
        b = str(a).encode("utf-8")
        buf.append(f"${len(b)}\r\n".encode() + b + b"\r\n")
    with socket.create_connection((REDIS_HOST, REDIS_PORT), timeout=timeout) as s:
        s.settimeout(timeout)
        s.sendall(b"".join(buf))
        data = s.recv(65536)
    if not data:
        return None
    prefix = data[:1]
    if prefix == b"+":
        return data[1:].split(b"\r\n", 1)[0].decode("utf-8", errors="ignore")
    if prefix == b":":
        return int(data[1:].split(b"\r\n", 1)[0])
    if prefix == b"$":
        head, rest = data[1:].split(b"\r\n", 1)
        n = int(head)
        if n < 0:
            return None
        return rest[:n].decode("utf-8", errors="ignore")
    if prefix == b"*":
        lines = data.split(b"\r\n")
        out = []
        i = 1
        while i < len(lines) - 1:
            if lines[i].startswith(b"$"):
                n = int(lines[i][1:])
                if n >= 0 and i + 1 < len(lines):
                    out.append(lines[i + 1].decode("utf-8", errors="ignore"))
                i += 2
            else:
                i += 1
        return out
    return None


def heartbeat(worker_id: str, ticket_id: str = "-", state: str = "working") -> bool:
    if not enabled():
        return False
    try:
        payload = json.dumps({"worker": worker_id, "ticket": ticket_id, "state": state, "ts": int(time.time())}, ensure_ascii=False)
        _resp_cmd("SETEX", f"worker:{worker_id}:alive", str(ALIVE_TTL_SEC), payload)
        _resp_cmd("PUBLISH", "board:events", json.dumps({"type": "hb", "worker": worker_id, "ticket": ticket_id, "state": state}, ensure_ascii=False))
        return True
    except Exception:
        return False


def is_alive(worker_id: str) -> dict | None:
    if not enabled():
        return None
    try:
        raw = _resp_cmd("GET", f"worker:{worker_id}:alive")
        return json.loads(raw) if raw else None
    except Exception:
        return None


def list_alive_workers() -> list[dict]:
    if not enabled():
        return []
    try:
        keys = _resp_cmd("KEYS", "worker:*:alive") or []
        out = []
        for k in keys:
            raw = _resp_cmd("GET", k)
            if raw:
                try:
                    out.append(json.loads(raw))
                except Exception:
                    pass
        return out
    except Exception:
        return []


def push_urgent(worker_id: str, msg: str) -> bool:
    if not enabled():
        return False
    try:
        _resp_cmd("RPUSH", f"urgent:{worker_id}", msg)
        _resp_cmd("PUBLISH", "board:events", json.dumps({"type": "urgent", "worker": worker_id, "msg": msg[:120]}, ensure_ascii=False))
        return True
    except Exception:
        return False


def pop_urgent(worker_id: str) -> str | None:
    if not enabled():
        return None
    try:
        return _resp_cmd("LPOP", f"urgent:{worker_id}")
    except Exception:
        return None



# --- 261222-LIVE-P0-BUS muse_4_2_7 보완: 제미나이 회신 §3(1) API 이름 호환 ---
def redis_enabled() -> bool:
    return enabled()


def _sanitize(text: str) -> str:
    return _SECRET_RE.sub("[REDACTED]", str(text or ""))


def publish_event(ev_type: str, worker_id: str, ticket_id: str = "", note: str = "") -> bool:
    """PUBLISH board:events + 최근 100건 링버퍼(board:events:recent)."""
    if not enabled():
        return False
    try:
        msg = json.dumps({"ev": ev_type, "worker": worker_id, "ticket": ticket_id,
                          "note": _sanitize(note)[:200], "ts": time.time()}, ensure_ascii=False)
        _resp_cmd("PUBLISH", EVENT_CHANNEL, msg)
        _resp_cmd("LPUSH", RECENT_KEY, msg)
        _resp_cmd("LTRIM", RECENT_KEY, "0", str(RECENT_MAX - 1))
        return True
    except Exception:
        return False


def check_urgent(worker_id: str) -> str | None:
    """LPOP urgent:<id> 훅 (pop_urgent 별칭, 회신 §3(3))."""
    return pop_urgent(worker_id)


def start_heartbeat_thread(worker_id: str, ticket_id: str = "-",
                           interval: float = HEARTBEAT_INTERVAL_SEC,
                           state: str = "working") -> threading.Event:
    """일꾼 경로 1줄 흡수용 10초 주기 하트비트 데몬 스레드. stop.set()으로 종료."""
    stop = threading.Event()
    if not enabled():
        stop.set()
        return stop
    def _loop():
        while not stop.is_set():
            heartbeat(worker_id, ticket_id, state=state)
            stop.wait(interval)
    threading.Thread(target=_loop, daemon=True,
                     name=f"live-heartbeat-{worker_id}").start()
    return stop


if __name__ == "__main__":
    pong = _resp_cmd("PING")
    ok_hb = heartbeat("__selftest__", "LIVE-P0-BUS")
    al = is_alive("__selftest__")
    push_urgent("__selftest__", "stop-test")
    popped = pop_urgent("__selftest__")
    assert pong == "PONG" and ok_hb and al and popped == "stop-test"
    _resp_cmd("DEL", "worker:__selftest__:alive")
    print("LIVE_REDIS_BUS_SELFTEST_OK")
