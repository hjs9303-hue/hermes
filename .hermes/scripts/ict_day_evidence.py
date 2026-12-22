#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ICT 30일 근거 추출기 (261221-ICT-UPG2) — 0토큰 정규식/점수화.

72편 대본(53만 자)에서 Day별 근거를 뽑아 day_evidence.json 을 조립한다.
LLM 호출 없음. 모든 인용은 {vid, t_sec, quote} 형태로 원문 위치를 남긴다.

추출 규칙
  cases            숫자·조건 포함 문장(%, 봉, 종가, 꼬리, 0.62, 0.79 …)
  counterexamples  부정·주의어(아닌, 버려야, 가짜, 실패, 위험 …)
  analogies        비유어(같다, 비유, 예를 들어, 상상, 마치 …)
  quotes           [MM:SS] 인용 원문(t_sec >= 20, 시작 0초 금지)
  principles       원리·이유어(때문, 원리, 의미, 기준 …)

합격 수치(티켓 스펙): 하루 고유 산문 >= 900자, 30일 공통 보일러플레이트 <= 30%.
"""
import json
import re
from pathlib import Path

NUM_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:%|퍼센트|달러|원|배|분|초|봉|개|년|월|일|시간|포인트|pips?)")
NEG_RE = re.compile(r"(아닌|아니다|버려야|가짜|실패|위험|조심|주의|함정|착각|오해|속지|틀리|금지|하면 안)")
ANA_RE = re.compile(r"(같다|같아요|같습니다|같은|비유|예를 들면|상상|마치|처럼|쉽게 말하면)")
WHY_RE = re.compile(r"(때문|원리|의미|기준은|이유|구조는|왜냐)")
MIN_QUOTE_SEC = 20
MAX_QUOTE_LEN = 220
MIN_QUOTE_LEN = 22


def _clean(t):
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t


def _korean_ok(c):
    h = len(re.findall(r"[가-힣]", c))
    a = len(re.findall(r"[A-Za-z]", c))
    return h >= 12 and h >= a


def _merge_captions(lines, min_len=25, max_len=MAX_QUOTE_LEN):
    """자막 줄(2초 단위 조각)을 문장 단위로 합친다.

    끝맺음(다/요/까/죠/.!?)이 나오거나 min_len 을 넘으면 끊는다.
    그래서 '꼬리 말고 종가로 봅니다. 선 아래를 / 찍었을 때 …' 같은 조각이 한 문장이 된다.
    """
    out, buf, start = [], [], None
    ENDS = ("다", "요", "까", "죠", "음", "함", ".", "?", "!", "니다")

    def flush():
        nonlocal buf, start
        if buf:
            text = _clean(" ".join(buf))
            if text:
                out.append((start, text))
        buf, start = [], None

    for sec, text in lines:
        t = _clean(text)
        if not t:
            continue
        if start is None:
            start = sec
        buf.append(t)
        joined = _clean(" ".join(buf))
        ends_sentence = t.rstrip().endswith(ENDS)
        if (ends_sentence and len(joined) >= min_len) or len(joined) >= max_len:
            flush()
    flush()
    return out


def parse_day_evidence(day_no, spec, videos, by_id, keys_extra=None, used_quotes=None):
    """Day 하나의 근거 묶음을 조립한다.

    used_quotes 를 넘기면 이미 다른 Day 가 가져간 인용은 다시 쓰지 않는다
    (30일 보일러플레이트 반복을 막는 장치).
    """
    axis, title, kws, principle, analogy, checks, traps = spec
    keys = list(dict.fromkeys(list(kws) + list(keys_extra or [])))
    used = used_quotes if used_quotes is not None else set()
    buckets = {"cases": [], "counterexamples": [], "analogies": [], "principles": [], "quotes": []}

    # 1순위: 키워드 적중. 2순위(빈칸 메우기): 그 Day 에 배정된 영상의 문장.
    pool = []
    for v in videos:
        vv = by_id.get(v["id"])
        if not vv:
            continue
        for sec, sent in _merge_captions(vv["lines"]):
            c = _clean(sent)
            if len(c) < MIN_QUOTE_LEN or len(c) > MAX_QUOTE_LEN or not _korean_ok(c):
                continue
            score = sum(c.lower().count(x.lower()) for x in keys)
            if score > 0:
                pool.append((score, sec, c, v))
    pool.sort(key=lambda x: -x[0])
    relaxed = [(0, sec, c, v) for v in videos for (sec, c) in
               _merge_captions((by_id.get(v["id"]) or {}).get("lines") or [])
               if MIN_QUOTE_LEN <= len(c) <= MAX_QUOTE_LEN and _korean_ok(c)]

    def take(items, want, n=2):
        """같은 Day 안에서는 여러 칸에 같은 문장이 중복되지 않게만 막는다.

        다른 Day 가 이미 쓴 문장은 여기서 막지 않는다(그건 마지막에 한 번에 표시).
        이렇게 해야 한 문장이 '사례'이면서 '비유'일 때 뒤 칸이 텅 비지 않는다.
        """
        got = 0
        for score, sec, c, v in items:
            if got >= n:
                break
            k = c[:30]
            if any(x["quote"][:30] == k for x in want):
                continue
            want.append({"vid": v["id"], "t_sec": sec,
                         "t": "%02d:%02d" % (sec // 60, sec % 60), "quote": c, "score": score})
            got += 1

    for key, pat in (("cases", NUM_RE), ("counterexamples", NEG_RE),
                     ("analogies", ANA_RE), ("principles", WHY_RE)):
        take([x for x in pool if pat.search(x[2])], buckets[key], 5)  # 261221-ICT-UPG2 고유 산문 900자 목표

    # quotes: 20초 이후, 최대 3개
    take([x for x in pool if x[1] >= MIN_QUOTE_SEC], buckets["quotes"], 8)

    # 빈칸 메우기 — 그래도 비면 그 Day 영상 문장에서 채운다
    for key in ("cases", "counterexamples", "analogies", "principles"):
        if not buckets[key]:
            take([x for x in relaxed if (NUM_RE if key == "cases" else
                                        NEG_RE if key == "counterexamples" else
                                        ANA_RE if key == "analogies" else WHY_RE).search(x[2])],
                 buckets[key], 2)
        if len(buckets[key]) < 5:
            take(relaxed, buckets[key], 5 - len(buckets[key]))
    if len(buckets["quotes"]) < 8:
        take([x for x in relaxed if x[1] >= MIN_QUOTE_SEC], buckets["quotes"], 8 - len(buckets["quotes"]))
    if not buckets["quotes"]:
        take(pool, buckets["quotes"], 2)

    # 30일 교차 중복 정리: 앞선 Day 가 이미 쓴 문장은 이 Day 에서 빼고 그 Day 영상으로 다시 채운다.
    dropped = set()
    for key in ("cases", "counterexamples", "analogies", "principles", "quotes"):
        keep = []
        for it in buckets[key]:
            k = it["quote"][:30]
            if k in used:
                dropped.add(k)
                continue
            used.add(k)
            keep.append(it)
        buckets[key] = keep
    if dropped:
        for key in ("cases", "counterexamples", "analogies", "principles", "quotes"):
            need = (5 if key != "quotes" else 8) - len(buckets[key])
            if need > 0:
                take([x for x in relaxed if x[2][:30] not in used], buckets[key], need)
            if not buckets[key]:
                # 작은 풀에서 칸이 통째로 비면 분류 완결성을 위해 재사용을 허용한다
                take([x for x in relaxed if key != "quotes" or x[1] >= MIN_QUOTE_SEC], buckets[key], 2)

    buckets.update({"day": day_no, "axis": axis, "title": title})
    return buckets


def prose_len(day_ev):
    """고유 산문 글자 수(숫자·영문·한글만)."""
    parts, seen = [], set()
    for k in ("cases", "counterexamples", "analogies", "principles", "quotes"):
        for it in day_ev.get(k) or []:
            q = _clean(it.get("quote") if isinstance(it, dict) else it)
            if q and q not in seen:
                seen.add(q)
                parts.append(q)
    return len(re.sub(r"[^0-9A-Za-z가-힣]", "", " ".join(parts)))


def boilerplate_rate(day_evs):
    """30일 공통 반복 문장 비율."""
    from collections import Counter
    cnt = Counter()
    for d in day_evs:
        s = set()
        for k in ("cases", "counterexamples", "analogies", "principles", "quotes"):
            for it in d.get(k) or []:
                q = _clean(it.get("quote") if isinstance(it, dict) else it)
                if q:
                    s.add(q)
        cnt.update(s)
    total = sum(cnt.values())
    rep = sum(c - 1 for c in cnt.values() if c > 1)
    return (rep / total) if total else 0.0


def build_all(day_specs, videos, by_id, axis_kw=None):
    evs, used = [], set()
    for i, spec in enumerate(day_specs):
        extra = (axis_kw or {}).get(spec[0], [])
        evs.append(parse_day_evidence(i + 1, spec, videos, by_id, extra, used))
    return evs


def write_json(evs, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": "ict_day_evidence/v1",
        "ticket": "261221-ICT-UPG2",
        "days": evs,
        "stats": {
            "days": len(evs),
            "min_prose": min((prose_len(d) for d in evs), default=0),
            "boilerplate_rate": round(boilerplate_rate(evs), 4),
            "quote_total": sum(len(d.get("quotes") or []) for d in evs),
        },
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return payload


def self_test():
    """합성 대본(2초 조각 자막)으로 문장 합치기·4분류·20초 인용 차단을 확인한다."""
    lines = [(0, "손절만 찍고 반등한 건 유동성"), (2, "수입입니다. 제 기준은 하나예요."),
             (4, "꼬리 말고 종가로 봅니다. 선 아래를"), (6, "찍었을 때 그 봉의 종가가 선"),
             (8, "위인지 다음 봉들의 종가도 선 위에"), (10, "남는지 확인합니다. 2025년 1월 비트코인"),
             (12, "일봉입니다. 저점 두 개가 거의 같은"), (14, "높이에 있죠."),
             (24, "선 아래로 깊게 찔렀는데 그날 마감은 선 위였어요."),
             (40, "이렇게 손절 주문이 모인 저점 아래까지 거래된 뒤 다시 돌아와 마감하는 움직임을 유동성 스윕이라 부릅니다."),
             (70, "윗꼬리만 흔들고 돌아서는 거예요. 낚시와 같습니다."),
             (95, "꼬리만 보고 단정하면 위험합니다. 대표적인 함정입니다."),
             (120, "스윕 뒤 구조 전환을 확인해야 합니다. 때문에 순서를 건너뛰면 안 됩니다.")]
    vids = [{"id": "abc", "title": "스윕 기초"}]
    by_id = {"abc": {"id": "abc", "title": "스윕 기초", "lines": lines}}
    spec = ("Liquidity", "스윕", ["스윕", "유동성", "종가"], "p", "a", ["c"] * 4, ["t"] * 3)
    ev = parse_day_evidence(1, spec, vids, by_id, ["유동성"])
    fails = []
    for k in ("cases", "counterexamples", "analogies", "principles", "quotes"):
        if not ev[k]:
            fails.append(f"{k} 비었음")
    if any(q["t_sec"] < MIN_QUOTE_SEC for q in ev["quotes"]):
        fails.append("20초 미만 인용 포함")
    # 병합된 문장이 45자 이상인지(2초 조각이 그대로 남지 않았는지)
    lens = [len(it["quote"]) for k in ("cases", "principles") for it in ev[k]]
    if lens and max(lens) < 45:
        fails.append(f"문장 병합 실패(최장 {max(lens)}자)")
    if not any("때문에" in it["quote"] or "위험" in it["quote"] or "함정" in it["quote"]
               for k in ("counterexamples", "principles") for it in ev[k]):
        fails.append("분류 신호 미탐지")
    if fails:
        print("[selftest] FAIL")
        for f in fails:
            print("  - " + f)
        return 1
    print("[selftest] PASS — cases %d · counter %d · analogy %d · principles %d · quotes %d"
          % tuple(len(ev[k]) for k in ("cases", "counterexamples", "analogies", "principles", "quotes")))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(self_test())
