# -*- coding: utf-8 -*-
"""agent_state.py — 일꾼의 지금 상태를 한 곳에 적는 작은 장부 (261217-9903, keyring_3_2).

시간(20분/60분/30분)으로 점유를 짐작하던 것을 PID·상태 한 줄로 바꾸기 위한 파일.
토큰 0원. 네트워크 없음. 파일 하나만 쓴다.

  상태 파일: ~/.hermes/state/agent_state.json
  모양: {"agents": {"keyring_3_2": {"state": "working|idle|needs_help",
                                     "ticket": "261217-9903",
                                     "pid": 12345,          # 있으면 살아 있는지 본다
                                     "note": "...",
                                     "updated_at": "ISO",
                                     "pid_checked_at": "ISO"}}}
용법(CLI):
  agent_state.py set <agent> <state> [--ticket <id>] [--pid <n>] [--note "..."]
  agent_state.py get <agent>            # JSON 한 줄
  agent_state.py alive <pid>            # 살아 있으면 rc=0, 아니면 1
  agent_state.py working <agent>        # working 이고 pid 살아 있으면 rc=0
"""
from __future__ import annotations
import json, os, sys, time, argparse
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))
STATE_PATH = os.path.join(os.path.expanduser("~"), ".hermes", "state", "agent_state.json")
STATES = ("working", "idle", "needs_help", "blocked")


def _now_iso():
    return datetime.now(KST).replace(microsecond=0).isoformat()


def _read(path=None):
    path = path or STATE_PATH
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("agents"), dict):
            return d
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"agents": {}}


def _write(d, path=None):
    path = path or STATE_PATH
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def _norm(agent):
    return str(agent or "").strip().lower()


def pid_alive(pid):
    """PID 가 살아 있으면 True. 없거나 못 보면 None."""
    try:
        pid = int(pid)
    except Exception:
        return None
    if pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:
        return None
    # 좀비 확인 (리눅스)
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            st = f.read().decode("utf-8", "replace")
        if ") Z " in st:
            return False
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return True


def set_state(agent, state, ticket=None, pid=None, note="", path=None):
    a = _norm(agent)
    if not a:
        return False
    state = str(state or "").strip().lower()
    if state not in STATES:
        state = "idle"
    d = _read(path)
    rec = d["agents"].get(a) or {}
    if ticket is not None:
        rec["ticket"] = str(ticket or "")
    if pid is not None:
        rec["pid"] = int(pid) if str(pid).strip().lstrip("-").isdigit() else None
    if note or state in ("idle", "needs_help", "blocked"):
        rec["note"] = str(note or "")[:200]
    rec["state"] = state
    rec["updated_at"] = _now_iso()
    rec["last_seen"] = rec["updated_at"]
    if rec.get("pid"):
        rec["pid_checked_at"] = rec["updated_at"]
    d["agents"][a] = rec
    ok = _write(d, path)
    if path is None:
        try:
            import redis_lock_cache as _rlc
            _rlc.set_agent_state(a, rec)
            if state == "working" and rec.get("ticket"):
                _rlc.set_inprogress(a, rec["ticket"])
            elif state in ("idle", "needs_help", "blocked"):
                _rlc.clear_inprogress(a)
        except Exception:
            pass
    return ok


def touch(agent, ticke=None, path=None, **kw):  # 이름 맞춤용(오타 아님: ticke 인자 없음 무시)
    pass


def get_state(agent, path=None):
    a = _norm(agent)
    if path is None and a:
        try:
            import redis_lock_cache as _rlc
            cached = _rlc.get_agent_state(a)
            if isinstance(cached, dict) and cached:
                return cached
        except Exception:
            pass
    return _read(path)["agents"].get(a) or {}


def is_working(agent, path=None, check_pid=True):
    """working 이고, PID 가 있으면 살아 있는지까지 본다.

    반환 (verdict, rec):
      ("alive", rec)   — 일하는 중 (pid 살아 있음 또는 pid 없음)
      ("dead", rec)    — working 인데 pid 가 죽었다
      ("not_working", rec) — idle/needs_help 등
    """
    rec = get_state(agent, path)
    if not rec:
        return "unknown", {}
    if str(rec.get("state") or "") != "working":
        return "not_working", rec
    if check_pid and rec.get("pid"):
        alive = pid_alive(rec.get("pid"))
        if alive is False:
            return "dead", rec
    return "alive", rec


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("set"); sp.add_argument("agent"); sp.add_argument("state")
    sp.add_argument("--ticket", default=None); sp.add_argument("--pid", default=None)
    sp.add_argument("--note", default="")
    sp = sub.add_parser("get"); sp.add_argument("agent")
    sp = sub.add_parser("alive"); sp.add_argument("pid")
    sp = sub.add_parser("working"); sp.add_argument("agent")
    a = ap.parse_args(argv)
    if a.cmd == "set":
        ok = set_state(a.agent, a.state, ticket=a.ticket, pid=a.pid, note=a.note)
        print(json.dumps({"ok": ok, "state": get_state(a.agent)}, ensure_ascii=False)); return 0 if ok else 1
    if a.cmd == "get":
        print(json.dumps(get_state(a.agent), ensure_ascii=False)); return 0
    if a.cmd == "alive":
        v = pid_alive(a.pid); print(json.dumps({"pid": a.pid, "alive": v})); return 0 if v else 1
    if a.cmd == "working":
        v, rec = is_working(a.agent); print(json.dumps({"verdict": v, "rec": rec}, ensure_ascii=False))
        return 0 if v == "alive" else 1


if __name__ == "__main__":
    sys.exit(main())
