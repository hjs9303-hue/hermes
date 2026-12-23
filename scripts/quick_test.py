#!/usr/bin/env python3
"""코딩 중간 0.5초 한방 스모크 테스트 (문법 + JSON + 8082 특정 페이지 확인, 0토큰)"""
import argparse, json, subprocess, sys, urllib.request
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument("files", nargs="*")
ap.add_argument("--url", action="append", default=[])
a = ap.parse_args()

for x in a.files:
    p = Path(x).expanduser()
    if not p.exists():
        sys.exit(f"FAIL: 없음 {p}")
    if p.suffix == ".py":
        subprocess.run(["python3", "-m", "py_compile", str(p)], check=True, timeout=60)
    elif p.suffix == ".json":
        json.loads(p.read_text(encoding="utf-8"))

urls = a.url or ["/"]
for u in urls:
    path = u if u.startswith("/") else "/" + u
    r = urllib.request.urlopen(f"http://127.0.0.1:8082{path}", timeout=2)
    body = r.read().decode("utf-8", errors="ignore")
    if r.status >= 400 or len(body) < 200 or "Traceback" in body or "Internal Server Error" in body:
        sys.exit(f"FAIL: {path} HTTP={r.status} len={len(body)}")

dp = Path.home() / ".hermes/services/runtime/dashboard"
for jn in ("project_state.json", "file_graph.json"):
    jf = dp / jn
    if jf.exists():
        _jd = json.loads(jf.read_text(encoding="utf-8"))
        if jn == "project_state.json" and "projects" not in _jd:
            sys.exit("FAIL: project_state.json 스키마 누락(projects)")

print(f"QUICK_TEST_OK files={len(a.files)} urls={len(urls)}")
