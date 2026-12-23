#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-STUDY-CONTENT-4SLOT — 빈 해설 293제 4단 모범해설(초안) 생성기 (0토큰).

설계 원문 §2-1·2-2:
  - 같은 단원(unit_id) 우선 매칭
  - 부정형(아닌 것/틀린 것/옳지 않은) 문제는 정답 보기와 오답 보기를 분리 조회
  - 0토큰 자동 생성분은 auto_explain_status="draft" (active=false)
  - 4단 슬롯: ① 한 줄 결론 ② 쉬운 비유 ③ 오답 함정 정리 ④ 1줄 암기 공식

원본: data/study_question_bank.json (explain 빈 문항 293), data/study_jinri_concepts.json (402)
출력: data/study_explain_enrich.json  (sidecar, 문제은행 본체 무수정)

쓰는 법
  python3 study_explain_enrich.py --dry-run   통계만
  python3 study_explain_enrich.py --write     sidecar 저장
  python3 study_explain_enrich.py --selftest  단위시험

STUDY_EXPLAIN_ENRICH_V1=0 이면 아무것도 하지 않는다(즉시 OFF).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

DATA = Path.home() / ".hermes/services/runtime/dashboard/data"
BANK = DATA / "study_question_bank.json"
CONCEPTS = DATA / "study_jinri_concepts.json"
OUT = DATA / "study_explain_enrich.json"

# 과목 -> 개념사전 권(volume) 매핑 (실측 2026-12-21: concepts.category/volume)
SUBJECT_VOL = {"기계재료": 1, "기계공작법": 2, "기계설계": 6}

NEG_RE = re.compile(r"아닌\s*것|틀린\s*것|옳지\s*(?:않|못)\s*[은한]|거리가\s*먼|해당하지\s*않|아니다")
CIRCLED = "①②③④⑤⑥"
SRC_TAG_RE = re.compile(r"\[출처[:：][^\]]*\]")


def enabled() -> bool:
    return os.environ.get("STUDY_EXPLAIN_ENRICH_V1", "1") != "0"


def _clean(s: str) -> str:
    s = SRC_TAG_RE.sub("", str(s or ""))
    s = s.replace("**", "").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


def unit_id_of(q: dict) -> str:
    """문제의 (과목, 'N장') -> 개념사전 unit_id (예 v2-u1). 매핑 없으면 빈 문자열."""
    vol = SUBJECT_VOL.get(str(q.get("subject") or ""))
    m = re.match(r"^\s*(\d+)\s*장", str(q.get("unit") or ""))
    if not vol or not m:
        return ""
    return "v%d-u%d" % (vol, int(m.group(1)))


def choice_texts(q: dict) -> dict:
    """['① ...', '② ...'] -> {'①': '...', '②': '...'}"""
    out = {}
    for c in q.get("choices") or []:
        s = str(c or "").strip()
        if s and s[0] in CIRCLED:
            out[s[0]] = s[1:].strip()
    return out


def answer_mark(q: dict) -> str:
    a = str(q.get("answer") or "").strip()
    for ch in a:
        if ch in CIRCLED:
            return ch
    return ""


def _tokens(s: str) -> list:
    return [t for t in re.split(r"[^가-힣A-Za-z]+", str(s or "")) if len(t) >= 2]


