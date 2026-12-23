#!/usr/bin/env python3
"""risk_drawdown.py — 낙폭·위험 계산 엔진 (261217-GB08).

Riskfolio-Lib(dcajasn, BSD-3-Clause)의 낙폭 기반 위험 척도 *개념*만 참고해
우리 말로 다시 쓴 독자 구현이다. 외부 라이브러리를 설치하거나 코드를 복사하지
않았다. 정보 표시 전용이며 매수·매도·목표가 같은 판단 문구를 만들지 않는다.

쓰는 곳: /api/investment/risk-drawdown (routes/investment.py)
"""
from __future__ import annotations

import math

__all__ = [
    "max_drawdown", "drawdown_series", "ulcer_index", "annual_volatility",
    "cagr", "calmar", "risk_summary", "portfolio_curve", "compare_weights",
]


def _clean(closes):
    out = []
    for c in closes or []:
        try:
            v = float(c)
        except (TypeError, ValueError):
            continue
        if v > 0 and math.isfinite(v):
            out.append(v)
    return out


def drawdown_series(closes):
    """낙폭 곡선(%). 0 이하, 고점 갱신이면 0."""
    vals = _clean(closes)
    dd = []
    peak = 0.0
    for v in vals:
        if v > peak:
            peak = v
        dd.append(round((v / peak - 1.0) * 100.0, 3) if peak else 0.0)
    return dd


def max_drawdown(closes, dates=None):
    """최대 낙폭과 고점·바닥·회복 시점(있으면)."""
    vals = _clean(closes)
    if len(vals) < 2:
        return {"mdd_pct": 0.0, "peak": None, "trough": None, "recovery": None,
                "depth_days": 0, "recovery_days": None, "bars": len(vals)}
    ds = list(dates) if dates is not None and len(dates) == len(vals) else None
    peak_i, peak_v = 0, vals[0]
    best = {"mdd_pct": 0.0, "peak_i": 0, "trough_i": 0}
    for i, v in enumerate(vals):
        if v > peak_v:
            peak_v, peak_i = v, i
        dd = (v / peak_v - 1.0) * 100.0
        if dd < best["mdd_pct"]:
            best = {"mdd_pct": dd, "peak_i": peak_i, "trough_i": i}
    pi, ti = best["peak_i"], best["trough_i"]
    rec_i = None
    if best["mdd_pct"] < 0:
        for j in range(ti + 1, len(vals)):
            if vals[j] >= vals[pi]:
                rec_i = j
                break
    return {
        "mdd_pct": round(best["mdd_pct"], 2),
        "peak": (ds[pi] if ds else pi),
        "trough": (ds[ti] if ds else ti),
        "recovery": (ds[rec_i] if (ds and rec_i is not None) else rec_i),
        "depth_days": ti - pi,
        "recovery_days": (rec_i - ti) if rec_i is not None else None,
        "bars": len(vals),
    }


def ulcer_index(closes):
    """낙폭의 제곱평균제곱근. 깊이와 오래 머문 정도를 함께 본다."""
    dd = drawdown_series(closes)
    if not dd:
        return 0.0
    return round(math.sqrt(sum((d * d) for d in dd) / len(dd)), 2)


def annual_volatility(closes, periods=252):
    vals = _clean(closes)
    if len(vals) < 3:
        return 0.0
    rets = [vals[i] / vals[i - 1] - 1.0 for i in range(1, len(vals)) if vals[i - 1]]
    if not rets:
        return 0.0
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / max(1, len(rets) - 1)
    return round(math.sqrt(var) * math.sqrt(periods) * 100.0, 2)


def cagr(closes, periods=252):
    vals = _clean(closes)
    if len(vals) < 2 or vals[0] <= 0:
        return 0.0
    years = (len(vals) - 1) / float(periods)
    if years <= 0:
        return 0.0
    try:
        return round(((vals[-1] / vals[0]) ** (1.0 / years) - 1.0) * 100.0, 2)
    except (OverflowError, ValueError):
        return 0.0


