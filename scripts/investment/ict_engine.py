"""ict_engine.py — ICT 72편 종가 기준 정본 엔진 (261221-ICT-ENG1).

기존 ict_analyzer.py(detect_liquency 오타로 호출 시 깨짐)·fvg_analyzer.py
(겹치기만 해도 filled로 세는 오류)는 무수정으로 두고, 이 파일이 정본이다.

원칙
- READ_ONLY: 주문·네트워크·파일 쓰기 없음. 입력 캔들만으로 계산한다.
- 종가 기준: 구조 돌파(BOS/CHoCH)는 종가가 스윙을 넘어야 인정하고,
  꼬리만 넘고 종가가 되돌아오면 유동성 스윕으로 따로 센다.
- 교차합의 정규화: 참여하지 않은 모듈은 0점이 아니라 분모에서 제외한다.
  코봉은 signals에 [코봉] 태그가 있을 때만 참여한다.
- ICT_SCORE_V1=0 이면 점수 계산을 즉시 끈다(active=False).

입력 캔들: [{"open":..,"high":..,"low":..,"close":..,"time":..(선택)}, ...]
pandas DataFrame도 받는다(to_dict("records")로 변환, pandas import 없음).
"""
from __future__ import annotations

import os
from statistics import median
from typing import Any, Iterable, Optional

READ_ONLY = True
MODULE_WEIGHTS = {"ict": 35, "tg4": 20, "chabun": 20, "kobong": 15, "ema": 10}


def _flag_on() -> bool:
    return os.environ.get("ICT_SCORE_V1", "1") != "0"


def _candles(data: Any) -> list[dict]:
    if data is None:
        return []
    if hasattr(data, "to_dict"):  # pandas DataFrame
        data = data.to_dict("records")
    out = []
    for row in data:
        try:
            o, h, l, c = (float(row[k]) for k in ("open", "high", "low", "close"))
        except (KeyError, TypeError, ValueError):
            continue
        if h < max(o, c) or l > min(o, c) or h < l:
            continue  # 깨진 캔들은 버린다
        out.append({"open": o, "high": h, "low": l, "close": c,
                    "time": row.get("time", row.get("datetime"))})
    return out


# ── 스윙 ────────────────────────────────────────────────────────────────
def find_swings(data: Any, left: int = 2, right: int = 2) -> dict:
    """프랙탈 스윙 고/저. 같은 종류 직전 스윙과 견줘 HH/HL/LH/LL 표시."""
    cs = _candles(data)
    highs, lows = [], []
    for i in range(left, len(cs) - right):
        window = cs[i - left:i + right + 1]
        if cs[i]["high"] == max(x["high"] for x in window) and \
                sum(x["high"] == cs[i]["high"] for x in window) == 1:
            highs.append({"idx": i, "price": cs[i]["high"], "time": cs[i]["time"]})
        if cs[i]["low"] == min(x["low"] for x in window) and \
                sum(x["low"] == cs[i]["low"] for x in window) == 1:
            lows.append({"idx": i, "price": cs[i]["low"], "time": cs[i]["time"]})
    for seq, up, down in ((highs, "HH", "LH"), (lows, "HL", "LL")):
        for j, s in enumerate(seq):
            s["label"] = None if j == 0 else (
                up if s["price"] > seq[j - 1]["price"] else
                down if s["price"] < seq[j - 1]["price"] else "EQ")
    return {"highs": highs, "lows": lows}


def _trend(swings: dict) -> str:
    labels = [s["label"] for s in swings["highs"][-2:] + swings["lows"][-2:]]
    if labels.count("HH") + labels.count("HL") >= 2:
        return "bull"
    if labels.count("LH") + labels.count("LL") >= 2:
        return "bear"
    return "neutral"


