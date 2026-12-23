#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""USD/KRW 환율 밴드 대비 분할 환전 가이드 (백로그 261212-117)

실제로 수집한 일별 USD/KRW 종가(Yahoo Finance)만 사용한다.
모든 숫자는 데이터와 산식에서 계산하며, 전망·추정 수치를 만들지 않는다.

사용 예
  python3 fx_band_guide.py                # 캐시 사용(없거나 20시간 지나면 새로 수집)
  python3 fx_band_guide.py --refresh      # 강제 새로 수집
  python3 fx_band_guide.py --json         # 기계용 JSON
  python3 fx_band_guide.py --md out.md    # 마크다운 가이드 저장
  python3 fx_band_guide.py --amount 3000  # 환전 예정 금액(USD)을 다르게
  python3 fx_band_guide.py --selftest     # 산식 자체 점검(네트워크 불필요)
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
CACHE = os.path.expanduser("~/.hermes/data/fx_usdkrw_daily.json")
SYMBOL = "KRW=X"
URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=2y&interval=1d"
FRESH_HOURS = 20
DEFAULT_AMOUNT_USD = 1000.0

# 현재 환율의 1년 백분위 구간별 "지금 환전" 비중(%)
BUCKETS = [
    (20.0, 50.0, "1년 하위 20% — 싼 구간"),
    (40.0, 35.0, "1년 하위 20~40% — 비교적 유리"),
    (60.0, 25.0, "1년 중간 40~60% — 반반 대기"),
    (80.0, 15.0, "1년 상위 20~40% — 비싼 편, 소액만"),
    (100.1, 5.0, "1년 상위 20% — 가장 비싼 구간, 대기"),
]
REMAIN_WEIGHTS = [0.40, 0.35, 0.25]


# ---------------------------------------------------------------- 데이터 수집
def fetch_series(timeout: int = 30) -> dict:
    """Yahoo Finance 일별 USD/KRW 종가를 받아 캐시 형식으로 돌려준다."""
    base = os.environ.get("FX_BAND_URL") or URL
    url = base.format(sym=urllib.parse.quote(SYMBOL))
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) fx-band-guide/1.0",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    chart = payload.get("chart") or {}
    if chart.get("error"):
        raise RuntimeError(f"yahoo error: {chart['error']}")
    result = (chart.get("result") or [None])[0]
    if not result:
        raise RuntimeError("yahoo: empty result")

    stamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    closes = quote.get("close") or []
    if not stamps or not closes:
        raise RuntimeError("yahoo: no timestamps/closes")

    rows = []
    for ts, close in zip(stamps, closes):
        if close is None:
            continue
        d = datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()
        rows.append({"date": d, "close": round(float(close), 2)})

    # 같은 날짜 중복은 마지막 값만
    dedup = {}
    for r in rows:
        dedup[r["date"]] = r
    rows = [dedup[k] for k in sorted(dedup)]
    if len(rows) < 30:
        raise RuntimeError(f"yahoo: too few rows ({len(rows)})")

    meta = result.get("meta") or {}
    return {
        "symbol": SYMBOL,
        "provider": "Yahoo Finance chart API (query1.finance.yahoo.com)",
        "fetched_at": datetime.now(KST).isoformat(timespec="seconds"),
        "meta_regular_market_price": meta.get("regularMarketPrice"),
        "meta_regular_market_time": (
            datetime.fromtimestamp(int(meta["regularMarketTime"]), tz=timezone.utc)
            .astimezone(KST)
            .isoformat(timespec="seconds")
            if meta.get("regularMarketTime")
            else None
        ),
        "rows": rows,
    }


