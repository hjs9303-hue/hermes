"""투자앱 거시경제 지표 카드 데이터 (261218-9961).

- 세계은행(World Bank) Open Data API (무료 JSON):
    금리  FR.INR.RINR  실질이자율(%)
    물가  FP.CPI.TOTL.ZG  소비자물가 상승률(연 %)
    환율  PA.NUS.FCRF  공식 환율(LCU/USD, 연평균) — 한국
    성장  NY.GDP.MKTP.KD.ZG  GDP 성장률(연 %)
  한국·미국 최근 8년(연간) 추이.
- 실시간 시장: Frankfurter(ECB 기준) USD/KRW 최근 30일 · Yahoo Finance chart API
  (^VIX 1개월, ^TNX 미 10년물, ^GSPC S&P500, ^IXIC 나스닥종합 1년, GC=F 금, CL=F 원유) · Alternative.me 공포탐욕지수.
- 캐시: ~/.hermes/runtime/state/invest_macro_cache.json (TTL 6시간).
  오래된 캐시는 즉시 돌려주고 새 값은 백그라운드 스레드가 채운다. 캐시가 없을 때만 기다린다.
- 정보 표시 전용. 매수·매도 판단 문구는 넣지 않는다.
"""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
VERSION = 1
TTL_SECONDS = 6 * 3600
DEFAULT_CACHE_PATH = Path.home() / ".hermes" / "runtime" / "state" / "invest_macro_cache.json"
UA = "HermesDashboard/1.0 (invest-macro-card; 261218-9961)"
SOURCES = [
    "World Bank Open Data (api.worldbank.org)",
    "Frankfurter (ECB reference rates)",
    "Yahoo Finance (VIX, US 10Y, S&P 500, Nasdaq Composite, gold, WTI)",
    "Alternative.me (Fear & Greed Index)",
]
WB_URL = ("https://api.worldbank.org/v2/country/{countries}/indicator/{indicator}"
          "?format=json&per_page=60&date=2016:2025")
WB_TIMEOUT = 34
HTTP_TIMEOUT = 12
REFRESH_DEADLINE = 50

_COUNTRY_KO = {"KOR": "한국", "USA": "미국"}
_FNG_KO = {
    "Extreme Fear": "극단적 공포",
    "Fear": "공포",
    "Neutral": "중립",
    "Greed": "탐욕",
    "Extreme Greed": "극단적 탐욕",
}

_REFRESH_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
_REFRESHING = False


def _cache_path():
    override = os.environ.get("INVEST_MACRO_CACHE_FILE")
    return Path(override) if override else DEFAULT_CACHE_PATH


def _now_iso():
    return datetime.now(KST).isoformat(timespec="seconds")


def _http_json(url, timeout=HTTP_TIMEOUT):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        raw = res.read().decode("utf-8", "replace")
    return json.loads(raw)


# ------------------------------------------------------------------ 세계은행
def _fetch_wb(indicator, countries="KOR;USA", timeout=WB_TIMEOUT):
    url = WB_URL.format(countries=countries, indicator=indicator)
    data = _http_json(url, timeout=timeout)
    if not isinstance(data, list) or len(data) < 2 or not isinstance(data[1], list):
        raise ValueError("세계은행 응답 모양이 예상과 다름")
    meta = data[0] if isinstance(data[0], dict) else {}
    by = {}
    for row in data[1]:
        if not isinstance(row, dict):
            continue
        code = (row.get("countryiso3code") or "").upper()
        if not code:
            code = str(((row.get("country") or {}).get("id") or "")).upper()
        val = row.get("value")
        if not code or val is None:
            continue
        try:
            year = int(str(row.get("date"))[:4])
            fval = round(float(val), 2)
        except (TypeError, ValueError):
            continue
        by.setdefault(code, []).append({"year": year, "value": fval})
    out = {}
    for code, rows in by.items():
        rows.sort(key=lambda r: r["year"])
        rows = rows[-8:]
        if not rows:
            continue
        latest = rows[-1]
        prev = rows[-2] if len(rows) > 1 else None
        out[code] = {
            "code": code,
            "name": _COUNTRY_KO.get(code, code),
            "series": rows,
            "latest": latest,
            "prev": prev,
            "change": round(latest["value"] - prev["value"], 2) if prev else None,
        }
    if not out:
        raise ValueError("세계은행 값이 비어 있음")
    return {"updated": meta.get("lastupdated"), "countries": out}


