#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""skill_index.json에서 관련 스킬을 찾는 검색 헬퍼.

전체 스킬 본문을 프롬프트에 싣지 않고, 이 스크립트로 2~5개만 골라
skill_view / 파일 읽기로 펼치는 용도다.

사용 예:
  find_skill.py "스캔 PDF OCR"
  find_skill.py "라오어 VR"
  find_skill.py "피클 협업" --limit 3
  find_skill.py --domain invest --status active
  find_skill.py --show investment/kobong-trading-method
  find_skill.py --stats
  find_skill.py "차트" --json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys

HOME = os.path.expanduser("~")
CANDIDATES = [
    os.environ.get("HERMES_SKILL_INDEX", ""),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "skill_index.json"),
    os.path.join(HOME, ".hermes", "skill_index.json"),
    os.path.join(HOME, ".hermes", "skills", "skill_index.json"),
]

SYN = {
    "스캔": ["ocr", "scan", "스캔", "이미지pdf", "텍스트추출", "tesseract"],
    "ocr": ["ocr", "스캔", "scan", "tesseract", "ocrmypdf", "텍스트추출"],
    "pdf": ["pdf", "문서", "교재", "ocr", "스캔"],
    "라오어": ["라오어", "무한매수", "무한매수법", "vr", "vr5", "리밸런싱", "rebalancing", "tqqq", "soxl"],
    "vr": ["vr", "vr5", "라오어", "무한매수", "리밸런싱", "rebalancing"],
    "무한매수": ["무한매수", "무한매수법", "라오어", "vr", "vr5", "리밸런싱"],
    "피클": ["피클", "pickle", "협업", "키링", "keyring", "이벤트", "events", "브리지", "bridge"],
    "협업": ["협업", "피클", "키링", "keyring", "이벤트", "events", "작업일지", "공유"],
    "키링": ["키링", "keyring", "피클", "협업", "이벤트"],
    "투자": ["투자", "주식", "매매", "차트", "시세", "브리핑"],
    "차트": ["차트", "chart", "기술적분석", "타점", "캔들"],
    "매매": ["매매", "매수", "매도", "타점", "전략", "trading"],
    "교재": ["교재", "텍스트북", "textbook", "학습", "요점", "해설"],
    "공부": ["학습", "공부", "교재", "문제", "기출", "ncs"],
    "공부자료": ["학습", "자료", "nas", "정리", "교재"],
    "정리": ["정리", "organizer", "분류", "폴더", "정규화"],
    "백업": ["백업", "backup", "복구", "restore", "스냅샷"],
    "장애": ["장애", "복구", "recovery", "재시작", "게이트웨이", "오류"],
    "게이트웨이": ["gateway", "게이트웨이", "재시작", "프록시", "provider"],
    "텔레그램": ["telegram", "텔레그램", "봇", "bot", "채널", "409"],
    "대시보드": ["dashboard", "대시보드", "웹", "ui"],
    "유튜브": ["youtube", "유튜브", "영상", "교재", "자막"],
    "지식": ["knowledge", "지식", "5435", "개념", "그래프"],
    "nas": ["nas", "시놀로지", "폴더", "마운트", "저장"],
    "시험": ["시험", "공부", "교재", "기출", "ncs", "면접", "법령"],
}


def load_index() -> dict:
    for p in CANDIDATES:
        if p and os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                idx = json.load(f)
            idx["_file"] = p
            return idx
    sys.exit("skill_index.json을 찾지 못했습니다. build_skill_index.py를 먼저 실행하세요.")


def toks(text: str) -> list:
    return [t.lower().strip("._+-") for t in
            re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]*|[가-힣]{2,}", text or "")
            if len(t.strip()) >= 2]


def expand(query: str) -> list:
    base = toks(query)
    out = list(base)
    low = query.lower()
    for k, words in SYN.items():
        if k in low:
            out.extend(words)
    # 한글 조사 붙은 형태 대비: 질의 토큰이 사전 키로 시작하면 확장
    for t in base:
        for k, words in SYN.items():
            if t.startswith(k) and k != t:
                out.extend(words)
    seen, uniq = set(), []
    for t in out:
        if t and t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq


def score(item: dict, q_tokens: list, low_query: str) -> float:
    name = (item.get("name", "") + " " + item.get("id", "")).lower()
    desc = (item.get("desc", "") + " " + item.get("title", "")).lower()
    kw = [k.lower() for k in item.get("keywords", [])]
    trg = " ".join(item.get("triggers", [])).lower()
    path = item.get("path", "").lower()
    s = 0.0
    for t in q_tokens:
        if t in name:
            s += 8
        if any(t == k or t in k for k in kw):
            s += 4
        if t in trg:
            s += 4
        if t in desc:
            s += 3
        if t in path:
            s += 1
    if low_query and low_query in (name + " " + desc):
        s += 6
    # 사용 이력은 순위를 살짝만 흔든다
    s += min(3.0, math.log1p(item.get("use_count", 0)))
    if item.get("status") == "active":
        s += 1.5
    return s


