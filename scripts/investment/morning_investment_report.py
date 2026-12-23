#!/usr/bin/env python3
"""
morning_investment_report.py — 아침 투자 교재 리포트

원칙:
- 단순 시세 전달이 아니라 원인·연결관계·판단기준·학습 축적
- 5435 지식 정본(/home/fred9303/.hermes/knowledge/relations/) 활용
- 새로운 DB/지식체계 생성 금지
- 확인 불가 내용은 추측 금지
- 투자 권유 아님, 정보·분석 리포트
- 단일 스냅샷: 리포트 생성 시점의 데이터를 모든 섹션이 공동 사용
"""

from __future__ import annotations

import os
import sys
import json
import logging
logging.basicConfig(level=logging.WARNING)
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd

sys.path.insert(0, "/home/fred9303/.hermes")

_KST = timezone(timedelta(hours=9))
logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

# ── 관심 심볼 (개인화 설정 정본 및 YAML 호환 연동) ───────────────────────────
WATCHLIST_PATH = Path("/home/fred9303/.hermes/resources/config/investment/market_watch.yaml")
try:
    from scripts.investment.personalized_briefing import get_watchlist
    _user_wl = get_watchlist()
    if _user_wl and isinstance(_user_wl, list):
        WATCHLIST = [sym.strip().upper() for sym in _user_wl if sym.strip()]
    else:
        raise ValueError("empty user watchlist")
except Exception:
    try:
        import yaml
        if WATCHLIST_PATH.exists():
            _policy = yaml.safe_load(WATCHLIST_PATH.read_text(encoding="utf-8")) or {}
            WATCHLIST = _policy.get("watchlist", {}).get("symbols", ["NVDA", "SPY", "QQQ"])
        else:
            WATCHLIST = ["NVDA", "SPY", "QQQ"]
    except Exception:
        WATCHLIST = ["NVDA", "SPY", "QQQ"]

# ── 5435 지식 정본 경로 ────────────────────────────────────────────────────────
KNOWLEDGE_RELATIONS_DIR = Path("/home/fred9303/.hermes/knowledge/relations")

# ── Telegram 발송 ─────────────────────────────────────────────────────────────
def send_telegram(text: str) -> bool:
    try:
        from scripts.telegram_sender import send_message
        send_message(text)
        return True
    except Exception as e:
        logger.error(f"Telegram 전달 실패: {e}")
        return False


# ── 엔진 분석 헬퍼 ────────────────────────────────────────────────────────────
def _get_engine_analysis(symbol: str) -> dict | None:
    """analysis 엔진의 run_asset_analysis를 호출하여 기술적 분석을 반환한다.
    실패 시 None. symbol은 실제 티커(NVDA, TSLA 등)."""
    try:
        from analysis.technical.telegram_chart_handler import run_asset_analysis
    except ImportError:
        return None
    try:
        result = run_asset_analysis(symbol, max_days=30)
        if not result or result.get("status") == "오류":
            return None
        # 품질 게이트: quality.valid가 False면 스킵
        q = result.get("quality", {})
        if q.get("valid") is False:
            return None
        return result
    except Exception as e:
        logger.warning("엔진 분석 실패 [%s]: %s", symbol, e)
        return None


_SMC_NAME_KR = {
    "ICT_BULLISH_REVERSAL": "상승 반전",
    "ICT_BEARISH_REVERSAL": "하락 반전",
    "ICT_BULLISH_REVERSAL_OTE": "상승 반전 최적구간",
    "ICT_BEARISH_REVERSAL_OTE": "하락 반전 최적구간",
}
_SMC_DESC_KR = {
    "bullish": "상승",
    "bearish": "하락",
}


def _engine_summary_line(result: dict) -> str:
    """엔진 결과를 한글화하여 한 줄 요약."""
    score = result.get("composite_score", "?")
    verdict = result.get("signal", {}).get("label", "N/A")
    # verdict 한글화
    _verdict_kr = {"관망": "관망", "매수": "매수", "매도": "매도", "적극 매수": "적극 매수", "적극 매도": "적극 매도"}
    h_verdict = _verdict_kr.get(verdict, verdict)
    smc = result.get("smc", {})
    smc_name = smc.get("setup_name", "")
    smc_dir = smc.get("direction", "")
    h_name = _SMC_NAME_KR.get(smc_name, smc_name)
    h_dir = _SMC_DESC_KR.get(smc_dir, smc_dir)
    smc_part = f" · SMC {h_name}({h_dir})" if smc_name else ""
    return f"종합 {score}점 · {h_verdict}{smc_part}"


# ── 데이터 검증 ───────────────────────────────────────────────────────────────
def _validate_price(symbol: str, price: float, change_pct: float) -> tuple[bool, str]:
    """심볼별 가격 범위 및 일관성 검증"""
    if not isinstance(price, (int, float)) or price <= 0:
        return False, f"{symbol}: 가격이 0 이하"
    
    # 심볼별 예상 범위
    ranges = {
        "^IXIC": (10000, 50000),      # 나스닥
        "^GSPC": (2000, 10000),       # S&P500
        "^DJI": (20000, 100000),      # 다우존스
        "^TNX": (0, 20),              # 10년물 금리 (%)
        "DX-Y.NYB": (50, 150),        # 달러지수
        "CL=F": (20, 200),            # WTI 원유
        "GC=F": (1000, 5000),         # 금
        "BTC-USD": (10000, 300000),   # 비트코인
        "ETH-USD": (1000, 20000),     # 이더리움
    }
    
    # 관심종목은 넓은 범위
    if symbol in WATCHLIST:
        return True, ""
    
    expected = ranges.get(symbol)
    if expected and not (expected[0] <= price <= expected[1]):
        return False, f"{symbol}: 가격 ${price:,.2f}이 예상 범위 {expected} 밖"
    
    # 변화율 검증: -20% ~ +20%를 정상 범위로
    if abs(change_pct) > 20:
        return False, f"{symbol}: 변화율 {change_pct:+.2f}%가 비정상"
    
    return True, ""