# ------------------------------------------------------------------ Yahoo chart
def _fetch_yahoo(symbol, rng="1mo", interval="1d", timeout=HTTP_TIMEOUT, keep=24):
    q = urllib.parse.quote(symbol, safe="")
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?range=%s&interval=%s" % (q, rng, interval)
    data = _http_json(url, timeout=timeout)
    results = ((data.get("chart") or {}).get("result") or [])
    if not results:
        raise ValueError("yahoo %s 빈 응답" % symbol)
    res = results[0]
    meta = res.get("meta") or {}
    ts = res.get("timestamp") or []
    closes = (((res.get("indicators") or {}).get("quote") or [{}])[0]).get("close") or []
    by_date = {}
    for t, c in zip(ts, closes):
        if c is None:
            continue
        try:
            d = datetime.fromtimestamp(int(t), tz=KST).strftime("%Y-%m-%d")
            by_date[d] = round(float(c), 2)
        except (TypeError, ValueError, OSError):
            continue
    series = [{"date": d, "value": by_date[d]} for d in sorted(by_date)][-keep:]
    price = meta.get("regularMarketPrice")
    if price is None and series:
        price = series[-1]["value"]
    if price is None:
        raise ValueError("yahoo %s 가격 없음" % symbol)
    price = round(float(price), 2)
    prev = series[-2]["value"] if len(series) > 1 else meta.get("chartPreviousClose")
    change = round(price - float(prev), 2) if isinstance(prev, (int, float)) else None
    change_pct = round((price / float(prev) - 1) * 100, 2) if isinstance(prev, (int, float)) and prev else None
    mkt_time = meta.get("regularMarketTime")
    try:
        as_of = datetime.fromtimestamp(int(mkt_time), tz=KST).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        as_of = series[-1]["date"] if series else None
    return {
        "symbol": symbol,
        "value": price,
        "date": as_of,
        "prev": prev,
        "change": change,
        "change_pct": change_pct,
        "series": series,
        "currency": meta.get("currency"),
    }


# ------------------------------------------------------------------ Frankfurter 환율
def _fetch_fx_live(timeout=HTTP_TIMEOUT):
    latest = _http_json("https://api.frankfurter.app/latest?from=USD&to=KRW,JPY,EUR", timeout=timeout)
    rates = latest.get("rates") or {}
    end = datetime.now(KST).date()
    start = end - timedelta(days=36)
    hist_url = "https://api.frankfurter.app/%s..%s?from=USD&to=KRW" % (start.isoformat(), end.isoformat())
    try:
        hist = _http_json(hist_url, timeout=timeout)
        rates_by_day = hist.get("rates") or {}
    except Exception:  # noqa: BLE001 — 최신 환율만 있어도 보여 준다
        rates_by_day = {}
    series = []
    for d in sorted(rates_by_day):
        v = (rates_by_day.get(d) or {}).get("KRW")
        if v is None:
            continue
        try:
            series.append({"date": d, "value": round(float(v), 2)})
        except (TypeError, ValueError):
            continue
    series = series[-24:]
    rate = rates.get("KRW")
    date = latest.get("date")
    if rate is None and series:
        rate, date = series[-1]["value"], series[-1]["date"]
    if rate is None:
        raise ValueError("환율 값 없음")
    rate = round(float(rate), 2)
    prev = series[-2]["value"] if len(series) > 1 else None
    change = round(rate - prev, 2) if prev is not None else None
    change_pct = round((rate / prev - 1) * 100, 2) if prev else None
    return {
        "pair": "USD/KRW",
        "rate": rate,
        "date": date,
        "prev": prev,
        "change": change,
        "change_pct": change_pct,
        "series": series,
        "source": "Frankfurter (ECB)",
        "others": {
            "USD/JPY": round(float(rates["JPY"]), 2) if rates.get("JPY") else None,
            "EUR/USD": round(1.0 / float(rates["EUR"]), 4) if rates.get("EUR") else None,
        },
    }


