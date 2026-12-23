#!/usr/bin/env python3
"""261218-TD01 완료 검사 — 3단(파일 존재 → 섹션·개수 → 항목 4요소).

사용: python3 ~/.hermes/scripts/verify_261218_TD01_ok.py
통과하면 rc 0, 아니면 rc 1. 읽기만 한다.
"""
import os
import re
import sys

SHARED = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
DOC = os.path.join(SHARED, "2026-12-18_기술부채_전수조사_분류표.md")
EVID = os.path.join(SHARED, "백로그_큐", "증거", "261218-TD01_실측증거_20261218.md")
DELIVER_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/피클_받을곳"

fails = []
def ok(cond, msg):
    print(("  OK   " if cond else "  FAIL ") + msg)
    if not cond:
        fails.append(msg)

print("[1단계] 파일 존재")
ok(os.path.isfile(DOC), "분류표 정본 존재: %s" % DOC)
ok(os.path.isfile(EVID), "증거 원문 존재: %s" % EVID)
deliv = []
if os.path.isdir(DELIVER_DIR):
    deliv = [f for f in os.listdir(DELIVER_DIR)
             if "기술부채" in f and f.endswith(".md") and f.startswith("2026-12-18_")]
ok(len(deliv) >= 1, "납품본 존재(피클_받을곳): %s" % (deliv or "없음"))

if not os.path.isfile(DOC):
    print("\n결과: 실패 (분류표 없음)")
    sys.exit(1)

text = open(DOC, encoding="utf-8").read()
evtext = open(EVID, encoding="utf-8").read() if os.path.isfile(EVID) else ""

print("\n[2단계] 섹션과 개수")
td = re.findall(r"^### TD-\d\d\.", text, re.M)
ok(len(td) >= 20, "기술부채 항목 >= 20 (실측 %d)" % len(td))
risk = re.findall(r"^\| R-\d\d \|", text, re.M)
ok(len(risk) >= 10, "위험 구조 >= 10 (실측 %d)" % len(risk))
ok("자동 수정 가능" in text and "승인 필요" in text and "관찰" in text, "분류 3종 표기")
ok("삭제 가능 구조" in text, "삭제 가능 구조 목록")
ok("통합 가능 구조" in text, "통합 가능 구조 목록")
ok("줄어드는 숫자" in text or "줄어드는 양" in text, "줄어든 개수 숫자 요약")
top5 = re.findall(r"^\d\. \*\*.+\*\*", text[text.find("## 7."):text.find("## 8.")], re.M) if "## 7." in text else []
ok(len(top5) == 5, "다음 세션 최우선 TOP 5 (실측 %d)" % len(top5))
ok("###" in text and len(text) > 15000, "본문 분량 15KB 이상 (실측 %dB)" % len(text.encode()))

print("\n[3단계] 항목마다 4요소")
for key, need in (("증거:", 20), ("근본 원인:", 20), ("대안:", 20), ("권장:", 20)):
    n = len(re.findall(r"- %s" % re.escape(key), text))
    ok(n >= need, "%s %d개 이상 (실측 %d)" % (key, need, n))
ok(text.count("①") >= 20 and text.count("②") >= 20 and text.count("③") >= 20, "대안 ①②③ 3개씩 표기")

print("\n[보조] 증거 원문")
ok(len(evtext) > 4000, "증거 원문 4KB 이상 (실측 %dB)" % len(evtext.encode()))
ok("E-2" in evtext and "E-4" in evtext and "E-10" in evtext, "증거 항목 E-1~E-15 존재")

print("\n결과: %s (%d개 실패)" % ("통과" if not fails else "실패", len(fails)))
sys.exit(0 if not fails else 1)
