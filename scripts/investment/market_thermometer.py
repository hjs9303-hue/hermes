#!/usr/bin/env python3
"""
Market Thermometer Service (시장 온도계 내재화 엔진)
- 로컬 헤르메스 지표로 기준 온도를 직접 산출
- 외부 시장 온도계의 3축 지표는 기준일을 표시한 참고 정보로만 병기
- 공포/탐욕 지수 (Fear & Greed Index), VIX 변동성, 나스닥/TQQQ 위치 지표를 종합하여
  무한매수법 및 VR 투자 환경의 '시장 온도'를 0~100도로 진단합니다.
"""

import urllib.request
import json
import logging
import copy
import time
from datetime import date, datetime, timezone
from typing import Dict, Any, Optional

logger = logging.getLogger("market_thermometer")

EXTERNAL_THERMOMETER_SNAPSHOT_URL = "https://market-thermometer-api.onrender.com/api/free/market/snapshot"
RSI_TICKERS = ("TQQQ", "SOXL", "QLD", "UPRO")
# The dashboard asks for this data in several widgets at once.  Keep one
# short-lived, in-process snapshot so those widgets cannot accidentally use
# different market closes during the same screen interaction.
MARKET_SNAPSHOT_TTL_SECONDS = 60
_market_snapshot_cache: Optional[Dict[str, Any]] = None
_market_snapshot_cached_at: Optional[float] = None


def _daily_close_validity(as_of: Optional[date], available: bool) -> Dict[str, Any]:
    """Classify daily-close freshness without assuming exchange holidays."""
    if not available or as_of is None:
        return {
            "state": "UNAVAILABLE",
            "label": "시세 자료 없음",
            "age_days": None,
            "planner_price_eligible": False,
        }

    age_days = max(0, (date.today() - as_of).days)
    # One calendar day can be a normal overnight delay.  Up to three days is
    # still shown as delayed (weekends/holidays), but stale data never fills a
    # planner price automatically; the normal direct price lookup remains.
    if age_days <= 1:
        state, label, eligible = "READY", "최신 일봉 기준", True
    elif age_days <= 3:
        state, label, eligible = "DELAYED", "기준일 확인 필요", True
    else:
        state, label, eligible = "STALE", "기준일이 오래됨", False
    return {
        "state": state,
        "label": label,
        "age_days": age_days,
        "planner_price_eligible": eligible,
    }


def _snapshot_metadata(rsi: Dict[str, Any], *, cached: bool, age_seconds: int) -> Dict[str, Any]:
    as_of_text = rsi.get("as_of") if rsi.get("available") else None
    try:
        as_of = datetime.strptime(str(as_of_text), "%Y-%m-%d").date() if as_of_text else None
    except ValueError:
        as_of = None
    validity = _daily_close_validity(as_of, bool(rsi.get("available")))
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cached": cached,
        "age_seconds": max(0, int(age_seconds)),
        **validity,
    }


def get_external_thermometer_reference() -> Dict[str, Any]:
    """Return the linked helper's three-axis snapshot without affecting Hermes signals."""
    try:
        req = urllib.request.Request(
            EXTERNAL_THERMOMETER_SNAPSHOT_URL,
            headers={"User-Agent": "HermesDashboard/1.0"},
        )
        with urllib.request.urlopen(req, timeout=4) as res:
            payload = json.loads(res.read().decode("utf-8"))

        as_of = str(payload.get("date") or "").strip()
        as_of_date = datetime.strptime(as_of, "%Y-%m-%d").date()
        age_days = max(0, (date.today() - as_of_date).days)
        return {
            "available": True,
            "as_of": as_of,
            "age_days": age_days,
            "stale": age_days > 1,
            "temperature": round(float(payload["totalTemperatureScore"]), 1),
            "regime": str(payload.get("marketRegime") or "판단 불가"),
            "vix": round(float(payload["vixValue"]), 2),
            "fear_greed": round(float(payload["fearGreedValue"]), 1),
            "forward_pe": round(float(payload["forwardPeValue"]), 2),
        }
    except Exception as exc:
        logger.info("External thermometer reference unavailable: %s", exc)
        return {"available": False}

