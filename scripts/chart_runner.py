#!/usr/bin/env python3
"""
chart_runner.py
종목 심볼(NVDA, AAPL, 005930 등)을 받아 차트 이미지를 생성하고 
결과 메타데이터 및 이미지 경로를 반환한다.
"""
import sys
import os
import re
import json
import argparse
from pathlib import Path
import pandas as pd

HERMES_HOME = Path("/home/fred9303/.hermes")
sys.path.insert(0, str(HERMES_HOME / "scripts"))

from chart_engine_v3 import fetch_data, candle_ma_volume, add_ma, add_rsi, add_bollinger, find_support_resistance, find_rsi_divergences, TICKER_TO_KOREAN
from scripts.investment.stock_technical_report_engine import get_ticker_name

# Common Korean names and commodities mapping
KOREAN_ALIASES = {
    # 원자재 / 금속
    "금": "GC=F",
    "골드": "GC=F",
    "GOLD": "GC=F",
    "은": "SI=F",
    "실버": "SI=F",
    "SILVER": "SI=F",
    "원유": "CL=F",
    "오일": "CL=F",
    "구리": "HG=F",
    "천연가스": "NG=F",
    # 가상자산
    "비트코인": "BTC-USD",
    "비트": "BTC-USD",
    "BTC": "BTC-USD",
    "이더리움": "ETH-USD",
    "이더": "ETH-USD",
    "ETH": "ETH-USD",
    "솔라나": "SOL-USD",
    "SOL": "SOL-USD",
    "리플": "XRP-USD",
    "XRP": "XRP-USD",
    "도지코인": "DOGE-USD",
    "도지": "DOGE-USD",
    "DOGE": "DOGE-USD",
    "에이다": "ADA-USD",
    "에이바": "AVAX-USD",
    "체인링크": "LINK-USD",
    # 국내 주식
    "삼성전자": "005930.KS",
    "삼전": "005930.KS",
    "LG에너지솔루션": "373220.KS",
    "엔솔": "373220.KS",
    "현대차": "005380.KS",
    "기아": "000270.KS",
    "카카오": "035720.KS",
    "네이버": "035420.KS",
    "NAVER": "035420.KS",
    "POSCO홀딩스": "005490.KS",
    "포스코": "005490.KS",
    "셀트리온": "068270.KS",
    "에코프로비엠": "247540.KQ",
    "에코프로": "086520.KQ",
    "한미반도체": "042700.KS",
    "알테오젠": "196170.KQ",
    "삼천당제약": "000250.KQ",
    "리가켐바이오": "141080.KQ",
    # 사용자 특별 지정 및 주요 해외 주식
    "앱셀레라": "ABCL",
    "앱셀": "ABCL",
    "ABCELLERA": "ABCL",
    "ABCL": "ABCL",
    "코인베이스": "COIN",
    "코베": "COIN",
    "COINBASE": "COIN",
    "COIN": "COIN",
    "마이크로스트래티지": "MSTR",
    "마이크로스트레티지": "MSTR",
    "스트래티지": "MSTR",
    "스트레티지": "MSTR",
    "마스": "MSTR",
    "MICROSTRATEGY": "MSTR",
    "MSTR": "MSTR",
    "엔비디아": "NVDA",
    "엔비": "NVDA",
    "NVDA": "NVDA",
    "애플": "AAPL",
    "AAPL": "AAPL",
    "테슬라": "TSLA",
    "TSLA": "TSLA",
    "마이크로소프트": "MSFT",
    "마소": "MSFT",
    "MSFT": "MSFT",
    "구글": "GOOGL",
    "알파벳": "GOOGL",
    "GOOGL": "GOOGL",
    "아마존": "AMZN",
    "AMZN": "AMZN",
    "메타": "META",
    "페이스북": "META",
    "META": "META",
    "팔란티어": "PLTR",
    "PLTR": "PLTR",
    "아이온큐": "IONQ",
    "IONQ": "IONQ",
    "AMD": "AMD",
    "퀄컴": "QCOM",
    "QCOM": "QCOM",
    "브로드컴": "AVGO",
    "AVGO": "AVGO",
    "TSMC": "TSM",
    "TSM": "TSM",
    "슈퍼마이크로컴퓨터": "SMCI",
    "슈마컴": "SMCI",
    "SMCI": "SMCI",
    "로블록스": "RBLX",
    "RBLX": "RBLX",
    "유니티": "U",
    "소파이": "SOFI",
    "SOFI": "SOFI",
    "노보노디스크": "NVO",
    "일라이릴리": "LLY",
    "LLY": "LLY",
    # 주요 지수 & ETF
    "나스닥": "^IXIC",
    "S&P500": "^GSPC",
    "코스피": "^KS11",
    "코스닥": "^KQ11",
    "다우": "^DJI",
    "SOXX": "SOXX",
    "필라델피아반도체": "SOXX",
    "QQQ": "QQQ",
    "SPY": "SPY",
    "TQQQ": "TQQQ",
    "SOXL": "SOXL",
    "TLT": "TLT",
    "SCHD": "SCHD",
}


