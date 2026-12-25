#!/usr/bin/env python3
"""Slim 6-core mesh verifier + isolation invariant + strict AST real-consumer gate (0-token)."""
import json, pathlib, subprocess

h = pathlib.Path.home() / ".hermes"
st = h / "state"
mesh = json.loads((st / "core_mesh.json").read_text(encoding="utf-8"))
missing_nodes = [k for k, v in mesh["nodes"].items() if not (h / v["file"]).exists()]
forbidden_hits = []
for a, b in mesh.get("isolation_rules", []):
    for x, y, lbl in mesh["edges"]:
        if {x, y} == {a, b}:
            forbidden_hits.append([x, y, lbl])

try:
    rg = subprocess.run(["python3", str(h / "scripts/core_real_consumer_gate.py")], capture_output=True, text=True, timeout=100)
except subprocess.TimeoutExpired:
    print(json.dumps({"mesh_all_ok": False, "error": "core_real_consumer_gate timeout after 100s"}, ensure_ascii=False))
    raise SystemExit(1)
gate = json.loads(rg.stdout.strip()) if rg.returncode == 0 and rg.stdout.strip().startswith("{") else {}

ok = (not missing_nodes) and (not forbidden_hits) and rg.returncode == 0
print(json.dumps({
    "mesh_all_ok": ok,
    "schema": mesh.get("schema"),
    "nodes": len(mesh["nodes"]),
    "edges": len(mesh["edges"]),
    "missing_nodes": missing_nodes,
    "isolation_ok": len(forbidden_hits) == 0,
    # 261225: core_real_consumer_gate v2 키(live_consumed/live_rate_pct) 우선, 옛 키는 폴백
    "real_consumed": gate.get("live_consumed", gate.get("real_consumed")),
    "active_cores": gate.get("active_cores"),
    "rate_pct": gate.get("live_rate_pct", gate.get("rate_pct")),
}, ensure_ascii=False))
raise SystemExit(0 if ok else 1)