def cmd_search(idx, query, args):
    q_tokens = expand(query)
    low_query = " ".join(toks(query))
    pool = []
    for s in idx.get("skills", []):
        st = s.get("status", "")
        if args.status == "active" and st != "active":
            continue
        if args.status == "archived" and not st.startswith("archive"):
            continue
        if args.domain and s.get("domain") != args.domain:
            continue
        sc = score(s, q_tokens, low_query)
        if sc > 0:
            pool.append((sc, "skill", s))
    for r in idx.get("resources", []):
        if args.domain and r.get("domain") != args.domain:
            continue
        sc = score(r, q_tokens, low_query) + 2
        if sc > 0:
            pool.append((sc, "resource", r))
    pool.sort(key=lambda x: -x[0])
    hits = pool[:args.limit]

    if args.json:
        print(json.dumps([{"score": round(sc, 1), "kind": kind, **{k: v for k, v in it.items()}}
                          for sc, kind, it in hits], ensure_ascii=False, indent=1))
        return

    if not hits:
        print(f"'{query}' 에 맞는 스킬·자산이 없습니다. (도메인: {args.domain or '전체'})")
        print("→ find_skill.py --stats 로 도메인 목록을 보거나, --domain <도메인> 으로 훑어보세요.")
        return

    print(f"'{query}' 검색 결과 {len(hits)}건 (인덱스: {idx.get('_file')}, 생성 {idx.get('generated_at')})")
    for i, (sc, kind, it) in enumerate(hits, 1):
        if kind == "skill":
            st = it.get("status", "")
            label = {"active": "활성", "archive_in_tree": "트리내아카이브"}.get(st, "아카이브")
            print(f"\n[{i}] {it['id']}  ({label}, 사용 {it.get('use_count', 0)}회)  score={sc:.0f}")
            print(f"    {it.get('desc', '')[:160]}")
            print(f"    path: {it.get('path')}")
            if st == "active":
                print(f"    load: skill_view('{it['name']}')  |  cat {it['path']}")
            else:
                src_dir = it.get("path", "").rsplit("/SKILL.md", 1)[0]
                rel = it["id"]
                for pre in (".archive/", "_prev_archive/", "_prev_trash/skills/archive/"):
                    if rel.startswith(pre):
                        rel = rel[len(pre):]
                print(f"    원문(읽기 전용 참고 가능): {src_dir}")
                print(f"    되살리기(1개만): mv '{src_dir}' ~/.hermes/skills/{rel}/")
        else:
            print(f"\n[{i}] [자산] {it.get('title', it.get('name'))}  score={sc:.0f}")
            print(f"    path: {it.get('path')}  ({it.get('type')})")
    # 스킬이 안 잡히고 자산만 잡혔으면, 그 도메인의 활성 스킬을 대신 보여준다
    if not any(k == "skill" for _, k, _ in hits):
        doms = {it.get("domain") for _, k, it in hits if k == "resource"} - {None, ""}
        idx_skills = idx.get("skills", [])
        for d in doms:
            cand = sorted([s for s in idx_skills
                           if s.get("domain") == d and s.get("status") == "active"],
                          key=lambda s: -s.get("use_count", 0))[:3]
            if cand:
                print(f"\n'{query}'에 맞는 스킬은 없고 자산만 있습니다. 같은 도메인({d}) 활성 스킬:")
                for s in cand:
                    print(f"  - {s['id']} (사용 {s.get('use_count', 0)}회) — {s.get('desc', '')[:90]}")

    print("\n다음 단계: 위 1~2개의 SKILL.md만 읽고(전부 싣지 말 것), 그 안의 스크립트·절차대로 실행한 뒤 결과를 검증하세요.")


def cmd_show(idx, ident):
    for s in idx.get("skills", []):
        if s["id"] == ident or s["name"] == ident:
            print(json.dumps(s, ensure_ascii=False, indent=1))
            return
    for r in idx.get("resources", []):
        if r.get("name") == ident:
            print(json.dumps(r, ensure_ascii=False, indent=1))
            return
    sys.exit(f"'{ident}' 를 인덱스에서 찾지 못했습니다.")


def cmd_stats(idx):
    c = idx.get("counts", {})
    print(f"index: {idx.get('_file')}  generated {idx.get('generated_at')}")
    print(f"total={c.get('total')} active={c.get('active')} archive_in_tree={c.get('archive_in_tree')} "
          f"archived={c.get('archived')} resources={c.get('resources')}")
    print("\n도메인: 활성/아카이브")
    for d, n in sorted(c.get("by_domain", {}).items(), key=lambda kv: -(kv[1]["active"] + kv[1]["archived"])):
        print(f"  {d:10s} {n['active']:3d} / {n['archived']:3d}")
    print("\n활성 스킬 상위 사용:")
    act = sorted([s for s in idx.get("skills", []) if s.get("status") == "active"],
                 key=lambda s: -s.get("use_count", 0))[:10]
    for s in act:
        print(f"  {s['id']:60s} {s.get('use_count', 0):4d}회")


def cmd_domain(idx, dom, args):
    rows = [s for s in idx.get("skills", [])
            if (not dom or s.get("domain") == dom)
            and (args.status == "all" or
                 (args.status == "active" and s.get("status") == "active") or
                 (args.status == "archived" and s.get("status", "").startswith("archive")))]
    for s in sorted(rows, key=lambda s: -s.get("use_count", 0)):
        print(f"{s['id']:58s} {s['status'][:12]:12s} {s.get('use_count', 0):4d}  {s.get('desc', '')[:70]}")
    for r in idx.get("resources", []):
        if not dom or r.get("domain") == dom:
            print(f"[자산] {r.get('title')} → {r.get('path')}")


def main():
    ap = argparse.ArgumentParser(description="헤르메스 스킬 검색(find_skill)")
    ap.add_argument("query", nargs="?", default="")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--domain", default="")
    ap.add_argument("--status", default="all", choices=["all", "active", "archived"])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--show", default="")
    ap.add_argument("--stats", action="store_true")
    ap.add_argument("--list", dest="domains", action="store_true")
    a = ap.parse_args()
    idx = load_index()
    if a.stats:
        return cmd_stats(idx)
    if a.show:
        return cmd_show(idx, a.show)
    if a.domains:
        return cmd_domain(idx, a.domain, a)
    if not a.query:
        return cmd_stats(idx)
    cmd_search(idx, a.query, a)


if __name__ == "__main__":
    main()
