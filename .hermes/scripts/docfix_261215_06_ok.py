#!/usr/bin/env python3
"""261215-06 확인: 정본 문서가 실제 코드와 맞는지 검사한다."""
import os, re, sys, json
SH="/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
S=os.path.expanduser("~/.hermes/scripts")
D=os.path.join(SH,"구조_현행_2026-12-15.md")
doc=open(D,encoding="utf-8").read()
bad=[]
# 1) 큐잉1 → 큐잉 (편제표 실제 이름)
if "큐잉1" in doc: bad.append("정본에 옛 이름 '큐잉1' 남음")
# 2) 완료 일곱 줄
if "완료 기록은 네 줄" not in doc: bad.append("정본이 완료 네 줄 규칙을 안 담음")
if "일곱 가지" in doc: bad.append("정본에 옛 '일곱 가지' 남음")
# 3) 회수 기준이 코드와 맞는가
fs=open(os.path.join(S,"factory_supervisor.py"),encoding="utf-8").read()
m=re.search(r"^_RECLAIM_MIN_SEC\s*=\s*(\d+)\s*\*\s*60\s*\*\s*60",fs,re.M)
if not m: bad.append("코드에서 _RECLAIM_MIN_SEC 못 찾음")
elif "3시간" not in doc: bad.append("정본 막힌일 절에 3시간 없음")
# 4) completion_five 원인·과정
cf=open(os.path.join(S,"completion_five.py"),encoding="utf-8").read()
if 'EXTRA = ("원인", "과정")' not in cf: bad.append("completion_five 에 원인·과정 없음")
# 5) 사람결정 배정금지 코드
if "_hold_conditions(txt).get('human')" not in fs: bad.append("사람결정 배정금지 코드 없음")
elif "사람 결정 대기" not in doc: bad.append("정본에 사람결정 대기 절 없음")
# 6) 파생물이 정본과 맞는가
import subprocess
r=subprocess.run([sys.executable,"정본에서_파생_만들기.py","--check"],cwd=SH,capture_output=True,text=True)
if r.returncode!=0: bad.append("파생물 어긋남: "+r.stdout.strip()[-120:])
# 7) 복사본 표시
for f in ["00_스킬_5Why_근본해결.md","조율팀_공동운영_규약.md","시스템_헌법.md"]:
    if "2026-12-15 정정" not in open(os.path.join(SH,f),encoding="utf-8").read():
        bad.append("복사본 표시 빠짐: "+f)
print(json.dumps({"ok":not bad,"problems":bad},ensure_ascii=False))
sys.exit(0 if not bad else 1)
