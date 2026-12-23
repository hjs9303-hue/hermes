#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-ICT-PLAN30-V2 검증 — 게이트 PASS + 산출물 + 격리 + 스위치."""
import json, re, subprocess, sys
from pathlib import Path

H = Path.home()
DASH = H / ".hermes/services/runtime/dashboard"
JSON = DASH / "data/ict_30day_plan.json"
PDF = H / ".hermes/data/invest_overlay/ict/ict_30day_plan.pdf"
fails = []
def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(detail) if detail else ""))
    if not cond: fails.append(name)

# 1. 게이트
r = subprocess.run([sys.executable, str(H / ".hermes/scripts/ict_quality_gate.py")], capture_output=True, text=True, timeout=120)
ok("quality_gate rc=0", r.returncode == 0, r.stdout.strip().splitlines()[-1] if r.stdout else r.stderr[:100])

# 2. JSON v2 30일 · 6슬롯
d = json.loads(JSON.read_text(encoding="utf-8"))
days = d.get("days") or []
ok("schema v2", d.get("schema") == "ict_30day_plan/v2")
ok("days=30", len(days) == 30, len(days))
slots = d.get("evidence_slots") or []
ok("evidence_slots 6", len(slots) == 6, slots)
filled = sum(1 for x in days if sum(1 for k in slots if (x.get("evidence_slot") or {}).get(k)) >= 4)
ok("30일 모두 슬롯>=4", filled == 30, filled)
# 동종 축 오답: 정답이 질문문에 없음 + 보기 4개 중복 0
bad = 0
for x in days:
    for q in x.get("quiz") or []:
        o = q.get("options") or []
        if len(o) != 4 or len(set(o)) != 4: bad += 1
        a = q.get("answer")
        if not isinstance(a, int) or not (0 <= a < 4): bad += 1
        elif str(o[a]) in str(q.get("q")): bad += 1
ok("퀴즈 90문항 형식·누출 0", bad == 0, bad)
# 9섹션
ok("9섹션 sections", all(len(x.get("sections") or {}) == 9 for x in days))

# 3. PDF
ok("PDF 존재", PDF.exists() and PDF.stat().st_size > 200000, PDF.stat().st_size if PDF.exists() else 0)
if PDF.exists():
    p = subprocess.run(["pdfinfo", str(PDF)], capture_output=True, text=True, timeout=60)
    pages = re.search(r"Pages:\s+(\d+)", p.stdout or "")
    ok("PDF 페이지>60", bool(pages) and int(pages.group(1)) > 60, pages.group(1) if pages else "?")

# 4. 격리
study = (DASH / "study.html").read_text(encoding="utf-8", errors="ignore")
ok("study.html ICT 0건", len(re.findall(r"(?i)\bict\b", study)) == 0)
invest = (DASH / "invest.html").read_text(encoding="utf-8", errors="ignore")
ok("invest.html ict-plan-v2 포함", "ict-plan-v2" in invest)
ok("invest.html data-ict-day 포함", "data-ict-day" in invest)

# 5. 스위치
g = subprocess.run([sys.executable, str(H / ".hermes/scripts/ict_30day_plan_gen.py")],
                   capture_output=True, text=True, timeout=120,
                   env={**__import__("os").environ, "ICT_DRILL_V1": "0"})
ok("ICT_DRILL_V1=0 → enabled False", "enabled=False" in (g.stdout or ""), (g.stdout or "").strip()[:80])
g = subprocess.run([sys.executable, str(H / ".hermes/scripts/ict_30day_plan_gen.py")],
                   capture_output=True, text=True, timeout=120)
ok("기본 재생성 enabled True", "enabled=True" in (g.stdout or ""), (g.stdout or "").strip()[:80])

print("VERDICT", "OK" if not fails else "FAIL " + ",".join(fails))
sys.exit(0 if not fails else 1)
