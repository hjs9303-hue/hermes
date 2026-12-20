#!/usr/bin/env python3
import sys, re, urllib.request
D="/home/fred9303/.hermes/services/runtime/dashboard/"
tpl=open(D+"shift_src/template.html",encoding="utf-8").read()
com=open(D+"shift_src/modules/96-common.js",encoding="utf-8").read()
th=open(D+"shift_src/modules/95-theme.js",encoding="utf-8").read()
live=open(D+"shift.html",encoding="utf-8").read()
ok=True
def chk(c,m):
    global ok
    print(("OK  " if c else "FAIL")+" "+m)
    if not c: ok=False
chk("user-scalable" not in tpl and "maximum-scale" not in tpl, "viewport 확대 허용")
chk(not [m for m in re.findall(r'font-size:\s*([0-9.]+)px', tpl) if float(m)<10], "template 10px 미만 글자 0")
chk("&quot;" in com and "&#39;" in com, "esc 따옴표 이스케이프")
chk("mateCandBoxDia" in th and "mateCandBoxDate" in th and 'id="mateCandBox"' not in th, "후보 상자 아이디 분리(중복 0)")
chk('id="stPrev" aria-label' in tpl and 'data-close="diaPop" aria-label' in tpl, "아이콘 버튼 aria-label")
chk("aria-label=\\\"이전 달\\\"" in th or 'aria-label="이전 달"' in th, "동료 달력 이전/다음 달 aria-label")
chk("function esc(t){return String(t==null?'':t)" in com, "esc null 처리")
chk("user-scalable" not in live and "mateCandBoxDia" in live, "라이브 반영")
try: code=urllib.request.urlopen("http://127.0.0.1:8082/shift-app",timeout=5).getcode()
except Exception: code=0
chk(code==200,"라이브 200")
print("VERDICT","OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
