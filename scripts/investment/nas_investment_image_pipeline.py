#!/usr/bin/env python3
"""
투자 차트 이미지 330개 Mixed 배치 파이프라인.

역할: NAS Telegram 채널 01 혼합 이미지 → 관찰 후보 생성 → 5435 저장.
저장 대상: 5435 personalos
  - concepts (type=observation_candidate)
  - knowledge_objects (type=observation_candidate)
  - relations (source=nas_investment_image_pipeline, relation_type=analyzes_asset)

원본 추적: source_record_id = tg-export:<file_hash>:<export_dom_id>
"""
import os, sys, json, base64, re, time, hashlib
from pathlib import Path
from datetime import datetime, timezone
from collections import Counter

import os
HERMES_HOME = os.environ.get("HERMES_HOME", "/home/fred9303/.hermes")
if HERMES_HOME not in sys.path:
    sys.path.insert(0, HERMES_HOME)
if os.path.join(HERMES_HOME, 'libs', 'core') not in sys.path:
    sys.path.insert(0, os.path.join(HERMES_HOME, 'libs', 'core'))

from libs.core.db_config import get_knowledge_db_config  # noqa: E402
from libs.core.pipeline_status import PipelineStatus  # noqa: E402
from libs.core.ssot_loader import get_ssot_loader  # noqa: E402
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
from libs.core.asset_mapper import AssetMapper, TICKER_MAP
asset_mapper = AssetMapper()

import importlib.util
spec = importlib.util.spec_from_file_location('save_to_5435', '/home/fred9303/.hermes/scripts/knowledge_base/save_to_5435.py')
save_mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(save_mod)

from chatexport_common_parser import extract_tickers, extract_timeframe, _loose_asset_match, _file_hash, make_source_record_id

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
    raw_messages = _parse(html_path)
    # 기존 호환 필드 보정
    for m in raw_messages:
        m.setdefault('source_file', str(html_path))
        m.setdefault('telegram_message_id', None)
        m.setdefault('channel_id', None)
        # image_path 호환 필드: 첫 번째 미디어를 기본 이미지 경로로 사용
        media_refs = m.get('media_refs', [])
        if media_refs:
            m.setdefault('image_path', str(html_path.parent / media_refs[0]))
        else:
            m.setdefault('image_path', None)
    return raw_messages



def extract_original_text_from_source_chunks(source_chunks):
    """source_chunks에서 원본 Telegram 텍스트를 추출한다."""
    if not source_chunks:
        return ''
    
    # 리스트인 경우
    if isinstance(source_chunks, list):
        for chunk in source_chunks:
            if isinstance(chunk, dict):
                text = chunk.get('text', '')
                break
    # 딕셔너리인 경우
    elif isinstance(source_chunks, dict):
        text = source_chunks.get('text', '')
    else:
        return ''
    
    if not text:
        return ''
    
    # [원본] 섹션 추출
    match = re.search(r'\[원본\]\s*(.+?)(?:\n\[|$)', text, re.DOTALL)
    if match:
        return match.group(1).strip()
    
    # [해설] 섹션 추출 (fallback)
    match = re.search(r'\[해설\]\s*(.+?)(?:\n\[|$)', text, re.DOTALL)
    if match:
        return match.group(1).strip()
    
    # [해설] 섹션 추출 (fallback)
    match = re.search(r'\[해설\]\s*(.+?)(?:\n\[|$)', text, re.DOTALL)
    if match:
        return match.group(1).strip()
    
    return ''