# ── 구조 돌파(종가) vs 스윕(꼬리) ───────────────────────────────────────
def detect_structure_breaks(data: Any, swings: Optional[dict] = None) -> list[dict]:
    """종가가 직전 스윙 고/저를 넘으면 BOS(추세 방향) 또는 CHoCH(반대 방향).

    같은 스윙 레벨은 한 번만 돌파로 센다.
    """
    cs = _candles(data)
    sw = swings or find_swings(cs)
    trend = _trend(sw)
    breaks, used = [], set()
    levels = [("high", s) for s in sw["highs"]] + [("low", s) for s in sw["lows"]]
    for kind, s in sorted(levels, key=lambda x: x[1]["idx"]):
        for i in range(s["idx"] + 1, len(cs)):
            close = cs[i]["close"]
            crossed = close > s["price"] if kind == "high" else close < s["price"]
            if not crossed:
                continue
            if (kind, s["idx"]) in used:
                break
            used.add((kind, s["idx"]))
            direction = "bull" if kind == "high" else "bear"
            breaks.append({
                "idx": i, "time": cs[i]["time"], "direction": direction,
                "level": s["price"], "swing_idx": s["idx"],
                "kind": "CHoCH" if trend not in ("neutral", direction) else "BOS",
            })
            trend = direction
            break
    return sorted(breaks, key=lambda b: b["idx"])


def detect_sweeps(data: Any, swings: Optional[dict] = None) -> list[dict]:
    """꼬리가 스윙을 넘었지만 종가가 안쪽으로 되돌아온 캔들 = 유동성 스윕.

    종가까지 넘어간 경우는 스윕이 아니라 구조 돌파로 센다(중복 금지).
    """
    cs = _candles(data)
    sw = swings or find_swings(cs)
    sweeps = []
    for kind, seq in (("high", sw["highs"]), ("low", sw["lows"])):
        for s in seq:
            for i in range(s["idx"] + 1, len(cs)):
                c = cs[i]
                if kind == "high" and c["high"] > s["price"]:
                    if c["close"] < s["price"]:
                        sweeps.append({"idx": i, "time": c["time"], "side": "buy_side",
                                       "level": s["price"], "swing_idx": s["idx"],
                                       "wick": c["high"]})
                    break  # 종가 돌파면 이 레벨은 끝
                if kind == "low" and c["low"] < s["price"]:
                    if c["close"] > s["price"]:
                        sweeps.append({"idx": i, "time": c["time"], "side": "sell_side",
                                       "level": s["price"], "swing_idx": s["idx"],
                                       "wick": c["low"]})
                    break
    return sorted(sweeps, key=lambda x: x["idx"])


def liquidity_pools(data: Any, swings: Optional[dict] = None,
                    tol_ratio: float = 0.001) -> dict:
    """거의 같은 스윙 고/저(EQH/EQL) 묶음 — 유동성이 몰린 자리."""
    cs = _candles(data)
    sw = swings or find_swings(cs)
    pools = {"eqh": [], "eql": []}
    for key, seq in (("eqh", sw["highs"]), ("eql", sw["lows"])):
        used = set()
        for i, a in enumerate(seq):
            if i in used:
                continue
            group = [a]
            for j in range(i + 1, len(seq)):
                if abs(seq[j]["price"] - a["price"]) <= abs(a["price"]) * tol_ratio:
                    group.append(seq[j])
                    used.add(j)
            if len(group) >= 2:
                pools[key].append({"level": sum(g["price"] for g in group) / len(group),
                                   "count": len(group),
                                   "idxs": [g["idx"] for g in group]})
    return pools


# ── FVG / IFVG ──────────────────────────────────────────────────────────
def detect_fvg_zones(data: Any) -> list[dict]:
    """3캔들 FVG. 이후 캔들로 상태 판정: unfilled/partial/filled/inverted.

    bullish: low[i] > high[i-2], 구간 [high[i-2], low[i]]
    bearish: high[i] < low[i-2], 구간 [high[i], low[i-2]]
    종가가 구간 반대편을 넘어 마감하면 IFVG(inverted)로 뒤집힌다.
    """
    cs = _candles(data)
    zones = []
    for i in range(2, len(cs)):
        a, c = cs[i - 2], cs[i]
        if c["low"] > a["high"]:
            direction, bottom, top = "bull", a["high"], c["low"]
        elif c["high"] < a["low"]:
            direction, bottom, top = "bear", c["high"], a["low"]
        else:
            continue
        status = "unfilled"
        for j in range(i + 1, len(cs)):
            later = cs[j]
            if direction == "bull":
                if later["close"] < bottom:
                    status = "inverted"
                    break
                if later["low"] <= bottom:
                    status = "filled"
                    break
                if later["low"] < top:
                    status = "partial"
            else:
                if later["close"] > top:
                    status = "inverted"
                    break
                if later["high"] >= top:
                    status = "filled"
                    break
                if later["high"] > bottom:
                    status = "partial"
        zones.append({"idx": i - 1, "time": cs[i - 1]["time"],
                      "direction": direction, "bottom": bottom, "top": top,
                      "mid": (bottom + top) / 2, "status": status})
    return zones


