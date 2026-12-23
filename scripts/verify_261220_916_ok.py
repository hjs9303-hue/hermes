#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261220-916 확인 명령 — rollout 스냅샷·원복이 run_standard.py 에 있고 시험이 통과하는지."""
import pathlib
import subprocess
import tempfile
import sys

S = pathlib.Path.home() / ".hermes/scripts/run_standard.py"
src = S.read_text(encoding="utf-8")
need = ["_snapshot_refresh", "_snapshot_restore", "last_good_dashboard", "--no-rollback"]
missing = [k for k in need if k not in src]
if missing:
    print("MISSING", missing)
    sys.exit(1)
rc = subprocess.run(["python3", "-m", "py_compile", str(S)], timeout=60).returncode
ok = rc == 0
# 격리 시험: 가짜 스냅샷 → 복원
with tempfile.TemporaryDirectory() as td:
    import importlib.util, pathlib as pl
    spec = importlib.util.spec_from_file_location("rs_check", str(S))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    d = pl.Path(td) / "dash"
    (d / "routes").mkdir(parents=True)
    (d / "server.py").write_text("good")
    (d / "routes/a.py").write_text("a")
    snap = pl.Path(td) / "snap"
    m.DASHBOARD = d
    m.SNAPSHOT_DIR = snap
    m.SCRIPTS = pl.Path(td) / "scripts"
    saved = m._snapshot_refresh([d / "server.py", d / "routes/a.py"])
    (d / "server.py").write_text("broken")
    n = m._snapshot_restore()
    restored = (d / "server.py").read_text() == "good"
    ok = ok and saved and n == 2 and restored
    print("saved", saved, "restored_files", n, "content_ok", restored)
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
