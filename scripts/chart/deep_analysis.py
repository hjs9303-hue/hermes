#!/usr/bin/env python3
"""
chart/deep_analysis.py — 차트 2차 심층 분석 헬퍼
- get_deep_analysis: 지표 정리 + 패턴 해석 텍스트
- get_teaching_material: 종목 교재 구조 (특성/패턴/리스크/전략)
- get_expanded_analysis: 추가 타임프레임/교차검증 확장 분석
"""
import sys, json, logging
from pathlib import Path

logger = logging.getLogger("chart_deep_analysis")

HERMES_ROOT = Path("/home/fred9303/.hermes")
CHARTS_DIR = HERMES_ROOT / "charts"
sys.path.insert(0, str(HERMES_ROOT / "scripts"))

from chart_runner import generate_stock_chart, resolve_ticker, KOREAN_ALIASES

TIMEFRAMES = ["1mo", "3mo", "6mo", "1y", "2y"]


def _indicator_line(label, value, threshold=None, above="상회", below="하회"):
    if value is None:
        return f"- {label}: 데이터 없음"
    if threshold is None:
        return f"- {label}: {value}"
    direction = above if value > threshold else below
    return f"- {label}: {value} ({direction} {threshold})"


def get_deep_analysis(ticker: str) -> str:
    """종목의 핵심 지표를 정리하여 심층 분석 텍스트를 반환한다."""
    try:
        data = generate_stock_chart(ticker, outdir=str(CHARTS_DIR))
        if data.get("status") != "success":
            return f"⚠️ 심층 분석 생성 실패: {data.get('error', '알 수 없음')}"

        ind = data.get("indicators", {})
        lines = [
            f"📊 [{data.get('name', ticker)} ({ticker})] 심층 분석",
            "",
            f"- 현재가: {data.get('last_price', '?')} ({data.get('period_change_pct', 0):+.2f}%)",
            f"- 기간: {data.get('period_kr', data.get('period', '?'))} ({data.get('candles_count', 0)}봉)",
            "",
            "【지표】",
            _indicator_line("RSI(14)", ind.get("rsi"), 70, "과매수", "과매도"),
            _indicator_line("볼린저 상한", ind.get("bb_upper")),
            _indicator_line("볼린저 중轨", ind.get("bb_mid")),
            _indicator_line("볼린저 하한", ind.get("bb_lower")),
            _indicator_line("MA5", ind.get("ma5")),
            _indicator_line("MA20", ind.get("ma20")),
            _indicator_line("MA40", ind.get("ma40")),
            _indicator_line("MA200", ind.get("ma200")),
            "",
            "【지지/저항】",
        ]
        if ind.get("supports"):
            lines.append(f"- 지지선: {', '.join(str(s) for s in ind['supports'][:3])}")
        else:
            lines.append("- 지지선: 데이터 없음")
        if ind.get("resistances"):
            lines.append(f"- 저항선: {', '.join(str(r) for r in ind['resistances'][:3])}")
        else:
            lines.append("- 저항선: 데이터 없음")

        lines += [
            "",
            "【발산】",
            f"- 강세 발산: {ind.get('bullish_divergence_count', 0)}건",
            f"- 약세 발산: {ind.get('bearish_divergence_count', 0)}건",
        ]

        # 간단 판단
        rsi = ind.get("rsi")
        ma20 = ind.get("ma20")
        price = data.get("last_price")
        judgment = []
        if rsi is not None:
            if rsi > 70: judgment.append("RSI 과매수 구간")
            elif rsi < 30: judgment.append("RSI 과매도 구간")
            else: judgment.append("RSI 정상 구간")
        if price and ma20:
            if price > ma20: judgment.append("가격이 MA20 위 (단기 강세)")
            else: judgment.append("가격이 MA20 아래 (단기 약세)")
        if judgment:
            lines += ["", "【간단 판단】"] + [f"- {j}" for j in judgment]

        return "\n".join(lines)
    except Exception as e:
        logger.warning("deep_analysis failed for %s: %s", ticker, e)
        return f"⚠️ 심층 분석 오류: {e}"