def _fetch_fng(timeout=10):
    # AX09: 1주·1달·1년 전 비교용으로 과거 400일치를 함께 받는다.
    data = _http_json("https://api.alternative.me/fng/?limit=400", timeout=timeout)
    items = data.get("data") or [{}]
    item = items[0] or {}
    val = int(item.get("value"))
    label = str(item.get("value_classification") or "")
    try:
        date = datetime.fromtimestamp(int(item.get("timestamp")), tz=KST).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError):
        date = None
    by_date = {}
    for it in items:
        try:
            d = datetime.fromtimestamp(int(it.get("timestamp")), tz=KST).strftime("%Y-%m-%d")
            by_date[d] = int(it.get("value"))
        except (TypeError, ValueError, OSError):
            continue
    series = [{"date": d, "value": by_date[d]} for d in sorted(by_date)]
    return {"value": val, "label": label, "label_ko": _FNG_KO.get(label, label or "미분류"),
            "date": date, "series": series}


# ------------------------------------------------------------------ 섹션 조립
def _vix_level_ko(v):
    if v is None:
        return "미확인"
    if v < 15:
        return "안정"
    if v < 20:
        return "보통"
    if v < 30:
        return "주의"
    return "공포"


def _signed(v, digits=2, suffix=""):
    if v is None:
        return "-"
    return ("+" if v > 0 else "") + ("%." + str(digits) + "f") % v + suffix


def _fetch_interest():
    wb = _fetch_wb("FR.INR.RINR", "KOR;USA")
    us10y = None
    try:
        us10y = _fetch_yahoo("^TNX", "1mo", "1d")
    except Exception:  # noqa: BLE001
        us10y = None
    return {
        "ok": True, "fetched_at": _now_iso(),
        "indicator": "FR.INR.RINR", "name": "실질이자율", "unit": "%",
        "wb_updated": wb.get("updated"), "countries": wb.get("countries") or {},
        "us10y": us10y,
    }


def _fetch_inflation():
    wb = _fetch_wb("FP.CPI.TOTL.ZG", "KOR;USA")
    return {
        "ok": True, "fetched_at": _now_iso(),
        "indicator": "FP.CPI.TOTL.ZG", "name": "소비자물가 상승률", "unit": "%",
        "wb_updated": wb.get("updated"), "countries": wb.get("countries") or {},
    }


def _fetch_gdp():
    wb = _fetch_wb("NY.GDP.MKTP.KD.ZG", "KOR;USA")
    return {
        "ok": True, "fetched_at": _now_iso(),
        "indicator": "NY.GDP.MKTP.KD.ZG", "name": "GDP 성장률", "unit": "%",
        "wb_updated": wb.get("updated"), "countries": wb.get("countries") or {},
    }


def _fetch_fx():
    wb = None
    live = None
    err = None
    try:
        wb = _fetch_wb("PA.NUS.FCRF", "KOR")
    except Exception as exc:  # noqa: BLE001
        err = str(exc)[:80]
    try:
        live = _fetch_fx_live()
    except Exception as exc:  # noqa: BLE001
        err = str(exc)[:80]
    if live is None and wb is None:
        raise ValueError("환율(실시간·세계은행) 모두 실패: %s" % (err or ""))
    return {
        "ok": True, "fetched_at": _now_iso(),
        "indicator": "PA.NUS.FCRF", "name": "공식 환율(연평균)", "unit": "원/USD",
        "wb_updated": (wb or {}).get("updated"), "worldbank": wb,
        "live": live,
    }


