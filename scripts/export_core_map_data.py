#!/usr/bin/env python3
import datetime, json, os, pathlib, sqlite3

h = pathlib.Path.home() / ".hermes"
st = h / "state"
dash = h / "services/runtime/dashboard"

mesh = json.loads((st / "core_mesh.json").read_text(encoding="utf-8"))
reg = json.loads((st / "scan_registry.json").read_text(encoding="utf-8"))
scanners = len(reg.get("scanners", []))

# live hive_lessons count (read-only)
lessons = 0
kgp = h / "data/kg.db"
if kgp.exists():
    con = sqlite3.connect(f"file:{kgp}?mode=ro", uri=True)
    lessons = con.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
    con.close()

# live queue.db counts (read-only)
q_counts = {}
qdb = st / "queue.db"
if qdb.exists():
    con = sqlite3.connect(f"file:{qdb}?mode=ro", uri=True)
    for status, cnt in con.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status"):
        q_counts[status] = cnt
    con.close()

import subprocess as _sp
# 261226-G06-FIX: 부하 시 core_real_consumer_gate(AST 679파일) 20s 초과 → TimeoutExpired rc=1.
# 롤백(1초): EXPORT_CORE_MAP_TIMEOUT_V1=0 이면 기존 20s 그대로.
_gate_to = 20 if os.environ.get("EXPORT_CORE_MAP_TIMEOUT_V1", "1") == "0" else int(os.environ.get("EXPORT_CORE_MAP_GATE_TIMEOUT", "90") or 90)
_ast_raw = _sp.run(["python3", str(h / "scripts/core_real_consumer_gate.py")], capture_output=True, text=True, timeout=_gate_to).stdout.strip()
_ast_info = json.loads(_ast_raw) if _ast_raw.startswith("{") else {}
mesh["ast_gate"] = _ast_info
mesh["telemetry"] = {
    "exported_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "scanners_count": scanners,
    "hive_lessons": lessons,
    "queue_counts": q_counts,
}
try:
    _idx = h / "docs/ZERO_ABSORB_INDEX.md"
    _inb = h / "state/gitbap_inbox.json"
    _deep = sum(1 for _ln in _idx.read_text(encoding="utf-8", errors="ignore").splitlines() if _ln.startswith("| 정밀 ")) if _idx.exists() else 0
    _ib = json.loads(_inb.read_text(encoding="utf-8")) if _inb.exists() else {}
    mesh["absorb_stats"] = {"deep_rows": _deep, "inbox_new": _ib.get("new_count", 0), "inbox_seen": _ib.get("seen_count", 0), "focus_lens": _ib.get("focus_lens"), "today_pick": (_ib.get("today_pick") or {}).get("title"), "sleeping_count": _ib.get("sleeping_count", 0), "lens_counts": _ib.get("lens_counts", {})}
except Exception:
    mesh["absorb_stats"] = {"deep_rows": 0, "inbox_new": 0, "inbox_seen": 0}
tmp = dash / "core-map-data.json.tmp"
out = dash / "core-map-data.json"
tmp.write_text(json.dumps(mesh, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
os.replace(tmp, out)
print(json.dumps({"ok": True, "nodes": len(mesh["nodes"]), "edges": len(mesh["edges"]), "telemetry": mesh["telemetry"]}, ensure_ascii=False))
