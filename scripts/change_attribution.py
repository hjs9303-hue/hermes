#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""change_attribution.py — 정본(핵심) 파일 변경 주체 기록·검사 (261228-CHANGE-LOG1)

왜: 대시보드 server.py 가 466KB→480KB 로 여러 번 바뀌었는데 누가·언제·왜·어느
티켓인지 남은 기록이 없었다. 타이머 기동·일괄 재분류도 마찬가지다.

기록 한 줄(JSONL):
  {"at": "...", "file": "/abs/path", "who": "keyring_2", "why": "...",
   "ticket": "261228-...", "sha256": "...", "size": 123}
  change_attribution.py record <file> --who <이름> --why "<사유>" --ticket <ID>

검사(check):
  스냅샷(~/.hermes/state/change_attribution/snapshot.json)과 현재 sha256 을 비교해
  바뀐 파일마다 그 sha 와 같은 기록이 있으면 '기록됨', 없으면 '주체 미확인' 예외.
  예외가 있으면 rc=1, exceptions.jsonl 에 한 줄 남긴다. --apply 는 스냅샷 갱신.
  감시 목록 = ~/.hermes/protected_core_hashes.json 의 키 + EXTRA_CORE.

  change_attribution.py snapshot          기준선 다시 잡기
  change_attribution.py check [--apply]
  change_attribution.py selftest          합성 3건(정상/미기록/낡은기록)
  change_attribution.py show [--limit 20] 최근 기록 보기

