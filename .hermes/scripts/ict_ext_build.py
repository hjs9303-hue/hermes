#!/usr/bin/env python3
"""ict_ext_build.py — 261221-ICT-EXT1 ICT 4대 실전 확장 0토큰 사전계산.

1. 아침 1장 브리핑: Discount(OTE 0.62~0.79) 또는 유효 FVG/OB에 걸린 종목만 1줄씩
2. 매수 전 1초 브레이크: Premium(50% 위) 또는 매수측 유동성(직전 스윙고) 직전 자리 주의 배지
3. 종목별 1년 ICT 궁합표: 스윕+MSS+FVG/OB 백테스트 승률·평균 R + 고지로 6스테이지 비교
4. 내선 vs ICT 정석 복기: user_levels.json 의 그린 선과 스윕/OB/FVG 겹침률·+7일 적중률

- READ_ONLY: 주문·네트워크 없음. prices.db 읽기 전용, 결과 JSON만 쓴다.
- ICT_EXT_V1=0 이면 아무것도 쓰지 않고 종료(즉시 OFF).
- 출력: dashboard/data/ict_ext.json (35-ict-lab.js 가 /api/investment/ict-ext 로 읽음)
        ~/.hermes/data/invest_overlay/ict/ict_ext.json (정본 사본)
- 야간 자동 채점: 이 스크립트를 밤 크론/수동으로 다시 돌리면 복기가 갱신된다(멱등).
"""
from __future__ import annotations
import datetime, json, os, sqlite3, sys
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
DB = Path(os.environ.get("HERMES_PRICE_DB") or (HOME / "data" / "prices.db"))
DASH = Path(os.environ.get("HERMES_DASHBOARD") or (HOME / "services" / "runtime" / "dashboard"))
OUT = DASH / "data" / "ict_ext.json"
STATIC_OUT = DASH / "ict_ext.json"  # 261221-ICT-EXT1 정적 폴백 사본
CANON = HOME / "data" / "invest_overlay" / "ict" / "ict_ext.json"
USER_LEVELS = Path(os.environ.get("HERMES_USER_LEVELS") or (HOME / "data" / "invest_chart" / "user_levels.json"))
SYMBOLS = ["005930.KS", "005380.KS", "NVDA", "TQQQ", "TSLA", "BTC-USD"]
NAMES = {"005930.KS": "삼성전자", "005380.KS": "현대차", "NVDA": "엔비디아",
         "TQQQ": "TQQQ", "TSLA": "테슬라", "BTC-USD": "비트코인"}
sys.path.insert(0, str(HOME / "scripts"))
sys.path.insert(0, str(HOME / "scripts" / "investment"))


def flag_on() -> bool:
    return os.environ.get("ICT_EXT_V1", "1") != "0"


def load_bars(con, symbol):
    rows = con.execute(
        "SELECT date, open, high, low, close FROM ohlc WHERE symbol=? ORDER BY date",
        (symbol,)).fetchall()
    out = []
    for d, o, h, l, c in rows:
        try:
            o, h, l, c = float(o), float(h), float(l), float(c)
        except (TypeError, ValueError):
            continue
        if h < max(o, c) or l > min(o, c) or h < l or c <= 0:
            continue
        out.append({"time": str(d)[:10], "open": o, "high": h, "low": l, "close": c})
    return out


def _in(px, lo, hi):
    return lo is not None and hi is not None and min(lo, hi) <= px <= max(lo, hi)


def briefing_and_brake(sym, bars, ict):
    """1) 아침 브리핑 1줄(걸린 종목만) 2) 1초 브레이크 배지."""
    snap = ict.build_ict_snapshot(bars[-260:], symbol=sym, timeframe="1d")
    pd = snap.get("pd_ote") or {}
    px = bars[-1]["close"]
    hits = []
    if pd.get("in_ote_bull"):
        hits.append("Discount OTE(0.62~0.79) 구간")
    for z in snap.get("fvg_zones") or []:
        if z.get("direction") == "bull" and _in(px, z.get("bottom"), z.get("top")):
            hits.append("유효 FVG 안")
            break
    for o in snap.get("order_blocks") or []:
        if o.get("direction") == "bull" and _in(px, o.get("bottom"), o.get("top")):
            hits.append("유효 OB 안")
            break
    line = None
    if hits:
        line = "%s(%s) %s · %s · READ_ONLY 참고" % (
            NAMES.get(sym, sym), sym, format(px, ",g"), " + ".join(hits))
    # 1초 브레이크: Premium 이거나 직전 스윙고(매수측 유동성) 1.5% 아래
    reasons = []
    if pd.get("zone") == "premium":
        reasons.append("Premium(구간 50%% 위, 위치 %s)" % pd.get("position"))
    highs = [s["price"] for s in (snap.get("swings") or {}).get("highs") or [] if s["price"] > px]
    if highs:
        nearest = min(highs)
        gap = (nearest - px) / px * 100
        if gap <= 1.5:
            reasons.append("매수측 유동성(스윙고 %s) %.2f%% 직전" % (format(nearest, ",g"), gap))
    brake = {"symbol": sym, "name": NAMES.get(sym, sym), "price": px,
             "zone": pd.get("zone"), "position": pd.get("position"),
             "warn": bool(reasons),
             "badge": ("⚠️ READ_ONLY 주의: " + " · ".join(reasons)) if reasons else ""}
    return line, brake, snap