def load_series(refresh: bool = False, cache_path: str = CACHE) -> dict:
    """캐시가 신선하면 쓰고, 아니면 새로 받아 저장한다."""
    cached = None
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as fh:
                cached = json.load(fh)
        except (OSError, ValueError):
            cached = None

    if cached and not refresh:
        try:
            fetched = datetime.fromisoformat(cached["fetched_at"])
            age_h = (datetime.now(KST) - fetched).total_seconds() / 3600.0
        except (KeyError, ValueError):
            age_h = 1e9
        if age_h < FRESH_HOURS and cached.get("rows"):
            cached["cache_age_hours"] = round(age_h, 2)
            cached["from_cache"] = True
            return cached

    fresh = None
    fetch_error = None
    try:
        fresh = fetch_series()
    except Exception as err:  # 수집 실패 → 캐시가 있으면 낡았어도 쓴다
        fetch_error = f"{type(err).__name__}: {err}"

    if fresh is None:
        if not cached or not cached.get("rows"):
            raise RuntimeError(f"환율 수집 실패, 캐시도 없음 — {fetch_error}")
        try:
            age_h = (datetime.now(KST) - datetime.fromisoformat(cached["fetched_at"])).total_seconds() / 3600.0
        except (KeyError, ValueError):
            age_h = 1e9
        cached["cache_age_hours"] = round(age_h, 2)
        cached["from_cache"] = True
        cached["fetch_error"] = fetch_error
        return cached

    fresh["cache_age_hours"] = 0.0
    fresh["from_cache"] = False
    try:
        os.makedirs(os.path.dirname(cache_path), exist_ok=True)
        tmp = f"{cache_path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(fresh, fh, ensure_ascii=False)
        os.replace(tmp, cache_path)
    except OSError as err:  # 캐시 저장 실패는 치명적이지 않다
        fresh["cache_write_error"] = str(err)
    return fresh


# ---------------------------------------------------------------- 산식
def percentile_rank(values, x):
    """values 안에서 x의 백분위(0~100). 동값은 절반만 센다."""
    if not values:
        return None
    below = sum(1 for v in values if v < x)
    equal = sum(1 for v in values if v == x)
    return (below + 0.5 * equal) / len(values) * 100.0


def quantile(values, q):
    """선형보간 분위수(q는 0~1)."""
    if not values:
        return None
    data = sorted(values)
    if len(data) == 1:
        return data[0]
    pos = (len(data) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(data) - 1)
    frac = pos - lo
    return data[lo] * (1 - frac) + data[hi] * frac


def window(rows, days, ref: date):
    cutoff = ref - timedelta(days=days)
    picked = [r for r in rows if date.fromisoformat(r["date"]) >= cutoff]
    return picked or rows[-1:]


def band(rows, days, ref: date, current: float) -> dict:
    picked = window(rows, days, ref)
    vals = [r["close"] for r in picked]
    mean = statistics.fmean(vals)
    sd = statistics.pstdev(vals) if len(vals) > 1 else 0.0
    lo, hi = min(vals), max(vals)
    return {
        "window_days": days,
        "observations": len(vals),
        "from_date": picked[0]["date"],
        "to_date": picked[-1]["date"],
        "min": round(lo, 2),
        "max": round(hi, 2),
        "mean": round(mean, 2),
        "stdev": round(sd, 2),
        "p5": round(quantile(vals, 0.05), 2),
        "p10": round(quantile(vals, 0.10), 2),
        "p25": round(quantile(vals, 0.25), 2),
        "p50": round(quantile(vals, 0.50), 2),
        "p75": round(quantile(vals, 0.75), 2),
        "p90": round(quantile(vals, 0.90), 2),
        "position_pct": round(percentile_rank(vals, current), 1),
        "zscore": round((current - mean) / sd, 2) if sd else 0.0,
        "current_vs_mean_pct": round((current / mean - 1) * 100, 2) if mean else None,
        "range_position_pct": round((current - lo) / (hi - lo) * 100, 1) if hi > lo else None,
    }


def bucket_for(rank: float):
    for upper, share, label in BUCKETS:
        if rank <= upper:
            return share, label
    return BUCKETS[-1][1], BUCKETS[-1][2]


def lowest_closes(rows, days, ref: date, k: int = 3) -> list:
    """구간 안에서 실제로 관측된 가장 낮은 종가 k개(중복값 제외, 오름차순)."""
    vals = sorted({r["close"] for r in window(rows, days, ref)})
    return vals[:k]


