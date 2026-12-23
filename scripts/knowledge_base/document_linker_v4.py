#!/usr/bin/env python3
"""
document_linker v4: relation-type별 규칙 기반 candidate 생성.
- expands: parent term 포함 + definition overlap + domain/tag 일치
- explains: definition overlap + domain 일치
- prerequisite: explicit 패턴 + definition overlap
- similar/related: domain/tag + 높은 overlap 요구
- same_page_only 금지
"""
from __future__ import annotations

import hashlib
import re
import os
from collections import defaultdict
from typing import Any
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
ACCEPTED_REGISTRY = HERMES_HOME / "nas_learnings/quality/accepted_registry.json"


def _load_accepted() -> dict:
    import json
    with open(ACCEPTED_REGISTRY, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return {c['concept_id']: c for c in data.get('concepts', [])}


def _relation_id(a: str, b: str, rel_type: str) -> str:
    key = f"{min(a,b)}::{max(a,b)}::{rel_type}"
    return 'REL-' + hashlib.sha256(key.encode()).hexdigest()[:12]


def _normalize(text: str) -> str:
    text = text.lower()
    text = re.sub(r'[^a-z0-9가-힣]', '', text)
    return text.strip()


def _token_overlap(a: str, b: str) -> float:
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / min(len(sa), len(sb))


def _domain_match(a: dict, b: dict) -> bool:
    tags_a = set((a.get('tags', {}) or {}).get('final', []) + (a.get('tags', {}) or {}).get('auto', []))
    tags_b = set((b.get('tags', {}) or {}).get('final', []) + (b.get('tags', {}) or {}).get('auto', []))
    if tags_a and tags_b and tags_a & tags_b:
        return True
    da = (a.get('definition') or '').strip().lower()
    db = (b.get('definition') or '').strip().lower()
    if da and db and (da in db or db in da):
        return True
    return False


def build_expands(concepts: dict[str, dict]) -> list[dict]:
    links = []
    seen = set()
    for cid_a, a in concepts.items():
        term_a = _normalize(a.get('name', ''))
        def_a = _normalize(a.get('definition', ''))
        tags_a = set((a.get('tags', {}) or {}).get('final', []) + (a.get('tags', {}) or {}).get('auto', []))
        if not term_a:
            continue
        for cid_b, b in concepts.items():
            if cid_a == cid_b:
                continue
            def_b = _normalize(b.get('definition', ''))
            tags_b = set((b.get('tags', {}) or {}).get('final', []) + (b.get('tags', {}) or {}).get('auto', []))
            if term_a in def_b and tags_a & tags_b:
                pair = tuple(sorted([cid_a, cid_b]))
                if pair in seen:
                    continue
                seen.add(pair)
                overlap = _token_overlap(a.get('definition', ''), b.get('definition', ''))
                confidence = min(0.7 + overlap * 0.2, 0.9)
                links.append({
                    'relation_id': _relation_id(cid_a, cid_b, 'expands'),
                    'source_id': cid_a,
                    'target_id': cid_b,
                    'relation': 'expands',
                    'confidence': round(confidence, 4),
                    'source': 'parent_term_in_definition',
                    'status': 'candidate',
                    'reason': f"term::{a.get('name','')} in definition::{b.get('name','')}",
                })
    return links


def build_explains(concepts: dict[str, dict]) -> list[dict]:
    links = []
    seen = set()
    items = list(concepts.items())
    for i in range(len(items)):
        cid_a, a = items[i]
        da = _normalize(a.get('definition', ''))
        if not da:
            continue
        for j in range(i + 1, len(items)):
            cid_b, b = items[j]
            db = _normalize(b.get('definition', ''))
            if not db:
                continue
            if not _domain_match(a, b):
                continue
            overlap = _token_overlap(a.get('definition', ''), b.get('definition', ''))
            if overlap < 0.35:
                continue
            pair = tuple(sorted([cid_a, cid_b]))
            if pair in seen:
                continue
            seen.add(pair)
            confidence = min(overlap * 0.8, 0.9)
            links.append({
                'relation_id': _relation_id(cid_a, cid_b, 'explains'),
                'source_id': cid_a,
                'target_id': cid_b,
                'relation': 'explains',
                'confidence': round(confidence, 4),
                'source': 'definition_overlap',
                'status': 'candidate',
                'reason': f"overlap::{round(overlap,4)}",
            })
    return links


def build_prerequisite(concepts: dict[str, dict]) -> list[dict]:
    links = []
    seen = set()
    indicators = ["사전", "선수", "먼저", "기초", "필요", "전제", "알아야"]
    for cid_a, a in concepts.items():
        content = a.get('definition', '')
        if not content:
            continue
        norm_content = _normalize(content)
        for indicator in indicators:
            norm_indicator = _normalize(indicator)
            if norm_indicator not in norm_content:
                continue
            pos = norm_content.find(norm_indicator) + len(norm_indicator)
            tail = norm_content[pos:pos+40]
            m = re.search(r'([가-힣a-z0-9]{2,}(?:[가-힣a-z0-9 ]{0,10}))', tail)
            if not m:
                continue
            term = m.group(1).strip()
            norm_term = _normalize(term)
            for cid_b, b in concepts.items():
                if cid_a == cid_b:
                    continue
                if norm_term == _normalize(b.get('name', '')) and _domain_match(a, b):
                    pair = tuple(sorted([cid_a, cid_b]))
                    if pair in seen:
                        continue
                    seen.add(pair)
                    overlap = _token_overlap(content, b.get('definition', ''))
                    confidence = min(0.6 + overlap * 0.3, 0.9)
                    links.append({
                        'relation_id': _relation_id(cid_a, cid_b, 'prerequisite'),
                        'source_id': cid_a,
                        'target_id': cid_b,
                        'relation': 'prerequisite',
                        'confidence': round(confidence, 4),
                        'source': 'prerequisite_pattern',
                        'status': 'candidate',
                        'reason': f"indicator::{indicator}::{term}",
                    })
    return links


def build_candidates(min_confidence: float = 0.55) -> list[dict]:
    concepts = _load_accepted()
    links = []
    links.extend(build_expands(concepts))
    links.extend(build_explains(concepts))
    links.extend(build_prerequisite(concepts))
    # filter by confidence
    links = [l for l in links if l['confidence'] >= min_confidence]
    links.sort(key=lambda x: (-x['confidence'], x['source_id'], x['target_id']))
    return links


if __name__ == '__main__':
    import json
    links = build_candidates()
    out = HERMES_HOME / "nas_learnings/quality/relation_candidates_v4.json"
    with open(out, 'w', encoding='utf-8') as f:
        json.dump({'count': len(links), 'relations': links}, f, ensure_ascii=False, indent=2)
    print('generated', len(links), 'candidates ->', out)
    from collections import Counter
    print('relation types', dict(Counter(l['relation'] for l in links)))