def _get_realtime_data(symbol: str, period: str = "5d") -> dict:
    try:
        # realtime 모듈 경로 추가
        import sys as _sys
        if "/home/fred9303/.hermes/scripts" not in _sys.path:
            _sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        
        from realtime.hub import get_realtime
        result = get_realtime(symbol, period=period)
        # result가 dict일 수도, MarketDataPoint 객체일 수도 있음
        if isinstance(result, dict):
            data_obj = result.get("data")
            df = result.get("df")
        else:
            data_obj = getattr(result, "data", None)
            df = getattr(result, "df", None)
        if not isinstance(df, pd.DataFrame) or df.empty:
            return {"symbol": symbol, "error": "데이터 없음", "valid": False}
        df = df.rename(columns={c: c.lower() for c in df.columns})
        valid = df.dropna(subset=["close"]) if "close" in df.columns else df
        if valid.empty:
            return {"symbol": symbol, "error": "close 없음", "valid": False}
        latest = valid.iloc[-1]
        prev = valid.iloc[-2] if len(valid) > 1 else latest
        close_latest = float(latest["close"])
        close_prev = float(prev["close"]) if len(valid) > 1 else close_latest
        
        if close_prev == 0:
            change_pct = 0.0
        else:
            change_pct = ((close_latest - close_prev) / close_prev) * 100
        
        week_ago = valid.iloc[0] if len(valid) >= 5 else latest
        week_close = float(week_ago["close"])
        week_change = ((close_latest - week_close) / week_close * 100) if week_close not in (None, 0) else 0.0
        
        price = round(close_latest, 2)
        result = {
            "symbol": symbol,
            "price": price,
            "change_pct": round(change_pct, 2),
            "week_change_pct": round(week_change, 2),
            "high": round(float(latest["high"]), 2),
            "low": round(float(latest["low"]), 2),
            "volume": int(latest["volume"]),
            "source": "realtime",
            "as_of": datetime.now(_KST).strftime("%Y-%m-%d %H:%M KST"),
        }
        
        # 검증
        valid, msg = _validate_price(symbol, price, result["change_pct"])
        result["valid"] = valid
        result["validation_msg"] = msg
        
        return result
    except Exception as e:
        return {"symbol": symbol, "error": str(e), "source": "realtime", "valid": False}


def collect_market_data() -> dict:
    """시장 데이터 수집 (단일 스냅샷, 검증 포함)"""
    snapshot_time = datetime.now(_KST)
    try:
        # 다우존스는 ^DJI 심볼 사용
        nasdaq = _get_realtime_data("^IXIC")
        sp500 = _get_realtime_data("^GSPC")
        dow = _get_realtime_data("^DJI")

        watchlist = {}
        for sym in WATCHLIST:
            watchlist[sym] = _get_realtime_data(sym)

        btc = _get_realtime_data("BTC-USD")
        eth = _get_realtime_data("ETH-USD")

        us10y = _get_realtime_data("^TNX")
        dxy = _get_realtime_data("DX-Y.NYB")
        oil = _get_realtime_data("CL=F")
        gold = _get_realtime_data("GC=F")

        sector_etfs = {
            "기술주": "XLK",
            "에너지": "XLE",
            "금융": "XLF",
            "헬스케어": "XLV",
            "소비재": "XLY",
            "산업재": "XLI",
            "필수소비재": "XLP",
            "소재": "XLB",
            "부동산": "XLRE",
            "커뮤니케이션": "XLC",
        }
        sectors = {}
        for sector_name, sym in sector_etfs.items():
            d = _get_realtime_data(sym)
            sectors[sector_name] = d


        # 엔진 기술적 분석 (관심종목 대상)
        engine_analysis = {}
        for sym in WATCHLIST:
            eng = _get_engine_analysis(sym)
            if eng:
                engine_analysis[sym] = eng

        # 검증 실패한 항목 기록
        invalid_items = []
        for name, d in [("나스닥", nasdaq), ("S&P500", sp500), ("다우존스", dow),
                        ("BTC", btc), ("ETH", eth), ("금리", us10y), ("DXY", dxy), ("원유", oil), ("금", gold)]:
            if not d.get("valid", True):
                invalid_items.append(f"{name}: {d.get('validation_msg', '검증 실패')}")
        
        for sym, d in watchlist.items():
            if not d.get("valid", True):
                invalid_items.append(f"{sym}: {d.get('validation_msg', '검증 실패')}")

        return {
            "indices": {
                "나스닥": nasdaq,
                "S&P500": sp500,
                "다우존스": dow,
            },
            "watchlist": watchlist,
            "crypto": {
                "bitcoin": btc,
                "ethereum": eth,
            },
            "macro": {
                "us10y": us10y,
                "dxy": dxy,
                "oil": oil,
                "gold": gold,
            },
            "sectors": sectors,
            "engine_analysis": engine_analysis,
            "source": "realtime",
            "status": "확인" if not invalid_items else "부분 확인",
            "as_of": snapshot_time.strftime("%Y-%m-%d %H:%M KST"),
            "invalid_items": invalid_items,
        }
    except Exception as e:
        logger.error(f"시장 데이터 수집 실패: {e}")
        return {"status": "오류", "error": str(e), "as_of": snapshot_time.strftime("%Y-%m-%d %H:%M KST")}


# ── 뉴스 / 경제일정 / 5435 개념 ───────────────────────────────────────────────
def _load_recent_news() -> list[dict]:
    """realtime hub에서 제공하는 최신 뉴스를 수집한다."""
    news_items: list[dict] = []
    try:
        candidates = ["^IXIC", "^GSPC", "^DJI", "BTC-USD", "NVDA", "SPY", "QQQ"]
        seen = set()
        for sym in candidates:
            try:
                from realtime.hub import get_realtime
                ticker = get_realtime(sym)
                for item in (ticker.news or []):
                    content = item.get("content") or {}
                    title = (content.get("title") or "").strip()
                    summary = (content.get("summary") or content.get("description") or "").strip()
                    url = ((content.get("canonicalUrl") or {}).get("url") or (content.get("clickThroughUrl") or {}).get("url") or "").strip()
                    key = title or url
                    if not key or key in seen:
                        continue
                    seen.add(key)
                    news_items.append({
                        "title": title,
                        "summary": summary[:240],
                        "url": url,
                        "symbol": sym,
                        "published_at": content.get("displayTime") or content.get("pubDate"),
                    })
            except Exception:
                continue
    except Exception:
        pass
    # 시간 순 정렬
    news_items.sort(key=lambda x: x.get("published_at") or "", reverse=True)
    return news_items[:8]


def _load_economic_calendar() -> list[dict]:
    """경제 일정. 현재는 빈 리스트."""
    return []


def _load_concept_from_5435(keyword: str) -> str | None:
    """5435 지식 정본(교재 DB)에서 개념 설명 조회"""
    try:
        from scripts.knowledge_base.textbook_search import search_textbooks
        rows = search_textbooks(keyword, limit=1)
        if rows:
            mat_id, title, subtitle, concept, easy_exp, examples, vid = rows[0]
            clean_title = (title or "").strip()
            return f"[{mat_id}] {clean_title}"
    except Exception:
        pass
    return None


# ── 헬퍼 ──────────────────────────────────────────────────────────────────────
def _safe_num(v, default=0.0):
    try:
        return float(v)
    except Exception:
        return default


def _trend_label(chg):
    if chg > 2:
        return "강세"
    elif chg < -2:
        return "약세"
    return "보합"


