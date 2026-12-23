#!/usr/bin/env python3
"""261221-SIMPL-D5 완료 검사: 결정 문서에 담당범위표·정본결정·이관순서·스키마 근거가 실제로 있는지 본다."""
import sys
EV = "/home/fred9303/.hermes/local_queue/백로그_큐/증거/2026-12-22_261221-SIMPL-D5_keyring_3_예약3중체계_단일화_정본결정.md"
need = ["담당 범위", "정본 결정", "이관 순서", "스키마", "다음일_예약.json", "state_wake"]
try:
    d = open(EV, encoding="utf-8").read()
except OSError as e:
    print("FAIL 읽기:", e); sys.exit(1)
miss = [k for k in need if k not in d]
if miss:
    print("FAIL 빠진 항목:", miss); sys.exit(1)
print("ok %d/%d 항목 · 문서 %d자" % (len(need), len(need), len(d)))
sys.exit(0)