def _fetch_risk():
    keys = {"vix": "^VIX", "us10y": "^TNX", "sp500": "^GSPC", "nasdaq": "^IXIC",
            "gold": "GC=F", "oil": "CL=F"}
    out = {}
    with ThreadPoolExecutor(max_workers=len(keys) + 1) as ex:
        futs = {}
        for k, sym in keys.items():
            if k == "nasdaq":
                fut = ex.submit(_fetch_yahoo, sym, "1y", "1d", HTTP_TIMEOUT, 260)
            elif k == "vix":
                # AX09: 1년 전 비교용으로 1년치를 받는다(화면 차트는 최근 1개월만 그림).
                fut = ex.submit(_fetch_yahoo, sym, "1y", "1d", HTTP_TIMEOUT, 260)
            else:
                fut = ex.submit(_fetch_yahoo, sym, "5d", "1d")
            futs[fut] = k
        futs[ex.submit(_fetch_fng)] = "fear_greed"
        for fut in as_completed(futs, timeout=20):
            k = futs[fut]
            try:
                out[k] = fut.result()
            except Exception:  # noqa: BLE001 — 항목별로 빼고 나머지를 보여 준다
                out[k] = None
    vix = out.get("vix")
    fng = out.get("fear_greed")
    if vix is None and fng is None:
        raise ValueError("글로벌 리스크(VIX·공포탐욕) 모두 실패")

    vix_val = vix["value"] if vix else None
    fng_val = fng["value"] if fng else None
    vix_lv = _vix_level_ko(vix_val)
    if (vix_val is not None and vix_val >= 30) or (fng_val is not None and fng_val <= 10):
        level, level_ko, tone = "high", "높음", "danger"
    elif (vix_val is not None and vix_val >= 22) or (fng_val is not None and fng_val <= 25):
        level, level_ko, tone = "elevated", "주의", "warn"
    elif (vix_val is not None and vix_val < 15) and (fng_val is not None and fng_val >= 55):
        level, level_ko, tone = "calm", "안정", "calm"
    else:
        level, level_ko, tone = "normal", "보통", "neutral"

    parts = []
    if vix:
        parts.append("VIX %.2f(%s)" % (vix["value"], vix_lv))
    if fng:
        parts.append("공포탐욕 %d(%s)" % (fng["value"], fng["label_ko"]))
    us10y = out.get("us10y")
    if us10y:
        parts.append("미 10년물 %.2f%%" % us10y["value"])
    sp = out.get("sp500")
    if sp and sp.get("change_pct") is not None:
        parts.append("S&P 500 %s%%" % _signed(sp["change_pct"], 2))
    nasdaq = out.get("nasdaq")
    if nasdaq:
        series = nasdaq.get("series") or []
        peak = None
        peak_date = None
        for pt in series:
            v = pt.get("value")
            if isinstance(v, (int, float)) and (peak is None or float(v) > peak):
                peak = float(v)
                peak_date = pt.get("date")
        value = nasdaq.get("value")
        if isinstance(value, (int, float)) and (peak is None or float(value) > peak):
            peak = float(value)
            peak_date = nasdaq.get("date")
        nasdaq["peak_value"] = round(peak, 2) if peak else None
        nasdaq["peak_date"] = peak_date
        nasdaq["drawdown_pct"] = (
            round((float(value) / peak - 1.0) * 100.0, 2)
            if isinstance(value, (int, float)) and peak and peak > 0 else None
        )
        nasdaq["source"] = "Yahoo Finance"
        nasdaq["series"] = series[-24:]
        if nasdaq.get("drawdown_pct") is not None:
            parts.append("나스닥 낙폭 %s%%" % _signed(nasdaq["drawdown_pct"], 2))
    if vix:
        vix["level_ko"] = vix_lv

    return {
        "ok": True, "fetched_at": _now_iso(),
        "level": level, "level_ko": level_ko, "tone": tone,
        "summary": " · ".join(parts),
        "items": {
            "vix": vix, "fear_greed": fng, "us10y": us10y,
            "sp500": sp, "nasdaq": nasdaq, "gold": out.get("gold"), "oil": out.get("oil"),
        },
    }


