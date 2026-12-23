#!/usr/bin/env python3
"""
투자 차트 이미지 208개 Chart 배치 파이프라인.

역할: NAS Telegram 채널 01 차트 이미지 → 관찰 후보 생성 → 5435 저장.
저장 대상: 5435 personalos
  - concepts (type=observation_candidate)
  - knowledge_objects (type=observation_candidate)
  - relations (source=nas_investment_chart_pipeline, relation_type=analyzes_asset)

원본 추적: source_record_id = tg-export:<file_hash>:<export_dom_id>
"""
import os, sys, json, base64, re, time, hashlib
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

import os
HERMES_HOME = os.environ.get("HERMES_HOME", "/home/fred9303/.hermes")
sys.path.insert(0, HERMES_HOME)

from libs.core.db_config import get_knowledge_db_config  # noqa: E402
from libs.core.pipeline_status import PipelineStatus
from libs.core.ssot_loader import get_ssot_loader
_KNOWLEDGE_DB_CONFIG = get_knowledge_db_config()

import httpx
import psycopg2

# ─── 경로: SSOT 단일 진입점 ───
from canonical_paths import get_channel_html, get_channel_dir, get_nas_root  # noqa: E402
NAS_ROOT = get_nas_root()
CHATEXPORT_DIR = get_channel_dir('01')
HTML_PATH = get_channel_html('01')
# Nvidia key removed; routing handled by libs.core.llm_endpoint

# ─── 모듈 로드 ───
from chatexport_common_parser import classify_message, extract_tickers, extract_timeframe, parse_chatexport, _file_hash, make_source_record_id, _loose_asset_match, _word_boundary_match

from libs.core.asset_mapper import TICKER_MAP  # noqa: E402

import importlib.util
spec = importlib.util.spec_from_file_location('save_to_5435', '/home/fred9303/.hermes/scripts/knowledge_base/save_to_5435.py')
save_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save_mod)

# ─── 분류 규칙 ───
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


def parse_chatexport(html_path: Path) -> list[dict]:
    # 공통 파서 사용
    from chatexport_common_parser import parse_chatexport as _parse
    return _parse(html_path)