def moving_averages(rows) -> dict:
    out = {}
    closes = [r["close"] for r in rows]
    for n in (20, 60, 120):
        if len(closes) >= n:
            out[f"sma{n}"] = round(statistics.fmean(closes[-n:]), 2)
    return out


def build_ladder(current: float, b1y: dict, b90: dict, amount_usd: float, lows=None) -> dict:
    """지금 환전 비중 + 실제 과거 분포에서 뽑은 하단 단계들로 분할 표를 만든다."""
    now_share, label = bucket_for(b1y["position_pct"])

    candidates = []
    for name, value in (
        ("1년 중앙값", b1y["p50"]),
        ("1년 하위 25%", b1y["p25"]),
        ("1년 하위 10%", b1y["p10"]),
        ("1년 하위 5%", b1y["p5"]),
        ("90일 중앙값", b90["p50"]),
        ("90일 하위 25%", b90["p25"]),
        ("90일 하위 10%", b90["p10"]),
        ("90일 하위 5%", b90["p5"]),
        ("1년 최저", b1y["min"]),
        ("90일 최저", b90["min"]),
    ):
        if value is None:
            continue
        if value < current * 0.999:
            candidates.append((name, float(value)))

    for rank, value in enumerate(lows or [], start=1):
        if value < current * 0.999:
            label_rank = {1: "1년 최저", 2: "1년 2번째로 낮은 종가", 3: "1년 3번째로 낮은 종가"}.get(rank, f"1년 {rank}번째로 낮은 종가")
            candidates.append((label_rank, float(value)))

    candidates.sort(key=lambda x: x[1], reverse=True)
    # 너무 붙은 값(현재 환율의 0.15% 이내)은 앞선 이름 하나만 남긴다
    gap_limit = current * 0.0015
    picked = []
    for name, value in candidates:
        if all(abs(value - v) > gap_limit for _, v in picked):
            picked.append((name, value))
    picked = picked[: len(REMAIN_WEIGHTS)]

    steps = []
    steps.append(
        {
            "step": 1,
            "level": round(current, 2),
            "level_name": "현재 환율(즉시)",
            "share_pct": now_share,
            "cum_share_pct": now_share,
            "usd": round(amount_usd * now_share / 100.0, 2),
            "krw": round(amount_usd * now_share / 100.0 * current),
        }
    )

    remain = 100.0 - now_share
    weights = REMAIN_WEIGHTS[: len(picked)]
    wsum = sum(weights) or 1.0
    cum = now_share
    for idx, ((name, value), w) in enumerate(zip(picked, weights), start=2):
        share = round(remain * w / wsum, 1)
        if idx == len(picked) + 1:  # 마지막 단계는 반올림 잔액을 흡수
            share = round(100.0 - cum, 1)
        cum = round(cum + share, 1)
        steps.append(
            {
                "step": idx,
                "level": round(value, 2),
                "level_name": name,
                "share_pct": share,
                "cum_share_pct": cum,
                "usd": round(amount_usd * share / 100.0, 2),
                "krw": round(amount_usd * share / 100.0 * value),
                "drop_from_current_pct": round((value / current - 1) * 100, 2),
            }
        )

    if len(picked) < len(REMAIN_WEIGHTS):  # 하단 단계가 모자라면 남은 몫은 1단계로
        steps[0]["share_pct"] = round(100.0 - sum(s["share_pct"] for s in steps[1:]), 1)
        steps[0]["usd"] = round(amount_usd * steps[0]["share_pct"] / 100.0, 2)
        steps[0]["krw"] = round(amount_usd * steps[0]["share_pct"] / 100.0 * current)
        for i, s in enumerate(steps):
            s["cum_share_pct"] = round(sum(x["share_pct"] for x in steps[: i + 1]), 1)

    total_krw = round(sum(s["krw"] for s in steps))
    avg_rate = round(total_krw / amount_usd, 2) if amount_usd else None
    return {
        "amount_usd": amount_usd,
        "now_share_pct": steps[0]["share_pct"],
        "bucket_label": label,
        "steps": steps,
        "total_krw": total_krw,
        "avg_rate_if_all_filled": avg_rate,
        "fully_filled": cum >= 99.9,
    }