_SECTION_FETCHERS = (
    ("interest", _fetch_interest),
    ("inflation", _fetch_inflation),
    ("fx", _fetch_fx),
    ("gdp", _fetch_gdp),
    ("risk", _fetch_risk),
    ("kr_market", lambda: _fetch_kr_market()),
)


_KR_TARGETS = (
    ("kospi", "^KS11", "코스피", "pt", 2),
    ("kosdaq", "^KQ11", "코스닥", "pt", 2),
    ("samsung", "005930.KS", "삼성전자", "원", 0),
)


def _kr_item_from_yahoo(key, symbol, name, unit, digits):
    raw = _fetch_yahoo(symbol, rng="1y", interval="1d", timeout=HTTP_TIMEOUT, keep=260)
    series = raw.get("series") or []
    val = raw.get("value")
    peak_val = None
    peak_date = None
    for pt in series:
        v = pt.get("value")
        if isinstance(v, (int, float)) and (peak_val is None or v > peak_val):
            peak_val = float(v)
            peak_date = pt.get("date")
    if isinstance(val, (int, float)) and (peak_val is None or float(val) > peak_val):
        peak_val = float(val)
        peak_date = raw.get("date")
    dd = round((float(val) / peak_val - 1.0) * 100.0, 2) if (
        isinstance(val, (int, float)) and peak_val and peak_val > 0
    ) else None
    return {
        "key": key,
        "symbol": symbol,
        "name": name,
        "unit": unit,
        "digits": digits,
        "ok": True,
        "stale": False,
        "fallback": False,
        "value": round(float(val), digits) if isinstance(val, (int, float)) else None,
        "change_pct": raw.get("change_pct"),
        "peak_52w": round(peak_val, digits) if peak_val is not None else None,
        "peak_date": peak_date,
        "drawdown_pct": dd,
        "date": raw.get("date"),
        "source": "Yahoo Finance",
        "series": series[-60:],
    }


def _fetch_kr_market(prev=None):
    """국내 3종(코스피·코스닥·삼성전자) 1년 전고점 대비 낙폭 + 실패 시 이전 날짜 배지 폴백."""
    prev_items = (prev or {}).get("items") or {}
    items = {}
    errors = {}
    with ThreadPoolExecutor(max_workers=len(_KR_TARGETS)) as ex:
        futs = {
            ex.submit(_kr_item_from_yahoo, key, sym, name, unit, digits): (key, sym, name, unit, digits)
            for key, sym, name, unit, digits in _KR_TARGETS
        }
        for fut in as_completed(futs, timeout=20):
            key, sym, name, unit, digits = futs[fut]
            try:
                items[key] = fut.result()
            except Exception as exc:  # noqa: BLE001
                err_msg = str(exc)[:100]
                errors[key] = err_msg
                old = prev_items.get(key)
                if isinstance(old, dict) and old.get("value") is not None:
                    fb = dict(old)
                    fb["stale"] = True
                    fb["fallback"] = True
                    fb["fetch_error"] = err_msg
                    items[key] = fb
                else:
                    items[key] = {
                        "key": key, "symbol": sym, "name": name, "unit": unit, "digits": digits,
                        "ok": False, "stale": True, "fallback": False,
                        "value": None, "change_pct": None, "peak_52w": None,
                        "peak_date": None, "drawdown_pct": None, "date": None,
                        "source": "미확인", "fetch_error": err_msg, "series": [],
                    }
    ordered = {k: items.get(k) for k, *_ in _KR_TARGETS if k in items}
    any_ok = any(bool((v or {}).get("ok")) for v in ordered.values())
    any_stale = any(bool((v or {}).get("stale")) for v in ordered.values())
    if not any_ok and not prev_items:
        raise ValueError("국내 3종 시세를 받지 못했어요: %s" % (errors or "응답 없음"))
    return {
        "ok": any_ok,
        "fetched_at": _now_iso(),
        "fetched_ts": int(time.time()),
        "stale": any_stale,
        "errors": errors,
        "source": "Yahoo Finance",
        "items": ordered,
    }


