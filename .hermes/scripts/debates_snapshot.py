#!/usr/bin/env python3
"""결재함 스냅샷 — 제안함 품의서를 dashboard/static/data/debates.json 으로 5분마다 다시 쓴다.
화면 서버가 새 API(/api/debates)를 아직 안 읽었을 때 collab_debates.js 가 이 파일을 읽기 전용으로 보여준다.
"""
import json
import os
import sys
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes")))
DASH = HOME / "services" / "runtime" / "dashboard"
sys.path.insert(0, str(DASH))

import routes.collab as c  # noqa: E402

c.BACKLOG_ROOT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
import subprocess as _sp
try:
    _sp.run([sys.executable, str(HOME / "scripts" / "approval_flow.py")], timeout=50, capture_output=True)
except Exception:
    pass
data = c.CollabRoutes()._debate_collect()
out = DASH / "static" / "data" / "debates.json"
out.parent.mkdir(parents=True, exist_ok=True)
tmp = out.with_name("debates.json.tmp")
tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
tmp.replace(out)
print(json.dumps({"ok": data.get("ok"), "count": data.get("count"), "path": str(out)}, ensure_ascii=False))