def _outcome(bars, i, stop, target, horizon=20):
    """진입 다음 봉부터 horizon 안에 목표/손절 중 먼저 닿는 쪽. R 단위 반환."""
    entry = bars[i]["close"]
    risk = entry - stop
    if risk <= 0:
        return None
    for j in range(i + 1, min(len(bars), i + 1 + horizon)):
        if bars[j]["low"] <= stop:
            return -1.0
        if bars[j]["high"] >= target:
            return (target - entry) / risk
    last = bars[min(len(bars) - 1, i + horizon)]["close"]
    return max(-1.0, min(2.0, (last - entry) / risk))


def _stats(rs):
    if not rs:
        return {"n": 0, "win_rate": None, "avg_r": None}
    return {"n": len(rs),
            "win_rate": round(sum(1 for r in rs if r > 0) / len(rs) * 100, 1),
            "avg_r": round(sum(rs) / len(rs), 2)}


def backtest_ict(bars):
    """최근 1년: 매도측 스윕 + MSS(직전 5봉 고점 종가 돌파) + FVG/OB 동반 시 진입.
    판단은 i 봉까지만(룩어헤드 금지), 목표 +2R, 손절 스윕 저점, 보유 20봉, 쿨다운 10봉."""
    if not bars:
        return _stats([])
    last = datetime.date.fromisoformat(bars[-1]["time"])
    start = max(30, next((k for k, b in enumerate(bars)
                          if datetime.date.fromisoformat(b["time"]) >= last - datetime.timedelta(days=365)),
                         30))
    rs, cool = [], -99
    for i in range(start, len(bars) - 1):
        if i - cool < 10:
            continue
        win = bars[max(0, i - 20):i]
        sweep_low, swept = None, False
        for k in range(max(1, i - 10), i + 1):
            lvl = min(b["low"] for b in bars[max(0, k - 20):k])
            if bars[k]["low"] < lvl and bars[k]["close"] > lvl:
                swept, sweep_low = True, bars[k]["low"]
        if not swept:
            continue
        mss = bars[i]["close"] > max(b["high"] for b in bars[max(0, i - 5):i])
        if not mss:
            continue
        fvg = any(bars[k]["low"] > bars[k - 2]["high"] for k in range(max(2, i - 5), i + 1))
        ob = (bars[i - 1]["close"] < bars[i - 1]["open"] and bars[i]["close"] > bars[i]["open"]
              and bars[i]["close"] >= bars[i - 1]["high"])
        if not (fvg or ob):
            continue
        entry = bars[i]["close"]
        r = _outcome(bars, i, sweep_low, entry + 2 * (entry - sweep_low))
        if r is not None:
            rs.append(r)
            cool = i
    return _stats(rs)


def backtest_kojro(bars, q):
    """고지로 비교: 200일선 위 + 20~50EMA 눌림 + 휩쏘 필터 충족 시 진입(같은 출구 규칙)."""
    closes = [b["close"] for b in bars]
    if len(closes) < 210:
        return _stats([])
    last = datetime.date.fromisoformat(bars[-1]["time"])
    start = max(205, next((k for k, b in enumerate(bars)
                           if datetime.date.fromisoformat(b["time"]) >= last - datetime.timedelta(days=365)),
                          205))
    rs, cool = [], -99
    for i in range(start, len(bars) - 1):
        if i - cool < 10:
            continue
        st = q.kojro_stage(closes[:i + 1])
        if not (st.get("above_200") and st.get("ema_pullback") and st.get("whipsaw_ok")):
            continue
        stop = min(b["low"] for b in bars[i - 9:i + 1])
        entry = bars[i]["close"]
        if entry - stop <= 0 or (entry - stop) / entry > 0.12:
            continue
        r = _outcome(bars, i, stop, entry + 2 * (entry - stop))
        if r is not None:
            rs.append(r)
            cool = i
    return _stats(rs)


