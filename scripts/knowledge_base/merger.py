"""
merger v2: V2 파이프라인용 지식 객체 생성기
입력: Extractor CON- concept dict + Rank relations list
출력: OBJ- knowledge object dict
"""
import hashlib
from datetime import datetime, timezone
from pathlib import Path


def _concept_id_hash(concept_id: str) -> str:
    """concept_id 기반 object_id 생성. OBJ- + SHA256[:16]"""
    h = hashlib.sha256(concept_id.encode()).hexdigest()[:16]
    return f"OBJ-{h}"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_knowledge_object(concept: dict, relations: list[dict]) -> dict:
    """V2: CON- concept + relations → OBJ- knowledge object."""
    if not concept:
        return {}

    concept_id = concept.get('concept_id', '')
    obj = {
        'object_id': _concept_id_hash(concept_id),
        'concept_id': concept_id,
        'name': concept.get('name', ''),
        'definition': concept.get('definition', ''),
        'domain': concept.get('domain', ''),
        'type': concept.get('type', 'knowledge_concept'),
        'aliases': concept.get('aliases', []) or [],
        'tags': concept.get('tags', {}) or {},
        'source_chunks': concept.get('source_chunks', []) or [],
        'evidence': concept.get('evidence', []) or [],
        'relations': relations or [],
        'quality': {
            'concept_confidence': concept.get('confidence', 0.5),
            'relation_summary': _relation_summary(relations),
            'status': concept.get('quality', {}).get('status', 'accepted') if isinstance(concept.get('quality'), dict) else 'accepted',
        },
        'created_at': concept.get('created_at') or _now_iso(),
        'updated_at': _now_iso(),
    }
    return obj


def _relation_summary(relations: list[dict]) -> dict:
    summary = {'confirmed': 0, 'candidate': 0, 'rejected': 0, 'total': 0}
    for r in relations:
        st = r.get('status', '')
        if st in summary:
            summary[st] += 1
        summary['total'] += 1
    return summary


def merge_pair(primary: dict, secondary: dict) -> dict:
    """레거시 호환성 유지. V2에서는 build_knowledge_object 사용."""
    if not primary or not secondary:
        return primary or secondary or {}

    merged = dict(primary)
    # content → definition 매핑
    if len(secondary.get('content', '') or '') >= len(merged.get('content', '') or ''):
        merged['content'] = secondary.get('content', merged.get('content', ''))
    if secondary.get('title') and not merged.get('title'):
        merged['title'] = secondary['title']
    if secondary.get('name') and not merged.get('name'):
        merged['name'] = secondary['name']

    # aliases/tags 합집합
    for key in ['aliases', 'tags']:
        a = set(merged.get(key, []) or [])
        b = set(secondary.get(key, []) or [])
        merged[key] = sorted(a | b)

    merged['updated_at'] = _now_iso()
    merged['deprecated'] = False
    merged['deprecation_reason'] = ''
    return merged


def _norm(s: str) -> str:
    if not s:
        return ''
    return ' '.join(s.strip().split()).lower()
