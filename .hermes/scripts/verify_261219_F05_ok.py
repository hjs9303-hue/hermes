#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_261219_F05_ok.py — 261219-F05 검증.
투자앱 READONLY 안전선(주문 금지) + 08시 아침 브리핑(시황·보유·뉴스) 실제 발송 연결.
"""
import json
import os
import py_compile
import re
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

H = Path.home()
S = H / ".hermes/scripts"
D = H / ".hermes/services/runtime/dashboard"
ok = True


def chk(name, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        ok = False


# 1) READONLY: broker.py 상수 + 주문 호출 0
b = (H / "invest/broker.py").read_text(encoding="utf-8")
chk("broker.py READONLY=True 상수", "READONLY=True" in b)
posts = [ln for ln in b.splitlines() if 'http("POST"' in ln]
chk("broker.py POST 호출은 oauth 토큰 2곳뿐", len(posts) == 2 and all("oauth2/token" in ln or "self.BASE+path" in ln for ln in posts))

order_hits = []
for f in sorted((H / "invest").glob("*.py")):
    t = f.read_text(encoding="utf-8", errors="ignore")
    for m in re.finditer(r"/order[^\s\"']*|/orders|order\.do", t, re.I):
        order_hits.append(f.name)
chk("~/invest/*.py 주문·취소 API 경로 0건", len(order_hits) == 0)

# 2) invest2.html 읽기 전용 안내문
h2 = (D / "invest2.html").read_text(encoding="utf-8")
chk("invest2.html 읽기 전용 안내문(readonlyNote)", "readonlyNote" in h2 and "읽기 전용" in h2 and "주문·매매" in h2)
chk("invest2.html 외부 주문 호출 없음(fetch는 invest_state.json 1곳)", h2.count("fetch(") == 1 and "invest_state.json" in h2)

# 3) invest_brief.py 시황·뉴스 확장
ib = (S / "invest_brief.py").read_text(encoding="utf-8")
chk("invest_brief.py _market_news_lines", "_market_news_lines" in ib)
chk("invest_brief.py 시황·뉴스·조회 전용 문구", all(k in ib for k in ("시황:", "뉴스:", "조회 전용", "invest_market.json", "invest_news.json")))
try:
    py_compile.compile(str(S / "invest_brief.py"), doraise=True)
    chk("invest_brief.py py_compile", True)
except Exception as e:  # noqa: BLE001
    chk("invest_brief.py py_compile: " + str(e)[:80], False)

r = subprocess.run([sys.executable, str(S / "invest_brief.py"), "--force", "--dry-run"],
                   capture_output=True, text=True, timeout=60)
out = r.stdout or ""
chk("invest_brief.py --force --dry-run rc=0", r.returncode == 0)
chk("브리핑 문구에 보유(총자산)·시황·뉴스·조회 전용 포함",
    all(k in out for k in ("총자산", "시황: 코스피", "뉴스:", "조회 전용")))
chk("브리핑 시험 표시 [시험] 포함", "[시험]" in out)

# 4) 08시 훅 + 실제 발송 기록
hook = (H / ".config/systemd/user/hermes-reconcile.service.d/10-invest-brief.conf")
chk("08시 훅 drop-in 에 invest_brief.py", hook.exists() and "invest_brief.py" in hook.read_text(encoding="utf-8"))
st_p = H / ".hermes/runtime/state/invest_brief_state.json"
st = json.loads(st_p.read_text(encoding="utf-8")) if st_p.exists() else {}
chk("발송 상태 파일 brief_date 있음", bool(st.get("brief_date")))
chk("발송 시각 08시대(T08) 기록", "T08:" in str(st.get("brief_at", "")))

# 5) HTTP 200
for name in ("invest.html", "invest2.html", "invest_state.json", "invest_news.json", "invest_market.json"):
    try:
        code = urlopen("http://127.0.0.1:8082/" + name, timeout=5).status
    except Exception:  # noqa: BLE001
        code = 0
    chk("HTTP 200 /" + name, code == 200)

print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
