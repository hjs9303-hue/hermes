#!/usr/bin/env python3
"""시장 3단 시나리오 판정기 (읽기 전용).

- 데이터: 야후 파이낸스 일봉 2년 종가(코인 포함) + prices.db 보조
- 판정: 상승 / 횡보 / 하락(60일 고점 대비 -10% 이상)
- 출력: 시나리오 판정, 자산별 낙폭·-10%선, VIX, 미입력 상태 경고
- 쓰기 없음. 어떤 파일도 고치지 않는다.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

INV = Path("/home/fred9303/.hermes/data/investment")
WEIGHTS = {"NVDA": 25.0, "SPY": 30.0, "QQQ": 20.0, "TSLA": 10.0, "BTC-USD": 15.0}
ORDER = ["SPY", "QQQ", "NVDA", "TSLA", "BTC-USD", "TQQQ", "^VIX"]

DROP_TRIGGER = -10.0   # 60일 고점 대비 -10% 이상이면 하락 시나리오
VIX_PANIC = 28.0
VIX_CALM = 20.0


def daily(sym: str) -> list[tuple[str, float]]:
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(sym) + "?range=2y&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    d = json.load(urllib.request.urlopen(req, timeout=25))
    r = d["chart"]["result"][0]
    q = r["indicators"]["quote"][0]["close"]
    return [(time.strftime("%Y-%m-%d", time.localtime(t)), c)
            for t, c in zip(r["timestamp"], q) if c]


def stats(rows: list[tuple[str, float]]) -> dict:
    cl = [c for _, c in rows]
    dates = [d for d, _ in rows]
    last = cl[-1]

    def high(n: int) -> tuple[float, str]:
        w = cl[-n:]
        i = max(range(len(w)), key=lambda k: w[k])
        return w[i], dates[-n:][i]

    h20, h20d = high(20)
    h60, h60d = high(60)
    year = cl[-252:] if len(cl) >= 252 else cl
    pct_rank = sum(1 for x in year if x < last) / len(year) * 100
    return {
        "date": dates[-1],
        "close": round(last, 2),
        "high20": round(h20, 2),
        "high20_date": h20d,
        "high60": round(h60, 2),
        "high60_date": h60d,
        "dd60_pct": round((last / h60 - 1) * 100, 1),
        "line_minus10": round(h60 * 0.9, 2),
        "ma20": round(sum(cl[-20:]) / 20, 2),
        "rank252": round(pct_rank, 1),
    }


def verdict(s: dict[str, dict]) -> str:
    q, p, v = s["QQQ"], s["SPY"], s["^VIX"]
    if q["dd60_pct"] <= DROP_TRIGGER or p["dd60_pct"] <= DROP_TRIGGER or v["close"] >= VIX_PANIC:
        return "하락"
    if (p["close"] > p["high20"] and q["close"] > q["high20"]
            and v["close"] < VIX_CALM):
        return "상승"
    return "횡보"


def gaps() -> list[str]:
    out = []
    try:
        ladder = json.loads((INV / "cash_ladder.json").read_text())
        if not ladder.get("cash"):
            out.append("현금 미입력 — cash_ladder.json `cash` (단계 금액이 계산되지 않음)")
        stale = ladder.get("stale_symbols") or []
        if stale:
            out.append("사다리 기준가 낡음 — " + ", ".join(stale)
                       + " (portfolio_targets.json 기준가가 현재가와 크게 다름)")
    except Exception as e:
        out.append(f"cash_ladder.json 읽기 실패: {e}")
    try:
        st = json.loads((INV / "infinite_state.json").read_text())
        if not st.get("filled") and not st.get("state_filled"):
            out.append("무한매수 상태 미입력 — infinite_state.json (평단·T·보유수량)")
    except Exception:
        out.append("무한매수 상태 파일 없음 — infinite_state.json")
    return out


def main() -> None:
    s = {}
    for sym in ORDER:
        try:
            s[sym] = stats(daily(sym))
            time.sleep(0.35)
        except Exception as e:  # 네트워크 실패 시 그 줄만 건너뛴다
            print(f"[warn] {sym} 시세 실패: {e}")
    if not {"SPY", "QQQ", "^VIX"} <= set(s):
        raise SystemExit("핵심 지수(SPY·QQQ·VIX) 시세를 못 받아 판정하지 않습니다.")
    v = verdict(s)
    print(f"# 시나리오 판정: {v}  (기준일 {s['QQQ']['date']} 종가)")
    print()
    print("| 자산 | 종가 | 60일 고점 | 낙폭 | -10%선 | 20일선 | 1년 백분위 | 목표비중 |")
    print("|---|---|---|---|---|---|---|---|")
    for sym in ORDER:
        if sym not in s:
            continue
        r = s[sym]
        w = WEIGHTS.get(sym)
        print(f"| {sym} | {r['close']:,} | {r['high60']:,} ({r['high60_date']}) | "
              f"{r['dd60_pct']}% | {r['line_minus10']:,} | {r['ma20']:,} | {r['rank252']}% | "
              f"{('%.0f%%' % w) if w else '-'} |")
    print()
    ws = [(WEIGHTS[k], s[k]["dd60_pct"]) for k in WEIGHTS if k in s]
    if ws:
        tw = sum(w for w, _ in ws)
        weighted = sum(w * d for w, d in ws) / tw
        print(f"목표비중 가중 낙폭(참고): {weighted:.1f}% — 종목별 60일 고점 대비 낙폭을 목표비중으로 평균한 값. 실제 계좌 수익률 아님.")
    print()
    g = gaps()
    if g:
        print("## 채워야 하는 값")
        for x in g:
            print(f"- {x}")


if __name__ == "__main__":
    main()