# ── 오더블록 4조건 ──────────────────────────────────────────────────────
def detect_order_blocks(data: Any, swings: Optional[dict] = None) -> list[dict]:
    """OB 4조건을 모두 갖춘 자리만 반환하고, 조건별 결과를 함께 남긴다.

    1) 변위 캔들 직전의 반대 방향 캔들
    2) 변위 몸통이 최근 몸통 중앙값의 1.5배 이상이고 OB 구간을 삼킴
    3) 변위가 FVG를 남기거나 직전 스윙을 종가로 돌파
    4) 이후 종가가 OB 반대편을 넘어 무효화되지 않음
    """
    cs = _candles(data)
    if len(cs) < 5:
        return []
    sw = swings or find_swings(cs)
    fvg_mid_idxs = {z["idx"] for z in detect_fvg_zones(cs)}
    obs = []
    for i in range(1, len(cs)):
        prev, disp = cs[i - 1], cs[i]
        bull = disp["close"] > disp["open"] and prev["close"] < prev["open"]
        bear = disp["close"] < disp["open"] and prev["close"] > prev["open"]
        if not (bull or bear):
            continue
        bodies = [abs(x["close"] - x["open"]) for x in cs[max(0, i - 10):i]]
        med = median(bodies) if bodies else 0
        body = abs(disp["close"] - disp["open"])
        engulfs = (disp["close"] >= prev["high"] if bull
                   else disp["close"] <= prev["low"])
        cond2 = med > 0 and body >= 1.5 * med and engulfs
        swing_break = any(
            (s["idx"] < i and disp["close"] > s["price"]) if bull else
            (s["idx"] < i and disp["close"] < s["price"])
            for s in (sw["highs"] if bull else sw["lows"]))
        cond3 = (i in fvg_mid_idxs) or swing_break
        invalidated = any(
            (x["close"] < prev["low"]) if bull else (x["close"] > prev["high"])
            for x in cs[i + 1:])
        conditions = {"opposite_candle": True, "displacement": bool(cond2),
                      "fvg_or_break": bool(cond3), "not_invalidated": not invalidated}
        if all(conditions.values()):
            obs.append({"idx": i - 1, "time": prev["time"],
                        "direction": "bull" if bull else "bear",
                        "bottom": prev["low"], "top": prev["high"],
                        "conditions": conditions})
    return obs


# ── Premium/Discount · OTE ─────────────────────────────────────────────
def calc_pd_ote(data: Any, price: Optional[float] = None,
                lookback: int = 60) -> dict:
    """최근 구간 고저 기준 프리미엄/디스카운트와 OTE(0.62~0.79) 구간."""
    cs = _candles(data)
    if not cs:
        return {"active": False}
    window = cs[-lookback:]
    hi = max(c["high"] for c in window)
    lo = min(c["low"] for c in window)
    rng = hi - lo
    if rng <= 0:
        return {"active": False}
    px = float(price) if price is not None else cs[-1]["close"]
    pos = (px - lo) / rng  # 0=저점, 1=고점
    return {
        "active": True, "range_high": hi, "range_low": lo,
        "equilibrium": (hi + lo) / 2, "price": px, "position": round(pos, 4),
        "zone": "premium" if pos > 0.5 else "discount" if pos < 0.5 else "equilibrium",
        # 상승 되돌림 OTE: 고점에서 62~79% 되돌린 자리
        "ote_bull": [hi - 0.79 * rng, hi - 0.62 * rng],
        "ote_bear": [lo + 0.62 * rng, lo + 0.79 * rng],
        "in_ote_bull": hi - 0.79 * rng <= px <= hi - 0.62 * rng,
        "in_ote_bear": lo + 0.62 * rng <= px <= lo + 0.79 * rng,
    }


