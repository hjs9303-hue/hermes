#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261218-62 검증: 갱신 보고서가 있고, 하위 8건 표와 남은 3건이 들어 있는지."""
import os, sys
p = "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/2026-12/2026-12-18_261218-62_뉴스프로젝트_상태갱신_keyring2_4.md"
if not os.path.exists(p) or os.path.getsize(p) < 500:
    print("FAIL: report missing/small"); sys.exit(1)
t = open(p, encoding="utf-8").read()
need = ["261211-07", "261216-99", "261217-9996", "261218-18", "261216-173",
        "261212-153", "261217-87", "2026-12-17_muse_Conn", "## 결과", "증거 자리"]
miss = [x for x in need if x not in t]
if miss:
    print("FAIL missing:", miss); sys.exit(1)
print("VERDICT OK bytes=%d" % os.path.getsize(p))
