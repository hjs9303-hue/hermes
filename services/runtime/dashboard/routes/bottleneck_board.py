"""routes/bottleneck_board.py — 협업관제 '병목 숫자판' 단일 숫자 출처 (261217-DB10, keyring_3_4).

GET /api/bottleneck-board → 네 숫자(수신율·배정까지·살아있음·선점 잠금)를
각각 '어디서 셌는지(source)'와 함께 돌려준다. 화면(bottleneck_board.html)은
이 엔드포인트만 읽으므로 숫자 출처가 하나다. 8초 캐시로 폰에서 열어도 가볍다.
LLM 토큰 0. 못 잰 값은 null + note(지어내지 않음).
"""
from __future__ import annotations
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query

import json
import os
import re
import socket
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path.home()
BDATA = HOME / ".hermes" / "services/runtime/dashboard/bottleneck_data.json"
AGENT_STATE = HOME / ".hermes" / "state" / "agent_state.json"
QUEUE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
STREAM = "q:events:stream"
_CACHE = {"ts": 0.0, "data": None}
_LOCK = threading.Lock()
TTL = 8.0


# ------------------------------------------------------------------ redis(stdlib)
class _NeedMore(Exception):
    pass


def _parse(buf, i=0):
    if i >= len(buf):
        raise _NeedMore()
    t = buf[i:i + 1]
    nl = buf.find(b"\r\n", i)
    if nl < 0:
        raise _NeedMore()
    line = buf[i + 1:nl]
    if t in (b"+", b"-"):
        return line.decode("utf-8", "replace"), nl + 2
    if t == b":":
        return int(line), nl + 2
    if t == b"$":
        n = int(line)
        if n < 0:
            return None, nl + 2
        if len(buf) < nl + 2 + n + 2:
            raise _NeedMore()
        return buf[nl + 2:nl + 2 + n].decode("utf-8", "replace"), nl + 2 + n + 2
    if t == b"*":
        n = int(line)
        if n < 0:
            return None, nl + 2
        out, j = [], nl + 2
        for _ in range(n):
            v, j = _parse(buf, j)
            out.append(v)
        return out, j
    raise _NeedMore()


def rcmd(*args, timeout=0.6):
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
            try:
                return _parse(buf)[0]
            except _NeedMore:
                continue
        try:
            return _parse(buf)[0]
        except Exception:
            return None
    except Exception:
        return None
    finally:
        try:
            s.close()
        except Exception:
            pass


def scan(pattern, limit=8):
    cur = "0"
    keys = []
    for _ in range(limit):
        r = rcmd("SCAN", cur, "MATCH", pattern, "COUNT", 500)
        if not isinstance(r, list) or len(r) != 2:
            break
        cur = str(r[0] or "0")
        keys.extend(r[1] or [])
        if cur == "0":
            break
    return keys


