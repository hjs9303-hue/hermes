#!/usr/bin/env python3
"""skill_ict_sweep_fvg — 0토큰 ICT 매도측 유동성 스윕 → 상승 MSS → Fresh FVG 되돌림 판정 엔진.

설계 원문: ~/.hermes/data/gemini_replies/REPLY_ASK_2026-12-21_투자앱방향_차트구현_스킬확보_학습교재_상세자문.md §3-3(B)

규칙
- READ_ONLY: 어떤 파일도 쓰지 않는다. 계산 결과 dict 만 돌려준다.
- 룩어헤드 0건: 모든 스윙은 confirmed_idx = pivot_idx + swing_right 이후에만 참조한다.
- Decimal 정밀도: 가격 비교·손익비 계산은 float 를 쓰지 않는다.
- 즉시 OFF: SKILL_ENGINE_V1=0 또는 SKILL_ICT_SWEEP_FVG_V1=0 이면 active=False 로 조용히 물러난다.
- 실패를 숨기지 않는다: 입력이 모자라거나 깨졌으면 ok=False 와 reason 을 돌려준다(빈 성공 위장 금지).
"""

from __future__ import annotations

import os
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

SKILL_ID = "skill_ict_sweep_fvg"
VERSION = "1.0.0"

DEFAULT_PARAMS = {
    "swing_left": 3,
    "swing_right": 3,
    "fvg_min_gap_pct": "0.003",
    "sl_buffer_pct": "0.003",
    "min_rr": "2.0",
    "max_signal_age_bars": 8,
    "min_bars": 20,
}

REQUIRED_FIELDS = ("time", "open", "high", "low", "close", "volume")


