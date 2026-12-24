"""
chart_formatter.py
chart_runner.py 결과 JSON을 헤르메스 메인 AI 표준 분석 서식으로 변환하는 모듈.
"""
from typing import Dict, Any


def format_chart_analysis(data: Dict[str, Any]) -> str:
    ticker = data.get("ticker", "")
    from chart_engine_v3 import get_ticker_name
    from chart_runner import KOREAN_ALIASES
    rev_aliases = {v: k for k, v in KOREAN_ALIASES.items() if len(k) >= 2 and not k.isupper() and not k.isdigit()}
    kr_name = rev_aliases.get(ticker) or get_ticker_name(ticker)
    name = kr_name if kr_name and kr_name != ticker else data.get("name", ticker)
    last_price = data.get("last_price", 0.0)
    pct = data.get("period_change_pct", 0.0)
    period_kr = data.get("period_kr", "6개월")
    ind = data.get("indicators", {})

    # 통화 단위 결정
    is_kr = ticker.endswith((".KS", ".KQ")) or (ticker.isdigit() and len(ticker) == 6)
    curr = "₩" if is_kr else "$"
    
    if is_kr:
        price_str = f"{curr}{last_price:,.0f}"
    else:
        price_str = f"{curr}{last_price:,.2f}"

    pct_sign = "+" if pct >= 0 else ""
    pct_str = f"{pct_sign}{pct:.2f}%"

    ma5 = ind.get("ma5")
    ma20 = ind.get("ma20")
    ma40 = ind.get("ma40")
    ma200 = ind.get("ma200")
    rsi = ind.get("rsi", 50.0)
    bb_up = ind.get("bb_upper")
    bb_mid = ind.get("bb_mid")
    bb_low = ind.get("bb_lower")
    supports = ind.get("supports", [])
    resistances = ind.get("resistances", [])
    bullish_count = ind.get("bullish_divergence_count", 0)
    bearish_count = ind.get("bearish_divergence_count", 0)

    # 1. 이평선 추세
    short_trend = ""
    if ma5 and ma20 and ma40:
        if ma5 > ma20 > ma40:
            short_trend = f"단기 정배열(5선 > 20선 > 40선)"
        elif ma5 < ma20 < ma40:
            short_trend = f"단기 역배열(5선 < 20선 < 40선)"
        elif ma5 > ma20:
            short_trend = f"단기 반등세(5선 > 20선)"
        else:
            short_trend = f"단기 조정세(5선 < 20선)"
    else:
        short_trend = "단기 이평선 밀집"

    long_trend = ""
    if ma200:
        ma200_str = f"{curr}{ma200:,.0f}" if is_kr else f"{curr}{ma200:,.2f}"
        if last_price >= ma200:
            long_trend = f"장기 정배열(200선 {ma200_str} 위)"
        else:
            long_trend = f"장기 역배열(200선 {ma200_str} 아래)"

    if short_trend and long_trend:
        if "정배열" in short_trend and "역배열" in long_trend:
            trend_desc = f"{short_trend} + {long_trend} → 단기 반등세이나 장기 하락세 환경"
        elif "정배열" in short_trend and "정배열" in long_trend:
            trend_desc = f"{short_trend} + {long_trend} → 중장기 강력한 상승 추세 유지"
        elif "역배열" in short_trend and "역배열" in long_trend:
            trend_desc = f"{short_trend} + {long_trend} → 추세 하락 국면 지속, 보수적 대응 필요"
        else:
            trend_desc = f"{short_trend} + {long_trend} → 혼조세 및 지지/저항 테스트 구간"
    else:
        trend_desc = short_trend or "추세 관망 구간"

    # 2. 볼린저밴드
    fmt_num = lambda v: f"{curr}{v:,.0f}" if is_kr else f"{curr}{v:,.2f}"
    if bb_up and bb_mid and bb_low:
        bb_pos = ""
        if last_price >= bb_up:
            bb_pos = "현재 상단 부근 접근 또는 돌파, 밴드 확장 상태"
        elif last_price <= bb_low:
            bb_pos = "현재 하단선 이탈 또는 접근, 단기 과매도 구간"
        elif last_price >= bb_mid:
            bb_pos = "현재 중~상단 위치, 밴드 확장 상태에서 상단 접근"
        else:
            bb_pos = "현재 중~하단 위치, 지지선 테스트 구간"
        bb_desc = f"상단({fmt_num(bb_up)}) / 중심({fmt_num(bb_mid)}) / 하단({fmt_num(bb_low)}) → {bb_pos}"
    else:
        bb_desc = "산출 정보 부족"

    # 3. RSI 지표
    if rsi >= 70:
        rsi_state = "과매수 국면"
    elif rsi >= 55:
        rsi_state = "상승 우위"
    elif rsi >= 45:
        rsi_state = "중립 ~ 약간 상승" if rsi >= 50 else "중립 ~ 약간 하락"
    elif rsi >= 30:
        rsi_state = "하락 우위"
    else:
        rsi_state = "과매도 국면"

    rsi_line = f"{rsi:.1f} ({rsi_state})"

    # 4. 다이버전스
    bull_text = f"  - 🚀 상승 다이버전스 {bullish_count}건 포착 → 반등 가능성 존재" if bullish_count > 0 else "  - 🚀 상승 다이버전스: 특이사항 없음"
    bear_text = f"  - ⚠️ 하락 다이버전스 {bearish_count}건 포착 → 조정 경고 신호" if bearish_count > 0 else "  - ⚠️ 하락 다이버전스: 특이사항 없음"

    # 5. 핵심 지지선 / 저항선
    if supports:
        supp_str = ", ".join(fmt_num(s) for s in supports[:2])
        supp_line = f"{supp_str} (하방 이탈 시 추가 하락 위험)"
    else:
        supp_line = "직전 저점 지지선 확인 필요"

    if resistances:
        res_str = ", ".join(fmt_num(r) for r in resistances[:2])
        res_line = f"{res_str} (장기 저항대, 돌파 시 본격 상승 기대)"
    else:
        res_line = "직전 고점 저항대 돌파 여부 관찰"

    # 6. 대응 가이드
    s1 = fmt_num(supports[0]) if supports else "주요 지지선"
    r1 = fmt_num(resistances[0]) if resistances else "주요 저항선"

    if "정배열" in short_trend and long_trend and "역배열" in long_trend:
        guide = f"단기 정배열로 반등 모멘텀 존재하나 200선 아래이므로 비중 축소 관리 권장. {s1} 지지선 붕괴 시 손절 고려, {r1} 돌파 시 재진입 검토."
    elif "정배열" in short_trend:
        guide = f"이평선 정배열로 상승 모멘텀 유지 중. {s1} 지지 확인하며 분할 매수 및 홀딩 유효, {r1} 돌파 시 추가 상승 기대."
    elif "역배열" in short_trend:
        guide = f"하락 추세 환경이므로 무리한 매수 자제. {s1} 부근 반등 지지 확인 후 보수적 접근 권장."
    else:
        guide = f"방향성 탐색 구간이므로 {s1} 지지와 {r1} 돌파 여부를 먼저 확인 후 대응 권장."

    report = (
        f"📊 [{name}] 상세 차트 분석 ({period_kr})\n\n"
        f"• 현재가: {price_str} ({pct_str})\n"
        f"• 이평선 추세: {trend_desc}\n"
        f"• 볼린저밴드: {bb_desc}\n"
        f"• RSI 지표: {rsi_line}\n"
        f"{bull_text}\n"
        f"{bear_text}\n"
        f"• 핵심 지지선: {supp_line}\n"
        f"• 핵심 저항선: {res_line}\n\n"
        f"💡 대응 가이드: {guide}"
    )
    return report
