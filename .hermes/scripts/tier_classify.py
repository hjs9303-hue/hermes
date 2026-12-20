#!/usr/bin/env python3
"""대기 티켓을 가벼운 일과 무거운 일로 나누는 무토큰 분류기 (261219-TIER). 읽기 전용."""
import glob, os, re, sys
Q="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
LIGHT=("문서","정리","검수","자료","조사","선작업","대조","목록","보고","흡수","지도")
HEAVY=("엔진","queue_board","보안","배포","마이그레이션","단일화","게이트","잠금","핵심 코드","구조개선")
def classify(path):
    t=open(path,encoding="utf-8",errors="ignore").read(3000)
    m=re.search(r'^tier:\s*"?([^"\n]+)',t,re.M)
    if m: return "light" if "light" in m.group(1) else "heavy"
    head=t[:1200]
    if any(k in head for k in HEAVY): return "heavy"
    if any(k in head for k in LIGHT): return "light"
    return "heavy"
if __name__=="__main__":
    files=sorted(glob.glob(Q+"/대기/*.md"))
    light=[f for f in files if classify(f)=="light"]
    print(f"대기 {len(files)}건 · 가벼운 일 {len(light)}건 · 무거운 일 {len(files)-len(light)}건")
    if "--list" in sys.argv:
        for f in light: print("light",os.path.basename(f))
