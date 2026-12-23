#!/usr/bin/env python3
"""0-token READ_ONLY 5-indicator refresher from data/prices.db -> dashboard/data/invest_pillars.json.
Skips recompute if prices.db mtime unchanged (unless --force). Atomic write. ZERO orders.
"""
import json, math, os, pathlib, sqlite3, sys

H = pathlib.Path.home() / ".hermes"
DB = H / "data/prices.db"
OUT = H / "services/runtime/dashboard/data/invest_pillars.json"
STAMP = H / "state/invest_pillars_mtime.txt"

def sma(v, n): return sum(v[-n:]) / n if len(v) >= n else None
def ema_s(v, n):
    k = 2.0 / (n + 1); out = [v[0]]
    for x in v[1:]: out.append(x * k + out[-1] * (1 - k))
    return out
def rsi14(c):
    if len(c) < 15: return None
    g = [max(c[i] - c[i - 1], 0.0) for i in range(-14, 0)]
    l = [max(c[i - 1] - c[i], 0.0) for i in range(-14, 0)]
    ag, al = sum(g) / 14, sum(l) / 14
    return 100.0 if al == 0 else round(100.0 - 100.0 / (1.0 + ag / al), 1)

def main():
    if os.environ.get("INVEST_PILLARS_AUTO_V1", "1") == "0":
        return 0
    if not DB.exists():
        return 0
    cur_mt = f"{DB.stat().st_mtime:.3f}"
    if "--force" not in sys.argv and STAMP.exists() and OUT.exists():
        if STAMP.read_text(encoding="utf-8").strip() == cur_mt:
            return 0
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
    syms = [r[0] for r in con.execute("SELECT DISTINCT symbol FROM ohlc ORDER BY symbol").fetchall()]
    res = {}
    for sym in syms:
        rows = con.execute("SELECT date, high, low, close FROM ohlc WHERE symbol=? ORDER BY date ASC", (sym,)).fetchall()
        if len(rows) < 60:
            continue
        dt = rows[-1][0]; hi = [r[1] for r in rows]; lo = [r[2] for r in rows]; cl = [r[3] for r in rows]; c = cl[-1]
        s5, s20, s40, s200 = sma(cl, 5), sma(cl, 20), sma(cl, 40), sma(cl, 200)
        goj = (35 if s5 > s20 else 0) + (35 if s20 > s40 else 0) + (30 if (s200 and c > s200) else 0)
        w = cl[-20:]; m = sum(w) / 20.0; sd = math.sqrt(sum((x - m) ** 2 for x in w) / 20.0)
        bb = round((c - (m - 2 * sd)) / (4 * sd) * 100.0, 1) if sd > 0 else 50.0
        macd = [a - b for a, b in zip(ema_s(cl, 12), ema_s(cl, 26))]
        sig = ema_s(macd, 9); hist = round(macd[-1] - sig[-1], 3)
        tk = (max(hi[-9:]) + min(lo[-9:])) / 2.0; kj = (max(hi[-26:]) + min(lo[-26:])) / 2.0
        sb = (max(hi[-52:]) + min(lo[-52:])) / 2.0; sa = (tk + kj) / 2.0
        ich = (40 if tk > kj else 0) + (60 if c > max(sa, sb) else (30 if c > min(sa, sb) else 0))
        res[sym] = {"symbol": sym, "date": dt, "close": round(c, 2), "gojiro": goj, "bb_pct_b": bb, "macd_hist": hist, "rsi_14": rsi14(cl), "ichimoku": ich}
    con.close()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT.with_suffix(".json.tmp")
    as_of = max((v["date"] for v in res.values()), default="")
    tmp.write_text(json.dumps({"as_of": as_of, "mode": "READ_ONLY", "source": "data/prices.db", "count": len(res), "symbols": res}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(OUT)
    STAMP.write_text(cur_mt + "\n", encoding="utf-8")
    print(f"PILLARS_UPDATED count={len(res)} as_of={as_of}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
