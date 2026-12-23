#!/usr/bin/env python3
"""ledger_feed.py — 소통방(events.jsonl)의 지시를 지시원장(공유/지시원장/ledger.jsonl)으로 자동 흘려보낸다 (261216-90).

- 새 이벤트만 본다(state 파일에 byte offset 보관). 원문을 먼저 읽고 원장에 넣는다.
- 지시 후보 판정은 directive_funnel.is_candidate 를 그대로 쓴다(앱에서 온 지시성 메시지).
- 지시원장.py add 로 넣으므로 같은 원문은 한 줄로 합쳐진다(원문 해시).
- 실패해도 예외를 밖으로 던지지 않는다(기존 흐름을 망치지 않기 위해). 원문은 events.jsonl 에 그대로 남아 재시도 된다.
"""
import json, os, subprocess, sys
from pathlib import Path

HOME = Path.home()
SCRIPTS = HOME / ".hermes/scripts"
EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
LEDGER_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/지시원장")
LEDGER_PY = LEDGER_DIR / "지시원장.py"
STATE = HOME / ".hermes/state/ledger_feed.json"


def _candidate(e):
    try:
        sys.path.insert(0, str(SCRIPTS))
        import directive_funnel as df
        return df.is_candidate(e)
    except Exception:
        return None


def feed(events=None, state=None, ledger_py=None, dry_run=False):
    events = Path(events or EVENTS)
    state = Path(state or STATE)
    ledger_py = Path(ledger_py or LEDGER_PY)
    out = {"ok": True, "new": 0, "added": 0, "merged": 0, "ids": []}
    try:
        try:
            st = json.loads(state.read_text(encoding="utf-8"))
        except Exception:
            st = {}
        size = events.stat().st_size
        off = int(st.get("offset", 0))
        if off > size:  # 파일이 회전됨
            off = 0
        with events.open("rb") as f:
            f.seek(off)
            chunk = f.read()
        good = chunk.rfind(b"\n")
        if good < 0:
            return out
        lines = chunk[:good + 1].decode("utf-8", "replace").splitlines()
        new_off = off + good + 1
        added = merged = 0
        ids = []
        for ln in lines:
            ln = ln.strip()
            if not ln: continue
            try: e = json.loads(ln)
            except Exception: continue
            if not isinstance(e, dict): continue
            c = _candidate(e)
            if not c: continue
            out["new"] += 1
            if dry_run: continue
            cmd = [sys.executable, str(ledger_py), "add",
                   "--from-app", str(c.get("source") or ""),
                   "--from-who", str(c.get("source") or ""),
                   "--to", str(c.get("to") or "all") or "all",
                   "--text", c.get("text") or ""]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            try: j = json.loads((r.stdout or "").strip().splitlines()[-1])
            except Exception: j = {}
            if j.get("ok"):
                if j.get("merged"): merged += 1
                else: added += 1; ids.append(j.get("id"))
        out["added"] = added; out["merged"] = merged; out["ids"] = ids
        if not dry_run:
            st["offset"] = new_off
            st["updated"] = __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds")
            state.parent.mkdir(parents=True, exist_ok=True)
            tmp = state.with_suffix(".tmp")
            tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, state)
    except Exception as exc:
        out["ok"] = False; out["error"] = str(exc)[:200]
    return out


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", default=str(EVENTS))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--ledger-py", default=str(LEDGER_PY))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    print(json.dumps(feed(a.events, a.state, a.ledger_py, a.dry_run), ensure_ascii=False))