def calmar(closes, periods=252):
    """연환산 수익률 ÷ 최대 낙폭 크기. 낙폭 0이면 None."""
    mdd = abs(max_drawdown(closes, None)["mdd_pct"])
    if mdd < 1e-9:
        return None
    return round(cagr(closes, periods) / mdd, 2)


def risk_summary(closes, dates=None, periods=252):
    """한 시리즈의 위험 요약 한 덩어리."""
    vals = _clean(closes)
    if len(vals) < 2:
        return {"ok": False, "error": "시세가 2개 미만이라 계산할 수 없어요"}
    md = max_drawdown(vals, dates)
    return {
        "ok": True,
        "bars": md["bars"],
        "mdd_pct": md["mdd_pct"],
        "peak": md["peak"],
        "trough": md["trough"],
        "recovery": md["recovery"],
        "depth_days": md["depth_days"],
        "recovery_days": md["recovery_days"],
        "ulcer_index": ulcer_index(vals),
        "annual_vol_pct": annual_volatility(vals, periods),
        "cagr_pct": cagr(vals, periods),
        "calmar": calmar(vals, periods),
        "note": "낙폭·변동성은 과거 종가 기준 정보 표시예요. 투자 권유가 아니에요.",
    }


def _daily_returns(closes):
    v = _clean(closes)
    return {i: (v[i] / v[i - 1] - 1.0) for i in range(1, len(v)) if v[i - 1]}


def portfolio_curve(series_map, weights, cash_weight=0.0):
    """여러 시세를 weights 로 섞은 가상 자산곡선(시작 100).

    series_map: {"TQQQ": [종가...], "SOXL": [...]} (같은 길이·날짜 정렬 가정)
    weights:    {"TQQQ": 0.6, "SOXL": 0.2}
    cash_weight: 현금 비중(수익률 0)
    """
    if not series_map:
        return []
    n = min(len(_clean(v)) for v in series_map.values())
    if n < 2:
        return []
    norm = {k: _clean(v)[:n] for k, v in series_map.items()}
    w = {k: float(weights.get(k, 0.0)) for k in norm}
    wsum = sum(w.values()) + float(cash_weight or 0.0)
    if wsum <= 0:
        return []
    w = {k: v / wsum for k, v in w.items()}
    cw = float(cash_weight or 0.0) / wsum
    curve = [100.0]
    for i in range(1, n):
        r = 0.0
        for k, vals in norm.items():
            if w[k]:
                r += w[k] * (vals[i] / vals[i - 1] - 1.0)
        curve.append(curve[-1] * (1.0 + r))
    return curve


def compare_weights(series_map, weight_sets, dates=None):
    """비중 묶음마다 낙폭 요약을 나란히. 판단 문구 없이 숫자만."""
    out = []
    for name, ws in (weight_sets or {}).items():
        cash = float(ws.get("_cash", 0.0) or 0.0)
        pure = {k: v for k, v in ws.items() if k != "_cash"}
        curve = portfolio_curve(series_map, pure, cash)
        if len(curve) < 2:
            out.append({"name": name, "ok": False, "error": "계산할 시세가 부족해요"})
            continue
        rs = risk_summary(curve, dates)
        out.append({
            "name": name,
            "weights": {k: round(v, 3) for k, v in pure.items()},
            "cash": round(cash, 3),
            "ok": True,
            "mdd_pct": rs["mdd_pct"],
            "ulcer_index": rs["ulcer_index"],
            "annual_vol_pct": rs["annual_vol_pct"],
            "cagr_pct": rs["cagr_pct"],
            "final_index": round(curve[-1], 2),
        })
    return out


if __name__ == "__main__":
    import json
    demo = [100, 110, 99, 120, 90, 95, 130]
    print(json.dumps(risk_summary(demo, [f"d{i}" for i in range(len(demo))]), ensure_ascii=False, indent=1))
