#!/usr/bin/env python3
import datetime, json, math, os, pathlib, re, sys, urllib.request
import yfinance as yf
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

try:  # 261227-P1-INVEST-TOP6-DATA (02): 미국장 ET 기준(DST 자동) 개장 판정
    _inv_dir = str(pathlib.Path.home() / ".hermes" / "scripts" / "investment")
    if _inv_dir not in sys.path:
        sys.path.insert(0, _inv_dir)
    from market_calendar_lite import is_us_market_open as _is_us_market_open
except Exception:  # 모듈이 없어도 기존 로직으로 계속 돈다
    _is_us_market_open = None

# 백테스트는 통합 엔진(libs.backtest.unified_engine) 한 곳에서 계산한다.
# 레이더의 진입 신호(RSI/EMA20/볼린저)와 청산 규칙(+4%/-3%/10일)이
# backtest_service·CLI 와 동일한 승률·PF·MDD·샤프를 내도록 맞춘 것.
try:
    sys.path.insert(0, str(pathlib.Path.home() / ".hermes"))
    from libs.backtest.unified_engine import quick_chabun_backtest as _quick_chabun_backtest
except Exception:  # 엔진이 없어도 레이더는 계속 돈다
    _quick_chabun_backtest = None

TICKERS = [
    ("엔비디아", "NVDA", "US"),
    ("테슬라", "TSLA", "US"),
    ("구글", "GOOGL", "US"),
    ("비트코인", "BTC-USD", "CRYPTO"),
    ("현대차", "005380.KS", "KR"),
    ("삼성전자", "005930.KS", "KR"),
]

def market_open(mkt, now=None):
    # 261227-P1-INVEST-TOP6-DATA (02): 미국장은 고정 KST 숫자 대신 ET 기준(DST 자동) 개장으로 판정.
    # 롤백: RADAR_DST_V1=0 → 기존 고정 창(22:55~06:15 KST).
    if os.environ.get("RADAR_DST_V1", "1") != "0" and _is_us_market_open is not None:
        if now is None:
            now = datetime.datetime.now().astimezone()
        elif now.tzinfo is None:
            now = now.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
        if mkt == "CRYPTO": return True
        if mkt == "KR":
            k = now.astimezone(datetime.timezone(datetime.timedelta(hours=9)))
            hhmm = k.hour * 100 + k.minute
            wd = k.weekday()
            return wd < 5 and (855 <= hhmm <= 1535)
        if mkt == "US":
            return bool(_is_us_market_open(now))
        return True
    now = datetime.datetime.now() if now is None else now
    hhmm = now.hour * 100 + now.minute
    wd = now.weekday()
    if mkt == "CRYPTO": return True
    if mkt == "KR": return wd < 5 and (855 <= hhmm <= 1535)
    if mkt == "US": return (wd < 5 and hhmm >= 2255) or (1 <= wd <= 5 and hhmm <= 615)
    return True

def ema(vals, span):
    if not vals: return []
    k = 2 / (span + 1)
    out = [vals[0]]
    for v in vals[1:]: out.append(v * k + out[-1] * (1 - k))
    return out

def calc_rsi(closes, period=14):
    if len(closes) < period + 1: return 50.0
    gains = [max(closes[i]-closes[i-1], 0.0) for i in range(1, len(closes))]
    losses = [max(closes[i-1]-closes[i], 0.0) for i in range(1, len(closes))]
    ag = sum(gains[-period:]) / period
    al = sum(losses[-period:]) / period
    return 100.0 if al == 0 else round(100 - (100 / (1 + ag/al)), 1)

def _backtest_1y_legacy(closes):
    wins, losses = 0, 0
    e20 = ema(closes, 20)
    for i in range(25, len(closes) - 10):
        rsi_i = calc_rsi(closes[:i+1], 14)
        if rsi_i <= 38 or (abs(closes[i] - e20[i])/e20[i] <= 0.015 and closes[i] > closes[i-1]):
            entry = closes[i]
            fut = closes[i+1:i+11]
            if max(fut) >= entry * 1.04: wins += 1
            elif min(fut) <= entry * 0.97: losses += 1
    tot = wins + losses
    return {"trades": tot, "win_rate_pct": round(wins/tot*100, 1) if tot else None}

