#!/usr/bin/env python3
"""261221-BETTER1C 확인 스크립트: 회수 시간 자동 검증 패치가 살아 있는지."""
import os, sys, subprocess, ast, datetime, tempfile, pathlib, time, json, importlib.util

S = os.path.expanduser("~/.hermes/scripts")
FS = os.path.join(S, "factory_supervisor.py")
QH = os.path.join(S, "queue_health.py")
bad = []

for p in (FS, QH):
    r = subprocess.run([sys.executable, "-m", "py_compile", p], capture_output=True, text=True)
    if r.returncode != 0:
        bad.append("py_compile:" + os.path.basename(p))

fs = open(FS, encoding="utf-8").read()
qh = open(QH, encoding="utf-8").read()
if "_RECLAIM_MAX_WAIT" not in fs:
    bad.append("fs 에 _RECLAIM_MAX_WAIT 없음")
if "261221-BETTER1C" not in fs:
    bad.append("fs 패치 표식 없음")
if "회수_지연" not in qh:
    bad.append("qh 에 회수_지연 없음")
if "261221-BETTER1C" not in qh:
    bad.append("qh 패치 표식 없음")
if "if _w_busy and _state == \"reclaim\"" not in fs:
    bad.append("working 가드 조건 없음")
if "261221-BETTER1C" in qh and "        a = (d.get('reclaim_asked_at')" in qh:
    bad.append("qh 변수 a 섀도잉 재발")

# 동작 시험: working 이어도 묻고, 유예 뒤 15분에 회수된다
try:
    KST = datetime.timezone(datetime.timedelta(hours=9))
    src = fs
    tree = ast.parse(src)
    want = {"reclaim_stale_doing", "_worker_progress_events", "_qgh_reclaim_decision",
            "_mark_released", "_fm_get", "_fm_set", "_store_sync_path"}
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(getattr(t, "id", "") in
                                            ("_STALE_DOING_SEC", "_RECLAIM_MIN_SEC", "_READ_CACHE",
                                             "_EVENTS_LOG", "_RECLAIM_MAX_WAIT") for t in n.targets):
            for t in n.targets:
                if getattr(t, "id", "") == "_EVENTS_LOG":
                    n.value = ast.Constant("/nonexistent/events.jsonl")
            body.append(n)
    ns = {"re": __import__("re"), "os": os, "pathlib": pathlib, "time": time,
          "datetime": datetime, "json": json, "actions": []}
    exec(compile(ast.fix_missing_locations(ast.Module(body=body, type_ignores=[])), "<fs>", "exec"), ns)
    ns["_hold"] = None
    ns["post_event"] = lambda *a, **k: None
    ns["_store_sync_path"] = lambda *a, **k: None
    spec = importlib.util.spec_from_file_location("qgh_x", os.path.join(S, "queue_gate_helpers.py"))
    qgh = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(qgh)
    ns["_qgh_reclaim_decision"] = lambda txt, last, ttl, now: qgh.reclaim_decision(txt, last, ttl, now)
    root = pathlib.Path(tempfile.mkdtemp(prefix="b1c_ok_"))
    for d in ("대기", "진행중", "보류"):
        (root / d).mkdir()
    home = root / "home"; (home / ".hermes" / "worker_status").mkdir(parents=True)
    ns["BACKLOG"] = root
    t0 = datetime.datetime(2026, 12, 21, 0, 0, tzinfo=KST).timestamp()
    d = root / "진행중" / "tester_x"; d.mkdir(parents=True)
    p = d / "auto_261221-TEST1_시험.md"
    p.write_text('---\nid: "261221-TEST1"\ntitle: "t"\nstatus: "진행중"\nowner: "any"\n'
                 'claimed_by: "tester_x"\nclaimed_at: "%s"\n---\n# t\n## 진행 기록\n- 시작함\n'
                 % datetime.datetime.fromtimestamp(t0, KST).isoformat(timespec="seconds"), encoding="utf-8")
    os.utime(p, (t0, t0))
    json.dump({"worker": "tester_x", "status": "working", "ticket": "261221-TEST1",
               "updated_at": datetime.datetime.fromtimestamp(t0, KST).isoformat(timespec="seconds"),
               "last_seen": datetime.datetime.fromtimestamp(t0, KST).isoformat(timespec="seconds"),
               "source": "watcher", "note": ""},
              open(home / ".hermes" / "worker_status" / "tester_x.json", "w", encoding="utf-8"))
    oldhome = os.environ.get("HOME"); os.environ["HOME"] = str(home)
    try:
        ns["reclaim_stale_doing"](base=root, now=t0 + 121 * 60, notify=False)
        moved_ask = len(list((root / "대기").glob("*.md")))
        ns["reclaim_stale_doing"](base=root, now=t0 + 121 * 60 + 601, notify=False)
        moved_601 = len(list((root / "대기").glob("*.md")))
        ns["reclaim_stale_doing"](base=root, now=t0 + 121 * 60 + 901, notify=False)
        moved_901 = len(list((root / "대기").glob("*.md")))
    finally:
        os.environ["HOME"] = oldhome if oldhome is not None else ""
    if not (moved_ask == 0 and moved_601 == 0 and moved_901 == 1):
        bad.append("동작 시험 실패 ask=%d 601=%d 901=%d" % (moved_ask, moved_601, moved_901))
except Exception as e:
    bad.append("동작 시험 예외: %r" % (e,))

if bad:
    print("FAIL", bad)
    sys.exit(1)
print("VERDICT OK: 261221-BETTER1C 회수 지연 패치 확인 (묻고 15분 뒤 working 이어도 대기 복귀)")
sys.exit(0)
