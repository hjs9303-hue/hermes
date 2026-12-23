#!/usr/bin/env python3
"""조사지도 INDEX.md(큼)에서 경량 색인을 만든다. 매번 읽는 건 경량만."""
import os, re
ROOT="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/"
lines=open(ROOT+"INDEX.md",encoding="utf-8",errors="ignore").read().splitlines()
secs={}; cur="기타"; dated=[]
for l in lines:
    if l.startswith("## "): cur=l[3:].strip()
    if ".md" in l:
        secs[cur]=secs.get(cur,0)+1
        m=re.search(r"2026-12-(\d\d)",l)
        if m: dated.append((int(m.group(1)),l.strip()[:120]))
dated.sort(reverse=True)
out=["# 조사지도 경량 색인 (자동 생성)","",
"> 규칙은 `../핵심규칙_한장.md`와 `../00_README_에이전트_필독.md`만. 전체 색인 `INDEX.md`는 크니 매번 읽지 않는다. 여기서 못 찾으면 전체 색인을 키워드로 검색해 해당 줄만 본다.",
f"> 찾는 법: `grep -i 키워드 공유/조사지도/INDEX.md | head`","",
"## 묶음별 개수"]
for k,v in secs.items(): out.append(f"- {k}: {v}")
out+=["","## 최근 기록 20건"]
seen=set()
for d,l in dated:
    if l in seen: continue
    seen.add(l); out.append("- "+l)
    if len(seen)>=20: break
open(ROOT+"INDEX_경량.md","w",encoding="utf-8").write("\n".join(out)+"\n")
print("INDEX",os.path.getsize(ROOT+"INDEX.md"),"-> 경량",os.path.getsize(ROOT+"INDEX_경량.md"))