def backtest_1y(closes, highs=None, lows=None, vols=None, dates=None):
    """1년 일봉 백테스트 — 통합 엔진과 같은 규칙(+4%/-3%/10일)으로 계산."""
    if _quick_chabun_backtest is not None:
        try:
            return _quick_chabun_backtest(closes, highs=highs, lows=lows, volumes=vols, dates=dates)
        except Exception:
            pass
    return _backtest_1y_legacy(closes)

def plot_chart(sym, name, closes, stop_loss, out_png):
    import sys as _sys; _sys.path.insert(0, str(pathlib.Path.home() / '.hermes/scripts'))
    import modern_chart_engine as _mc
    _mc.render_chart(sym, interval='1d', period='6mo', out_path=out_png)
    return

    c = closes[-60:]
    e20 = ema(closes, 20)[-60:]
    e60 = ema(closes, 60)[-60:]
    fig, ax = plt.subplots(figsize=(8, 4), dpi=130)
    ax.plot(c, label="Close", linewidth=1.6, color="#1f2937")
    ax.plot(e20, label="EMA20", linewidth=1.1, color="#2563eb")
    ax.plot(e60, label="EMA60", linewidth=1.1, color="#ea580c")
    ax.axhline(stop_loss, linestyle="--", color="#dc2626", linewidth=1.0, label=f"Stop {stop_loss}")
    ax.set_title(f"{sym} 60D & EMA20/60", fontsize=11)
    ax.legend(loc="best", fontsize=8)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(out_png)
    plt.close(fig)

chart_dir = pathlib.Path.home() / "hot_cache/radar_charts"
chart_dir.mkdir(parents=True, exist_ok=True)
last_p = pathlib.Path.home() / ".hermes/runtime/state/chabun_radar_last.json"
prev = {r["sym"]: r for r in json.loads(last_p.read_text()).get("results", [])} if last_p.exists() else {}

results = []
alerts = []
for name, sym, mkt in TICKERS:
    if not market_open(mkt) and sym in prev and "err" not in prev[sym]:
        row = dict(prev[sym])
        row["market_state"] = "closed_cached"
        # 장 마감 캐시가 예전 지표 스키마(PF/MDD 없음)면 표시해 둔다 — 다음 장 시작에 갱신된다.
        bt = row.get("backtest_1y") or {}
        if isinstance(bt, dict) and "profit_factor" not in bt:
            row["backtest_stale"] = True
        results.append(row)
        continue
    try:
        t = yf.Ticker(sym)
        df_d = t.history(period="1y", interval="1d")
        df_w = t.history(period="1y", interval="1wk")
        df_d = df_d[df_d["Close"].notna()]
        dates = [str(x)[:10] for x in df_d.index]
        closes = [float(x) for x in df_d["Close"]]
        highs = [float(x) for x in df_d["High"]]
        lows = [float(x) for x in df_d["Low"]]
        vols = [float(x) if x == x else 0.0 for x in df_d["Volume"]]
        w_closes = [float(x) for x in df_w["Close"].dropna()]
        px = closes[-1]
        e20, e60 = ema(closes, 20)[-1], ema(closes, 60)[-1]
        we20 = ema(w_closes, 20)[-1] if len(w_closes) >= 20 else e60
        weekly_trend = "UP" if w_closes[-1] >= we20 else "DOWN"

        sma20 = sum(closes[-20:]) / 20
        std20 = math.sqrt(sum((x - sma20)**2 for x in closes[-20:]) / 20)
        bb_up, bb_lo = sma20 + 2*std20, sma20 - 2*std20
        rsi = calc_rsi(closes, 14)
        vol_ratio = round(vols[-1] / (sum(vols[-21:-1])/20), 2) if len(vols) >= 21 and sum(vols[-21:-1]) > 0 else 1.0

        signals = []
        if px <= bb_lo * 1.015: signals.append("볼린저 하단 터치")
        if abs(px - e20) / e20 <= 0.018 and e20 > e60: signals.append("상승추세 EMA20 리테스트")
        if rsi <= 35: signals.append(f"RSI 과매도({rsi})")
        elif rsi >= 72: signals.append(f"RSI 과열({rsi})")
        if vol_ratio >= 2.0: signals.append(f"[코봉] 볼륨스파이크({vol_ratio}x)")
        prev_hi20, prev_lo20 = max(closes[-21:-1]), min(closes[-21:-1])
        if closes[-2] <= prev_hi20 and px > prev_hi20: signals.append("[코봉] 저항→지지 플립")
        elif px <= prev_lo20 * 1.01: signals.append("[코봉] 20일 저점 지지 테스트")

        stop_loss = round(min(closes[-10:]) * 0.985, 2)
        bt = backtest_1y(closes, highs, lows, vols, dates)
        chart_path = str(chart_dir / f"{sym.replace('.','_')}.png")
        if signals:
            plot_chart(sym, name, closes, stop_loss, chart_path)

        item = {
            "name": name, "sym": sym, "market_state": "open",
            "price": round(px, 2), "weekly_trend": weekly_trend,
            "ema20": round(e20, 2), "ema60": round(e60, 2),
            "bb_lo": round(bb_lo, 2), "rsi": rsi, "vol_ratio": vol_ratio,
            "stop_loss": stop_loss, "backtest_1y": bt,
            "signals": signals, "chart_png": chart_path if signals else None
        }
        results.append(item)
        if len(signals) >= 1 and any("과열" not in s for s in signals):
            alerts.append(item)
    except Exception as e:
        results.append({"name": name, "sym": sym, "err": str(e)[:60]})


