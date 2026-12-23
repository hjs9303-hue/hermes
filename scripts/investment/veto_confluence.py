#!/usr/bin/env python3
"""veto_confluence.py — 3계층 계급형 합의·거부권(Veto) 엔진 (0토큰, READ_ONLY).

설계 원문: ~/.hermes/data/gemini_replies/REPLY_ASK_2026-12-21_투자앱방향_차트구현_스킬확보_학습교재_상세자문.md §3-4

계층
- Layer 0 HARD_VETO (최우선·우회 불가)
    VETO_PTP_TAX        : PTP 종목이면 매도 시 총 매도대금 10% 원천징수 → 보류/경고 고정
    VETO_EARNINGS_IMMINENT : 실적 발표 D-1 ~ D-0
    VETO_WEIGHT_CAP     : 단일 종목 최대 비중 상한 초과
    VETO_POOL_FLOOR     : VR·무한매수법 현금 풀 안전 하한 도달
- Layer 1 TIME_HORIZON_ISOLATION
    DIV/VR_CORE/MUMMAE_CORE : 단기 ICT 신호는 거부권을 못 행사한다(참고 메모로만)
    SWING_ICT : 주봉 추세와 단기 신호가 정면 충돌하면 CONFLICT 배지 + -15점
- Layer 2 COVERAGE GATE
    active 모듈 < 2 → 점수 숨김 + LOW_COVERAGE(n/5)
    >=70 강세 합의(참고) / 45~69 혼조·관망 / <45 주의·보류

원칙
- READ_ONLY: 파일을 쓰지 않는다. PTP 명단은 읽기만 한다.
- 실패를 숨기지 않는다: PTP 명단을 못 읽으면 '거부권 없음'으로 넘기지 않고 UNKNOWN 으로 보류한다.
- 즉시 OFF: SKILL_ENGINE_V1=0 이면 계산하지 않고 그대로 통과(기존 동작 복귀).
"""

from __future__ import annotations

import os
import re
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

SKILL_ID = "veto_confluence"
VERSION = "1.0.0"

PTP_LIST_CANDIDATES = (
    "~/.hermes/nas_learnings/canonical_text/TEXT_LAYER/텔레그램 채널 자료_Polaristimes_files_stock-ptp-list.txt",
    "~/.hermes/nas_learnings/canonical_text/TEXT_LAYER/텔레그램 채널 자료_Polaristimes_files_ptplist_0508.txt",
    "~/.hermes/data/stock-ptp-list.txt",
)

HARD_VETO_CODES = (
    "VETO_PTP_TAX",
    "VETO_EARNINGS_IMMINENT",
    "VETO_WEIGHT_CAP",
    "VETO_POOL_FLOOR",
)

SHORT_TERM_STRATEGIES = ("SWING_ICT",)
MECHANICAL_STRATEGIES = ("DIV", "DIV_LONG", "VR_CORE", "MUMMAE_CORE")
WEEKLY_OPPOSITE_PENALTY = -15

_TICKER_LINE = re.compile(r"^([A-Z][A-Z0-9.\-]{0,6})\s*$")


def _enabled() -> bool:
    return os.getenv("SKILL_ENGINE_V1", "1") == "1"


def _D(v) -> Decimal:
    if isinstance(v, Decimal):
        return v
    return Decimal(str(v))


