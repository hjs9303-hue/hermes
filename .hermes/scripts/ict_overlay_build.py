#!/usr/bin/env python3
"""ict_overlay_build.py — 261221-ICT-OVL1 ICT 오버레이 0토큰 사전계산.

- prices.db(ohlc) 를 읽어 1d/1wk ICT 스냅샷을 ict_engine.build_ict_snapshot 으로 계산한다.
- 출력: ~/.hermes/data/invest_overlay/ict/<SYM>_<TF>.json (+ _state.json)
        dashboard/data/ict_overlay.json  (35-ict-lab.js 가 부르는 기본 응답)
- READ_ONLY: 주문·네트워크 없음. routes/legacy.py·investment.py 무수정.
- ICT_OVERLAY_V1=0 이면 아무것도 쓰지 않고 종료(즉시 OFF).
- 1d/1wk 는 killzones: [] (구간 박스 없음, kst_session_clock 배지만).
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
DB = Path(os.environ.get("HERMES_PRICE_DB") or (HOME / "data" / "prices.db"))
OUT_DIR = Path(os.environ.get("HERMES_ICT_OVERLAY_DIR") or (HOME / "data" / "invest_overlay" / "ict"))
DASH = Path(os.environ.get("HERMES_DASHBOARD") or (HOME / "services" / "runtime" / "dashboard"))
DEFAULT_JSON = DASH / "data" / "ict_overlay.json"
STATE = OUT_DIR / "_state.json"
SCRIPTS = HOME / "scripts"
TFS = ("1d", "1wk")
# prices.db 보유 7종목 + SMT 기준자산 5종(있으면)
SYMBOLS = ["NVDA", "TQQQ", "TSLA", "BTC-USD", "GOOGL", "005380.KS", "005930.KS",
           "SPY", "QQQ", "SOXX", "ETH-USD", "^KS200"]
DEFAULT_SYM, DEFAULT_TF = "NVDA", "1d"
MOD_KR = {"ict": "ICT", "tg4": "TG4", "chabun": "차분", "kobong": "코봉", "ema": "EMA"}


def flag_on() -> bool:
    return os.environ.get("ICT_OVERLAY_V1", "1") != "0"


def connect_ro() -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=5)
    con.row_factory = sqlite3.Row
    return con


def load_bars(con, symbol: str) -> list[dict]:
    rows = con.execute(
        "SELECT date, open, high, low, close FROM ohlc WHERE symbol=? ORDER BY date", (symbol,)
    ).fetchall()
    out = []
    for r in rows:
        try:
            o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
        except (TypeError, ValueError):
            continue
        if h < max(o, c) or l > min(o, c) or h < l:
            continue
        out.append({"open": o, "high": h, "low": l, "close": c, "time": str(r["date"])})
    return out


def to_weekly(bars: list[dict]) -> list[dict]:
    """1d 봉을 ISO 주 단위로 합쳐 1wk 봉을 만든다(첫날 날짜·시가, 마지막 종가)."""
    weeks: dict[tuple, dict] = {}
    order = []
    for b in bars:
        try:
            d = datetime.date.fromisoformat(b["time"][:10])
        except Exception:
            continue
        key = d.isocalendar()[:2]
        w = weeks.get(key)
        if w is None:
            w = {"open": b["open"], "high": b["high"], "low": b["low"], "close": b["close"],
                 "time": b["time"][:10]}
            weeks[key] = w
            order.append(key)
        else:
            w["high"] = max(w["high"], b["high"])
            w["low"] = min(w["low"], b["low"])
            w["close"] = b["close"]
    return [weeks[k] for k in order]


def _mod_list(modules: dict) -> list[dict]:
    out = []
    for k, v in (modules or {}).items():
        if not isinstance(v, dict):
            continue
        score, mx = v.get("score"), v.get("max")
        pct = round(score / mx * 100) if (mx and score is not None) else None
        out.append({"id": k, "name": MOD_KR.get(k, k), "active": bool(v.get("active")),
                    "score": score, "max": mx, "pct": pct,
                    "weight": mx, "signal": ("%s/%s" % (score, mx)) if score is not None else "-"})
    return out


def _markers(snap: dict) -> list[dict]:
    """구조전환·스윕·FVG·OB 를 차트 마커로 변환(최근 것만, 최대 20개)."""
    ms = []
    for b in snap.get("structure_breaks") or []:
        t = str(b.get("time") or "")[:10]
        if not t:
            continue
        up = b.get("direction") == "bull"
        ms.append({"time": t, "kind": "mss", "text": ("BOS↑" if up else "BOS↓"),
                   "position": "belowBar" if up else "aboveBar",
                   "color": "#16a34a" if up else "#dc2626",
                   "shape": "arrowUp" if up else "arrowDown"})
    for s in snap.get("sweeps") or []:
        t = str(s.get("time") or "")[:10]
        if not t:
            continue
        ms.append({"time": t, "kind": "sweep", "text": "스윕",
                   "position": "aboveBar" if s.get("side") == "buy_side" else "belowBar",
                   "color": "#f59e0b", "shape": "circle"})
    for z in snap.get("fvg_zones") or []:
        t = str(z.get("time") or "")[:10]
        if not t:
            continue
        up = z.get("direction") == "bull"
        ms.append({"time": t, "kind": "fvg", "text": "FVG" + ("↑" if up else "↓"),
                   "position": "belowBar" if up else "aboveBar",
                   "color": "#2563eb" if up else "#9333ea", "shape": "square"})
    for o in snap.get("order_blocks") or []:
        t = str(o.get("time") or "")[:10]
        if not t:
            continue
        up = o.get("direction") == "bull"
        ms.append({"time": t, "kind": "ob", "text": "OB" + ("↑" if up else "↓"),
                   "position": "belowBar" if up else "aboveBar",
                   "color": "#0ea5e9" if up else "#ef4444", "shape": "circle"})
    ms.sort(key=lambda x: x["time"])
    return ms[-20:]


def build_one(engine, con, symbol: str, tf: str, bars_cache: dict) -> dict:
    if symbol not in bars_cache:
        bars_cache[symbol] = load_bars(con, symbol)
    d1 = bars_cache[symbol]
    bars = d1 if tf == "1d" else to_weekly(d1)
    if len(bars) < 10:
        return {"ok": True, "status": "no_data", "ticker": symbol, "timeframe": tf,
                "coverage_badge": "NO_DATA", "confluence_score": None, "modules": [],
                "markers": [], "killzones": [], "summary_ko": "가격 자료가 부족합니다."}
    snap = engine.build_ict_snapshot(bars, symbol=symbol, timeframe=tf)
    if not snap.get("active"):
        return {"ok": True, "status": "off" if snap.get("badge") == "OFF" else "low",
                "ticker": symbol, "timeframe": tf, "coverage_badge": snap.get("badge") or "OFF",
                "confluence_score": None, "modules": [], "markers": [], "killzones": [],
                "summary_ko": "ICT 오버레이 비활성/자료 부족입니다."}
    conf = snap.get("confluence") or {}
    payload = {
        "ok": True, "status": "ready", "ticker": symbol, "timeframe": tf,
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "data_as_of": str(bars[-1]["time"])[:10], "candles": len(bars),
        "read_only": True, "flag_env": "ICT_OVERLAY_V1",
        "coverage_badge": snap.get("badge") or "OK",
        "conflict_badge": "CONFLICT" if conf.get("conflict") else "",
        "confluence_score": snap.get("score"),
        "verdict": snap.get("verdict"),
        "coverage_label": snap.get("coverage_label"),
        "direction": snap.get("direction"),
        "kst_session_clock": snap.get("kst_session_clock"),
        "modules": _mod_list(snap.get("modules")),
        "markers": _markers(snap),
        "killzones": [],  # 1d/1wk 는 구간 박스 없음(정본 스펙)
        "summary_ko": ("ICT %s %s · 점수 %s · %s" % (symbol, tf, snap.get("score"),
                                                       snap.get("verdict") or "")),
        "snapshot": snap,
    }
    return payload


def main() -> int:
    ap = argparse.ArgumentParser(description="ICT 오버레이 사전계산 (READ_ONLY)")
    ap.add_argument("--symbol", default="", help="한 종목만")
    ap.add_argument("--tf", default="", choices=["", "1d", "1wk"])
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    if args.status:
        st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        print(json.dumps(st, ensure_ascii=False)[:800])
        return 0
    if not flag_on():
        print("ICT_OVERLAY_V1=0 — 계산하지 않음")
        return 0
    if not DB.exists():
        print("prices.db 없음:", DB)
        return 2

    sys.path.insert(0, str(SCRIPTS / "investment"))
    import ict_engine  # noqa: E402

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DEFAULT_JSON.parent.mkdir(parents=True, exist_ok=True)
    con = connect_ro()
    try:
        syms = [args.symbol] if args.symbol else SYMBOLS
        tfs = [args.tf] if args.tf else list(TFS)
        bars_cache: dict = {}
        written, skipped = [], []
        for sym in syms:
            if sym not in bars_cache:
                bars_cache[sym] = load_bars(con, sym)
            if not bars_cache[sym]:
                skipped.append(sym)
                continue
            for tf in tfs:
                p = build_one(ict_engine, con, sym, tf, bars_cache)
                if p.get("status") == "no_data":
                    skipped.append("%s_%s" % (sym, tf))
                    continue
                fp = OUT_DIR / ("%s_%s.json" % (sym.replace("^", "").replace(".", "_"), tf))
                tmp = fp.with_suffix(".json.tmp")
                tmp.write_text(json.dumps(p, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
                os.replace(tmp, fp)
                written.append(fp.name)
        # 기본 응답(35-ict-lab.js 는 쿼리 없이 부른다) = NVDA 1d
        dflt = OUT_DIR / ("%s_%s.json" % (DEFAULT_SYM, DEFAULT_TF))
        if dflt.exists():
            env = json.loads(dflt.read_text(encoding="utf-8"))
            env["data"] = {k: env.get(k) for k in ("status", "coverage_badge", "confluence_score", "modules")}
            tmp = DEFAULT_JSON.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(env, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            os.replace(tmp, DEFAULT_JSON)
        st = {"updated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
              "written": len(written), "files": written[-40:], "skipped": skipped,
              "default": DEFAULT_SYM + "_" + DEFAULT_TF}
        STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(st, ensure_ascii=False)[:600])
        return 0
    finally:
        con.close()


if __name__ == "__main__":
    raise SystemExit(main())