def _fetch_all():
    """섹션들을 병렬로 받아 성공한 것만 돌려준다. 하나도 없으면 예외."""
    got = {}
    errors = {}
    with ThreadPoolExecutor(max_workers=len(_SECTION_FETCHERS)) as ex:
        futs = {ex.submit(fn): key for key, fn in _SECTION_FETCHERS}
        try:
            for fut in as_completed(futs, timeout=REFRESH_DEADLINE):
                key = futs[fut]
                try:
                    got[key] = fut.result()
                except Exception as exc:  # noqa: BLE001
                    errors[key] = str(exc)[:120]
        except Exception as exc:  # noqa: BLE001 — 전체 대기시간 초과
            errors["_"] = "대기 초과: %s" % str(exc)[:80]
    if errors:
        got["_errors"] = errors
    return got


def _refresh(prev=None):
    t0 = time.time()
    got = _fetch_all()
    errors = got.pop("_errors", {})
    sections = dict(((prev or {}).get("sections") or {}))
    updated_keys = []
    for key, res in got.items():
        if res and res.get("ok"):
            sections[key] = res
            updated_keys.append(key)
    if not sections:
        raise RuntimeError("거시지표를 하나도 받지 못했어요 (%s)" % (errors or "응답 없음"))
    payload = {
        "version": VERSION,
        "fetched_at": _now_iso(),
        "fetched_ts": int(time.time()),
        "elapsed_ms": int((time.time() - t0) * 1000),
        "updated_sections": updated_keys,
        "errors": errors,
        "sections": sections,
    }
    _write_cache(payload)
    return payload


def _read_cache():
    try:
        with open(_cache_path(), "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("sections"), dict) and d["sections"]:
            return d
    except Exception:  # noqa: BLE001
        pass
    return None


def _write_cache(payload):
    path = _cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, path)


def _decorate(cache, state, age, refreshing, error=None):
    sections = cache.get("sections") or {}
    out = {
        "ok": bool(sections),
        "version": VERSION,
        "fetched_at": cache.get("fetched_at"),
        "fetched_ts": cache.get("fetched_ts"),
        "ttl_seconds": TTL_SECONDS,
        "age_seconds": int(max(0, age)) if age is not None else 0,
        "cache": state,
        "refreshing": bool(refreshing),
        "sources": SOURCES,
        "sections_status": {k: bool((v or {}).get("ok")) for k, v in sections.items()},
    }
    for key in ("interest", "inflation", "fx", "gdp", "risk", "kr_market"):
        if key in sections:
            out[key] = sections[key]
    if error:
        out["error"] = error
    return out


def _start_background_refresh(prev):
    global _REFRESHING
    with _STATE_LOCK:
        if _REFRESHING:
            return False
        _REFRESHING = True

    def _run():
        global _REFRESHING
        try:
            with _REFRESH_LOCK:
                _refresh(prev)
        except Exception:  # noqa: BLE001 — 낡은 캐시를 계속 내려준다
            pass
        finally:
            with _STATE_LOCK:
                _REFRESHING = False

    threading.Thread(target=_run, name="invest-macro-refresh", daemon=True).start()
    return True


