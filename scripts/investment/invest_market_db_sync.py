#!/usr/bin/env python3
"""261217-DB07: 투자 시세 시계열을 Postgres(db5434)로 적재한다.

원천 1) ~/.hermes/data/prices.db (sqlite, ohlc(symbol,date,close))
원천 2) ~/.hermes/data/investment/watchlist_snapshot.json (symbols[].bars)
원천 3) ~/.hermes/services/runtime/dashboard/data/invest_backtest.json (백테스트 요약 → invest_backtest_runs)

사용:
  python3 invest_market_db_sync.py            # 적재 + 지표 계산
  python3 invest_market_db_sync.py --dry-run  # 세기만
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
sys.path.insert(0, str(HERMES / "services" / "runtime" / "dashboard"))

try:
    from routes.invest_market_db import (  # type: ignore
        connect_db5434, ensure_schema, upsert_series, upsert_indicators,
        upsert_backtest_runs, compute_indicators,
    )
except Exception:  # 경로가 다를 때: 같은 폴더에 둔 사본
    from invest_market_db import (  # type: ignore
        connect_db5434, ensure_schema, upsert_series, upsert_indicators,
        upsert_backtest_runs, compute_indicators,
    )


def load_prices_db():
    p = HERMES / "data" / "prices.db"
    rows = []
    if p.is_file():
        c = sqlite3.connect(str(p), timeout=15)
        try:
            for sym, dt, cl in c.execute("SELECT symbol, date, close FROM ohlc WHERE close IS NOT NULL"):
                if sym and dt and cl is not None:
                    rows.append((str(sym).upper(), str(dt)[:10], float(cl), "prices.db"))
        finally:
            c.close()
    return rows


def load_watchlist():
    p = HERMES / "data" / "investment" / "watchlist_snapshot.json"
    rows = []
    if p.is_file():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            for it in (d.get("symbols") or []):
                sym = str(it.get("symbol") or "").strip().upper()
                for b in (it.get("bars") or []):
                    try:
                        rows.append((sym, str(b.get("date"))[:10], float(b.get("close")), "watchlist_snapshot.json"))
                    except Exception:
                        continue
        except Exception:
            pass
    return rows


def load_backtest_runs():
    p = HERMES / "services" / "runtime" / "dashboard" / "data" / "invest_backtest.json"
    out = []
    if not p.is_file():
        return out
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return out
    gen = d.get("generated_at")
    for sym, s in (d.get("symbols") or {}).items():
        if not isinstance(s, dict) or not s.get("ok"):
            continue
        for strat, met in (s.get("results") or {}).items():
            if not isinstance(met, dict):
                continue
            rk = "bt:%s:%s:%s" % (sym, strat, (gen or "")[:10])
            params = {"start": s.get("start"), "end": s.get("end"),
                      "initial_cash": d.get("initial_cash"), "fee_bps": d.get("fee_bps"),
                      "bars": s.get("bars")}
            out.append((rk, gen, sym, strat,
                        json.dumps(params, ensure_ascii=False),
                        json.dumps(met, ensure_ascii=False),
                        d.get("note")))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    rows = load_prices_db() + load_watchlist()
    # 중복 제거: (symbol, date) 마지막 우선
    uniq = {}
    for sym, dt, cl, src in rows:
        uniq[(sym, dt)] = (sym, dt, cl, src)
    rows = list(uniq.values())
    bts = load_backtest_runs()
    print("series_rows", len(rows), "symbols", len({r[0] for r in rows}), "backtest_runs", len(bts))
    if a.dry_run:
        return

    conn = connect_db5434()
    if conn is None:
        print("ERR: db5434 연결 실패")
        sys.exit(2)
    try:
        ensure_schema(conn)
        n = upsert_series(conn, rows)
        by = {}
        for sym, dt, cl, _src in rows:
            by.setdefault(sym, []).append((dt, cl))
        ind = []
        for sym, bars in by.items():
            bars.sort()
            for dt, nm, val in compute_indicators(bars):
                ind.append((sym, dt, nm, val))
        ni = upsert_indicators(conn, ind)
        nb = upsert_backtest_runs(conn, bts)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*), count(distinct symbol) FROM invest_series")
            s1 = cur.fetchone()
            cur.execute("SELECT count(*) FROM invest_indicators")
            s2 = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM invest_backtest_runs")
            s3 = cur.fetchone()[0]
        print("upserted series", n, "indicators", ni, "runs", nb)
        print("totals invest_series", s1, "invest_indicators", s2, "invest_backtest_runs", s3)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