# ------------------------------------------------------------------ 숫자 4종
def _parse_at(s):
    s = str(s or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
        try:
            d = datetime.strptime(s, fmt)
            return d if d.tzinfo else d.replace(tzinfo=KST)
        except Exception:
            continue
    return None


def receive_rate(now):
    rows = rcmd("XREVRANGE", STREAM, "+", "-", "COUNT", 3000)
    if not isinstance(rows, list):
        return {"per_min_5m": None, "per_min_60m": None, "n_5m": None, "n_60m": None,
                "last_event_at": None,
                "source": "redis:%s" % STREAM, "note": "Redis 스트림을 읽지 못했습니다"}
    n5 = n60 = 0
    last = None
    for row in rows:
        try:
            fields = row[1]
        except Exception:
            continue
        d = {}
        for k in range(0, len(fields) - 1, 2):
            d[fields[k]] = fields[k + 1]
        t = _parse_at(d.get("at"))
        if t is None:
            continue
        if last is None or t > last:
            last = t
        age = (now - t).total_seconds()
        if 0 <= age <= 300:
            n5 += 1
        if 0 <= age <= 3600:
            n60 += 1
    return {"per_min_5m": round(n5 / 5.0, 1), "per_min_60m": round(n60 / 60.0, 1),
            "n_5m": n5, "n_60m": n60,
            "last_event_at": last.isoformat(timespec="seconds") if last else None,
            "source": "redis:%s(at 필드 · 표본 %d건)" % (STREAM, len(rows))}


def claim_wait(now):
    try:
        d = json.loads(BDATA.read_text(encoding="utf-8"))
        for st in d.get("stages") or []:
            if st.get("stage") == "선점 대기":
                return {"median_min": st.get("median"), "avg_min": st.get("avg"), "n": st.get("n"),
                        "source": "bottleneck_data.json:선점 대기(claimed_at−approved_at)"}
    except Exception:
        pass
    vals = []
    try:
        for p in qdb_query.list_paths(QUEUE, "대기"):
            txt = p.read_text(encoding="utf-8", errors="ignore")[:2000]
            m = re.search(r"^created:\s*\"?([0-9T:+\- ]+)", txt, re.M)
            if not m:
                continue
            try:
                c = datetime.fromisoformat(m.group(1).strip())
            except Exception:
                continue
            if c.tzinfo is None:
                c = c.replace(tzinfo=KST)
            vals.append((now - c).total_seconds() / 60.0)
    except Exception:
        pass
    if not vals:
        return {"median_min": None, "avg_min": None, "n": 0,
                "source": "큐 파일(대기 폴더 created)", "note": "잴 자료 없음"}
    vals.sort()
    return {"median_min": round(vals[len(vals) // 2], 1),
            "avg_min": round(sum(vals) / len(vals), 1), "n": len(vals),
            "source": "큐 파일(대기 폴더 created 직접 계산)"}


def alive():
    working = pid_ok = None
    src = ""
    try:
        st = json.loads(AGENT_STATE.read_text(encoding="utf-8"))
        agents = st.get("agents") or {}
        working = pid_ok = 0
        for who, v in agents.items():
            if str(v.get("state") or "").lower() != "working":
                continue
            working += 1
            pid = v.get("pid")
            try:
                if pid:
                    os.kill(int(pid), 0)
                    pid_ok += 1
            except Exception:
                pass
        src = "agent_state.json(working 중 PID 생존)"
    except Exception:
        src = "agent_state.json(읽기 실패)"
    pres = scan("q:presence:*")
    return {"working": working, "pid_alive": pid_ok, "presence": len(pres) if pres is not None else None,
            "source": src + " + redis:q:presence:*"}


def claim_locks():
    locks = scan("mw:lock:ticket:*") or []
    prog = scan("inprogress:*") or []
    return {"locks": len(locks), "in_progress_workers": len(prog),
            "lock_ids": [x.split(":")[-1] for x in locks[:10]],
            "source": "redis:mw:lock:ticket:* + inprogress:*"}


def payload():
    now = datetime.now(KST)
    recv = receive_rate(now)
    wait = claim_wait(now)
    al = alive()
    lk = claim_locks()
    return {
        "ok": True,
        "updated_at": now.isoformat(timespec="seconds"),
        "cards": [
            {"key": "receive", "label": "수신율", "unit": "건/분", "value": recv.get("per_min_5m"),
             "detail": "최근 5분 %s건 · 60분 %s건 · 마지막 %s" % (
                 recv.get("n_5m"), recv.get("n_60m"), (recv.get("last_event_at") or "–")[11:16] or "–"),
             **recv},
            {"key": "assign", "label": "배정까지", "unit": "분", "value": wait.get("median_min"),
             "detail": "중앙값 · 평균 %s분 · 표본 %s건" % (wait.get("avg_min"), wait.get("n")),
             **wait},
            # 값은 '지금 신호가 살아 있는 일꾼 수'(presence 키). PID 생존은 상세에 함께 적는다.
            # 일꾼이 한 번짜리 셸로 선점하면 PID 는 곧 죽으므로 값으로 쓰면 늘 0으로 보인다.
            {"key": "alive", "label": "살아있음", "unit": "명", "value": al.get("presence"),
             "detail": "작업 표시 %s명 · PID 생존 %s명 (presence 신호 기준)" % (
                 al.get("working"), al.get("pid_alive")),
             **al},
            {"key": "lock", "label": "선점 잠금", "unit": "개", "value": lk.get("in_progress_workers"),
             "detail": "지금 티켓을 쥔 일꾼 %s명 · Redis 잠금 키 %s개(큐는 폴더 잠금 방식)" % (
                 lk.get("in_progress_workers"), lk.get("locks")),
             **lk},
        ],
    }



# ---------------------------------------------------------------- 261217-9921
# before_after_data.json 이 오래되면 '요청이 온 김에' 뒤에서 한 번 다시 잰다.
# 새 타이머를 만들지 않는다. 화면 응답은 지금 값을 그대로 즉시 돌려주고,
# 다시 재는 일은 데몬 스레드가 맡으므로 요청이 느려지지 않는다.
_BA_PATH = HOME / ".hermes" / "services/runtime/dashboard/before_after_data.json"
_BA_SCRIPT = HOME / ".hermes" / "scripts" / "before_after_stats.py"
_BA_TTL = 600.0
_BA_STATE = {"running": False}


def _ba_age():
    try:
        return time.time() - _BA_PATH.stat().st_mtime
    except Exception:
        return None


def _ba_refresh():
    if _BA_STATE["running"]:
        return
    _BA_STATE["running"] = True
    try:
        import subprocess as _sp
        import sys as _sys
        _sp.run([_sys.executable, str(_BA_SCRIPT), "--if-stale", "540", "--quiet"],
                capture_output=True, timeout=120)
    except Exception:
        pass
    finally:
        _BA_STATE["running"] = False


def maybe_refresh_before_after():
    age = _ba_age()
    if age is not None and age < _BA_TTL:
        return False
    if _BA_STATE["running"]:
        return False
    try:
        threading.Thread(target=_ba_refresh, daemon=True).start()
        return True
    except Exception:
        return False


def serve(handler):
    try:
        maybe_refresh_before_after()
    except Exception:
        pass
    with _LOCK:
        if _CACHE["data"] is None or time.time() - _CACHE["ts"] > TTL:
            try:
                _CACHE["data"] = payload()
                _CACHE["ts"] = time.time()
            except Exception as exc:  # noqa: BLE001
                _CACHE["data"] = {"ok": False, "error": str(exc)[:200], "cards": []}
                _CACHE["ts"] = time.time()
        data = _CACHE["data"]
    try:
        from routes import standardize_api_envelope as _std_env
        data = _std_env(data, 200)
    except Exception:
        pass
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


if __name__ == "__main__":
    print(json.dumps(payload(), ensure_ascii=False, indent=1))
