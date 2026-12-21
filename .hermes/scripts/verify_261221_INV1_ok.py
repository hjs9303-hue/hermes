#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-INV1 확인 명령 — 6종 슬림 라우팅·찬반 카드·GitHub 레이더가 실제로 돌고 등록됐는지."""
import json
import pathlib
import subprocess
import sys

S = pathlib.Path.home() / ".hermes/scripts"
ok = True
z = S / "zero_inv_core3.py"
if not z.exists():
    print("MISSING zero_inv_core3.py")
    sys.exit(1)
src = z.read_text(encoding="utf-8")
for k in ("pick_inv_skill_slim", "build_zero_debate_card", "run_weekly_gh_radar", "INV_SKILL_CORE", "INVEST_DEBATE_V1", "GH_RADAR_V1"):
    if k not in src:
        print("MISSING symbol", k)
        ok = False
r = subprocess.run(["python3", str(z), "--selftest"], capture_output=True, text=True, timeout=60)
print("selftest rc", r.returncode, (r.stdout or r.stderr).strip()[-160:])
ok = ok and r.returncode == 0 and "SELFTEST_OK" in (r.stdout or "")
# zero_routines 에 r34 등록·ROUTINES 포함
zr = (S / "zero_routines.py").read_text(encoding="utf-8")
ok = ok and "r34_invest_core3" in zr.split("ROUTINES = [")[1].split("]")[0]
print("r34 in ROUTINES", "r34_invest_core3" in zr.split("ROUTINES = [")[1].split("]")[0])
# 스킬 6종 실재
base = pathlib.Path.home() / ".hermes/skills/invest-skill-pack"
for n in ("bear-case", "catalyst-calendar", "earnings-preview", "dividend-analysis", "risk-stress-test", "trade-postmortem"):
    if not (base / n / "SKILL.md").exists():
        print("MISSING skill", n)
        ok = False
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