def resolve_image_path(img_rel: str) -> Path | None:
    candidates = [
        CHATEXPORT_DIR / img_rel,
        NAS_ROOT / img_rel,
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def _identify_asset_with_evidence(parsed: dict, text_content: str, context_assets: list[str]) -> dict:
    """3단계 자산 식별: 원문 우선 → 이미지 → 문맥."""
    result = {
        'final_asset': None,
        'source': 'insufficient_evidence',
        'confidence': 'low',
        'evidence': [],
        'image_observation': None,
        'context_observation': None,
    }
    
    # === 1단계: 원문 명시 자산 (최우선) ===
    import re as _re
    원문_자산 = None
    if text_content:
        for ticker in ['STGUSDT', 'HMSTR', 'STG', 'BTC', 'ETH', 'SOL', 'XLM',
                       'HYPE', 'BEAT', 'TQQQ', 'QYLD']:
            if _re.search(r'(?<![A-Z])' + _re.escape(ticker) + r'(?![A-Z])', text_content.upper()):
                원문_자산 = ticker
                break
        if not 원문_자산:
            for ko_name, ticker in [('비트코인', 'BTC'), ('이더리움', 'ETH'), ('이더', 'ETH')]:
                if ko_name in text_content:
                    원문_자산 = ticker
                    break
    
    if 원문_자산:
        result['final_asset'] = 원문_자산
        result['source'] = 'original_text'
        result['confidence'] = 'high'
        result['evidence'].append(f'원문에 {원문_자산} 명시')
        return result
    
    obs = parsed.get('observed_facts', {})
    ic = parsed.get('image_classification', {})
    
    # === 2단계: 이미지 직접 식별 ===
    image_asset = parsed.get('image_asset')
    image_signals = []
    if image_asset and image_asset not in ('확인 불가', None, 'null'):
        image_signals.append(f'이미지 내 자산 표기: {image_asset}')
    
    chart_type = obs.get('chart_type')
    if chart_type and chart_type != '확인 불가':
        image_signals.append(f'차트 유형: {chart_type}')
    
    price = obs.get('last_price')
    if price:
        image_signals.append(f'이미지 가격: {price}')
    
    if image_signals:
        result['image_observation'] = '; '.join(image_signals)
    
    # 이미지에 티커가 있으면 2순위로 사용 (원문이 없을 때만)
    if image_asset and image_asset not in ('확인 불가', None, 'null'):
        result['final_asset'] = image_asset.upper()
        result['source'] = 'image'
        result['confidence'] = 'high'
        result['evidence'].append(f'이미지에서 직접 식별: {image_asset}')
        return result
    
    # === 3단계: 문맥 식별 ===
    context_signals = []
    if context_assets:
        for ca in context_assets:
            context_signals.append(f'메시지/문맥 자산: {ca}')
    if text_content:
        for ticker in ['BTC', 'ETH', 'SOL', 'STG', 'HYPE', 'BEAT', 'HMSTR', 'XLM',
                       'TSLA', 'AAPL', 'NVDA', 'MSFT', 'GOOGL', 'META', 'AMZN',
                       'KOSPI', 'KOSDAQ', 'QQQ', 'SPY', 'GLD', 'USO', 'TLT']:
            if _re.search(r'\b' + _re.escape(ticker) + r'\b', text_content, _re.IGNORECASE):
                if ticker not in [c.split()[0] for c in context_signals]:
                    context_signals.append(f'원문에 {ticker} 명시')
        for ko_name, ticker in [('비트코인', 'BTC'), ('이더리움', 'ETH'), ('이더', 'ETH'),
                                 ('스타게이즈', 'STG'), ('하이퍼리퀴드', 'HYPE')]:
            if ko_name in text_content:
                if ticker not in [c.split()[0] for c in context_signals]:
                    context_signals.append(f'원문에 "{ko_name}" 명시 → {ticker}')
    
    if context_signals:
        result['context_observation'] = '; '.join(context_signals)
    
    # 문맥 자산이 있고, 이미지가 차트이며, 가격대가 일치하면 결합
    if context_assets and ic.get('category') == 'chart':
        primary = context_assets[0]
        evidence_list = [f'문맥에서 {primary} 확인']
        
        img_price = obs.get('last_price')
        if img_price:
            evidence_list.append(f'이미지 가격 {img_price} 존재 (문맥 가격대와 일치 가능)')
        
        tf = obs.get('timeframe') or extract_timeframe(text_content or '')
        if tf:
            evidence_list.append(f'시간프레임 {tf} 일치')
        
        result['final_asset'] = primary
        result['source'] = 'combined'
        result['confidence'] = 'high' if img_price else 'medium'
        result['evidence'] = evidence_list
        return result
    
    # 문맥 자산만 있는 경우
    if context_assets:
        result['final_asset'] = context_assets[0]
        result['source'] = 'context'
        result['confidence'] = 'medium'
        result['evidence'].append(f'문맥에서만 확인: {context_assets[0]}')
        return result
    
    return result


def analyze_image_llm(image_path: Path, text_content: str, context_assets: list[str] | None = None, channel_name: str | None = None) -> dict | None:
    """범용 Vision 분석기.
    - 이미지 자체에서 확인 가능한 사실만 observed_facts에 기록
    - 메시지 문맥에서 확인된 자산은 context_assets로 전달
    - 분석 순서: 종류판정 → 사실추출 → 구조분석 → 문맥연결 → 판단추출 → 조건/행동/무효화 → 불확실성
    """
    context_assets = context_assets or []
    context_hint = ', '.join(context_assets) if context_assets else '없음'

    prompt = """당신은 투자 자료 이미지 분석 시스템입니다.
원본 메시지에서 언급된 자산: {context_hint}
채널명: {channel_name}

작성 규칙:
1. 채널명, 채널ID, 작성자명을 자산으로 사용하지 마세요.
2. 원본 메시지에 자산이 명시되어 있으면 그것을 최우선으로 하세요. 이미지와 원문이 다르면 원문을 따르세요.
3. 이미지에서 직접 보이는 가격, 가격축 범위, 티커 심볼을 최우선으로 추출하세요.
4. 자산이 티커로 명시되어 있으면 image_asset에 기록하세요.
5. 자산이 명시되지 않고 가격대만 보이면, 가격대와 문맥을 결합해 likely_assets에 후보로 기록하세요.
6. 확실하지 않으면 final_asset을 null로 두고 asset_confidence를 unknown으로 하세요.
7. 이 함수는 관찰값만 반환합니다. 최종 자산 결정은 별도 시스템이 합니다.

다음 7단계로 분석하세요.
1) 이미지 종류 판정: chart / news_capture / trade_record / general / mixed / unknown
2) 이미지에서 직접 확인 가능한 사실만 추출 (observed_facts)
3) 차트 구조 분석: asset, timeframe, chart_type, price_range, support, resistance, trend, indicators, patterns
4) 원본 메시지 문맥과 연결: 메시지의 자산/시간주기와 이미지 정보를 매핑
5) 작성자 투자 판단 추출 (author_interpretation)
6) 조건/행동/무효화 추출 (condition_chain)
7) 불확실성 평가: 판독이 어렵거나 확실하지 않은 내용을 uncertainty에 기록

중요 규칙:
- 이미지에서 직접 보이지 않은 숫자, 지표, 패턴을 절대 생성하지 마세요.
- 추정값은 confirmed와 분리하여 기록하세요.
- 모르는 항목은 null 또는 "확인 불가"로 두세요.
- 패턴은 confirmed/likely/possible/unknown으로 확신 수준을 기록하세요.
- 뉴스 이미지는 제목/날짜/출처/핵심사실/작성자해석을 분리하세요.
- 매매 기록은 진입/청산/손익 정보만 추출하세요.
- 일반 이미지는 투자 지식으로 억지 해석하지 마세요.

다음 JSON만 출력하세요:
{{
  "image_classification": {{
    "category": "chart",
    "confidence": "high",
    "reason": "캔들 차트, 가격축, 시간축 확인"
  }},
  "image_asset": null,
  "likely_assets": [],
  "context_asset": null,
  "final_asset": null,
  "asset_confidence": null,
  "observed_facts": {{
    "chart_type": null,
    "timeframe": null,
    "last_price": null,
    "visible_price_range": {{"min": null, "max": null}},
    "recent_high": null,
    "recent_low": null,
    "support": [],
    "resistance": [],
    "trend": null,
    "trendline": [],
    "channel": [],
    "volume": null,
    "indicators": [],
    "patterns": [],
    "annotations": []
  }},
  "visual_interpretation": null,
  "author_interpretation": {{
    "bias": null,
    "entry_intent": null,
    "add_position_intent": null,
    "direction_change": null,
    "risk_management": null,
    "invalidation": null,
    "target": null
  }},
  "author_action": null,
  "condition_chain": [],
  "uncertainty": [],
  "confidence_summary": null,
  "reading_boundary": null
}}

자산 결정 규칙:
- image_asset에 명시 티커가 있으면 final_asset=image_asset, confidence=high
- image_asset이 없고 visible_price_range만 있으면 likely_assets에 추정 후보만 기록, final_asset=null, confidence=unknown
- context_asset이 채널명과 같으면 자산으로 사용하지 마세요.
- 자산이 불확실하면 억지로 채널명이나 문맥 단어를 자산으로 채우지 마세요.

분류 규칙:
- 차트 특징(가격축, 시간축, 캔들, 추세선, 지표, 거래량, 지지/저항)이 실제로 확인되면 chart
- 뉴스 기사/헤드라인이 메인인 이미지면 news_capture
- 주문/거래내역/수익 화면이면 trade_record
- 위에 해당하지 않고 투자와 무관하면 general
- 여러 유형이 섞여 있으면 mixed
- 확실하지 않으면 unknown

일반 이미지 특징: 풍경, 인물, 동물, 음식, 건물, 자연, 일출/일몰, 예술, 아이콘, 로고 등 투자 차트가 아니면 general로 분류하세요.
- JSON 외의 텍스트는 출력하지 마세요.""".format(context_hint=context_hint, channel_name=channel_name or '없음')

    mime = 'image/jpeg'
    if image_path.suffix.lower() == '.png':
        mime = 'image/png'
    b64 = base64.b64encode(image_path.read_bytes()).decode('ascii')

    # Centralized LLM routing via dispatcher; task_type decides Nous/Proxy path
    from libs.core.llm_endpoint import dispatcher
    import asyncio

    async def _run_dispatcher():
        return await dispatcher.call(
            task_type="chart",
            prompt=prompt,
            data={"image_path": str(image_path), "text_content": text_content, "channel_name": channel_name or "없음"},
        )

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(_run_dispatcher())
        loop.close()
        if "error" in result:
            return None
        content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
        if not content:
            return None
        return {"raw": content, "provider": "dispatcher", "version": "universal-v2"}
    except Exception:
        return None


def build_case_context(messages: list[dict], target_msg: dict, window: int = 3) -> dict:
    target_num = target_msg['message_num']
    message_id = target_msg.get('message_id') or target_msg.get('export_dom_id') or f"message{target_num}"
    nearby = []
    for m in messages:
        if abs(m['message_num'] - target_num) <= window:
            nearby.append(m)
    nearby_sorted = sorted(nearby, key=lambda x: x['message_num'])
    return {
        'target_id': message_id,
        'target_num': target_num,
        'export_dom_id': target_msg.get('export_dom_id') or message_id,
        'timestamp': target_msg['timestamp'],
        'classification': target_msg['classification'],
        'context_messages': [
            {
                'message_id': m.get('message_id') or m.get('export_dom_id') or f"message{m['message_num']}",
                'timestamp': m['timestamp'],
                'text': m['text'][:120],
                'classification': m['classification'],
            }
            for m in nearby_sorted
        ],
    }


from verify_candidates import verify_candidate


# ─── 저장 경계 규칙 ───
# 왜 이 규칙들이 필요한지: 원본 주소가 깨지면 5년 뒤 역추적이 불가능하고,
# placeholder가 섞이면 나중에 실제 매매법으로 승격할 때 오염된다.
EMPTY_TEXT_PARTIAL = 'empty_text_content'
MISSING_SOURCE_PARTIAL = 'missing_source_info'
INVALID_SRID_FAILED = 'invalid_source_record_id'
SRID_MISMATCH_FAILED = 'source_record_id_mismatch'
PLACEHOLDER_PARTIAL = 'placeholder_detected'

def _normalize_empty_text(text_content: str) -> str:
    """빈 텍스트도 원본 주소/이미지 경로는 보존해야 하므로 None이 아니다."""
    if text_content and text_content.strip():
        return text_content
    return ''

def _validate_source_info(case_context: dict, message_id: str) -> dict | None:
    """원본 주소가 있어야 source_record_id 생성이 의미 있다."""
    source_file = case_context.get('source_file', '')
    export_dom_id = case_context.get('export_dom_id', '')
    if not source_file or not export_dom_id:
        return {
            'status': PipelineStatus.PARTIAL,
            'error': f'{MISSING_SOURCE_PARTIAL}: source_file={bool(source_file)}, export_dom_id={bool(export_dom_id)}',
            'message_id': message_id,
        }
    return None

def _validate_source_record_id(source_file: str, export_dom_id: str, message_id: str) -> dict | None:
    """make_source_record_id가 deterministic인지 확인."""
    source_record_id = make_source_record_id(source_file, export_dom_id)
    if not source_record_id:
        return {
            'status': PipelineStatus.FAILED,
            'error': INVALID_SRID_FAILED,
            'message_id': message_id,
        }
    expected_srid = make_source_record_id(source_file, export_dom_id)
    if source_record_id != expected_srid:
        return {
            'status': PipelineStatus.FAILED,
            'error': SRID_MISMATCH_FAILED,
            'message_id': message_id,
        }
    return None

def _validate_no_placeholder(analysis: dict | None, message_id: str) -> dict | None:
    """LLM 출력에 프롬프트 플레이스홀더가 섞이면 실제 매매법으로 오염될 수 있다."""
    if not analysis:
        return None
    raw = analysis.get('raw', '')
    if not raw:
        return None
    json_match = re.search(r'\{.*\}', raw, re.DOTALL)
    if not json_match:
        return None
    try:
        structured = json.loads(json_match.group())
    except Exception:
        return None
    placeholders = [
        '(원문에 있는 경우만)', '(원문에 명시된 경우만)', '진입 의도',
        '비중 추가/분간 진입 의도', '방향 전환 여부', '무효화 조건',
        '목표', '리스크 행동', '행동', '조건',
    ]
    raw_json = json.dumps(structured, ensure_ascii=False)
    hits = [ph for ph in placeholders if ph in raw_json]
    if hits:
        return {
            'status': PipelineStatus.PARTIAL,
            'error': f'{PLACEHOLDER_PARTIAL}: {hits}',
            'message_id': message_id,
        }
    return None

def _concept_name_for(text_content: str, message_id: str) -> str:
    """concept_name은 사람이 읽는 설명이고, 빈 텍스트에서는 message_id로 구분한다."""
    body = text_content[:50] if text_content and text_content.strip() else message_id
    return f"[관찰 후보] {body}"

def _parse_analysis(analysis: dict | None) -> dict:
    """분석 결과에서 구조화된 dict를 추출한다."""
    if not analysis:
        return {}
    raw = analysis.get('raw', '')
    if not raw:
        return {}
    json_match = re.search(r'\{.*\}', raw, re.DOTALL)
    if not json_match:
        return {}
    try:
        return json.loads(json_match.group())
    except Exception:
        return {}

# ─── 저장 함수 ───
def save_observation_candidate(
    message_id: str,
    image_path: str,
    text_content: str,
    analysis: dict | None,
    asset_concept_id: str,
    case_context: dict,
    classification: str,
    provider: str,
    verification: dict,
) -> dict:
    # 저장 경계 1: 원본 내용 정규화
    text_content = _normalize_empty_text(text_content)

    # 저장 경계 2: 원본 주소 검증
    source_info_error = _validate_source_info(case_context, message_id)
    if source_info_error:
        return source_info_error
    source_file = case_context['source_file']
    export_dom_id = case_context['export_dom_id']

    # 저장 경계 3: source_record_id 생성 및 재검증
    srid_error = _validate_source_record_id(source_file, export_dom_id, message_id)
    if srid_error:
        return srid_error
    source_record_id = make_source_record_id(source_file, export_dom_id)

    # 저장 경계 4: 개념 식별
    concept_name = _concept_name_for(text_content, message_id)
    concept_id = save_mod.concept_id_from(concept_name)
    object_id = save_mod.object_id_from(concept_id)

    raw = analysis.get('raw', '') if analysis else ''
    json_match = re.search(r'\{.*\}', raw, re.DOTALL) if raw else None
    structured = {}
    if json_match:
        try:
            structured = json.loads(json_match.group())
        except Exception:
            structured = {}

    # 저장 경계 5: LLM placeholder 차단
    placeholder_error = _validate_no_placeholder(analysis, message_id)
    if placeholder_error:
        return placeholder_error

    observed = (json.dumps(structured.get('observed_facts', ''), ensure_ascii=False) if not isinstance(structured.get('observed_facts'), str) else structured.get('observed_facts', ''))[:500]
    judgment = (json.dumps(structured.get('author_judgment', structured.get('author_interpretation', '')), ensure_ascii=False) if not isinstance(structured.get('author_judgment', structured.get('author_interpretation', '')), str) else structured.get('author_judgment', structured.get('author_interpretation', '')))[:500]
    raw_chain = structured.get('condition_chain', [])
    chain_text = json.dumps(raw_chain, ensure_ascii=False)[:500] if isinstance(raw_chain, list) else str(raw_chain)[:500]
    tm = structured.get('trading_method_candidate', {})
    method_text = json.dumps(tm, ensure_ascii=False) if tm else ''

    if tm:
        vresult = validate_trading_method_fields(tm)
        if not vresult.get('valid'):
            offending_field = vresult.get('field', 'entry')
            tm[offending_field] = ''

    등급 = verification['등급']
    concept_def = (
        f"[관찰 후보]\n"
        f"상태: {등급}\n"
        f"관찰: {observed}\n"
        f"해석: {judgment}\n"
        f"조건체인: {chain_text}\n"
        f"매매법 후보: {method_text}\n"
        f"검증: {verification['이유']}"
    )

    context_text = json.dumps(case_context, ensure_ascii=False)[:500]
    source_file = case_context.get('source_file', '')
    timestamp = case_context.get('timestamp', '')
    telegram_message_id = case_context.get('telegram_message_id')
    channel_id = case_context.get('channel_id')
    export_dom_id = case_context.get('export_dom_id', message_id)

    file_hash = _file_hash(source_file)

    # === SAVE PATH ===
    # DB: 5435 personalos
    # 테이블: concepts, knowledge_objects, relations
    # concept type: observation_candidate
    # relation source: nas_investment_chart_pipeline
    # relation type: analyzes_asset (자산 연결 시)
    # =================

    source_record_id = make_source_record_id(source_file, export_dom_id)
    content_hash_input = f'{text_content}|{image_path}|{timestamp}'
    content_hash = hashlib.sha256(content_hash_input.encode()).hexdigest()[:16]

    # 원본 근거와 문맥 근거를 분리 저장
    source_chunks = [{
        'source_record_id': source_record_id,
        'document_id': export_dom_id,
        'chunk_id': f'obs-{export_dom_id}',
        'source_type': get_ssot_loader().get_canonical_source_types().intersection({'telegram'}).pop() or 'telegram',
        'source_id': source_record_id,
        'export_dom_id': export_dom_id,
        'telegram_message_id': telegram_message_id,
        'channel_id': channel_id,
        'source_file': source_file,
        'message_timestamp': timestamp,
        'original_text': text_content,
        'original_media': [image_path],
        'content_hash': content_hash,
        'text': (
            f"[원본 이미지] {image_path}\n"
            f"[메시지] {export_dom_id}\n"
            f"[날짜] {timestamp}\n"
            f"[원본] {text_content}\n"
            f"[관찰] {observed}\n"
            f"[해석] {judgment}\n"
            f"[조건체인] {chain_text}\n"
            f"[매매법후보] {method_text}\n"
            f"[비전분석] {provider if provider else 'N/A'}\n"
            f"[검증등급] {등급}\n"
            f"[검증이유] {verification['이유']}"
        ),
        'created_at': datetime.now(timezone.utc).isoformat(),
    }]

    # 문맥은 별도 필드로 저장 (원본 source_chunks에 혼입하지 않음)
    case_context_ref = {
        'source_type': 'case_context',
        'source_id': f'case-context:{export_dom_id}',
        'export_dom_id': export_dom_id,
        'context_text': context_text,
        'nearby_messages': case_context.get('context_messages', []),
        'created_at': datetime.now(timezone.utc).isoformat(),
    }

    # 범용 분석기 구조 분리
    universal = {}
    if analysis and analysis.get('raw'):
        raw_json = None
        json_match = re.search(r'\{.*\}', analysis['raw'], re.DOTALL)
        if json_match:
            try:
                raw_json = json.loads(json_match.group())
            except Exception:
                raw_json = None
        if raw_json:
            universal = {
                'image_classification': raw_json.get('image_classification', {}),
                'image_asset': raw_json.get('image_asset'),
                'context_asset': raw_json.get('context_asset'),
                'final_asset': raw_json.get('final_asset'),
                'asset_confidence': raw_json.get('asset_confidence'),
                'observed_facts': raw_json.get('observed_facts', {}),
                'visual_interpretation': raw_json.get('visual_interpretation'),
                'author_interpretation': raw_json.get('author_interpretation', {}),
                'author_action': raw_json.get('author_action'),
                'condition_chain': raw_json.get('condition_chain', []),
                'uncertainty': raw_json.get('uncertainty', []),
                'confidence_summary': raw_json.get('confidence_summary'),
                'reading_boundary': raw_json.get('reading_boundary'),
            }

    evidence = {
        'observed_facts': observed[:500],
        'author_judgment': judgment[:500],
        'condition_chain': json.loads(chain_text) if isinstance(chain_text, str) and chain_text.startswith('[') else [],
        'universal_analysis': universal,
        'source_document': source_record_id,
        'source_type': get_ssot_loader().get_canonical_source_types().intersection({'telegram'}).pop() or 'telegram',
        'claim_id': f'obs-evidence-{source_record_id}',
        'confidence': 0.5 if 등급 == '정보 부족' else 0.7,
        'analysis_version': analysis.get('version', 'v1') if analysis else 'v1',
        'created_at': datetime.now(timezone.utc).isoformat(),
    }

    concept = {
        'concept_id': concept_id,
        'name': concept_name[:200],
        'definition': concept_def[:1500],
        'domain': 'investment',
        'type': 'observation_candidate',
        'aliases': [export_dom_id, image_path.split('/')[-1]],
        'tags': ['chart', 'trading_method', 'investment', 등급, classification, provider or 'unknown'],
        'source_type': 'telegram',
        'source_chunks': source_chunks,
        'evidence': evidence,
        'relations': [],
        'quality': {
            'confidence': 0.5 if 등급 == '정보 부족' else 0.7,
            'source': 'nas_investment_chart_pipeline',
            'status': 등급,
            'analysis_version': analysis.get('version', 'v1') if analysis else 'v1',
        },
        'created_at': datetime.now(timezone.utc).isoformat(),
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }

    knowledge_object = {
        'object_id': object_id,
        'concept_id': concept_id,
        'name': concept_name[:200],
        'definition': concept_def[:1500],
        'domain': 'investment',
        'type': 'observation_candidate',
        'aliases': [],
        'tags': ['chart', 'trading_method', 'investment', 등급],
        'source_chunks': source_chunks,
        'evidence': evidence,
        'relations': [],
        'quality': {
            'confidence': 0.5 if 등급 == '정보 부족' else 0.7,
            'source': 'nas_investment_chart_pipeline',
            'status': 등급,
            'analysis_version': analysis.get('version', 'v1') if analysis else 'v1',
        },
        'created_at': datetime.now(timezone.utc).isoformat(),
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }

    relations = []
    if asset_concept_id:
        relations.append({
            'relation_id': save_mod.relation_id_from(concept_id, asset_concept_id, 'analyzes_asset'),
            'source_id': concept_id,
            'target_id': asset_concept_id,
            'relation_type': 'analyzes_asset',
            'confidence': 0.8,
            'evidence': evidence,
            'source': 'nas_investment_chart_pipeline',
            'status': 등급,
            'reasons': [f'asset:{asset_concept_id}', f'msg:{message_id}', f'class:{classification}'],
            'created_at': datetime.now(timezone.utc).isoformat(),
        })

    conn = psycopg2.connect(**save_mod.DB_CONFIG)
    try:
        conn.autocommit = False
        save_mod.save_concept(concept)
        save_mod._upsert_knowledge_object(conn, knowledge_object)
        for rel in relations:
            save_mod._upsert_relation(conn, rel)
        conn.commit()
        return {
            'status': PipelineStatus.SUCCESS,
            'concept_id': concept_id,
            '등급': 등급,
            'asset': asset_concept_id,
            'provider': provider,
            'message_id': message_id,
            'source_record_id': source_record_id,
        }
    except Exception as e:
        conn.rollback()
        return {
            'status': PipelineStatus.FAILED,
            'error': str(e),
            'message_id': message_id,
            'source_record_id': source_record_id,
        }
    finally:
        conn.close()


def _msg_id(msg: dict) -> str:
    return msg.get('message_id') or msg.get('export_dom_id') or f"message{msg.get('message_num','')}"


def process_chart_batch(messages: list[dict], limit: int = 208) -> list[dict]:
    media_msgs = [m for m in messages if m.get('media_refs')]
    print(f"미디어 메시지: {len(media_msgs)}개 (처리 한도: {limit})")

    results = []
    processed = 0
    for msg in media_msgs:
        if processed >= limit:
            break
        processed += 1

        img_path = resolve_image_path(msg.get('image_path') or (msg['media_refs'][0] if msg['media_refs'] else ''))
        if not img_path:
            print(f"[{processed}] 제외: 이미지 없음 - {_msg_id(msg)}")
            results.append({
                'message_id': _msg_id(msg),
                '상태': '제외',
                '사유': '이미지 없음',
                '등급': '-',
            })
            continue

        # 자산: 이미지/문맥 통합 식별 (미확정이어도 제외하지 않음)
        text_tickers = extract_tickers(msg['text']) if msg.get('text') else []
        context_assets = text_tickers[:3] if text_tickers else []
        asset_concept_id = None

        if text_tickers:
            for t in text_tickers:
                asset_name = TICKER_MAP.get(t, t)
                cid = save_mod.concept_id_from(asset_name)
                conn = psycopg2.connect(**save_mod.DB_CONFIG)
                try:
                    cur = conn.cursor()
                    cur.execute('SELECT concept_id FROM concepts WHERE concept_id = %s', (cid,))
                    existing = cur.fetchone()
                    cur.close()
                    if not existing:
                        save_mod.save_concept({
                            'concept_id': cid,
                            'name': asset_name[:200],
                            'definition': f'투자 자산: {asset_name}',
                            'domain': 'investment',
                            'type': 'asset',
                            'aliases': [t],
                            'tags': ['asset', 'investment'],
                            'source_type': get_ssot_loader().get_canonical_source_types().intersection({'telegram'}).pop() or 'telegram',
                            'source_chunks': [{'text': msg['text'][:500], 'message_id': _msg_id(msg), 'document_id': _file_hash(str(HTML_PATH))}],
                            'evidence': [],
                            'relations': [],
                            'quality': {},
                            'created_at': datetime.now(timezone.utc).isoformat(),
                            'updated_at': datetime.now(timezone.utc).isoformat(),
                        })
                    asset_concept_id = cid
                finally:
                    conn.close()

        # 자산 미확정이어도 계속 처리 (Vision이 이미지에서 식별 가능)

        # LLM 비전 분석
        print(f"[{processed}] 분석 중: {img_path.name} | 자산={asset_concept_id or '미확정'}...")
        channel_name_for_prompt = msg.get('channel_id') or msg.get('channel') or None
        analysis = analyze_image_llm(img_path, msg['text'], context_assets=context_assets, channel_name=channel_name_for_prompt)
        provider = analysis.get('provider', '') if analysis else ''

        # 사례 문맥 구성
        case_context = build_case_context(messages, msg, window=3)
        case_context['context_assets'] = context_assets
        case_context['source_file'] = str(HTML_PATH)

        # 3등급 검증 + 자산/시간주기 게이트
        verification = None
        if analysis:
            raw = analysis.get('raw', '')
            json_match = re.search(r'\{.*\}', raw, re.DOTALL)
            tm_text = ''
            entry_text = ''
            if json_match:
                try:
                    structured = json.loads(json_match.group())
                    tm = structured.get('trading_method_candidate', {})
                    tm_text = json.dumps(tm, ensure_ascii=False)
                    entry_text = tm.get('entry', '') or ''
                except Exception:
                    structured = {}
            else:
                structured = {}

            if structured:
                chart_asset = structured.get('asset')
                chart_timeframe = structured.get('timeframe')
                text_tickers = extract_tickers(msg['text'])
                text_timeframe = extract_timeframe(msg['text'])
                text_asset = text_tickers[0] if text_tickers else None

                if not _loose_asset_match(text_asset, chart_asset):
                    verification = {
                        '등급': '정보 부족',
                        '행동': None,
                        '채운_항목': 0,
                        '통과': [],
                        '실패': ['자산 불일치'],
                        '이유': f"원문 자산({text_asset})과 차트 자산({chart_asset})이 불일치",
                    }
                elif text_timeframe and chart_timeframe and text_timeframe != chart_timeframe:
                    verification = {
                        '등급': '정보 부족',
                        '행동': None,
                        '채운_항목': 0,
                        '통과': [],
                        '실패': ['시간주기 불일치'],
                        '이유': f"원문 시간주기({text_timeframe})와 차트 시간주기({chart_timeframe})가 불일치",
                    }

            if verification is None:
                verification = verify_candidate(
                    f"관찰: {structured.get('observed_facts', '')}\n"
                    f"해석: {structured.get('author_interpretation', '')}\n"
                    f"매매법 후보: {tm_text}",
                    entry_text,
                )
        else:
            verification = {
                '등급': '정보 부족',
                '행동': None,
                '채운_항목': 0,
                '통과': [],
                '실패': ['비전 분석 실패'],
                '이유': 'LLM 분석 실패',
            }

        # 관찰 후보 저장
        image_classification = 'unknown'
        if analysis and analysis.get('raw'):
            raw_json = None
            json_match = re.search(r'\{.*\}', analysis['raw'], re.DOTALL)
            if json_match:
                try:
                    raw_json = json.loads(json_match.group())
                    image_classification = raw_json.get('image_classification', {}).get('category', 'unknown')
                except Exception:
                    pass

        # 차트 특징 실데이터 검증: chart 분류라도 관찰 데이터가 없으면 unknown으로 강등
        if image_classification == 'chart' and raw_json:
            obs = raw_json.get('observed_facts', {})
            chart_signals = [
                obs.get('chart_type'),
                obs.get('last_price'),
                obs.get('visible_price_range'),
                obs.get('support'),
                obs.get('resistance'),
                obs.get('trend'),
                obs.get('recent_high'),
                obs.get('recent_low'),
                obs.get('patterns'),
            ]
            has_signal = any(
                (isinstance(v, str) and v and v != '확인 불가')
                or (isinstance(v, list) and len(v) > 0)
                or (isinstance(v, dict) and any(vv is not None for vv in v.values()))
                for v in chart_signals
            )
            if not has_signal:
                image_classification = 'unknown'

        # 학습 제외 게이트: 일반/불확실 이미지는 5435에 저장하지 않고 결과만 기록
        if image_classification in ('general', 'unknown'):
            verification = {
                '등급': '정보 부족',
                '행동': None,
                '채운_항목': 0,
                '통과': [],
                '실패': ['학습 제외'],
                '이유': f'이미지가 {image_classification}로 분류되어 투자 학습 대상이 아님',
            }
            results.append({
                'message_id': _msg_id(msg),
                '상태': '제외',
                '등급': '-',
                '자산': asset_concept_id,
                '제공자': provider,
                '사유': verification['이유'],
                'vision_classification': image_classification,
            })
            continue

        result = save_observation_candidate(
            message_id=_msg_id(msg),
            image_path=str(img_path),
            text_content=msg['text'],
            analysis=analysis,
            asset_concept_id=asset_concept_id,
            case_context=case_context,
            classification=image_classification,
            provider=provider,
            verification=verification,
        )

        등급 = result.get('등급', '-')
        상태 = result.get('상태') or result.get('status') or '-'
        if 상태 == PipelineStatus.SUCCESS:
            print(f"[{processed}] 저장 완료: {_msg_id(msg)} | 등급={등급} | 분류={image_classification}")
        else:
            print(f"[{processed}] 저장 실패: {_msg_id(msg)} | {result.get('error', '?')}")

        results.append({
            'message_id': _msg_id(msg),
            '상태': 상태,
            '등급': 등급,
            '자산': asset_concept_id,
            '제공자': provider,
            '사유': result.get('error', ''),
            'vision_classification': image_classification,
        })

    return results


def process_text_only_batch(messages: list[dict]) -> list[dict]:
    """텍스트만 있는 메시지를 telegram_message 구조로 저장."""
    source_file = str(HTML_PATH)
    source_hash = _file_hash(source_file)
    results = []

    for msg in messages:
        message_id = msg.get('message_id', '')
        msg_num = msg.get('message_num', '')
        text = (msg.get('text') or '').strip()
        timestamp = msg.get('timestamp') or ''
        channel = msg.get('channel') or 'Nothing coin'

        # source_record_id: tg-export:{file_hash}:message{N}
        source_record_id = make_source_record_id(source_file, f'message{msg_num}') if msg_num else None

        # 중복 확인: source_record_id 유니크
        if msg_num:
            conn = psycopg2.connect(**save_mod.DB_CONFIG)
            try:
                cur = conn.cursor()
                cur.execute(
                    """SELECT concept_id FROM concepts 
                       WHERE type = 'telegram_message'
                         AND source_chunks::jsonb @> %s::jsonb""",
                    (json.dumps([{'source_record_id': source_record_id}]),)
                )
                existing = cur.fetchone()
                if existing:
                    results.append({
                        'message_id': message_id,
                        'concept_id': existing[0],
                        '상태': '중복',
                        '사유': '이미 저장됨',
                        '등급': '-',
                    })
                    continue
            finally:
                conn.close()

        # 원본 텔레그램 메시지는 concepts에 저장하지 않음.
        # source_chunks에 원본 위치가 보존되어 있으므로 필요시 원본 보존 경로만 사용한다.
        results.append({
            'message_id': message_id,
            'concept_id': None,
            '상태': 'skipped_raw_message',
            '사유': '원본 메시지는 concepts에 저장하지 않음',
            '등급': '-',
        })

    return results


def report_results(all_results: list[dict], image_results: list[dict], text_results: list[dict], no_text_results: list[dict]) -> None:
    """전체/이미지/텍스트/보류 결과를 구분하여 보고."""
    image_total = len(image_results)
    text_total = len(text_results)
    no_text_total = len(no_text_results)
    total = len(all_results)

    # 1. 전체 처리 수
    saved = sum(1 for r in all_results if r['상태'] == 'saved')
    skipped = sum(1 for r in all_results if r['상태'] == '제외')
    failed = sum(1 for r in all_results if r['상태'] == 'error')
    duplicate = sum(1 for r in all_results if r['상태'] == '중복')
    partial = sum(1 for r in all_results if r.get('등급') == '부분 지식' or r.get('상태') == 'partial')

    image_saved = sum(1 for r in image_results if r['상태'] == 'saved')
    text_saved = sum(1 for r in text_results if r['상태'] == 'saved')

    # 2~4. 등급별 수
    validated = sum(1 for r in all_results if r.get('등급') == '검증됨')
    partial = sum(1 for r in all_results if r.get('등급') == '부분 지식')
    insufficient = sum(1 for r in all_results if r.get('등급') == '정보 부족')
    no_asset = sum(1 for r in all_results if r.get('사유') == '자산 미확정')
    no_text = sum(1 for r in all_results if r.get('사유') == '텍스트 없음')

    print('\n' + '='*70)
    print('전체 배치 결과')
    print('='*70)
    print(f'1. 전체 처리: {total}개')
    print(f'   이미지 있음: {image_total}개')
    print(f'   텍스트 전용: {text_total}개')
    print(f'   텍스트 없음: {no_text_total}개')
    print(f'2. 저장 완료: {saved}개 (이미지 {image_saved} + 텍스트 {text_saved})')
    print(f'3. 중복: {duplicate}개')
    print(f'4. 실패: {failed}개')
    print(f'5. 보류: {no_text_total}개 (텍스트 없음)')
    print(f'6. 검증됨: {validated}개')
    print(f'7. 부분 지식: {partial}개')
    print(f'8. 정보 부족: {insufficient}개')

    # 7. 등급별 사례
    print('\n--- 등급별 사례 ---')
    for status in ['saved', '중복', '보류']:
        samples = [r for r in all_results if r.get('상태') == status][:3]
        count = sum(1 for r in all_results if r.get('상태') == status)
        print(f'\n[{status}] {count}개')
        for s in samples:
            print(f"  {s['message_id']} | {s.get('사유', '')[:40]}")

    # 8. 역추적 확인
    print('\n--- 역추적 확인 ---')
    try:
        conn = psycopg2.connect(**save_mod.DB_CONFIG)
    except Exception as e:
        print(f'  DB 연결 실패: {e}')
        return
    try:
        saved_ids = [r['message_id'] for r in all_results if r['상태'] == 'saved']
        if saved_ids:
            sample_ids = saved_ids[:3]
            cur = conn.cursor()
            for sample_id in sample_ids:
                cur.execute('''
                    SELECT c.concept_id, c.name, c.type, c.quality,
                           o.object_id, o.type as obj_type,
                           r.relation_type, r.target_id
                    FROM concepts c
                    LEFT JOIN knowledge_objects o ON o.concept_id = c.concept_id
                    LEFT JOIN relations r ON r.source_id = c.concept_id
                    WHERE c.concept_id = %s
                ''', (sample_id,))
                rows = cur.fetchall()
                if rows:
                    print(f'  {sample_id}:')
                    for row in rows[:3]:
                        print(f"    {row[0][:30]} | {row[1][:40]} | {row[2]}")
            else:
                print('  저장된 concept 없음')
        else:
            print('  저장된 결과 없음')
    finally:
        conn.close()

    # 9. 이상 징후
    print('\n--- 이상 징후 ---')
    if duplicate > 0:
        print(f'  정보: 중복 {duplicate}개 — 이미 저장된 메시지')
    if no_text > 0:
        print(f'  정보: 텍스트 없음 {no_text}개 — 보류됨')
    print('  기준 변경 필요: 위 경고가 없으면 현재 기준 유지')


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Telegram export learning pipeline')
    parser.add_argument('--channel', default='01', help='Channel ID in canonical_paths, default=01')
    parser.add_argument('--limit', type=int, default=208, help='Image batch limit')
    args = parser.parse_args()

    channel_id = args.channel
    html_path = get_channel_html(channel_id)
    chatexport_dir = get_channel_dir(channel_id)
    if not html_path or not html_path.exists() or not chatexport_dir:
        print(f'FAIL: channel {channel_id} not found or missing messages.html')
        raise SystemExit(1)

    print('='*70)
    print(f'투자자료 이미지 {args.limit}개 Chart 배치 파이프라인: channel={channel_id}')
    print('='*70)

    # 1. ChatExport 파싱
    print(f'\nChatExport 파싱: {html_path}')
    messages = parse_chatexport(html_path)
    print(f'전체 이미지 메시지: {len(messages)}')

    class_counts = Counter(m['classification'] for m in messages)
    print(f'분류: {dict(class_counts)}')

    # 2. 메시지 분기: 이미지 있음 / 텍스트 전용 / 텍스트 없음
    media_msgs = [m for m in messages if m.get('media_refs')]
    text_only_msgs = [m for m in messages if not m.get('media_refs') and m.get('text')]
    no_text_msgs = [m for m in messages if not m.get('media_refs') and not m.get('text')]

    print(f'\n이미지 있음: {len(media_msgs)}건')
    print(f'텍스트 전용: {len(text_only_msgs)}건')
    print(f'텍스트 없음: {len(no_text_msgs)}건')

    # 3. 이미지 배치 처리
    print(f'\nChart 배치 처리 시작...')
    image_results = process_chart_batch(media_msgs, limit=args.limit)

    # 4. 텍스트 전용 메시지 저장
    print(f'\n텍스트 전용 메시지 저장 시작...')
    text_results = process_text_only_batch(text_only_msgs)

    # 5. 텍스트 없음 메시지 결과 기록
    no_text_results = []
    for msg in no_text_msgs:
        no_text_results.append({
            'message_id': _msg_id(msg),
            '상태': '보류',
            '사유': '텍스트 없음',
            '등급': '-',
        })

    # 6. 전체 결과 합치기
    all_results = image_results + text_results + no_text_results

    # 7. 전체 결과 보고
    report_results(all_results, image_results, text_results, no_text_results)

    print('\n완료.')


if __name__ == '__main__':
    main()