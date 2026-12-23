#!/usr/bin/env python3
"""
chatexport_common_parser.py — 투자 ChatExport 공통 파서
- 정본: 이 파일 하나만 사용
- 두 파이프라인(nas_investment_chart_pipeline, nas_investment_image_pipeline)에서 import
- 모든 미디어 참조를 배열로 추출 (joined 미디어 포함)
- message 번호와 photo 번호를 분리 (실제 DOM 참조 기준)
- source_record_id 표준 유지
"""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path
from typing import Any


def _file_hash(path: str | None = None) -> str:
    """파일 경로의 SHA256 앞 16자를 반환한다."""
    if not path:
        return ''
    return hashlib.sha256(path.encode()).hexdigest()[:16]


def make_source_record_id(source_file: str, message_id: str) -> str:
    """원본 파일 경로와 메시지 식별자로 source_record_id를 생성한다.
    
    정본 규칙: tg-export:{file_hash}:{message_id}
    - file_hash: SHA256(source_file) 앞 16자
    - message_id: 원본 내 개별 메시지 식별자 (message{N}, export_dom_id 등)
    """
    file_hash = _file_hash(source_file)
    if not file_hash or not message_id:
        return ''
    return f'tg-export:{file_hash}:{message_id}'


def _get_asset_mapper() -> Any:
    from libs.core.asset_mapper import AssetMapper, TICKER_MAP
    return AssetMapper, TICKER_MAP


def classify_message(text: str) -> str:
    CHART_KEYWORDS = [
        '차트', '지지', '저항', '이평', '거래량', '추세', '골든크로스', '데드크로스',
        '볼밴', 'RSI', 'MACD', '캔들', '음봉', '양봉', '매물대', '지정가', '진입',
        '손절', '목표', '돌파', '이탈', '지지선', '저항선', '추세선', '채널', '피보나치',
        'OBV', '스토캐스틱', 'VWAP', '엔벨로프', '메타밴드', '칼만', '우가선', '코봉',
        '리테스트', '다이버전스', '과매수', '과매도', '매수', '매도', '롱', '숏',
        '지지', '저항', '지지선', '저항선',
    ]
    POSITION_KEYWORDS = [
        '포지션', '수익', '손실', '미실현', '실현', '증거금', '레버리지',
        'P&L', 'PNL', '수익률', '익절', '손절', 'All Closed',
    ]
    has_chart = any(kw in text for kw in CHART_KEYWORDS)
    has_position = any(kw in text for kw in POSITION_KEYWORDS)
    if has_chart and has_position:
        return 'mixed'
    elif has_chart:
        return 'chart'
    elif has_position:
        return 'position'
    return 'other'


def _word_boundary_match(text: str, pattern: str) -> bool:
    """단어 경계를 respecting 하는 매칭. 짧은 단일 문자(한글 등)가 일반 단어에 부분매치되는 오탐 방지."""
    if re.match(r'^[A-Za-z0-9]+$', pattern):
        return bool(re.search(r'\b' + re.escape(pattern) + r'\b', text, re.IGNORECASE))
    return bool(re.search(r'(?<![가-힣A-Za-z0-9])' + re.escape(pattern) + r'(?![가-힣A-Za-z0-9])', text))


def extract_tickers(text: str) -> list[str]:
    if not text:
        return []
    # 0) 소문자 입력도 정상화: 텍스트 전체를 스캔하면서 대소문자 구분 없이 매핑
    # 1) "ETH / 1W" 명시적 패턴 우선
    explicit = re.findall(r'([A-Z]{2,5})\s*/\s*(?:1[MWH]|4H|1D|15M|5M|3D|MTF)', text, re.IGNORECASE)
    if explicit:
        return [t.upper() for t in explicit]
    # 2) "SILVER(실버)" 형태
    paren = re.search(r'\b([A-Z]{2,10})\s*\([^)]*\)', text)
    if paren:
        return [paren.group(1).upper()]
    # 3) 텍스트 내 알려진 약어 직접 스캔 (대소문자 무시)
    ABBREVIATIONS = ['BTC', 'ETH', 'SOL', 'STG', 'HYPE', 'BEAT', 'HMSTR', 'XLM',
                     'TSLA', 'AAPL', 'NVDA', 'MSFT', 'GOOGL', 'META', 'AMZN',
                     'KOSPI', 'KOSDAQ', 'QQQ', 'SPY', 'GLD', 'USO', 'TLT']
    upper_text = text.upper()
    found_abbr = []
    for abbr in ABBREVIATIONS:
        if re.search(r'\b' + re.escape(abbr) + r'\b', upper_text):
            found_abbr.append(abbr)
    if found_abbr:
        return found_abbr
    # 4) 일반 사전 매핑 (단어 경계 확인)
    AssetMapper, TICKER_MAP = _get_asset_mapper()
    asset_mapper = AssetMapper()
    found = []
    for key in TICKER_MAP.keys():
        if not isinstance(key, str):
            continue
        if _word_boundary_match(text, key):
            try:
                norm = asset_mapper.normalize(key)
                if norm and norm not in found:
                    found.append(norm)
            except Exception:
                pass
    return found


def extract_timeframe(text: str) -> str | None:
    if not text:
        return None
    m = re.search(r'\b(1M|1W|4H|1H|1D|15M|5M|3D|MTF)\b', text, re.IGNORECASE)
    return m.group(1).upper() if m else None


def _loose_asset_match(a: str | None, b: str | None) -> bool:
    """정확한 티커 매칭만 허용. USDT/USD 등 시장 suffix 제거 매칭은 금지."""
    if not a or not b:
        return True
    a = a.strip().upper()
    b = b.strip().upper()
    if a == b:
        return True
    # TICKER_MAP 정규화만 허용
    AssetMapper, TICKER_MAP = _get_asset_mapper()
    a_norm = TICKER_MAP.get(a.lower(), a)
    b_norm = TICKER_MAP.get(b.lower(), b)
    if a_norm == b_norm:
        return True
    # 허용된 시장 suffix만 제거 (예: 005930.KS)
    for suffix in ['.K', '.KS', '.KQ']:
        if a.endswith(suffix):
            a = a[:-len(suffix)]
        if b.endswith(suffix):
            b = b[:-len(suffix)]
    if a == b:
        return True
    return False


def parse_chatexport(html_path: Path) -> list[dict[str, Any]]:
    """ChatExport messages.html을 파싱하여 메시지별 미디어 참조 배열을 반환한다."""
    html = html_path.read_text(encoding='utf-8', errors='ignore')

    # id="message..." 기준으로 메시지 블록 분리
    parts = re.split(r'id="(message\d+)"', html)
    messages: list[dict[str, Any]] = []
    # parts[0] = before first message, then pairs of (id, body)
    for i in range(1, len(parts), 2):
        export_dom_id = parts[i]
        body = parts[i + 1] if i + 1 < len(parts) else ''

        ts_match = re.search(r'<div class="pull_right date details" title="([^"]+)"', body)
        timestamp = ts_match.group(1) if ts_match else ''

        media_refs = re.findall(r'<a class="photo_wrap[^"]*" href="([^"]+)"', body)

        text_match = re.search(r'<div class="text">(.*?)</div>', body, re.DOTALL)
        text = ''
        if text_match:
            text = re.sub(r'<[^>]+>', '', text_match.group(1)).strip()

        messages.append({
            'export_dom_id': export_dom_id,
            'message_num': int(export_dom_id.replace('message', '')),
            'timestamp': timestamp,
            'media_refs': media_refs,
            'text': text,
            'classification': classify_message(text),
        })

    return messages