def get_teaching_material(ticker: str) -> str:
    """종목 특성, 패턴, 리스크, 전략을 정리한 교재 형태의 텍스트를 반환한다."""
    try:
        resolved = resolve_ticker(ticker)
        name = KOREAN_ALIASES.get(resolved, resolved)

        # multi 타임프레임 수집
        frames = {}
        for tf in TIMEFRAMES:
            try:
                d = generate_stock_chart(ticker, period=tf, outdir=str(CHARTS_DIR))
                if d.get("status") == "success":
                    frames[tf] = d
            except Exception:
                pass

        lines = [
            f"📚 [{name} ({resolved})] 종목 교재",
            "",
            "【특성】",
            f"- 분석 타임프레임: {len(frames)}개 수집 ({', '.join(frames.keys())})",
            f"- 티커: {resolved}",
            "",
            "【패턴】",
        ]

        if frames:
            # 가장 긴 기간 기준 추세
            longest = frames[max(frames, key=lambda x: len(x))]
            ind = longest.get("indicators", {})
            ma200 = ind.get("ma200")
            price = longest.get("last_price")
            if price and ma200:
                if price > ma200: lines.append("- 장기 추세: 상승 (가격 > MA200)")
                else: lines.append("- 장기 추세: 하락 (가격 < MA200)")
            else:
                lines.append("- 장기 추세: 판단 불가")

            rsi = ind.get("rsi")
            if rsi:
                if rsi > 70: lines.append("- RSI 과매수 — 반등 또는 조정 주의")
                elif rsi < 30: lines.append("- RSI 과매도 — 반등 기회 가능")
                else: lines.append("- RSI 정상 구간")

            supports = ind.get("supports", [])
            resistances = ind.get("resistances", [])
            if supports: lines.append(f"- 최근 지지: {supports[0]}")
            if resistances: lines.append(f"- 최근 저항: {resistances[0]}")
        else:
            lines.append("- 데이터 부족 — 패턴 판단 불가")

        lines += [
            "",
            "【리스크】",
            "- volatility(변동성): 차트 앙상블로 별도 확인 필요",
            "- 단일 신호에 의존하지 말고 다중 타임프레임 교차검증",
            "",
            "【전략】",
            "- 추세 따라가기: MA200 방향 확인 후 진입",
            "- 반등 매매: RSI 과매도 + 지지선 확인",
            "- 손절: 직전 지지선 이탈 시",
        ]

        return "\n".join(lines)
    except Exception as e:
        logger.warning("teaching_material failed for %s: %s", ticker, e)
        return f"⚠️ 교재 생성 오류: {e}"


def get_expanded_analysis(ticker: str) -> str:
    """여러 타임프레임 교차검증 확장 분석을 반환한다."""
    try:
        resolved = resolve_ticker(ticker)
        name = KOREAN_ALIASES.get(resolved, resolved)

        lines = [
            f"🔍 [{name} ({resolved})] 확장 분석 (멀티 타임프레임)",
            "",
        ]

        results = {}
        for tf in TIMEFRAMES:
            try:
                d = generate_stock_chart(ticker, period=tf, outdir=str(CHARTS_DIR))
                if d.get("status") == "success":
                    results[tf] = d
            except Exception:
                pass

        if not results:
            return "⚠️ 확장 분석에 필요한 데이터가 부족합니다."

        lines.append("| 타임프레임 | 현재가 | RSI | MA20 | MA200 | 지지 | 저항 |")
        lines.append("|---|---|---|---|---|---|---|")
        for tf, d in results.items():
            ind = d.get("indicators", {})
            price = d.get("last_price", "?")
            rsi = ind.get("rsi", "?")
            ma20 = ind.get("ma20", "?")
            ma200 = ind.get("ma200", "?")
            sup = ind.get("supports", [None])[0] or "—"
            res = ind.get("resistances", [None])[0] or "—"
            lines.append(f"| {tf} | {price} | {rsi} | {ma20} | {ma200} | {sup} | {res} |")

        # 추세 일관성 확인
        lines += ["", "【추세 일관성】"]
        ma200_vals = [(tf, d.get("indicators", {}).get("ma200")) for tf, d in results.items()]
        ma200_vals = [(tf, v) for tf, v in ma200_vals if v is not None]
        if len(ma200_vals) >= 2:
            directions = set()
            for i in range(1, len(ma200_vals)):
                if ma200_vals[i][1] > ma200_vals[i-1][1]:
                    directions.add("상승")
                elif ma200_vals[i][1] < ma200_vals[i-1][1]:
                    directions.add("하락")
                else:
                    directions.add("횡보")
            if len(directions) == 1:
                lines.append(f"- MA200 추세 일관: {directions.pop()}")
            else:
                lines.append(f"- MA200 추세 혼재: {', '.join(directions)} → 교차검증 필요")
        else:
            lines.append("- MA200 데이터 부족")

        return "\n".join(lines)
    except Exception as e:
        logger.warning("expanded_analysis failed for %s: %s", ticker, e)
        return f"⚠️ 확장 분석 오류: {e}"
