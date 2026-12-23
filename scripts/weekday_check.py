#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""weekday_check.py v2 — 문서 안의 날짜·요일 표기가 실제 달력과 맞는지 검사한다.

지원 표기
  12월 15일(월) / 12월 15일 월요일 / 2026년 12월 15일(월)
  12/15(월) / 2026.12.15(월)
  범위: 12/13(토)~14(일)   ← 뒤쪽 날짜는 앞의 달을 물려받는다
  12/15~16(수)            ← 뒤쪽에 요일이 붙은 형태

연도 판단
  같은 줄의 "2027년" 표기 → 그 연도. 없으면 문항 제목 줄(###/**)의 연도를 물려받고,
  그것도 없으면 문서 첫 ISO 날짜(YYYY-MM-DD) 또는 --year.

사용
  weekday_check.py 파일...
  weekday_check.py --recent 3 리서치폴더 01폴더   # 최근 3일 수정 md만 검사
  weekday_check.py --quiet ...                   # 요약만
  weekday_check.py --json ...                    # 기계용 출력
  weekday_check.py --year 2027 파일              # 기본 연도 지정

종료 코드
  0 = 모두 맞음   1 = 불일치 있음   2 = 검사할 파일 없음
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import sys
import time

WEEK = "월화수목금토일"
WEEK_RE = "[월화수목금토일]"

P_KO = re.compile(r"(?:(20\d{2})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일\s*[\(\[]?\s*(" + WEEK_RE + r")(?:요일)?\s*[\)\]]?")
P_SL = re.compile(r"(?<![\d/])(?:(20\d{2})[.\-/]\s*)?(\d{1,2})\s*[/.]\s*(\d{1,2})\s*일?\s*[\(\[]\s*(" + WEEK_RE + r")\s*[\)\]]")
P_TAIL = re.compile(r"[~–-]\s*(\d{1,2})\s*일?\s*[\(\[]\s*(" + WEEK_RE + r")\s*[\)\]]")
P_YEAR = re.compile(r"(20\d{2})\s*년")


def doc_year(text, given):
    if given:
        return given
    m = re.search(r"(20\d{2})-\d{2}-\d{2}", text)
    if m:
        return int(m.group(1))
    m = P_YEAR.search(text)
    if m:
        return int(m.group(1))
    return dt.date.today().year


def check_text(text, year):
    """return [(line_no, 표기, 실제요일, 적용연도)]"""
    bad = []
    base_year = doc_year(text, year)
    lines = text.splitlines()

    # 제목(## ...)에 적힌 연도를 그 아래 문단의 기본 연도로 쓴다
    sec_year = [base_year] * len(lines)
    cur = base_year
    for i, line in enumerate(lines):
        if line.lstrip().startswith("#"):
            m = P_YEAR.search(line)
            if m:
                cur = int(m.group(1))
        sec_year[i] = cur

    def nearest_prev_year(i):
        """해설 줄이면 바로 위 문항 줄의 연도를 물려받는다."""
        for j in range(i - 1, max(-1, i - 4), -1):
            if not lines[j].strip():
                continue
            m = P_YEAR.search(lines[j])
            if m:
                return int(m.group(1))
            if re.match(r"^\s*(###|\*\*\d+\.)", lines[j]):
                break
        return sec_year[i]

    doc_month, doc_iso_year = 0, base_year
    _dm = re.search(r"(20\d{2})-(\d{2})-(\d{2})", text)
    if _dm:
        doc_iso_year, doc_month = int(_dm.group(1)), int(_dm.group(2))

    def line_year(i, line, start=0):
        # 날짜 바로 앞 15자 안의 연도만 그 날짜의 연도로 본다
        m = P_YEAR.search(line[max(0, start - 25):start])
        if m:
            return int(m.group(1))
        s = line.lstrip()
        if s.startswith("- 해설") or s.startswith("해설") or s.startswith("- 정답"):
            return nearest_prev_year(i)
        # 12월 문서에 "1/8"처럼 앞 달이 나오면 이듬해 일정으로 읽는다
        m2 = re.search(r"(\d{1,2})\s*[/월]", line[max(0, start):start + 6])
        if m2 and doc_month >= 10 and int(m2.group(1)) < doc_month:
            return doc_iso_year + 1
        return sec_year[i]

    for i, line in enumerate(lines):
        hits = []      # (start_in_line, month, day, weekday, shown, year)

        for pat in (P_KO, P_SL):
            for m in pat.finditer(line):
                yy, mo, da, wd = m.groups()
                y = int(yy) if yy else line_year(i, line, m.start())
                hits.append((m.start(), int(mo), int(da), wd, m.group(0), y))
        for m in P_TAIL.finditer(line):
            da, wd = m.groups()
            prev = [h for h in hits if h[0] < m.start()]
            if not prev:
                continue
            base = max(prev, key=lambda h: h[0])
            hits.append((m.start(), base[1], int(da), wd, m.group(0), base[5]))
        for start, mo, da, wd, shown, y in sorted(hits):
            if not (1 <= mo <= 12 and 1 <= da <= 31):
                continue
            try:
                real = WEEK[dt.date(y, mo, da).weekday()]
            except ValueError:
                continue
            if real != wd:
                bad.append((i + 1, shown, real, y))
    return bad


def check_file(path, year):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    return check_text(text, year)


def collect(roots, recent_days):
    files = []
    cutoff = time.time() - recent_days * 86400 if recent_days else None
    for r in roots:
        if os.path.isdir(r):
            for p in glob.glob(os.path.join(r, "**", "*.md"), recursive=True):
                if cutoff and os.path.getmtime(p) < cutoff:
                    continue
                files.append(p)
        elif os.path.exists(r):
            files.append(r)
    return sorted(set(files))


def main():
    ap = argparse.ArgumentParser(description="문서 날짜·요일 표기 검사")
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--year", type=int, default=0)
    ap.add_argument("--recent", type=float, default=0, help="최근 N일 안에 수정된 md만")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    files = collect(a.paths, a.recent)
    if not files:
        print("검사할 파일이 없습니다.", file=sys.stderr)
        return 2

    result = {}
    for f in files:
        bad = check_file(f, a.year)
        if bad:
            result[f] = bad

    if a.json:
        print(json.dumps({"checked": len(files),
                          "bad": {k: [{"line": l, "shown": s, "real": r, "year": y} for l, s, r, y in v]
                                  for k, v in result.items()}}, ensure_ascii=False, indent=2))
    else:
        for f, bad in result.items():
            print("■ %s" % f)
            for line, shown, real, y in bad[:12]:
                print("   L%-4d %-22s → %d년 실제 %s요일" % (line, shown, y, real))
            if len(bad) > 12:
                print("   … 그 밖 %d곳" % (len(bad) - 12))
        if result:
            print("\n요일 불일치: 파일 %d개 / %d곳 (검사 %d개)" %
                  (len(result), sum(len(v) for v in result.values()), len(files)))
        elif not a.quiet:
            print("요일 표기 이상 없음 (검사 %d개 파일)" % len(files))
    return 1 if result else 0


if __name__ == "__main__":
    sys.exit(main())