if alerts:
    try:
        import urllib.request as _ur, time as _tm
        _cd_p = pathlib.Path("/tmp/radar_ntfy_cooldown.json")
        _cd = json.loads(_cd_p.read_text()) if _cd_p.exists() else {}
        _now = _tm.time()
        _send = []
        for a in alerts[:5]:
            # 261211-11: 숫자만 다른 같은 신호(RSI 과매도(29.0)→(28.9))는 한 신호로 본다.
            _sig_norm = sorted(re.sub(r"\([\d.,]+\)", "", s).strip() for s in a.get("signals", []))
            _k = f"{a.get('sym')}:{'|'.join(_sig_norm)}"
            if _now - _cd.get(_k, 0) >= 21600:
                _send.append(f"{a.get('name', a.get('sym'))} ({a.get('price')}): {', '.join(a.get('signals', []))}")
                _cd[_k] = _now
        if _send:
            _body = "\n".join(_send)
            try:
                _sd = str(pathlib.Path.home() / ".hermes" / "scripts")
                if _sd not in sys.path:
                    sys.path.insert(0, _sd)
                import ntfy_core_push as _ncp
                _ncp.push_notice("chabun_radar", "투자 15분 레이더 타점 알림", _body, gap_min=0, again_hours=0)
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
            # 261211-11: 텔레그램으로도 같은 내용을 보낸다(같은 6시간 쿨다운을 공유)
            try:
                sys.path.insert(0, str(pathlib.Path.home() / ".hermes" / "scripts"))
                from send_telegram_alert import load_token, direct_send
                _tk, _chat = load_token()
                if _tk and _chat:
                    direct_send(_tk, _chat, "<b>투자 15분 레이더 타점 알림</b>\n" + _body)
            except Exception:
                pass
            _cd_p.write_text(json.dumps({k: v for k, v in _cd.items() if _now - v < 86400}))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)

# 261223-LIB-WIRE-4PARTS-s3: changedetection 관심종목 공시·배당 변화 → 합의 레이더 표시 신호
# alerts(밖으로 보내는 알림) 판정이 끝난 뒤 표시 전용으로만 합친다. 알림은 만들지 않는다.
try:
    _sdir = str(pathlib.Path.home() / ".hermes" / "scripts")
    if _sdir not in sys.path:
        sys.path.insert(0, _sdir)
    import invest_disclosure_watch as _idw
    try:
        _idw.sync()  # changedetection 관심종목 공시·배당 상태 갱신(없으면 조용히 통과)
    except Exception:
        pass
    _idw.merge_into_radar_results(results)
except Exception:
    pass


out = {"ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "results": results, "alerts": alerts}
last_p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"ok": True, "scanned": len(results), "alerts": len(alerts), "bt_summary": [{"sym": r["sym"], "bt": r.get("backtest_1y"), "sigs": r.get("signals"), "png": r.get("chart_png")} for r in results]}, ensure_ascii=False))