# ── 모듈 점수 ───────────────────────────────────────────────────────────
def score_chabun_row(row: Optional[dict], ict_dir: str) -> tuple:
    """chabun_radar_last.json 실제 키 매핑 (없으면 active=False). 만점 20."""
    if not row:
        return (False, 0, "none")
    wt = str(row.get("weekly_trend", "")).upper()
    ema20, ema60, rsi = row.get("ema20"), row.get("ema60"), row.get("rsi")
    pts, c_dir = 0, "neutral"
    if wt == "UP":
        pts += 10
        c_dir = "bull"
    elif wt == "DOWN":
        c_dir = "bear"
    if ema20 is not None and ema60 is not None and ema20 > ema60:
        pts += 5
    if rsi is not None and 40 <= rsi <= 65:
        pts += 5
    if ict_dir == "bear" and c_dir == "neutral":
        pts = max(0, pts - 5)
    return (True, pts, c_dir)


def score_kobong_row(row: Optional[dict]) -> tuple:
    """signals에 [코봉] 태그가 있을 때만 참여(active), 없으면 분모 제외."""
    signals = (row or {}).get("signals") or []
    if any("[코봉]" in str(s) for s in signals):
        return (True, MODULE_WEIGHTS["kobong"], "bull")
    return (False, 0, "none")


def score_ema_row(row: Optional[dict]) -> tuple:
    """EMA 모듈(만점 10): ema20>ema60 이고 가격이 ema20 위면 만점."""
    if not row or row.get("ema20") is None or row.get("ema60") is None:
        return (False, 0, "none")
    pts = 0
    if row["ema20"] > row["ema60"]:
        pts += 6
    if row.get("price") is not None and row["price"] > row["ema20"]:
        pts += 4
    return (True, pts, "bull" if pts >= 6 else "bear" if pts == 0 else "neutral")


def compute_confluence(modules: dict, conflict: bool = False) -> dict:
    """가용 가중치 정규화. modules: {이름: (active, score, max_w)}.

    미참여 모듈은 분모에서 빠진다. 참여 2개 미만이면 판정 유보.
    ICT와 차분 방향 정면 반대(conflict)면 -10 + CONFLICT 배지.
    """
    active = {k: v for k, v in modules.items() if v[0]}
    denom = sum(v[2] for v in active.values())
    coverage = f"{len(active)}/5"
    if len(active) < 2 or denom == 0:
        return {"score": None, "coverage": coverage,
                "coverage_label": f"{coverage} 모듈", "badge": "LOW_COVERAGE",
                "conflict": False, "verdict": "판정 유보", "active_modules": sorted(active)}
    raw = sum(min(v[1], v[2]) for v in active.values())
    norm = round(raw / denom * 100) - (10 if conflict else 0)
    score = max(0, min(100, norm))
    verdict = ("강세 합의(참고)" if score >= 70 else
               "혼조/관망" if score >= 45 else "주의/약세")
    return {"score": score, "coverage": coverage,
            "coverage_label": f"{coverage} 모듈",
            "badge": "CONFLICT" if conflict else "OK",
            "conflict": bool(conflict), "verdict": verdict,
            "active_modules": sorted(active)}


def _ict_score(direction: str, breaks: list, sweeps: list,
               fvgs: list, obs: list, pd: dict) -> int:
    """ICT 모듈 점수(만점 35): 구조 12 + 스윕 6 + FVG 7 + OB 6 + PD 4."""
    if direction == "neutral":
        return 0
    pts = 0
    if breaks and breaks[-1]["direction"] == direction:
        pts += 12
    want_sweep = "sell_side" if direction == "bull" else "buy_side"
    if any(s["side"] == want_sweep for s in sweeps[-3:]):
        pts += 6
    if any(z["direction"] == direction and z["status"] in ("unfilled", "partial")
           for z in fvgs[-5:]):
        pts += 7
    if any(o["direction"] == direction for o in obs[-3:]):
        pts += 6
    if pd.get("active") and ((direction == "bull" and pd["zone"] == "discount")
                              or (direction == "bear" and pd["zone"] == "premium")):
        pts += 4
    return pts


