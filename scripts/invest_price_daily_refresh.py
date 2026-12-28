#!/usr/bin/env python3
# ruff: noqa: E501  # 레거시 장문 한글 주석·문자열 줄길이(E501)만 제외 — F/E 치명 오류는 0건 유지
"""투자 일간 가격 새로고침 + prices.db(ohlc) 동시 갱신 (PRICES_DB_SYNC_V1=0 시 DB 갱신 OFF).
실패 방어: 성공 0건이면 옛 파일을 건드리지 않고 종료 1.
일부 실패면 실패 종목의 옛 가격을 보존해 병합하고 종료 1로 알린다."""
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
    def _atomic_write_bytes(path, data, **kw):
        with open(path, "wb") as _f:
            _f.write(data)
import argparse
import datetime
import json
import os
import pathlib
import sqlite3
import sys
import urllib.parse
import urllib.request

try:  # 261227 INVEST_DECIMAL_GUARD_V1 — 가격 반올림·등락률 Decimal 가드레일(없어도 기존 round 로 돈다)
    import quant_zero_math as _qzm
except Exception:  # pragma: no cover
    _qzm = None

SYMS = ["TQQQ", "NVDA", "TSLA", "GOOGL", "BTC-USD", "005380.KS", "005930.KS", "^KS11", "^KQ11"]
DB_SYMS = {"TQQQ", "NVDA", "TSLA", "GOOGL", "BTC-USD", "005380.KS", "005930.KS"}

def _upsert_ohlc(sym, bars):
    if os.getenv("PRICES_DB_SYNC_V1", "1") == "0" or sym not in DB_SYMS or not bars:
        return
    dbp = pathlib.Path.home() / ".hermes/data/prices.db"
    if not dbp.exists():
        return
    now_iso = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    con = sqlite3.connect(str(dbp), timeout=10)
    try:
        con.executemany(
            "INSERT OR REPLACE INTO ohlc (symbol,date,open,high,low,close,volume,source,updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
            [(sym, b["date"], b["open"], b["high"], b["low"], b["close"], b["volume"], "yahoo_chart", now_iso) for b in bars],
        )
        con.commit()
    finally:
        con.close()

def fetch(s):
    u = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(s)}?range=10d&interval=1d"
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    d = json.load(urllib.request.urlopen(req, timeout=15))
    r = d["chart"]["result"][0]
    ts_list = r.get("timestamp") or []
    q = r["indicators"]["quote"][0]
    opens = q.get("open") or []
    highs = q.get("high") or []
    lows = q.get("low") or []
    closes = q.get("close") or []
    vols = q.get("volume") or []
    bars = []
    for i, ts in enumerate(ts_list):
        c = closes[i] if i < len(closes) else None
        if c is None:
            continue
        dt_s = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).date().isoformat()
        bars.append({
            "date": dt_s,
            "open": float(opens[i]) if i < len(opens) and opens[i] is not None else float(c),
            "high": float(highs[i]) if i < len(highs) and highs[i] is not None else float(c),
            "low": float(lows[i]) if i < len(lows) and lows[i] is not None else float(c),
            "close": float(c),
            "volume": float(vols[i]) if i < len(vols) and vols[i] is not None else 0.0,
        })
    if not bars:
        raise ValueError("빈 종가")
    _upsert_ohlc(s, bars)
    last = bars[-1]
    return {"price": last["close"], "date": last["date"]}