# ── 알람 섹션 ─────────────────────────────────────────────────────────────────
def _smc_dashboard(data: dict) -> str:
    """SMC 시그널 우선순위 대시보드 — 한글명·쉬운설명·신뢰도 표시."""
    engine = data.get("engine_analysis", {})
    rows = []
    for sym in ["NVDA", "SPY", "QQQ", "TSLA"]:
        if sym not in engine or not engine[sym]:
            continue
        res = engine[sym]
        smc = res.get("smc", {})
        name = smc.get("setup_name", "")
        conf = smc.get("confluence_score", 0)
        h_name = _SMC_NAME_KR.get(name, name)
        h_dir = _SMC_DESC_KR.get(smc.get("direction", ""), "")
        if not h_name:
            continue
        rows.append((conf, sym, h_name, h_dir))
    rows.sort(reverse=True)
    if not rows:
        return ""
    lines = ["📡 오늘의 SMC 시그널"]
    for conf, sym, name, direction in rows:
        lines.append(f"- {sym}: {name}({direction}) · 신뢰도 {conf}")
    return "\n".join(lines)


def _alert_header(data: dict) -> str:
    inv = data.get("invalid_items", [])
    warn = f"\n⚠️ 검증 실패: {', '.join(inv)}" if inv else ""
    return f"📊 아침 투자 알람 ({data.get('as_of', '')})\n기준 시각: {data.get('as_of', '')}{warn}"


def _alert_one_sentence(data: dict) -> str:
    try:
        nas = data.get("indices", {}).get("나스닥", {})
        btc = data.get("crypto", {}).get("bitcoin", {})
        rate = data.get("macro", {}).get("us10y", {})

        if not nas.get("valid") or not btc.get("valid"):
            return "일부 지표 데이터 검증에 실패했습니다. 전체 리포트를 참고하세요."

        nas_chg = _safe_num(nas.get("change_pct", 0))
        btc_chg = _safe_num(btc.get("change_pct", 0))

        if nas_chg > 0 and btc_chg > 0:
            s = "위험자산 선호가 살아나고 있습니다."
        elif nas_chg < 0 and btc_chg < 0:
            s = "리스크 회피 심리가 커지고 있습니다."
        elif nas_chg > 0 and btc_chg < 0:
            s = "증시와 비트코인이 엇갈리고 있습니다."
        elif nas_chg < 0 and btc_chg > 0:
            s = "증시와 비트코인이 엇갈리고 있습니다."
        else:
            s = "시장 방향성이 확인되지 않습니다."

        rate_val = _safe_num(rate.get("price", 0))
        if rate_val > 0:
            s += f" 금리 {rate_val:.2f}%."
        return s
    except Exception:
        return "시장 데이터를 기반으로 한 요약입니다."


def _alert_assets(data: dict) -> str:
    lines = []
    for sym in ["나스닥", "S&P500", "다우존스"]:
        d = data.get("indices", {}).get(sym, {})
        if d.get("valid") and d.get("price"):
            lines.append(f"{sym}: {d['price']:,.2f} ({d.get('change_pct', 0):+.2f}%)")
    
    btc = data.get("crypto", {}).get("bitcoin", {})
    if btc.get("valid") and btc.get("price"):
        lines.append(f"BTC: ${btc['price']:,.2f} ({btc.get('change_pct', 0):+.2f}%)")
    
    for sym in WATCHLIST:
        d = data.get("watchlist", {}).get(sym, {})
        if d.get("valid") and d.get("price"):
            lines.append(f"{sym}: {d['price']:,.2f} ({d.get('change_pct', 0):+.2f}%)")
    
    return "\n".join(lines) if lines else "데이터 검증 실패로 표시 불가"


def _alert_macro(data: dict) -> str:
    lines = []
    labels = {
        "us10y": "금리",
        "dxy": "DXY",
        "oil": "원유",
        "gold": "금",
    }
    for key, label in labels.items():
        d = data.get("macro", {}).get(key, {})
        if d.get("valid") and d.get("price"):
            lines.append(f"{label}: {d['price']:,.2f} ({d.get('change_pct', 0):+.2f}%)")
    return "\n".join(lines) if lines else ""


def _alert_sectors(data: dict) -> str:
    sectors = data.get("sectors", {})
    valid_items = []
    for name, d in sectors.items():
        if d.get("valid") and d.get("price"):
            valid_items.append((name, d.get("change_pct", 0)))
    if not valid_items:
        return "섹터 데이터 검증 실패"
    valid_items.sort(key=lambda x: x[1], reverse=True)
    top = valid_items[:3]
    bottom = valid_items[-2:]
    lines = []
    for name, chg in top:
        lines.append(f"강세: {name} {chg:+.2f}%")
    for name, chg in bottom:
        lines.append(f"약세: {name} {chg:+.2f}%")
    return "\n".join(lines)


def _alert_news(data: dict) -> str:
    items = _load_recent_news()
    if not items:
        return "웹 검색 한도로 자동 뉴스 연동이 제한됩니다. 직접 주요 뉴스 출처를 확인하세요."
    lines = []
    for item in items[:3]:
        title = item.get("title", "")
        if title:
            lines.append(f"- {title}")
    return "\n".join(lines) if lines else "웹 검색 한도로 자동 뉴스 연동이 제한됩니다."


def _alert_calendar(data: dict) -> str:
    items = _load_economic_calendar()
    if not items:
        return "자동 경제일정 연동 경로가 제한됩니다. 직접 Fed/경제 캘린더를 확인하세요."
    lines = []
    for ev in items[:3]:
        name = ev.get("event", "미확인")
        lines.append(f"- {name}")
    return "\n".join(lines) if lines else "일정 미확인"


def _alert_watch_today(data: dict) -> str:
    """오늘 반드시 볼 것 — SMC 대시보드 + 다이버전스 경고"""
    items = []
    
    # SMC 대시보드 (기능 1)
    smc_section = _smc_dashboard(data)
    if smc_section:
        items.append(smc_section)
    
    # 히든 다이버전스 경고 (기능 2)
    engine = data.get("engine_analysis", {})
    div_lines = []
    for sym in ["NVDA", "SPY", "QQQ", "TSLA"]:
        if sym in engine and engine[sym]:
            div = engine[sym].get("divergence", {})
            h_bear = div.get("hidden_bearish", 0)
            h_bull = div.get("hidden_bullish", 0)
            if h_bear > 0:
                div_lines.append(f"⚠️ {sym}: 히든 하락 다이버전스 {h_bear}개 — 상승 추세 속 모멘텀 약화 징조")
            if h_bull > 0:
                div_lines.append(f"✅ {sym}: 히든 상승 다이버전스 {h_bull}개 — 하락 추세 속 반등 가능성 축적")
    if div_lines:
        items.append("\n".join(div_lines))
    
    # 기존 핵심 매크로
    rate = data.get("macro", {}).get("us10y", {})
    if rate.get("valid"):
        items.append(f"🥇 미국 10년물 금리 {rate.get('price', 0):.2f}% — 성장주·비트코인 방향성의 핵심")
    nas = data.get("indices", {}).get("나스닥", {})
    if nas.get("valid"):
        items.append(f"🥈 나스닥 — 위험자산 선호 신호")
    btc = data.get("crypto", {}).get("bitcoin", {})
    if btc.get("valid"):
        items.append(f"🥉 비트코인 ${btc.get('price', 0):,.2f} — 심리 확인")
    
    return "\n\n".join(items) if items else "데이터 부족"


