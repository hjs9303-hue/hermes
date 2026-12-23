#!/usr/bin/env python3
"""261212-116: 가용 현금 기준 급락 단계별(-5%/-10%/-15%) 분할매수 래더 표.

원칙: 실제 수집 데이터만 쓴다. 기준가는 prices.db 일봉 종가(있으면) → portfolio_targets.json
가격 순으로 쓰고, 각 값의 출처·기준일을 결과에 같이 남긴다. 확인되지 않은 수치를 만들지 않는다.

산식
  단계 기준가 = 기준가 × (1 - 하락률)
  단계 투입액 = 가용현금 × 단계 비중(기본 30% / 30% / 40%)
  종목별 투입액 = 단계 투입액 × (그 종목 목표비중 / 단계 종목 목표비중 합)
  종목별 매수수량 = floor(종목별 투입액 / 단계 기준가)

저장: ~/.hermes/data/investment/cash_ladder.json
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
INV_DIR = os.path.expanduser("~/.hermes/data/investment")
TARGETS = os.path.join(INV_DIR, "portfolio_targets.json")
STATE = os.path.join(INV_DIR, "cash_ladder_state.json")
OUT = os.path.join(INV_DIR, "cash_ladder.json")
PRICES_DB = os.path.expanduser("~/.hermes/data/prices.db")

LEVELS = [5.0, 10.0, 15.0]
WEIGHTS = {5.0: 0.30, 10.0: 0.30, 15.0: 0.40}
MAX_AGE_DAYS = 10  # 종가가 이보다 오래되면 '오래됨' 표시


def _valid_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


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


def last_closes():
    """prices.db ohlc 에서 심볼별 마지막 종가."""
    out = {}
    if not os.path.isfile(PRICES_DB):
        return out
    try:
        con = sqlite3.connect("file:%s?mode=ro" % PRICES_DB, uri=True, timeout=5)
        rows = con.execute(
            "select symbol, date, close from ohlc o where date = "
            "(select max(date) from ohlc where symbol = o.symbol)"
        ).fetchall()
        con.close()
        for sym, date, close in rows:
            if _valid_num(close) and float(close) > 0:
                out[str(sym)] = {"price": float(close), "asof": str(date), "source": "prices.db 일봉 종가"}
    except Exception:
        return out
    return out


def base_prices():
    targets = _read_json(TARGETS, {})
    if not isinstance(targets, dict):
        targets = {}
    closes = last_closes()
    base = {}
    for sym, meta in (targets or {}).items():
        if not isinstance(meta, dict):
            continue
        weight = meta.get("target_pct")
        entry = {"weight_pct": float(weight) if _valid_num(weight) and 0 < float(weight) <= 100 else None}
        c = closes.get(sym)
        if c:
            entry.update(price=c["price"], asof=c["asof"], source=c["source"])
        elif _valid_num(meta.get("price")) and float(meta["price"]) > 0:
            entry.update(price=float(meta["price"]), asof="", source="portfolio_targets.json 기준가 (갱신일 미상)")
        if entry.get("price"):
            base[sym] = entry
    return base


def build(cash=None, who_note=""):
    if cash is not None and (not _valid_num(cash) or float(cash) < 0):
        return {"ok": False, "error": "가용 현금은 0 이상의 유한한 숫자여야 해요"}
    base = base_prices()
    if not base:
        return {"ok": False, "error": "기준가를 찾지 못했어요 (prices.db·portfolio_targets.json 비어 있음)"}
    today = datetime.now(KST).date()
    stale = []
    for sym, e in base.items():
        if e.get("asof"):
            try:
                d = datetime.strptime(e["asof"], "%Y-%m-%d").date()
                age = (today - d).days
                e["stale"] = age < 0 or age > MAX_AGE_DAYS
            except ValueError:
                e["stale"] = True
        else:
            e["stale"] = True
        if e["stale"]:
            stale.append(sym)

    weighted = {s: e for s, e in base.items() if e.get("weight_pct")}
    wsum = sum(e["weight_pct"] for e in weighted.values()) or 0.0
    levels = []
    for drop in LEVELS:
        deploy = (float(cash) * WEIGHTS[drop]) if cash is not None else None
        rows = []
        for sym, e in sorted(weighted.items(), key=lambda kv: -(kv[1]["weight_pct"] or 0)):
            tgt_price = e["price"] * (1 - drop / 100.0)
            share = (e["weight_pct"] / wsum) if wsum else 0.0
            amount = (deploy * share) if deploy is not None else None
            qty = int(amount // tgt_price) if (amount is not None and tgt_price > 0) else None
            rows.append({
                "symbol": sym,
                "weight_pct": round(e["weight_pct"], 1),
                "base_price": round(e["price"], 4),
                "target_price": round(tgt_price, 4),
                "amount": round(amount, 2) if amount is not None else None,
                "qty": qty,
                "source": e["source"],
                "asof": e.get("asof") or "",
                "stale": bool(e.get("stale")),
            })
        levels.append({
            "drop_pct": drop,
            "weight_pct": round(WEIGHTS[drop] * 100, 1),
            "deploy_amount": round(deploy, 2) if deploy is not None else None,
            "rows": rows,
        })
    return {
        "ok": True,
        "generated_at": datetime.now(KST).isoformat(),
        "cash": float(cash) if cash is not None else None,
        "cash_source": who_note or ("state" if cash is not None else "미입력"),
        "currency": "USD",
        "formula": "단계가 = 기준가×(1-하락률), 단계투입 = 현금×30/30/40%, 종목투입 = 단계투입×목표비중 비례, 수량 = floor(투입/단계가)",
        "base": {s: {k: e[k] for k in ("price", "asof", "source", "weight_pct", "stale") if k in e} for s, e in base.items()},
        "stale_symbols": stale,
        "levels": levels,
        "note": ("현금이 입력되지 않아 금액·수량은 비어 있어요" if cash is None else ""),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="가용 현금 기준 분할매수 래더")
    ap.add_argument("--cash", type=float, default=None, help="가용 현금 (비우면 state 파일 값)")
    ap.add_argument("--set-cash", type=float, default=None, help="가용 현금을 저장하고 생성")
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--print", action="store_true", help="결과를 표준출력으로")
    a = ap.parse_args(argv)

    for label, val in (("--cash", a.cash), ("--set-cash", a.set_cash)):
        if val is not None and (not _valid_num(val) or float(val) < 0):
            print(json.dumps({"ok": False, "error": f"{label}는 0 이상의 유한한 숫자여야 해요"}, ensure_ascii=False))
            return 2
    st = _read_json(STATE, {})
    if not isinstance(st, dict):
        print(json.dumps({"ok": False, "error": "현금 상태 파일 모양이 깨져 덮지 않았어요"}, ensure_ascii=False))
        return 1
    cash = a.set_cash if a.set_cash is not None else a.cash
    if a.set_cash is not None:
        st["cash"] = float(a.set_cash)
        st["updated_at"] = datetime.now(KST).isoformat()
        _write_json(STATE, st)
    if cash is None:
        cash = st.get("cash")

    res = build(cash, "cash_ladder_state.json" if st.get("cash") else "")
    if res.get("ok"):
        _write_json(a.out, res)
    if a.print or not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
