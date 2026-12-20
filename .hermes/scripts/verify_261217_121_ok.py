#!/usr/bin/env python3
import sys, os, urllib.request, urllib.error
D="/home/fred9303/.hermes/services/runtime/dashboard/"
ok=True
def chk(c,m):
    global ok
    print(("OK  " if c else "FAIL")+" "+m)
    if not c: ok=False
for p in ("life.html","routes/life.py","life_src/template.html","life_src/build_life.py",
          "life_src/modules/00-core.js","life_src/modules/10-home.js","life_src/modules/20-schedule.js","life_src/modules/30-nav.js",
          "data/life_items.json"):
    chk(os.path.exists(D+p), "파일 "+p)
def code(url,cookie=None):
    r=urllib.request.Request(url)
    if cookie: r.add_header("Cookie",cookie)
    try: return urllib.request.urlopen(r,timeout=5).getcode()
    except urllib.error.HTTPError as e: return e.code
    except Exception: return 0
chk(code("http://127.0.0.1:8082/life-app")==401, "잠금 없이 401")
try: ck=open("/tmp/life_tok.txt").read().strip()
except Exception: ck=""
chk(code("http://127.0.0.1:8082/life-app",ck)==200, "쿠키로 200")
chk(code("http://127.0.0.1:8082/life-app/test",ck)==200, "시험본 200")
chk(code("http://127.0.0.1:8082/life-app/api/items",ck)==200, "items API 200")
print("VERDICT","OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
