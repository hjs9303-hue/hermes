#!/usr/bin/env python3
"""브릿지 exec 접근기록에서 느린 명령(elapsed_ms)을 찾아 한 줄 JSON 으로 보고 (261219 PROP-038).

exec_mod.py 가 exec_done 줄에 elapsed_ms·rc·name 을 남긴다(2026-12-19). 이 스크립트는
최근 30분 안 exec_done 중 SLOW_MS(기본 30000) 넘은 것을 센다. hq_check_all 5분 묶음에 얹어 쓴다.
"""
import json, os, time
from datetime import datetime, timedelta, timezone

LOG = "/mnt/nas_10tb/hermes/04_에이전트_협업/다리_접근기록.jsonl"
KST = timezone(timedelta(hours=9))
SLOW_MS = int(os.environ.get("BRIDGE_SLOW_MS", "30000"))
WINDOW_MIN = int(os.environ.get("BRIDGE_SLOW_WINDOW_MIN", "30"))
TAIL_BYTES = 2 * 1024 * 1024


def main():
    now = datetime.now(KST)
    since = now - timedelta(minutes=WINDOW_MIN)
    items = []
    try:
        size = os.path.getsize(LOG)
        with open(LOG, "rb") as f:
            f.seek(max(0, size - TAIL_BYTES))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except Exception as e:
        print(json.dumps({"ok": False, "error": type(e).__name__, "slow": 0}, ensure_ascii=False))
        return 0
    for ln in lines:
        if '"exec_done"' not in ln:
            continue
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if r.get("action") != "exec_done":
            continue
        ms = r.get("elapsed_ms") or 0
        if ms < SLOW_MS:
            continue
        try:
            ts = datetime.fromisoformat(str(r.get("ts"))[:19]).replace(tzinfo=KST)
        except Exception:
            continue
        if ts < since:
            continue
        items.append({"ts": str(r.get("ts"))[:19], "ms": ms, "rc": r.get("rc"),
                      "name": r.get("name") or "", "cmd": str(r.get("target") or "")[:80]})
    items.sort(key=lambda x: -x["ms"])
    print(json.dumps({"ok": True, "slow": len(items), "threshold_ms": SLOW_MS,
                      "window_min": WINDOW_MIN, "top": items[:3]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