def get_fear_greed() -> Dict[str, Any]:
    """공포/탐욕 지수 수집.

    수집에 실패하면 50(중립)을 지어내지 않고 value=None, ok=False 로 돌려준다.
    화면은 이 값이 없을 때 '미수집'으로 표시해야 한다.
    """
    url = "https://api.alternative.me/fng/?limit=1"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as res:
            data = json.loads(res.read().decode("utf-8"))
            item = data.get("data", [{}])[0]
            val = int(item["value"])
            label = item.get("value_classification", "Neutral")
            as_of = None
            try:
                ts = int(item.get("timestamp"))
                as_of = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
            except (TypeError, ValueError):
                as_of = None
            return {"value": val, "label": label, "ok": True, "as_of": as_of}
    except Exception as e:
        logger.warning(f"Fear & Greed fetch failed: {e}")
        return {"value": None, "label": "미수집", "ok": False, "as_of": None}

def get_vix_index() -> Optional[float]:
    """VIX 변동성 지수 수집.

    조회에 실패하면 20.0(중립)을 지어내지 않고 None 을 돌려준다.
    """
    try:
        import yfinance as yf
        last = yf.Ticker("^VIX").fast_info.get("lastPrice")
        vix = float(last)
        if vix <= 0:
            return None
        return round(vix, 2)
    except Exception as exc:  # noqa: BLE001
        logger.warning("VIX fetch failed: %s", exc)
        return None


def get_leveraged_etf_rsi() -> Dict[str, Any]:
    """Return RSI(14) for the ETFs supported by the internal infinite-buy planner."""
    try:
        import pandas as pd
        import yfinance as yf

        history = yf.download(
            list(RSI_TICKERS),
            period="3mo",
            interval="1d",
            progress=False,
            group_by="ticker",
            auto_adjust=False,
        )
        if history.empty:
            raise ValueError("empty price history")

        items = []
        for ticker in RSI_TICKERS:
            closes = history[ticker]["Close"].dropna()
            if len(closes) < 15:
                continue
            delta = closes.diff()
            gains = delta.clip(lower=0).rolling(window=14, min_periods=14).mean()
            losses = (-delta.clip(upper=0)).rolling(window=14, min_periods=14).mean()
            average_gain = float(gains.iloc[-1])
            average_loss = float(losses.iloc[-1])
            if average_gain == 0 and average_loss == 0:
                rsi = 50.0
            elif average_loss == 0:
                rsi = 100.0
            else:
                rsi = 100 - (100 / (1 + average_gain / average_loss))
            if rsi <= 35:
                label = "과매도 참고"
            elif rsi >= 65:
                label = "과매수 참고"
            else:
                label = "중립"
            latest_close = float(closes.iloc[-1])
            latest_date = pd.Timestamp(closes.index[-1]).date().isoformat()
            items.append({
                "ticker": ticker,
                "rsi": round(rsi, 1),
                "label": label,
                "close": round(latest_close, 2),
                "as_of": latest_date,
            })

        as_of = pd.Timestamp(history.index[-1]).date()
        validity = _daily_close_validity(as_of, bool(items))
        return {
            "available": bool(items),
            "period": 14,
            "source": "Yahoo Finance 일봉 종가",
            "as_of": as_of.isoformat(),
            "age_days": validity["age_days"],
            "stale": validity["state"] == "STALE",
            "validity": validity,
            "items": items,
        }
    except Exception as exc:
        logger.info("Leveraged ETF RSI unavailable: %s", exc)
        return {"available": False, "items": []}

