#!/usr/bin/env python3
"""261212-95: 관심종목 현재가·RSI·이격도 스냅샷 캐시 (1시간 주기).

배경
  투자 탭 '관심 종목' 카드가 브라우저에서 종목마다 /api/strategy/briefing(빈 응답)과
  /api/charts/daily-series(yfinance 실시간 호출, 종목당 수 초)를 따로 부르다 보니
  첫 화면이 '미수집 상태'로 남았다. 그래서 서버(타이머) 쪽에서 한 번 계산해 두고
  브라우저는 스냅샷 한 장만 읽도록 바꾼다.

원칙
  실제 수집 데이터만 쓴다. 값마다 기준일(data_as_of)과 출처를 함께 남기고,
  계산에 실패한 종목은 값을 지어내지 않고 errors 에 적는다.

산출물
  ~/.hermes/services/runtime/dashboard/data/watchlist_snapshot.json  (브라우저가 읽음)
  ~/.hermes/data/investment/watchlist_snapshot.json                  (미러)

사용
  python3 inv_watchlist_sync.py            # TTL(50분) 안이면 기존 스냅샷 유지
  python3 inv_watchlist_sync.py --force    # 강제 재계산
  python3 inv_watchlist_sync.py --print    # 결과를 표준출력으로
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
OUT = os.path.join(DASHBOARD, "data", "watchlist_snapshot.json")
MIRROR = os.path.join(HERMES, "data", "investment", "watchlist_snapshot.json")
USER_SETTINGS = os.path.join(HERMES, "profiles", "jiwoo_investing_bot", "data", "user_settings.json")
TTL_MINUTES = 50
BAR_TAIL = 32  # 미니 차트 스파크라인용

# 대시보드 /api/settings 기본 관심종목 + 사용자 설정을 합집합으로 본다.
FALLBACK_SYMBOLS = ["BTC-USD", "ETH-USD", "TQQQ", "SOXL"]

for _p in (HERMES, DASHBOARD):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:  # 261227-P1-INVEST-TOP6-DATA (01·02): 미국 종목은 영업일 기준 stale
    _inv_dir = os.path.join(HERMES, "scripts", "investment")
    if _inv_dir not in sys.path:
        sys.path.insert(0, _inv_dir)
    from market_calendar_lite import market_age as _market_age
except Exception:  # 캘린더 모듈이 없으면 기존 동작 유지
    _market_age = None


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


def _valid_price(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) and float(v) > 0


def watchlist_symbols():
    syms = []
    cfg = _read_json(USER_SETTINGS, {})
    if not isinstance(cfg, dict):
        cfg = {}
    raw = cfg.get("watchlist")
    if isinstance(raw, str):
        raw = raw.split(",")
    if not isinstance(raw, list):
        raw = []
    for item in raw:
        if not isinstance(item, str):
            continue
        s = item.strip().upper()
        if s and s not in syms:
            syms.append(s)
    for s in FALLBACK_SYMBOLS:
        if s not in syms:
            syms.append(s)
    return syms


def _rsi(closes, period=14):
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return round(100 - (100 / (1 + rs)), 2)


def _ma(closes, n):
    if len(closes) < n:
        return None
    return round(sum(closes[-n:]) / n, 4)


def build_symbol(symbol, fetch_ohlcv, compute_sr):
    frame = fetch_ohlcv(symbol, "1d", 260)
    if frame is None or len(frame) < 20:
        raise RuntimeError("일봉을 받지 못했습니다")
    closes = [float(x) for x in frame["close"].dropna().tolist() if _valid_price(x)]
    if len(closes) < 20:
        raise RuntimeError("일봉이 20개 미만입니다")
    price = closes[-1]
    prev = closes[-2] if len(closes) >= 2 else None
    change_pct = round((price - prev) / prev * 100, 2) if prev else None
    ma20 = _ma(closes, 20)
    ma60 = _ma(closes, 60)
    gap20 = round((price / ma20 - 1) * 100, 2) if ma20 else None
    gap60 = round((price / ma60 - 1) * 100, 2) if ma60 else None
    sr = compute_sr(frame, timeframe="1d")
    if not isinstance(sr, dict):
        sr = {}
    def _levels(key):
        vals = sr.get(key)
        if not isinstance(vals, list):
            return []
        return [round(float(v), 4) for v in vals if _valid_price(v)]
    support = _levels("support")
    resistance = _levels("resistance")
    bars = []
    try:
        for idx, row in frame.tail(BAR_TAIL).iterrows():
            c = row["close"]
            if _valid_price(c):  # NaN·음수 제외
                bars.append({"date": str(idx)[:10], "close": round(float(c), 4)})
    except Exception:
        bars = [{"date": "", "close": round(c, 4)} for c in closes[-BAR_TAIL:]]
    data_as_of = str(frame.index[-1])[:10]
    stale_extra = {}
    # 261227-P1-INVEST-TOP6-DATA (01): 주식(미국 상장)은 주말·휴장일을 뺀 영업일 기준으로 판정.
    # 크립토(-USD)는 주말에도 거래되므로 기존 달력일 기준(age_trading_days 없음)을 유지한다.
    if _market_age is not None and not symbol.endswith(("-USD", ".KS", ".KQ")):
        try:
            _cal_info = _market_age(data_as_of)
            stale_extra = {
                "age_trading_days": _cal_info["age_trading_days"],
                "stale": bool(_cal_info["stale"]),
                "stale_basis": "us_trading_days",
                "expected_session": _cal_info["expected_session"],
            }
        except Exception:
            stale_extra = {}
    return {
        "symbol": symbol,
        "price": round(price, 4),
        "prev_close": round(prev, 4) if prev else None,
        "change_pct": change_pct,
        "rsi14": _rsi(closes),
        "ma20": ma20,
        "ma60": ma60,
        "gap20_pct": gap20,
        "gap60_pct": gap60,
        "support": support[:3],
        "resistance": resistance[:3],
        "data_as_of": data_as_of,
        **stale_extra,
        "source": "yfinance 일봉 종가 (analysis.technical.data_fetcher)",
        "bars": bars,
    }


def build(force=False):
    old = _read_json(OUT, {})
    if not isinstance(old, dict):
        old = {}
    now = datetime.now(KST)
    if not force and old.get("ok") and isinstance(old.get("generated_at"), str):
        try:
            prev_at = datetime.fromisoformat(old["generated_at"])
            if prev_at.tzinfo is None:
                prev_at = prev_at.replace(tzinfo=KST)
            age = now - prev_at
            if timedelta(0) <= age < timedelta(minutes=TTL_MINUTES):
                return {"ok": True, "cached": True, **{k: old[k] for k in ("generated_at", "symbols", "errors") if k in old}}
        except ValueError:
            pass

    from analysis.technical.data_fetcher import fetch_ohlcv
    from analysis.technical.support_resistance import compute_support_resistance

    symbols, errors = [], []
    for sym in watchlist_symbols():
        try:
            symbols.append(build_symbol(sym, fetch_ohlcv, compute_support_resistance))
        except Exception as exc:  # noqa: BLE001
            errors.append({"symbol": sym, "error": str(exc)[:160]})

    payload = {
        "ok": bool(symbols),
        "generated_at": now.isoformat(),
        "ttl_minutes": TTL_MINUTES,
        "source": "inv_watchlist_sync.py",
        "note": "값은 일봉 종가 기준이며 기준일(data_as_of)을 함께 표시합니다.",
        "symbols": symbols,
        "errors": errors,
    }
    if symbols:
        _write_json(OUT, payload)
        try:
            _write_json(MIRROR, payload)
        except OSError:
            pass
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser(description="관심종목 현재가·RSI·이격도 스냅샷")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--print", dest="do_print", action="store_true")
    a = ap.parse_args(argv)
    res = build(force=a.force)
    if a.do_print or not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print("WROTE %s symbols=%d errors=%d" % (OUT, len(res.get("symbols") or []), len(res.get("errors") or [])))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