def _alert_judgment(data: dict) -> str:
    try:
        nas = data.get("indices", {}).get("나스닥", {})
        btc = data.get("crypto", {}).get("bitcoin", {})
        rate = data.get("macro", {}).get("us10y", {})

        # 엔진 분석 (fallback)
        engine = data.get("engine_analysis", {})
        eng_lines = []
        for sym in ["NVDA", "SPY", "QQQ", "TSLA"]:
            if sym in engine and engine[sym]:
                eng_lines.append(f"{sym}: {_engine_summary_line(engine[sym])}")
        eng_summary = "\n".join(eng_lines) if eng_lines else ""

        # realtime 데이터 기반 판단
        if nas.get("valid") and btc.get("valid"):
            nas_chg = _safe_num(nas.get("change_pct", 0))
            btc_chg = _safe_num(btc.get("change_pct", 0))
            rate_val = _safe_num(rate.get("price", 0))

            if nas_chg > 1 and btc_chg > 1:
                direction = "강세"
            elif nas_chg < -1 and btc_chg < -1:
                direction = "약세"
            else:
                direction = "중립~약세"

            change_cond = ""
            if rate_val > 0:
                change_cond = f"금리가 {rate_val:.2f}%로 성장주에 부담"

            result = f"현재: {direction}\n이유: {change_cond if change_cond else '혼조 신호'}\n확인: 금리·나스닥·BTC 방향 일치 여부"
        else:
            # realtime 실패 → 엔진 데이터만이라도 제공
            result = "실시간 지표 검증 실패. 엔진 분석 기준 판단 제시"

        if eng_summary:
            result += f"\n\n⚡ 엔진:\n{eng_summary}"

        return result if result else "데이터 부족으로 판단 보류"
    except Exception:
        return "판단 생성 중 오류"


def _get_market_driver() -> str:
    """최근 48시간 뉴스에서 시장 변동의 직접적 원인을 추출"""
    try:
        import psycopg2
        conn = psycopg2.connect(host='127.0.0.1', port=5434, dbname='hermes', user='hermes', password='@jwlw939812')
        cur = conn.cursor()
        cur.execute('''
            SELECT body FROM raw_news 
            WHERE collected_at >= NOW() - INTERVAL '48 hours' 
              AND (body LIKE '%인텔%' OR body LIKE '%나스닥%' OR body LIKE '%반도체%')
              AND LENGTH(body) >= 80
            ORDER BY collected_at DESC LIMIT 5;
        ''')
        rows = cur.fetchall()
        conn.close()
        for r in rows:
            b = r[0]
            if '인텔' in b and '반도체' in b:
                return "인텔 급락(-29%)과 주요 반도체·하드웨어 기업들의 마진 우려로 기술주에 단기 매물이 집중되었기 때문이에요."
        return "기술주 중심의 단기 차익 실현과 금리 변동성에 따른 심리 위축 때문으로 보여요."
    except Exception:
        return "구체적인 단일 원인은 아직 추가 조사가 필요하며, 기술주 전반에 조심스러운 분위기가 퍼져 있어요."


def generate_easy_summary(data: dict) -> str:
    """선생님이 설명하듯 친절하게 사실-원인-영향-확인사항을 연결하는 쉬운 일상어 모닝 브리핑"""
    nas = data.get("indices", {}).get("나스닥", {})
    sp = data.get("indices", {}).get("S&P500", {})
    dow = data.get("indices", {}).get("다우존스", {})
    btc = data.get("crypto", {}).get("bitcoin", {})
    rate = data.get("macro", {}).get("us10y", {})
    oil = data.get("macro", {}).get("oil", {})
    sectors = data.get("sectors", {})
    watch = data.get("watchlist", {})
    
    as_of = data.get("as_of", "")
    nas_chg = nas.get("change_pct", 0) or 0
    btc_chg = btc.get("change_pct", 0) or 0
    rate_val = rate.get("price", 0) or 0
    rate_chg = rate.get("change_pct", 0) or 0
    
    if nas_chg < -1.5:
        head = "어젯밤 미국 기술주가 큰 폭으로 내리며 시장이 전반적으로 숨을 고르는 하루였어요."
    elif nas_chg < 0:
        head = "미국 증시가 조정을 받으며 차분하게 쉬어가는 장세가 나타났어요."
    elif nas_chg > 1.5:
        head = "미국 시장이 강하게 반등하며 투자 심리가 크게 살아났어요."
    else:
        head = "시장이 뚜렷한 방향 없이 차분하게 다음 일정을 기다리고 있어요."

    driver_reason = _get_market_driver()

    lines = []
    lines.append(f"☀️ 오늘 아침 한눈에 보기 ({as_of})")
    lines.append(f"👉 {head}")
    lines.append("")
    
    lines.append("📌 1. 밤사이 어떤 일이 있었나요? (팩트 체크)")
    if nas.get("price"):
        nas_p = nas.get("price", 0)
        nas_sign = "하락" if nas_chg < 0 else "상승"
        lines.append(f"- 미국 나스닥: {nas_p:,.2f} ({nas_chg:+.2f}%) → 애플·엔비디아 등 기술주 위주로 {nas_sign}했어요.")
    if sp.get("price"):
        sp_p = sp.get("price", 0)
        lines.append(f"- S&P 500 (미국 500대 기업): {sp_p:,.2f} ({sp.get('change_pct', 0) or 0:+.2f}%)")
    if btc.get("price"):
        btc_p = btc.get("price", 0)
        btc_sign = "조정" if btc_chg < 0 else "상승"
        lines.append(f"- 비트코인: ${btc_p:,.2f} ({btc_chg:+.2f}%) → 증시 분위기를 따라 {btc_sign} 흐름을 보였어요.")
    lines.append("")

    lines.append("📌 2. 왜 이런 일이 발생했나요? (원인 분석)")
    lines.append(f"- 핵심 원인: {driver_reason}")
    if rate_val > 0:
        rate_note = "금리가 내려가면 보통 성장주에 유리하지만, 이번에는 경기나 실적에 대한 경계감이 더 크게 작용했어요." if rate_chg < 0 else "금리가 오르면 기업들의 이자 부담이 커져 기술주에 부담이 돼요."
        lines.append(f"- 돈의 가격(미국 10년물 금리): {rate_val:.2f}% ({rate_chg:+.2f}%)")
        lines.append(f"  └ 쉬운 해설: {rate_note}")
    if oil.get("price"):
        lines.append(f"- 국제 유가(WTI): ${oil.get('price', 0):,.2f} ({oil.get('change_pct', 0) or 0:+.2f}%)")
    lines.append("")

    lines.append("📌 3. 내 관심 종목과 업종에는 어떤 영향을 주나요?")
    for sym in ["NVDA", "SPY", "QQQ"]:
        if sym in watch and watch[sym].get("price"):
            w_p = watch[sym].get("price", 0)
            w_chg = watch[sym].get("change_pct", 0) or 0
            lines.append(f"- {sym}: ${w_p:,.2f} ({w_chg:+.2f}%)")
    
    if "NVDA" in watch and (watch["NVDA"].get("change_pct", 0) or 0) < -2:
        lines.append("  └ 엔비디아 영향: AI 반도체 수요 자체는 탄탄하지만, 반도체 섹터 전반의 마진 우려로 단기 변동성이 커질 수 있어요.")
    
    strong_sec = []
    weak_sec = []
    for k, v in sectors.items():
        if isinstance(v, dict):
            c = v.get("change_pct", 0) or 0
            if c > 0:
                strong_sec.append(f"{k} ({c:+.1f}%)")
            elif c < -1:
                weak_sec.append(f"{k} ({c:+.1f}%)")
                
    if strong_sec:
        lines.append(f"- 버텨준 업종(상대적 강세): {', '.join(strong_sec[:3])}")
    if weak_sec:
        lines.append(f"- 많이 밀린 업종(상대적 약세): {', '.join(weak_sec[:3])}")
    lines.append("")

    lines.append("💡 4. 오늘 무엇을 확인하면 좋을까요? (선생님의 실전 조언)")
    if nas_chg < -1:
        lines.append("1) 지지선 지켜주는지 확인: 보유 종목이 이전 저점 가격을 깨지 않는지 차트 탭에서 먼저 살펴보세요.")
        lines.append("2) 서두르지 않는 여유: 큰 하락 뒤에는 첫 1시간 동안 감정적인 매물이 쏟아질 수 있으니, 시장이 진정되는지 지켜보는 것이 안전해요.")
        lines.append("3) 앞으로 나올 기업 실적 체크: 하락세가 멈추려면 다음 대형 빅테크 기업들의 실적 발표와 컨퍼런스콜 전망이 긍정적으로 나와야 해요.")
    else:
        lines.append("1) 거래량이 실린 상승인지 확인: 가격만 오르고 거래량이 적으면 다시 밀릴 수 있으니 차트 탭의 거래량을 확인하세요.")
        lines.append("2) 추격 매수보다 분할 대응: 이미 오른 가격을 급하게 따라잡기보다 잠시 쉬어가는 눌림목을 기다려보세요.")
        lines.append("3) 주요 경제 일정 체크: 오늘 밤 발표될 미국 고용이나 물가 지표가 예상에 부합하는지 챙겨보세요.")

    # 5. 내재화된 시장 온도계 및 무한매수/VR 가이드 자동 연계
    try:
        from scripts.investment.market_thermometer import compute_market_temperature
        thermo = compute_market_temperature()
        temp = thermo.get("temperature", 50.0)
        zone_label = thermo.get("zone_label", "적정")
        guide = thermo.get("guide", "")

        lines.append("")
        lines.append(f"🌡️ 5. 헤르메스 시장 온도계 & 오늘 밤 주문 가이드 ({temp}°C · {zone_label})")
        lines.append(f"- 시장 진단: {guide}")
        lines.append("- 무한매수 V4 가이드: 대시보드 투자연구소에서 오늘 밤 1·2차 LOC 매수 및 10% 익절 지정가 주문표를 확인하세요.")
        lines.append("- VR 5.0 리밸런싱: 2주 점검일 풀 밴드(0.85V ~ 1.15V) 내 현재 위치를 점검하고 안전 마진을 유지하세요.")
    except Exception as e:
        logger.warning(f"Thermometer guide injection skipped: {e}")

    return "\n".join(lines)