def compute_market_temperature() -> Dict[str, Any]:
    """
    종합 시장 온도 계산 (0도: 극단적 공포/바닥 매수 구간 ~ 100도: 과열/고점 익절 구간)
    """
    global _market_snapshot_cache, _market_snapshot_cached_at
    now_monotonic = time.monotonic()
    if (
        _market_snapshot_cache is not None
        and _market_snapshot_cached_at is not None
        and now_monotonic - _market_snapshot_cached_at < MARKET_SNAPSHOT_TTL_SECONDS
    ):
        result = copy.deepcopy(_market_snapshot_cache)
        snapshot = _snapshot_metadata(
            result.get("rsi", {}),
            cached=True,
            age_seconds=int(now_monotonic - _market_snapshot_cached_at),
        )
        # Keep the original collection time; only the cache age changes.
        snapshot["generated_at"] = result.get("snapshot", {}).get("generated_at", snapshot["generated_at"])
        result["snapshot"] = snapshot
        return result

    fg = get_fear_greed()
    vix_raw = get_vix_index()
    vix = float(vix_raw) if isinstance(vix_raw, (int, float)) else None
    fg_value = fg.get("value") if fg.get("ok") else None

    # VIX 12~35 구간을 100~0 스케일로 정규화
    vix_score = max(0, min(100, (35 - vix) / (35 - 12) * 100)) if vix is not None else None

    # 종합 온도 = 공포탐욕 60% + VIX 역점수 40%
    # 지표 하나가 없을 때 다른 지표를 그대로 온도로 쓰고, 부분 수집임을 밝힌다.
    partial = False
    if fg_value is not None and vix_score is not None:
        temp = round(fg_value * 0.6 + vix_score * 0.4, 1)
    elif fg_value is not None:
        temp = round(float(fg_value), 1)
        partial = True
    elif vix_score is not None:
        temp = round(float(vix_score), 1)
        partial = True
    else:
        rsi_only = get_leveraged_etf_rsi()
        return {
            "status": "unavailable",
            "error": "공포탐욕·VIX 모두 수집하지 못했습니다.",
            "temperature": None,
            "zone": None,
            "zone_label": "미수집",
            "zone_color": "#64748b",
            "guide": "시장 심리·변동성 지표를 오늘 수집하지 못했습니다. 지표가 없는 상태를 중립으로 해석하지 않습니다.",
            "metrics": {
                "fear_greed": None,
                "fear_greed_label": fg.get("label") or "미수집",
                "fear_greed_ok": False,
                "fear_greed_as_of": None,
                "vix": None,
                "vix_ok": False,
            },
            "rsi": rsi_only,
            "external_reference": get_external_thermometer_reference(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "snapshot": _snapshot_metadata(rsi_only, cached=False, age_seconds=0),
        }

    if temp <= 25:
        zone = "COLD"
        zone_label = "극단적 냉각 (적극 매수 구간)"
        zone_color = "#3b82f6" # 파랑
        guide = "시장이 심한 공포 상태입니다. 무한매수 분할 매수와 VR 하방 밴드 진입에 최적의 환경입니다."
    elif temp <= 45:
        zone = "COOL"
        zone_label = "냉각 (매수 우위 구간)"
        zone_color = "#60a5fa" # 하늘
        guide = "변동성이 다소 높으나 우량 레버리지 상품을 꾸준히 적립하기에 유리한 국면입니다."
    elif temp <= 65:
        zone = "WARM"
        zone_label = "적정 (중립 관망 구간)"
        zone_color = "#10b981" # 초록
        guide = "시장 심리가 균형을 이루고 있습니다. 정해진 LOC 분할 규칙을 기계적으로 유지하세요."
    elif temp <= 80:
        zone = "HOT"
        zone_label = "과열 (분할 익절 검토)"
        zone_color = "#f59e0b" # 주황
        guide = "시장이 낙관에 젖어 있습니다. 목표 수익률 도달 종목의 분할 익절을 준비하세요."
    else:
        zone = "OVERHEAT"
        zone_label = "극단적 과열 (현금 확보 권장)"
        zone_color = "#ef4444" # 빨강
        guide = "과열 경보 상태입니다. 신규 매수를 자제하고 VR 상방 밴드 돌파 시 현금을 적극 확보하세요."

    if partial:
        missing = "VIX" if fg_value is not None else "공포탐욕 지수"
        guide = f"{missing}를 수집하지 못해 남은 지표만으로 계산한 잠정 온도입니다. " + guide
    if (fg_value is not None and vix_score is not None
            and fg_value <= 20 and vix_score >= 40):
        guide += " 다만 공포탐욕은 극단적 공포인데 VIX는 중간 수준이라 심리와 변동성이 엇갈립니다."

    rsi = get_leveraged_etf_rsi()
    result = {
        "status": "partial" if partial else "success",
        "temperature": temp,
        "zone": zone,
        "zone_label": zone_label,
        "zone_color": zone_color,
        "guide": guide,
        "metrics": {
            "fear_greed": fg_value,
            "fear_greed_label": fg.get("label") or "미수집",
            "fear_greed_ok": bool(fg.get("ok")),
            "fear_greed_as_of": fg.get("as_of"),
            "vix": vix,
            "vix_ok": vix is not None,
            "partial": partial,
            "divergence": (fg_value is not None and vix_score is not None
                           and fg_value <= 20 and vix_score >= 40),
        },
        "rsi": rsi,
        "partial": partial,
        # This is deliberately excluded from the Hermes temperature and guide.
        # It is a separately dated external reference, not a trade signal.
        "external_reference": get_external_thermometer_reference(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "snapshot": _snapshot_metadata(rsi, cached=False, age_seconds=0),
    }
    # Only successful, complete response shapes are cached.  Individual
    # upstream fallbacks remain visible in the payload and never fabricate
    # quote freshness.
    _market_snapshot_cache = copy.deepcopy(result)
    _market_snapshot_cached_at = now_monotonic
    return result

if __name__ == "__main__":
    result = compute_market_temperature()
    print(json.dumps(result, ensure_ascii=False, indent=2))
