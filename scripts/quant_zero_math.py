#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""quant_zero_math.py — 깃밥 퀀트 3종의 핵심 수식만 얇게 흡수한 0토큰 순수 계산 모듈.

261221-QUANT1. 외부 퀀트 프레임워크를 통째로 설치하지 않고, 실제로 쓰는 계산만 모았다.
  * calc_kelly       켈리 비중 (승률 p, 손익비 b)
  * atr_stop         ATR 기반 변동성 손절선
  * max_drawdown     MDD (최대낙폭)
  * sharpe           샤프 지수 (연율화 옵션)
  * position_size    포지션 수량 (위험예산 / 손절폭)

원칙
  - **룩어헤드 바이어스 금지**: 시점 t 판단에는 t 까지의 값만 넣는다. 이 모듈은 미래 값을
    스스로 만들지 않으며, 호출하는 쪽이 넘긴 배열을 그대로 믿는다. 백테스트에서
    `prices[i+1:]` 같은 조각을 인자로 넣지 말 것 — 그건 미래 참조다.
  - **금융 수치 정밀도**: 결과는 모두 `round_half_up()` 으로 반올림한다(파이썬 기본
    round() 는 은행가 반올림이라 2.5 → 2 가 되어 금액이 1원 어긋난다).
  - **즉시 OFF**: 환경변수 `QUANT_MATH=0` 이면 `enabled()` 가 False. 호출부는 그때 기존
    단순 계산으로 돌아가면 된다.
  - **Decimal 가드레일(261227)**: `INVEST_DECIMAL_GUARD_V1=0` 이면 금액·수익률·세율 계산이
    기존 float 계산으로 돌아간다(기본 켜짐).

사용법
  import quant_zero_math as q
  q.calc_kelly(0.55, 1.5)          # 0.25 (= 25%)
  q.position_size(10_000_000, 0.02, entry=70000, stop=66500)