# ---------------------------------------------------------------- 리포트
def build_report(series: dict, amount_usd: float = DEFAULT_AMOUNT_USD) -> dict:
    rows = series["rows"]
    last = rows[-1]
    ref = date.fromisoformat(last["date"])
    current = float(last["close"])
    prev = rows[-2]["close"] if len(rows) > 1 else None

    b90 = band(rows, 90, ref, current)
    b1y = band(rows, 365, ref, current)
    lows = lowest_closes(rows, 365, ref, 3)
    ladder = build_ladder(current, b1y, b90, amount_usd, lows)
    mas = moving_averages(rows)
    ma_vs = {k: round((current / v - 1) * 100, 2) for k, v in mas.items() if v}

    today_kst = datetime.now(KST).date()
    stale_days = (today_kst - ref).days

    notes = []
    if series.get("fetch_error"):
        notes.append(
            f"환율 새로 수집 실패로 {series.get('cache_age_hours')}시간 전에 받아 둔 값입니다 — {series['fetch_error'][:80]}"
        )
    if stale_days >= 4:
        notes.append(f"마지막 시세가 {stale_days}일 전({last['date']})입니다. 주말·공휴일이면 정상입니다.")
    if b90["observations"] < 20:
        notes.append("90일 구간 관측치가 적어 밴드가 거칠 수 있습니다.")

    return {
        "ok": True,
        "ticket": "261212-117",
        "title": "USD/KRW 환율 이동평균 대비 분할 환전 가이드",
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "source": {
            "symbol": series["symbol"],
            "provider": series["provider"],
            "fetched_at": series.get("fetched_at"),
            "from_cache": series.get("from_cache"),
            "fetch_error": series.get("fetch_error"),
            "cache_age_hours": series.get("cache_age_hours"),
            "observations": len(rows),
            "first_date": rows[0]["date"],
            "last_date": last["date"],
            "last_close": current,
            "prev_close": prev,
            "change_1d_pct": round((current / prev - 1) * 100, 2) if prev else None,
            "stale_days": stale_days,
        },
        "moving_averages": mas,
        "current_vs_ma_pct": ma_vs,
        "band_90d": b90,
        "band_1y": b1y,
        "ladder": ladder,
        "notes": notes,
    }


def fmt(x, digits=2):
    if x is None:
        return "-"
    return f"{x:,.{digits}f}"


