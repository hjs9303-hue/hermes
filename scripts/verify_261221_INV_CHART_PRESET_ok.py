#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-INV-CHART-PRESET 검증: 레지스트리 단위 시험(node) + 빌드 + 격리."""
import json, re, subprocess, sys
from pathlib import Path

H = Path.home()
SRC = H / ".hermes/services/runtime/dashboard/invest_src"
fails = []
def ok(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(detail) if detail else ""))
    if not cond: fails.append(name)

# 1. build --check
r = subprocess.run([sys.executable, str(SRC / "build.py"), "--check"], capture_output=True, text=True, timeout=120)
ok("build --check rc0", r.returncode == 0, (r.stdout or r.stderr)[-120:])
try:
    j = json.loads(r.stdout[r.stdout.index("{"):])
    ok("node_ok", j.get("node", {}).get("node_ok") is True)
    ok("order_guard_hits 0", j.get("order_guard_hits") == 0, j.get("order_guard_hits"))
except Exception as e:
    ok("build json parse", False, e)

# 2. node 단위 시험 — sanitizeMarkersForLwc / clampRange / activeLayers
js = r'''
const fs = require('fs');
const src = fs.readFileSync(process.env.KR2_LWC_JS, 'utf8');
// 최소 DOM 스텁
global.window = { location: { search: '' }, addEventListener(){}, INV_CHART_LWC: null };
global.document = { getElementById(){ return null; }, addEventListener(){}, readyState: 'loading', head: { appendChild(){} }, createElement(){ return {}; }, body: null };
global.navigator = { userAgent: 'node' };
eval(src);
const L = window.INV_CHART_LAYERS;
const bars = [{time:'2026-12-18'},{time:'2026-12-21'},{time:'2026-12-22'},{time:'2026-12-23'}];
const raw = [
  {time:'2026-12-20', text:'주말신호', position:'aboveBar'},
  {time:'2026-12-19', text:'토요일', position:'aboveBar'},
  {time:'2026-12-23', text:'화요일', position:'aboveBar'},
  {time:'2026-01-01', text:'범위밖', position:'aboveBar'}
];
const out = L.sanitizeMarkersForLwc(bars, raw);
console.log(JSON.stringify({out, caps:L.caps, layers:L.activeLayers('ICT_TACTICAL','1d'), layers4h:L.activeLayers('ICT_TACTICAL','4h'), clamp:L.clampRange(bars)}));
'''
import os
r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60, env={**os.environ, "KR2_LWC_JS": str(SRC / "modules/34-chart-lwc.js")})
ok("node unit rc0", r.returncode == 0, (r.stderr or "")[-200:])
if r.returncode == 0:
    d = json.loads(r.stdout.strip().splitlines()[-1])
    out = d["out"]
    ok("주말 마커 월요일 스냅", any(x["time"] == "2026-12-21" for x in out), out)
    ok("범위 밖 마커 제거", all(x.get("text") != "범위밖" for x in out))
    ok("마커 정렬·중복 제거", len(out) <= 15 and [x["time"] for x in out] == sorted(x["time"] for x in out))
    ok("캡 8/6/15/0.15", d["caps"] == {"max_price_lines": 8, "max_box_primitives": 6, "max_markers": 15, "y_axis_clamp_pct": 0.15}, d["caps"])
    ok("일봉에서 킬존 레이어 제외", "ict_killzone_intraday_only" not in d["layers"])
    ok("4시간에서 킬존 레이어 포함", "ict_killzone_intraday_only" in d["layers4h"])
    ok("clamp 범위", d["clamp"] is None or d["clamp"]["max"] > d["clamp"]["min"], d["clamp"])

# 3. invest.html 에 반영
html = (H / ".hermes/services/runtime/dashboard/invest.html").read_text(encoding="utf-8", errors="ignore")
ok("invest.html INV_CHART_LAYERS", "INV_CHART_LAYERS" in html)
ok("invest.html INV_ICT_MARKERS", "INV_ICT_MARKERS" in html)
ok("invest.html CHART_PRESET_V1", "CHART_PRESET_V1" in html)

# 4. 격리
study = (H / ".hermes/services/runtime/dashboard/study.html").read_text(encoding="utf-8", errors="ignore")
ok("study.html CHART_PRESET 0건", "CHART_PRESET" not in study and "INV_CHART_LAYERS" not in study)

print("VERDICT", "OK" if not fails else "FAIL " + ",".join(fails))
sys.exit(0 if not fails else 1)
