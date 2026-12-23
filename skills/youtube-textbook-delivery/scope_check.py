#!/usr/bin/env python3
"""공부자료 범위 검문: 기계일반·NCS 밖 문구 차단 (0토큰)."""
import sys
FORBIDDEN = ["전기기초", "주식 매수", "실거래 주문", "60일 전 법령", "시험 60일", "급여명세서"]
A4_TOKENS = ["@page", "A4", "18mm", "15mm"]
def check(text, html=False):
    hits = [w for w in FORBIDDEN if w in text]
    missing = [t for t in A4_TOKENS if t not in text] if html else []
    return hits, missing
if __name__ == "__main__":
    html = "--html" in sys.argv
    paths = [a for a in sys.argv[1:] if not a.startswith("--")]
    text = open(paths[0], encoding="utf-8", errors="ignore").read() if paths else sys.stdin.read()
    hits, missing = check(text, html)
    if hits: print("차단 문구:", ", ".join(hits))
    if missing: print("A4 조판 토큰 누락:", ", ".join(missing))
    print("OK" if not hits and not missing else "FAIL")
    sys.exit(0 if not hits and not missing else 1)
