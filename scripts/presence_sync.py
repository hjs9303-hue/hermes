#!/usr/bin/env python3
"""담당자 살아있음 표시: 상태 파일 신선도를 Redis TTL 키로."""
import glob, json, os, time
import redis
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=5)
while True:
    try:
        now = time.time(); alive = 0
        for sf in glob.glob(os.path.expanduser("~/.hermes/worker_status/*.json")):
            w = os.path.basename(sf)[:-5]
            age = now - os.path.getmtime(sf)
            try:
                st = json.load(open(sf, encoding="utf-8"))
            except Exception:
                st = {}
            if age < 7200:
                r.set("q:presence:%s" % w, json.dumps(
                    {"status": st.get("status", ""), "age_sec": int(age),
                     "at": time.strftime("%H:%M:%S")}, ensure_ascii=False), ex=180)
                alive += 1
        r.set("q:presence:count", alive, ex=180)
    except Exception as e:
        print("presence error", e, flush=True)
    time.sleep(30)
