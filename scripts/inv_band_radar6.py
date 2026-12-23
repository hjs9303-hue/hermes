#!/usr/bin/env python3
"""inv_band_radar6.py — 투자 6종목 '밴드 ±2% 근접' 1차 레이더 (0원).

261219-485 항목 8. VR(infinite_state.json) 상태가 없어도 돌도록,
가격 목표(price_targets.json 의 buy/stop/take_profit)와 보유 종목(portfolio_state.json)에서
6종목을 골라 현재가가 밴드 가장자리 ±2% 안으로 들어왔는지만 본다.
VR 밴드 자체는 inv_vr_band_alert.py 가 상태 입력을 받으면 계산한다(이 스크립트는 그 앞단).

  python3 inv_band_radar6.py [--notify] [--json] [--pct 2.0]

알림은 로컬 대시보드(n100-notify)로만 간다. 매매·주문·외부 발송 없음.
"""
import argparse
import json
import math
import os
import subprocess
from datetime import datetime, timezone, timedelta

HOME = os.path.expanduser("~")
INV = HOME + "/.hermes/data/investment"
DASH = HOME + "/.hermes/services/runtime/dashboard"
OUT = INV + "/band_radar6.json"
MIRROR = DASH + "/data/band_radar6.json"
STATE = INV + "/band_radar6_state.json"
KST = timezone(timedelta(hours=9))

SYMBOLS = ["TQQQ", "NVDA", "SPY", "QQQ", "TSLA", "BTC"]


def load(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return default


def last_close(sym):
    """yfinance 일봉 종가 1개. 실패하면 None."""
    try:
        import yfinance as yf  # type: ignore
    except Exception:
        return None, "yfinance 없음"
    try:
        t = yf.Ticker(sym)
        h = t.history(period="5d", interval="1d")
        if h is None or len(h) == 0:
            return None, "시세 없음"
        return float(h["Close"].iloc[-1]), ""
    except Exception as e:
        return None, str(e)[:120]


def bands_for(sym, targets):
    # 261220-1726A: 깨진 목표 모양·참값 목표가가 죽거나 1.0 밴드로 둔갑하지 않게 한다
    if not isinstance(targets, dict):
        return []
    t = targets.get(sym)
    if not isinstance(t, dict):
        return []
    out = []
    for key, label in (("buy_price", "매수"), ("stop_loss", "손절"), ("take_profit", "익절")):
        v = t.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0:
            out.append((label, float(v)))
    return out


def _valid_pct(pct):
    return isinstance(pct, (int, float)) and not isinstance(pct, bool) and math.isfinite(pct) and 0 <= pct <= 100


def build(pct=2.0, fetch=True, price_fn=None, targets=None):
    if not _valid_pct(pct):
        raise ValueError("pct는 0~100 사이 유한한 숫자여야 합니다")
    if targets is None:
        targets = load(INV + "/price_targets.json", {})
    rows, errs = [], []
    if not isinstance(targets, dict):
        errs.append("가격목표 모양 깨짐")
        targets = {}
    for sym in SYMBOLS:
        if price_fn is not None:
            price, err = price_fn(sym)
        elif fetch:
            price, err = last_close(sym)
        else:
            price, err = (None, "fetch off")
        if price is not None and not (isinstance(price, (int, float)) and not isinstance(price, bool)
                                      and math.isfinite(price) and price > 0):
            price, err = None, "잘못된 종가 %r" % (price,)
        if price is None:
            errs.append("%s: %s" % (sym, err))
        bands = bands_for(sym, targets)
        near = []
        for label, edge in bands:
            if not price:
                continue
            gap = abs(price - edge) / edge * 100.0
            if gap <= pct:
                near.append({"band": label, "edge": edge, "gap_pct": round(gap, 2)})
        rows.append({"symbol": sym, "price": round(price, 4) if price else None,
                     "bands": len(bands), "near": near})
    hits = [r for r in rows if r["near"]]
    return {
        "ok": not errs,  # 261220-1726A: 시세 실패를 성공으로 숨기지 않는다
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "pct": pct,
        "mode": "1차 레이더(가격 목표 밴드 근접) · 주문·외부발송 없음",
        "symbols": rows,
        "hits": hits,
        "errors": errs,
        "note": "VR 밴드 정밀 판정은 inv_vr_band_alert.py + infinite_state.json(vr_filled).",
    }


def notify(msg):
    try:
        r = subprocess.run(["n100-notify", "투자 밴드 레이더", msg],
                           capture_output=True, text=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def main():
    ap = argparse.ArgumentParser()
    def _pct(v):
        try:
            n = float(v)
        except ValueError:
            raise argparse.ArgumentTypeError("--pct는 숫자여야 합니다")
        if not _valid_pct(n):
            raise argparse.ArgumentTypeError("--pct는 0~100 사이여야 합니다")
        return n
    ap.add_argument("--pct", type=_pct, default=2.0)
    ap.add_argument("--notify", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-fetch", action="store_true")
    a = ap.parse_args()
    p = build(a.pct, fetch=not a.no_fetch)
    prev = load(STATE, {})
    if not isinstance(prev, dict):
        prev = {}
    seen = set(prev.get("seen") if isinstance(prev.get("seen"), list) else [])
    fresh = []
    for h in p["hits"]:
        key = "%s|%s" % (h["symbol"], h["near"][0]["band"])
        if key not in seen:
            fresh.append(h)
            seen.add(key)
    p["fresh_hits"] = len(fresh)
    if a.notify and fresh:
        lines = ["%s %s → %s %.2f%%" % (h["symbol"], h["price"], h["near"][0]["band"],
                                        h["near"][0]["gap_pct"]) for h in fresh[:6]]
        p["notified"] = notify("밴드 ±%.1f%% 근접 %d건\n%s" % (a.pct, len(fresh), "\n".join(lines)))
    else:
        p["notified"] = False
    try:
        os.makedirs(os.path.dirname(MIRROR), exist_ok=True)
        for path in (OUT, MIRROR):
            json.dump(p, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        json.dump({"seen": sorted(seen)[-400:], "updated_at": p["generated_at"]},
                  open(STATE, "w", encoding="utf-8"), ensure_ascii=False)
    except OSError as e:
        print("저장 실패:", e)
        return 1
    if a.json:
        print(json.dumps(p, ensure_ascii=False))
    else:
        print("레이더: 6종목 중 근접 %d건(새 %d) · 오류 %d"
              % (len(p["hits"]), len(fresh), len(p["errors"])))
        for h in p["hits"]:
            n = h["near"][0]
            print("- %s %s · %s %.2f (%.2f%%)" % (h["symbol"], h["price"], n["band"], n["edge"], n["gap_pct"]))
    return 0 if p["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