def render_text(rep: dict) -> str:
    s = rep["source"]
    b90, b1y, lad = rep["band_90d"], rep["band_1y"], rep["ladder"]
    out = []
    out.append("USD/KRW 분할 환전 가이드")
    out.append("=" * 46)
    out.append(
        f"현재 환율  {fmt(s['last_close'])}원 / 1달러   ({s['last_date']} 종가"
        + (f", 전일 대비 {s['change_1d_pct']:+.2f}%" if s["change_1d_pct"] is not None else "")
        + ")"
    )
    out.append(f"데이터    {s['provider']} · {s['observations']}일치({s['first_date']}~{s['last_date']})")
    if s.get("from_cache"):
        out.append(f"          캐시 사용(수집 후 {s['cache_age_hours']}시간 경과)")
    out.append("")
    out.append("[ 밴드 대비 위치 ]")
    for name, b in (("최근 90일", b90), ("최근 1년", b1y)):
        out.append(
            f"- {name}: {fmt(b['min'])}~{fmt(b['max'])} · 평균 {fmt(b['mean'])} · "
            f"현재 {b['position_pct']:.1f}백분위 · 범위 내 {b['range_position_pct']:.0f}% 지점"
        )
        out.append(
            f"  평균 대비 {b['current_vs_mean_pct']:+.2f}% ({b['zscore']:+.2f}σ) · "
            f"하위25% {fmt(b['p25'])} / 중앙값 {fmt(b['p50'])} / 상위25% {fmt(b['p75'])}"
        )
    out.append("")
    out.append("[ 이동평균 대비 ]")
    if rep.get("moving_averages"):
        parts = []
        for key in ("sma20", "sma60", "sma120"):
            if key in rep["moving_averages"]:
                parts.append(
                    f"{key[3:]}일 {fmt(rep['moving_averages'][key])} ({rep['current_vs_ma_pct'][key]:+.2f}%)"
                )
        out.append("- " + " · ".join(parts))
    out.append(
        "- 위쪽 참고: 90일 상위25% "
        f"{fmt(b90['p75'])} (+{(b90['p75'] / s['last_close'] - 1) * 100:.2f}%) · "
        f"1년 상위25% {fmt(b1y['p75'])} (+{(b1y['p75'] / s['last_close'] - 1) * 100:.2f}%)"
    )
    out.append("")
    out.append(f"[ 오늘 환전 계획 — 목표 {lad['amount_usd']:,.0f}달러 ]")
    out.append(f"지금 환전 비중 {lad['now_share_pct']:.0f}% ({lad['bucket_label']})")
    out.append("")
    out.append("단계  환율        비중   누적   달러      원화")
    for st in lad["steps"]:
        gap = st.get("drop_from_current_pct")
        gap_txt = f"  (현재가 {gap:+.2f}%)" if gap is not None else ""
        out.append(
            f"{st['step']:>2}단계 {fmt(st['level']):>9}  {st['share_pct']:>5.1f}%  {st['cum_share_pct']:>5.1f}%  "
            f"{st['usd']:>8,.0f}  {st['krw']:>12,.0f}원  {st['level_name']}{gap_txt}"
        )
    out.append("")
    out.append(
        f"전부 체결 시 총 {lad['total_krw']:,.0f}원 · 평균 환율 {fmt(lad['avg_rate_if_all_filled'])}원"
    )
    if not lad["fully_filled"]:
        out.append("(하단 단계가 과거 분포에 없어 남은 몫은 1단계로 계산했습니다.)")
    if rep["notes"]:
        out.append("")
        for n in rep["notes"]:
            out.append(f"※ {n}")
    out.append("")
    out.append("산출 기준: 실제 일별 종가와 분위수·이동평균뿐. 미래 환율 예측이나 목표가는 넣지 않습니다.")
    out.append("※ 시장 호가 기준입니다. 은행·증권사 환전은 스프레드·수수료 때문에 표보다 불리합니다.")
    return "\n".join(out)


