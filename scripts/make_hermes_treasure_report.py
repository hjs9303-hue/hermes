#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""00_헤르메스_미연결_보물_전수조사표.md 를 JSON 스캔 결과에서 만든다."""
import json
import pathlib
import time

H = pathlib.Path.home() / ".hermes"
Z = H / "data/zero_reports"
src = json.loads((Z / "00_헤르메스_미연결_보물_전수조사표.json").read_text(encoding="utf-8"))

# 이름 기반 정적 스캔에서 놓치기 쉬운 것(경로 없이 'hq' 처럼 불리는 것)은 손으로 표시
KNOWN_CONNECTED = {"hq.py", "hq_do.py", "hq_hold.py", "hq_check_all.py"}

lines = []
lines.append("# 헤르메스 시절 미연결·휴면 보물 전수조사표")
lines.append("")
lines.append(f"- 스캔 시각: {src['ts']} · 걸린 시간 {src['elapsed_s']}초 · 0토큰 정적 스캔")
lines.append("- 방법: systemd 유닛(.service/.timer/.d)·crontab·`~/.hermes/cron/jobs.json`·`~/.hermes/registry/*.json`·"
             "대시보드 프론트(*.html, *_src/*.js, static/*.js)·모든 파이썬 코드의 텍스트에서 `파일이름.py` 가 한 번이라도"
             " 나오면 '연결됨'으로 봤다. 한 번도 안 나오면 '미연결 후보'.")
lines.append("- 한계: '이름이 안 보임'이지 '아무도 안 씀'의 증명은 아니다(경로 없이 줄여 부르는 `hq.py` 같은 건 손으로 연결로 표시).")
lines.append("")
lines.append("## 한눈에")
lines.append("")
lines.append("| 묶음 | 전체 | 연결 | 미연결 후보 |")
lines.append("|---|---:|---:|---:|")
for g, ko in (("scripts", "scripts(루트 .py)"), ("investment", "scripts/investment"), ("libs", "~/.hermes/libs"), ("routes", "dashboard/routes")):
    c = src["counts"][g]
    lines.append(f"| {ko} | {c['total']} | {c['connected']} | {c['orphan']} |")
tot = sum(src["counts"][g]["total"] for g in src["counts"])
cono = sum(src["counts"][g]["connected"] for g in src["counts"])
orph = sum(src["counts"][g]["orphan"] for g in src["counts"])
lines.append(f"| **합계** | **{tot}** | **{cono}** | **{orph}** |")
lines.append("")

# Top 10: 미연결 후보 중 큰 것 + 최근 수정
cands = []
for g in ("scripts", "investment", "libs", "routes"):
    for o in src["groups"][g]["orphan"]:
        if o["file"] in KNOWN_CONNECTED:
            continue
        if o["file"].startswith(("_", "test_", "backup", "patch_")) or "bak" in o["file"]:
            continue
        cands.append({**o, "group": g})
cands.sort(key=lambda x: (-x["size"], x["file"]))
lines.append("## 즉시 연결 후보 Top 10 (미연결 후보 중 큰 파일·최근 수정)")
lines.append("")
lines.append("| # | 파일 | 묶음 | 크기 | 수정일 | 메모 |")
lined = 0
for i, c in enumerate(cands[:10], 1):
    memo = ""
    lines.append(f"| {i} | `{c['file']}` | {c['group']} | {c['size']:,}B | {c['mtime']} | {memo} |")
lines.append("")
lines.append("## 묶음별 미연결 후보 상위")
for g, ko in (("scripts", "scripts"), ("investment", "investment"), ("libs", "libs"), ("routes", "routes")):
    os_ = [o for o in src["groups"][g]["orphan"] if o["file"] not in KNOWN_CONNECTED]
    lines.append("")
    lines.append(f"### {ko} — 미연결 후보 {src['counts'][g]['orphan']}개 (상위 15)")
    for o in os_[:15]:
        lines.append(f"- `{o['file']}` {o['size']:,}B · {o['mtime']}")
lines.append("")
lines.append("## 다음에 볼 것")
lines.append("- 여기 후보는 '이름이 어디에도 안 보인다'는 정적 신호만 담았다. 실제 휴면인지, 다른 경로(텔레그램 봇·외부 스케줄러·수동 실행)에서 쓰는지는 연결 후보로 고른 것부터 사람이 확인해야 한다.")
lines.append("- 지우님 승인 없이는 삭제·이동하지 않는다. 아카이브 후보로 표시만 한다.")
lines.append("")
out = Z / "00_헤르메스_미연결_보물_전수조사표.md"
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("wrote", out, len("\n".join(lines)), "chars")
print("top10:", [(c["file"], c["size"]) for c in cands[:10]])
