#!/usr/bin/env python3
"""261217-55 확인 명령 — 브릿지 전용 작업 API 세 경로가 실제로 살아 있는지 본다.

파일을 옮기지 않는 읽기·거절 경로만 확인한다(부작용 없음).
  GET  /queue            인증 200 + queues 대기/진행중 존재
  GET  /queue            무인증 401
  POST /tickets/claim    잘못된 id → 400 invalid_id (queue_board 호출 전 거절)
  POST /tickets/complete 요약 없음 → 400 summary_required
  소스에 ticket_api.register 가 catch-all 앞에 있는지
통과하면 rc=0.
"""
import json, os, sys, urllib.request, urllib.error

BASE = "http://127.0.0.1:8090"
TOKFILE = os.path.expanduser("~/.hermes/registry/secrets/factory_supervisor.secret")
SRC = "/home/fred9303/pickle_bridge_asgi.py"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def call(method, path, body=None, tok=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json"}
    if tok:
        h["Authorization"] = "Bearer " + tok
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with opener.open(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return -1, repr(e)[:120]


fails = []
if not os.path.exists(TOKFILE):
    print("FAIL 토큰 파일 없음:", TOKFILE); sys.exit(1)
tok = open(TOKFILE, encoding="utf-8").read().strip()

st, raw = call("GET", "/queue", tok=tok)
ok_q = st == 200 and '"대기"' in raw and '"진행중"' in raw
print("GET /queue (인증) -> %s %s" % (st, "OK" if ok_q else "FAIL"))
if not ok_q:
    fails.append("queue_auth")
    print("   ", raw[:200])

st, raw = call("GET", "/queue")
print("GET /queue (무인증) -> %s %s" % (st, "OK" if st == 401 else "FAIL"))
if st != 401:
    fails.append("queue_unauth")

st, raw = call("POST", "/tickets/claim", {"id": "bad id", "who": "apicheck"}, tok=tok)
print("POST /tickets/claim (잘못된 id) -> %s %s" % (st, "OK" if st == 400 and "invalid_id" in raw else "FAIL"))
if not (st == 400 and "invalid_id" in raw):
    fails.append("claim_invalid")

st, raw = call("POST", "/tickets/complete", {"id": "261218-9999", "who": "apicheck"}, tok=tok)
print("POST /tickets/complete (요약 없음) -> %s %s" % (st, "OK" if st == 400 and "summary_required" in raw else "FAIL"))
if not (st == 400 and "summary_required" in raw):
    fails.append("complete_summary")

src = open(SRC, encoding="utf-8", errors="replace").read()
reg = src.find("_ticket_api.register(app, core)")
catch = src.find('@app.api_route("/{full_path:path}"')
order_ok = reg > 0 and catch > 0 and reg < catch
print("라우트 등록 순서 (ticket_api → catch-all) -> %s" % ("OK" if order_ok else "FAIL"))
if not order_ok:
    fails.append("route_order")

print("RESULT:", "PASS" if not fails else "FAIL " + ",".join(fails))
sys.exit(0 if not fails else 1)