def _q(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def load_ptp_tickers(paths=PTP_LIST_CANDIDATES) -> dict:
    """PTP 명단을 읽어 티커 집합을 돌려준다. 실패는 숨기지 않고 ok=False 로 알린다."""
    for raw in paths:
        path = os.path.expanduser(raw)
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError as exc:
            return {"ok": False, "reason": "ptp_read_failed:%s" % type(exc).__name__,
                    "path": path, "tickers": set()}
        tickers = set()
        for line in lines:
            s = line.strip()
            if not s or s.startswith("[") or s.startswith("List") or s.startswith("Below"):
                continue
            m = _TICKER_LINE.match(s)
            if m:
                tickers.add(m.group(1))
        if not tickers:
            return {"ok": False, "reason": "ptp_empty_parse", "path": path, "tickers": set()}
        return {"ok": True, "reason": "ok", "path": path, "tickers": tickers}
    return {"ok": False, "reason": "ptp_list_not_found", "path": "", "tickers": set()}


def _layer0_hard_veto(ctx: dict, ptp: dict) -> list:
    fired = []

    sym = (ctx.get("symbol") or "").strip().upper()
    if sym and ptp.get("ok"):
        if sym in ptp["tickers"]:
            fired.append({"code": "VETO_PTP_TAX",
                          "why": "%s 는 PTP 종목 — 매도 시 총 매도대금 10%% 원천징수 위험" % sym})
    elif sym and not ptp.get("ok"):
        # 명단을 못 읽었으면 '거부권 없음'이 아니다 → 보류로 고정한다.
        fired.append({"code": "VETO_PTP_UNKNOWN",
                      "why": "PTP 명단을 읽지 못해 세금 거부권 확인 불가(%s)" % ptp.get("reason")})

    dte = ctx.get("earnings_days_until")
    if dte is not None:
        try:
            if 0 <= int(dte) <= 1:
                fired.append({"code": "VETO_EARNINGS_IMMINENT",
                              "why": "실적 발표 D-%d — 차트 패턴이 실적 갭으로 무력화되는 구간" % int(dte)})
        except (TypeError, ValueError):
            fired.append({"code": "VETO_EARNINGS_UNKNOWN", "why": "earnings_days_until 값이 깨짐"})

    cap = ctx.get("max_position_pct")
    cur = ctx.get("current_position_pct")
    if cap is not None and cur is not None:
        try:
            if _D(cur) >= _D(cap):
                fired.append({"code": "VETO_WEIGHT_CAP",
                              "why": "단일 종목 비중 %s%% ≥ 상한 %s%%" % (_q(_D(cur)), _q(_D(cap)))})
        except (InvalidOperation, TypeError):
            fired.append({"code": "VETO_WEIGHT_UNKNOWN", "why": "비중 값이 숫자가 아님"})

    floor = ctx.get("pool_floor_pct")
    pool = ctx.get("pool_current_pct")
    if floor is not None and pool is not None:
        try:
            if _D(pool) <= _D(floor):
                fired.append({"code": "VETO_POOL_FLOOR",
                              "why": "현금 풀 %s%% ≤ 안전 하한 %s%%" % (_q(_D(pool)), _q(_D(floor)))})
        except (InvalidOperation, TypeError):
            fired.append({"code": "VETO_POOL_UNKNOWN", "why": "풀 값이 숫자가 아님"})

    return fired


def _layer1_horizon(ctx: dict, signals: list) -> dict:
    """전략별 시간축 격리. 반환: {kept, demoted, penalty, conflict}"""
    strategy = (ctx.get("strategy") or "").strip().upper()
    weekly = (ctx.get("weekly_trend") or "").strip().upper()  # UP/DOWN/NEUTRAL
    short_dir = None
    for s in signals:
        if s.get("horizon") == "short" or s.get("skill_id") == "skill_ict_sweep_fvg":
            short_dir = (s.get("signal") or "neutral").lower()
            break

    kept, demoted, penalty, conflict = [], [], 0, False
    for s in signals:
        is_short = s.get("horizon") == "short" or s.get("skill_id") == "skill_ict_sweep_fvg"
        if strategy in MECHANICAL_STRATEGIES and is_short:
            # 단기 신호는 기계적 전략에 거부권을 못 행사한다 → 참고 메모로 격리
            note = dict(s)
            note["demoted_to"] = "memo"
            demoted.append(note)
            continue
        kept.append(s)

    if strategy in SHORT_TERM_STRATEGIES and short_dir in ("bull", "bear") and weekly in ("UP", "DOWN"):
        opposite = (short_dir == "bull" and weekly == "DOWN") or (short_dir == "bear" and weekly == "UP")
        if opposite:
            conflict = True
            penalty = WEEKLY_OPPOSITE_PENALTY
    return {"kept": kept, "demoted": demoted, "penalty": penalty, "conflict": conflict}


def _layer2_coverage(kept: list, total_modules: int) -> dict:
    active = [s for s in kept if s.get("active") is True]
    n_active = len(active)
    if n_active < 2:
        return {"show_score": False, "badge": "LOW_COVERAGE", "coverage": "%d/%d" % (n_active, max(total_modules, 5)),
                "score": None}
    score = 0
    for s in active:
        try:
            score += int(s.get("score") or 0)
        except (TypeError, ValueError):
            continue
    return {"show_score": True, "badge": None, "coverage": "%d/%d" % (n_active, max(total_modules, 5)),
            "score": score}


def _verdict_from_score(score: int | None) -> str:
    if score is None:
        return "판단 보류(LOW_COVERAGE)"
    if score >= 70:
        return "강세 합의(참고)"
    if score >= 45:
        return "혼조·관망"
    return "주의·보류"


def evaluate_veto(ctx: dict, signals: list, total_modules: int = 5, ptp: dict | None = None) -> dict:
    """3계층 합의·거부권 판정. ctx 는 종목·전략·비중 등 상황, signals 는 모듈별 신호 dict 목록."""
    if not _enabled():
        return {"ok": True, "active": False, "reason": "kill_switch", "skill_id": SKILL_ID, "version": VERSION}

    if not isinstance(ctx, dict):
        return {"ok": False, "active": False, "reason": "bad_ctx", "skill_id": SKILL_ID, "version": VERSION}
    signals = list(signals or [])

    if ptp is None:
        ptp = load_ptp_tickers()

    hard = _layer0_hard_veto(ctx, ptp)
    layer1 = _layer1_horizon(ctx, signals)
    layer2 = _layer2_coverage(layer1["kept"], total_modules)

    score = layer2["score"]
    if score is not None:
        score = max(0, score + layer1["penalty"])

    status_badge = "정상"
    if hard:
        status_badge = "⛔ 보류/경고"
    elif layer1["conflict"]:
        status_badge = "CONFLICT"
    elif layer2["badge"]:
        status_badge = layer2["badge"]

    return {
        "ok": True,
        "active": True,
        "read_only": True,
        "skill_id": SKILL_ID,
        "version": VERSION,
        "hard_veto": hard,
        "hard_veto_count": len(hard),
        "forced_hold": bool(hard),
        "conflict": layer1["conflict"],
        "penalty": layer1["penalty"],
        "demoted_memos": len(layer1["demoted"]),
        "coverage": layer2["coverage"],
        "show_score": layer2["show_score"],
        "score": score,
        "verdict": "⛔ 보류/경고(하드 거부권)" if hard else _verdict_from_score(score),
        "badge": status_badge,
        "ptp_source": ptp.get("path", "") if ptp else "",
        "ptp_ok": bool(ptp.get("ok")) if ptp else False,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(evaluate_veto({"symbol": "TQQQ", "strategy": "SWING_ICT", "weekly_trend": "UP"},
                                   [{"skill_id": "skill_ict_sweep_fvg", "horizon": "short",
                                     "active": True, "signal": "bull", "score": 30}]), ensure_ascii=False, indent=2))
