#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-HERMES-AUDIT1 확인 명령 — 산출물 md/json 실재와 개수 일치를 본다."""
import json
import pathlib
import sys

Z = pathlib.Path.home() / ".hermes/data/zero_reports"
md = Z / "00_헤르메스_미연결_보물_전수조사표.md"
js = Z / "00_헤르메스_미연결_보물_전수조사표.json"
ok = True
for p in (md, js):
    if not p.exists() or p.stat().st_size < 1000:
        print("MISSING", p)
        ok = False
if ok:
    d = json.loads(js.read_text(encoding="utf-8"))
    tot = sum(c["total"] for c in d["counts"].values())
    orph = sum(c["orphan"] for c in d["counts"].values())
    txt = md.read_text(encoding="utf-8")
    print("total", tot, "orphan", orph, "md_chars", len(txt))
    ok = ok and tot > 1000 and orph > 0 and "즉시 연결 후보 Top 10" in txt
print("VERDICT", "OK" if ok else "FAIL")
sys.exit(0 if ok else 1)
