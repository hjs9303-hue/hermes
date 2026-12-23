#!/usr/bin/env python3
"""done_number_standard.py — 완료 증거 숫자 표준 (261217-131)

완료 기록에 숫자·파일 크기·전후 비교가 있는지 검사한다.
  * 시스템 줄(queue_board·supervisor 자동 기록: 시각·티켓번호)은 숫자로 치지 않는다.
    (이걸 세면 모든 티켓이 100% 통과해서 표준이 무의미해진다 — 2026-12-17 실측)
  * 워커가 쓴 줄에 '단위 붙은 숫자'(건/개/회/바이트/KB/MB/%/줄/초/분) 또는
    '전후 비교'(숫자 → 숫자)가 하나 이상 있어야 통과.

쓰는 법:
  python3 done_number_standard.py check <티켓.md>     # 한 건 판정
  python3 done_number_standard.py audit [일수]        # 완료 폴더 포함률 집계
"""
import glob
import os
import re
import sys
from datetime import datetime

ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐/완료"
SYS_LINE = re.compile(
    r"^\s*-\s*\d{4}-\d{2}-\d{2}T[\d:+.Z-]+\s+"
    r"(?:queue_board|factory_supervisor|supervisor|hermes_[0-9a-z]+)\s*:")
UNIT = re.compile(r"\d+\s*(바이트|KB|MB|줄|건|개|회|%|퍼센트|초|분)")
BEFORE_AFTER = re.compile(r"\d[^\n]{0,40}(?:→|->|에서|보다)[^\n]{0,25}\d")
DIGIT = re.compile(r"\d")
FIVE = ("결과", "확인 방법", "다시 쓸 것", "증거 자리")


def worker_record(body):
    """'## 진행 기록' 이후에서 시스템 자동 줄을 뺀 워커 기록."""
    idx = body.find("## 진행 기록")
    sec = body[idx:] if idx >= 0 else body[-6000:]
    return "\n".join(ln for ln in sec.splitlines() if not SYS_LINE.match(ln))


def judge(text):
    return {
        "숫자": bool(DIGIT.search(text)),
        "단위숫자": bool(UNIT.search(text)),
        "전후비교": bool(BEFORE_AFTER.search(text)),
        "네줄": all(k in text for k in FIVE),
    }


def ok(flags):
    return flags["단위숫자"] or flags["전후비교"]


def check(path):
    body = open(path, encoding="utf-8", errors="ignore").read()
    flags = judge(worker_record(body))
    return flags, ok(flags)


def audit(days=2.0, limit=600):
    cut = datetime.now().timestamp() - days * 86400
    rows = []
    for p in glob.glob(os.path.join(ROOT, "**", "*.md"), recursive=True):
        if ".bak" in os.path.basename(p):
            continue
        try:
            st = os.stat(p)
        except OSError:
            continue
        if st.st_mtime >= cut:
            rows.append((st.st_mtime, p))
    rows.sort(reverse=True)
    tot = passed = five = 0
    fails = []
    for _, p in rows[:limit]:
        try:
            flags, good = check(p)
        except OSError:
            continue
        tot += 1
        passed += good
        five += flags["네줄"]
        if not good:
            fails.append(os.path.basename(p))
    pct = lambda n: (100.0 * n / tot) if tot else 0.0
    print("표본 %d건 (최근 %.1f일 완료, 시스템 줄 제외)" % (tot, days))
    print("숫자 표준 통과: %d건 (%.1f%%)" % (passed, pct(passed)))
    print("네 줄(결과·확인 방법·다시 쓸 것·증거 자리) 모두: %d건 (%.1f%%)" % (five, pct(five)))
    print("미달 %d건" % len(fails))
    for f in fails[:10]:
        print("  -", f)
    return tot, passed


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    cmd = sys.argv[1]
    if cmd == "check":
        for path in sys.argv[2:]:
            flags, good = check(path)
            print(("통과 " if good else "미달 ") + os.path.basename(path), flags)
    elif cmd == "audit":
        days = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
        audit(days)
    else:
        print(__doc__)
