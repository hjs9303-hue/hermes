#!/usr/bin/env python3
"""261217-9921: 타임라인의 '전후 실측' 표기를 '그날 마감 실측'으로 정확히 바꾼다."""
import os, shutil, sys
from datetime import datetime
TS = datetime.now().strftime("%Y%m%d_%H%M%S")
H = os.path.expanduser("~/.hermes")
SP = os.path.join(H, "scripts/structure_patchnote.py")
BH = os.path.join(H, "services/runtime/dashboard/bottleneck.html")
JOBS = [
    (SP, '<div class="tl-num">전후 실측: ', '<div class="tl-num">그날 마감 실측: '),
    (SP, 'num_line = "전후 실측 기록 없음(그 날 통계가 아직 없습니다)"', 'num_line = "그날 마감 실측 기록 없음(그 날 통계가 아직 없습니다)"'),
    (BH, '<div class="num">전후: \'+esc(line)+\'</div>', '<div class="num">그날 마감 실측: \'+esc(line)+\'</div>'),
    (BH, 'line="전후 실측 기록 없음"', 'line="그날 마감 실측 기록 없음"'),
]
for path, old, new in JOBS:
    s = open(path, encoding="utf-8").read()
    if new in s:
        print("ALREADY", os.path.basename(path)); continue
    if old not in s:
        print("MISS", os.path.basename(path), old[:50]); continue
    shutil.copy2(path, path + ".bak_9921label_" + TS)
    open(path, "w", encoding="utf-8").write(s.replace(old, new, 1))
    print("OK", os.path.basename(path), "->", new[:40])
