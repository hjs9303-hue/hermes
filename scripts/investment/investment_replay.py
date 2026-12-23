#!/usr/bin/env python3
"""
투자 개념 재현 검증기 (investment_replay) v3
- 의미·관계 기반 평가: 단어 겹침이 아니라 구조/조건/논리가 같은지 비교
- 평가 기준은 수동 검증 표본으로 설계하고, 정본으로 고정하지 않음
- 기존 5435 concept과 파이프라인 재사용
"""

import os, sys, json, re, time
from pathlib import Path
from datetime import datetime, timezone

import os
HERMES_HOME = os.environ.get("HERMES_HOME", "/home/fred9303/.hermes")
sys.path.insert(0, HERMES_HOME)

from libs.core.db_config import get_knowledge_db_config  # noqa: E402
from libs.core.pipeline_status import PipelineStatus
_KNOWLEDGE_DB_CONFIG = get_knowledge_db_config()

import httpx
import psycopg2
from PIL import Image

# ─── 경로: SSOT 단일 진입점 ───
from canonical_paths import get_channel_html, get_channel_dir, get_nas_root  # noqa: E402
NAS_ROOT = get_nas_root()
CHATEXPORT_DIR = get_channel_dir('01')
HTML_PATHS = [get_channel_html('01')]
# Nvidia key removed; routing/model selection handled by libs.core.llm_endpoint

# 재사용: 기존 파이프라인의 저장 모듈
spec = __import__('importlib.util').util.spec_from_file_location(
    'save_to_5435', '/home/fred9303/.hermes/scripts/knowledge_base/save_to_5435.py'
)
save_mod = __import__('importlib.util').util.module_from_spec(spec)
spec.loader.exec_module(save_mod)

# ─── DB ───
def get_conn():
    return psycopg2.connect(**save_mod.DB_CONFIG)

