#!/usr/bin/env python3
"""261221-INV-PRICES1 — 투자 차트 오버레이 0토큰 사전계산 + prices.db 증분 복구.

역할
  1) prices.db(~/.hermes/data/prices.db, ohlc) 최근 구간 증분 복구 (--repair-db)
  2) 지표 오버레이(이동평균·RSI·주봉 집계)를 브라우저 요청 때 계산하지 않고
     ~/.hermes/data/invest_overlay/<SYM>_<TF>.json 로 미리 계산해 둔다.
     API(GET /api/investment/overlay)는 그 JSON 을 읽기만 한다(수십 ms).

안전장치
  - CHART_PRECOMPUTE_V1 기본 "0"(OFF). "1" 일 때만 계산한다.
  - /proc/loadavg 1분 부하가 12.0 이상이면 계산을 건너뛴다(서지 브레이크).
  - 기본 실행은 라운드로빈 1심볼만(10분 체인). --all 로 전 종목.
  - 실패해도 옛 JSON 을 지우지 않는다. 종목별 실패는 errors 로 남긴다.
  - 계산은 decimal.Decimal 로 반올림해 부동소수 잔차를 남기지 않는다.

사용
  python3 invest_overlay_build.py --repair-db        # prices.db 증분 복구
  CHART_PRECOMPUTE_V1=1 python3 invest_overlay_build.py --all
  CHART_PRECOMPUTE_V1=1 python3 invest_overlay_build.py        # 1심볼 라운드로빈
  python3 invest_overlay_build.py --status
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
DB = Path(os.environ.get("HERMES_PRICE_DB") or (HOME / "data" / "prices.db"))
OUT_DIR = Path(os.environ.get("HERMES_OVERLAY_DIR") or (HOME / "data" / "invest_overlay"))
STATE = OUT_DIR / "_state.json"
LOAD_MAX = float(os.environ.get("CHART_PRECOMPUTE_LOAD_MAX") or 12.0)
TFS = ("1d", "1wk")
BAR_LIMIT = {"1d": 250, "1wk": 104}


def q(v, nd=4):
    """Decimal 반올림(부동소수 잔차 제거)."""
    if v is None:
        return None
    try:
        return float(Decimal(str(v)).quantize(Decimal(1).scaleb(-nd), rounding=ROUND_HALF_UP))
    except Exception:
        return None


def loadavg1():
    try:
        return float(Path("/proc/loadavg").read_text().split()[0])
    except Exception:
        return 0.0


def connect_ro():
    return sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)


def symbols():
    with connect_ro() as c:
        return [r[0] for r in c.execute("SELECT DISTINCT symbol FROM ohlc ORDER BY symbol")]


def read_daily(sym, limit=2000):
    with connect_ro() as c:
        rows = c.execute(
            "SELECT date, open, high, low, close, volume FROM ohlc "
            "WHERE symbol=? ORDER BY date ASC", (sym,)
        ).fetchall()
    return [{"date": r[0], "open": r[1], "high": r[2], "low": r[3],
             "close": r[4], "volume": r[5]} for r in rows if r[4] is not None][-limit:]


def sma(values, n):
    out = [None] * len(values)
    acc = 0.0
    for i, v in enumerate(values):
        acc += v
        if i >= n:
            acc -= values[i - n]
        if i >= n - 1:
            out[i] = acc / n
    return out


def rsi(values, n=14):
    out = [None] * len(values)
    if len(values) <= n:
        return out
    gain = loss = 0.0
    for i in range(1, n + 1):
        d = values[i] - values[i - 1]
        gain += max(d, 0.0)
        loss += max(-d, 0.0)
    ag, al = gain / n, loss / n
    out[n] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    for i in range(n + 1, len(values)):
        d = values[i] - values[i - 1]
        ag = (ag * (n - 1) + max(d, 0.0)) / n
        al = (al * (n - 1) + max(-d, 0.0)) / n
        out[i] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    return out


def to_weekly(bars):
    """일봉 → 주봉(월~일, 마지막 종가 기준)."""
    from datetime import date
    weeks = {}
    order = []
    for b in bars:
        try:
            y, m, d = (int(x) for x in str(b["date"])[:10].split("-"))
        except Exception:
            continue
        y_, w_, _ = date(y, m, d).isocalendar()
        key = "%04d-W%02d" % (y_, w_)
        if key not in weeks:
            weeks[key] = {"date": key, "open": b["open"], "high": b["high"],
                          "low": b["low"], "close": b["close"], "volume": b["volume"] or 0.0}
            order.append(key)
        else:
            a = weeks[key]
            a["close"] = b["close"]
            if b["high"] is not None:
                a["high"] = max(a["high"], b["high"]) if a["high"] is not None else b["high"]
            if b["low"] is not None:
                a["low"] = min(a["low"], b["low"]) if a["low"] is not None else b["low"]
            a["volume"] = (a["volume"] or 0.0) + (b["volume"] or 0.0)
    return [weeks[k] for k in order]


def build_payload(sym, tf):
    daily = read_daily(sym)
    if not daily:
        raise ValueError("prices.db 에 %s 일봉이 없습니다" % sym)
    bars = to_weekly(daily) if tf == "1wk" else daily
    closes = [float(b["close"]) for b in bars]
    s20, s60 = sma(closes, 20), sma(closes, 60)
    r14 = rsi(closes, 14)
    keep = BAR_LIMIT.get(tf, 250)
    rows = []
    for i in range(max(0, len(bars) - keep), len(bars)):
        rows.append({
            "date": bars[i]["date"],
            "close": q(closes[i]),
            "sma20": q(s20[i]),
            "sma60": q(s60[i]),
            "rsi14": q(r14[i], 2),
        })
    last = rows[-1]
    return {
        "ok": True,
        "symbol": sym,
        "tf": tf,
        "asof": last["date"],
        "last_close": last["close"],
        "sma20": last["sma20"],
        "sma60": last["sma60"],
        "rsi14": last["rsi14"],
        "bars": rows,
        "bar_count": len(rows),
        "source": "prices.db",
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }


def read_state():
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def write_json(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(str(tmp), str(path))


def run(only=None, do_all=False):
    if str(os.environ.get("CHART_PRECOMPUTE_V1", "0")).strip().lower() not in ("1", "true", "on", "yes"):
        return {"ok": True, "skipped": "CHART_PRECOMPUTE_V1=0 (OFF)", "built": []}
    l1 = loadavg1()
    if l1 >= LOAD_MAX:
        return {"ok": True, "skipped": "load1 %.2f >= %.1f" % (l1, LOAD_MAX), "built": []}
    syms = symbols()
    if not syms:
        return {"ok": False, "error": "prices.db 에 종목이 없습니다", "built": []}
    if only:
        targets = [only.strip().upper()]
    elif do_all:
        targets = syms
    else:
        st = read_state()
        idx = int(st.get("idx") or 0) % len(syms)
        targets = [syms[idx]]
    built, errors = [], {}
    for sym in targets:
        for tf in TFS:
            try:
                payload = build_payload(sym, tf)
                write_json(OUT_DIR / ("%s_%s.json" % (sym, tf)), payload)
                built.append("%s_%s" % (sym, tf))
            except Exception as exc:  # noqa: BLE001
                errors["%s_%s" % (sym, tf)] = str(exc)[:160]
    if not only and not do_all:
        st = read_state()
        st["idx"] = (int(st.get("idx") or 0) + 1) % len(syms)
        st["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        st["symbols"] = syms
        write_json(STATE, st)
    return {"ok": not errors, "load1": round(l1, 2), "targets": targets,
            "built": built, "errors": errors}


def repair_db(days=20):
    """prices.db 최근 구간 증분 upsert (yfinance). 실패 종목은 옛 값을 그대로 둔다."""
    sys.path.insert(0, str(HOME))
    from libs.backtest import prices as px  # noqa: E402
    from datetime import date, timedelta
    end = date.today()
    start = end - timedelta(days=days)
    done, errors = [], {}
    for sym in symbols() or ["NVDA"]:
        try:
            bars = px.download_bars(sym, start.isoformat(), end.isoformat())
            n = px.upsert_bars(sym, bars, db_path=DB, source="yfinance")
            done.append("%s:+%d" % (sym, n))
        except Exception as exc:  # noqa: BLE001
            errors[sym] = str(exc)[:160]
    with connect_ro() as c:
        span = {r[0]: r[1] for r in c.execute("SELECT symbol, max(date) FROM ohlc GROUP BY symbol")}
    return {"ok": not errors, "repaired": done, "errors": errors, "max_date": span}


def status():
    with connect_ro() as c:
        span = [{"symbol": r[0], "rows": r[1], "min": r[2], "max": r[3]}
                for r in c.execute("SELECT symbol, count(*), min(date), max(date) FROM ohlc GROUP BY symbol ORDER BY symbol")]
    files = sorted(p.name for p in OUT_DIR.glob("*.json")) if OUT_DIR.exists() else []
    return {"ok": True, "db": str(DB), "db_span": span, "overlay_dir": str(OUT_DIR),
            "overlay_files": files, "precompute": os.environ.get("CHART_PRECOMPUTE_V1", "0"),
            "load1": loadavg1()}


def main():
    ap = argparse.ArgumentParser(description="투자 차트 오버레이 사전계산 / prices.db 증분 복구")
    ap.add_argument("--all", action="store_true", help="전 종목 계산(기본은 라운드로빈 1심볼)")
    ap.add_argument("--symbol", default=None, help="한 종목만")
    ap.add_argument("--repair-db", action="store_true", help="prices.db 최근 구간 yfinance 증분 upsert")
    ap.add_argument("--days", type=int, default=20)
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        out = status()
    elif a.repair_db:
        out = repair_db(a.days)
    else:
        out = run(only=a.symbol, do_all=a.all)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
