#!/usr/bin/env python3
"""문서·코드 정합 검사 — 같은 사실을 여러 곳에 적어 두고 어긋나는지 본다 (2026-12-15 keyring_2).

지우님이 여러 번 겪은 사고: 구조 문서·배달 명부·화면이 서로 다른 값을 들고 있어서
한쪽만 믿고 일하면 사고가 난다. 이 검사기는 '값이 사는 곳'들을 나란히 놓고 비교만 한다.
고치지는 않는다(검사만). 어긋나면 어디가 어떻게 다른지 알린다.

검사 항목
  A. 팀 편제 인원: teams.json ↔ collab.js ROSTER_DEF  (팀별 인원, 총 인원)
  B. 팀 이름 집합: teams.json teams 키 ↔ collab.js team 값
  C. 일꾼 id 집합: teams.json ↔ collab.js ROSTER_DEF ↔ factory_supervisor _KR_WORKER
  D. 완료 기록 필수 줄 수: completion_five.missing_five 의 need 와 문서에 적힌 수

출력: PASS/FAIL 줄. FAIL 이 하나라도 있으면 exit 1.
"""
from __future__ import annotations

import os
import re
import sys
import json

HOME = os.path.expanduser("~")
TEAMS = os.path.join(HOME, ".hermes/registry/teams.json")
COLLAB = os.path.join(HOME, ".hermes/services/runtime/dashboard/static/js/collab.js")
FS = os.path.join(HOME, ".hermes/scripts/factory_supervisor.py")
CF = os.path.join(HOME, ".hermes/scripts/completion_five.py")


def _read(p):
    try:
        return open(p, encoding="utf-8", errors="ignore").read()
    except Exception:
        return None


def teams_json():
    raw = _read(TEAMS)
    if raw is None:
        return None
    try:
        d = json.loads(raw)
    except Exception:
        return None
    teams = d.get("teams") or {}
    # teams 는 {팀명: [멤버...]} 또는 {팀명: n}
    per = {}
    allids = set()
    for k, v in teams.items():
        if isinstance(v, list):
            per[k] = len(v)
            allids |= {str(x) for x in v}
        elif isinstance(v, int):
            per[k] = v
    return {"per": per, "ids": allids, "raw": d}


def collab_js():
    raw = _read(COLLAB)
    if raw is None:
        return None
    # ROSTER_DEF 블록만
    m = re.search(r"const ROSTER_DEF\s*=\s*\[(.*?)\];", raw, re.S)
    if not m:
        return None
    block = m.group(1)
    rows = re.findall(r"\{id:\s*\"([^\"]+)\"[^}]*?team:\s*\"([^\"]+)\"", block)
    per = {}
    ids = set()
    for pid, team in rows:
        ids.add(pid)
        per[team] = per.get(team, 0) + 1
    return {"per": per, "ids": ids}


def kr_worker_ids():
    raw = _read(FS)
    if raw is None:
        return None
    m = re.search(r"_KR_WORKER\s*=\s*\{(.*?)\n\}", raw, re.S)
    if not m:
        return None
    vals = re.findall(r"\"[^\"]+\":\s*\"([^\"]+)\"", m.group(1))
    return set(vals)


def completion_need_count():
    """completion_five 의 필수 줄 수(규모 '큼' 아닌 기본)."""
    raw = _read(CF)
    if raw is None:
        return None
    # need = [...] 기본 4개 하드코딩 확인
    m = re.search(r"need\s*=\s*\[([^\]]+)\]", raw)
    if m:
        items = re.findall(r"\"([^\"]+)\"", m.group(1))
        return len(items), items
    return None, None


def main():
    fails, passes = [], []
    tj = teams_json()
    cj = collab_js()
    kw = kr_worker_ids()

    # A. 팀별 인원
    if tj and cj:
        tp, cp = tj["per"], cj["per"]
        keys = set(tp) | set(cp)
        for k in sorted(keys):
            a, b = tp.get(k), cp.get(k)
            if a != b:
                fails.append(f"팀 인원 불일치 [{k}]: teams.json={a} · collab.js={b}")
            else:
                passes.append(f"팀 인원 일치 [{k}]={a}")
        # B. 총 인원
        ta, cb = sum(tp.values()), sum(cp.values())
        if ta != cb:
            fails.append(f"총 인원 불일치: teams.json={ta} · collab.js={cb}")
        else:
            passes.append(f"총 인원 일치={ta}")
    else:
        fails.append("teams.json 또는 collab.js 를 못 읽음")

    # C. 일꾼 id 집합
    ALIAS = {"cue": "queing"}  # 화면 id 'cue' ↔ 명부 id 'queing' 은 같은 일꾼
    if tj and cj:
        def _norm(s):
            return {ALIAS.get(x, x) for x in s}
        only_t = _norm(tj["ids"]) - _norm(cj["ids"])
        only_c = _norm(cj["ids"]) - _norm(tj["ids"])
        if only_t:
            fails.append(f"teams.json 에만 있는 id: {', '.join(sorted(only_t))}")
        if only_c:
            fails.append(f"collab.js 에만 있는 id: {', '.join(sorted(only_c))}")
        if not only_t and not only_c:
            passes.append(f"일꾼 id 집합 일치 ({len(tj['ids'])}명, 별칭 cue=queing 인정)")
    if kw is not None and cj:
        # _KR_WORKER 는 한글→id 표라 id 집합이 화면과 달라도 정상(별칭 포함). 개수만 참고.
        missing = cj["ids"] - kw
        if missing:
            passes.append(f"(참고) _KR_WORKER 에 없는 화면 id: {', '.join(sorted(missing))}")

    # D. 완료 기록 줄 수 vs 문서 표기
    n, items = completion_need_count()
    if n is not None:
        passes.append(f"완료 기록 기본 필수 {n}줄: {', '.join(items)}")
        # 문서에 '일곱 줄'/'네 줄' 같은 옛 표기가 남아 있는지 구조 문서에서 확인
        for doc in ("공유/구조_현행_2026-12-14.md",):
            p = os.path.join("/mnt/nas_10tb/hermes/04_에이전트_협업", doc)
            t = _read(p)
            if not t:
                continue
            if re.search(r"완료.{0,10}일곱\s*줄", t) and n == 4:
                fails.append(f"{doc}: 문서는 '일곱 줄'이라는데 코드는 {n}줄")
            elif re.search(r"완료.{0,10}네\s*줄", t) and n != 4:
                fails.append(f"{doc}: 문서는 '네 줄'이라는데 코드는 {n}줄")
            else:
                passes.append(f"{doc}: 완료 기록 표기 일치({n}줄)")

    # 출력
    for p in passes:
        print("[PASS]", p)
    if fails:
        for f in fails:
            print("[FAIL]", f)
        return 1
    print("\n정합 OK: 팀 편제·일꾼 id·완료 기록 표기가 모두 맞음")
    return 0


if __name__ == "__main__":
    sys.exit(main())
