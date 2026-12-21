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

사용법
  import quant_zero_math as q
  q.calc_kelly(0.55, 1.5)          # 0.25 (= 25%)
  q.position_size(10_000_000, 0.02, entry=70000, stop=66500)
"""
from __future__ import annotations

import math
import os
from decimal import Decimal, ROUND_HALF_UP

__all__ = [
    "enabled", "round_half_up",
    "calc_kelly", "atr", "atr_stop",
    "max_drawdown", "sharpe", "position_size",
]


def enabled() -> bool:
    """QUANT_MATH=0 이면 꺼짐. 그 외(미설정 포함)는 켜짐."""
    return os.environ.get("QUANT_MATH", "1").strip() not in ("0", "false", "False", "off")


def round_half_up(x: float, digits: int = 4) -> float:
    """사사오입 반올림. 금액·비중 계산에서 round() 대신 쓴다."""
    q = Decimal(1).scaleb(-digits)
    return float(Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP))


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


if __name__ == "__main__":
    print("enabled:", enabled())
    print("kelly(0.55,1.5):", calc_kelly(0.55, 1.5))
    print("atr:", atr([110, 112, 115], [105, 108, 110], [108, 110, 113]))
    print("atr_stop:", atr_stop(70000, 1750))
    print("mdd:", max_drawdown([100, 120, 90, 130]))
    print("sharpe:", sharpe([0.01, -0.005, 0.02, 0.0]))
    print("size:", position_size(10_000_000, 0.02, 70000, 66500))
