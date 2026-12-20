#!/usr/bin/env python3
"""261220-SHOME1 검증: 공부앱 홈/탭 분리 반영 상태 확인."""
import hashlib, json, subprocess, sys, urllib.request
from pathlib import Path

D = Path("/home/fred9303/.hermes/services/runtime/dashboard")
ok = True

def chk(name, cond, extra=""):
    global ok
    print(("OK  " if cond else "FAIL"), name, extra)
    if not cond:
        ok = False

# 1) build check
r = subprocess.run([sys.executable, str(D / "study_src/build.py"), "--check"],
                   capture_output=True, text=True, timeout=60)
out = (r.stdout or "") + (r.stderr or "")
chk("build --check match=True", r.returncode == 0 and "match=True" in out, out.strip()[-160:])

# 2) live study.html
live = (D / "study.html").read_text(encoding="utf-8", errors="ignore")
chk("탭 스타일/스크립트 존재", "study-home-tabs-261220" in live)
for key in ("data-htab", "concept", "quiz", "exam2027", "homeTab"):
    chk("탭 표식 " + key, key in live)

# 3) HTTP 200
for path in ("/study-app", "/study.html"):
    try:
        rq = urllib.request.urlopen("http://127.0.0.1:8082" + path, timeout=8)
        chk("HTTP 200 " + path, rq.status == 200, str(rq.status))
    except Exception as e:
        chk("HTTP 200 " + path, False, str(e)[:100])

# 4) 배포 전 UI 게이트 영수증
rcp = Path("/home/fred9303/.hermes/state/pre_deploy_receipts/study.json")
try:
    d = json.loads(rcp.read_text(encoding="utf-8"))
    chk("pre_deploy 영수증 PASS", d.get("status") == "PASS", d.get("ts_str", ""))
    src_m = Path("/home/fred9303/.hermes/services/runtime/dashboard/study.html").stat().st_mtime
    chk("영수증이 정본 수정보다 뒤", float(d.get("ts", 0)) >= src_m, "%s vs %s" % (d.get("ts_str"), src_m))
except Exception as e:
    chk("pre_deploy 영수증", False, str(e)[:100])

# 5) 앱 검수 영수증
qa = Path("/home/fred9303/.hermes/state/qa_receipts/study.json")
try:
    q = json.loads(qa.read_text(encoding="utf-8"))
    chk("app_deep_qa 영수증", str(q.get("status", "")).startswith("PASS"), q.get("ts_str", ""))
except Exception as e:
    chk("app_deep_qa 영수증", False, str(e)[:100])

print("VERDICT", "OK" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