def _core(q: str) -> str:
    """문제 지문에서 <보기> 이하와 '(…기출)' 꼬리를 떼어 매칭에만 쓴다."""
    s = str(q or "").split("<보기>")[0]
    s = re.sub(r"\([^)]*기출[^)]*\)", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _head(title: str) -> str:
    return re.split(r"[—\-–]", str(title or ""))[0].strip()


def _score(concept: dict, cq: str, target: str, allow_target_anchor: bool = True) -> tuple:
    """제목 머리·키워드가 지문(cq)에 직접 나오면 anchor. 정답 보기에만 나오면 낮은 가중.

    부정형 문제(옳지 않은 것)는 정답 보기가 '틀린 설명'이라 보기 글자로 anchor 를 잡지 않는다.
    """
    title = str(concept.get("title") or "")
    kws = [k for k in (concept.get("keywords") or []) if isinstance(k, str)]
    sc = 0
    anchor = False
    for k in kws:
        if len(k) >= 2 and re.search(r"[가-힣]", k) and k in cq:
            sc += 10
            anchor = True
        elif allow_target_anchor and len(k) >= 2 and re.search(r"[가-힣]", k) and target and k in target:
            sc += 8
            anchor = True
    h = _head(title)
    if len(h) >= 2 and h in cq:
        sc += 12
        anchor = True
    elif allow_target_anchor and len(h) >= 2 and target and h in target:
        sc += 8
        anchor = True
    for t in _tokens(title):
        if t in cq:
            sc += 3
        if target and t in target:
            sc += 1
    return sc, anchor


def pick_concept(q: dict, concepts: list, unit_id: str):
    """같은 unit_id 우선 → 같은 과목. anchor가 있고 2위와 점수 차이가 클 때만 채택.

    반환: (concept 또는 None, 상태문자열)
    """
    ct = choice_texts(q)
    ans = answer_mark(q)
    target = ct.get(ans, "")
    if not str(target).strip():
        return None, "no_answer"
    cq = _core(q.get("q") or "")
    cat = str(q.get("subject") or "")
    allow_ta = not bool(NEG_RE.search(str(q.get("q") or "")))

    upool = [c for c in concepts if unit_id and str(c.get("unit_id") or "") == unit_id]
    cpool = [c for c in concepts if str(c.get("category") or "") == cat]

    for pool, th, mg in ((upool, 10, 4), (cpool, 12, 8)):
        if not pool:
            continue
        scored = sorted(((_score(c, cq, target, allow_ta), c) for c in pool), key=lambda x: -x[0][0])
        top_sc, top_anchor = scored[0][0]
        if not top_anchor:
            continue
        margin = top_sc - scored[1][0][0] if len(scored) > 1 else 99
        if top_sc >= th and margin >= mg:
            return scored[0][1], "ok"
        if top_sc >= th:
            return None, "ambiguous"
    return None, "none"


def _section(raw: str, head: str) -> str:
    """본문에서 `head` 로 시작하는 절의 내용(다음 '###' 전까지)."""
    m = re.search(r"^#{2,4}\s*[^\n]*" + head + r"[^\n]*$", raw, re.M)
    if not m:
        return ""
    rest = raw[m.end():]
    nxt = re.search(r"^#{2,4}\s", rest, re.M)
    return rest[:nxt.start()] if nxt else rest


def _slot_bits(concept: dict) -> dict:
    """개념 body_md 에서 4단 슬롯 재료를 뽑는다.

    body_md 구조(실측 402건 전부 동일):
      '### 같은 단원 기본서 「…」' → 쉬운 요체 설명(비유로 쓰기 좋다)
      '출제 경향' → 이 단원에서 무엇을 보나(함정 정리로 쓰기 좋다)
      '암기 팁' → 따옴표 안의 한 줄(암기 공식으로 쓰기 좋다)
    """
    raw = str(concept.get("body_md") or "")
    out = {"summary": "", "memo": "", "trap": ""}

    def _flat(t):
        t = SRC_TAG_RE.sub("", str(t or ""))
        t = t.replace("**", " ").replace("\u00a0", " ")
        t = re.sub(r"^[\s·\-•*\d.]+", "", t, flags=re.M)
        return re.sub(r"\s+", " ", t).strip()

    def _paras(t):
        out2 = []
        for p in re.split(r"\n\s*\n", t):
            f = _flat(p)
            if len(f) >= 25:
                out2.append(f)
        return out2

    def _bullets(t):
        out2 = []
        for line in re.split(r"\n", str(t or "")):
            f = _flat(line)
            if len(f) >= 20:
                out2.append(f)
        return out2

    # ① 쉬운 비유: 기본서 절 첫 문단 → 본문 첫 긴 문단 → 첫 불릿
    base = _section(raw, "기본서")
    cands = _paras(base) if base else []
    if not cands:
        cands = _paras(raw.split("###")[0])
    if not cands:
        cands = _bullets(raw)
    if cands:
        out["summary"] = cands[0][:180]

    # ② 1줄 암기 공식: '암기 팁' 절 따옴표 → 그 절 첫 문장 → 본문에서 숫자·비교가 든 문장
    tip = _section(raw, "암기")
    if tip:
        q = re.search(r"[\"“”'']([^\"“”'']{8,})[\"“”'']", tip)
        t = _flat(q.group(1) if q else _paras(tip)[0] if _paras(tip) else tip)
        if len(t) >= 8:
            out["memo"] = t[:160]
    if not out["memo"]:
        for f in _bullets(raw) + _paras(raw):
            if re.search(r"\d", f) and 12 <= len(f) <= 160:
                out["memo"] = f
                break

    # ③ 오답 함정: '함정' 라벨 → '출제 경향' 첫 불릿 → 본문 두 번째 불릿
    m = re.search(r"\*{0,2}\s*함정\s*\*{0,2}\s*[—\-–:]\s*\*{0,2}\s*([^\n*]+)", raw)
    if m:
        out["trap"] = _flat(m.group(1))[:160]
    if not out["trap"]:
        trend = _section(raw, "출제")
        bl = _bullets(trend) if trend else []
        if bl:
            out["trap"] = bl[0][:160]
    if not out["trap"]:
        bl = _bullets(raw)
        if len(bl) >= 2:
            out["trap"] = bl[1][:160]
    return out


def build_four_slot(q: dict, concept: dict) -> dict:
    """4단 모범 해설 초안. 부정형은 정답/오답 보기를 분리해 쓴다."""
    ct = choice_texts(q)
    ans = answer_mark(q)
    ans_text = ct.get(ans, "")
    qtxt = _clean(q.get("q") or "")
    negative = bool(NEG_RE.search(qtxt))
    bits = _slot_bits(concept)
    title = str(concept.get("title") or "").strip()
    cid = str(concept.get("concept_id") or "")

    tshort = _head(title)[:40]
    if negative:
        concl = ("정답은 %s '%s' — 이 보기만 틀린(옳지 않은) 설명입니다. 주제는 '%s'입니다."
                 % (ans, ans_text[:70], tshort))
        trap = ("부정형 문제: 나머지 보기는 맞는 설명이고, %s 보기 문장만 틀린 내용입니다. "
                "'옳지 않은 것'을 고를 때는 틀린 문장을 고릅니다." % ans)
        memo = bits["memo"] or tshort
    else:
        concl = "정답은 %s '%s' — %s." % (ans, ans_text[:70], tshort)
        trap = bits["trap"] or "오답 보기는 같은 단원의 다른 이름·숫자를 섞은 함정입니다."
        memo = bits["memo"] or ("%s → %s" % (tshort[:20], ans_text[:24]))

    analogy = bits["summary"] or ("%s를 떠올리면 됩니다." % tshort)

    lines = [
        "[한 줄 결론] " + concl,
        "[쉬운 비유] " + analogy,
        "[오답 함정 정리] " + trap,
        "[1줄 암기 공식] " + memo,
    ]
    return {
        "status": "draft",
        "auto_explain_status": "draft",
        "active": False,
        "concept_id": cid,
        "unit_id": str(concept.get("unit_id") or ""),
        "negative": negative,
        "slots": {"conclusion": concl, "analogy": analogy, "trap": trap, "memo": memo},
        "text": "\n".join(lines),
        "source": "concepts:" + cid,
    }


def build(items: list, concepts: list, limit: int = 0) -> dict:
    out = {}
    stats = {"total_empty": 0, "filled": 0, "skipped_no_concept": 0,
             "skipped_ambiguous": 0, "skipped_no_answer": 0, "negative": 0, "by_subject": {}}
    for q in items:
        if str(q.get("explain") or "").strip():
            continue
        stats["total_empty"] += 1
        if limit and stats["filled"] >= limit:
            continue
        uid = unit_id_of(q)
        concept, why = pick_concept(q, concepts, uid)
        if concept is None:
            if why == "ambiguous":
                stats["skipped_ambiguous"] += 1
            elif why == "no_answer":
                stats["skipped_no_answer"] = stats.get("skipped_no_answer", 0) + 1
            else:
                stats["skipped_no_concept"] += 1
            continue
        rec = build_four_slot(q, concept)
        rec["id"] = str(q.get("id") or "")
        rec["score"] = _score(concept, _core(q.get("q") or ""), choice_texts(q).get(answer_mark(q), ""), not rec["negative"])[0]
        out[rec["id"]] = rec
        stats["filled"] += 1
        if rec["negative"]:
            stats["negative"] += 1
        subj = str(q.get("subject") or "")
        stats["by_subject"][subj] = stats["by_subject"].get(subj, 0) + 1
    return {"schema": "study_explain_enrich/v1", "ticket": "261221-STUDY-CONTENT-4SLOT",
            "stats": stats, "items": out}


def _atomic_write(path: Path, obj: dict) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".study_explain_enrich.", dir=str(path.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def selftest() -> int:
    """합성 시험: 동음이의어 가드 · 부정형 분리 · 4단 슬롯."""
    concepts = [
        {"concept_id": "c1", "title": "피치 — 나사산 사이 거리", "unit_id": "v6-u1",
         "category": "기계설계", "keywords": ["피치"],
         "body_md": "**- **암기** — 피치 = 나사산 사이 거리**\n- **함정** — 원주피치와 헷갈린다\n### 나사 단원"},
        {"concept_id": "c2", "title": "원주피치 — 기어 잇수 분의 원주", "unit_id": "v6-u3",
         "category": "기계설계", "keywords": ["피치"],
         "body_md": "**- **암기** — 원주피치 = πd/z**\n### 기어 단원"},
    ]
    q = {"id": "t1", "subject": "기계설계", "unit": "1장", "q": "볼트·너트에서 인접한 나사산 사이의 축방향 거리는?",
         "choices": ["① 피치", "② 리드", "③ 골", "④ 지름"], "answer": "①", "explain": ""}
    r = build([q], concepts)
    assert r["stats"]["filled"] == 1, r["stats"]
    it = r["items"]["t1"]
    assert it["concept_id"] == "c1" and it["status"] == "draft" and it["active"] is False
    assert it["slots"]["conclusion"].startswith("정답은 ① '피치")
    assert "[1줄 암기 공식]" in it["text"] and "[쉬운 비유]" in it["text"]

    # 부정형: 정답 보기/오답 보기 분리 문구
    q2 = {"id": "t2", "subject": "기계설계", "unit": "1장", "q": "다음 중 피치에 대한 설명으로 옳지 않은 것은?",
          "choices": ["① 피치", "② 리드", "③ 골", "④ 지름"], "answer": "②", "explain": ""}
    r2 = build([q2], concepts)
    it2 = r2["items"]["t2"]
    assert it2["negative"] is True and "옳지 않은" in it2["slots"]["conclusion"]

    # 같은 단원에 근접 후보가 둘(점수 차 < 4) → 채우지 않음(동음이의어 가드)
    concepts3 = concepts + [
        {"concept_id": "c3", "title": "피치 — 나사산 사이 거리(다른 설명)", "unit_id": "v6-u1",
         "category": "기계설계", "keywords": ["피치"],
         "body_md": "**- **암기** — 피치**\n### 나사 단원"},
    ]
    q3 = {"id": "t3", "subject": "기계설계", "unit": "1장", "q": "피치 문제",
          "choices": ["① 피치", "② 리드"], "answer": "①", "explain": ""}
    r3 = build([q3], concepts3)
    assert r3["stats"]["filled"] == 0 and r3["stats"]["skipped_ambiguous"] == 1, r3["stats"]
    print("SELFTEST PASS")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    if not enabled():
        print("STUDY_EXPLAIN_ENRICH_V1=0 disabled")
        return 0
    bank = json.loads(BANK.read_text(encoding="utf-8"))
    items = bank.get("items") or []
    concepts = (json.loads(CONCEPTS.read_text(encoding="utf-8")).get("concepts") or [])
    res = build(items, concepts, limit=a.limit)
    print(json.dumps(res["stats"], ensure_ascii=False))
    if a.write:
        _atomic_write(OUT, res)
        print("wrote", OUT, len(res["items"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
