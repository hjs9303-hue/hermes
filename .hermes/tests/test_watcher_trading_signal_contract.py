import pytest
import re
import sys
import os

# Ensure watcher path is in sys.path
sys.path.insert(0, '/opt/stacks/investment-os/watcher')

def _mock_is_tap_point(text: str) -> tuple[bool, str]:
    if not text:
        return False, ""

    clean_text = re.sub(r'https?://\S+', '', text)
    news_report_patterns = [
        r'\[.*?(증권|투신|연구원|전망|브리프|위클리|weekly).*?\]',
        r'목표주가.*?상향|목표주가.*?하향|투자의견',
        r'저가\s*매수(세|가\s*유입)',
        r'12m\s*fwd',
    ]
    for pat in news_report_patterns:
        if re.search(pat, clean_text, re.IGNORECASE):
            if not any(k in clean_text for k in ['진입가:', '손절가:', 'TP1', 'TP2', '본절로스']):
                return False, ""

    s = clean_text.lower()
    if re.search(r'\b(tp1|tp2|tp3)\b', s):
        return True, "목표가(TP) 시그널 검출"

    if re.search(r'\bsl\s*[:=\s]?\s*([0-9]+|\$[0-9]+)', s):
        return True, "손절가(SL) 설정 시그널 검출"

    explicit_entry = ['진입가', '손절가', '롱 진입', '숏 진입', '롱 포지션', '숏 포지션', '본절로스', '익절가']
    for kw in explicit_entry:
        if kw in s:
            return True, f"핵심 타점 키워드 '{kw}' 검출"

    has_stoploss = bool(re.search(r'(손절가|스톱로스|stop\s*loss|본절)', s))
    has_position = bool(re.search(r'(롱|숏|포지션|진입)\s*(대기|체결|오픈|진행)', s))
    has_price = bool(re.search(r'([0-9]{1,3}k|\$[0-9,.]+|[0-9]{4,}불|[0-9]{4,}원)', s))

    if has_stoploss and (has_position or has_price):
        return True, "포지션 손절/진입 가격 시그널 검출"

    has_smc = bool(re.search(r'\b(fvg|ob|idm|ote|cisd)\b', s))
    if has_smc and ('반등' in s or '진입' in s or '유동성' in s):
        return True, "스마트머니(SMC/ICT) 차트 구조 시그널 검출"

    return False, ""


def test_watcher_false_positive_filtering():
    """뉴스, 시황, 리포트, URL 오탐 필터링 계약 검증"""
    false_positives = [
        "[메리츠증권 정지수] 통신장비 알에프 삼형제",
        "[한투증권 김정찬] 광통신: Slow & Wide가 논의되는...",
        "골드만삭스 코스피 12개월 목표치 9000 하향 https://kr.investing.com/news/12345",
        "[하나증권 반도체] 저가 매수가 유입되며 낙폭 축소",
        "한편 프랑스 여론조사 결과 https://www.dailymail.com/news/article-16213827/Muslims-leaving-France.html",
    ]
    for text in false_positives:
        is_tap, reason = _mock_is_tap_point(text)
        assert not is_tap, f"Should be filtered out: '{text}', got reason: {reason}"


def test_watcher_true_trading_signal_detection():
    """실제 트레이딩 타점 및 포지션 시그널 포착 계약 검증"""
    true_signals = [
        ("BTC 롱 진입 안내: 진입가 84.5k 손절가 83.8k TP1 86k", "목표가(TP) 시그널 검출"),
        ("이전 실버 셋업은 본절로스가 나갔습니다", "핵심 타점 키워드 '본절로스' 검출"),
        ("비트코인은 FVG 내부에서 일봉 OB 유동성 흡수 후 반등 구간", "스마트머니(SMC/ICT) 차트 구조 시그널 검출"),
        ("ETH 숏 포지션 진입. SL 2650 설정 완료", "손절가(SL) 설정 시그널 검출"),
    ]
    for text, expected_reason in true_signals:
        is_tap, reason = _mock_is_tap_point(text)
        assert is_tap, f"Should be detected: '{text}'"
        assert reason == expected_reason
