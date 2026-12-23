"""차트 데이터 fetching 모듈 (engine_v3.py에서 분리)"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def fetch_data(ticker: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
    """yfinance 데이터 가져오기"""
    import yfinance as yf

    interval_map = {"1w": "1wk", "1mo": "1mo", "1d": "1d"}
    yf_interval = interval_map.get(interval, interval)
    data = yf.download(ticker, period=period, interval=yf_interval, progress=False)
    if data.empty:
        raise ValueError(f"데이터가 비어있습니다: {ticker}")

    if isinstance(data.columns, pd.MultiIndex):
        data.columns = [col[0] if isinstance(col, tuple) else col for col in data.columns]

    required = ["Open", "High", "Low", "Close", "Volume"]
    missing = [c for c in required if c not in data.columns]
    if missing:
        raise ValueError(f"필수 컬럼 누락: {missing}")

    data.index = pd.to_datetime(data.index)
    return data.sort_index()


# ===== 외부 데이터 소스 (기존 engine_v3.py의 fetch_* 함수들) =====

def fetch_fear_greed_index(limit: int = 30) -> pd.DataFrame | None:
    try:
        import requests
        url = f"https://api.alternative.me/fng/?limit={limit}&format=json"
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        raw = resp.json()
        rows = list(reversed(raw.get("data", [])))
        records = []
        for r in rows:
            ts = int(r.get("timestamp", 0))
            records.append({"timestamp": pd.Timestamp(ts, unit="s"), "fear_greed": int(r.get("value", 0))})
        if not records:
            return None
        return pd.DataFrame(records).set_index("timestamp")
    except Exception:
        return None


def fetch_btc_dominance(days: int = 30) -> pd.DataFrame | None:
    try:
        import requests
        url = f"https://api.alternative.me/coindefi/market-cap-global/?limit={days}&format=json"
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        raw = resp.json()
        records = []
        for item in raw.get("data", []):
            ts = int(item.get("timestamp", 0))
            records.append({
                "timestamp": pd.Timestamp(ts, unit="s"),
                "btc_dominance": float(item.get("bitcoin", 0)),
            })
        if not records:
            return None
        return pd.DataFrame(records).set_index("timestamp")
    except Exception:
        return None


def fetch_fred_yield(start: str = "2020-01-01") -> pd.DataFrame | None:
    try:
        import requests
        url = "https://api.stlouisfed.org/fred/series/observations"
        params = {
            "series_id": "DGS10",
            "api_key": "",
            "file_type": "json",
            "observation_start": start,
        }
        resp = requests.get(url, params=params, timeout=10)
        resp.raise_for_status()
        raw = resp.json()
        records = []
        for obs in raw.get("observations", []):
            val = obs.get("value", ".")
            if val != ".":
                records.append({"date": obs["date"], "fred_yield_10y": float(val)})
        if not records:
            return None
        df = pd.DataFrame(records)
        df["date"] = pd.to_datetime(df["date"])
        return df.set_index("date")
    except Exception:
        return None


def fetch_ticker_data(
    ticker: str,
    period: str = "1y",
    interval: str = "1d",
    extra_days: int = 0,
) -> pd.DataFrame:
    df = fetch_data(ticker, period=period, interval=interval)
    if extra_days > 0:
        try:
            from analysis.technical.data_fetcher import fetch_ohlcv
            extra = fetch_ohlcv(ticker, "1d", days=period_to_days(period) + extra_days)
            if extra is not None and not extra.empty:
                combined = pd.concat([extra, df]).drop_duplicates(subset=[df.index.name or "index"])
                df = combined.sort_index()
        except Exception:
            pass
    return df


def period_to_days(period: str) -> int:
    if period.endswith("d"):
        return int(period[:-1])
    if period.endswith("wk"):
        return int(period[:-2]) * 7
    if period.endswith("mo"):
        return int(period[:-2]) * 30
    if period.endswith("y"):
        return int(period[:-1]) * 365
    return 365