def render_md(rep: dict) -> str:
    s = rep["source"]
    b90, b1y, lad = rep["band_90d"], rep["band_1y"], rep["ladder"]
    L = []
    L.append("# USD/KRW 분할 환전 가이드")
    L.append("")
    L.append(f"- 기준일: {s['last_date']} 종가 · 현재 **{fmt(s['last_close'])}원**"
             + (f" (전일 대비 {s['change_1d_pct']:+.2f}%)" if s["change_1d_pct"] is not None else ""))
    L.append(f"- 데이터: {s['provider']} · {s['observations']}영업일 ({s['first_date']}~{s['last_date']})")
    L.append(f"- 생성: {rep['generated_at']}")
    L.append("")
    L.append("## 밴드 대비 현재 위치")
    L.append("")
    L.append("| 구간 | 최저 | 최고 | 평균 | 현재 백분위 | 평균 대비 | z |")
    L.append("|---|---|---|---|---|---|---|")
    for name, b in (("최근 90일", b90), ("최근 1년", b1y)):
        L.append(
            f"| {name} | {fmt(b['min'])} | {fmt(b['max'])} | {fmt(b['mean'])} | "
            f"{b['position_pct']:.1f}% | {b['current_vs_mean_pct']:+.2f}% | {b['zscore']:+.2f}σ |"
        )
    L.append("")
    L.append("## 이동평균 대비")
    L.append("")
    if rep.get("moving_averages"):
        row = ["| 구분 |"] + [f" {k[3:]}일 |" for k in ("sma20", "sma60", "sma120") if k in rep["moving_averages"]]
        L.append("".join(row))
        L.append("|---|" + "---|" * (len(row) - 1))
        cells = ["| 값 |"] + [f" {fmt(rep['moving_averages'][k])} |" for k in ("sma20", "sma60", "sma120") if k in rep["moving_averages"]]
        L.append("".join(cells))
        cells2 = ["| 현재 대비 |"] + [f" {rep['current_vs_ma_pct'][k]:+.2f}% |" for k in ("sma20", "sma60", "sma120") if k in rep["moving_averages"]]
        L.append("".join(cells2))
    L.append("")
    L.append(
        f"위쪽 참고값 — 90일 상위25% {fmt(b90['p75'])} (+{(b90['p75'] / s['last_close'] - 1) * 100:.2f}%), "
        f"1년 상위25% {fmt(b1y['p75'])} (+{(b1y['p75'] / s['last_close'] - 1) * 100:.2f}%)"
    )
    L.append("")
    L.append("## 오늘 환전 계획")
    L.append("")
    L.append(f"목표 **{lad['amount_usd']:,.0f}달러** 중 지금 **{lad['now_share_pct']:.0f}%** 환전 ({lad['bucket_label']}).")
    L.append("")
    L.append("| 단계 | 환율 | 비중 | 누적 | 달러 | 원화 | 근거 |")
    L.append("|---|---|---|---|---|---|---|")
    for st in lad["steps"]:
        gap = st.get("drop_from_current_pct")
        basis = st["level_name"] + (f" (현재가 {gap:+.2f}%)" if gap is not None else "")
        L.append(
            f"| {st['step']}단계 | {fmt(st['level'])} | {st['share_pct']:.1f}% | {st['cum_share_pct']:.1f}% | "
            f"{st['usd']:,.0f} | {st['krw']:,.0f}원 | {basis} |"
        )
    L.append("")
    L.append(f"전부 체결 시 총 {lad['total_krw']:,.0f}원 · 평균 환율 {fmt(lad['avg_rate_if_all_filled'])}원.")
    L.append("")
    L.append("## 산식")
    L.append("")
    L.append("- 백분위: 1년 일별 종가 중 현재 값보다 낮은 날의 비율(동값은 절반).")
    L.append("- 지금 환전 비중: 1년 백분위 20% 이하 50%, 40% 이하 35%, 60% 이하 25%, 80% 이하 15%, 그 위 5%.")
    L.append("- 하단 단계: 1년·90일 분위수(중앙값·하위25%·하위10%·하위5%)와 실제 최저 종가 3개 중 현재보다 낮은 값만 쓰고, 현재 환율의 0.15% 이내로 붙은 값은 하나만 남긴다. 남은 몫은 40/35/25 비중.")
    L.append("- 미래 환율 예측·목표 환율은 넣지 않는다. 모든 수치는 수집 데이터와 위 산식의 계산 결과다.")
    L.append("")
    L.append("> 이 값은 시장 호가(USD/KRW 고시 환율)다. 실제 은행·증권사 환전은 매매기준율에 스프레드·수수료가 붙어 표보다 불리하다.")
    L.append("> 갱신: `python3 ~/.hermes/scripts/investment/fx_band_guide.py --refresh` (20시간 지나면 자동 재수집)")
    if rep["notes"]:
        L.append("")
        for n in rep["notes"]:
            L.append(f"> {n}")
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- 셀프테스트
def selftest() -> int:
    fails = []
    counted = {"n": 0}

    def check(name, cond, detail=""):
        counted["n"] += 1
        if not cond:
            fails.append(f"{name} {detail}")

    vals = [100.0, 200.0, 300.0, 400.0, 500.0]
    check("percentile_rank 중앙", percentile_rank(vals, 300.0) == 50.0, percentile_rank(vals, 300.0))
    check("percentile_rank 최저", percentile_rank(vals, 100.0) == 10.0, percentile_rank(vals, 100.0))
    check("percentile_rank 최고", percentile_rank(vals, 500.0) == 90.0, percentile_rank(vals, 500.0))
    check("quantile p50", abs(quantile(vals, 0.5) - 300.0) < 1e-9, quantile(vals, 0.5))
    check("quantile p25", abs(quantile(vals, 0.25) - 200.0) < 1e-9, quantile(vals, 0.25))
    check("quantile 단일", quantile([7.0], 0.9) == 7.0)

    # 밴드: 1년치 합성 데이터(100~465원), 현재 300원
    ref = date(2026, 12, 11)
    rows = []
    for i in range(365):
        d = ref - timedelta(days=364 - i)
        rows.append({"date": d.isoformat(), "close": round(100 + i, 2)})
    b1y = band(rows, 365, ref, 300.0)
    check("밴드 관측치 365", b1y["observations"] == 365, b1y["observations"])
    check("밴드 최저", b1y["min"] == 100.0, b1y["min"])
    check("밴드 최고", b1y["max"] == 464.0, b1y["max"])
    check("백분위≈55", 50 <= b1y["position_pct"] <= 60, b1y["position_pct"])

    share, _ = bucket_for(10.0)
    check("버킷 하위20%→50", share == 50.0, share)
    share, _ = bucket_for(50.0)
    check("버킷 중간→25", share == 25.0, share)
    share, _ = bucket_for(95.0)
    check("버킷 상위→5", share == 5.0, share)

    lad = build_ladder(300.0, b1y, b1y, 1000.0)
    check("래더 4단계", len(lad["steps"]) == 4, len(lad["steps"]))
    check("래더 합 100%", abs(sum(s["share_pct"] for s in lad["steps"]) - 100.0) < 0.11,
          [s["share_pct"] for s in lad["steps"]])
    check("1단계=현재가", lad["steps"][0]["level"] == 300.0, lad["steps"][0]["level"])
    check("하단은 현재보다 낮음", all(s["level"] < 300.0 for s in lad["steps"][1:]),
          [s["level"] for s in lad["steps"][1:]])
    check("누적 마지막 100%", abs(lad["steps"][-1]["cum_share_pct"] - 100.0) < 0.11,
          lad["steps"][-1]["cum_share_pct"])
    check("달러 합계=목표", abs(sum(s["usd"] for s in lad["steps"]) - 1000.0) < 1.0,
          sum(s["usd"] for s in lad["steps"]))
    check("평균환율 범위", 300.0 > lad["avg_rate_if_all_filled"] > 200.0, lad["avg_rate_if_all_filled"])

    # 현재가가 1년 최저일 때: 하단 단계 없음 → 1단계가 100%
    lad_low = build_ladder(90.0, b1y, b1y, 1000.0)
    check("최저가일 때 1단계 100%", lad_low["steps"][0]["share_pct"] == 100.0, lad_low["steps"][0]["share_pct"])
    check("최저가일 때 단일 단계", len(lad_low["steps"]) == 1, len(lad_low["steps"]))

    if fails:
        print("SELFTEST FAIL")
        for f in fails:
            print(" -", f)
        return 1
    print(f"SELFTEST OK — {counted['n']}개 항목 통과")
    return 0


# ---------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="USD/KRW 밴드 대비 분할 환전 가이드 (실데이터 기반)")
    ap.add_argument("--refresh", action="store_true", help="캐시 무시하고 새로 수집")
    ap.add_argument("--json", action="store_true", help="JSON으로 출력")
    ap.add_argument("--md", metavar="PATH", help="마크다운 파일로 저장")
    ap.add_argument("--amount", type=float, default=DEFAULT_AMOUNT_USD, help="환전 예정 금액(USD), 기본 1000")
    ap.add_argument("--cache", default=CACHE, help="캐시 파일 경로")
    ap.add_argument("--selftest", action="store_true", help="산식 점검만 실행")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.amount <= 0:
        print("--amount 는 0보다 커야 합니다.", file=sys.stderr)
        return 2

    series = load_series(refresh=args.refresh, cache_path=args.cache)
    rep = build_report(series, args.amount)

    if args.md:
        text = render_md(rep)
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"저장: {args.md} ({len(text.encode('utf-8')):,}B)")
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    if not args.json and not args.md:
        print(render_text(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
