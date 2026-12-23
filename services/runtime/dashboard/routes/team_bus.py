"""routes/team_bus.py — 사내 연락망(team_bus) + 피클1 최근 활동 노출 (261219-893 후속 9번).

GET /api/team-bus →
  pickle1_last_action : ~/.hermes/state/pickle1_last_action.json (없으면 null)
  log                 : redis team:log 최근 30줄 (JSON 으로 파싱, 깨진 줄은 raw)
  topics / asks       : 대화판 표시용 요약
6초 캐시. LLM 토큰 0.
"""
from __future__ import annotations

import json
import os
import socket
import threading
import time
from pathlib import Path

HOME = Path.home()
STATE = HOME / ".hermes" / "state" / "pickle1_last_action.json"
_CACHE = {"ts": 0.0, "data": None}
_LOCK = threading.Lock()
TTL = 6.0


def _rcmd(*args, timeout=1.0):
    try:
        s = socket.create_connection(("127.0.0.1", 6379), timeout=timeout)
    except OSError:
        return None
    try:
        s.settimeout(timeout)
        parts = [b"*%d\r\n" % len(args)]
        for a in args:
            b = str(a).encode("utf-8")
            parts.append(b"$%d\r\n" % len(b) + b + b"\r\n")
        s.sendall(b"".join(parts))
        buf = b""
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
            if buf.endswith(b"\r\n"):
                break
        text = buf.decode("utf-8", "replace").strip()
        if not text:
            return []
        # 배열 응답: *N\r\n$L\r\n...  → 줄 단위로 나뉜 값 목록으로 단순화
        out = []
        for line in text.split("\r\n"):
            line = line.strip()
            if not line or line.startswith("*") or (line.startswith("$") and line[1:].isdigit()):
                continue
            out.append(line)
        return out
    except Exception:
        return None
    finally:
        try:
            s.close()
        except Exception:
            pass


def _load_jsonl(lines):
    out = []
    for ln in lines or []:
        try:
            out.append(json.loads(ln))
        except Exception:
            out.append({"raw": ln[:400]})
    return out


def payload():
    p1 = None
    try:
        p1 = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        p1 = None
    log_lines = _rcmd("LRANGE", "team:log", "0", "29") or []
    log = _load_jsonl(log_lines)
    asks_raw = _rcmd("LRANGE", "team:asks", "0", "19") or []
    return {
        "ok": True,
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "pickle1_last_action": p1,
        "log": log,
        "log_count": len(log),
        "asks": _load_jsonl(asks_raw)[:10],
    }


def serve(handler):
    with _LOCK:
        if _CACHE["data"] is None or time.time() - _CACHE["ts"] > TTL:
            try:
                _CACHE["data"] = payload()
            except Exception as exc:  # noqa: BLE001
                _CACHE["data"] = {"ok": False, "error": str(exc)[:200], "log": []}
            _CACHE["ts"] = time.time()
        data = _CACHE["data"]
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", str(len(raw)))
        handler.end_headers()
        handler.wfile.write(raw)
    except Exception:
        pass
    return True