롤백: CHANGE_ATTR_V1=0 (work_core 훅)
"""
import argparse
import hashlib
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HOME = Path(os.environ.get("CHANGE_ATTR_HOME", str(Path.home())))
STATE_DIR = Path(os.environ.get("CHANGE_ATTR_STATE", str(HOME / ".hermes/state/change_attribution")))
WATCH_BASELINE = Path(os.environ.get("CHANGE_ATTR_WATCH", str(HOME / ".hermes/protected_core_hashes.json")))
SNAP = STATE_DIR / "snapshot.json"
LOG = STATE_DIR / "log.jsonl"
EXC = STATE_DIR / "exceptions.jsonl"
# 261229 STRUCT2-IDENTITY: core_lock_log 도 같은 내용 신원(file, sha256)으로 연결한다.
#   core_lock.relock 이 남기는 who/why/sha256 은 이미 '누가 바꿨나'의 기록인데,
#   change_attribution 이 그 장부를 안 봐서 core_lock 경유 변경이 '주체 미확인'으로 오탐됐다.
#   롤백(1초): CHANGE_ATTR_JOIN_CORELOCK_V1=0 → 예전처럼 change_attribution/log.jsonl 만 본다.
CORELOCK_LOG = Path(os.environ.get("CHANGE_ATTR_CORELOCK_LOG", str(STATE_DIR.parent / "core_lock_log.jsonl")))


def _join_corelock_on():
    return str(os.environ.get("CHANGE_ATTR_JOIN_CORELOCK_V1", "1")).strip().lower() not in (
        "0", "false", "off", "no")

EXTRA_CORE = [
    "~/.hermes/services/runtime/dashboard/server.py",
    "~/.hermes/scripts/hq_do.py",
    "~/.hermes/scripts/hq_hold.py",
    "~/.hermes/scripts/self_take.py",
]


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def watched_files():
    paths = []
    try:
        d = json.loads(WATCH_BASELINE.read_text(encoding="utf-8"))
        keys = list(d.keys()) if isinstance(d, dict) else list(d)
        paths.extend(keys)
    except Exception:
        pass
    for p in EXTRA_CORE:
        p = os.path.expanduser(p)
        if p not in paths:
            paths.append(p)
    return [p for p in paths if os.path.exists(p)]


def _append(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def cmd_record(args):
    f = os.path.abspath(os.path.expanduser(args.file))
    if not os.path.exists(f):
        print("파일 없음: %s" % f)
        return 2
    rec = {"at": _now(), "file": f, "who": args.who, "why": args.why,
           "ticket": args.ticket, "sha256": _sha(f), "size": os.path.getsize(f)}
    _append(LOG, rec)
    print("기록: %s %s %s" % (os.path.basename(f), rec["who"], rec["ticket"] or "-"))
    return 0


def _snapshot(files):
    snap = {}
    for f in files:
        try:
            st = os.stat(f)
            snap[f] = {"sha256": _sha(f), "size": st.st_size, "mtime": int(st.st_mtime)}
        except Exception:
            pass
    return snap


def _records(log_path):
    out = []
    try:
        for line in Path(log_path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    except Exception:
        pass
    return out


def _corelock_attributed(corelock_path, f, cur):
    """core_lock_log 에 (file, sha256) 같은 relock 기록이 있으면 그 who/why 를 돌려준다."""
    for r in _records(corelock_path):
        if r.get("action") not in ("relock", None):
            continue
        if r.get("file") == f and r.get("sha256") == cur:
            return r
    return None


def check_state(files, snapshot_path=SNAP, log_path=LOG, now=None, corelock_path=None):
    """→ (results, exceptions). results: [(file, 'same'|'recorded'|'recorded_corelock'|'unattributed', sha)]"""
    now = now if now is not None else time.time()
    try:
        snap = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    except Exception:
        snap = None
    recs = _records(log_path)
    _cl_path = (corelock_path if corelock_path is not None else CORELOCK_LOG) if _join_corelock_on() else None
    results, exceptions = [], []
    for f in files:
        try:
            cur = _sha(f)
        except Exception:
            continue
        if snap is None:
            results.append((f, "new", cur))
            continue
        prev = (snap.get(f) or {}).get("sha256")
        if prev == cur:
            results.append((f, "same", cur))
            continue
        hit = any(r.get("file") == f and r.get("sha256") == cur for r in recs)
        if hit:
            results.append((f, "recorded", cur))
        elif _cl_path and _corelock_attributed(_cl_path, f, cur) is not None:
            results.append((f, "recorded_corelock", cur))
        else:
            results.append((f, "unattributed", cur))
            exceptions.append({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)),
                               "file": f, "sha256": cur, "prev_sha256": prev})
    return results, exceptions


def cmd_check(args):
    files = watched_files()
    if not files:
        print("감시 목록 없음")
        return 0
    if not SNAP.exists():
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        SNAP.write_text(json.dumps(_snapshot(files), ensure_ascii=False, indent=1), encoding="utf-8")
        print("스냅샷 없음 → 기준선 새로 만듦 (%d 파일)" % len(files))
        return 0
    results, exceptions = check_state(files)
    for f, kind, sha in results:
        if kind in ("recorded", "recorded_corelock", "unattributed"):
            print("%-17s %s %s" % (kind, os.path.basename(f), sha[:12]))
    if exceptions:
        print("주체 미확인 변경 %d건" % len(exceptions))
        if args.apply:
            for e in exceptions:
                _append(EXC, e)
        return 1
    if args.apply:
        SNAP.write_text(json.dumps(_snapshot(files), ensure_ascii=False, indent=1), encoding="utf-8")
        print("스냅샷 갱신 (%d 파일)" % len(files))
    else:
        print("변경 없음 또는 전건 기록됨")
    return 0


def cmd_snapshot(args):
    files = watched_files()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    SNAP.write_text(json.dumps(_snapshot(files), ensure_ascii=False, indent=1), encoding="utf-8")
    print("스냅샷 %d 파일" % len(files))
    return 0


def cmd_backfill(args):
    """과거 기록에서 감시 파일의 sha 를 채워 넣는다 (work_core 영수증 + core_lock_log)."""
    files = set(watched_files())
    have = {(r.get("file"), r.get("sha256")) for r in _records(LOG)}
    added = 0
    runs_dir = HOME / ".hermes/state/work_core_runs"
    try:
        run_files = sorted(runs_dir.glob("*.json"))
    except Exception:
        run_files = []
    for rf in run_files[-args.max_runs:]:
        try:
            d = json.loads(rf.read_text(encoding="utf-8"))
        except Exception:
            continue
        fsh = d.get("files_sha256") or {}
        for path, sha in (fsh.items() if isinstance(fsh, dict) else []):
            if path in files and (path, sha) not in have:
                _append(LOG, {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(rf.stat().st_mtime)),
                              "file": path, "who": d.get("worker") or "", "why": "work_core %s" % (d.get("status") or ""),
                              "ticket": str(d.get("ticket") or ""), "sha256": sha, "size": None})
                have.add((path, sha))
                added += 1
    lock_log = HOME / ".hermes/state/core_lock_log.jsonl"
    for r in _records(lock_log):
        path = r.get("file")
        sha = r.get("sha256")
        if path in files and sha and (path, sha) not in have:
            _append(LOG, {"at": r.get("at") or "", "file": path, "who": r.get("who") or "",
                          "why": r.get("why") or "", "ticket": "", "sha256": sha, "size": None})
            have.add((path, sha))
            added += 1
    print("backfill %d건 추가" % added)
    return 0


def cmd_show(args):
    recs = _records(LOG)[-args.limit:]
    for r in recs:
        print("%s  %s  %s  %s  %s" % (r.get("at"), r.get("who"), r.get("ticket") or "-",
                                      os.path.basename(r.get("file", "")), str(r.get("sha256", ""))[:12]))
    print("%d건" % len(recs))
    return 0


def cmd_selftest(args):
    """합성 3건: ① 바뀌고 기록 있음 → 통과 ② 바뀌고 기록 없음 → 예외 ③ 낡은 sha 기록만 있음 → 예외"""
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        f = td / "core.txt"
        f.write_text("v1")
        snap = td / "snapshot.json"
        log = td / "log.jsonl"
        snap.write_text(json.dumps({str(f): {"sha256": _sha(str(f))}}))
        # ① 정상
        f.write_text("v2")
        _append(log, {"file": str(f), "sha256": _sha(str(f)), "who": "t", "ticket": "T1"})
        r, e = check_state([str(f)], snap, log)
        ok1 = (not e) and r[0][1] == "recorded"
        # ② 미기록
        f.write_text("v3")
        r, e = check_state([str(f)], snap, log)
        ok2 = len(e) == 1 and r[0][1] == "unattributed"
        # ③ 낡은 기록(v2 sha)만 있고 지금은 v4
        f.write_text("v4")
        r, e = check_state([str(f)], snap, log)
        ok3 = len(e) == 1 and r[0][1] == "unattributed"
        # ④ 그대로면 same
        snap.write_text(json.dumps({str(f): {"sha256": _sha(str(f))}}))
        r, e = check_state([str(f)], snap, log)
        ok4 = (not e) and r[0][1] == "same"
        # ⑤ core_lock_log 에 같은 (file, sha256) relock 이 있으면 기록됨(261229 STRUCT2-IDENTITY)
        f.write_text("v5")
        cl = td / "core_lock_log.jsonl"
        cl.write_text(json.dumps({"action": "relock", "file": str(f), "sha256": _sha(str(f)),
                                  "who": "worker_x", "why": "core_lock relock"}) + "\n")
        r, e = check_state([str(f)], snap, log, corelock_path=cl)
        ok5 = (not e) and r[0][1] == "recorded_corelock"
        # ⑥ 롤백 스위치를 끄면 core_lock_log 를 안 보고 unattributed
        os.environ["CHANGE_ATTR_JOIN_CORELOCK_V1"] = "0"
        try:
            r, e = check_state([str(f)], snap, log, corelock_path=cl)
            ok6 = len(e) == 1 and r[0][1] == "unattributed"
        finally:
            os.environ.pop("CHANGE_ATTR_JOIN_CORELOCK_V1", None)
        # ⑦ core_lock_log 에 sha 가 다르면(낡은 기록) 여전히 unattributed
        cl.write_text(json.dumps({"action": "relock", "file": str(f), "sha256": "0" * 64,
                                  "who": "worker_x", "why": "old"}) + "\n")
        r, e = check_state([str(f)], snap, log, corelock_path=cl)
        ok7 = len(e) == 1 and r[0][1] == "unattributed"
        for i, ok in enumerate([ok1, ok2, ok3, ok4, ok5, ok6, ok7], 1):
            print("case%d %s" % (i, "OK" if ok else "FAIL"))
        return 0 if all([ok1, ok2, ok3, ok4, ok5, ok6, ok7]) else 1


def record_paths(paths, who, why, ticket="", event=""):
    """감시 대상 파일만 골라, 지금 sha 가 아직 기록되지 않았으면 record 한 줄을 남긴다. → 기록 수."""
    wl = set(watched_files())
    have = {(r.get("file"), r.get("sha256")) for r in _records(LOG)}
    n = 0
    for p in paths or []:
        try:
            f = os.path.abspath(os.path.expanduser(str(p)))
        except Exception:
            continue
        if f not in wl or not os.path.exists(f):
            continue
        try:
            sha = _sha(f)
            size = os.path.getsize(f)
        except Exception:
            continue
        if (f, sha) in have:
            continue
        rec = {"at": _now(), "file": f, "who": who, "why": why, "ticket": ticket,
               "sha256": sha, "size": size, "auto": True}
        if event:
            rec["event"] = event
        _append(LOG, rec)
        have.add((f, sha))
        n += 1
    return n


def record_event(kind, detail, who, why, ticket=""):
    """파일 변경이 아닌 정본 조작(타이머 기동·일괄 재분류)도 같은 장부에 한 줄 남긴다."""
    _append(LOG, {"at": _now(), "event": kind, "detail": str(detail)[:500],
                  "who": who, "why": why, "ticket": ticket})
    return 1


def cmd_hook_files(args):
    n = record_paths(args.paths, who=args.who, why=args.why, ticket=args.ticket)
    print("hook-files 기록 %d건" % n)
    return 0


def cmd_hook_event(args):
    record_event(args.kind, args.detail, who=args.who, why=args.why, ticket=args.ticket)
    print("hook-event 기록 %s %s" % (args.kind, args.detail[:80]))
    return 0


def main():
    ap = argparse.ArgumentParser(description="정본 파일 변경 주체 기록·검사")
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("record")
    p.add_argument("file")
    p.add_argument("--who", required=True)
    p.add_argument("--why", required=True)
    p.add_argument("--ticket", default="")
    p.set_defaults(fn=cmd_record)
    p = sub.add_parser("check")
    p.add_argument("--apply", action="store_true")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("snapshot")
    p.set_defaults(fn=cmd_snapshot)
    p = sub.add_parser("show")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(fn=cmd_show)
    p = sub.add_parser("backfill")
    p.add_argument("--max-runs", type=int, default=400)
    p.set_defaults(fn=cmd_backfill)
    p = sub.add_parser("selftest")
    p.set_defaults(fn=cmd_selftest)
    p = sub.add_parser("hook-files")
    p.add_argument("paths", nargs="+")
    p.add_argument("--who", required=True)
    p.add_argument("--why", required=True)
    p.add_argument("--ticket", default="")
    p.set_defaults(fn=cmd_hook_files)
    p = sub.add_parser("hook-event")
    p.add_argument("kind")
    p.add_argument("detail")
    p.add_argument("--who", required=True)
    p.add_argument("--why", required=True)
    p.add_argument("--ticket", default="")
    p.set_defaults(fn=cmd_hook_event)
    args = ap.parse_args()
    if not getattr(args, "fn", None):
        ap.print_help()
        return 2
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
