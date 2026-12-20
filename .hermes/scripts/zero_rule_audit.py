#!/usr/bin/env python3
"""zero_rule_audit: 규칙 문서 옛 이름·애매 문구 무토큰 감사. 261217-138"""
import json, re, sys
from pathlib import Path
BASE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
DOCS = ["00_README_에이전트_필독.md","규칙_한장_정본.md","RULES_INDEX.md","00_3단_에이전트_구조.md","조율팀_공동운영_규약.md","일크기별_협업규칙.md","헤르메스_활용_가이드.md","헤르메스_하네스_운영규칙.md","미리준비_규칙.md","백로그_큐/QUEUE_README.md","백로그_큐/운영규칙_v1.md","도식화_표현_가이드.md","스킬/README.md","프로젝트/README.md","규칙집_자동생성_2026-12-13.md"]
OLD = ["조율팀","jiwoo-server","큐잉3은 보조","헤르메스 본티켓"]
VAGUE = ["적절히","필요시","빠르게","가능하면","수시로"]
out = []
for d in DOCS:
    p = BASE / d
    if not p.exists():
        out.append({"doc": d, "exists": False}); continue
    t = p.read_text(encoding="utf-8", errors="ignore")
    out.append({"doc": d, "exists": True, "lines": t.count("\n")+1, "bytes": len(t.encode()),
                "old": {w: t.count(w) for w in OLD if t.count(w)},
                "vague": {w: t.count(w) for w in VAGUE if t.count(w)}})
print(json.dumps(out, ensure_ascii=False, indent=1))
