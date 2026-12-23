"""투자앱 시세·지표 Postgres 시계열 + 백테스트 SQL 비교 (261217-DB07).

DB: db5434(hermes). 표 3개.
  invest_series(symbol, series_date, close, source, updated_at)
  invest_indicators(symbol, calc_date, name, value, updated_at)
  invest_backtest_runs(run_key, generated_at, symbol, strategy, params, metrics, note)
정보 표시 전용. 매수·매도 판단 문구는 넣지 않는다.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ENV_FILE = Path.home() / ".hermes" / "runtime" / "config" / "db5434.env"


def _env(filename="db5434.env"):
    p = Path.home() / ".hermes" / "runtime" / "config" / filename
    d = {}
    try:
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return d


def connect_db5434():
    """db5434 연결. 실패하면 None."""
    try:
        import psycopg2
        d = _env("db5434.env")
        if not d.get("DB_NAME"):
            return None
        return psycopg2.connect(
            host=d.get("DB_HOST", "127.0.0.1"),
            port=int(d.get("DB_PORT", 5434)),
            dbname=d.get("DB_NAME"),
            user=d.get("DB_USER"),
            password=d.get("DB_PASSWORD"),
            connect_timeout=3,
        )
    except Exception:
        return None


DDL = [
    """CREATE TABLE IF NOT EXISTS invest_series (
        symbol      text NOT NULL,
        series_date date NOT NULL,
        close       double precision NOT NULL,
        source      varchar(48),
        updated_at  timestamp without time zone DEFAULT now(),
        PRIMARY KEY (symbol, series_date)
    )""",
    """CREATE TABLE IF NOT EXISTS invest_indicators (
        symbol      text NOT NULL,
        calc_date   date NOT NULL,
        name        varchar(24) NOT NULL,
        value       double precision NOT NULL,
        updated_at  timestamp without time zone DEFAULT now(),
        PRIMARY KEY (symbol, calc_date, name)
    )""",
    """CREATE TABLE IF NOT EXISTS invest_backtest_runs (
        run_key      text PRIMARY KEY,
        generated_at timestamp without time zone,
        symbol       text NOT NULL,
        strategy     text NOT NULL,
        params       jsonb,
        metrics      jsonb,
        note         text,
        updated_at   timestamp without time zone DEFAULT now()
    )""",
]


def ensure_schema(conn):
    with conn.cursor() as cur:
        for stmt in DDL:
            cur.execute(stmt)
    conn.commit()


def upsert_series(conn, rows):
    """rows: [(symbol, 'YYYY-MM-DD', close, source)]"""
    if not rows:
        return 0
    sql = ("INSERT INTO invest_series(symbol, series_date, close, source, updated_at) "
           "VALUES (%s, %s, %s, %s, now()) "
           "ON CONFLICT (symbol, series_date) DO UPDATE SET "
           "close = EXCLUDED.close, source = EXCLUDED.source, updated_at = now()")
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    conn.commit()
    return len(rows)


def upsert_indicators(conn, rows):
    """rows: [(symbol, 'YYYY-MM-DD', name, value)]"""
    if not rows:
        return 0
    sql = ("INSERT INTO invest_indicators(symbol, calc_date, name, value, updated_at) "
           "VALUES (%s, %s, %s, %s, now()) "
           "ON CONFLICT (symbol, calc_date, name) DO UPDATE SET "
           "value = EXCLUDED.value, updated_at = now()")
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    conn.commit()
    return len(rows)


def upsert_backtest_runs(conn, rows):
    """rows: [(run_key, generated_at, symbol, strategy, params_json, metrics_json, note)]"""
    if not rows:
        return 0
    sql = ("INSERT INTO invest_backtest_runs(run_key, generated_at, symbol, strategy, params, metrics, note, updated_at) "
           "VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, now()) "
           "ON CONFLICT (run_key) DO UPDATE SET generated_at = EXCLUDED.generated_at, "
           "params = EXCLUDED.params, metrics = EXCLUDED.metrics, note = EXCLUDED.note, updated_at = now()")
    with conn.cursor() as cur:
        cur.executemany(sql, rows)
    conn.commit()
    return len(rows)


def compute_indicators(bars):
    """bars: [(date, close)] ascending → [(date, name, value)]. ma5/ma20/ma60/rsi14."""
    out = []
    for i, (d, _c) in enumerate(bars):
        for w, nm in ((5, "ma5"), (20, "ma20"), (60, "ma60")):
            if i + 1 >= w:
                seg = [x[1] for x in bars[i + 1 - w:i + 1]]
                out.append((d, nm, round(sum(seg) / w, 4)))
        if i >= 14:
            ch = [bars[j][1] - bars[j - 1][1] for j in range(i - 13, i + 1)]
            up = sum(x for x in ch if x > 0)
            dn = -sum(x for x in ch if x < 0)
            if dn == 0:
                rsi = 100.0
            else:
                rs = up / dn
                rsi = 100.0 - 100.0 / (1.0 + rs)
            out.append((d, "rsi14", round(rsi, 2)))
    return out


def query_series(conn, symbol, days=60):
    """최근 days 봉 + 지표를 붙여 돌려준다. [{'date','close','ma5','ma20','ma60','rsi14'}]"""
    sql = "SELECT series_date, close FROM invest_series WHERE symbol = %s ORDER BY series_date DESC LIMIT %s"
    with conn.cursor() as cur:
        cur.execute(sql, (symbol, int(days)))
        rows = cur.fetchall()
    rows = sorted(rows, key=lambda r: r[0])
    out = [{"date": str(r[0]), "close": round(float(r[1]), 4)} for r in rows]
    if not out:
        return out
    d0, d1 = out[0]["date"], out[-1]["date"]
    with conn.cursor() as cur:
        cur.execute(
            "SELECT calc_date, name, value FROM invest_indicators "
            "WHERE symbol = %s AND calc_date BETWEEN %s AND %s", (symbol, d0, d1))
        idx = {(str(c), n): float(v) for c, n, v in cur.fetchall()}
    for r in out:
        for nm in ("ma5", "ma20", "ma60", "rsi14"):
            if (r["date"], nm) in idx:
                r[nm] = round(idx[(r["date"], nm)], 4)
    return out


def query_backtest(conn, symbol=None):
    """invest_backtest_runs → [{symbol, strategy, metrics, generated_at}]"""
    sql = ("SELECT symbol, strategy, metrics, generated_at FROM invest_backtest_runs "
           "WHERE (%s IS NULL OR symbol = %s) ORDER BY symbol, strategy")
    with conn.cursor() as cur:
        cur.execute(sql, (symbol, symbol))
        rows = cur.fetchall()
    return [{"symbol": r[0], "strategy": r[1], "metrics": r[2],
             "generated_at": r[3].isoformat() if r[3] else None} for r in rows]


def aggregation_compare(conn, symbol, days=365):
    """SQL 집계: 종목의 기간별 평균/최저/최고/변동성(표준편차). 정보 표시용."""
    sql = """
        SELECT count(*), min(close), max(close), avg(close),
               stddev_samp(close)
        FROM invest_series WHERE symbol = %s AND series_date >= (CURRENT_DATE - (%s::int * INTERVAL '1 day'))
    """
    with conn.cursor() as cur:
        cur.execute(sql, (symbol, int(days)))
        r = cur.fetchone()
    if not r or not r[0]:
        return None
    return {"bars": int(r[0]), "min": round(float(r[1]), 4), "max": round(float(r[2]), 4),
            "avg": round(float(r[3]), 4),
            "stddev": round(float(r[4]), 4) if r[4] is not None else None}
