#!/usr/bin/env python3
import sys, re, urllib.request
D="/home/fred9303/.hermes/services/runtime/dashboard/"
html=open(D+"shift.html",encoding="utf-8").read()
core=open(D+"shift_src/modules/00-core.js",encoding="utf-8").read()
com=open(D+"shift_src/modules/65-commute.js",encoding="utf-8").read()
ok=True
def chk(c,m):
    global ok
    print(("OK  " if c else "FAIL")+" "+m)
    if not c: ok=False
chk("HOLIDAYS={" in core and "const HOLS={" not in core, "연도별 HOLIDAYS 표")
chk("function hasHolYear" in core and "function saveHolidayYear" in core, "연도별 자료 유무·저장 함수")
chk("METRO_TRANSFER_MIN" not in com and "END_EARLY_MIN" not in com, "상수 2개 제거")
chk("function transferMin" in com and "function endEarlyMin" in com, "설정 읽기 함수")
chk("id=\"timeCfgCard\"" in html and "id=\"holCfgCard\"" in html, "설정 카드 2개")
chk("calDataNote" in html, "달력 확인 필요 자리")
try:
    code=urllib.request.urlopen("http://127.0.0.1:8082/shift-app",timeout=5).getcode()
except Exception as e:
    code=0
chk(code==200, "라이브 200 (local)")
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
