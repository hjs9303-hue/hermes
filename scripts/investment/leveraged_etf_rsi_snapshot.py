#!/usr/bin/env python3
"""레버리지 ETF 45종목 RSI(14) 분포·정렬 스냅샷 생성기 (261217-IB10).

- 공식: 헤르메스 정본(invest_market_db.py / market_thermometer.py)과 동일한
  14일 단순평균 RSI(14) = 100 - 100 / (1 + 14일 상승합 / 14일 하락합).
- 중복 티커를 정규화·제거하고, 구간별 분포 합계가 100%가 되도록 검증한다.
- 정보 표시 전용이며 매수·매도 판단이나 자동주문 정보는 포함하지 않는다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Tuple

KST = timezone(timedelta(hours=9))

# 45개 주요 미국 레버리지·인버스 ETF (티커, 쉬운 이름, 구분, 배수)
LEVERAGED_ETF_UNIVERSE: List[Tuple[str, str, str, str]] = [
    ("TQQQ", "나스닥100 3배", "지수 상승형", "+3x"),
    ("QLD", "나스닥100 2배", "지수 상승형", "+2x"),
    ("UPRO", "S&P500 3배", "지수 상승형", "+3x"),
    ("SPXL", "S&P500 3배(디렉시온)", "지수 상승형", "+3x"),
    ("SSO", "S&P500 2배", "지수 상승형", "+2x"),
    ("UDOW", "다우30 3배", "지수 상승형", "+3x"),
    ("DDM", "다우30 2배", "지수 상승형", "+2x"),
    ("TNA", "러셀2000 중소형 3배", "지수 상승형", "+3x"),
    ("UWM", "러셀2000 중소형 2배", "지수 상승형", "+2x"),
    ("MIDU", "중형주 S&P400 3배", "지수 상승형", "+3x"),
    ("SQQQ", "나스닥100 인버스 3배", "지수 인버스", "-3x"),
    ("QID", "나스닥100 인버스 2배", "지수 인버스", "-2x"),
    ("SPXU", "S&P500 인버스 3배", "지수 인버스", "-3x"),
    ("SPXS", "S&P500 인버스 3배(디렉시온)", "지수 인버스", "-3x"),
    ("SDS", "S&P500 인버스 2배", "지수 인버스", "-2x"),
    ("SDOW", "다우30 인버스 3배", "지수 인버스", "-3x"),
    ("TZA", "러셀2000 인버스 3배", "지수 인버스", "-3x"),
    ("SRTY", "러셀2000 인버스 3배(프로)", "지수 인버스", "-3x"),
    ("SOXL", "반도체 3배", "섹터 상승형", "+3x"),
    ("USD", "반도체 2배", "섹터 상승형", "+2x"),
    ("TECL", "기술주 3배", "섹터 상승형", "+3x"),
    ("ROM", "기술주 2배", "섹터 상승형", "+2x"),
    ("FNGU", "빅테크 FANG+ 3배", "섹터 상승형", "+3x"),
    ("BULZ", "혁신기술 3배", "섹터 상승형", "+3x"),
    ("WEBL", "인터넷 3배", "섹터 상승형", "+3x"),
    ("LABU", "바이오 3배", "섹터 상승형", "+3x"),
    ("CURE", "헬스케어 3배", "섹터 상승형", "+3x"),
    ("FAS", "금융 3배", "섹터 상승형", "+3x"),
    ("ERX", "에너지 2배", "섹터 상승형", "+2x"),
    ("GUSH", "원유·가스 탐사 2배", "섹터 상승형", "+2x"),
    ("NRGU", "미국 빅오일 3배", "섹터 상승형", "+3x"),
    ("DPST", "지역은행 3배", "섹터 상승형", "+3x"),
    ("NAIL", "주택건설 3배", "섹터 상승형", "+3x"),
    ("DFEN", "항공우주·방산 3배", "섹터 상승형", "+3x"),
    ("RETL", "유통·소비 3배", "섹터 상승형", "+3x"),
    ("DRN", "부동산 리츠 3배", "섹터 상승형", "+3x"),
    ("UTSL", "유틸리티 3배", "섹터 상승형", "+3x"),
    ("WANT", "경기소비재 3배", "섹터 상승형", "+3x"),
    ("SOXS", "반도체 인버스 3배", "섹터 인버스", "-3x"),
    ("TECS", "기술주 인버스 3배", "섹터 인버스", "-3x"),
    ("FNGD", "빅테크 FANG+ 인버스 3배", "섹터 인버스", "-3x"),
    ("LABD", "바이오 인버스 3배", "섹터 인버스", "-3x"),
    ("FAZ", "금융 인버스 3배", "섹터 인버스", "-3x"),
    ("ERY", "에너지 인버스 2배", "섹터 인버스", "-2x"),
    ("DRIP", "원유·가스 인버스 2배", "섹터 인버스", "-2x"),
]

DASHBOARD_DATA_PATH = Path("/home/fred9303/.hermes/services/runtime/dashboard/static/data/invest_etf_rsi.json")
LOCAL_STORE_PATH = Path("/home/fred9303/.hermes/data/investment/etf_rsi_snapshot.json")


def dedupe_universe(rows: List[Tuple[str, str, str, str]]) -> Tuple[List[Tuple[str, str, str, str]], List[str]]:
    """티커를 대문자로 정규화하고 중복을 제거한다."""
    seen = set()
    unique_rows: List[Tuple[str, str, str, str]] = []
    removed: List[str] = []
    for ticker, name, category, lev in rows:
        tk = str(ticker or "").strip().upper()
        if not tk:
            continue
        if tk in seen:
            removed.append(tk)
            continue
        seen.add(tk)
        unique_rows.append((tk, name, category, lev))
    return unique_rows, removed


def compute_rsi14_from_closes(closes: List[float]) -> Dict[str, Any]:
    """종가 배열(오름차순, 15개 이상)로 14일 단순평균 RSI를 계산한다."""
    if len(closes) < 15:
        raise ValueError(f"종가 수 부족: {len(closes)}개 (최소 15개 필요)")
    recent = [float(x) for x in closes[-15:]]
    deltas = [recent[i] - recent[i - 1] for i in range(1, 15)]
    up_sum = sum(d for d in deltas if d > 0)
    down_sum = sum(-d for d in deltas if d < 0)
    if up_sum == 0 and down_sum == 0:
        rsi = 50.0
    elif down_sum == 0:
        rsi = 100.0
    else:
        rs = up_sum / down_sum
        rsi = 100.0 - (100.0 / (1.0 + rs))
    return {
        "rsi": round(rsi, 1),
        "rsi_raw": round(rsi, 4),
        "up_sum": round(up_sum, 4),
        "down_sum": round(down_sum, 4),
    }


def rsi_band_info(rsi: float) -> Tuple[str, str]:
    """RSI 값에 따른 쉬운 우리말 구간 라벨과 키를 돌려준다."""
    if rsi <= 30.0:
        return "oversold", "과매도 구간"
    if rsi < 45.0:
        return "low", "낮은 구간"
    if rsi < 55.0:
        return "neutral", "중립 구간"
    if rsi < 70.0:
        return "high", "높은 구간"
    return "overbought", "과매수 구간"


def build_distribution(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """5개 RSI 구간의 종목 수와 비중(%)을 계산하고 합계 100.0%를 맞춘다."""
    bands = [
        ("oversold", "30 이하 (과매도)", 0, 30),
        ("low", "30 ~ 45 (낮음)", 30, 45),
        ("neutral", "45 ~ 55 (중립)", 45, 55),
        ("high", "55 ~ 70 (높음)", 55, 70),
        ("overbought", "70 이상 (과매수)", 70, 100),
    ]
    total = len(items)
    counts = {k: 0 for k, _, _, _ in bands}
    for it in items:
        counts[it["band"]] = counts.get(it["band"], 0) + 1

    dist: List[Dict[str, Any]] = []
    if total == 0:
        for k, label, lo, hi in bands:
            dist.append({"key": k, "label": label, "min": lo, "max": hi, "count": 0, "pct": 0.0})
        return dist

    raw_pcts = [round((counts[k] / total) * 100.0, 1) for k, _, _, _ in bands]
    diff = round(100.0 - sum(raw_pcts), 1)
    if diff != 0:
        # 가장 큰 비중 구간에 반올림 오차(±0.1%)를 보정해 합계 100.0%를 보장
        max_idx = max(range(len(bands)), key=lambda idx: counts[bands[idx][0]])
        raw_pcts[max_idx] = round(raw_pcts[max_idx] + diff, 1)

    for idx, (k, label, lo, hi) in enumerate(bands):
        dist.append({
            "key": k,
            "label": label,
            "min": lo,
            "max": hi,
            "count": counts[k],
            "pct": raw_pcts[idx],
        })
    return dist


def fetch_and_build_snapshot() -> Dict[str, Any]:
    import pandas as pd
    import yfinance as yf

    unique_rows, removed_dups = dedupe_universe(LEVERAGED_ETF_UNIVERSE)
    tickers = [r[0] for r in unique_rows]

    history = yf.download(
        tickers,
        period="3mo",
        interval="1d",
        progress=False,
        group_by="ticker",
        auto_adjust=False,
        threads=False,
    )
    if history.empty:
        raise RuntimeError("Yahoo Finance 일봉 조회 결과가 비어 있습니다.")

    items: List[Dict[str, Any]] = []
    failed: List[Dict[str, str]] = []
    manual_checks: Dict[str, Dict[str, Any]] = {}

    for ticker, name, category, lev in unique_rows:
        try:
            closes_s = history[ticker]["Close"].dropna()
            if len(closes_s) < 15:
                failed.append({"ticker": ticker, "reason": f"일봉 부족({len(closes_s)}일)"})
                continue
            closes = [float(x) for x in closes_s.tolist()]
            calc = compute_rsi14_from_closes(closes)
            last_close = closes[-1]
            prev_close = closes[-2]
            chg_pct = ((last_close - prev_close) / prev_close * 100.0) if prev_close > 0 else 0.0
            as_of = pd.Timestamp(closes_s.index[-1]).date().isoformat()
            band_key, band_label = rsi_band_info(calc["rsi"])
            row = {
                "ticker": ticker,
                "name": name,
                "category": category,
                "leverage": lev,
                "direction": "인버스" if lev.startswith("-") else "상승형",
                "rsi": calc["rsi"],
                "band": band_key,
                "band_label": band_label,
                "close": round(last_close, 2),
                "change_pct": round(chg_pct, 2),
                "as_of": as_of,
                "bars": len(closes),
            }
            items.append(row)
            if ticker in ("TQQQ", "SOXL", "UPRO"):
                manual_checks[ticker] = {
                    "ticker": ticker,
                    "as_of": as_of,
                    "close": round(last_close, 2),
                    "up_sum_14d": calc["up_sum"],
                    "down_sum_14d": calc["down_sum"],
                    "rsi_formula": calc["rsi"],
                    "rsi_raw": calc["rsi_raw"],
                }
        except Exception as exc:  # noqa: BLE001
            failed.append({"ticker": ticker, "reason": str(exc)[:120]})

    # 낮은순 정렬로 순위 매기기
    sorted_asc = sorted(items, key=lambda x: (x["rsi"], x["ticker"]))
    total = len(sorted_asc)
    for idx, it in enumerate(sorted_asc, start=1):
        it["rank_low"] = idx
        it["rank_high"] = total - idx + 1

    dist = build_distribution(sorted_asc)
    dist_sum = round(sum(d["pct"] for d in dist), 1)
    oversold_cnt = sum(1 for it in sorted_asc if it["rsi"] <= 30.0)
    oversold_pct = round((oversold_cnt / total) * 100.0, 1) if total else 0.0

    highlights = {}
    for tk in ("TQQQ", "SOXL", "QLD", "UPRO"):
        found = next((x for x in sorted_asc if x["ticker"] == tk), None)
        if found:
            pct_pos = round((found["rank_low"] / total) * 100.0, 1) if total else 0.0
            highlights[tk] = {
                "rsi": found["rsi"],
                "band_label": found["band_label"],
                "rank_low": found["rank_low"],
                "rank_high": found["rank_high"],
                "total": total,
                "percentile_low": pct_pos,
                "close": found["close"],
                "as_of": found["as_of"],
            }

    as_of_dates = sorted({it["as_of"] for it in sorted_asc if it.get("as_of")})
    latest_as_of = as_of_dates[-1] if as_of_dates else None

    return {
        "ok": True,
        "generated_at": datetime.now(KST).isoformat(),
        "as_of": latest_as_of,
        "source": "Yahoo Finance 일봉 종가 (14일 RSI)",
        "formula": "14일 단순평균 RSI = 100 - 100 / (1 + 14일 상승합 / 14일 하락합)",
        "total_universe": len(unique_rows),
        "count": total,
        "deduped_removed": removed_dups,
        "failed_count": len(failed),
        "failed": failed,
        "oversold_count": oversold_cnt,
        "oversold_pct": oversold_pct,
        "distribution_sum_pct": dist_sum,
        "distribution": dist,
        "highlights": highlights,
        "verification": manual_checks,
        "items": sorted_asc,
        "note": "이 자료는 레버리지 ETF의 RSI 분포와 위치를 보여주는 참고 정보이며 매수·매도 권유가 아니에요.",
    }


def main() -> int:
    snap = fetch_and_build_snapshot()
    payload = json.dumps(snap, ensure_ascii=False, indent=2)
    for path in (DASHBOARD_DATA_PATH, LOCAL_STORE_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")
    print(json.dumps({
        "ok": snap["ok"],
        "count": snap["count"],
        "as_of": snap["as_of"],
        "oversold_count": snap["oversold_count"],
        "oversold_pct": snap["oversold_pct"],
        "distribution_sum_pct": snap["distribution_sum_pct"],
        "highlights": {k: {"rsi": v["rsi"], "rank_low": v["rank_low"]} for k, v in snap["highlights"].items()},
        "verification": snap["verification"],
        "paths": [str(DASHBOARD_DATA_PATH), str(LOCAL_STORE_PATH)],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
