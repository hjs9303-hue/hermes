#!/usr/bin/env python3
import re, sys
from pathlib import Path
from collections import defaultdict

q = Path.home() / ".hermes/local_queue/백로그_큐"
target = sys.argv[1] if len(sys.argv) > 1 else "대기"
base = q / target
groups = defaultdict(list)

files = list(base.rglob("*.md")) if target in ("진행중", "완료") else list(base.glob("*.md"))
for p in sorted(files):
    txt = p.read_text(encoding="utf-8", errors="replace")[:1200]
    m_id = re.search(r'^id:\s*"?([^\n"]+)"?', txt, re.M)
    m_ti = re.search(r'^title:\s*"?([^\n"]+)"?', txt, re.M)
    m_pr = re.search(r'^priority:\s*(\S+)', txt, re.M)
    m_pj = re.search(r'^project:\s*"?([^\n"]+)"?', txt, re.M)
    tid = m_id.group(1).strip() if m_id else p.stem
    title = m_ti.group(1).strip() if m_ti else p.stem
    prio = m_pr.group(1).strip().strip('"') if m_pr else "9"
    proj = m_pj.group(1).strip() if m_pj else "기타/미분류"
    groups[proj].append((prio, tid, title))

prio_rank = {"P0": 0, "0": 0, "P1": 1, "1": 1, "P2": 2, "2": 2, "P3": 3, "3": 3}
print(f"[{target}] 총 {sum(len(v) for v in groups.values())}건 (0토큰 집계)")
for proj, items in sorted(groups.items(), key=lambda x: -len(x[1])):
    items.sort(key=lambda x: prio_rank.get(x[0], 9))
    print(f"\n■ {proj} ({len(items)}건)")
    for prio, tid, title in items[:15]:
        print(f"  - [{prio}] {tid}: {title}")
