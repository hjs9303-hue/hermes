"""
confidence_filter v2: V2 파이프라인용 신뢰도 평가기
입력: Linker 출력 relations list (REL-)
출력: 평가된 relations list (status: confirmed/candidate/rejected)
"""
from typing import Any


def _confidence_for(link: dict, source_obj: dict | None, target_obj: dict | None) -> float:
    """관계 후보의 confidence를 계산한다. 0.0~1.0."""
    score = 0.0
    # base from link weight
    score += float(link.get('confidence', 0.5) or 0.5) * 0.4

    # source/target evidence richness
    if source_obj:
        ev = len(source_obj.get('evidence', []) or [])
        score += min(ev / 5.0, 1.0) * 0.2
        if source_obj.get('source_chunks'):
            score += 0.1

    if target_obj:
        ev = len(target_obj.get('evidence', []) or [])
        score += min(ev / 5.0, 1.0) * 0.2
        if target_obj.get('source_chunks'):
            score += 0.1

    # relation source bonus
    src = link.get('source', '')
    if src == 'shared_concept':
        score += 0.15
    elif src == 'same_page':
        score += 0.05
    elif src == 'tag_overlap':
        score += 0.05
    elif src == 'page_proximity':
        score += 0.05

    return max(min(round(score, 4), 1.0), 0.0)


def _reasons_for(link: dict, source_obj: dict | None, target_obj: dict | None) -> list[str]:
    reasons: list[str] = []
    src = link.get('source', '')
    if src:
        reasons.append(src)
    if source_obj and source_obj.get('source_chunks'):
        reasons.append('source_has_source_chunks')
    if target_obj and target_obj.get('source_chunks'):
        reasons.append('target_has_source_chunks')
    return reasons


def evaluate_relations(relations: list[dict], concepts_by_id: dict[str, dict] | None = None) -> list[dict]:
    """V2: Linker 출력 relations list를 입력받아 신뢰도를 재평가한다."""
    evaluated = []
    for link in relations:
        link = dict(link)
        src_id = link.get('source_id', '')
        tgt_id = link.get('target_id', '')
        src_obj = concepts_by_id.get(src_id) if concepts_by_id else None
        tgt_obj = concepts_by_id.get(tgt_id) if concepts_by_id else None
        conf = _confidence_for(link, src_obj, tgt_obj)
        reasons = _reasons_for(link, src_obj, tgt_obj)
        link['confidence'] = conf
        link['reasons'] = reasons
        if conf >= 0.75:
            link['status'] = 'confirmed'
        elif conf >= 0.55:
            link['status'] = 'candidate'
        else:
            link['status'] = 'rejected'
        evaluated.append(link)
    return evaluated


def get_high_confidence_relations(relations: list[dict], relation: str = '', min_confidence: float = 0.75) -> list[dict]:
    """V2: relations list에서 고신뢰도 관계만 반환."""
    out = []
    for link in relations:
        if link.get('status') != 'confirmed':
            continue
        conf = float(link.get('confidence', 0) or 0)
        if conf < min_confidence:
            continue
        if relation and link.get('relation') != relation:
            continue
        out.append({
            'relation_id': link.get('relation_id', ''),
            'source_id': link.get('source_id', ''),
            'target_id': link.get('target_id', ''),
            'relation': link.get('relation', ''),
            'confidence': conf,
            'reasons': link.get('reasons', []),
        })
    return out
