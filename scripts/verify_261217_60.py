#!/usr/bin/env python3
"""261217-60 검증: 컴파일 + SSE 스트림 응답 헤더."""
import py_compile, sys, urllib.request
for f in ("/home/fred9303/.hermes/services/runtime/dashboard/routes/system.py",
          "/home/fred9303/.hermes/services/runtime/dashboard/routes/collab.py",
          "/home/fred9303/.hermes/scripts/queue_board_verify.py"):
    py_compile.compile(f, doraise=True)
r = urllib.request.urlopen("http://127.0.0.1:8082/api/collab-stream", timeout=6)
ct = r.headers.get("Content-Type") or ""
line = r.readline()
r.close()
assert r.status == 200 and "text/event-stream" in ct and line.startswith(b"retry:"), (r.status, ct, line[:40])
print("OK", r.status, ct, line[:20])