def load_user_lines():
    """user_levels.json: {lines:[{symbol,price,kind,date}]} 또는 {SYM:[price,...]} 허용."""
    try:
        raw = json.loads(USER_LEVELS.read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    if isinstance(raw, dict) and isinstance(raw.get("lines"), list):
        for x in raw["lines"]:
            try:
                out.append({"symbol": str(x["symbol"]), "price": float(x["price"]),
                            "kind": str(x.get("kind") or ""), "date": str(x.get("date") or "")[:10]})
            except Exception:
                continue
    elif isinstance(raw, dict):
        for sym, vals in raw.items():
            for v in vals or []:
                try:
                    out.append({"symbol": str(sym), "price": float(v), "kind": "", "date": ""})
                except Exception:
                    continue
    return out


def review_my_lines(all_bars, snaps, ict):
    lines = load_user_lines()
    if not lines:
        return {"status": "NO_USER_LINES", "n": 0, "overlap_rate": None, "hit7_rate": None,
                "note": "그린 선 파일(user_levels.json)이 아직 없어 채점 대기 — 선을 내보내면 야간 재실행 시 자동 채점"}
    rows, overlapped, hit7, hit7_n = [], 0, 0, 0
    for ln in lines:
        bars = all_bars.get(ln["symbol"]) or []
        snap = snaps.get(ln["symbol"]) or {}
        levels = []
        for s in (snap.get("sweeps") or []):
            levels.append(("스윕", s.get("level")))
        for z in (snap.get("fvg_zones") or []):
            levels.append(("FVG", z.get("mid")))
        for o in (snap.get("order_blocks") or []):
            levels.append(("OB", (o.get("bottom", 0) + o.get("top", 0)) / 2 if o.get("top") else None))
        near = [k for k, v in levels if v and abs(v - ln["price"]) / ln["price"] <= 0.01]
        if near:
            overlapped += 1
        hit = None
        if bars and ln["date"]:
            idx = next((k for k, b in enumerate(bars) if b["time"] >= ln["date"]), None)
            if idx is not None and idx + 7 < len(bars):
                hit7_n += 1
                hit = any(b["low"] <= ln["price"] <= b["high"] for b in bars[idx + 1:idx + 8])
                hit7 += 1 if hit else 0
        rows.append({**ln, "overlap": near, "hit7": hit})
    return {"status": "OK", "n": len(lines),
            "overlap_rate": round(overlapped / len(lines) * 100, 1),
            "hit7_rate": round(hit7 / hit7_n * 100, 1) if hit7_n else None,
            "hit7_n": hit7_n, "rows": rows[:20]}


def main():
    if not flag_on():
        print(json.dumps({"ok": True, "status": "OFF", "flag": "ICT_EXT_V1=0"}, ensure_ascii=False))
        return 0
    import ict_engine as ict
    import quant_zero_math as q
    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=5)
    briefing, brakes, table, all_bars, snaps = [], [], [], {}, {}
    for sym in SYMBOLS:
        bars = load_bars(con, sym)
        all_bars[sym] = bars
        if len(bars) < 60:
            table.append({"symbol": sym, "name": NAMES.get(sym, sym), "status": "LOW_COVERAGE",
                          "bars": len(bars)})
            continue
        line, brake, snap = briefing_and_brake(sym, bars, ict)
        snaps[sym] = snap
        if line:
            briefing.append(line)
        brakes.append(brake)
        stage = q.kojro_stage([b["close"] for b in bars])
        table.append({"symbol": sym, "name": NAMES.get(sym, sym),
                      "as_of": bars[-1]["time"], "price": bars[-1]["close"],
                      "ict_1y": backtest_ict(bars), "kojro_1y": backtest_kojro(bars, q),
                      "kojro_stage": stage.get("stage"), "kojro_label": stage.get("label"),
                      "above_200": stage.get("above_200")})
    con.close()
    payload = {
        "ok": True, "status": "ready", "read_only": True, "flag_env": "ICT_EXT_V1",
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "briefing_lines": briefing,
        "briefing_note": "Discount OTE·유효 FVG/OB에 걸린 종목만" if briefing else "오늘은 OTE·FVG/OB에 걸린 종목 없음",
        "brakes": brakes, "compat_table": table,
        "my_lines_review": review_my_lines(all_bars, snaps, ict),
        "rules": "백테스트: 스윕+MSS+FVG/OB, +2R 목표·스윕저점 손절·20봉·쿨다운10, 룩어헤드 없음. 참고용 READ_ONLY.",
    }
    for p in (OUT, CANON, STATIC_OUT):
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    print(json.dumps({"ok": True, "briefing": len(briefing),
                      "brake_warn": sum(1 for b in brakes if b["warn"]),
                      "table": [(t["symbol"], (t.get("ict_1y") or {}).get("n"),
                                 (t.get("kojro_1y") or {}).get("n")) for t in table],
                      "my_lines": payload["my_lines_review"]["status"],
                      "out": str(OUT)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
