"""생활앱 모듈 — 의사결정 지능: 5Why와 부작용 분석 (261217-OS05).

기존 자료만 읽는다(새 서비스·타이머 없음):
- ~/.hermes/governance/decisions/calibration.jsonl  — 결정 예측 vs 실제 결과(적중)
- ~/.hermes/governance/decisions/TRACE-*.json        — 결정 추적 기록 53장
- ~/.hermes/governance/decisions/human_overrides.jsonl — 사람이 뒤집은 결정
- ~/.hermes/state/decision_5why.jsonl                — 5Why·부작용 기록(decision_5why.py 가 씀)

정직 표시: 읽은 것만 숫자로. 없는 것은 0/없음.
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from . import _base as B

META = {"id": "decision_intel", "title": "의사결정 지능", "icon": "🧠", "order": 55,
        "desc": "5Why 근본원인 · 선택지 부작용 · 과거 결정 적중률"}

GOV = Path("/home/fred9303/.hermes/governance/decisions")
CAL = GOV / "calibration.jsonl"
OVR = GOV / "human_overrides.jsonl"
WHY = Path("/home/fred9303/.hermes/state/decision_5why.jsonl")


def _jsonl(path):
    out = []
    try:
        for ln in path.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                out.append(json.loads(ln))
            except ValueError:
                pass
    except OSError:
        pass
    return out


def _traces():
    out = []
    try:
        for p in sorted(GOV.glob("TRACE-*.json")):
            try:
                out.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                pass
    except OSError:
        pass
    return out


def collect():
    cal = _jsonl(CAL)
    ovr = _jsonl(OVR)
    why = _jsonl(WHY)
    tr = _traces()

    # 1) 결정 적중률 — 예측(allow/warn/block) vs 실제 결과
    acc = [r for r in cal if r.get("accurate") is True]
    by_dec = Counter()
    by_dec_acc = Counter()
    for r in cal:
        dec = str((r.get("predicted") or {}).get("decision") or "?")
        by_dec[dec] += 1
        if r.get("accurate") is True:
            by_dec_acc[dec] += 1
    pct = round(100.0 * len(acc) / len(cal), 1) if cal else None

    # 2) 추적 기록 상태
    t_dec = Counter(str(t.get("decision") or "미결정") for t in tr)
    t_out = Counter(str((t.get("outcome") or {}).get("result") or "결과없음") for t in tr)

    # 3) 5Why 기록
    root_ok = sum(1 for w in why if str(w.get("root_cause") or "").strip())
    side_ok = sum(1 for w in why if w.get("side_effects"))

    facts = [
        B.fact("결정 적중률", ("%d/%d (%.1f%%)" % (len(acc), len(cal), pct)) if cal else "기록 없음",
               "ok" if cal and pct >= 70 else ("warn" if cal else "unknown"),
               "calibration.jsonl"),
        B.fact("판정별 적중", " · ".join("%s %d/%d" % (k, by_dec_acc.get(k, 0), v)
                                      for k, v in by_dec.most_common(3)) or "없음", ""),
        B.fact("결정 추적", "%d장 · 결정 %d · 결과기록 %d" % (
            len(tr), sum(v for k, v in t_dec.items() if k != "미결정"),
            sum(v for k, v in t_out.items() if k != "결과없음")), "ok" if tr else "unknown"),
        B.fact("사람이 뒤집은 결정", "%d건" % len(ovr), "warn" if ovr else ""),
        B.fact("5Why 기록", "%d건 · 근본원인 %d · 부작용 %d" % (len(why), root_ok, side_ok),
               "ok" if why else "unknown", "decision_5why.jsonl"),
    ]

    rows = []
    if cal and by_dec:
        blocked = sum(v for k, v in by_dec.items() if k != "allow")
        blocked_acc = sum(v for k, v in by_dec_acc.items() if k != "allow")
        if blocked and blocked_acc == 0:
            rows.append(B.item(
                "%s로 막은 결정 %d건이 모두 '부적중'이에요 — 실제 결과가 success면 틀린 것으로 세는 셈이라 보정이 필요해요(제안함 후보)." % (
                    "경고·차단", blocked), "warn", "보정 편향"))
    if tr and not any((t.get("outcome") or {}).get("result") for t in tr):
        rows.append(B.item("추적 %d장 중 결과(outcome)가 기록된 것이 없어요." % len(tr), "warn"))
    if not why:
        rows.append(B.item("5Why 기록이 아직 0건이에요 — 새 결정을 남길 때 `decision_5why.py record` 한 번이면 여기 쌓여요.", "unknown", "기록 0"))
    for w in why[-3:]:
        rows.append(B.item("5Why · %s → 근본원인: %s" % (
            str(w.get("decision") or "")[:40], str(w.get("root_cause") or "미기입")[:60]), "", "부작용 %d개" % len(w.get("side_effects") or [])))
    rows.append(B.item("이 카드는 기존 결정 추적(governance/decisions)만 읽어요. 결정을 새로 만들거나 바꾸지 않아요.", "", "읽기 전용"))

    state = "ok" if cal else "unknown"
    head = ("적중률 %.1f%% · 추적 %d장 · 5Why %d건" % (pct, len(tr), len(why))) if cal else "결정 기록 없음"
    return B.result(
        state, head, facts=facts, items=rows,
        links=[B.link("5Why 기록 도구", "/collab")],
        note="자료: calibration.jsonl · TRACE-*.json · human_overrides.jsonl · decision_5why.jsonl. 전부 서버 안 로컬 읽기.",
        source="governance/decisions · state/decision_5why.jsonl",
        data_at=B.iso())