# 마스터 딕셔너리 자동 병합 (20,000+ 티커/자연어 앨리어스 확장)
_MASTER_MAP_PATH = Path("/home/fred9303/.hermes/data/master_ticker_map.json")
if _MASTER_MAP_PATH.exists():
    try:
        with open(_MASTER_MAP_PATH, "r", encoding="utf-8") as _f:
            _master_data = json.load(_f)
            _a2t = _master_data.get("alias_to_ticker", {})
            KOREAN_ALIASES.update(_a2t)
            # ticker_to_korean 기반 숫자 티커 자동 매핑 (6자리 코드→티커)
            _t2k = _master_data.get("ticker_to_korean", {})
            for _tk, _name in _t2k.items():
                if _tk.endswith((".KS", ".KQ")) and _tk[:6].isdigit():
                    _base = _tk[:6]
                    if _base not in KOREAN_ALIASES and _name not in KOREAN_ALIASES:
                        KOREAN_ALIASES[_base] = _tk
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def resolve_ticker(query: str) -> str:
    cleaned = query.strip()
    if cleaned in KOREAN_ALIASES:
        return KOREAN_ALIASES[cleaned]
    upper = cleaned.upper()
    if upper in KOREAN_ALIASES:
        return KOREAN_ALIASES[upper]
    
    # 특수문자 및 공백 제거 매칭
    no_space = re.sub(r'[\s\-_.,()]+', '', cleaned)
    if no_space in KOREAN_ALIASES:
        return KOREAN_ALIASES[no_space]
    no_space_upper = no_space.upper()
    if no_space_upper in KOREAN_ALIASES:
        return KOREAN_ALIASES[no_space_upper]

    if upper.isdigit() and len(upper) == 6:
        return f"{upper}.KS"

    # 사전에 없는 미등록 영문 기업명 검색 폴백 (Yahoo Search)
    if re.match(r'^[A-Za-z0-9\s]+$', cleaned):
        try:
            import urllib.request, urllib.parse
            q_enc = urllib.parse.quote(cleaned)
            url = f"https://query2.finance.yahoo.com/v1/finance/search?q={q_enc}&quotesCount=3&newsCount=0"
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=3) as resp:
                data = json.loads(resp.read().decode())
                quotes = data.get("quotes", [])
                for q in quotes:
                    sym = q.get("symbol")
                    if sym and not sym.endswith("$") and not sym.startswith("^"):
                        return sym
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

    return upper


