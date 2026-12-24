#!/usr/bin/env python3
"""261223-YT-NEWSPAPER-RADIO 검증: 신문 JSON·라디오 MP3·/brief 200 확인."""
import json, subprocess, sys, urllib.request
from pathlib import Path

H = Path("/home/fred9303/.hermes")
ok = True
checks = []

sp = H / "scripts/yt_newspaper_radio.py"
r = subprocess.run([sys.executable, "-m", "py_compile", str(sp)], capture_output=True, text=True)
checks.append(("py_compile", r.returncode == 0))
ok &= r.returncode == 0

jp = H / "services/runtime/dashboard/static/data/yt_newspaper.json"
d = json.loads(jp.read_text(encoding="utf-8"))
ds = str(d.get("date", "")).replace("-", "")
n = len(d.get("items", []))
print("json date=%s items=%s" % (d.get("date"), n))
checks.append(("json_items", n >= 1)); ok &= n >= 1

mp3 = H / ("state/briefings/yt_radio_%s.mp3" % ds)
sz = mp3.stat().st_size if mp3.exists() else 0
print("mp3 size=%s" % sz)
checks.append(("mp3_exists", sz > 100000)); ok &= sz > 100000

for u in ("/brief", "/static/data/yt_newspaper.json", "/static/audio/yt_radio_%s.mp3" % ds):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8082" + u, timeout=10) as resp:
            code = resp.status
    except Exception as e:
        code = str(e)[:40]
    checks.append((u, code == 200)); ok &= (code == 200)
    print("http %s -> %s" % (u, code))

html = (H / "services/runtime/dashboard/brief.html").read_text(encoding="utf-8")
has_card = "np-badge" in html and "yt_newspaper.json" in html
checks.append(("brief_card", has_card)); ok &= has_card
print("checks:", checks)
print("VERIFY_OK" if ok else "VERIFY_FAIL")
sys.exit(0 if ok else 1)