def _compute_4pillar_item(sym, closes, last_date, existing_item, tg_data, today_d):
    import quant_zero_math as qzm
    age_days = max(0, (today_d - datetime.date.fromisoformat(last_date)).days)
    stale = age_days >= 3
    # 0-token RSI(14) & MACD(12,26,9) & BB(20)
    rsi = 50.0
    if len(closes) >= 15:
        gains, losses = [], []
        for i in range(len(closes) - 14, len(closes)):
            diff = closes[i] - closes[i - 1]
            gains.append(max(0.0, diff))
            losses.append(max(0.0, -diff))
        ag, al = sum(gains) / 14.0, sum(losses) / 14.0
        rsi = 100.0 if al == 0 else qzm.round_half_up(100.0 - (100.0 / (1.0 + ag / al)), 1)
    macd_bull = False
    if len(closes) >= 35:
        e12 = qzm.ema_series(closes, 12)
        e26 = qzm.ema_series(closes, 26)
        macd_line = [a - b for a, b in zip(e12, e26)]
        sig_line = qzm.ema_series(macd_line[-20:], 9)
        if macd_line and sig_line:
            macd_bull = macd_line[-1] > sig_line[-1]
    bb_squeeze_turn = False
    if len(closes) >= 20:
        w = closes[-20:]
        m20 = sum(w) / 20.0
        sd = (sum((x - m20) ** 2 for x in w) / 20.0) ** 0.5
        if sd > 0 and closes[-1] > m20 - sd and closes[-1] <= m20 + 1.5 * sd:
            bb_squeeze_turn = True
    ex = existing_item or {}
    ich = ex.get("ichimoku") or {}
    ich_above = ich.get("cloud") == "구름위"
    if not ich and len(closes) >= 52:
        tenkan = (max(closes[-9:]) + min(closes[-9:])) / 2.0
        kijun = (max(closes[-26:]) + min(closes[-26:])) / 2.0
        ich_above = closes[-1] > max(tenkan, kijun)
    # 2기둥(자리): 최근 20봉 고저 대비 0.382~0.618 골든존 / 지지선
    in_golden = False
    near_support = False
    if len(closes) >= 20:
        hi20, lo20 = max(closes[-20:]), min(closes[-20:])
        if hi20 > lo20:
            pos = (closes[-1] - lo20) / (hi20 - lo20)
            in_golden = 0.382 <= pos <= 0.65
            near_support = pos <= 0.382
    # 4기둥(텔레그램 노하우·수급): tg_playbooks.json 키워드/플레이북 수 기반 0~25 정규화 + 금기 브레이크
    kw_cnt = len(tg_data.get("detected_indicator_keywords") or [])
    pb = tg_data.get("pdf_playbooks") or {}
    pb_cnt = sum(len(v) for v in pb.values() if isinstance(v, list))
    tg_base = min(15, kw_cnt + (pb_cnt // 2))
    tg_bonus = 10 if (macd_bull and not stale and rsi < 70) else (5 if not stale else 0)
    tg_rules = {
        "score": min(25, tg_base + tg_bonus),
        "taboo_hit": bool(rsi >= 75),
    }
    indicators = {
        "ichimoku_above_cloud": ich_above,
        "ict_mss_bull": bool(len(closes) >= 5 and closes[-1] > max(closes[-5:-1])),
        "in_golden_or_ote": in_golden,
        "near_fvg_or_ob": bool(len(closes) >= 10 and closes[-1] > sum(closes[-10:]) / 10.0),
        "near_support": near_support,
        "bb_squeeze_turn": bb_squeeze_turn,
        "macd_bull": macd_bull,
        "rsi": rsi,
        "stale": stale,
    }
    res = qzm.score_4pillars(closes, indicators=indicators, tg_rules=tg_rules)
    name_map = {
        "TSLA": "테슬라", "005380.KS": "현대차", "TQQQ": "TQQQ",
        "GOOGL": "구글", "005930.KS": "삼성전자", "BTC-USD": "비트코인", "NVDA": "엔비디아",
    }
    st = res.get("status", "WAIT")
    if stale:
        badge, summary = "⚠️ 가격 오래됨", f"최근 가격이 {age_days}일 전이에요 (STALE · 브레이크)"
    elif st == "BRAKE_1S":
        badge, summary = "🛑 과열 브레이크", f"RSI {rsi} 과열 또는 금기 조건으로 브레이크"
    elif st == "WATCH":
        badge, summary = "🟢 상승 유지", "4기둥 점수가 양호해 관심 유지 구간이에요"
    elif st == "CONFLICT":
        badge, summary = "🟡 단기 반등", "신호가 엇갈려 분할·관망이 유리해요"
    else:
        badge, summary = "⚪ 대기", "추세·자리 조건이 아직 부족해요"
    out = dict(ex)
    out.update({
        "symbol": sym,
        "name": ex.get("name") or name_map.get(sym, sym),
        "last_date": last_date,
        "age_days": age_days,
        "close": qzm.round_half_up(closes[-1], 2),
        "is_stale": stale,
        "score": res.get("score", 0),
        "pillars": res.get("pillars", [0, 0, 0, 0]),
        "status": st,
        "brake_1s": bool(res.get("brake_1s")),
        "rsi14": rsi,
        "plain_badge": badge,
        "plain_summary": summary,
        "plain_freshness": f"{last_date} 기준" + (" · STALE" if stale else ""),
        "read_only": True,
    })
    return out


def _hermes_home():
    if os.getenv("HERMES_HOME"):
        return pathlib.Path(os.getenv("HERMES_HOME"))
    h = pathlib.Path.home() / ".hermes"
    if (h / "data/prices.db").exists() or (h / "state").exists():
        return h
    return pathlib.Path("/home/fred9303/.hermes")


def refresh_4pillar_and_shadow_grade():
    """prices.db + tg_playbooks.json 으로 4기둥 4/4 점수 갱신 + shadow_log 세후 채점."""
    _h = _hermes_home()
    scripts_dir = str(_h / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import quant_zero_math as qzm

    dbp = _h / "data/prices.db"
    sc_p = _h / "state/invest_4pillar_scores.json"
    tg_p = _h / "state/tg_playbooks.json"
    sum_p = _h / "services/runtime/dashboard/static/shared/invest_shadow_summary.json"
    log_p = _h / "state/invest_shadow_log.jsonl"

    if os.getenv("PILLAR4_FULL_V1", "1") != "0" and dbp.exists():
        old_items = {}
        if sc_p.exists():
            try:
                old_doc = json.loads(sc_p.read_text(encoding="utf-8"))
                for it in (old_doc.get("items") or []):
                    if it.get("symbol"):
                        old_items[it["symbol"]] = it
            except Exception:
                pass
        tg_data = {}
        if tg_p.exists():
            try:
                tg_data = json.loads(tg_p.read_text(encoding="utf-8"))
            except Exception:
                pass
        today_d = datetime.date.today()
        con = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=10)
        items = []
        try:
            order_syms = ["TSLA", "005380.KS", "TQQQ", "GOOGL", "005930.KS", "BTC-USD", "NVDA"]
            for sym in order_syms:
                rows = con.execute(
                    "SELECT date, close FROM ohlc WHERE symbol=? ORDER BY date DESC LIMIT 250",
                    (sym,),
                ).fetchall()
                if not rows:
                    continue
                rows.reverse()
                closes = [float(r[1]) for r in rows if r[1] is not None]
                last_date = str(rows[-1][0])[:10]
                if closes:
                    items.append(_compute_4pillar_item(sym, closes, last_date, old_items.get(sym), tg_data, today_d))
        finally:
            con.close()
        if items:
            doc = {
                "ts": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                "order_enabled": False,
                "mode": "READ_ONLY",
                "pillars_connected": "4/4 (고지로 5·20·40·200 + 일목 + BB·RSI·MACD + tg_playbooks)",
                "missing": [],
                "items": items,
            }
            _atomic_write_text(sc_p, json.dumps(doc, ensure_ascii=False, indent=2))

    _append_invest_shadow_daily()
    if os.getenv("SHADOW_GRADE_V1", "1") != "0":
        grade = qzm.grade_shadow_file(str(log_p), str(dbp))
        lines = 0
        if log_p.exists():
            lines = sum(1 for ln in log_p.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip())
        grade["log_lines"] = lines
        sum_p.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(sum_p, json.dumps(grade, ensure_ascii=False, indent=2))
        return grade
    return {"enabled": False}


def main(fetch_fn=fetch, path=None):
    ap = argparse.ArgumentParser(description="투자 일간 가격 새로고침 (~/invest/price_daily.json + prices.db 동시 저장)")
    ap.add_argument("--refresh-4pillar", action="store_true", help="가격 다운로드 없이 4기둥 점수·복기 채점만 갱신")
    args = ap.parse_args()
    if args.refresh_4pillar:
        res = refresh_4pillar_and_shadow_grade()
        print(json.dumps({"ok": True, "shadow_grade": res}, ensure_ascii=False))
        return 0
    p = path or pathlib.Path.home() / "invest/price_daily.json"
    old = {}
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("prices"), dict):
                raise ValueError("옛 가격 파일 모양 깨짐")
            old = data["prices"]
        except Exception as e:
            print(json.dumps({"ok": False, "error": "옛 가격 파일 깨짐, 원본 보존", "detail": str(e)[:80]}, ensure_ascii=False), file=sys.stderr)
            return 1
    out = {}
    errors = {}
    for s in SYMS:
        try:
            out[s] = fetch_fn(s)
        except Exception as e:
            errors[s] = str(e)[:80]
            if isinstance(old.get(s), dict) and "price" in old[s]:
                out[s] = old[s]
    if len(errors) == len(SYMS):
        print(json.dumps({"ok": False, "error": "전부 실패, 옛 파일 보존", "errors": errors}, ensure_ascii=False), file=sys.stderr)
        return 1
    p.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(p, json.dumps({"updated": datetime.datetime.now().isoformat(), "prices": out, "errors": errors}, ensure_ascii=False, indent=1))
    if path is None:
        try:
            refresh_4pillar_and_shadow_grade()
        except Exception as exc:
            print("REFRESH_4PILLAR_WARN", str(exc)[:160], file=sys.stderr)
    print(json.dumps({"ok": not errors, "prices": out, "errors": errors}, ensure_ascii=False))
    return 1 if errors else 0




# INVEST_SHADOW_DAILY_V1 (READ_ONLY daily snapshot, 롤백: INVEST_SHADOW_DAILY_V1=0)
def _append_invest_shadow_daily():
    import json as _j
    import os as _o
    import time as _t
    if _o.environ.get("INVEST_SHADOW_DAILY_V1", "1") == "0":
        return
    _h = _hermes_home()
    _sc_p, _out_p = _h / "state/invest_4pillar_scores.json", _h / "state/invest_shadow_log.jsonl"
    if not _sc_p.exists():
        return
    _today = _t.strftime("%Y-%m-%d")
    _ex = _out_p.read_text(encoding="utf-8", errors="ignore") if _out_p.exists() else ""
    if f'"date": "{_today}"' in _ex or f'"date":"{_today}"' in _ex:
        return
    _sc = _j.loads(_sc_p.read_text(encoding="utf-8"))
    _rec = {
        "date": _today,
        "ts": _t.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "mode": "READ_ONLY",
        "order_enabled": False,
        "items": [{"symbol": x.get("symbol") or x.get("name"), "score": x.get("score"), "state": x.get("state") or x.get("plain_badge"), "close": x.get("close") or x.get("price")} for x in (_sc.get("scores") or _sc.get("items") or [])],
    }
    with _out_p.open("a", encoding="utf-8") as _f:
        _f.write(_j.dumps(_rec, ensure_ascii=False) + "\n")
try:
    _append_invest_shadow_daily()
except Exception as _exc:
    print("SHADOW_DAILY_WARN", str(_exc)[:160], file=sys.stderr)




def refresh_coin_signals_ccxt():
    try:
        import ccxt
        import json
        ex = ccxt.binance({'enableRateLimit': True})
        coins = []
        for sym in ('BTC/USDT', 'ETH/USDT'):
            t = ex.fetch_ticker(sym)
            ohlcv = ex.fetch_ohlcv(sym, timeframe='1d', limit=20)
            closes = [c[4] for c in ohlcv]
            deltas = [closes[i]-closes[i-1] for i in range(1, len(closes))]
            avg_g = sum(max(d,0) for d in deltas[-14:])/14.0
            avg_l = sum(max(-d,0) for d in deltas[-14:])/14.0 or 1e-9
            rsi = (_qzm.round_half_up(100.0 - (100.0 / (1.0 + avg_g/avg_l)), 1) if _qzm is not None else round(100.0 - (100.0 / (1.0 + avg_g/avg_l)), 1))
            pct24 = (_qzm.round_half_up(t.get('percentage') or 0, 2) if _qzm is not None else round(t.get('percentage') or 0, 2))
            coins.append({'symbol': sym, 'last': t['last'], 'pct_24h': pct24, 'rsi14': rsi})
        _atomic_write_text(pathlib.Path('/home/fred9303/.hermes/state/coin_signals.json'), json.dumps({'coins': coins}, ensure_ascii=False, indent=2))
        return len(coins)
    except Exception as exc:
        print("CCXT_WARN", str(exc)[:160], file=sys.stderr)
        return 0


def compute_fast_stats_polars():
    try:
        import json
        import pathlib
        import polars as pl
        p = pathlib.Path('/home/fred9303/.hermes/state/coin_signals.json')
        if not p.exists():
            return False
        coins = json.loads(p.read_text(encoding='utf-8')).get('coins', [])
        if not coins:
            return False
        df = pl.DataFrame(coins)
        summary = {'count': df.height, 'avg_rsi': (_qzm.round_half_up(float(df['rsi14'].mean()), 1) if _qzm is not None else round(float(df['rsi14'].mean()), 1))}
        _atomic_write_text(pathlib.Path('/home/fred9303/.hermes/state/polars_stats.json'), json.dumps(summary, ensure_ascii=False))
        return True
    except Exception as exc:
        print("POLARS_WARN", str(exc)[:160], file=sys.stderr)
        return False


def warm_invest_redis_cache():
    import pathlib
    import redis
    r = redis.Redis(host='127.0.0.1', port=6379, decode_responses=True)
    p = pathlib.Path('/home/fred9303/.hermes/services/runtime/dashboard/static/invest_entry_board.json')
    if not p.exists():
        p = pathlib.Path('/home/fred9303/.hermes/state/invest_entry_board.json')
    if p.exists():
        raw = p.read_text(encoding='utf-8')
        r.set('hermes:cache:invest_entry_board', raw, ex=300)
        return len(raw)
    return 0

if __name__ == "__main__":
    try:
        print("REDIS_WARM", warm_invest_redis_cache(), file=sys.stderr)
    except Exception as exc:
        print("REDIS_WARN", str(exc)[:160], file=sys.stderr)
    print("CCXT_COINS", refresh_coin_signals_ccxt(), file=sys.stderr)
    print("POLARS_STATS", compute_fast_stats_polars(), file=sys.stderr)
    # 261228-IDEA-5: econ_calendar.json 2026-09 정체 복구 — 이 기존 daily 작업이 매일 1회 갱신한다.
    # 새 타이머 0개. 롤백: ECON_CAL_RECOVER_V1=0 이면 econ_calendar_sync 가 no-op.
    try:
        if os.getenv("ECON_CAL_RECOVER_V1", "1").strip() != "0":
            sys.path.insert(0, os.path.expanduser("~/.hermes/scripts/investment"))
            import econ_calendar_sync as _econ_sync
            _econ_res = _econ_sync.sync()
            print("ECON_CAL_SYNC", json.dumps({k: _econ_res.get(k) for k in ("ok", "count", "written")}, ensure_ascii=False), file=sys.stderr)
    except Exception as exc:
        print("ECON_CAL_SYNC_WARN", str(exc)[:160], file=sys.stderr)
    raise SystemExit(main())
