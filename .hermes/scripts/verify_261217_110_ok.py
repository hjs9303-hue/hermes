#!/usr/bin/env python3
import sys, urllib.request
D="/home/fred9303/.hermes/services/runtime/dashboard/"
html=open(D+"shift.html",encoding="utf-8").read()
hero=open(D+"shift_src/modules/10-hero.js",encoding="utf-8").read()
com=open(D+"shift_src/modules/65-commute.js",encoding="utf-8").read()
tpl=open(D+"shift_src/template.html",encoding="utf-8").read()
ok=True
def chk(c,m):
    global ok
    print(("OK  " if c else "FAIL")+" "+m)
    if not c: ok=False
chk('id="homeSummary"' in tpl, "홈 맨 위 요약 자리")
chk("function renderHomeSummary" in hero and "function renderHero" in hero, "renderHomeSummary")
chk("sumLeaveInfo" in com and "sumFirstMeal" in com and "sumHandoverStn" in com, "요약 계산 함수 3개")
chk("sumBtnAlarm" in hero and "exportICS()" in hero, "알람·캘린더 버튼")
chk("mealStnKey" in com, "식사 역 키 정규화")
chk("goCommuteSet()" in hero, "출퇴근 설정 버튼")
chk("renderHomeSummary();" in hero, "renderHero 에서 호출")
try: code=urllib.request.urlopen("http://127.0.0.1:8082/shift-app",timeout=5).getcode()
except Exception: code=0
chk(code==200, "라이브 200")
import re
m=re.search(r'summaryWork', '')
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
