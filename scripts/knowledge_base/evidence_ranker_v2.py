#!/usr/bin/env python3
"""
evidence_ranker_v2: relation-type별 evidence weight 적용.
입력: relation_candidates_v4.json / concept_registry.json
출력: evidence_scored.json / relation_scored.jsonl
"""
from __future__ import annotations

import json
import os
from collections import Counter
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

BASE = HERMES_HOME / "nas_learnings"
candidates_path = BASE / 'quality/relation_candidates_v4_1.json'
concept_path = BASE / 'knowledge/knowledge_registry.json'
out_json = BASE / 'quality/relation_scored_v4_1.json'
out_jsonl = BASE / 'quality/relation_scored_v4_1.jsonl'

WEIGHT = {
    'explains': {'definition_overlap': 0.35, 'domain_match': 0.20, 'same_document': 0.05},
    'expands': {'parent_term_in_definition': 0.40, 'definition_overlap': 0.20, 'domain_match': 0.20},
    'prerequisite': {'prerequisite_pattern': 0.30, 'definition_overlap': 0.20, 'domain_match': 0.20},
    'similar': {'high_definition_overlap': 0.25, 'domain_match': 0.15},
    'related': {'same_page': 0.05, 'tag_overlap': 0.10, 'definition_overlap': 0.15},
    'hierarchy_parent': {'hierarchy_parent': 0.35, 'domain_match': 0.20},
    'hierarchy_child': {'hierarchy_child': 0.30, 'domain_match': 0.20},
}


def load_concept_index() -> dict[str, dict]:
    with concept_path.open('r', encoding='utf-8') as f:
        data = json.load(f)
    return data.get('concepts', {})


def _domain_match_rich(source_id: str, target_id: str, concepts: dict[str, dict]) -> bool:
    a = concepts.get(source_id, {})
    b = concepts.get(target_id, {})
    if a.get('domain') and b.get('domain') and a['domain'] == b['domain']:
        return True
    tags_a = set((a.get('tags', {}) or {}).get('final', []) + (a.get('tags', {}) or {}).get('auto', []))
    tags_b = set((b.get('tags', {}) or {}).get('final', []) + (b.get('tags', {}) or {}).get('auto', []))
    if tags_a and tags_b and tags_a & tags_b:
        return True
    return False


def score_relation(relation: dict, concepts: dict[str, dict]) -> dict:
    rel_type = relation.get('relation', 'related')
    weights = WEIGHT.get(rel_type, {'definition_overlap': 0.1, 'domain_match': 0.05})
    score = 0.0
    reasons = []
    src = relation.get('source', '')
    if src in weights:
        score += weights[src]
        reasons.append(f"source::{src}")
    if _domain_match_rich(relation.get('source_id'), relation.get('target_id'), concepts):
        score += 0.15
        reasons.append('domain_match')
    # concept quality bonus
    source_id = relation.get('source_id')
    target_id = relation.get('target_id')
    for cid in [source_id, target_id]:
        c = concepts.get(cid, {})
        if c.get('confidence', 0) >= 0.8:
            score += 0.05
            reasons.append('high_confidence_concept')
        q = ((c.get('quality') or {}).get('score', 0))
        if q >= 0.9:
            score += 0.05
            reasons.append('high_quality_score')
    score = max(0.0, min(1.0, round(score, 4)))
    grade = 'A' if score >= 0.75 else 'B' if score >= 0.55 else 'C' if score >= 0.35 else 'reject'
    decision = 'promote' if score >= 0.70 else 'hold' if score >= 0.40 else 'reject'
    return {
        'relation_id': relation.get('relation_id'),
        'source_id': source_id,
        'target_id': target_id,
        'relation': rel_type,
        'confidence': relation.get('confidence'),
        'evidence_score': score,
        'grade': grade,
        'decision': decision,
        'reasons': reasons,
    }


def main():
    with candidates_path.open('r', encoding='utf-8') as f:
        data = json.load(f)
    relations = data.get('relations', [])
    concepts = load_concept_index()
    scored = [score_relation(r, concepts) for r in relations]
    scored.sort(key=lambda x: (-x['evidence_score'], x['source_id'], x['target_id']))
    with out_json.open('w', encoding='utf-8') as f:
        json.dump({'count': len(scored), 'relations': scored}, f, ensure_ascii=False, indent=2)
    with out_jsonl.open('w', encoding='utf-8') as f:
        for r in scored:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print('scored', len(scored))
    print('grade distribution', dict(Counter(r['grade'] for r in scored)))
    print('decision distribution', dict(Counter(r['decision'] for r in scored)))
    print('relation distribution', dict(Counter(r['relation'] for r in scored)))


if __name__ == '__main__':
    main()