def generate_stock_chart(ticker: str, period: str = "6mo", outdir: str = "/tmp", ma: str = None, dark: bool = False) -> dict:
    if not ticker:
        return {"error": "티커 또는 한글 종목명/원자재명을 입력하세요 (예: 삼성전자, 금, 은, BTC, NVDA)"}

    norm_ticker = resolve_ticker(ticker)
    mas = None
    if ma:
        try:
            mas = [int(x.strip()) for x in ma.split(",")]
        except ValueError:
            pass

    try:
        out_path = candle_ma_volume(norm_ticker, period=period, outdir=outdir, mas=mas, dark_mode=dark)
        
        # 2년치 데이터로 정확한 이평/지표 산출
        fetch_period = "2y" if period in ["1mo", "3mo", "6mo", "1y"] else period
        raw_df = fetch_data(norm_ticker, period=fetch_period)
        raw_df = add_ma(raw_df, mas=mas or [5, 20, 40, 200])
        raw_df = add_bollinger(raw_df, period=20, std=2)
        raw_df = add_rsi(raw_df, period=14)

        period_days_map = {"1mo": 25, "3mo": 65, "6mo": 130, "1y": 252, "2y": 504}
        visible_days = period_days_map.get(period, 130)
        df = raw_df.iloc[-visible_days:].copy() if len(raw_df) > visible_days else raw_df.copy()

        last_close = float(df['Close'].iloc[-1])
        first_close = float(df['Close'].iloc[0])
        pct_change = ((last_close - first_close) / first_close) * 100

        # 보조지표 최근값 추출
        rsi_val = float(df['RSI'].iloc[-1]) if 'RSI' in df.columns and not pd.isna(df['RSI'].iloc[-1]) else None
        bb_up = float(df['BB_UPPER'].iloc[-1]) if 'BB_UPPER' in df.columns else None
        bb_mid = float(df['BB_MID'].iloc[-1]) if 'BB_MID' in df.columns else None
        bb_low = float(df['BB_LOWER'].iloc[-1]) if 'BB_LOWER' in df.columns else None

        # 이평선 배열 상태 (MA5, MA20, MA40, MA200)
        ma5 = float(df['MA5'].iloc[-1]) if 'MA5' in df.columns else None
        ma20 = float(df['MA20'].iloc[-1]) if 'MA20' in df.columns else None
        ma40 = float(df['MA40'].iloc[-1]) if 'MA40' in df.columns else None
        ma200 = float(df['MA200'].iloc[-1]) if 'MA200' in df.columns and not pd.isna(df['MA200'].iloc[-1]) else None

        supports, resistances = find_support_resistance(df)
        bullish_divs, bearish_divs = find_rsi_divergences(df)

        period_kr_map = {"1mo": "1개월", "3mo": "3개월", "6mo": "6개월", "1y": "1년", "2y": "2년"}
        period_kr = period_kr_map.get(period, period)

        return {
            "status": "success",
            "ticker": norm_ticker,
            "name": get_ticker_name(norm_ticker),
            "image_path": str(out_path),
            "last_price": round(last_close, 2),
            "period": period,
            "period_kr": period_kr,
            "period_change_pct": round(pct_change, 2),
            "candles_count": len(df),
            "indicators": {
                "rsi": round(rsi_val, 1) if rsi_val else None,
                "bb_upper": round(bb_up, 2) if bb_up else None,
                "bb_mid": round(bb_mid, 2) if bb_mid else None,
                "bb_lower": round(bb_low, 2) if bb_low else None,
                "ma5": round(ma5, 2) if ma5 else None,
                "ma20": round(ma20, 2) if ma20 else None,
                "ma40": round(ma40, 2) if ma40 else None,
                "ma200": round(ma200, 2) if ma200 else None,
                "supports": [round(p, 2) for _, p in supports],
                "resistances": [round(p, 2) for _, p in resistances],
                "bullish_divergence_count": len(bullish_divs),
                "bearish_divergence_count": len(bearish_divs),
            }
        }
    except Exception as e:
        return {
            "status": "error",
            "ticker": norm_ticker,
            "error": str(e)
        }

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("ticker", nargs="?", default="NVDA")
    parser.add_argument("--ma", default=None, help="이동평균선 기간, 쉼표 구분 (예: 5,20,40,200)")
    parser.add_argument("--period", default="6mo")
    parser.add_argument("--dark", action="store_true", help="다크 모드 차트 생성")
    args = parser.parse_args()

    res = generate_stock_chart(args.ticker, period=args.period, ma=args.ma, dark=args.dark)
    print(json.dumps(res, ensure_ascii=False, indent=2))