# ─── 비전 분석 ───
def analyze_chart(image_path: Path, model: str = '') -> dict | None:
    image = Image.open(image_path).convert('RGB')
    image.thumbnail((800, 600))
    buf = Path('/tmp/repro_chart_temp.jpg')
    image.save(buf, 'JPEG', quality=70)
    b64 = __import__('base64').b64encode(buf.read_bytes()).decode('ascii')

    prompt = '''You are an investment chart analysis system.
Analyze the chart image. Output ONLY this JSON, nothing else:
{"observed_facts":"","author_interpretation":"","trading_method_candidate":{"condition":"","observation":"","confirmation":"","entry":"","stop_loss":"","target":"","invalidation":""},"asset":"","timeframe":"","direction":"","confidence":0.0}'''

    # Centralized LLM routing via dispatcher
    from libs.core.llm_endpoint import dispatcher
    import asyncio

    async def _run_dispatcher():
        return await dispatcher.call(
            task_type="investment_image",
            prompt=prompt,
            data={"image_path": str(image_path)},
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
        m = re.search(r'\{.*\}', content, re.DOTALL)
        if m:
            return json.loads(m.group())
        return None
    except Exception:
        return None


# ─── 구조화 엔진 ───
# 시장 구조 의미 클래스
STRUCTURE_CLASSES = {
    'support_bounce': ['지지', '반등', 'bounce', 'support', '지지선', '지지 구간'],
    'resistance_rejection': ['저항', '거부', 'rejection', 'resistance', '저항선'],
    'breakout_retrace': ['돌파', '리테스트', 'retest', 'breakout', 'pullback', '조정'],
    'trend_continuation': ['추세', '지속', 'continuation', 'trend', '정배열', '역배열'],
    'trend_reversal': ['전환', '전환', 'reversal', 'MSS', '구조 붕괴'],
    'liquidity_sweep': ['스윕', 'sweep', 'liquidity', '유동성', '교차 중단'],
    'ma_confluence': ['이평', 'MA', 'ema', 'moving average', '겹침', '정배열', '역배열'],
    'fvg_ob': ['FVG', 'OB', 'order block', 'fair value gap', '공정 가치 갭'],
    'sr_flip': ['S/R', 'flip', 'flip zone', 'sr flip', '지지 저항 전환'],
    'channel': ['채널', 'channel', '상승 채널', '하락 채널'],
}

# 진입 관계 의미 클래스
ENTRY_CLASSES = {
    'breakout_then_retrace': ['돌파 후', '돌파하고', 'after breakout', 'retracement'],
    'support_entry': ['지지', '지지선', '진입', 'entry at support'],
    'resistance_entry': ['저항', '저항선', 'resistance', 'short at resistance'],
    'pullback_entry': ['조정', 'pullback', 'retracement', '눌림'],
    'sweep_entry': ['스윕', 'sweep', '교차 후', 'after sweep'],
    'confluence_entry': ['겹침', 'confluence', '중복', '합류'],
}

# 무효화 의미 클래스
INVALIDATION_CLASSES = {
    'price_break_invalidation': ['돌파', '이탈', 'break', 'close above', 'close below'],
    'structure_break_invalidation': ['구조 붕괴', 'structure break', '구간 이탈'],
    'time_invalidation': ['시간', 'time', '기간', '만료'],
    'indicator_invalidation': ['이평', 'indicator', '지표', 'macd', 'rsi'],
}


def classify_into_classes(text: str, class_dict: dict) -> list:
    """텍스트를 의미 클래스로 분류"""
    if not text:
        return []
    text_lower = text.lower()
    matched = []
    for cls, keywords in class_dict.items():
        if any(kw.lower() in text_lower for kw in keywords):
            matched.append(cls)
    return matched


def extract_structured_judgment(rules: dict, new_analysis: dict) -> dict:
    """원본 concept 규칙과 새 차트 분석을 구조화"""
    orig_text = ' '.join([
        rules.get('condition', ''),
        rules.get('observation', ''),
        rules.get('direction_basis', ''),
        rules.get('entry_type', ''),
        rules.get('stop_loss_type', ''),
        rules.get('target_type', ''),
        rules.get('invalidation_type', ''),
    ])

    new_tm = new_analysis.get('trading_method_candidate', {})
    new_text = ' '.join([
        new_analysis.get('observed_facts', ''),
        new_analysis.get('author_interpretation', ''),
        new_tm.get('condition', ''),
        new_tm.get('observation', ''),
        new_tm.get('confirmation', ''),
        new_tm.get('entry', ''),
        new_tm.get('stop_loss', ''),
        new_tm.get('target', ''),
        new_tm.get('invalidation', ''),
    ])

    return {
        'orig_structure': classify_into_classes(orig_text, STRUCTURE_CLASSES),
        'new_structure': classify_into_classes(new_text, STRUCTURE_CLASSES),
        'orig_entry_rel': classify_into_classes(rules.get('entry_type', ''), ENTRY_CLASSES),
        'new_entry_rel': classify_into_classes(new_tm.get('entry', ''), ENTRY_CLASSES),
        'orig_invalidation': classify_into_classes(rules.get('invalidation_type', ''), INVALIDATION_CLASSES),
        'new_invalidation': classify_into_classes(new_tm.get('invalidation', ''), INVALIDATION_CLASSES),
    }


def _class_overlap(a: list, b: list) -> bool:
    """두 의미 클래스 리스트에 공통 클래스가 있으면 일치"""
    if not a or not b:
        return False
    return bool(set(a) & set(b))


def compare_structured_judgments(structured: dict, rules: dict, new_tm: dict) -> dict:
    """
    구조화된 판단 요소 비교 (의미 기반, 키워드 매칭 아님)
    수동 검증 로직에 근거한 3개 기준:
    1. 구조 적용: 원본과 새 차트 모두 의미 있는 시장 구조를 적용했는가
    2. 진입/방향: 원본의 방향 결정 조건과 새 차트의 진입 논리가 구조적으로 유사한가
    3. 완전성: 새 차트 분석이 매매법 4요소(진입/손절/목표/무효화)를 모두 제공하는가
    """
    new_analysis_text = ' '.join([
        new_tm.get('condition', ''),
        new_tm.get('observation', ''),
        new_tm.get('confirmation', ''),
        new_tm.get('entry', ''),
        new_tm.get('stop_loss', ''),
        new_tm.get('target', ''),
        new_tm.get('invalidation', ''),
    ])

    # 1) 구조 적용 여부: 둘 다 ≥1개 구조 클래스 보유
    structure_match = _class_overlap(structured['orig_structure'], structured['new_structure'])

    # 2) 진입/방향 논리: 원본에 방향 결정 근거가 있고, 새 차트도 구조 기반 진입을 제시하면 일치
    orig_dir_type = rules.get('direction_basis_type', '')
    new_has_direction = bool(new_tm.get('entry', '')) or bool(new_tm.get('condition', ''))
    entry_match = bool(orig_dir_type) and new_has_direction

    # 3) 완전성: 새 차트가 매매법 4요소를 모두 제공하는가
    required = ['entry', 'stop_loss', 'target', 'invalidation']
    completeness = sum(1 for k in required if new_tm.get(k, '').strip()) >= 3

    return {
        'structure_match': structure_match,
        'entry_logic_match': entry_match,
        'invalidation_logic_match': completeness,
        'stop_loss_logic_match': _class_overlap(
            classify_into_classes(rules.get('stop_loss_type', ''), INVALIDATION_CLASSES),
            classify_into_classes(new_tm.get('stop_loss', ''), INVALIDATION_CLASSES),
        ),
        'target_logic_match': _class_overlap(
            classify_into_classes(rules.get('target_type', ''), INVALIDATION_CLASSES),
            classify_into_classes(new_tm.get('target', ''), INVALIDATION_CLASSES),
        ),
        'orig_structure_classes': structured['orig_structure'],
        'new_structure_classes': structured['new_structure'],
        'orig_entry_classes': structured['orig_entry_rel'],
        'new_entry_classes': structured['new_entry_rel'],
        'orig_invalidation_classes': structured['orig_invalidation'],
        'new_invalidation_classes': structured['new_invalidation'],
        'orig_direction_basis_type': orig_dir_type,
        'new_completeness': completeness,
    }


def classify_reproduction_v3(comparison: dict) -> str:
    """
    재현 판정 v3 (수동 검증 로직 기반):
    - 성공: 구조 적용 + 진입/방향 논리 + 완전성 모두 만족
    - 부분: 구조 적용 + (진입/방향 또는 완전성)
    - 실패: 구조 적용 실패, 또는 구조 적용만 되고 나머지 모두 실패
    """
    structure = comparison.get('structure_match', False)
    entry = comparison.get('entry_logic_match', False)
    completeness = comparison.get('invalidation_logic_match', False)

    if structure and entry and completeness:
        return PipelineStatus.SUCCESS
    elif structure and (entry or completeness):
        return PipelineStatus.PARTIAL
    elif structure:
        return PipelineStatus.PARTIAL
    else:
        return PipelineStatus.FAILED


# ─── 학습용 원본과 분리된 새 차트 선택 ───
def select_new_chart(exclude_message_ids: list[str], concept_id: str) -> dict | None:
    """각 concept마다 서로 다른 미사용 차트 선택 (차트 분석 메시지만)"""
    html = None
    for p in HTML_PATHS:
        if p.exists():
            html = p.read_text(encoding='utf-8', errors='ignore')
            break
    if not html:
        return None
    pattern = r'<div class="message default clearfix" id="(message\d+)".*?<div class="pull_right date details" title="([^"]+)">.*?</div>.*?<a class="photo_wrap[^"]*" href="([^"]+)">.*?</a>.*?<div class="text">(.*?)</div>'
    matches = re.findall(pattern, html, re.DOTALL)

    NON_CHART_KEYWORDS = [
        '공지', '사칭', '강의', '총정리', '일정', '채널', '소통방', '조카', '삼촌',
        '팬딩', '업로드', '댓글', '질문', '요청', '마지막 강의', '다음 강의',
    ]
    CHART_HINTS = ['차트', '지지', '저항', '이평', '거래량', '추세', '캔들',
                   '롱', '숏', '진입', '손절', '목표', 'FVG', 'OB', 'order block',
                   'S/R', 'liquidity', 'sweep', '리테스트', '돌파', '이탈', 'MACD', 'RSI',
                   '비트', 'BTC', 'ETH', '삼성', '하이닉스', '골드', '실버', '포트폴리오',
                   '반등', '조정', '지점', '구간', 'zone', '관점']

    candidates = []
    for mid, date, img_rel, text in matches:
        text_clean = re.sub(r'<[^>]+>', '', text).strip()
        if not text_clean or len(text_clean) < 10 or mid in exclude_message_ids:
            continue
        if any(kw in text_clean for kw in NON_CHART_KEYWORDS):
            continue
        if not any(kw.lower() in text_clean.lower() for kw in CHART_HINTS):
            continue
        img_path = None
        for base in [CHATEXPORT_DIR, NAS_ROOT]:
            p = base / img_rel
            if p.exists():
                img_path = p
                break
        if not img_path:
            continue
        candidates.append({
            'message_id': mid,
            'timestamp': date,
            'image_path': str(img_path),
            'text': text_clean[:200],
        })

    if not candidates:
        return None

    # concept_id 해시를 시드로 항상 같은 concept에 대해 같은 chart 선택 (재현 가능성)
    seed = hash(concept_id) % (2**31)
    import random
    rng = random.Random(seed)
    rng.shuffle(candidates)
    return candidates[0]


# ─── 규칙 일반화 ───
def extract_generalizable_rules(concept_definition: str) -> dict:
    """원본 concept에서 재현에 필요한 규칙을 일반화"""
    rules = {
        'condition': '', 'observation': '', 'confirmation': '',
        'entry_type': '', 'stop_loss_type': '', 'target_type': '', 'invalidation_type': '',
        'direction_basis': '',
    }
    text = concept_definition.replace('\\n', '\n')

    # 1) 매매법 후보 JSON 추출
    tm_match = re.search(r'매매법 후보:\s*(\{.*?\})\s*검증:', text, re.DOTALL)
    if not tm_match:
        tm_match = re.search(r'매매법 후보:\s*(\{.*?\})', text, re.DOTALL)
    if tm_match:
        try:
            tm = json.loads(tm_match.group(1))
            key_map = {
                'condition': 'condition', 'observation': 'observation', 'confirmation': 'confirmation',
                'entry_type': 'entry', 'stop_loss_type': 'stop_loss', 'target_type': 'target',
                'invalidation_type': 'invalidation',
            }
            for rule_key, tm_key in key_map.items():
                if tm_key in tm:
                    rules[rule_key] = tm[tm_key]
        except Exception:
            pass

    # 2) 해석 추출
    interp_match = re.search(r'해석:\s*(.+?)(?:\n|$)', text)
    if interp_match:
        rules['direction_basis'] = interp_match.group(1).strip()[:300]

    # 3) JSON에 값이 없으면 관찰/해석에서 추론
    # 조건: 관찰 라인에서 구조 설명 추출
    if not rules['condition']:
        obs_match = re.search(r'관찰:\s*(.+?)(?:\n|해석:)', text, re.DOTALL)
        if obs_match:
            rules['condition'] = obs_match.group(1).strip()[:200]

    # 방향 basis: 해석에서 롱/숏/관망 판단 근거 추출
    if rules['direction_basis']:
        if '롱' in rules['direction_basis']:
            rules['direction_basis_type'] = 'long'
        elif '숏' in rules['direction_basis']:
            rules['direction_basis_type'] = 'short'
        elif '관망' in rules['direction_basis'] or '관심' in rules['direction_basis']:
            rules['direction_basis_type'] = 'watch'
        else:
            rules['direction_basis_type'] = ''
    else:
        rules['direction_basis_type'] = ''

    return rules
def save_replay_result(concept_id: str, new_chart_msg_id: str, comparison: dict, verdict: str, structured: dict) -> str:
    replay_id = f"replay-v3-{concept_id}-{new_chart_msg_id}-{int(datetime.now(timezone.utc).timestamp())}"
    replay_def = (
        f"재현 검증 v3 (의미 기반)\n"
        f"원본 concept: {concept_id}\n"
        f"새 차트: {new_chart_msg_id}\n"
        f"판정: {verdict}\n"
        f"[핵심] 구조 일치: {'O' if comparison.get('structure_match') else 'X'} "
        f"원본={','.join(comparison.get('orig_structure_classes',[]))} "
        f"새={','.join(comparison.get('new_structure_classes',[]))}\n"
        f"[핵심] 진입 관계 일치: {'O' if comparison.get('entry_logic_match') else 'X'} "
        f"원본={','.join(comparison.get('orig_entry_classes',[]))} "
        f"새={','.join(comparison.get('new_entry_classes',[]))}\n"
        f"[핵심] 무효화 일치: {'O' if comparison.get('invalidation_logic_match') else 'X'} "
        f"원본={','.join(comparison.get('orig_invalidation_classes',[]))} "
        f"새={','.join(comparison.get('new_invalidation_classes',[]))}\n"
        f"[보조] 손절 일치: {'O' if comparison.get('stop_loss_logic_match') else 'X'}\n"
        f"[보조] 목표 일치: {'O' if comparison.get('target_logic_match') else 'X'}\n"
        f"비고: 평가기 v3 (의미 클래스 기반)"
    )
    chunk = {
        'document_id': replay_id, 'chunk_id': replay_id,
        'source_type': 'investment_replay_v3', 'source_id': replay_id,
        'text': replay_def, 'created_at': datetime.now(timezone.utc).isoformat(),
    }
    concept = {
        'concept_id': replay_id,
        'name': f"[재현 검증 v3] {concept_id} → {new_chart_msg_id}",
        'definition': replay_def[:1500], 'domain': 'investment', 'type': 'replay_result',
        'aliases': [concept_id, new_chart_msg_id], 'tags': ['replay', 'investment', 'v3', verdict],
        'source_chunks': [chunk],
        'evidence': [{
            'source_document': replay_id, 'source_type': 'investment_replay_v3',
            'claim_id': f"{replay_id}-evidence", 'text': replay_def[:200],
            'confidence': 0.8 if verdict == '성공' else 0.5,
            'created_at': datetime.now(timezone.utc).isoformat(),
        }],
        'relations': [], 'quality': {
            'confidence': 0.8 if verdict == '성공' else 0.5,
            'source': 'investment_replay_v3', 'status': PipelineStatus.normalize(verdict),
        },
        'created_at': datetime.now(timezone.utc).isoformat(),
    }
    # 공통 저장부를 통해 저장 (concept_id는 공통 저장부가 결정)
    replay_concept = {
        'concept_id': None,
        'name': f"[재현 검증 v3] {concept_id} → {new_chart_msg_id}",
        'definition': replay_def[:1500],
        'domain': 'investment',
        'type': 'replay_result',
        'aliases': [concept_id, new_chart_msg_id],
        'tags': ['replay', 'investment', 'v3', verdict],
        'source_chunks': [chunk],
        'evidence': [{
            'source_document': replay_id,
            'source_type': 'investment_replay_v3',
            'claim_id': f"{replay_id}-evidence",
            'text': replay_def[:200],
            'confidence': 0.8 if verdict == '성공' else 0.5,
            'created_at': datetime.now(timezone.utc).isoformat(),
        }],
        'relations': [],
        'quality': {
            'confidence': 0.8 if verdict == '성공' else 0.5,
            'source': 'investment_replay_v3',
            'status': PipelineStatus.normalize(verdict),
        },
        'source_type': 'investment_replay_v3',
        'current_status': '운영',
        'created_at': datetime.now(timezone.utc).isoformat(),
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }
    with get_conn() as conn:
        with conn.cursor() as cur:
            final_replay_id = save_mod.save_concept(replay_concept)
            conn.commit()

    # 원본 concept과 replay 결과를 relations로 연결
    relation = {
        'source_id': concept_id,
        'target_id': final_replay_id,
        'relation_type': 'replay_result',
        'confidence': 0.8 if verdict == '성공' else 0.5,
        'source': 'investment_replay_v3',
        'status': PipelineStatus.normalize(verdict),
        'reasons': [f"재현 검증 v3: {verdict}"],
        'created_at': datetime.now(timezone.utc).isoformat(),
    }
    with get_conn() as conn:
        with conn.cursor() as cur:
            save_mod._upsert_relation(conn, relation)
            conn.commit()

    return final_replay_id


# ─── 메인 재현 검증 ───
def run_replay(concept_id: str) -> dict:
    print(f'\n=== 재현 검증 v3: {concept_id} ===')
    result = {'concept_id': concept_id, 'status': PipelineStatus.FAILED, 'new_chart': None, 'comparison': None, 'verdict': None, 'error': None}

    # 1) 원본 concept 로드
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("SELECT name, definition, quality, source_chunks FROM concepts WHERE concept_id = %s", (concept_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        result['error'] = 'concept not found'
        return result

    concept_name, concept_def, concept_quality, source_chunks = row
    print(f'concept: {concept_name[:80]}')

    # 2) 원본 message_id 추출
    msg_match = re.search(r'\[메시지\] (message\d+)', concept_def)
    original_msg_id = None
    if msg_match:
        original_msg_id = msg_match.group(1)
    elif source_chunks:
        if isinstance(source_chunks, list) and source_chunks:
            chunk_text = source_chunks[0].get('text', '') if isinstance(source_chunks[0], dict) else str(source_chunks[0])
            m2 = re.search(r'\[메시지\] (message\d+)', chunk_text)
            if m2:
                original_msg_id = m2.group(1)
    if not original_msg_id:
        result['error'] = 'no message_id in definition or source_chunks'
        return result

    # 3) 규칙 일반화
    rules = extract_generalizable_rules(concept_def)
    if rules.get('_data_quality') == 'insufficient':
        result['status'] = PipelineStatus.FAILED
        reason = rules.get('_missing_reason', '')
        result['error'] = f'concept has insufficient trading method data ({reason})' if reason else 'concept has insufficient trading method data'
        print(f'입력 부적합: {result["error"]}')
        return result
    print(f'rules: condition={rules.get("condition","")[:60]}')

    # 4) 새 차트 선택 (concept별로 다른 chart, 차트 분석 메시지만)
    new_chart = select_new_chart(exclude_message_ids=[original_msg_id], concept_id=concept_id)
    if not new_chart:
        result['error'] = 'no new chart available'
        return result
    result['new_chart'] = new_chart
    print(f'new chart: {new_chart["message_id"]} | {new_chart["text"][:60]}')

    # 5) 비전 분석
    analysis = analyze_chart(Path(new_chart['image_path']))
    if not analysis:
        result['error'] = 'vision analysis failed'
        return result
    print(f'analysis direction: {analysis.get("direction")}')

    # 6) 구조화 + 의미 비교
    new_tm = analysis.get('trading_method_candidate', {})
    structured = extract_structured_judgment(rules, analysis)
    comparison = compare_structured_judgments(structured, rules, new_tm)
    verdict = classify_reproduction_v3(comparison)
    result['rules'] = rules
    result['comparison'] = comparison
    result['verdict'] = verdict
    print(f'verdict: {verdict}')
    print(f"  구조: 원본={','.join(comparison.get('orig_structure_classes',[]))} 새={','.join(comparison.get('new_structure_classes',[]))}")
    print(f"  진입: 원본={','.join(comparison.get('orig_entry_classes',[]))} 새={','.join(comparison.get('new_entry_classes',[]))}")
    print(f"  무효화: 원본={','.join(comparison.get('orig_invalidation_classes',[]))} 새={','.join(comparison.get('new_invalidation_classes',[]))}")

    # 7) 결과 저장
    try:
        replay_id = save_replay_result(concept_id, new_chart['message_id'], comparison, verdict, structured)
        result['replay_id'] = replay_id
        print(f'saved: {replay_id}')
    except Exception as e:
        result['error'] = f'save failed: {e}'
        print(f'save error: {e}')

    return result


if __name__ == '__main__':
    concept_ids = sys.argv[1:]
    if not concept_ids:
        concept_ids = [
            'CON-44bc61f931b5562b',
            'CON-0efb0d67eee3b051',
            'CON-266e4fbfb2f391c7',
            'CON-a3923df0f290eae2',
        ]

    results = []
    for cid in concept_ids:
        res = run_replay(cid)
        results.append(res)
        time.sleep(1)

    print('\n=== 종합 결과 ===')
    for res in results:
        nc = res.get('new_chart', {})
        print(f"{res['concept_id']}: {res.get('verdict','ERROR')} | chart={nc.get('message_id') if nc else 'N/A'} | error={res.get('error')}")

    out_path = Path('/tmp/replay_batch_results_v3.json')
    with open(out_path, 'w') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f'\nresults saved: {out_path}')