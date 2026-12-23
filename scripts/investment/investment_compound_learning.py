#!/usr/bin/env python3
"""
투자 복리학습 최소 부품
- 입력: nas_ocr_pipeline_v2 결과 TEXT_LAYER
- 처리: 직접 chunk → 기존 V2 파이프라인 재사용(extract/link/rank/merge) → 투자 개념 필터 → 개념명 정제 → 태그 추출 → 품질 티어 분류 → 기존 5435 대조 → 관계 저장
- 출력: concepts, summaries, relations_to_existing, quality_metrics
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, '/home/fred9303/.hermes/scripts')
sys.path.insert(0, '/home/fred9303/.hermes/scripts/knowledge_base')
from document_pipeline_core import DocumentPipeline, PipelineStage, build_default_context
from pipeline_registry import registry
from run_v2_pipeline import register_handlers
from semantic_chunker import chunk as chunk_text
from v2_pipeline_handlers import handle_extract, handle_link, handle_rank, handle_merge

# 경로
NAS_BASE = Path('/home/fred9303/.hermes/nas_learnings')
TEXT_LAYER = NAS_BASE / 'canonical_text' / 'TEXT_LAYER'
CONCEPTS_DIR = NAS_BASE / 'concepts'
SUMMARIES_DIR = NAS_BASE / 'summaries'
LEARNING_STATE_PATH = NAS_BASE / 'study_problems' / 'study_records.json'

# ──────────────────────────────────────────────
# 1. 문서 메타/연결어/페이지 표기 자동 제외 패턴
# ──────────────────────────────────────────────
DOC_DESC_PATTERNS = [
    r'readers of this paper', r'with these considerations', r'moreover', r'additionally', r'finally', r'indeed', r'separately',
    r'to evaluate the combined effect', r'this traditional interpretation', r'challenges to this view',
    r'it is crucial to note', r'note that for both policy options', r'given the high baseline uncertainty',
    r'if excess', r'those boundaries can be shifted down', r'from a financial stability perspective',
    r'the optimal level of the balance sheet', r"it’s not clear that either of these is the optimal level",
    r'implications for monetary policy', r'the first panel shows', r'panel \(b\) shows',
    r'source:', r'adjusted for seasonal factors', r'if you prefer not to receive', r'the intellectual property rights',
    r'ihs markit do not revise', r'ihs markit began collecting', r'service sector in october', r'commenting on the pmi',
    r'^comment$', r'news release', r'page 1 of \d+', r'finance and economics', r'policy options', r'regulations\.',
    r'^keywords$', r'a user’s guide', r'\[page_', r'page \d+', r'\b\d+\.\d+(\.\d+)*\b', r'^\d+[a-z]$',
    r'copyright', r'confidential', r'compliance note', r'^- 당사는', r'^- 본 조사', r'newyorkfed', r'\.fred\.',
    r'11see', r'18for', r'27while', r'32an', r'39relatedly', r'41the', r'6for',
    r'http', r'www\.', r'\(2026a\)', r'\(2024\)',
    r'andolfatto', r'bessent', r'acharya', r'allison', r'labonte', r'carlson', r'davey', r'norman', r'sengupta', r'hill', r'ihrig', r'levy', r'macchiavelli', r'waxman',
    r'afonso', r'gete', r'baxter', r'anderson',
]
DOC_DESC_RE = re.compile('|'.join(DOC_DESC_PATTERNS), re.IGNORECASE)

# ──────────────────────────────────────────────
# 2. 재사용 가능한 원칙/정책 문장 신호
# ──────────────────────────────────────────────
PRINCIPLE_SIGNALS = [
    'boundaries can be shifted down',
    'modifying the policy landscape',
    'reducing demand for reserves',
    'optimal level of the balance sheet',
    'useful benchmark',
    'from a financial stability perspective',
    'concentrating liquidity in reserves can create procyclical dynamics',
    'recalibration of regulatory requirements must account for impacts that extend',
    'stress-period adjustment',
    'mitigate concerns associated with fed independence',
    'firm up the boundary between monetary and fiscal',
    'regulatory constraints that can be eased',
    'finalizing central clearing',
    'centralized clearing allows banks to net',
    'obvious thing to do is not overwhelm the market',
    'exempt treasury securities from slr calculations',
    'tiering reserves',
    'implement a liquidity savings mechanism',
    'sterilize tga fluctuations with t-bills',
    'discourage use of the foreign reverse repo pool',
    'reforms to treasury general account',
    'reduce the treasury’s buffer',
    'shrinking the balance sheet',
    'reasons proposed for shrinking',
    'magnitude of the effect of this policy',
    'preserving neutrality across sectors',
    'sector neutrality',
    'uninsured bank deposits',
    'central clearing of treasury repo',
    'balance sheet reduction',
    'portfolio perspective',
    'floor system',
    'ample reserves',
    'scarce reserves',
    'policy space',
]

# ──────────────────────────────────────────────
# 2-1. 23-item human review 정책 반영
# ──────────────────────────────────────────────
# 형태가 아닌 재사용 가치로 keep/discard 결정.
# 버림 트리거: 각주/인용/페이지번호/문서메타/번호만 있는 옵션 라벨/문장조각.
# 이름 정제: 원문 형태를 가능한 명사형 개념명으로 정규화.
KEEP_NORMALIZATION_MAP = {
    'reserve system': 'Reserve System',
    'defining ample reserves.': 'Ample Reserves',
    'scarce reserves.': 'Scarce Reserves',
    'floor system': 'Floor System',
    'floor system': 'Floor System',
    'portfolio perspective.': 'Portfolio Perspective',
    'uninsured bank deposits.': 'Uninsured Bank Deposits',
    'policy space.': 'Policy Space',
    'preserving neutrality across sectors.': 'Sector Neutrality',
    'hqla': 'HQLA',
    'slr (eslr) that applies to global systemically important...': 'SLR / eSLR',
    'iorb': 'IORB',
    'reserve at iorb, capturing a risk-free spread of several...': 'IORB',
    'on rrp facility': 'ON RRP Facility',
    'on rrp facility': 'ON RRP Facility',
    'tiering reserves': 'Tiering Reserves',
    'tga': 'TGA',
    'third, finalizing central clearing of treasury repo will...': 'Central Clearing of Treasury Repo',
    'shrinking the balance sheet, if it is undertaken, will ta...': 'Balance Sheet Reduction',
    'covid-19 worries': 'COVID-19',
    '에너지 - 원자재 etp / ptp 과세': '에너지 원자재 ETP의 PTP 과세',
    '에너지 원자재 etp의 ptp 과세': '에너지 원자재 ETP의 PTP 과세',
}
DISCARD_EXACT = {
    '1See, for instance, Cecchetti and Schoenholtz (2026).',
    '30Under the U.S',
    'Option 14',
    'repo volatility manifested.',
}

# ──────────────────────────────────────────────
# 3. 의미 있는 투자·경제 태그 사전
# ──────────────────────────────────────────────
MEANINGFUL_TAGS = {
    'fed', 'monetary_policy', 'balance_sheet', 'reserves', 'iorb', 'repo',
    'tga', 'liquidity', 'discount_window', 'hqla', 'lcr', 'nsfr', 'pmi',
    'etf', 'commodity', 'tax', 'technical', 'portfolio', 'crypto', 'equity',
    'risk', 'economic_indicator', 'banking', 'dollar', 'yield', 'inflation',
    'recession', 'growth', 'macro_region'
}

TAG_SYNONYMS = {
    'balance sheet': 'balance_sheet',
    'quantitative tightening': 'monetary_policy',
    'quantitative easing': 'monetary_policy',
    'federal reserve': 'fed',
    'fed funds rate': 'repo',
    'interest on reserve balances': 'iorb',
    'interest on reserve': 'iorb',
    'overnight reverse repo': 'repo',
    'on rrp': 'repo',
    'treasury general account': 'tga',
    'high-quality liquid assets': 'hqla',
    'liquidity coverage ratio': 'lcr',
    'net stable funding ratio': 'nsfr',
    'purchasing managers': 'pmi',
    'exchange-traded fund': 'etf',
    'exchange traded fund': 'etf',
    'withholding tax': 'tax',
    '원천징수': 'tax',
    '과세': 'tax',
    'discount window': 'discount_window',
    'reverse repo': 'repo',
    'repo rate': 'repo',
    'liquidity saving mechanism': 'liquidity',
    'macro region': 'macro_region',
    'us economy': 'macro_region',
    'global': 'macro_region',
}

for d in [CONCEPTS_DIR, SUMMARIES_DIR, LEARNING_STATE_PATH.parent]:
    d.mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────
# 4. 이름 정제 + 이름 품질 게이트
# ──────────────────────────────────────────────
NOISE_PREFIXES = (
    '[page_', 'page ', 'page_', 'NO', '표', 'Table', 'Figure',
    'Copyright', 'Confidential', 'News Release', '∗',
)

# 이름만 보고 차단할 문서 메타/번호성/면책
NAME_NOISE_RE = re.compile(
    r'^(keywords|compliance note|finance and economics discussion series|a user’s guide|policy options|regulations\.?)$',
    re.IGNORECASE,
)
SECTION_NUMBER_RE = re.compile(r'^\d+(\.\d+)*$')
SECTION_ALPHA_RE = re.compile(r'^\d+[a-z]$')

# 문장 시작 단어/구 → 이름으로 부적합
NAME_SENTENCE_STARTER_RE = re.compile(
    r'^(when |because |if |as also |to help |after the |prior to |banks |economists |modern monetary |'
    r'this traditional |challenges to |readers of |moreover|additionally|finally|indeed|separately|'
    r'it’s not |on the liabilities|on the price|commenting on|adjusted for|service sector in|'
    r'the composite output|if you prefer|the intellectual property|ihs markit|according to|'
    r'fortunately|the estimates show|panel \\(b\\)|the first panel|source:|page 1 of|'
    r'in response |from a |with these |to evaluate |a portion |the estimates |additionally, |'
    r'indeed, |implementing |separately, |finally, |moreover, |prior to |banks ’|'
    r'it’s not |modern monetary |challenges to |readers of |keywords|finance and economics)',
    re.IGNORECASE,
)

# 이름 내 동사 구/완전절 신호 → 이름으로 부적합
NAME_VERB_PHRASE_RE = re.compile(
    r"(\\b(is|are|was|were|has been|have been|had been|will be|can be|could be|should be|would be|may be|might be|’s|’re)\\b)"
    r"|(\\b(have|has|had|do|does|did|can|could|should|would|may|might|must|will|shall)\\b.*\\b(been|being|done|made|used|taken|seen|shown|said|stated|argued|noted|found|given|taken)\\b)",
    re.IGNORECASE,
)


def _clean_concept_name(name: str) -> str:
    name = name.strip()
    for prefix in NOISE_PREFIXES:
        if name.startswith(prefix):
            return ''
    if len(name) <= 2 and not any(ord(ch) > 0x2E80 for ch in name):
        return ''
    if name in {'.', '-', '·', '…', '...', '· · ·'}:
        return ''
    # 문서 메타/섹션 라벨 차단
    if NAME_NOISE_RE.search(name):
        return ''
    if SECTION_NUMBER_RE.match(name.strip()):
        return ''
    if SECTION_ALPHA_RE.match(name.strip()):
        return ''
    # 문장 시작/동사 구 포함 시 차단
    if NAME_SENTENCE_STARTER_RE.search(name):
        return ''
    if NAME_VERB_PHRASE_RE.search(name):
        return ''
    # 불완전한 문장 조각: 5단어 이상인데 종결 부호/콜론 없음
    words = name.split()
    if len(words) >= 5 and not re.search(r'[.!?:]', name):
        return ''
    # 소문자 시작인데 허용된 약어가 아님 → 문장 조각
    allowed_lower = {'etf', 'pmi', 'tga', 'iorb', 'hqla', 'nsfr', 'lcr', 'repo', 'fed', 'gfc'}
    first_word = words[0] if words else ''
    if first_word and first_word[0].islower() and first_word.lower() not in allowed_lower:
        return ''
    # 인용/저자명 포함
    if re.search(r'\d{4}["\']?\s*[“]|speech at|remarks prepared|journal of|staff working paper|memo to|crinsight', name, re.IGNORECASE):
        return ''
    # 단어 경계에서 자름
    if len(name) > 120:
        name = name[:120].rsplit(' ', 1)[0]
    return name


def _first_meaningful_line(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        cleaned = _clean_concept_name(line)
        if cleaned:
            return cleaned
    return ''


def _is_investment_related(text: str) -> bool:
    if not text:
        return False
    t = text.lower()
    return any(k.lower() in t for k in [
        '투자', '주식', '코인', '비트코인', 'ETF', 'PMI', '금리', '인플레이션',
        '매수', '매도', '수익률', '포트폴리오', '리스크', '자산', '배분',
        '기술적분석', '차트', '지지', '저항', 'RSI', 'MACD', '이동평균',
        '거래량', '파동', '엘리어트', '피보나치', 'SMC', '뉴모픽', '리밸런싱',
        'balance sheet', 'quantitative tightening', 'reserve', 'monetary policy',
        'yield', 'inflation', 'recession', 'growth', 'PMI', 'ETF', 'PTP',
        'automation', 'learning-by-doing', 'human capital',
        'liquidity', 'repo', 'iorb', 'tga', 'discount window', 'fed',
        'treasury', 'bank', 'securities', 'clearing', 'lcr', 'nsfr', 'hqla',
        'tax', 'withholding', 'etf', 'commodity', 'manufacturing', 'services',
    ])


def _extract_termish_name(text: str) -> str:
    raw = _first_meaningful_line(text)
    if not raw:
        return ''
    # 정책/번호/제목 구조에서 핵심 용어만 추출
    m = re.match(r'^\s*Policy\s+Option\s+\d+[^:]*:\s*(.+)', raw, re.IGNORECASE)
    if m:
        return _clean_concept_name(m.group(1).strip())
    m = re.match(r'^\s*(\d+(?:\.\d+)*)\s+([A-Z][A-Za-z\s\-]+)', raw)
    if m:
        return _clean_concept_name(m.group(2).strip())
    # 일반 문장: 콜론/대시/점 앞의 핵심 구 추출
    for sep in [': ', ' – ', ' - ', '. ']:
        if sep in raw:
            raw = raw.split(sep)[0].strip()
            break
    # 소유격/관계어로 시작하면 제거
    raw = re.sub(r'^(The\s+|A\s+|An\s+|This\s+|That\s+|These\s+|Those\s+|Their\s+|Our\s+|Your\s+)', '', raw, flags=re.IGNORECASE).strip()
    if len(raw) > 60:
        raw = raw[:57].rstrip() + '...'
    return _clean_concept_name(raw)


# ──────────────────────────────────────────────
# 5. 태그 추출 (정의문/원문에서 의미 태그만)
# ──────────────────────────────────────────────
def _extract_tags(text: str) -> list[str]:
    lower = (text or '').lower()
    found: list[str] = []
    for phrase, tag in TAG_SYNONYMS.items():
        if phrase in lower and tag not in found:
            found.append(tag)
    for tag in MEANINGFUL_TAGS:
        if tag in lower and tag not in found:
            found.append(tag)
    return found[:8]


# ──────────────────────────────────────────────
# 6. 품질 티어 분류
# ──────────────────────────────────────────────
def _is_valid_concept_name(name: str) -> bool:
    """승인된 개념 이름이 실제로 개념으로 쓸 만한지 검증."""
    if not name or len(name.strip()) < 3:
        return False
    # 각주/머리글/노이즈 시작
    if re.match(r'^(\*|\†|\‡|\§|\¶|∗|\\d+(See|For|While|An|Relatedly|Under|Option)|Note:|Category|Estimated effect|Cost Estimating|Preliminary draft)', name, re.IGNORECASE):
        return False
    # 섹션 헤더: 숫자. 또는 숫자) 로 시작
    if re.match(r'^\s*\d+[\.\)]\s', name):
        return False
    # 단일 단어도 허용: 약어/투자 전문 용어
    allowed_single = {
        'hqla','nsfr','lcr','pmi','tga','iorb','repo','fed','gfc','srp','etf','ptp','slr',
        'yield','inflation','recession','liquidity','reserves','balance_sheet','monetary_policy',
        'discount_window','clearing','securities','treasury','banking','portfolio','crypto',
        'equity','commodity','tax','technical','risk','growth','dollar','macro','stigma',
        'volatility','floor','ample','scarce','abundant','elasticity','payments','overdrafts',
        'forward','guidance','taper','qt','qe','crisis','deflation','stagflation',
    }
    if len(name.split()) == 1 and len(name) > 5 and name.lower() not in allowed_single:
        return False
    # 단일 단어인데 너무 일반적인 영어 단어
    if len(name.split()) == 1 and name.lower() in {'they','note','the','this','that','these','those','their','our','your','are','were','been','have','has','had','can','could','should','would','may','might','will','shall'}:
        return False
    # 인용/저자/출처 포함
    if re.search(r'\d{4}["\']?\s*[“]|speech at|remarks prepared|journal of|staff working paper|memo to|crinsight', name, re.IGNORECASE):
        return False
    return True


def _apply_keep_discard_policy(name: str, definition: str) -> tuple[str, str | None]:
    """23-item human review 정책 적용.
    - exact discard는 즉시 제거
    - keep 매핑이 있으면 정규화 이름으로 변경
    - 문장 형태라도 원칙 신호가 있으면 keep, 이름은 정제
    """
    text = (name + ' ' + definition).strip()
    lower = text.lower()

    # exact discard
    if name in DISCARD_EXACT:
        return '', 'policy_discard_exact'
    if definition in DISCARD_EXACT:
        return '', 'policy_discard_exact'

    # exact keep normalization
    key = name.strip()
    if key in KEEP_NORMALIZATION_MAP:
        return KEEP_NORMALIZATION_MAP[key], None
    lowkey = key.lower()
    for k, v in KEEP_NORMALIZATION_MAP.items():
        if k.lower() == lowkey:
            return v, None

    # sentence-shaped keep: principle signal 포함 시 정제 keep
    if any(sig in lower for sig in PRINCIPLE_SIGNALS):
        # 이름을 명사형으로 정제
        cleaned = _extract_termish_name(definition) or _extract_termish_name(name)
        if cleaned:
            return cleaned, None

    return name, None


def classify_concept(name: str, definition: str, primary_type: str, tags: list[str]) -> dict:
    # 23-item 정책 먼저 적용
    policy_name, policy_reason = _apply_keep_discard_policy(name, definition)
    if policy_reason == 'policy_discard_exact':
        return {
            'tier': 'auto_reject',
            'reason': 'policy_discard_exact',
            'normalized_name': '',
        }
    if policy_name != name:
        name = policy_name

    n = (name + ' ' + definition).strip()
    lower = n.lower()

    # 6-1. 문서 메타/연결어/페이지/면책/인용 → 자동 제외
    if DOC_DESC_RE.search(n):
        return {'tier': 'auto_reject', 'reason': 'document_meta', 'normalized_name': name}

    # 6-2. 너무 짧거나 표기성
    if len(name.strip()) <= 2:
        return {'tier': 'auto_reject', 'reason': 'too_short', 'normalized_name': name}

    # 6-3. 지표/데이터 + 의미 태그 → 자동 승인
    data_tags = {'pmi', 'economic_indicator', 'etf', 'commodity', 'tax'}
    if primary_type == 'data' and any(t in data_tags for t in tags):
        if not _is_valid_concept_name(name):
            return {'tier': 'auto_reject', 'reason': 'invalid_name', 'normalized_name': name}
        return {'tier': 'auto_approve', 'reason': 'data_indicator', 'normalized_name': name}

    # 6-4. 개념/원칙/방법/신호/세금 + 의미 태그 → 자동 승인
    reusable_types = {'concept', 'principle', 'method', 'signal', 'tax'}
    if primary_type in reusable_types and any(t in MEANINGFUL_TAGS for t in tags):
        if re.search(
            r'\d{4}["\']?\s*[“]|speech at|remarks prepared|journal of|staff working paper|memo to|crinsight',
            lower,
        ):
            return {'tier': 'auto_reject', 'reason': 'citation_like', 'normalized_name': name}
        if not _is_valid_concept_name(name):
            return {'tier': 'auto_reject', 'reason': 'invalid_name', 'normalized_name': name}
        return {'tier': 'auto_approve', 'reason': 'reusable_knowledge', 'normalized_name': name}

    # 6-5. 재사용 가능한 원칙/정책 문장 → 자동 승인
    if any(sig in lower for sig in PRINCIPLE_SIGNALS):
        return {'tier': 'auto_approve', 'reason': 'principle_like', 'normalized_name': name}

    # 6-6. 학술/문헌 조각/인용/수식/레마 → 자동 거부
    if re.search(
        r'Garicano|Rossi-Hansberg|Lemma\s+\d+|Threshold Policy|Value added|Individual Utility|'
        r'^\d+[a-z]?$|^\d+\.\d+[a-z]?$|'
        r'\bx\(t\)\b|ϕ\(t\)|¯ε|¯ϕ|χ\b|\(\d+\)\s|Part\s*\(|Using\s+γ|panel\s*\(|figure\s*\d+|equation\s*\(\d+\)|'
        r'Two things are worth noting about our specification|We highlight how these interactions|'
        r'Product frontier|Model\s*$|'
        r'2008, at a time when bank reserves still averaged around',
        n,
        re.IGNORECASE,
    ):
        return {'tier': 'auto_reject', 'reason': 'paper_fragment', 'normalized_name': name}

    # 6-7. 한국어 비정형/브랜드/서사 조각 → 자동 거부
    if re.search(
        r'주식으로 월급벌자|영업이익|매수할 기회|공포|관세|불가능한 균형|목표 자금 계좌|난공략 타겟|'
        r'상세페이지 제작|법무법인|TransMedics|CHIPS법|오픈AI|알파벳|체인링크|테슬라|블랙웰|'
        r'트럼프|시진핑|리튬|델|트댄스|알리바바',
        n,
        re.IGNORECASE,
    ):
        return {'tier': 'auto_reject', 'reason': 'korean_narrative', 'normalized_name': name}

    return {'tier': 'human_review', 'reason': 'ambiguous', 'normalized_name': name}


# ──────────────────────────────────────────────
# 7. 5435 기존 개념 exact-match 조회
# ──────────────────────────────────────────────
def _existing_concept_ids_by_names(chunks: list[dict]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    try:
        from knowledge_base.save_to_5435 import get_connection, _find_existing_concept_id
        conn = get_connection()
        try:
            for ch in chunks:
                text = ch.get('text', '') or ch.get('content', '')
                if not text or not _is_investment_related(text):
                    continue
                name = _extract_termish_name(text)
                if not name:
                    continue
                if name not in mapping:
                    cid = _find_existing_concept_id(conn, name, domain='investment')
                    if cid:
                        mapping[name] = cid
        finally:
            conn.close()
    except Exception:
        pass
    return mapping


# ──────────────────────────────────────────────
# 8. 청크 → 개념 추출 + 티어 분류
# ──────────────────────────────────────────────
def extract_investment_concepts_from_chunks(chunks: list[dict]) -> tuple[list[dict], dict[str, str]]:
    existing_map = _existing_concept_ids_by_names(chunks)
    concepts = []
    seen = set()
    approved = 0
    rejected = 0
    human = 0

    # 신규 생성용 type 매핑 (정원만 허용)
    _PRIMARY_TYPE_TO_CANONICAL = {
        'data': 'knowledge_concept',
        'principle': 'knowledge_concept',
        'tax': 'knowledge_concept',
        'method': 'knowledge_concept',
        'case': 'investment_case',
        'signal': 'knowledge_concept',
        'concept': 'knowledge_concept',
    }

    for ch in chunks:
        text = ch.get('text', '') or ch.get('content', '') or ''
        if not text.strip():
            continue
        name = _extract_termish_name(text)
        if not name:
            continue
        key = hashlib.sha256(name.encode()).hexdigest()[:12]
        if key in seen:
            continue
        seen.add(key)

        primary_type = _guess_primary_type(name, text)
        tags = _extract_tags(text + ' ' + name)
        tier_info = classify_concept(name, text[:500], primary_type, tags)

        # 기존 concept_id가 있으면 유지, 없으면 정원 기반으로 생성
        concept_id = existing_map.get(name)
        if not concept_id:
            canonical_type = _PRIMARY_TYPE_TO_CANONICAL.get(primary_type, 'knowledge_concept')
            concept_id = f'CON-{hashlib.sha256(f"concept:{name.strip().lower()}:investment:{canonical_type}".encode()).hexdigest()[:16]}'
        definition = '\n'.join(text.strip().splitlines()[1:6])[:500]

        concept = {
            'concept_id': concept_id,
            'name': tier_info.get('normalized_name') or name,
            'definition': definition,
            'primary_type': primary_type,
            'tags': tags,
            'tier': tier_info['tier'],
            'tier_reason': tier_info['reason'],
            'source_chunks': [{
                'document_id': ch.get('document_id', ''),
                'chunk_id': ch.get('chunk_id', ''),
            }],
            'domain': 'investment',
            'existing': bool(existing_map.get(name)),
            'created_at': datetime.now().isoformat(),
        }
        concepts.append(concept)

        if tier_info['tier'] == 'auto_approve':
            approved += 1
        elif tier_info['tier'] == 'auto_reject':
            rejected += 1
        else:
            human += 1

    # 품질 지표를 concepts[0]에 부여 (나중에 metrics에서 사용)
    if concepts:
        concepts[0]['quality_metrics'] = {
            'total_candidates': len(concepts),
            'auto_approve': approved,
            'auto_reject': rejected,
            'human_review': human,
            'approval_rate': approved / len(concepts) if concepts else 0,
            'rejection_rate': rejected / len(concepts) if concepts else 0,
            'human_rate': human / len(concepts) if concepts else 0,
        }

    return concepts, existing_map


def _guess_primary_type(name: str, text: str) -> str:
    lower = (name + ' ' + text[:200]).lower()
    if any(k in lower for k in ['pmi', 'flash u.s.', 'composite output', 'manufacturing pmi', 'services pmi']):
        return 'data'
    if any(k in lower for k in ['policy option', 'tiering reserves', 'reform', 'implement a liquidity']):
        return 'principle'
    if any(k in lower for k in ['etf', 'ptp', 'tax', 'withholding', '과세']):
        return 'tax'
    if any(k in lower for k in ['method', 'approach', 'framework', 'model', 'functional form']):
        return 'method'
    if any(k in lower for k in ['case', 'shrinking', 'experience', 'reasons proposed']):
        return 'case'
    if any(k in lower for k in ['signal', 'tend to', 'bias', 'stigma']):
        return 'signal'
    if re.search(r'\d{4}', lower) and any(k in lower for k in ['fed', 'reserve', 'policy']):
        return 'data'
    return 'concept'


# ──────────────────────────────────────────────
# 9. 관계 후보 생성 (태그 공유 금지, 의미 기반만)
# ──────────────────────────────────────────────
def build_concept_relations(concepts: list[dict]) -> list[dict]:
    relations = []
    approved = [c for c in concepts if c.get('tier') == 'auto_approve']
    names = [c['name'] for c in approved]

    for i, src in enumerate(approved):
        for j, tgt in enumerate(approved):
            if i >= j:
                continue
            # 같은 문서 출처 → 후보
            src_chunks = {c['document_id'] for c in src.get('source_chunks', [])}
            tgt_chunks = {c['document_id'] for c in tgt.get('source_chunks', [])}
            if src_chunks & tgt_chunks:
                relations.append({
                    'source_id': src['concept_id'],
                    'source_name': src['name'],
                    'target_id': tgt['concept_id'],
                    'target_name': tgt['name'],
                    'relation_type': 'co_occurrence',
                    'confidence': 0.4,
                    'status': 'candidate',
                    'reason': 'same_document',
                })
            # 의미 태그 2개 이상 공유 → 후보
            shared = set(src.get('tags', [])) & set(tgt.get('tags', []))
            if len(shared) >= 2:
                relations.append({
                    'source_id': src['concept_id'],
                    'source_name': src['name'],
                    'target_id': tgt['concept_id'],
                    'target_name': tgt['name'],
                    'relation_type': 'tag_overlap',
                    'confidence': 0.3,
                    'status': 'candidate',
                    'shared_tags': list(shared),
                    'reason': 'tag_overlap',
                })
    return relations


def build_existing_relations(concepts: list[dict], existing_map: dict[str, str]) -> list[dict]:
    relations = []
    for c in concepts:
        name = c.get('name', '')
        cid = c.get('concept_id', '')
        existing_cid = existing_map.get(name)
        if existing_cid and existing_cid != cid:
            relations.append({
                'source_id': cid,
                'target_id': existing_cid,
                'relation_type': 'same_as_existing',
                'confidence': 0.9,
                'status': 'candidate',
                'source': 'investment_compound_learning',
            })
    return relations


# ──────────────────────────────────────────────
# 10. 저장
# ──────────────────────────────────────────────
def save_concepts(concepts: list[dict]):
    path = CONCEPTS_DIR / 'investment_concepts_latest.json'
    path.write_text(json.dumps({'concepts': concepts, 'count': len(concepts)}, ensure_ascii=False, indent=2), encoding='utf-8')


def save_relations(relations: list[dict]):
    path = CONCEPTS_DIR / 'investment_relations_latest.json'
    path.write_text(json.dumps({'relations': relations, 'count': len(relations)}, ensure_ascii=False, indent=2), encoding='utf-8')


def save_summaries(concepts: list[dict]):
    path = SUMMARIES_DIR / 'investment_summaries_latest.json'
    items = []
    for c in concepts[:50]:
        items.append({
            'concept_id': c.get('concept_id'),
            'name': c.get('name'),
            'summary': c.get('definition', '')[:300],
            'existing': c.get('existing', False),
            'tier': c.get('tier'),
        })
    path.write_text(json.dumps({'summaries': items, 'count': len(items)}, ensure_ascii=False, indent=2), encoding='utf-8')


def save_quality_metrics(metrics: dict):
    path = CONCEPTS_DIR / 'investment_quality_metrics.json'
    path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')


# ──────────────────────────────────────────────
# 11. 메인 루프
# ──────────────────────────────────────────────
def run_compound_learning(limit_files: int | None = None):
    """TEXT_LAYER 최근 파일 → 투자 개념 → 기존 5435 대조 → 관계 저장"""
    register_handlers(registry)
    txt_files = sorted(TEXT_LAYER.glob('*.txt'), key=lambda p: p.stat().st_mtime, reverse=True)
    if limit_files:
        txt_files = txt_files[:limit_files]

    all_concepts = []
    all_relations = []
    processed = 0
    global_metrics = {
        'processed_files': 0,
        'total_candidates': 0,
        'auto_approve': 0,
        'auto_reject': 0,
        'human_review': 0,
        'existing_matches': 0,
        'new_concepts': 0,
        'tag_overlap_relations': 0,
        'co_occurrence_relations': 0,
        'same_as_existing_relations': 0,
    }

    for txt_path in txt_files:
        try:
            raw = txt_path.read_text(encoding='utf-8', errors='ignore')
            raw_chunks = chunk_text(raw, source_path=str(txt_path))
            if not raw_chunks:
                continue
            doc_id = 'DOC-' + hashlib.sha256(str(txt_path).encode()).hexdigest()[:12]
            chunk_dicts = []
            for idx, ch in enumerate(raw_chunks):
                text = ch.get('content', '') or ''
                if not text.strip():
                    continue
                chunk_dicts.append({
                    'document_id': doc_id,
                    'chunk_id': f'{doc_id}-{idx:03d}',
                    'text': text,
                    'source_path': str(txt_path),
                    'page': ch.get('page', ''),
                    'chunk_type': ch.get('chunk_type', ''),
                    'heading_path': ch.get('heading_path', []),
                })
            if not chunk_dicts:
                continue

            ctx = build_default_context(str(txt_path))
            ctx.chunks = chunk_dicts
            if not all([handle_extract(ctx).success, handle_link(ctx).success, handle_rank(ctx).success, handle_merge(ctx).success]):
                continue

            concepts, existing_map = extract_investment_concepts_from_chunks(ctx.chunks)
            if not concepts:
                continue

            relations = build_existing_relations(concepts, existing_map)
            relations.extend(build_concept_relations(concepts))

            all_concepts.extend(concepts)
            all_relations.extend(relations)
            processed += 1

            # 집계
            if concepts and 'quality_metrics' in concepts[0]:
                m = concepts[0]['quality_metrics']
                global_metrics['total_candidates'] += m['total_candidates']
                global_metrics['auto_approve'] += m['auto_approve']
                global_metrics['auto_reject'] += m['auto_reject']
                global_metrics['human_review'] += m['human_review']
            global_metrics['existing_matches'] += sum(1 for c in concepts if c.get('existing'))
            global_metrics['new_concepts'] += sum(1 for c in concepts if not c.get('existing'))
            global_metrics['processed_files'] = processed
            global_metrics['tag_overlap_relations'] += sum(1 for r in relations if r['relation_type'] == 'tag_overlap')
            global_metrics['co_occurrence_relations'] += sum(1 for r in relations if r['relation_type'] == 'co_occurrence')
            global_metrics['same_as_existing_relations'] += sum(1 for r in relations if r['relation_type'] == 'same_as_existing')

        except Exception:
            continue

    save_concepts(all_concepts)
    save_relations(all_relations)
    save_summaries(all_concepts)
    save_quality_metrics(global_metrics)

    return {
        'processed_files': processed,
        'concepts_extracted': len(all_concepts),
        'relations_generated': len(all_relations),
        'quality_metrics': global_metrics,
    }


if __name__ == '__main__':
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else None
    res = run_compound_learning(limit_files=limit)
    print(json.dumps(res, ensure_ascii=False, indent=2))
