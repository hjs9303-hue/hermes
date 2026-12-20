#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261219-09 검증: AA025 반납잠금 후속 확인 증거 파일이 필수 항목을 담았는지."""
import sys
P = "/mnt/nas_10tb/hermes/04_\uc5d0\uc774\uc804\ud2b8_\ud611\uc5c5/\uacf5\uc720/\ubc31\ub85c\uadf8_\ud050/\uc99d\uac70/261219-09/261219-09_keyring_3_AA025_\uc601\ud5a5\ub3c4_\ud655\uc778.md"
try:
    s = open(P, encoding="utf-8").read()
except OSError as e:
    print("FAIL read", e); sys.exit(1)
need = ["RETURN_LOOP_LOCK", "16\uac74", "\uacb0\uacfc", "\ud655\uc778 \ubc29\ubc95", "\uc2e4\ud328 \ubaa8\uc591"]
miss = [n for n in need if n not in s]
print("VERDICT", "OK" if not miss else ("MISSING " + ",".join(miss)))
sys.exit(0 if not miss else 1)