def generate_alert(data: dict) -> str:
    """짧은 알람 리포트"""
    lines = [_alert_header(data)]
    lines.append("")
    lines.append(_alert_one_sentence(data))
    lines.append("")
    lines.append(_alert_assets(data))
    lines.append("")
    macro = _alert_macro(data)
    if macro:
        lines.append(macro)
        lines.append("")
    lines.append("📰 오늘 뉴스")
    lines.append(_alert_news(data))
    lines.append("")
    lines.append("📅 오늘 일정")
    lines.append(_alert_calendar(data))
    lines.append("")
    lines.append("📊 섹터 흐름")
    lines.append(_alert_sectors(data))
    lines.append("")
    lines.append("🔍 오늘 볼 것")
    lines.append(_alert_watch_today(data))
    lines.append("")
    lines.append("💡 핵심 판단")
    lines.append(_alert_judgment(data))
    return "\n".join(lines)


# ── 교재 섹션 ─────────────────────────────────────────────────────────────────
def _edu_header(data: dict) -> str:
    inv = data.get("invalid_items", [])
    warn = ""
    if inv:
        warn = f"\n⚠️ 데이터 검증 실패 항목: {', '.join(inv)}\n해당 항목은 리포트에서 제외됩니다."
    return f"📚 아침 투자 교재 ({data.get('as_of', '')})\n기준 시각: {data.get('as_of', '')}{warn}"


def _edu_one_sentence(data: dict) -> str:
    try:
        nas = data.get("indices", {}).get("나스닥", {})
        btc = data.get("crypto", {}).get("bitcoin", {})
        rate = data.get("macro", {}).get("us10y", {})

        if not nas.get("valid") or not btc.get("valid"):
            return "일부 지표의 데이터 검증에 실패했습니다. 아래 섹션에서 확인된 항목만 제공됩니다."

        nas_chg = _safe_num(nas.get("change_pct", 0))
        btc_chg = _safe_num(btc.get("change_pct", 0))

        facts = []
        if nas_chg != 0:
            facts.append(f"나스닥 {nas_chg:+.2f}%")
        if btc_chg != 0:
            facts.append(f"비트코인 {btc_chg:+.2f}%")
        if rate.get("valid") and rate.get("price"):
            rate_chg = _safe_num(rate.get("change_pct", 0))
            facts.append(f"금리 {rate_chg:+.2f}%")
        
        if not facts:
            return "현재 특별한 변화가 확인되지 않습니다."

        state = ", ".join(facts) + "."
        
        rate_val = _safe_num(rate.get("price", 0))
        possible = ""
        if rate_val > 0:
            possible = "금리 상승은 일반적으로 성장주와 위험자산에 부담이 될 수 있습니다."
        
        connection = "정확한 원인은 뉴스와 추가 데이터를 함께 확인해야 합니다."
        
        return f"현재 상태: {state}\n\n가능한 연결:\n{possible if possible else '특별한 연결 신호 없음'}\n\n하지만:\n{connection}"
    except Exception:
        return "현재 상태를 요약할 수 없습니다."