def kst_session_clock(now_kst: Any = None) -> dict:
    """1d/1wk 차트 밖 상단 배지용 KST 세션 시계(킬존 박스 대체)."""
    from datetime import datetime, timedelta, timezone
    kst = timezone(timedelta(hours=9))
    now = now_kst or datetime.now(kst)
    sessions = [("아시아", 9, 16), ("런던", 16, 21), ("뉴욕AM", 21, 24),
                ("뉴욕PM", 0, 5)]
    hour = now.hour
    current = next((name for name, a, b in sessions if a <= hour < b), "아시아")
    return {"current_session": current, "kst_hour": hour}


# ── 스냅샷 ──────────────────────────────────────────────────────────────
def build_ict_snapshot(data: Any, chabun_row: Optional[dict] = None,
                       symbol: Optional[str] = None, timeframe: str = "1d",
                       tg4: Optional[tuple] = None) -> dict:
    """종목 하나의 ICT 스냅샷 JSON. 실주문·알림 없음, 참고 표시 전용."""
    cs = _candles(data)
    if not _flag_on():
        return {"symbol": symbol, "active": False, "badge": "OFF",
                "score": None, "read_only": True}
    if len(cs) < 10:
        return {"symbol": symbol, "active": False, "badge": "LOW_COVERAGE",
                "score": None, "candles": len(cs), "read_only": True}
    sw = find_swings(cs)
    breaks = detect_structure_breaks(cs, sw)
    sweeps = detect_sweeps(cs, sw)
    fvgs = detect_fvg_zones(cs)
    obs = detect_order_blocks(cs, sw)
    pd = calc_pd_ote(cs)
    direction = breaks[-1]["direction"] if breaks else _trend(sw)
    ict_pts = _ict_score(direction, breaks, sweeps, fvgs, obs, pd)
    chabun = score_chabun_row(chabun_row, direction)
    kobong = score_kobong_row(chabun_row)
    ema = score_ema_row(chabun_row)
    modules = {
        "ict": (True, ict_pts, MODULE_WEIGHTS["ict"]),
        "tg4": (bool(tg4 and tg4[0]), int(tg4[1]) if tg4 else 0,
                MODULE_WEIGHTS["tg4"]),
        "chabun": (chabun[0], chabun[1], MODULE_WEIGHTS["chabun"]),
        "kobong": (kobong[0], kobong[1], MODULE_WEIGHTS["kobong"]),
        "ema": (ema[0], ema[1], MODULE_WEIGHTS["ema"]),
    }
    conflict = (direction in ("bull", "bear") and chabun[2] in ("bull", "bear")
                and direction != chabun[2])
    confluence = compute_confluence(modules, conflict)
    return {
        "symbol": symbol, "timeframe": timeframe, "active": True,
        "read_only": True, "candles": len(cs), "direction": direction,
        "last_close": cs[-1]["close"],
        "swings": {"highs": sw["highs"][-4:], "lows": sw["lows"][-4:]},
        "structure_breaks": breaks[-4:], "sweeps": sweeps[-4:],
        "liquidity_pools": liquidity_pools(cs, sw),
        "fvg_zones": [z for z in fvgs if z["status"] in ("unfilled", "partial")][-5:],
        "order_blocks": obs[-3:], "pd_ote": pd,
        # 1d/1wk는 킬존 박스 없음, 세션 시계 배지만 (정본 스펙)
        "killzones": [] if timeframe in ("1d", "1wk") else None,
        "kst_session_clock": kst_session_clock(),
        "modules": {k: {"active": v[0], "score": v[1], "max": v[2]}
                    for k, v in modules.items()},
        "confluence": confluence,
        "score": confluence["score"], "badge": confluence["badge"],
        "coverage_label": confluence["coverage_label"],
        "verdict": confluence["verdict"],
    }
