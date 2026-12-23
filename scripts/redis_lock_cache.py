#!/usr/bin/env python3
"""Redis(:6379) 실시간 분산 잠금 및 에이전트 상태 캐시 (261216-224).

외부 패키지 없이 Python 표준 socket(RESP)로 1ms 이내 통신하며,
Redis 장애·타임아웃 시 예외 없이 안전 폴백(False/None)을 반환한다.
"""
import argparse
import json
import os
import socket
import sys

REDIS_HOST = os.environ.get("HERMES_REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.environ.get("HERMES_REDIS_PORT", "6379"))


def _encode_resp(*args) -> bytes:
    parts = [f"*{len(args)}\r\n".encode("utf-8")]
    for a in args:
        b = str(a).encode("utf-8")
        parts.append(f"${len(b)}\r\n".encode("utf-8"))
        parts.append(b + b"\r\n")
    return b"".join(parts)


def _read_line(sock: socket.socket, buf: bytearray) -> bytes:
    while True:
        idx = buf.find(b"\r\n")
        if idx != -1:
            line = bytes(buf[:idx])
            del buf[: idx + 2]
            return line
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("EOF")
        buf.extend(chunk)


def _read_exact(sock: socket.socket, buf: bytearray, n: int) -> bytes:
    while len(buf) < n:
        chunk = sock.recv(4096)
        if not chunk:
            raise ConnectionError("EOF")
        buf.extend(chunk)
    out = bytes(buf[:n])
    del buf[:n]
    return out


def _resp_cmd(*args, timeout: float = 0.5):
    try:
        with socket.create_connection((REDIS_HOST, REDIS_PORT), timeout=timeout) as s:
            s.settimeout(timeout)
            s.sendall(_encode_resp(*args))
            buf = bytearray()
            head = _read_line(s, buf)
            if not head:
                return None
            prefix, payload = head[:1], head[1:]
            if prefix == b"+":
                return payload.decode("utf-8", "replace")
            if prefix == b":":
                return int(payload)
            if prefix == b"$":
                length = int(payload)
                if length < 0:
                    return None
                data = _read_exact(s, buf, length + 2)[:-2]
                return data.decode("utf-8", "replace")
            return None
    except Exception:
        return None


def ping() -> bool:
    return _resp_cmd("PING") == "PONG"


def acquire_lock(resource: str, owner: str, ttl: int = 300) -> bool:
    return _resp_cmd("SET", f"lock:{resource}", owner, "NX", "EX", str(ttl)) == "OK"


def get_lock_owner(resource: str):
    return _resp_cmd("GET", f"lock:{resource}")


def release_lock(resource: str, owner: str = None) -> bool:
    key = f"lock:{resource}"
    if owner is not None:
        lua = 'if redis.call("get", KEYS[1]) == ARGV[1] then return redis.call("del", KEYS[1]) else return 0 end'
        res = _resp_cmd("EVAL", lua, "1", key, str(owner))
        if isinstance(res, int):
            return res == 1
        # EVAL 실패/미지원 시 안전 폴백
        cur = get_lock_owner(resource)
        if cur is not None and cur != str(owner):
            return False
    res = _resp_cmd("DEL", key)
    return isinstance(res, int) and res >= 0


def set_inprogress(agent: str, ticket_id: str, ttl: int = 1800) -> bool:
    return _resp_cmd("SET", f"inprogress:{agent}", ticket_id, "EX", str(ttl)) == "OK"


def clear_inprogress(agent: str) -> bool:
    res = _resp_cmd("DEL", f"inprogress:{agent}")
    return isinstance(res, int) and res >= 0


def get_inprogress(agent: str):
    return _resp_cmd("GET", f"inprogress:{agent}")


def set_agent_state(agent: str, record: dict, ttl: int = 3600) -> bool:
    raw = json.dumps(record, ensure_ascii=False)
    return _resp_cmd("SET", f"agent_state:{agent}", raw, "EX", str(ttl)) == "OK"


def get_agent_state(agent: str):
    raw = _resp_cmd("GET", f"agent_state:{agent}")
    if not raw:
        return None
    try:
        d = json.loads(raw)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Redis(:6379) 잠금 및 상태 캐시")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("ping")
    p_lk = sub.add_parser("lock")
    p_lk.add_argument("resource")
    p_lk.add_argument("owner")
    p_lk.add_argument("--ttl", type=int, default=300)
    p_ul = sub.add_parser("unlock")
    p_ul.add_argument("resource")
    p_ul.add_argument("--owner", default=None)
    p_ow = sub.add_parser("owner")
    p_ow.add_argument("resource")
    p_st = sub.add_parser("state-get")
    p_st.add_argument("agent")
    args = ap.parse_args(argv)
    if args.cmd in (None, "ping"):
        ok = ping()
        print("PONG" if ok else "UNAVAILABLE")
        sys.exit(0 if ok else 1)
    if args.cmd == "lock":
        ok = acquire_lock(args.resource, args.owner, args.ttl)
        print("ACQUIRED" if ok else "BUSY")
        sys.exit(0 if ok else 1)
    if args.cmd == "unlock":
        ok = release_lock(args.resource, args.owner)
        print("RELEASED" if ok else "FAILED")
        sys.exit(0 if ok else 1)
    if args.cmd == "owner":
        print(get_lock_owner(args.resource) or "")
        sys.exit(0)
    if args.cmd == "state-get":
        print(json.dumps(get_agent_state(args.agent) or {}, ensure_ascii=False))
        sys.exit(0)


if __name__ == "__main__":
    main()
