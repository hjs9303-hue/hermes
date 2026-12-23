#!/usr/bin/env python3
"""261222-LIVE-P1-SSE 검증: 실시간 창구 3종 응답 + 롤백 스위치 2종 동작."""
import os, sys, json, subprocess, urllib.request

FAIL = []

def _http(method, url, data=None, timeout=8):
    req = urllib.request.Request(url, method=method)
    body = None
    if data is not None:
        body = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, data=body, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")

def check(name, cond, detail=""):
    print(("PASS" if cond else "FAIL"), name, detail)
    if not cond:
        FAIL.append(name)

# 1) /status/live
st, txt = _http("GET", "http://127.0.0.1:8090/status/live")
check("status/live 200", st == 200, f"code={st}")
check("status/live has reply", '"reply"' in txt, txt[:60])

# 2) /ask POST
st, txt = _http("POST", "http://127.0.0.1:8090/ask", {"q": "출석"})
check("ask 200", st == 200, f"code={st}")
check("ask ok:true", '"ok":true' in txt, txt[:60])

# 3) /events/stream (SSE 첫 data 줄)
try:
    out = subprocess.run(["bash", "-lc", "timeout 3 curl -s -N http://127.0.0.1:8090/events/stream | head -c 40"],
                         capture_output=True, text=True, timeout=8)
    check("events/stream sse", out.stdout.startswith("data:"), out.stdout[:40])
except Exception as e:
    check("events/stream sse", False, str(e))

# 4) 소스에 롤백 스위치 존재
src_b = open(os.path.expanduser("~/pickle_bridge_asgi.py"), encoding="utf-8").read()
check("bridge REDIS_LIVE_V1 rollback", "_live_rollback_off" in src_b and "REDIS_LIVE_V1" in src_b)
src_d = open(os.path.expanduser("~/.hermes/scripts/live_daemon.py"), encoding="utf-8").read()
check("daemon LIVE_AI_TIER2 switch", 'LIVE_AI_TIER2' in src_d)

# 5) LIVE_AI_TIER2=0 이면 2단 호출 차단 (실제 import 후 호출)
env = dict(os.environ, LIVE_AI_TIER2="0")
try:
    r = subprocess.run([sys.executable, "-c",
                        "import sys; sys.path.insert(0,'/home/fred9303/.hermes/scripts'); "
                        "import live_daemon as d; print(repr(d._ask_free_gemini('hi','ctx')))"],
                       capture_output=True, text=True, timeout=15, env=env)
    check("LIVE_AI_TIER2=0 blocks tier2", r.stdout.strip() == "''", r.stdout.strip() or r.stderr[:80])
except Exception as e:
    check("LIVE_AI_TIER2=0 blocks tier2", False, str(e))

print("\nVERDICT", "OK" if not FAIL else ("FAIL " + ",".join(FAIL)))
sys.exit(0 if not FAIL else 1)