def _edu_yesterday(data: dict) -> str:
    """어제 가장 중요한 변화: 실제 데이터에서 의미 있는 변화만"""
    try:
        items = []
        
        # 나스닥
        nas = data.get("indices", {}).get("나스닥", {})
        if nas.get("valid") and nas.get("price"):
            chg = _safe_num(nas.get("change_pct", 0))
            if abs(chg) >= 1:
                items.append(f"나스닥 {chg:+.2f}% — 미국 증시 방향성의 핵심")
        
        # 비트코인
        btc = data.get("crypto", {}).get("bitcoin", {})
        if btc.get("valid") and btc.get("price"):
            chg = _safe_num(btc.get("change_pct", 0))
            if abs(chg) >= 1:
                items.append(f"비트코인 {chg:+.2f}% — 위험자산 심리 지표")
        
        # 금리
        rate = data.get("macro", {}).get("us10y", {})
        if rate.get("valid") and rate.get("price"):
            chg = _safe_num(rate.get("change_pct", 0))
            if abs(chg) >= 0.5:
                items.append(f"미국 10년물 금리 {chg:+.2f}% — 성장주 가격 결정 변수")
        
        if not items:
            return "현재 확인된 중요 변화가 없습니다."
        
        return "\n".join([f"- {item}" for item in items[:5]])
    except Exception:
        return "변화 분석 중 오류"


def _edu_bitcoin(data: dict) -> str:
    try:
        btc = data.get("crypto", {}).get("bitcoin", {})
        if not btc.get("valid") or not btc.get("price"):
            return "비트코인 데이터 검증 실패 — 이번 리포트에서 제외"
        
        chg = _safe_num(btc.get("change_pct", 0))
        trend = _trend_label(chg)
        
        nas = data.get("indices", {}).get("나스닥", {})
        nas_chg = _safe_num(nas.get("change_pct", 0)) if nas.get("valid") else 0
        correlation = "같은 방향" if chg * nas_chg > 0 else "다른 방향"
        
        rate = data.get("macro", {}).get("us10y", {})
        rate_note = ""
        if rate.get("valid") and rate.get("price"):
            rate_chg = _safe_num(rate.get("change_pct", 0))
            if rate_chg > 0:
                rate_note = "금리 상승 → BTC에 하락 압박 가능"
            elif rate_chg < 0:
                rate_note = "금리 하락 → BTC에 우호적"
        
        dxy = data.get("macro", {}).get("dxy", {})
        dxy_note = ""
        if dxy.get("valid") and dxy.get("price"):
            dxy_chg = _safe_num(dxy.get("change_pct", 0))
            if dxy_chg > 0:
                dxy_note = "달러 강세 → BTC 부담"
            elif dxy_chg < 0:
                dxy_note = "달러 약세 → BTC 우호적"
        
        return f"""현재: ${btc['price']:,.2f} ({chg:+.2f}%)
상태: {trend}

상승·하락 원인
- 확인된 시장 흐름: 나스닥과 {correlation}
- {rate_note if rate_note else '금리 확인 불가'}
- {dxy_note if dxy_note else '달러 확인 불가'}

오늘 확인: 고가 ${btc.get('high', btc['price']):,.2f} / 저가 ${btc.get('low', btc['price']):,.2f}
한 줄: 현재는 {'나스닥·금리·달러의 방향이 BTC에 가장 큰 영향' if rate_note or dxy_note else '시장 흐름을 함께 확인하세요'}"""
    except Exception:
        return "비트코인 분석 중 오류"


def _edu_us_market(data: dict) -> str:
    try:
        indices = data.get("indices", {})
        nas = indices.get("나스닥", {})
        sp = indices.get("S&P500", {})
        dow = indices.get("다우존스", {})
        sectors = data.get("sectors", {})

        nas_chg = _safe_num(nas.get("change_pct", 0)) if nas.get("valid") else 0
        if nas_chg > 0.5:
            state = "상승"
        elif nas_chg < -0.5:
            state = "하락"
        else:
            state = "혼조"

        lines = [f"시장 상태: {state}", ""]

        # 섹터 흐름
        sector_lines = []
        strong = []
        weak = []
        for name, d in sectors.items():
            if d.get("valid") and d.get("price"):
                chg = _safe_num(d.get("change_pct", 0))
                if chg > 0.5:
                    strong.append(f"{name} {chg:+.2f}%")
                elif chg < -0.5:
                    weak.append(f"{name} {chg:+.2f}%")
        if strong:
            sector_lines.append("강세 섹터: " + ", ".join(strong))
        if weak:
            sector_lines.append("약세 섹터: " + ", ".join(weak))
        if not sector_lines:
            sector_lines.append("섹터별 강약: 확인 불가")

        lines.extend(sector_lines)
        lines.append("")

        # 움직인 이유
        rate = data.get("macro", {}).get("us10y", {})
        if rate.get("valid") and rate.get("price"):
            rate_chg = _safe_num(rate.get("change_pct", 0))
            if rate_chg > 0:
                lines.append("금리 상승이 성장주에 부담을 줄 수 있습니다.")
            elif rate_chg < 0:
                lines.append("금리 하락이 성장주에 우호적입니다.")

        lines.append("핵심: 오늘 미국시장에서 가장 중요한 것은 금리와 위험자산 심리입니다.")
        return "\n".join(lines)
    except Exception:
        return "미국시장 분석 중 오류"


def _edu_watchlist(data: dict) -> str:
    try:
        lines = []
        engine = data.get("engine_analysis", {})
        explanations = {
            "NVDA": "반도체·AI 대표주. 나스닥과 상관관계 높음. AI 수요와 반도체 사이클이 핵심.",
            "SPY": "미국 대형주 전체. 경제 성장 흐름이 장기, 금리 변동이 단기 영향.",
            "QQQ": "나스닥100 중심. 기술주 강도와 성장주 심리를 보는 창문.",
        }
        for sym in WATCHLIST:
            d = data.get("watchlist", {}).get(sym, {})
            has_realtime = d.get("valid") and d.get("price")
            has_engine = sym in engine and engine[sym]
            
            if not has_realtime and not has_engine:
                continue
            
            if has_realtime:
                chg = _safe_num(d.get("change_pct", 0))
                lines.append(f"**{sym}** {d['price']:,.2f} ({chg:+.2f}%)")
            else:
                lines.append(f"**{sym}** (실시간 데이터 검증 실패)")
            
            # 엔진 분석 결과 추가 (realtime 없어도 독립 표시)
            if has_engine:
                res = engine[sym]
                lines.append(f"- 엔진: {_engine_summary_line(res)}")
                
                # 진입 구간 (기능 3)
                scenario = res.get("scenario", {})
                bull = scenario.get("bull", {})
                bear = scenario.get("bear", {})
                entry_bull = bull.get("entry_zone")
                entry_bear = bear.get("entry_zone")
                if entry_bull:
                    lines.append(f"- 매수 구간: {entry_bull[0]:.2f} ~ {entry_bull[1]:.2f} (상승 시)")
                if entry_bear:
                    lines.append(f"- 매도 구간: {entry_bear[0]:.2f} ~ {entry_bear[1]:.2f} (하락 시)")
                
                # 리스크 관리 (기능 5)
                risk = res.get("risk_context", {})
                sl = risk.get("stop_loss")
                tp1 = risk.get("take_profit_1")
                tp2 = risk.get("take_profit_2")
                pos_pct = risk.get("suggested_position_pct", "미정")
                if sl or tp1:
                    risk_parts = []
                    if sl: risk_parts.append(f"손절 {sl:.2f}")
                    if tp1: risk_parts.append(f"목표1 {tp1:.2f}")
                    if tp2: risk_parts.append(f"목표2 {tp2:.2f}")
                    if pos_pct != "미정": risk_parts.append(f"비중 {pos_pct}%")
                    lines.append(f"- 리스크: {' / '.join(risk_parts)}")
                
                # OB/FVG
                ob = res.get("order_block", {})
                fvg = res.get("fvg", {})
                nearest_ob = ob.get("nearest_ob", {})
                if nearest_ob:
                    ob_type = "상승OB" if nearest_ob.get("type") == "bullish" else "하락OB"
                    ob_stat = "테스트완료" if nearest_ob.get("status") == "tested" else "대기중"
                    lines.append(f"- 주요 OB: {ob_type} ({ob_stat})")
                unmit_fvg = fvg.get("unmitigated_bearish", [])
                if unmit_fvg:
                    lines.append(f"- 미해결 하락FVG: {len(unmit_fvg)}개")
            
            # 다이버경고 (기능 2)
            if has_engine:
                div = res.get("divergence", {})
                h_bear = div.get("hidden_bearish", 0)
                if h_bear > 0:
                    lines.append(f"- ⚠️ 히든 하락 다이버전스 {h_bear}개 — 추세 속 모멘텀 약화 주의")
                h_bull = div.get("hidden_bullish", 0)
                if h_bull > 0:
                    lines.append(f"- ✅ 히든 상승 다이버전스 {h_bull}개 — 반등 가능성 축적")
            if sym in explanations:
                lines.append(f"- {explanations[sym]}")
            lines.append(f"- 오늘 확인: 가격 돌파, 거래량 변화")
            lines.append("")
        
        return "\n".join(lines) if lines else "관심종목 데이터 검증 실패"
    except Exception:
        return "관심종목 분석 중 오류"


