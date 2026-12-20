#!/usr/bin/env python3
"""261212-96: 오늘 걸어둘 무한매수 V2.2 · VR5 매수/매도 단가 카드.

무엇을 하나
  보유·관심 ETF(TQQQ 기본)의 마지막 일봉 종가를 실제로 받아,
  ① 무한매수법 V2.2: T값·별%·전반전/후반전·평단 LOC/별% LOC 매수단가, 1/4·3/4 매도단가, 쿼터손절 여부
  ② VR 5.0: V(밸류)·P(풀)·밴드 상·하단·현재 평가금·오늘 매수/매도 수량
  를 계산해 대시보드 투자 탭 카드용 JSON 한 장으로 만든다.

원칙
  실제 수집 데이터만 쓴다. 보유 상태(투입액·평단·현금)는
  ~/.hermes/data/investment/infinite_state.json 에 사용자가 적어 둔 값만 쓰고,
  없으면 '상태 미입력'으로 표시하고 단가만 계산한다(수량은 비움).

산출물
  ~/.hermes/services/runtime/dashboard/data/invest_daily_guide.json
  ~/.hermes/data/investment/invest_daily_guide.json (미러)

사용
  python3 inv_daily_guide.py [--symbol TQQQ] [--print]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERMES = os.path.expanduser("~/.hermes")
DASHBOARD = os.path.join(HERMES, "services", "runtime", "dashboard")
OUT = os.path.join(DASHBOARD, "data", "invest_daily_guide.json")
MIRROR = os.path.join(HERMES, "data", "investment", "invest_daily_guide.json")
STATE_FILE = os.path.join(HERMES, "data", "investment", "infinite_state.json")

for _p in (HERMES, DASHBOARD):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _num(value, default=None):
    if isinstance(value, bool):
        return default
    try:
        if value is None or value == "":
            return default
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _bad_state(close, state):
    """음수·NaN 상태값이면 이유를 돌려준다. 유효값 산식은 건드리지 않는다."""
    if not isinstance(state, dict):
        return "상태 파일 모양이 올바르지 않습니다"
    if close is not None and _num(close) is not None and _num(close) <= 0:
        return "종가가 0 이하라 단가를 계산하지 않았습니다"
    if close is not None and _num(close) is None:
        return "종가가 숫자가 아니라 단가를 계산하지 않았습니다"
    for key, label, allow_zero in (
            ("total_capital", "총자본", False), ("split_count", "분할수", False),
            ("invested", "투입액", True), ("avg_price", "평단", False)):
        if key in state and state.get(key) not in (None, ""):
            v = _num(state.get(key))
            if v is None or v < 0 or (v == 0 and not allow_zero):
                return f"{label} 값이 올바르지 않아 단가를 계산하지 않았습니다"
    sc = _num(state.get("split_count"))
    if sc is not None and sc != int(sc):
        return "분할수가 정수가 아니라 단가를 계산하지 않았습니다"
    return None


def infinite_buy_block(close, state):
    """무한매수법 V2.2 — 라오어 공식 기준."""
    bad = _bad_state(close, state)
    if bad:
        return {"ok": False, "error": bad, "buy_orders": [], "sell_orders": [],
                "state_filled": False}
    total_capital = _num(state.get("total_capital"), 4000.0) or 4000.0
    split_count = int(_num(state.get("split_count"), 40) or 40)
    invested = _num(state.get("invested"), 0.0) or 0.0
    avg_price = _num(state.get("avg_price"), None)
    one_buy = total_capital / split_count if split_count else 0.0
    T = round(invested / one_buy, 3) if one_buy else 0.0
    star = round(10.0 - T / 2.0, 2)
    phase = "후반전" if T >= 20 else "전반전"
    quarter_cut = 39 < T <= 40

    buy_orders = []
    assume_note = ""
    ref_price = avg_price
    if not ref_price:
        ref_price = close
        assume_note = "평단 미입력 — 현재가(%.2f)를 평단으로 가정한 배치 위치" % close if close else ""
    if phase == "전반전":
        if ref_price:
            buy_orders.append({"label": "1회분 절반 · 평단 LOC", "price": round(ref_price, 2), "amount": round(one_buy / 2, 2)})
            buy_orders.append({"label": "1회분 절반 · 별%% LOC (%+.1f%%)" % star, "price": round(ref_price * (1 + star / 100), 2), "amount": round(one_buy / 2, 2)})
    else:
        if ref_price:
            buy_orders.append({"label": "1회분 전체 · 별%% LOC (%+.1f%%)" % star, "price": round(ref_price * (1 + star / 100), 2), "amount": round(one_buy, 2)})

    sell_orders = []
    if ref_price:
        sell_orders.append({"label": "보유 1/4 · 별%% LOC (%+.1f%%)" % star, "price": round(ref_price * (1 + star / 100), 2), "ratio": "1/4"})
        sell_orders.append({"label": "보유 3/4 · +10% 지정가", "price": round(ref_price * 1.10, 2), "ratio": "3/4"})
    if abs(star - 10.0) < 0.05:
        assume_note = (assume_note + " · " if assume_note else "") + "T=0 이라 별%가 +10%와 같아 1/4·3/4 매도가가 동일합니다"

    action, reason = "관망", ""
    if quarter_cut:
        action, reason = "쿼터손절", "39 < T ≤ 40 — 생존 연장 모드"
    elif close and avg_price:
        if close >= avg_price * (1 + star / 100):
            action, reason = "매도", "종가가 별%%(%+.1f%%) 이상" % star
        elif phase == "전반전" and close >= avg_price:
            action, reason = "관망", "전반전 — 평단 LOC 대기"
        else:
            action, reason = "매수", "종가가 별%%(%+.1f%%) 미만 — 분할 매수 구간" % star
    else:
        reason = "평단 미입력 — 현재가를 평단으로 가정한 배치 위치만 표시"

    return {
        "ok": True,
        "assume_note": assume_note,
        "total_capital": total_capital,
        "split_count": split_count,
        "one_buy": round(one_buy, 2),
        "invested": invested,
        "avg_price": round(avg_price, 2) if avg_price else None,
        "T": T,
        "star_pct": star,
        "phase": phase,
        "quarter_cut": quarter_cut,
        "action": action,
        "reason": reason,
        "gap_to_avg_pct": round((close - avg_price) / avg_price * 100, 2) if (close and avg_price) else None,
        "buy_orders": buy_orders,
        "sell_orders": sell_orders,
        "state_filled": bool(avg_price),
    }


def vr5_block(close, state):
    """VR 5.0 — V/P/G/밴드 기준 오늘 매수·매도 수량."""
    try:
        from decimal import Decimal

        from libs.engines.value_rebalancing_v5 import (
            VR5Config,
            VR5Engine,
            VR5MarketData,
            VR5Mode,
            VR5State,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "VR5 엔진을 불러오지 못했습니다: %s" % str(exc)[:120]}

    if not isinstance(state, dict) or not state.get("vr_filled"):
        return {
            "ok": False,
            "error": "VR 상태 미입력 — infinite_state.json 에 vr_filled=true 와 vr_V·vr_P·vr_shares 를 적으면 오늘 주문 수량까지 계산합니다",
            "state_filled": False,
        }
    v = _num(state.get("vr_V"), 9000.0) or 9000.0
    p = _num(state.get("vr_P"), 1000.0) or 1000.0
    g = int(_num(state.get("vr_G"), 10) or 10)
    band = _num(state.get("vr_band_pct"), 0.15) or 0.15
    deposit = _num(state.get("vr_deposit"), 250.0) or 0.0
    shares = _num(state.get("vr_shares"), 0.0) or 0.0
    mode_label = str(state.get("vr_mode") or "적립식")
    mode = VR5Mode.ACCUMULATION if mode_label == "적립식" else (VR5Mode.LUMP_SUM if mode_label == "거치식" else VR5Mode.WITHDRAWAL)
    if not close:
        return {"ok": False, "error": "종가를 받지 못해 VR 신호를 계산하지 못했습니다"}

    config = VR5Config(G=g, band_pct=Decimal(str(band)))
    st = VR5State(V=Decimal(str(v)), P=Decimal(str(p)), tqqq_shares=Decimal(str(shares)), mode=mode, deposit_per_cycle=Decimal(str(deposit)))
    market = VR5MarketData(tqqq_price=Decimal(str(close)))
    sig = VR5Engine(config=config).compute_signal(st, market)
    return {
        "ok": True,
        "mode": mode_label,
        "V": round(float(sig.V), 2),
        "P": round(float(sig.new_P), 2),
        "P_before": round(p, 2),
        "G": g,
        "band_pct": round(band * 100, 1),
        "upper": round(float(sig.upper), 2),
        "lower": round(float(sig.lower), 2),
        "current_value": round(float(sig.current_value), 2),
        "shares_held": round(shares, 4),
        "action": sig.action.value,
        "trade_value": round(float(sig.trade_value), 2),
        "shares_to_trade": float(sig.shares_to_trade),
        "pool_limit_pct": round(float(sig.pool_limit_pct) * 100, 1),
        "reason": sig.reason,
        "state_filled": bool(shares),
    }


def build(symbol="TQQQ"):
    from analysis.technical.data_fetcher import fetch_ohlcv

    frame = fetch_ohlcv(symbol, "1d", 120)
    if frame is None or len(frame) < 5:
        payload = {"ok": False, "generated_at": datetime.now(KST).isoformat(), "symbol": symbol,
                   "error": "일봉을 받지 못했습니다"}
        _write_json(OUT, payload)
        return payload
    closes = [float(x) for x in frame["close"].dropna().tolist()
              if _num(x) is not None and _num(x) > 0]
    if len(closes) < 5:
        payload = {"ok": False, "generated_at": datetime.now(KST).isoformat(), "symbol": symbol,
                   "error": "유효한 일봉이 5개 미만입니다"}
        return payload
    close = closes[-1]
    prev = closes[-2] if len(closes) > 1 else None
    state = _read_json(STATE_FILE, {})
    if not isinstance(state, dict):
        state = {}

    payload = {
        "ok": True,
        "generated_at": datetime.now(KST).isoformat(),
        "symbol": symbol,
        "close": round(close, 4),
        "prev_close": round(prev, 4) if prev else None,
        "change_pct": round((close - prev) / prev * 100, 2) if prev else None,
        "data_as_of": str(frame.index[-1])[:10],
        "source": "yfinance 일봉 종가 · 무한매수 V2.2 / VR5 엔진",
        "state_file": STATE_FILE,
        "state_filled": bool(state),
        "infinite_buy": infinite_buy_block(close, state),
        "vr5": vr5_block(close, state),
    }
    _write_json(OUT, payload)
    try:
        _write_json(MIRROR, payload)
    except OSError:
        pass
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser(description="오늘의 무한매수·VR 매수/매도 가이드")
    ap.add_argument("--symbol", default="TQQQ")
    ap.add_argument("--print", dest="do_print", action="store_true")
    a = ap.parse_args(argv)
    res = build(a.symbol)
    if a.do_print or not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        ib = res.get("infinite_buy") or {}
        vr = res.get("vr5") or {}
        print("WROTE %s %s close=%s T=%s phase=%s action=%s | VR=%s" % (
            OUT, res["symbol"], res.get("close"), ib.get("T"), ib.get("phase"), ib.get("action"), vr.get("action")))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
