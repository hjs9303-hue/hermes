import os
from pathlib import Path
import json, re
from collections import defaultdict

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

"""
concept_extractor_v2_5 — V2 파이프라인용 개념 추출기
입력: Chunker 출력 (개별 청크 dict)
출력: 개념 dict (CON- 식별자)
정본: concept_registry 38개 개념과 강제 연결하지 않음
"""

DOMAIN_KEYWORDS = {
    '열역학': ['열역학', '카르노', '엔트로피', '내부에너지', '엔탈피', '정적비열', '정압비열', '열기관', '절대일'],
    '유체역학': ['유체', '압축기', '터빈', '레이놀즈', '마찰계수', '층류', '난류'],
    '기계설계': ['기계설계', '응력', '변형', '기어', '베어링', '연삭', '삼각나사', '연성재료', '취성재료'],
    '동력전달': ['동력전달', '축', '클러치', '브레이크', '전달장치'],
    '열전달': ['열전달', '전도', '대류', '복사', '비열'],
}


def infer_domain(name: str, definition: str) -> str:
    text = f"{name} {definition}"
    best_domain = 'general'
    best_count = 0
    for domain, keywords in DOMAIN_KEYWORDS.items():
        count = sum(1 for kw in keywords if kw in text)
        if count > best_count:
            best_count = count
            best_domain = domain
    return best_domain


def infer_annotation_type(name: str, definition: str) -> str:
    if '면접' in name or '인성' in name or '경험' in name:
        return 'interview_question'
    if 'NCS' in name or '합격' in name:
        return 'exam_point'
    if '응급' in name or '매뉴얼' in name:
        return 'procedure'
    if '법령' in name or '법' in name:
        return 'regulation'
    if '복원' in name:
        return 'exam_point'
    if '모의' in name or '질문' in name:
        return 'interview_question'
    return 'exam_point'


def migrate_accepted(old: dict) -> dict:
    """V2: Chunker 출력을 concept dict로 변환. 입력 old의 source_chunks를 우선 사용."""
    cid = old.get('concept_id', '')
    term = old.get('term', old.get('name', ''))
    definition = old.get('definition', '') or ''
    quality = old.get('quality', 'accepted')
    source = old.get('source', {}) or {}
    source_type = source.get('type', 'text')
    structure = source.get('structure', {}) or {}

    # V2: 입력 old의 source_chunks를 1순위로 사용
    tags = old.get('tags', {}) or {}
    if not tags.get('final') and not tags.get('auto'):
        inferred = [term]
        if definition:
            tokens = re.findall(r'[가-힣]{2,}', definition)
            inferred.extend(tokens[:5])
        tags = {'auto': inferred, 'manual': [], 'final': inferred[:3]}

    source_chunks = old.get('source_chunks', []) or []
    if not source_chunks and source:
        source_chunks = [{
            'document_id': source.get('document_id', source.get('doc_id', '')),
            'page': source.get('page', ''),
            'chunk_id': source.get('chunk_id', ''),
        }]

    evidence = []
    for sc in source_chunks[:3]:
        evidence.append({
            'source_document': sc.get('document_id', ''),
            'page': sc.get('page', ''),
            'chunk_id': sc.get('chunk_id', ''),
            'confidence_contribution': 1.0 / max(len(source_chunks), 1),
            'source_type': source_type,
            'structure': structure,
        })

    domain = infer_domain(term, definition)

    return {
        'concept_id': cid,
        'name': term,
        'normalized_name': term.lower().strip(),
        'type': 'knowledge_concept',
        'domain': domain,
        'category': '',
        'definition': definition,
        'aliases': [],
        'hierarchy': {
            'parent_candidates': [],
            'child_candidates': [],
        },
        'relations_hint': {
            'component_of': [],
            'depends_on': [],
            'prerequisite_candidates': [],
            'expands_candidates': [],
        },
        'tags': tags,
        'difficulty': old.get('difficulty', 'intermediate'),
        'confidence': old.get('confidence', 0.5),
        'quality': {
            'score': 1.0 if quality == 'accepted' else 0.5,
            'status': quality,
        },
        'evidence': evidence,
        'source_chunks': source_chunks,
        'created_at': old.get('created_at', ''),
    }


# V2: import 시 부수효과 없음
# 기존 migration 실행 코드는 필요 시 별도 스크립트로 분리
