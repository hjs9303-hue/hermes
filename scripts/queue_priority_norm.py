#!/usr/bin/env python3
"""Normalize numeric priorities in 대기/*.md (0/1->P1, 2->P2, 3/4/5->P3) safely & idempotently (0-token)."""
import collections, json, pathlib, re

h = pathlib.Path.home() / ".hermes"
qwait = h / "local_queue/백로그_큐/대기"
pmap = {"0": "P1", "1": "P1", "2": "P2", "3": "P3", "4": "P3", "5": "P3"}
changed = []
dist = collections.Counter()

for p in sorted(qwait.glob("*.md")):
    if p.name == "index.md": continue
    txt = p.read_text(encoding="utf-8", errors="ignore")
    mp = re.search(r'^priority:\s*(\S+)', txt, re.M)
    if mp and mp.group(1) in pmap:
        new_val = pmap[mp.group(1)]
        new_txt = re.sub(r'^priority:\s*' + re.escape(mp.group(1)) + r'\s*$', f"priority: {new_val}", txt, count=1, flags=re.M)
        p.write_text(new_txt, encoding="utf-8")
        changed.append((p.name, f"{mp.group(1)}->{new_val}"))
        dist[new_val] += 1
    elif mp:
        dist[mp.group(1)] += 1
    else:
        dist["(none)"] += 1

print(json.dumps({"ok": True, "changed": len(changed), "dist": dict(dist.most_common())}, ensure_ascii=False))
