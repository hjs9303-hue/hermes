#!/usr/bin/env python3
# verify 261220-918: 99_중복_임시_정리 격리 + 앱 참조 JSON 유지 + study-app 200
import os, sys, urllib.request
R="/mnt/nas_10tb/hermes/01_부산교통공사_운전직"
D=os.path.join(R,"99_중복_임시_정리")
ok=True
def chk(c,msg):
    global ok
    print(("PASS " if c else "FAIL ")+msg)
    if not c: ok=False
chk(os.path.isdir(D), "99_중복_임시_정리 exists")
n=len(os.listdir(D)) if os.path.isdir(D) else 0
chk(n>=41, f"quarantined backups >=41 (got {n})")
for k in ("study_90units.json","study_corp_info.json","study_question_bank.json","study_interview.json"):
    chk(os.path.isfile(os.path.join(R,k)), f"app-read {k} still flat")
try:
    with urllib.request.urlopen("http://127.0.0.1:8082/study-app", timeout=8) as r:
        chk(r.status==200, f"/study-app {r.status}")
except Exception as e:
    chk(False, "/study-app "+str(e)[:60])
idx=os.path.join(R,"INDEX_자료지도.md")
chk(os.path.isfile(idx) and "1차 정리 실행 결과" in open(idx,encoding="utf-8",errors="replace").read(),
    "INDEX has 1차 정리 실행 결과 section")
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
