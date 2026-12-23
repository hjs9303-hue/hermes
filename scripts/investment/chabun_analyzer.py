"""
chabun_analyzer.py — 차분남(차트분석하는남자) 매매법 독립 분석 모듈
============================================================
독립 모듈로 동작하며, 외부에서 import해서 사용하거나
CLI로 직접 실행하여 분석 결과를 JSON으로 출력합니다.

[사용 예시]
  # Python에서 import
  from chabun_analyzer import ChabunVerdictEngine
  result = engine.get_verdict(df, indicators, supports, resistances)

  # CLI에서 직접 실행
  python chabun_analyzer.py --ticker BTC --timeframe 1h

[데이터 마이닝 근거]
  - 3개 채널 35,515건 메시지 마이닝
  - 핵심 패턴: 리테스트 확인, 이평 이탈 시 전량손절, 관망도 매매
  - All Closed 313건 분석: 청산 1위 사유는 저항/매물대(59회)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Dict, Any, Optional, List

import pandas as pd
import numpy as np

logger = logging.getLogger("chabun_analyzer")

# ──────────────────────────────────────────────
# 1. 차분남식 추세 및 이평선 정렬 분석
# ──────────────────────────────────────────────
class ChabunTrendAnalyzer:
    """차분남식 추세 및 이평선 정렬 분석"""

    def analyze(self, df: pd.DataFrame) -> Dict[str, Any]:
        ema20 = df["close"].ewm(span=20, adjust=False).mean()
        ema50 = df["close"].ewm(span=50, adjust=False).mean()
        ema200 = df["close"].ewm(span=200, adjust=False).mean()

        current_price = float(df["close"].iloc[-1])
        last_ema20 = float(ema20.iloc[-1])
        last_ema50 = float(ema50.iloc[-1])
        last_ema200 = float(ema200.iloc[-1])

        is_bullish_alignment = last_ema20 > last_ema50 > last_ema200
        is_bearish_alignment = last_ema20 < last_ema50 < last_ema200

        return {
            "trend": "상승" if is_bullish_alignment else ("하락" if is_bearish_alignment else "혼조"),
            "alignment": "정배열" if is_bullish_alignment else ("역배열" if is_bearish_alignment else "수렴"),
            "pos_ema20": "위" if current_price > last_ema20 else "아래",
            "pos_ema200": "위" if current_price > last_ema200 else "아래",
            "ema_values": {"ema20": round(last_ema20, 2), "ema50": round(last_ema50, 2), "ema200": round(last_ema200, 2)},
        }


# ──────────────────────────────────────────────
# 2. 리테스트, 다이버전스, 볼밴 패턴 감지
# ──────────────────────────────────────────────
class ChabunPatternScanner:
    """리테스트, 다이버전스, 볼밴 패턴 감지"""

    def analyze(self, df: pd.DataFrame, indicators: Dict[str, Any]) -> Dict[str, Any]:
        current_price = float(df["close"].iloc[-1])

        # 리테스트 감지 (최근 20봉 최고점 근처 재터치)
        recent_high = float(df["high"].iloc[-20:-1].max())
        is_retesting_high = (current_price >= recent_high * 0.99) and (current_price <= recent_high * 1.01)

        # 볼린저 밴드 하단 터치
        bb_lower = indicators.get("bb_lower")
        is_bb_bottom = current_price <= (bb_lower * 1.01) if bb_lower else False

        # RSI 다이버전스
        rsi_series = indicators.get("rsi_series", pd.Series(dtype=float))
        is_bull_div = False
        if len(rsi_series) > 10:
            price_lows = df["low"].iloc[-10:]
            rsi_lows = rsi_series.iloc[-10:]
            if price_lows.iloc[-1] < price_lows.iloc[0] and rsi_lows.iloc[-1] > rsi_lows.iloc[0]:
                is_bull_div = True

        pattern_text = "리테스트/저점 확인" if (is_retesting_high or is_bb_bottom) else "특이사항 없음"

        return {
            "retesting": is_retesting_high,
            "bb_bottom": is_bb_bottom,
            "bull_div": is_bull_div,
            "pattern_verdict": pattern_text,
        }


# ──────────────────────────────────────────────
# 3. 차분남식 손절/익절/비중 계산
# ──────────────────────────────────────────────
class ChabunRiskManager:
    """차분남식 손절/익절/비중 계산"""

    def calculate(
        self,
        current_price: float,
        trend: str,
        supports: List[float],
        resistances: List[float],
    ) -> Dict[str, Any]:
        stop_loss = supports[0] * 0.99 if supports else round(current_price * 0.97, 2)
        target1 = resistances[0] if resistances else round(current_price * 1.05, 2)
        target2 = resistances[1] if len(resistances) > 1 else round(target1 * 1.05, 2)

        if trend == "상승":
            weight = "공격적 분할진입 (전체 50-70%)"
        elif trend == "하락":
            weight = "보수적 관망 또는 짧은 숏 (전체 20-30%)"
        else:
            weight = "중립 분할진입 (전체 30-40%)"

        risk = max(current_price - stop_loss, current_price * 0.01)
        reward = max(target1 - current_price, current_price * 0.01)
        rr = round(reward / risk, 2) if risk > 0 else 0

        return {
            "stop_loss": round(stop_loss, 2),
            "target1": round(target1, 2),
            "target2": round(target2, 2),
            "recommended_weight": weight,
            "risk_reward": rr,
        }


# ──────────────────────────────────────────────
# 4. 최종 결론 도출 (차분남 매매 원칙 적용)
# ──────────────────────────────────────────────
class ChabunVerdictEngine:
    """최종 결론 도출 — 차분남 매매 원칙을 적용하여 verdict 생성"""

    def __init__(self):
        self.trend_analyzer = ChabunTrendAnalyzer()
        self.pattern_scanner = ChabunPatternScanner()
        self.risk_manager = ChabunRiskManager()

    def get_verdict(self, df: pd.DataFrame, indicators: Dict[str, Any], supports: List[float], resistances: List[float]) -> Dict[str, Any]:
        trend_res = self.trend_analyzer.analyze(df)
        pattern_res = self.pattern_scanner.analyze(df, indicators)
        risk_res = self.risk_manager.calculate(float(df["close"].iloc[-1]), trend_res["trend"], supports, resistances)

        current_price = float(df["close"].iloc[-1])

        # 차분남식 최종 판정 로직
        if (trend_res["trend"] == "상승" or trend_res["alignment"] == "정배열") and \
           (pattern_res["retesting"] or pattern_res["bb_bottom"] or pattern_res["bull_div"]):
            verdict = "롱 분할진입 (Long Split Entry)"
            action = "저점 리테스트 및 지지 확인 완료. 설정된 구간에서 천천히 비중 확대 추천."
        elif trend_res["trend"] == "하락" and not pattern_res["bull_div"]:
            verdict = "숏 포지션 고려 (Short Entry)"
            action = "하락 추세 지속 중. 저항선 반발 확인 후 짧게 진입 추천."
        elif pattern_res["retesting"] and trend_res["pos_ema20"] == "아래":
            verdict = "전량 익절 (All Closed)"
            action = "상단 리테스트 실패 및 이평선 이탈. 수익 보존을 위해 전량 종료 권장."
        else:
            verdict = "관망 (Wait & See)"
            action = "명확한 리테스트 신호나 추세 전환 전까지 포지션 유지 또는 대기."

        return {
            "verdict": verdict,
            "action": action,
            "trend": trend_res,
            "pattern": pattern_res,
            "risk": risk_res,
            "current_price": current_price,
        }


# ──────────────────────────────────────────────
# 5. 외부 진입점 — 모듈로 import하거나 CLI로 실행
# ──────────────────────────────────────────────
def run_chabun_analysis(
    df: pd.DataFrame,
    indicators: Dict[str, Any],
    supports: List[float],
    resistances: List[float],
) -> Dict[str, Any]:
    """외부 진입점: 차분남 분석 실행. 모듈 import 시 사용."""
    engine = ChabunVerdictEngine()
    result = engine.get_verdict(df, indicators, supports, resistances)
    return result


def format_chabun_briefing(result: Dict[str, Any], ticker: str = "", name: str = "") -> str:
    """분석 결과를 차분남식 텍스트 브리핑으로 변환"""
    lines = [
        f"📊 [차분남 관점 분석] {name} ({ticker})",
        f"• 현재가: {result['current_price']:,.0f}",
        f"",
        f"🔍 [차분남 판단 근거]",
        f"• 추세: {result['trend']['trend']} ({result['trend']['alignment']})",
        f"• EMA20: {result['trend']['pos_ema20']} | EMA200: {result['trend']['pos_ema200']}",
        f"• 패턴: {result['pattern']['pattern_verdict']}",
        f"  └ 리테스트: {'✅' if result['pattern']['retesting'] else '❌'} | 볼밴 하단: {'✅' if result['pattern']['bb_bottom'] else '❌'} | 다이버전스: {'✅' if result['pattern']['bull_div'] else '❌'}",
        f"",
        f"🎯 [차분남 결론]",
        f"▶ {result['verdict']}",
        f"  └ {result['action']}",
        f"",
        f"🛑 [리스크 관리]",
        f"• 손절가: {result['risk']['stop_loss']:,.0f} ({(result['current_price'] - result['risk']['stop_loss']) / result['current_price'] * 100:.1f}%)",
        f"• 목표가1: {result['risk']['target1']:,.0f} | 목표가2: {result['risk']['target2']:,.0f}",
        f"• 손익비: 1:{result['risk']['risk_reward']}",
        f"• 비중: {result['risk']['recommended_weight']}",
        f"",
        f"📐 [차분남 원칙]",
        f"• 추세 확인 후 진입, 이평선 이탈 시 무조건 손절",
    ]
    return "\n".join(lines)


def build_chabun_keyboard(ticker: str) -> dict:
    """차분남 관점 인라인 버튼 생성. 본체에 경로로 호출됨."""
    from hermes_message_blocks import buttons, to_telegram_markup
    chabun_buttons = buttons([
        {"label": "📊 차분남 관점 분석", "value": f"chabun:{ticker}"},
        {"label": "📉 차분남 스타일 차트", "value": f"chabun_chart:{ticker}"},
    ])
    return to_telegram_markup([chabun_buttons])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="차분남 매매법 분석 모듈")
    parser.add_argument("--ticker", default="BTC", help="티커")
    parser.add_argument("--timeframe", default="1h", help="타임프레임")
    parser.add_argument("--df-path", default=None, help="OHLCV CSV 경로 (생략 시 데모 데이터)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

    if args.df_path:
        df = pd.read_csv(args.df_path, parse_dates=["datetime"])
    else:
        # 데모 데이터 생성
        dates = pd.date_range(end=pd.Timestamp.now(), periods=100, freq="1h")
        np.random.seed(42)
        prices = 100000 + np.cumsum(np.random.randn(100) * 500)
        df = pd.DataFrame({"datetime": dates, "close": prices, "high": prices + 200, "low": prices - 200, "volume": np.random.randint(100, 1000, 100)})

    indicators = {"bb_lower": float(df["close"].iloc[-1]) * 0.98}
    supports = [float(df["low"].iloc[-10:].min())]
    resistances = [float(df["high"].iloc[-10:].max())]

    result = run_chabun_analysis(df, indicators, supports, resistances)
    print(format_chabun_briefing(result, ticker=args.ticker))