def prewarm():
    """캐시를 지금 새로 채운다(수동 실행·시험용). 요약을 돌려준다."""
    with _REFRESH_LOCK:
        payload = _refresh(_read_cache())
    return {
        "ok": True,
        "fetched_at": payload.get("fetched_at"),
        "elapsed_ms": payload.get("elapsed_ms"),
        "updated_sections": payload.get("updated_sections"),
        "errors": payload.get("errors"),
        "sections": sorted(payload.get("sections", {}).keys()),
    }


def get_payload(query=None, force=False):
    """라우트가 부르는 진입점. 캐시가 신선하면 즉시, 낡았으면 즉시 돌려주고 뒤에서 새로 받는다."""
    now = time.time()
    cache = _read_cache()
    age = (now - float(cache.get("fetched_ts") or 0)) if cache else None
    if cache and not force and age is not None and age < TTL_SECONDS:
        sections = cache.get("sections") or {}
        risk_items = ((sections.get("risk") or {}).get("items") or {})
        if "kr_market" not in sections or not risk_items.get("nasdaq"):
            _start_background_refresh(cache)
        return _decorate(cache, "fresh", age, False)
    if cache and not force:
        started = _start_background_refresh(cache)
        return _decorate(cache, "stale", age, started)
    with _REFRESH_LOCK:
        again = _read_cache() if not force else None
        if again and not force:
            age2 = now - float(again.get("fetched_ts") or 0)
            if age2 < TTL_SECONDS:
                return _decorate(again, "fresh", age2, False)
        base = again or cache
        try:
            payload = _refresh(base)
            return _decorate(payload, "rebuilt", 0, False)
        except Exception as exc:  # noqa: BLE001
            if base:
                return _decorate(base, "stale", (now - float(base.get("fetched_ts") or now)), False,
                                 error=str(exc)[:140])
            return {"ok": False, "error": "거시지표를 불러오지 못했어요: %s" % str(exc)[:140],
                    "sources": SOURCES}


def get_kr_payload(query=None, force=False):
    """국내 3종(코스피·코스닥·삼성전자) 낙폭 전용 진입점 (261217-AX14)."""
    q = query or {}
    if not force:
        fval = (q.get("force") or [""])[0] if isinstance(q.get("force"), list) else q.get("force")
        force = str(fval or "").lower() in ("1", "true", "yes")
    now = time.time()
    cache = _read_cache()
    prev_kr = ((cache or {}).get("sections") or {}).get("kr_market")
    kr_ts = float((prev_kr or {}).get("fetched_ts") or 0) if isinstance(prev_kr, dict) else 0
    if isinstance(prev_kr, dict) and prev_kr.get("ok") and not force and kr_ts and (now - kr_ts) < TTL_SECONDS:
        out = dict(prev_kr)
        out["cache"] = "fresh"
        return out
    try:
        fresh = _fetch_kr_market(prev=prev_kr)
        with _REFRESH_LOCK:
            cur = _read_cache() or {"version": VERSION, "fetched_at": _now_iso(), "fetched_ts": int(now), "sections": {}}
            cur.setdefault("sections", {})["kr_market"] = fresh
            _write_cache(cur)
        out = dict(fresh)
        out["cache"] = "stale" if fresh.get("stale") else "rebuilt"
        return out
    except Exception as exc:  # noqa: BLE001
        if isinstance(prev_kr, dict) and prev_kr.get("items"):
            out = dict(prev_kr)
            out["stale"] = True
            out["cache"] = "stale"
            out["error"] = str(exc)[:140]
            for it in (out.get("items") or {}).values():
                if isinstance(it, dict) and it.get("value") is not None:
                    it["stale"] = True
                    it["fallback"] = True
            return out
        return {"ok": False, "stale": True, "error": "국내 3종 낙폭을 불러오지 못했어요: %s" % str(exc)[:140], "items": {}}