def _D(value) -> Decimal:
    """float/str/int 를 Decimal 로. float 는 str() 을 거쳐 이진 오차를 끊는다."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _q(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _inactive(reason: str = "kill_switch_or_short_input") -> dict:
    return {"ok": True, "active": False, "signal": "neutral", "score": 0, "reason": reason,
            "skill_id": SKILL_ID, "version": VERSION}


def _invalid(reason: str) -> dict:
    return {"ok": False, "active": False, "signal": "neutral", "score": 0, "reason": reason,
            "skill_id": SKILL_ID, "version": VERSION}


def engine_enabled() -> bool:
    """마스터 스위치 + 스킬 스위치. 둘 다 기본 1(켜짐), '0' 이면 꺼짐."""
    return os.getenv("SKILL_ENGINE_V1", "1") == "1" and os.getenv("SKILL_ICT_SWEEP_FVG_V1", "1") == "1"


def normalize_bars(bars) -> list:
    """sqlite3.Row / dict / list-of-tuple 을 dict 로 통일하고 필수 필드를 검사한다."""
    out = []
    for bar in bars or []:
        if isinstance(bar, dict):
            row = dict(bar)
        elif hasattr(bar, "keys"):
            row = {k: bar[k] for k in bar.keys()}
        else:
            # (time, open, high, low, close, volume) 순서 튜플로 본다
            row = dict(zip(REQUIRED_FIELDS, bar))
        missing = [f for f in REQUIRED_FIELDS if f not in row]
        if missing:
            raise ValueError("missing_fields:" + ",".join(missing))
        out.append(row)
    return out


def find_swings_no_lookahead(bars, left: int = 3, right: int = 3, side: str = "low") -> list:
    """확정 스윙만 돌려준다. 반환: [(pivot_idx, confirmed_idx, Decimal 값), ...]

    confirmed_idx = pivot_idx + right. 호출자는 confirmed_idx 이후 봉에서만 이 값을 쓴다.
    """
    key = "low" if side == "low" else "high"
    result = []
    for i in range(left, len(bars) - right):
        pivot = _D(bars[i][key])
        before = [_D(bars[j][key]) for j in range(i - left, i)]
        after = [_D(bars[j][key]) for j in range(i + 1, i + right + 1)]
        if side == "low":
            ok = all(pivot < v for v in before) and all(pivot <= v for v in after)
        else:
            ok = all(pivot > v for v in before) and all(pivot >= v for v in after)
        if ok:
            result.append((i, i + right, pivot))
    return result


def evaluate_ict_sweep_fvg(bars, params: dict | None = None) -> dict:
    """0토큰 ICT 판정 (READ_ONLY). bars 는 오래된 봉 → 최신 봉 순서."""
    p = dict(DEFAULT_PARAMS)
    if params:
        p.update({k: v for k, v in params.items() if v is not None})

    if not engine_enabled():
        return _inactive("kill_switch")

    try:
        bars = normalize_bars(bars)
    except ValueError as exc:
        return _invalid(str(exc))
    except Exception as exc:  # noqa: BLE001 - 깨진 입력은 실패로 또렷이 알린다
        return _invalid("bad_bars:%s" % type(exc).__name__)

    min_bars = int(p.get("min_bars", 20))
    if len(bars) < min_bars:
        return _inactive("short_input:%d<%d" % (len(bars), min_bars))

    try:
        buf = _D(p["sl_buffer_pct"])
        min_rr = _D(p["min_rr"])
        fvg_min_gap = _D(p["fvg_min_gap_pct"])
        left = int(p["swing_left"])
        right = int(p["swing_right"])
    except (InvalidOperation, KeyError, TypeError) as exc:
        return _invalid("bad_params:%s" % type(exc).__name__)

    if left < 1 or right < 1:
        return _invalid("bad_params:swing_window")

    # 1) 확정된 직전 스윙 저점(SSL 풀). 마지막 right 봉은 아직 확정 전이므로 참조하지 않는다.
    ssl_lows = find_swings_no_lookahead(bars, left, right, "low")
    if not ssl_lows:
        return {"ok": True, "active": True, "signal": "neutral", "score": 0,
                "reason": "no_confirmed_swing_low", "skill_id": SKILL_ID, "version": VERSION}

    ref_low = ssl_lows[-1][2]

    # 2) 최근 6봉 내 SSL 스윕: 저가가 ref_low 를 뚫고, 종가는 ref_low 위로 복귀.
    sweep_idx, sweep_wick_low = None, None
    scan_from = max(0, len(bars) - 6)
    scan_to = len(bars) - 2
    for k in range(scan_from, max(scan_from, scan_to)):
        if _D(bars[k]["low"]) < ref_low and _D(bars[k]["close"]) > ref_low:
            sweep_idx, sweep_wick_low = k, _D(bars[k]["low"])
            break
    if sweep_idx is None:
        return {"ok": True, "active": True, "signal": "neutral", "score": 0,
                "reason": "no_sweep", "skill_id": SKILL_ID, "version": VERSION}

    # 3) 스윕 이후 상승 3캔들 FVG: bar[m-2].high < bar[m].low
    fvg = None
    for m in range(sweep_idx + 2, len(bars)):
        b0_high = _D(bars[m - 2]["high"])
        b2_low = _D(bars[m]["low"])
        if b0_high <= 0:
            continue
        if b2_low > b0_high and (b2_low - b0_high) / b0_high >= fvg_min_gap:
            fvg = {"bottom": b0_high, "top": b2_low,
                   "from": bars[m - 2]["time"], "to": bars[-1]["time"]}
            break
    if not fvg:
        return {"ok": True, "active": True, "signal": "neutral", "score": 10,
                "reason": "sweep_only_no_fvg", "skill_id": SKILL_ID, "version": VERSION}

    # 4) Entry(FVG 중간) · SL(스윕 꼬리 바깥) · TP(직전 20봉 고점 유동성) · R:R
    entry = _q((fvg["top"] + fvg["bottom"]) / _D("2"))
    sl = _q(sweep_wick_low * (_D("1") - buf))
    tp = _q(max(_D(b["high"]) for b in bars[-20:]))

    risk = entry - sl
    reward = tp - entry
    if risk <= 0 or reward <= 0:
        return {"ok": True, "active": True, "signal": "neutral", "score": 0,
                "reason": "non_positive_risk_reward", "skill_id": SKILL_ID, "version": VERSION}

    rr = _q(reward / risk)
    passed = rr >= min_rr
    return {
        "ok": True, "active": True, "read_only": True,
        "signal": "bull" if passed else "neutral",
        "score": 30 if passed else 15,
        "setup": {
            "entry": str(entry), "sl": str(sl), "tp": str(tp), "rr": str(rr),
            "fvg": {"top": str(fvg["top"]), "bottom": str(fvg["bottom"]),
                    "from": fvg["from"], "to": fvg["to"]},
            "sweep_time": bars[sweep_idx]["time"],
            "invalidation": "가격 %s 하향 이탈 시 즉시 무효" % sl,
        },
        "skill_id": SKILL_ID, "version": VERSION,
    }


if __name__ == "__main__":  # 손으로 돌려 보는 용도(쓰기 없음)
    import json
    import sys

    print(json.dumps({"skill_id": SKILL_ID, "engine_enabled": engine_enabled(),
                      "argv": sys.argv[1:]}, ensure_ascii=False, indent=2))