"""
from __future__ import annotations

import io
import json
import math
import os
from decimal import Decimal, ROUND_HALF_UP

__all__ = [
    "enabled", "round_half_up",
    "calc_kelly", "atr", "atr_stop",
    "max_drawdown", "sharpe", "position_size",
    "sma", "ema_series", "kojro_stage",  # 261221-ICT-EXT1 고지로
    "score_4pillars", "grade_shadow_log",  # 261222-INVEST-016 4기둥·복기채점
    "shadow_price_lookup", "grade_shadow_file",
    # 261227 INVEST_DECIMAL_GUARD_V1 — 금액·수익률·세율 Decimal 가드레일
    "guard_enabled", "to_decimal", "dec_pct_change", "dec_tax_of", "dec_net_return_pct",
    "dec_weight_pct", "dec_share_pct", "dec_avg", "dec_won", "dec_ratio",
]


def enabled() -> bool:
    """QUANT_MATH=0 이면 꺼짐. 그 외(미설정 포함)는 켜짐."""
    return os.environ.get("QUANT_MATH", "1").strip() not in ("0", "false", "False", "off")


def round_half_up(x: float, digits: int = 4) -> float:
    """사사오입 반올림. 금액·비중 계산에서 round() 대신 쓴다.

    261227 INVEST_DECIMAL_GUARD_V1: 가드레일이 켜져 있으면 Decimal 가드레일 경로로 같은
    반올림을 한다(값은 기존과 같다). INVEST_DECIMAL_GUARD_V1=0 이면 기존 코드 그대로.
    """
    if guard_enabled():
        d = to_decimal(x)
        if d is not None:
            return _dec_round(d, digits)
    q = Decimal(1).scaleb(-digits)
    return float(Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP))


# ---------------------------------------------------------------- 261227 Decimal 가드레일
# 금액(원)·수익률(%)·세율(%) 핵심 계산부는 float 이진 잔차(0.3-0.1=0.1999…)와 은행가 반올림
# (round(2.5)=2)을 피하도록 decimal.Decimal + ROUND_HALF_UP 으로 계산한다.
#   * 롤백: 환경변수 INVEST_DECIMAL_GUARD_V1=0 이면 각 함수가 기존 float 계산으로 돌아간다.
#   * 원칙: 읽기 전용 계산만(주문·매매 호출 없음). 값이 없거나 수가 아니면 0을 지어내지 않고 None.

def guard_enabled() -> bool:
    """INVEST_DECIMAL_GUARD_V1=0 이면 꺼짐(롤백). 그 외(미설정 포함)는 켜짐."""
    return os.environ.get("INVEST_DECIMAL_GUARD_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def to_decimal(x):
    """bool·None·NaN·inf·깨진 문자열은 None. 수는 Decimal(str(float)) 로 이진 잔차를 막는다."""
    if x is None or isinstance(x, bool):
        return None
    try:
        if isinstance(x, Decimal):
            d = x
        else:
            f = float(x)
            if not math.isfinite(f):
                return None
            d = Decimal(str(f))
        return d if d.is_finite() else None
    except Exception:
        return None


def _dec_round(d, digits: int = 4) -> float:
    return float(d.quantize(Decimal(1).scaleb(-int(digits)), rounding=ROUND_HALF_UP))


def dec_pct_change(cur, prev, digits: int = 4):
    """수익률(%) = (cur − prev) / prev × 100. prev<=0 이면 None. 가드 OFF 면 기존 float 그대로."""
    if not guard_enabled():
        try:
            prev_f, cur_f = float(prev), float(cur)
        except Exception:
            return None
        if prev_f <= 0:
            return None
        r = (cur_f - prev_f) / prev_f * 100.0
        return r if math.isfinite(r) else None
    dc, dp = to_decimal(cur), to_decimal(prev)
    if dc is None or dp is None or dp <= 0:
        return None
    return _dec_round((dc - dp) / dp * Decimal(100), digits)


def dec_tax_of(raw_pct, tax_pct, digits: int = 4) -> float:
    """양수 수익에만 세율(%)을 적용한 세금(수익률 %p). 손실이면 0."""
    if not guard_enabled():
        try:
            return max(0.0, float(raw_pct)) * float(tax_pct) / 100.0
        except Exception:
            return 0.0
    d, t = to_decimal(raw_pct), to_decimal(tax_pct)
    if d is None or t is None or d <= 0 or t <= 0:
        return 0.0
    return _dec_round(d * t / Decimal(100), digits)


def dec_net_return_pct(entry, exit_price, fee_pct: float = 0.0, tax_pct: float = 0.0, digits: int = 2):
    """세후 수익률(%) = (exit−entry)/entry×100 − 왕복수수료(%) − (양수 수익 × 세율%)."""
    if not guard_enabled():
        try:
            e, x = float(entry), float(exit_price)
        except Exception:
            return None
        if e <= 0:
            return None
        raw = (x - e) / e * 100.0
        net = raw - float(fee_pct) - (max(0.0, raw) * float(tax_pct) / 100.0)
        return round_half_up(net, digits) if math.isfinite(net) else None
    de, dx = to_decimal(entry), to_decimal(exit_price)
    if de is None or dx is None or de <= 0:
        return None
    raw = (dx - de) / de * Decimal(100)
    fee = to_decimal(fee_pct) or Decimal(0)
    tax = to_decimal(tax_pct) or Decimal(0)
    net = raw - fee - (raw if raw > 0 else Decimal(0)) * tax / Decimal(100)
    return _dec_round(net, digits)


def dec_weight_pct(value, total, digits: int = 2):
    """비중(%) = value / total × 100. total<=0 이면 None."""
    if not guard_enabled():
        try:
            v, t = float(value), float(total)
        except Exception:
            return None
        return (v / t * 100.0) if t > 0 else None
    dv, dt = to_decimal(value), to_decimal(total)
    if dv is None or dt is None or dt <= 0:
        return None
    return _dec_round(dv / dt * Decimal(100), digits)


def dec_share_pct(part, total, digits: int = 1) -> float:
    """개수 비율(%) = part / total × 100. total<=0 이면 0.0."""
    if not guard_enabled():
        try:
            return (float(part) / float(total) * 100.0) if total else 0.0
        except Exception:
            return 0.0
    dp, dt = to_decimal(part), to_decimal(total)
    if dp is None or dt is None or dt <= 0:
        return 0.0
    return _dec_round(dp / dt * Decimal(100), digits)


def dec_avg(values, digits: int = 2):
    """유효한 수만의 평균. 없으면 None. 합계·나눗셈 모두 Decimal. 가드 OFF 면 기존 float 평균."""
    xs = [d for d in (to_decimal(v) for v in (values or [])) if d is not None]
    if not xs:
        return None
    if not guard_enabled():
        return round(sum(float(x) for x in xs) / len(xs), digits)
    return _dec_round(sum(xs, Decimal(0)) / Decimal(len(xs)), digits)


def dec_won(n) -> str:
    """원 단위 금액 표기. Decimal ROUND_HALF_UP (2.5 → 3원). 가드 OFF 면 기존 int(round(float))."""
    if not guard_enabled():
        return f"{int(round(float(n))):,}원"
    d = to_decimal(n)
    if d is None:
        raise ValueError("금액이 수가 아닙니다")
    return f"{int(d.quantize(Decimal(1), rounding=ROUND_HALF_UP)):,}원"


def dec_ratio(a, b, digits: int = 4):
    """비율 a / b. b<=0 이면 None."""
    if not guard_enabled():
        try:
            return float(a) / float(b)
        except Exception:
            return None
    da, db = to_decimal(a), to_decimal(b)
    if da is None or db is None or db <= 0:
        return None
    return _dec_round(da / db, digits)


# ---------------------------------------------------------------- 켈리
def calc_kelly(p: float, b: float, cap: float = 1.0) -> float:
    """켈리 비중 f* = (p*b - (1-p)) / b.

    p = 승률(0~1), b = 손익비(이기면 +b, 지면 -1).
    f* 가 0 이하면 '베팅하지 않음'이므로 0.0 을 돌려준다(음수 비중은 의미 없음).
    cap 으로 상한을 둔다(전액 베팅은 실무에서 위험 — 기본 1.0).
    """
    if not (0.0 <= p <= 1.0):
        raise ValueError("p(승률)는 0~1 사이여야 합니다")
    if b <= 0:
        raise ValueError("b(손익비)는 0보다 커야 합니다")
    if guard_enabled():
        dp, db = to_decimal(p), to_decimal(b)
        dc = to_decimal(cap)
        dc = dc if dc is not None else Decimal(1)
        f = (dp * db - (Decimal(1) - dp)) / db
        if f < 0:
            f = Decimal(0)
        if f > dc:
            f = dc
        return _dec_round(f, 6)
    f = (p * b - (1.0 - p)) / b
    return round_half_up(max(0.0, min(f, cap)), 6)


# ---------------------------------------------------------------- ATR
def atr(highs, lows, closes, period: int = 14) -> float:
    """평균진폭(ATR). 가장 최근 period 개 봉의 TR 평균.

    TR = max(고가-저가, |고가-전일종가|, |저가-전일종가|)
    **넘긴 배열의 마지막 값이 '지금'** 이다. 미래 봉을 넣지 말 것.
    """
    n = len(closes)
    if n < 2:
        raise ValueError("ATR 은 최소 2개 봉이 필요합니다")
    if not (len(highs) == len(lows) == n):
        raise ValueError("highs/lows/closes 길이가 같아야 합니다")
    start = max(1, n - max(1, period))
    trs = []
    for i in range(start, n):
        pc = closes[i - 1]
        trs.append(max(highs[i] - lows[i], abs(highs[i] - pc), abs(lows[i] - pc)))
    return round_half_up(sum(trs) / len(trs), 6)


def atr_stop(entry: float, atr_value: float, mult: float = 2.0, side: str = "long") -> float:
    """ATR 변동성 손절선. long 이면 entry - mult*ATR, short 이면 entry + mult*ATR."""
    if entry <= 0 or atr_value < 0:
        raise ValueError("entry 는 양수, atr 은 0 이상이어야 합니다")
    if side == "long":
        return round_half_up(entry - mult * atr_value, 4)
    if side == "short":
        return round_half_up(entry + mult * atr_value, 4)
    raise ValueError("side 는 'long' 또는 'short'")


# ---------------------------------------------------------------- 성과 지표
def max_drawdown(equity) -> float:
    """최대낙폭(MDD). 0~1 비율(양수). 0.23 = 고점 대비 23% 빠진 적 있음."""
    if guard_enabled():
        peak = None
        mdd = Decimal(0)
        for v in equity:
            dv = to_decimal(v)
            if dv is None:
                continue
            if peak is None or dv > peak:
                peak = dv
            if peak and peak > 0:
                dd = (peak - dv) / peak
                if dd > mdd:
                    mdd = dd
        return _dec_round(mdd, 6)
    peak = None
    mdd = 0.0
    for v in equity:
        if peak is None or v > peak:
            peak = v
        if peak and peak > 0:
            dd = (peak - v) / peak
            if dd > mdd:
                mdd = dd
    return round_half_up(mdd, 6)


def sharpe(returns, rf: float = 0.0, periods_per_year: int = 252) -> float:
    """샤프 지수 = (평균초과수익 / 표준편차) * sqrt(연간기간수).

    returns 는 **기간별 수익률**(0.01 = 1%). rf 는 같은 기간 기준 무위험수익률.
    표준편차가 0이면 0.0.
    """
    xs = [float(r) - rf for r in returns]
    if len(xs) < 2:
        return 0.0
    m = sum(xs) / len(xs)
    var = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
    sd = math.sqrt(var)
    if sd == 0:
        return 0.0
    return round_half_up((m / sd) * math.sqrt(periods_per_year), 4)


# ---------------------------------------------------------------- 포지션 사이징
def position_size(equity: float, risk_pct: float, entry: float, stop: float) -> dict:
    """위험예산 기반 수량.

    equity = 총자본, risk_pct = 1회 매매 허용 손실 비율(0.02 = 2%),
    entry/stop = 진입가·손절가. 1주당 위험 = |entry - stop|.
    돌려주는 것: {qty, risk_amount, per_share_risk, notional, pct_of_equity}
    """
    if equity <= 0:
        raise ValueError("equity 는 양수여야 합니다")
    if not (0 < risk_pct <= 1):
        raise ValueError("risk_pct 는 0 초과 1 이하")
    per = abs(entry - stop)
    if per <= 0:
        raise ValueError("entry 와 stop 이 같으면 수량을 정할 수 없습니다")
    if guard_enabled():
        de, dr = to_decimal(equity), to_decimal(risk_pct)
        dent, dst = to_decimal(entry), to_decimal(stop)
        dper = abs(dent - dst)
        risk_amount = de * dr
        qty = int(risk_amount // dper)
        notional = Decimal(qty) * dent
        return {
            "qty": qty,
            "risk_amount": _dec_round(risk_amount, 2),
            "per_share_risk": _dec_round(dper, 4),
            "notional": _dec_round(notional, 2),
            "pct_of_equity": _dec_round(notional / de, 4) if de else 0.0,
        }
    risk_amount = equity * risk_pct
    qty = int(risk_amount // per)
    notional = qty * entry
    return {
        "qty": qty,
        "risk_amount": round_half_up(risk_amount, 2),
        "per_share_risk": round_half_up(per, 4),
        "notional": round_half_up(notional, 2),
        "pct_of_equity": round_half_up(notional / equity, 4) if equity else 0.0,
    }


# ---------------------------------------------------------------- 고지로 5·20·40·200
# 261221-ICT-EXT1: 고지로 강사《이동평균선 투자법》5·20·40·200 6스테이지 대순환을
# 0토큰 순수 계산으로 흡수. 아래 판별은 이 모듈의 운용 정의다(책 문장 복제 아님).
#   1 상승전환: 5>20, 20<=40 (단기가 중기를 막 넘음)
#   2 상승정배열: 5>20>40 이고 종가>200
#   3 상승확산: 정배열 + (5-40)/40 간격이 큼(>=8%) — 과열·이격 주의
#   4 하락전환: 5<20, 20>=40
#   5 하락역배열: 5<20<40 이고 종가<200
#   6 바닥수렴: 역배열이나 선 간격이 좁게 수렴((40-5)/40<=2%) — 전환 대기
# 함께 주는 실전 필터: 200일선 위 + 20~50EMA 눌림 + 횡보 휩쏘 필터.

def sma(values, period: int):
    """단순이동평균(마지막 period 개). 부족하면 None."""
    xs = [float(v) for v in values]
    if period <= 0 or len(xs) < period:
        return None
    return round_half_up(sum(xs[-period:]) / period, 6)


def ema_series(values, period: int) -> list:
    """EMA 전체 시계열(첫 값=첫 종가로 시드). 룩어헤드 없음."""
    xs = [float(v) for v in values]
    if not xs or period <= 0:
        return []
    k = 2.0 / (period + 1)
    out = [xs[0]]
    for v in xs[1:]:
        out.append(out[-1] + k * (v - out[-1]))
    return out


def kojro_stage(closes) -> dict:
    """고지로 5·20·40·200 6스테이지 판별 + 실전 필터 3종.

    반환: {stage(1~6|None), label, ma5/20/40/200, spread_pct(선 간격 확산/수렴),
           above_200, ema_pullback(20~50EMA 눌림), whipsaw_ok(횡보 휩쏘 아님)}
    200개 미만이면 stage=None(LOW_COVERAGE) — 없는 값을 0으로 만들지 않는다.
    """
    xs = [float(v) for v in closes]
    ma5, ma20, ma40, ma200 = sma(xs, 5), sma(xs, 20), sma(xs, 40), sma(xs, 200)
    if ma200 is None or ma40 in (None, 0):
        return {"stage": None, "label": "LOW_COVERAGE", "ma5": ma5, "ma20": ma20,
                "ma40": ma40, "ma200": ma200, "spread_pct": None,
                "above_200": None, "ema_pullback": False, "whipsaw_ok": False}
    px = xs[-1]
    spread = (ma5 - ma40) / ma40 * 100  # + 확산(정배열) / - 역배열, 0 근처 수렴
    if abs(spread) <= 0.5:
        stage, label = 6, "수렴·혼조(방향 대기)"
    elif ma5 > ma20 > ma40 and spread >= 8:
        stage, label = 3, "상승확산(과열·이격 주의)"
    elif ma5 > ma20 > ma40 and px > ma200:
        stage, label = 2, "상승정배열"
    elif ma5 > ma20 and ma20 <= ma40:
        stage, label = 1, "상승전환"
    elif ma5 < ma20 < ma40 and abs(spread) <= 2:
        stage, label = 6, "바닥수렴(전환 대기)"
    elif ma5 < ma20 < ma40 and px < ma200:
        stage, label = 5, "하락역배열"
    elif ma5 < ma20 and ma20 >= ma40:
        stage, label = 4, "하락전환"
    elif ma5 > ma20 > ma40:
        stage, label = 2, "상승정배열(200 아래)"
    else:
        stage, label = 6, "수렴·혼조"
    # 20~50EMA 눌림: 종가가 EMA20 아래~EMA50 위 밴드 안(추세 속 눌림 자리)
    ema20 = ema_series(xs, 20)[-1]
    ema50 = ema_series(xs, 50)[-1]
    pullback = bool(ema50 <= px <= ema20 * 1.01 and ema20 > ema50)
    # 횡보 휩쏘 필터: 최근 20봉 종가가 MA20을 4회 이상 교차하면 휩쏘로 보고 제외
    crosses = 0
    for i in range(max(20, len(xs) - 20), len(xs)):
        m_now, m_prev = sma(xs[:i + 1], 20), sma(xs[:i], 20)
        if m_now is None or m_prev is None:
            continue
        if (xs[i] - m_now) * (xs[i - 1] - m_prev) < 0:
            crosses += 1
    return {"stage": stage, "label": label,
            "ma5": ma5, "ma20": ma20, "ma40": ma40, "ma200": ma200,
            "spread_pct": round_half_up(spread, 2),
            "above_200": bool(px > ma200),
            "ema_pullback": pullback,
            "whipsaw_ok": bool(crosses < 4), "ma20_crosses_20d": crosses}



# ---------------------------------------------------------------- 4기둥 (261222-INVEST-016)
def score_4pillars(closes, indicators=None, tg_rules=None, fee_bps: float = 25.0) -> dict:
    """4기둥 100점 점수(추세·자리·타이밍·노하우 각 25점 상한) + BRAKE_1S + STALE.

    설계서: 공유/제미나이_함/REPLY_2026-12-22_32번_..._심층설계.md
    - PILLAR4_FULL_V1=0 이면 기존 3/4 점수로 즉시 롤백(legacy_3of4).
    - closes 는 '지금'까지의 종가만 넘긴다(룩어헤드 금지). 200봉 미만이면 INSUFFICIENT_DATA.
    - indicators: ichimoku_above_cloud, ict_mss_bull, in_golden_or_ote, near_fvg_or_ob,
      near_support, bb_squeeze_turn, macd_bull, rsi, stale(True 면 prices.db 낡음)
    - tg_rules: score(0~25), taboo_hit(True 면 금기 문장 적중)
    """
    if os.environ.get("PILLAR4_FULL_V1", "1").strip() in ("0", "false", "False", "off"):
        return {"enabled": False, "mode": "legacy_3of4"}
    ind = indicators or {}
    tg = tg_rules or {}
    xs = [float(v) for v in (closes or [])]
    if len(xs) < 200:
        return {"enabled": True, "score": 0, "status": "INSUFFICIENT_DATA",
                "pillars": [0, 0, 0, 0], "brake_1s": True, "read_only": True,
                "reason": "200봉 미만(%d)" % len(xs)}
    s5, s20, s40, s200 = sma(xs, 5), sma(xs, 20), sma(xs, 40), sma(xs, 200)
    p1 = 0
    if s5 > s20 > s40:
        p1 += 12
    if xs[-1] > s200:
        p1 += 6
    if ind.get("ichimoku_above_cloud"):
        p1 += 4
    if ind.get("ict_mss_bull"):
        p1 += 3
    p2 = ((10 if ind.get("in_golden_or_ote") else 0)
          + (8 if ind.get("near_fvg_or_ob") else 0)
          + (7 if ind.get("near_support") else 0))
    rsi = float(ind.get("rsi", 50))
    p3 = ((8 if ind.get("bb_squeeze_turn") else 0)
          + (9 if 35 <= rsi <= 65 else 0)
          + (8 if ind.get("macd_bull") else 0))
    try:
        p4 = min(25, max(0, int(tg.get("score", 0))))
    except (TypeError, ValueError):
        p4 = 0
    total = int(min(100, p1 + p2 + p3 + p4))
    stale = bool(ind.get("stale"))
    brake = bool(rsi >= 70 or tg.get("taboo_hit") or stale)
    if brake:
        status = "BRAKE_1S"
    elif total >= 65:
        status = "WATCH"
    elif total >= 30:
        status = "CONFLICT"
    else:
        status = "WAIT"
    return {"enabled": True, "score": total, "pillars": [p1, p2, p3, p4],
            "status": status, "brake_1s": brake, "stale": stale, "rsi": rsi,
            "fee_bps": fee_bps, "read_only": True}


# ---------------------------------------------------------------- 복기 채점 (261222-INVEST-016)
def grade_shadow_log(log_path: str, price_lookup_fn, roundtrip_fee_pct: float = 0.25,
                     tax_pct: float = 0.0) -> dict:
    """invest_shadow_log.jsonl 을 3·7·30일 뒤 세후·수수료 기준으로 채점.

    - SHADOW_GRADE_V1=0 이면 즉시 롤백({"enabled": False}).
    - 로그 한 줄은 {ts|date, symbols:[{name|symbol, price}]} 또는
      {date, symbol, price} 두 모양을 모두 받는다.
    - price_lookup_fn(symbol, date_str, days) -> 그 날 종가 또는 None.
    - 수익률 = (미래가-진입가)/진입가*100 - 왕복수수료 - (양수 수익*세율).
    """
    if os.environ.get("SHADOW_GRADE_V1", "1").strip() in ("0", "false", "False", "off"):
        return {"enabled": False}
    if not log_path or not os.path.exists(log_path):
        return {"enabled": True, "graded": 0, "status": "no_log"}
    stats = {"3d": [], "7d": [], "30d": []}
    rows = 0
    with open(log_path, encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            date = str(row.get("date") or str(row.get("ts", ""))[:10])
            picks = []
            if isinstance(row.get("symbols"), list):
                for s in row["symbols"]:
                    picks.append((s.get("symbol") or s.get("name"), s.get("price")))
            elif isinstance(row.get("items"), list):
                for s in row["items"]:
                    picks.append((s.get("symbol") or s.get("name"), s.get("close") or s.get("price")))
            elif row.get("symbol"):
                picks.append((row.get("symbol"), row.get("price")))
            for sym, px in picks:
                try:
                    px = float(px)
                except (TypeError, ValueError):
                    continue
                if not sym or px <= 0 or not date:
                    continue
                rows += 1
                for horizon, days in (("3d", 3), ("7d", 7), ("30d", 30)):
                    fut = price_lookup_fn(sym, date, days)
                    if fut is None:
                        continue
                    # 261227 INVEST_DECIMAL_GUARD_V1: 수익률·수수료·세율을 Decimal 로 (롤백=기존 float)
                    net = dec_net_return_pct(px, fut, roundtrip_fee_pct, tax_pct, 2)
                    if net is None:
                        continue
                    stats[horizon].append(net)
    out = {"enabled": True, "rows": rows, "graded": sum(len(v) for v in stats.values())}
    for k, v in stats.items():
        if v:
            out[k] = {"n": len(v),
                      "avg_net_pct": dec_avg(v, 2) if guard_enabled() else round_half_up(sum(v) / len(v), 2),
                      "win_rate": dec_share_pct(sum(1 for x in v if x > 0), len(v), 1) if guard_enabled() else round_half_up(sum(1 for x in v if x > 0) / len(v) * 100, 1)}
    if not out["graded"]:
        out["status"] = "no_price_yet"
    return out


# shadow_log 의 한글 종목 이름 → prices.db 심볼 (2026-12-22 기록 기준)
SHADOW_NAME_TO_SYMBOL = {
    "엔비디아": "NVDA", "테슬라": "TSLA", "구글": "GOOGL", "비트코인": "BTC-USD",
    "현대차": "005380.KS", "삼성전자": "005930.KS", "애플": "AAPL", "마이크로소프트": "MSFT",
    "TQQQ": "TQQQ", "나스닥": "QQQ", "S&P500": "SPY",
}


# ---------------------------------------------------------------- prices.db 조회 + CLI
def shadow_price_lookup(db_path: str = None):
    """prices.db(ohlc) 에서 (symbol, 기준일, 일수) 뒤 종가를 찾는 함수를 만든다.

    날짜가 정확히 없으면 그 뒤 가장 가까운(≤ +3일) 봉 종가를 쓴다. 없으면 None.
    """
    import sqlite3

    def _hermes_dir():
        if os.environ.get("HERMES_HOME"):
            return os.environ["HERMES_HOME"]
        cand = os.path.expanduser("~/.hermes")
        if os.path.exists(os.path.join(cand, "data/prices.db")) or os.path.exists(os.path.join(cand, "state")):
            return cand
        return "/home/fred9303/.hermes"

    path = db_path or os.path.join(_hermes_dir(), "data/prices.db")

    def _lookup(symbol, date_str, days):
        symbol = SHADOW_NAME_TO_SYMBOL.get(str(symbol), str(symbol))
        try:
            con = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=5)
        except Exception:
            return None
        try:
            row = con.execute(
                "SELECT date, close FROM ohlc WHERE symbol=? AND date>=? ORDER BY date LIMIT 1",
                (str(symbol), str(date_str)),
            ).fetchone()
            if not row:
                return None
            # date_str 로부터 days 일 뒤에 가장 가까운 봉
            import datetime as _dt
            try:
                d0 = _dt.date.fromisoformat(str(date_str)[:10])
            except ValueError:
                return None
            want = (d0 + _dt.timedelta(days=int(days))).isoformat()
            r2 = con.execute(
                "SELECT date, close FROM ohlc WHERE symbol=? AND date>=? ORDER BY date LIMIT 1",
                (str(symbol), want),
            ).fetchone()
            if not r2:
                return None
            return r2[1]
        except Exception:
            return None
        finally:
            con.close()

    return _lookup


def grade_shadow_file(log_path: str = None, db_path: str = None,
                      roundtrip_fee_pct: float = 0.25, tax_pct: float = 0.0) -> dict:
    """invest_shadow_log.jsonl 을 prices.db 로 3·7·30일 세후 채점한다(읽기 전용)."""
    base = os.environ.get("HERMES_HOME") or (
        os.path.expanduser("~/.hermes")
        if os.path.exists(os.path.expanduser("~/.hermes/state/invest_shadow_log.jsonl"))
        else "/home/fred9303/.hermes"
    )
    lp = log_path or os.path.join(base, "state/invest_shadow_log.jsonl")
    return grade_shadow_log(lp, shadow_price_lookup(db_path), roundtrip_fee_pct, tax_pct)

if __name__ == "__main__":
    print("enabled:", enabled())
    print("kelly(0.55,1.5):", calc_kelly(0.55, 1.5))
    print("atr:", atr([110, 112, 115], [105, 108, 110], [108, 110, 113]))
    print("atr_stop:", atr_stop(70000, 1750))
    print("mdd:", max_drawdown([100, 120, 90, 130]))
    print("sharpe:", sharpe([0.01, -0.005, 0.02, 0.0]))
    print("size:", position_size(10_000_000, 0.02, 70000, 66500))
    if "--grade-shadow" in __import__("sys").argv:
        import json as _json
        print(_json.dumps(grade_shadow_file(), ensure_ascii=False))
