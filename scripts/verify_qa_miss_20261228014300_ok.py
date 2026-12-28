#!/usr/bin/env python3
"""qa-miss-20261228014300 검증: study 과목 탭 선택자(subject-switcher) 수정 + before/after 증거."""
import pathlib, py_compile, sys

q = pathlib.Path("/home/fred9303/.hermes/scripts/zr_modules/qa_core.py")
a = pathlib.Path("/home/fred9303/.hermes/scripts/app_deep_qa.py")
for p in (q, a):
    if not p.exists():
        print("missing", p); sys.exit(1)
    py_compile.compile(str(p), doraise=True)

s = q.read_text(encoding="utf-8")
need = ["subject-switcher", "data-subject", "과목 탭 줄 없음", "탭 없음(%s)"]
miss = [n for n in need if n not in s]
if miss:
    print("missing tokens", miss); sys.exit(1)

ev = pathlib.Path("/home/fred9303/.hermes/tmp_kr5/qa-miss-20261228014300_evidence.md")
if not ev.exists() or ev.stat().st_size < 200:
    print("no evidence"); sys.exit(1)
t = ev.read_text(encoding="utf-8")
for tok in ("PASS_3DAY_CACHED", '"overflow_px": 0'):
    if tok not in t:
        print("evidence missing", tok); sys.exit(1)

print("OK verify qa-miss-20261228014300: study 과목 탭 선택자(subject-switcher) + before/after 증거")