def resolve_image_path(img_rel: str) -> Path | None:
    candidates = [
        CHATEXPORT_DIR / img_rel,
        NAS_ROOT / img_rel,
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def analyze_image_llm(image_path: Path, text_content: str) -> dict | None:
    prompt = f"""당신은 투자 차트 이미지를 구조화하는 시스템입니다.
텍스트 본문: {text_content[:200]}

다음 JSON만 출력하세요.
- 이미지에서 직접 확인 가능한 정보만 추출하세요.
- 차트에 자산 심볼/티커가 표시되어 있으면 asset에 적으세요.
- 차트 기간이 보이면 timeframe에 적으세요.
- 지표, 패턴, 거래량 특징이 보이면 각 배열에 추가하세요.
- 정말 확인 불가한 항목만 null 또는 빈 값으로 두세요.
- JSON 외의 텍스트는 출력하지 마세요.

{{
  "observed_facts": {{
    "asset": null,
    "timeframe": null,
    "price_levels": [],
    "chart_structures": [],
    "indicators": [],
    "candle_patterns": [],
    "volume_profile": null
  }},
  "author_judgment": {{
    "bias": null,
    "entry_intent": null,
    "add_position_intent": null,
    "direction_change": null,
    "risk_management": null,
    "invalidation": null,
    "target": null
  }},
  "condition_chain": [],
  "asset": null,
  "timeframe": null
}}"""

    mime = 'image/jpeg'
    if image_path.suffix.lower() == '.png':
        mime = 'image/png'
    b64 = base64.b64encode(image_path.read_bytes()).decode('ascii')

    # Centralized LLM routing via dispatcher
    from libs.core.llm_endpoint import dispatcher
    import asyncio

    async def _run_dispatcher():
        return await dispatcher.call(
            task_type="investment_image",
            prompt=prompt,
            data={"image_path": str(image_path), "text_content": text_content},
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
        return {"raw": content, "provider": "dispatcher"}
    except Exception:
        return None


def _direct_fallback(payload: dict) -> dict | None:
    """Fallback removed: all routing must go through central dispatcher."""
    return None


def build_case_context(messages: list[dict], target_msg: dict, window: int = 3) -> dict:
    target_num = target_msg['message_num']
    nearby = []
    for m in messages:
        if abs(m['message_num'] - target_num) <= window:
            nearby.append(m)
    nearby_sorted = sorted(nearby, key=lambda x: x['message_num'])
    return {
        'target_id': target_msg.get('export_dom_id', ''),
        'target_num': target_num,
        'timestamp': target_msg.get('timestamp', ''),
        'classification': target_msg.get('classification', ''),
        'export_dom_id': target_msg.get('export_dom_id', ''),
        'telegram_message_id': target_msg.get('telegram_message_id'),
        'channel_id': target_msg.get('channel_id'),
        'source_file': target_msg.get('source_file', ''),
        'context_messages': [
            {
                'message_id': m.get('export_dom_id', ''),
                'timestamp': m.get('timestamp', ''),
                'text': m['text'][:120],
                'classification': m['classification'],
            }
            for m in nearby_sorted
        ],
    }


from verify_candidates import verify_candidate


# ─── 저장 함수 ───

def validate_trading_method_fields(tm: dict) -> dict:
    """trading_method_candidate 필드 의미 검증. CON-4144 문제 차단."""
    if not tm or not isinstance(tm, dict):
        return {"valid": True, "action": "none"}
    
    entry = (tm.get('entry') or '').strip()
    if not entry:
        return {"valid": True, "action": "none"}
    
    geo_macro_news = ['미국-이란', '갈등', '악재', '호재', '뉴스', '기사', '발표', '회의', '선거', '정치', '경제지표', '인플레이션', '금리']
    entry_actions = ['진입', '잡기', '비중', 'position', 'open', '매수', '매도', '롱', '숏', '관점', '홀딩', '대응', '확인', '지켜']
    
    has_geo_macro = any(kw in entry for kw in geo_macro_news)
    has_action = any(kw in entry for kw in entry_actions)
    
    if has_geo_macro and not has_action:
        return {
            "valid": False,
            "reason": "entry에 geopolitcal/macro 내용이 진입 행동 없이 삽입",
            "field": "entry",
            "value": entry[:80],
            "action": "clear_field"
        }
    
    return {"valid": True, "action": "none"}



def _validate_no_placeholders(structured: dict) -> list[str]:
    """LLM 출력에서 프롬프트 플레이스홀더가 남아있지 않은지 검증한다."""
    placeholders = [
        '(원문에 있는 경우만)',
        '(원문에 명시된 경우만)',
        '진입 의도',
        '비중 추가/분할 진입 의도',
        '방향 전환 여부',
        '무효화 조건',
        '목표',
        '리스크 행동',
        '행동',
        '조건',
    ]
    
    hits = []
    raw = json.dumps(structured, ensure_ascii=False)
    for ph in placeholders:
        if ph in raw:
            hits.append(ph)
    return hits

def save_observation_candidate(
    export_dom_id: str,
    image_path: str,
    text_content: str,
    analysis: dict | None,
    asset_concept_id: str,
    case_context: dict,
    classification: str,
    provider: str,
    verification: dict,
) -> dict:
    message_id = export_dom_id
    concept_name = f"[관찰 후보] {export_dom_id}"
    
    raw = analysis.get('raw', '') if analysis else ''
    structured = {}
    if raw:
        start = raw.find('{')
        if start != -1:
            depth = 0
            for i in range(start, len(raw)):
                if raw[i] == '{':
                    depth += 1
                elif raw[i] == '}':
                    depth -= 1
                    if depth == 0:
                        json_str = raw[start:i+1]
                        json_str = re.sub(r'(\d),(\d{3})', r'\1\2', json_str)
                        try:
                            structured = json.loads(json_str)
                        except Exception:
                            structured = {}
                        break
    
    # 후처리 방어 검증: 프롬프트 플레이스홀더 차단
    if structured:
        hits = _validate_no_placeholders(structured)
        if hits:
            return {
                'status': PipelineStatus.PARTIAL,
                'error': f'placeholder_detected: {hits}',
                'message_id': message_id,
            }

    # ── 저장 경계: 원본 주소 검증 ──
    source_file = case_context.get('source_file', '')
    export_dom_id = case_context.get('export_dom_id', export_dom_id)
    if not source_file or not export_dom_id:
        return {
            'status': PipelineStatus.PARTIAL,
            'error': f'missing_source_info: source_file={bool(source_file)}, export_dom_id={bool(export_dom_id)}',
            'message_id': message_id,
        }

    # source_record_id 생성 및 재검증

    # === SAVE PATH ===
    # DB: 5435 personalos
    # 테이블: concepts, knowledge_objects, relations
    # concept type: observation_candidate
    # relation source: nas_investment_image_pipeline
    # relation type: analyzes_asset (자산 연결 시)
    # =================

    source_record_id = make_source_record_id(source_file, export_dom_id)
    if not source_record_id:
        return {
            'status': PipelineStatus.FAILED,
            'error': 'invalid_source_record_id',
            'message_id': message_id,
        }

    # 생성된 source_record_id가 입력과 일치하는지 재계산 검증
    expected_srid = make_source_record_id(source_file, export_dom_id)
    if source_record_id != expected_srid:
        return {
            'status': PipelineStatus.FAILED,
            'error': 'source_record_id_mismatch',
            'message_id': message_id,
        }

    concept_id = save_mod.concept_id_from(concept_name)
    object_id = save_mod.object_id_from(concept_id)



    # 정본 규격: observed_facts/author_judgment/condition_chain 분리
    raw_observed = structured.get('observed_facts', {})
    raw_judgment = structured.get('author_judgment', {})
    raw_chain = structured.get('condition_chain', [])
    
    if isinstance(raw_observed, dict):
        observed = json.dumps(raw_observed, ensure_ascii=False)[:500]
    else:
        observed = str(raw_observed)[:500]
    
    if isinstance(raw_judgment, dict):
        judgment_text = json.dumps(raw_judgment, ensure_ascii=False)[:500]
    else:
        judgment_text = str(raw_judgment)[:500]
    
    if isinstance(raw_chain, list):
        chain_text = json.dumps(raw_chain, ensure_ascii=False)[:500]
    else:
        chain_text = str(raw_chain)[:500]
    
    # 기존 호환성: author_interpretation도 유지
    interpretation = structured.get('author_interpretation', judgment_text)[:500]
    tm = structured.get('trading_method_candidate', {})
    # 필드 의미 검증 (CON-4144 재발 방지)
    if tm:
        vresult = validate_trading_method_fields(tm)
        if not vresult.get('valid'):
            offending_field = vresult.get('field', 'entry')
            tm[offending_field] = ''  # 잘못된 필드 비우기
    method_text = json.dumps(tm, ensure_ascii=False) if tm else ''

    등급 = verification['등급']
    concept_def = (
        f"[원본 해설]\n"
        f"{text_content}\n"
        f"\n[구조화]\n"
        f"상태: {등급}\n"
        f"관찰: {observed}\n"
        f"해석: {interpretation}\n"
        f"매매법 후보: {method_text}\n"
        f"검증: {verification['이유']}"
    )

    context_text = json.dumps(case_context, ensure_ascii=False)[:500]
    export_dom_id = case_context.get('export_dom_id', '')
    source_file = case_context.get('source_file', '')
    timestamp = case_context.get('timestamp', '')
    telegram_message_id = case_context.get('telegram_message_id')
    channel_id = case_context.get('channel_id')
    
    # source_record_id: Hermes 내부 고유 원본 식별자
    source_record_id = make_source_record_id(source_file, export_dom_id)
    
    # === SAVE PATH ===
    # DB: 5435 personalos
    # 테이블: concepts, knowledge_objects, relations
    # concept type: observation_candidate
    # relation source: nas_investment_image_pipeline
    # relation type: analyzes_asset (자산 연결 시)
    # =================
    
    # content_hash: 원문 + 미디어 해시
    content_hash_input = f'{text_content}|{image_path}|{timestamp}'
    content_hash = hashlib.sha256(content_hash_input.encode()).hexdigest()[:16]
    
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
            f"[해석] {interpretation}\n"
            f"[사례문맥] {context_text}\n"
            f"[비전분석] {provider if provider else 'N/A'}\n"
            f"[검증등급] {등급}\n"
            f"[검증이유] {verification['이유']}"
        ),
        'created_at': datetime.now(timezone.utc).isoformat(),
    }]

    # 정규화된 단일 object 형태로 저장 (object/array 혼재 해소)
    evidence = {
        'observed_facts': observed[:500],
        'author_judgment': judgment_text[:500],
        'condition_chain': json.loads(chain_text) if isinstance(chain_text, str) and chain_text.startswith('[') else [],
        'source_document': source_record_id,
        'source_type': get_ssot_loader().get_canonical_source_types().intersection({'telegram'}).pop() or 'telegram',
        'claim_id': f'obs-evidence-{source_record_id}',
        'confidence': 0.5 if 등급 == '정보 부족' else 0.7,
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
        'source_type': get_ssot_loader().get_canonical_source_types().intersection({'telegram'}).pop() or 'telegram',
        'source_chunks': source_chunks,
        'evidence': evidence,
        'relations': [],
        'quality': {
            'confidence': 0.5 if 등급 == '정보 부족' else 0.7,
            'source': 'original_nas',
            'status': 등급,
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
            'source': 'original_nas',
            'status': 등급,
        },
        'created_at': datetime.now(timezone.utc).isoformat(),
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }

    relations = []
    canonical_relation_status = 'candidate' if 등급 == '정보 부족' else 'active'
    if asset_concept_id:
        relations.append({
            'relation_id': save_mod.relation_id_from(concept_id, asset_concept_id, 'analyzes_asset'),
            'source_id': concept_id,
            'target_id': asset_concept_id,
            'relation_type': 'analyzes_asset',
            'confidence': 0.8,
            'evidence': evidence,
            'source': 'original_nas',
            'status': canonical_relation_status,
            'reasons': [f'asset:{asset_concept_id}', f'msg:{export_dom_id}', f'class:{classification}', f'grade:{등급}'],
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


def process_mixed_batch(messages: list[dict], limit: int = 330) -> list[dict]:
    mixed_msgs = [m for m in messages if m['classification'] == 'mixed']
    print(f"Mixed 메시지: {len(mixed_msgs)}개 (처리 한도: {limit})")

    results = []
    processed = 0
    for msg in mixed_msgs:
        if processed >= limit:
            break
        processed += 1

        img_rel = msg.get('image_path')
        if not img_rel:
            print(f"[{processed}] 제외: 이미지 경로 없음 - {msg.get('export_dom_id', '?')}")
            results.append({
                'export_dom_id': msg.get('export_dom_id', ''),
                'status': PipelineStatus.FAILED,
                '사유': '이미지 경로 없음',
                '등급': '-',
            })
            continue

        img_path = resolve_image_path(img_rel)
        if not img_path:
            print(f"[{processed}] 제외: 이미지 없음 - {msg.get('export_dom_id', '?')}")
            results.append({
                'export_dom_id': msg.get('export_dom_id', ''),
                'status': PipelineStatus.FAILED,
                '사유': '이미지 없음',
                '등급': '-',
            })
            continue

        tickers = extract_tickers(msg['text'])
        if not tickers:
            print(f"[{processed}] 제외: 자산 미확정 - {msg.get('export_dom_id', '?')}")
            results.append({
                'export_dom_id': msg.get('export_dom_id', ''),
                'status': PipelineStatus.FAILED,
                '사유': '자산 미확정',
                '등급': '-',
            })
            continue

        # 자산 concept 생성/확인
        asset_concept_id = None
        for t in tickers:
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
                        'source_chunks': [{'text': msg.get('text', '')[:500], 'message_id': msg.get('message_id'), 'document_id': msg.get('document_id')}],
                        'evidence': [],
                        'relations': [],
                        'quality': {},
                        'created_at': datetime.now(timezone.utc).isoformat(),
                        'updated_at': datetime.now(timezone.utc).isoformat(),
                    })
                asset_concept_id = cid
            finally:
                conn.close()

        if not asset_concept_id:
            print(f"[{processed}] 제외: 자산 생성 실패 - {msg.get('export_dom_id', '?')}")
            results.append({
                'export_dom_id': msg.get('export_dom_id', ''),
                '상태': '제외',
                '사유': '자산 생성 실패',
                '등급': '-',
            })
            continue

        # LLM 비전 분석
        print(f"[{processed}] 분석 중: {img_path.name} | 자산={asset_concept_id[:20]}... | msg={msg.get('export_dom_id', '?')}")
        analysis = analyze_image_llm(img_path, msg['text'])
        provider = analysis.get('provider', '') if analysis else ''

        # 사례 문맥 구성
        case_context = build_case_context(messages, msg, window=3)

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
                chart_asset = structured.get('asset') or structured.get('observed_facts', {}).get('asset')
                chart_timeframe = structured.get('timeframe') or structured.get('observed_facts', {}).get('timeframe')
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
                    f"해석: {structured.get('author_judgment', '')}\n"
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
        result = save_observation_candidate(
            export_dom_id=msg.get('export_dom_id', ''),
            image_path=str(img_path),
            text_content=msg['text'],
            analysis=analysis,
            asset_concept_id=asset_concept_id,
            case_context=case_context,
            classification='mixed',
            provider=provider,
            verification=verification,
        )

        등급 = result.get('등급', '-')
        if result['status'] == PipelineStatus.SUCCESS:
            print(f"[{processed}] 저장 완료: {msg.get('export_dom_id', '?')} | 등급={등급}")
        else:
            print(f"[{processed}] 저장 실패: {msg.get('export_dom_id', '?')} | {result.get('error', '?')}")

        results.append({
            'export_dom_id': msg.get('export_dom_id', ''),
            'status': result['status'],
            '등급': 등급,
            '자산': asset_concept_id,
            '제공자': provider,
            '사유': result.get('error', ''),
        })

    return results


