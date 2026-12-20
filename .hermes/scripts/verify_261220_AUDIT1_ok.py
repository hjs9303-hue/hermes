#!/usr/bin/env python3
"""261220-AUDIT1 검증: shift 초기 HTML 경량화·정적 분리·invest 경로 단일화."""
import os, hashlib, json, urllib.request

D = "/home/fred9303/.hermes/services/runtime/dashboard"
ok = True

def chk(name, cond, extra=""):
    global ok
    print(("OK  " if cond else "FAIL"), name, extra)
    if not cond:
        ok = False

# 1) 라이브 shift.html 이 150KB 이하, dist 와 같고 0444
live = os.path.join(D, "shift.html")
dist = os.path.join(D, "shift_src", "dist", "shift.html")
sz = os.path.getsize(live)
chk("shift.html <= 150KB", sz <= 150 * 1024, "bytes=%d" % sz)
h1 = hashlib.md5(open(live, "rb").read()).hexdigest()
h2 = hashlib.md5(open(dist, "rb").read()).hexdigest() if os.path.isfile(dist) else ""
chk("live == dist", h1 == h2, h1[:10])
chk("live mode 444", oct(os.stat(live).st_mode & 0o777) == "0o444")

# 2) 정적 자산 존재 + HTML 이 참조
js = os.path.join(D, "static", "shift", "shift-app.js")
css = os.path.join(D, "static", "shift", "shift-inline.css")
chk("static js exists", os.path.isfile(js), str(os.path.getsize(js)) if os.path.isfile(js) else "")
chk("static css exists", os.path.isfile(css), str(os.path.getsize(css)) if os.path.isfile(css) else "")
html = open(live, encoding="utf-8").read()
chk("html refs shift-app.js", "/static/shift/shift-app.js" in html)
chk("html refs shift-inline.css", "/static/shift/shift-inline.css" in html)
chk("html has no inline <style>", html.count("<style") == 0, str(html.count("<style")))
chk("html module script is external", html.count("<script>let DATA=null") == 0)

# 3) invest 경로
inv = os.path.join(D, "invest", "index.html")
chk("invest/index.html exists", os.path.isfile(inv), str(os.path.getsize(inv)) if os.path.isfile(inv) else "")
chk("invest index redirects", "/invest.html" in open(inv, encoding="utf-8").read())

# 4) HTTP
def code(u):
    try:
        r = urllib.request.urlopen(u, timeout=15)
        return r.status
    except Exception as e:
        return getattr(e, "code", None) or 0

chk("HTTP /shift-app 200", code("http://127.0.0.1:8082/shift-app/") == 200)
chk("HTTP /static/shift/shift-app.js 200", code("http://127.0.0.1:8082/static/shift/shift-app.js") == 200)
chk("HTTP /static/shift/shift-inline.css 200", code("http://127.0.0.1:8082/static/shift/shift-inline.css") == 200)
chk("HTTP /invest/ 200", code("http://127.0.0.1:8082/invest/") == 200)
chk("HTTP /invest.html 200", code("http://127.0.0.1:8082/invest.html") == 200)

# 5) modular freeze
import subprocess
r = subprocess.run(["python3", "/home/fred9303/.hermes/scripts/modular_freeze_check.py", "shift"],
                   capture_output=True, text=True, timeout=120)
chk("modular_freeze_check shift", r.returncode == 0, (r.stdout or "").strip().splitlines()[-1][:80] if r.stdout else "")

print("VERDICT", "OK" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