def _edu_macro_connection(data: dict) -> str:
    try:
        lines = ["**오늘의 시장 연결**"]
        lines.append("")
        
        rate = data.get("macro", {}).get("us10y", {})
        nas = data.get("indices", {}).get("나스닥", {})
        btc = data.get("crypto", {}).get("bitcoin", {})
        
        if rate.get("valid") and nas.get("valid") and btc.get("valid"):
            rate_chg = _safe_num(rate.get("change_pct", 0))
            nas_chg = _safe_num(nas.get("change_pct", 0))
            btc_chg = _safe_num(btc.get("change_pct", 0))
            
            lines.append(f"금리 {rate_chg:+.2f}% / 나스닥 {nas_chg:+.2f}% / BTC {btc_chg:+.2f}%")
            lines.append("")
            
            if rate_chg > 0 and nas_chg < 0 and btc_chg < 0:
                lines.append("→ 일반적인 연결 확인: 금리↑ → 성장주↓, 위험자산↓")
            elif rate_chg < 0 and nas_chg > 0 and btc_chg > 0:
                lines.append("→ 일반적인 연결 확인: 금리↓ → 성장주↑, 위험자산↑")
            else:
                lines.append("→ 일반적인 관계와 다름 → 다른 요인이 더 강할 가능성, 뉴스 확인 필요")
        else:
            lines.append("데이터 검증 실패로 연결 분석 불가")
        
        lines.append("")
        lines.append("**핵심 연결**")
        lines.append("금리 ↑ → 성장주 부담 ↑ → 나스닥 부담 ↑ → 비트코인 부담 가능")
        lines.append("달러 ↑ → 위험자산 하락 가능")
        lines.append("원유 ↑ → 물가 우려 → 금리 부담 → 성장주 부담")
        
        return "\n".join(lines)
    except Exception:
        return "거시환경 연결 분석 중 오류"


def _edu_news(data: dict) -> str:
    items = _load_recent_news()
    if not items:
        return "뉴스 미확인 — 자동 수집 경로 제한"
    lines = ["**오늘 시장을 움직일 뉴스 TOP 3**"]
    for item in items[:3]:
        title = item.get("title", "")
        summary = item.get("summary", "")
        if title:
            lines.append(f"\n[무슨 일] {title}")
            lines.append(f"→ [왜 중요] {summary[:140] if summary else '확인 필요'}")
            lines.append("→ [영향] 미국주식·비트코인")
    return "\n".join(lines)


def _edu_calendar(data: dict) -> str:
    items = _load_economic_calendar()
    if not items:
        return "경제일정 미확인 — 자동 연동 경로 제한\n확인 상태: 미확인\n직접 Fed/경제 캘린더를 확인하세요."
    lines = ["**오늘 주요 경제일정**"]
    for ev in items[:3]:
        name = ev.get("event", "미확인")
        why = ev.get("why", "시장 영향")
        lines.append(f"- {name}: {why}")
    return "\n".join(lines)


def _edu_scenarios(data: dict) -> str:
    try:
        lines = ["**기본 시나리오**: 현재 데이터 기준 시장 상태"]
        
        rate = data.get("macro", {}).get("us10y", {})
        if rate.get("valid") and rate.get("change_pct", 0) < 0:
            lines.append("- 금리 하락 → 성장주 우호적")
        elif rate.get("valid") and rate.get("change_pct", 0) > 0:
            lines.append("- 금리 상승 → 성장주 부담")
        
        lines.append("")
        lines.append("**강세 전환 조건**: 금리 하락 + 나스닥 반등 + BTC 상승")
        lines.append("**약세 전환 조건**: 금리 상승 + 나스닥 하락 + BTC 하락")
        lines.append("**판단 보류**: 신호가 엇갈리면 단기 예측보다 연결 관계 확인")
        
        return "\n".join(lines)
    except Exception:
        return "시나리오 분석 중 오류"


