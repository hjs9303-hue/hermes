#!/usr/bin/env python3
import os, time
SDIR = os.path.expanduser("~/.hermes/scripts")
OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/N100_공용도구목록.md"
files = sorted(f for f in os.listdir(SDIR) if f.endswith(".py"))
lines = [f"# N100 공용 도구 목록 ({time.strftime('%Y-%m-%d %H:%M')})\n", f"총 {len(files)}개 스크립트 (`~/.local/bin/` 등록)\n"]
for f in files:
    lines.append(f"- `{f[:-3]}` (`~/.hermes/scripts/{f}`)")
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT, "w", encoding="utf-8").write("\n".join(lines))
print(f"CATALOG_UPDATED count={len(files)}")
