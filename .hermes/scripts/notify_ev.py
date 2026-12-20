#!/usr/bin/env python3
"""팀 알림 한 건. 사용: notify_ev.py <status> <to> <summary>
토큰은 서버의 비밀 파일에서 바로 읽는다(값을 밖으로 옮기지 않음)."""
import json
import os
import sys
import time
import urllib.request

TOKEN_FILE = "/home/fred9303/.hermes/registry/secrets/factory_supervisor.secret"
try:
    with open(TOKEN_FILE, "r", encoding="utf-8") as fh:
        token = fh.read().strip()
except OSError as e:
    print("TOKEN_READ_ERR", e)
    token = ""

USAGE = "사용: notify_ev.py <status> <to> <summary>  (status=info|notice|blocked|done|note, to=any|팀|일꾼id)"

args = sys.argv[1:]
if not args or args[0] in ("-h", "--help", "help"):
    print(USAGE)
    sys.exit(0)
# 인자가 3개보다 적으면 알림을 보내지 않는다 (--help 를 summary 로 삼키던 결함)
if len(args) < 3:
    print(USAGE)
    print("ERR 인자가 부족해 알림을 보내지 않았습니다 (받은 %d개: %s)" % (len(args), args))
    sys.exit(2)
status, to, summary = args[0], args[1], args[2]
if not summary.strip():
    print(USAGE)
    print("ERR summary 가 비어 있어 알림을 보내지 않았습니다")
    sys.exit(2)

stamp = time.strftime("%H%M%S")
payload = {"source": "keyring_2", "to": to, "status": status,
           "task": summary[:60], "summary": summary}
tmp = "/tmp/ev_%s_%s_%d.json" % (os.getpid(), stamp, int(time.time()*1000)%100000)
with open(tmp, "w", encoding="utf-8") as fh:
    json.dump(payload, fh, ensure_ascii=False)
data = open(tmp, "rb").read()

headers = {"Content-Type": "application/json"}
if token:
    headers["Authorization"] = "Bearer " + token
    headers["X-Factory-Token"] = token
req = urllib.request.Request("http://127.0.0.1:8090/events", data=data,
                             headers=headers, method="POST")
try:
    with urllib.request.urlopen(req, timeout=15) as r:
        print("POST", r.status, r.read().decode()[:200])
except Exception as e:  # noqa: BLE001
    print("ERR", type(e).__name__, str(e)[:200])
