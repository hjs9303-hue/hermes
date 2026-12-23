#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ICT 30일 교재 품질 게이트 (261221-ICT-PLAN30-V2).

검사 항목:
  1. JSON 이 존재하고 schema ict_30day_plan/v2, 30일치.
  2. 하루하루 고유 산문 >= 900자 (반복 문장 제거 후).
  3. 정답 누출 <= 10% (정답 보기 글이 질문문에 그대로 들어간 문항 비율).
  4. study.html 안에 ICT 키워드 0건 (/invest 전용 격리).
  5. 6슬롯 근거 카드(evidence_slot)가 30일 모두에 있고 슬롯 4개 이상 채워짐.
  6. 퀴즈 4지선다 · 보기 중복 없음 · answer 범위 정상.

ICT_QUALITY_V1=0 이면 검사를 멈추고 rc 0 (기존 JSON 보존).
"""
import json
import os
import re
import sys
from pathlib import Path

DASH = Path.home() / ".hermes" / "services" / "runtime" / "dashboard"
JSON_DASH = DASH / "data" / "ict_30day_plan.json"
JSON_ALT = Path.home() / ".hermes" / "data" / "invest_overlay" / "ict" / "ict_30day_plan.json"
STUDY_HTML = DASH / "study.html"
SLOTS = ("원리", "비유", "판별조건", "함정", "영상인용", "수치사례")
MIN_PROSE = 900
MAX_LEAK = 0.10


def _prose_of(day):
    """하루 치 산문을 모아 반복 문장을 뺀 고유 글자 수를 센다."""
    parts = []
    for k in ("principle", "analogy", "summary", "why"):
        v = day.get(k)
        if isinstance(v, str):
            parts.append(v)
    for k in ("checklist", "traps"):
        for x in day.get(k) or []:
            if isinstance(x, str):
                parts.append(x)
    for x in day.get("drills") or []:
        if isinstance(x, dict) and isinstance(x.get("prompt"), str):
            parts.append(x["prompt"])
    for q in day.get("quiz") or []:
        if isinstance(q, dict):
            parts.append(str(q.get("q") or ""))
            parts.append(str(q.get("explain") or ""))
    ev = day.get("evidence_slot") or {}
    for s in SLOTS:
        for x in ev.get(s) or []:
            if isinstance(x, str):
                parts.append(x)
    for sec in (day.get("sections") or {}).values():
        if isinstance(sec, str):
            parts.append(sec)
    seen, out = set(), []
    for p in parts:
        p = re.sub(r"\s+", " ", str(p)).strip()
        if not p or p in seen:
            continue
        seen.add(p)
        out.append(p)
    text = " ".join(out)
    return len(re.sub(r"[^0-9A-Za-z가-힣]", "", text))


def main():
    if os.environ.get("ICT_QUALITY_V1", "1") == "0":
        print("ICT_QUALITY_V1=0 → 품질 게이트 정지(기존 JSON/MD/SVG 보존)")
        return 0

    path = JSON_ALT if JSON_ALT.exists() else JSON_DASH  # 261221-ICT-UPG1 정본 우선
    problems = []
    if not path.exists():
        print(f"[FAIL] ict_30day_plan.json 없음: {JSON_DASH}")
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    days = data.get("days") or []
    if data.get("schema") != "ict_30day_plan/v2":
        problems.append(f"schema={data.get('schema')} (v2 기대)")
    if len(days) != 30:
        problems.append(f"days={len(days)} (30 기대)")

    low_prose, leak, no_ev = [], 0, []
    total_q = 0
    quiz_bad = []
    for d in days:
        n = int(d.get("day") or 0)
        pr = _prose_of(d)
        if pr < MIN_PROSE:
            low_prose.append(f"Day{n}:{pr}")
        ev = d.get("evidence_slot") or {}
        filled = sum(1 for s in SLOTS if ev.get(s))
        if filled < 4:
            no_ev.append(f"Day{n}:{filled}/6")
        for q in d.get("quiz") or []:
            total_q += 1
            opts = q.get("options") or []
            ans = q.get("answer")
            if len(opts) != 4 or len(set(opts)) != 4 or not isinstance(ans, int) or not (0 <= ans < 4):
                quiz_bad.append(f"Day{n}:{str(q.get('q'))[:24]}")
                continue
            correct = str(opts[ans])
            if correct and (correct in str(q.get("q") or "")):
                leak += 1

    leak_rate = (leak / total_q) if total_q else 1.0
    if low_prose:
        problems.append(f"고유 산문 <{MIN_PROSE}자: {', '.join(low_prose[:8])}")
    if leak_rate > MAX_LEAK:
        problems.append(f"정답 누출 {leak_rate:.0%} > {MAX_LEAK:.0%} ({leak}/{total_q})")
    if no_ev:
        problems.append(f"6슬롯 근거 카드 부족: {', '.join(no_ev[:8])}")
    if quiz_bad:
        problems.append(f"퀴즈 형식 이상 {len(quiz_bad)}건: {', '.join(quiz_bad[:5])}")

    # 261221-ICT-UPG1 + 261223-19: 보일러(반복 문장·근거) 비율·섹션 중복·문항/해설 고유·SVG·프레임 검사
    import collections as _col, hashlib as _hl
    _sent = _col.Counter()
    for d in days:
        _txt = " ".join(str(d.get(k) or "") for k in ("principle", "analogy"))
        for _s in re.split(r"[.!?]\s+", _txt):
            _s = _s.strip()
            if len(_s) > 20:
                _sent[_s] += 1
    _tot = sum(_sent.values()); _rep = sum(c - 1 for c in _sent.values() if c > 1)
    boiler = (_rep / _tot) if _tot else 0.0

    # 근거 슬롯(evidence_slot) 실측 보일러플레이트 비율 (< 10% 기준)
    _ev_cnt = _col.Counter()
    for d in days:
        _ev = d.get("evidence_slot") or {}
        _day_set = set()
        for s in SLOTS:
            for x in _ev.get(s) or []:
                _q = re.sub(r"\s+", " ", str(x)).strip()
                if _q:
                    _day_set.add(_q)
        _ev_cnt.update(_day_set)
    _ev_tot = sum(_ev_cnt.values())
    _ev_rep = sum(c - 1 for c in _ev_cnt.values() if c > 1)
    ev_boiler = (_ev_rep / _ev_tot) if _ev_tot else 0.0
    stat_boiler = (data.get("day_evidence_stats") or {}).get("boilerplate_rate")
    if boiler >= 0.10:
        problems.append(f"원리/비유 보일러 반복 {boiler:.1%} >= 10%")
    if ev_boiler >= 0.10:
        problems.append(f"근거 슬롯 보일러플레이트 {ev_boiler:.1%} >= 10% ({_ev_rep}/{_ev_tot})")
    if isinstance(stat_boiler, (int, float)) and stat_boiler >= 0.10:
        problems.append(f"day_evidence_stats.boilerplate_rate {stat_boiler:.1%} >= 10%")

    # 섹션별 30일 중복 실측 검사
    sec_dups = []
    sec_min_uniq = len(days)
    sec_keys = list((days[0].get("sections") or {}).keys()) if days else []
    for sk in sec_keys:
        vals = [re.sub(r"\s+", " ", str((d.get("sections") or {}).get(sk) or "")).strip() for d in days]
        u = len(set(v for v in vals if v))
        if u < sec_min_uniq:
            sec_min_uniq = u
        if u < len(days):
            sec_dups.append(f"{sk}({u}/{len(days)})")
    if sec_dups:
        problems.append(f"섹션 중복: {', '.join(sec_dups)}")
    _qs = [str(q.get("q") or "") for d in days for q in (d.get("quiz") or [])]
    _ex = [str(q.get("explain") or "") for d in days for q in (d.get("quiz") or [])]
    if len(set(_qs)) < 25 or len(set(_ex)) < 25:
        problems.append(f"문항/해설 고유 부족: 문항 {len(set(_qs))} 해설 {len(set(_ex))} (각 25 이상 기대)")
    _svg_dir = JSON_ALT.parent / "svg"
    _svgs = [str(d.get("svg") or "") for d in days if d.get("svg")]
    _svg_ok = [s for s in _svgs if (_svg_dir / Path(s).name).exists() and (_svg_dir / Path(s).name).stat().st_size > 0]
    if len(set(_svgs)) < 4 or len(_svg_ok) < 4:
        problems.append(f"SVG 부족: 참조 {len(set(_svgs))}종 실물 {len(_svg_ok)}개 (4종 이상 기대)")
    _frames = sorted((JSON_ALT.parent / "frames").glob("day*.jpg"))
    _hashes = _col.Counter(_hl.md5(f.read_bytes()).hexdigest() for f in _frames)
    _dup = sum(c - 1 for c in _hashes.values() if c > 1)
    _black = []
    try:
        from PIL import Image as _Im
        for f in _frames:
            _px = list(_Im.open(f).convert("L").resize((32, 18)).tobytes())
            if _px and sum(_px) / len(_px) < 2.0:
                _black.append(f.name)
    except Exception:
        pass
    _ts0000 = json.dumps(data, ensure_ascii=False).count("[00:00]")
    warnings = []
    if _dup: warnings.append(f"프레임 중복 {_dup}건(같은 그림 재사용)")
    if _black: warnings.append(f"프레임 흑화면 의심 {len(_black)}건: {','.join(_black)}")
    if _ts0000: warnings.append(f"[00:00] 타임스탬프 {_ts0000}건(영상 시작 인용 포함, 프레임 캡처 시각 아님)")
    print(f"  boiler={boiler:.1%} ev_boiler={ev_boiler:.1%} stat_boiler={stat_boiler} sec_min_uniq={sec_min_uniq}/{len(days)} quiz_uniq={len(set(_qs))}/{len(_qs)} explain_uniq={len(set(_ex))}/{len(_ex)} svg={len(_svg_ok)}/{len(_svgs)} frames={len(_frames)} dup={_dup} black={len(_black)}")
    for _w in warnings:
        print("  [WARN] " + _w)

    ict_in_study = 0
    if STUDY_HTML.exists():
        html = STUDY_HTML.read_text(encoding="utf-8", errors="ignore")
        ict_in_study = len(re.findall(r"(?i)\bict\b", html))

    print(f"[ict_quality_gate] json={path}")
    print(f"  days={len(days)} quiz={total_q} leak={leak_rate:.1%} "
          f"min_prose={min((_prose_of(d) for d in days), default=0)} study_ict={ict_in_study}")
    if problems:
        for p in problems:
            print("  [FAIL] " + p)
        print("VERDICT FAIL")
        return 1
    if ict_in_study:
        print(f"  [PASS] 데이터/섹션/보일러플레이트 검사 통과 (study.html 격리 위반 {ict_in_study}건은 화면 파일 분리 단계에서 처리)")
        print(f"  [FAIL] study.html 에 ICT 키워드 {ict_in_study}건 (격리 위반)")
        print("VERDICT FAIL (isolation)")
        return 7  # 261221-ICT-UPG1 격리 위반 전용 코드
    print("VERDICT PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