def report_results(results: list[dict]) -> None:
    # 1. 전체 처리 수
    total = len(results)
    saved = sum(1 for r in results if r.get('status') == PipelineStatus.SUCCESS)
    skipped = sum(1 for r in results if r.get('status') == PipelineStatus.FAILED and r.get('사유') in ('자산 미확정', '이미지 없음', '이미지 경로 없음'))
    failed = sum(1 for r in results if r.get('status') == PipelineStatus.FAILED and r.get('사유') not in ('자산 미확정', '이미지 없음', '이미지 경로 없음'))

    # 2~4. 등급별 수
    validated = sum(1 for r in results if r.get('등급') == '검증됨')
    partial = sum(1 for r in results if r.get('등급') == '부분 지식')
    insufficient = sum(1 for r in results if r.get('등급') == '정보 부족')
    no_asset = sum(1 for r in results if r.get('사유') == '자산 미확정')
    no_image = sum(1 for r in results if r.get('사유') in ('이미지 없음', '이미지 경로 없음'))

    print('\n' + '='*70)
    print('Mixed 배치 결과')
    print('='*70)
    print(f'1. 전체 처리: {total}개')
    print(f'2. 검증됨: {validated}개')
    print(f'3. 부분 지식: {partial}개')
    print(f'4. 정보 부족: {insufficient}개')
    print(f'5. 실패: {failed}개')
    print(f'6. 자산 미확정: {no_asset}개')
    print(f'7. 이미지 없음: {no_image}개')
    print(f'8. 제외 기타: {skipped - no_asset - no_image}개')

    # 7. 등급별 사례
    print('\n--- 등급별 사례 ---')
    for 등급 in ['검증됨', '부분 지식', '정보 부족']:
        samples = [r for r in results if r.get('등급') == 등급][:3]
        count = len([r for r in results if r.get('등급') == 등급])
        print(f'\n[{등급}] {count}개')
        for s in samples:
            print(f"  {s.get('export_dom_id', '?')} | {s.get('자산', '?')}... | {s.get('제공자', '?')}")

    # 8. 이상 징후
    print('\n--- 이상 징후 ---')
    if validated > 10:
        print(f'  경고: 검증됨 {validated}개 — 승격 기준이 너무 느슨한지 확인 필요')
    if partial > total * 0.8:
        print(f'  정보: 부분 지식 비율 {partial/total*100:.0f}% — 정상 범위 (진입 사례 부족)')
    if insufficient < total * 0.1:
        print(f'  정보: 정보 부족 비율 {insufficient/total*100:.0f}% — 낮은 편')
    if no_asset > total * 0.3:
        print(f'  경고: 자산 미확정 {no_asset}개 — asset_mapper 확장 필요')
    print('  기준 변경 필요: 위 경고가 없으면 현재 기준 유지')


def main():
    print('='*70)
    print('투자자료 이미지 330개 Mixed 배치 파이프라인')
    print('='*70)

    # 1. ChatExport 파싱
    print(f'\nChatExport 파싱: {HTML_PATH}')
    messages = parse_chatexport(HTML_PATH)
    print(f'전체 이미지 메시지: {len(messages)}')

    class_counts = Counter(m['classification'] for m in messages)
    print(f'분류: {dict(class_counts)}')

    # 2. Mixed 330개 처리
    print(f'\nMixed 배치 처리 시작...')
    results = process_mixed_batch(messages, limit=330)

    # 3. 결과 보고
    report_results(results)

    print('\n완료.')


if __name__ == '__main__':
    main()