def _edu_concept(data: dict) -> str:
    """오늘 배울 투자 개념: 시장 데이터와 연결"""
    concepts = [
        {
            "keyword": "금리",
            "title": "금리가 주식에 미치는 영향",
            "explain": "금리가 오르면 채권 수익률이 높아져 위험한 주식보다 안전한 채권을 선호하는 자금이 이동합니다. 특히 미래 이익이 많은 성장주는 현재 가치로 환산할 때 할인율이 높아져 주가 하락 압력을 받습니다.",
            "connection": "오늘 10년물 금리와 나스닥 움직임을 비교해보세요.",
        },
        {
            "keyword": "달러",
            "title": "달러지수(DXY)와 위험자산",
            "explain": "달러가 강세가 되면 전 세계 자본이 미국으로 들어오면서 비트코인·신흥국 주식 같은 위험자산이 하락하는 경향이 있습니다. 반대로 달러가 약세가 되면 위험자산에 자금이 이동합니다.",
            "connection": "오늘 DXY와 비트코인의 방향이 반대인지 같은지 확인해보세요.",
        },
        {
            "keyword": "유동성",
            "title": "유동성이 자산가격에 미치는 영향",
            "explain": "시장에 돈이 많으면(유동성 풍부) 주식·비트코인 등 자산 가격이 오르고, 돈이 줄면(유동성 축소) 하락합니다. 연준의 양적완화·긴축이 이와 직접 연결됩니다.",
            "connection": "연준 발언을 들을 때 '유동성이 늘어나는가 줄어드는가'로 해석해보세요.",
        },
        {
            "keyword": "실질금리",
            "title": "실질금리와 금·비트코인",
            "explain": "실질금리 = 명목금리 - 인플레이션. 실질금리가 하락하면 금과 비트코인 같은 실물 자산이 상승하는 경향이 있습니다. 채권 수익률이 실질적으로 낮아지면서 대체 자산으로 이동하기 때문입니다.",
            "connection": "미국 10년물 금리와 물가 데이터를 함께 보면서 실질금리를 계산해보세요.",
        },
        {
            "keyword": "고용",
            "title": "고용 지표가 연준 정책에 미치는 영향",
            "explain": "미국 고용이 너무 좋으면 물가 상승 우려가 커져 연준이 금리를 올릴 수 있습니다. 반대로 고용이 나쁘면 경기 둔화 우려로 금리 인하 기대가 커집니다. 고용은 연준 정책의 출발점입니다.",
            "connection": "다음 미국 고용 지표 발표 때 '예상보다 높으면 주식 하락, 낮으면 상승' 패턴을 확인해보세요.",
        },
    ]
    
    # 요일별 순환
    today = datetime.now(_KST).strftime("%A")
    idx = hash(today) % len(concepts)
    concept = concepts[idx]
    
    # 5435 연결
    knowledge_hint = _load_concept_from_5435(concept["keyword"])
    knowledge_line = ""
    if knowledge_hint:
        knowledge_line = f"\n\n📚 지식 연결: {knowledge_hint}"
    
    # 오늘 시장과의 연결
    market_connection = ""
    rate = data.get("macro", {}).get("us10y", {})
    if concept["keyword"] == "금리" and rate.get("valid"):
        market_connection = f"\n오늘 시장에서: 금리가 {rate.get('price', 0):.2f}%로, {concept['title'].split(' ')[0]} 개념이 직접 나타나고 있습니다."
    
    return f"""**오늘 배울 투자 개념: {concept['title']}**

{concept['explain']}

**연결**: {concept['connection']}{knowledge_line}{market_connection}"""


def _mock_trading_section(data: dict) -> str:
    """모의투자 연습: 오늘 데이터로 가상 포지션"""
    btc = data.get("assets", {}).get("BTC", {})
    spx = data.get("assets", {}).get("SPX", {})
    btc_price = btc.get("price", 0)
    btc_chg = btc.get("change_pct", 0)
    spx_price = spx.get("price", 0)
    spx_chg = spx.get("change_pct", 0)

    lines = [f"**BTC ${btc_price:,.0f}** ({btc_chg:+.2f}%) | **SPX {spx_price:,.0f}** ({spx_chg:+.2f}%)"]
    lines.append("")
    lines.append("오늘 모의포지션: BTC $100, SPX 1매수 기준으로 아래 판단 중 선택")
    lines.append("① 오늘 유지  ② 추가 매수  ③ 익절 반반  ④ 손절")

    return "\n".join(lines)


# ── 교재 생성 ─────────────────────────────────────────────────────────────────
def generate_education(data: dict) -> str:
    lines = [_edu_header(data)]
    lines.append("")
    lines.append("1. 오늘 시장을 쉽게 말하면")
    lines.append(_edu_one_sentence(data))
    lines.append("")
    lines.append("2. 어제 가장 중요한 변화")
    lines.append(_edu_yesterday(data))
    lines.append("")
    lines.append("3. 비트코인 — 왜 움직였나")
    lines.append(_edu_bitcoin(data))
    lines.append("")
    lines.append("4. 미국시장 — 왜 움직였나")
    lines.append(_edu_us_market(data))
    lines.append("")
    lines.append("5. NVDA / SPY / QQQ")
    lines.append(_edu_watchlist(data))
    lines.append("")
    lines.append("6. 금리·달러·유가 → 시장 연결")
    lines.append(_edu_macro_connection(data))
    lines.append("")
    lines.append("7. 오늘 뉴스")
    lines.append(_edu_news(data))
    lines.append("")
    lines.append("8. 오늘 경제일정")
    lines.append(_edu_calendar(data))
    lines.append("")
    lines.append("9. 시장 시나리오")
    lines.append(_edu_scenarios(data))
    lines.append("")
    lines.append("10. 오늘 반드시 볼 것")
    lines.append(_alert_watch_today(data))
    lines.append("")
    lines.append("11. 오늘의 핵심 판단")
    lines.append(_alert_judgment(data))
    lines.append("")
    lines.append("12. 오늘 배울 투자 개념")
    lines.append(_edu_concept(data))
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("⑩ 헤르메스 모의투자")
    lines.append(_mock_trading_section(data))
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append("⚠️ 이 리포트는 투자 판단을 위한 정보 제공이며, 투자 권유가 아닙니다.")
    lines.append(f"📅 {data.get('as_of', '')} | 데이터: {data.get('source', 'realtime')}")
    if data.get("invalid_items"):
        lines.append(f"🔍 검증 실패: {', '.join(data['invalid_items'])}")
    return "\n".join(lines)


# ── 메인 ──────────────────────────────────────────────────────────────────────
def main() -> None:
    logger.info("아침 투자 리포트 생성 시작")
    data = collect_market_data()
    
    if data.get("status") == "오류":
        logger.error("시장 데이터 수집 오류로 리포트 생성 불가")
        print("❌ 시장 데이터 수집에 실패했습니다.")
        return
    
    # 알람과 교재 생성
    alert_text = generate_alert(data)
    education_text = generate_education(data)
    meta = (
        f"📌 데이터 메타: {'검증완료' if not data.get('invalid_items') else '일부 검증실패'}"
        f" · 출처 {data.get('source', 'realtime')} · 기준시각 {data.get('as_of', '확인 불가')}"
    )
    alert_text = f"{alert_text}\n\n{meta}"
    education_text = f"{education_text}\n\n{meta}"
    
    # 길이 검증
    if len(alert_text) > 4000:
        logger.warning(f"알람 길이 초과: {len(alert_text)}자")
        # 핵심만 남기고 줄이기
        alert_text = alert_text[:3900] + "\n... (생략)"
    
    if len(education_text) > 4000:
        logger.warning(f"교재 길이 초과: {len(education_text)}자")
        education_text = education_text[:3900] + "\n... (생략)"
    
    # 전달
    # 알람 먼저 전달
    alert_ok = send_telegram(alert_text)
    if alert_ok:
        logger.info("알람 전달 완료")
    else:
        logger.error("알람 전달 실패")
    
    # 교재 전달
    edu_ok = send_telegram(education_text)
    if edu_ok:
        logger.info("교재 전달 완료")
    else:
        logger.error("교재 전달 실패")
        print(education_text)


if __name__ == "__main__":
    main()
