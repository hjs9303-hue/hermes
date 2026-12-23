#!/usr/bin/env python3
"""
measure_concept_quality.py: 5435 concepts/relations/objects의 저품질/비정원 데이터를 측정한다.
"""
import json
from pathlib import Path
from collections import Counter

BASE = Path('/home/fred9303/.hermes/knowledge')
CONCEPTS_DIR = BASE / 'concepts'
RELATIONS_DIR = BASE / 'relations'
OBJECTS_DIR = BASE / 'objects'


def measure_concepts():
    total = 0
    empty_name = 0
    dot_name = 0
    json_name = 0
    no_source_type = 0
    non_canonical_type = 0
    non_canonical_domain = 0
    type_dist = Counter()
    domain_dist = Counter()
    source_type_dist = Counter()

    canonical_types = {
        "event_concept", "knowledge_concept", "investment_case",
        "observation_candidate", "educational_material", "asset", "judgment_element",
    }
    canonical_domains = {"investment", "general"}

    for fp in CONCEPTS_DIR.glob('*.json'):
        total += 1
        try:
            data = json.loads(fp.read_text())
        except Exception:
            continue
        name = (data.get('name') or '').strip()
        ctype = data.get('type', '')
        domain = data.get('domain', '')
        stype = (data.get('source_type') or '').strip()

        type_dist[ctype or '(empty)'] += 1
        domain_dist[domain or '(empty)'] += 1
        source_type_dist[stype or '(empty)'] += 1

        if not name:
            empty_name += 1
        if name == '.':
            dot_name += 1
        if name.startswith('{') or name.startswith('['):
            json_name += 1
        if not stype:
            no_source_type += 1
        if ctype not in canonical_types:
            non_canonical_type += 1
        if domain not in canonical_domains:
            non_canonical_domain += 1

    print('=== concepts quality ===')
    print(f'total: {total}')
    print(f'empty_name: {empty_name}')
    print(f'dot_name: {dot_name}')
    print(f'json_name: {json_name}')
    print(f'no_source_type: {no_source_type}')
    print(f'non_canonical_type: {non_canonical_type}')
    print(f'non_canonical_domain: {non_canonical_domain}')
    print('type_dist:', dict(type_dist.most_common(10)))
    print('domain_dist:', dict(domain_dist.most_common(10)))
    print('source_type_dist:', dict(source_type_dist.most_common(10)))


def measure_relations():
    total = 0
    non_canonical_type = 0
    non_canonical_status = 0
    rel_type_dist = Counter()
    status_dist = Counter()
    source_dist = Counter()

    canonical_types = {
        "related", "derived_from", "evidence_for", "contradicts",
        "prerequisite", "example_of", "resulted_in", "analyzes_asset",
        "references", "explains", "expands",
    }
    canonical_status = {"candidate", "confirmed", "active", "deprecated", "rejected"}

    for fp in RELATIONS_DIR.glob('*.json'):
        total += 1
        try:
            data = json.loads(fp.read_text())
        except Exception:
            continue
        rtype = data.get('relation_type', data.get('relation', ''))
        status = (data.get('status') or 'candidate').strip()
        source = (data.get('source') or '').strip()

        rel_type_dist[rtype or '(empty)'] += 1
        status_dist[status] += 1
        source_dist[source or '(empty)'] += 1

        if rtype not in canonical_types:
            non_canonical_type += 1
        if status not in canonical_status:
            non_canonical_status += 1

    print('\n=== relations quality ===')
    print(f'total: {total}')
    print(f'non_canonical_type: {non_canonical_type}')
    print(f'non_canonical_status: {non_canonical_status}')
    print('rel_type_dist:', dict(rel_type_dist.most_common(10)))
    print('status_dist:', dict(status_dist.most_common(10)))
    print('source_dist:', dict(source_dist.most_common(10)))


def measure_objects():
    total = 0
    non_canonical_type = 0
    non_canonical_domain = 0
    type_dist = Counter()
    domain_dist = Counter()

    canonical_types = {
        "knowledge_concept", "event_concept", "investment_case",
        "observation_candidate", "educational_material", "asset", "judgment_element",
        "video_transcript", "news_knowledge_object", "chart_data", "image_analysis",
    }
    canonical_domains = {"investment", "general", "youtube", "news"}

    for fp in OBJECTS_DIR.glob('*.json'):
        total += 1
        try:
            data = json.loads(fp.read_text())
        except Exception:
            continue
        otype = data.get('type', '')
        domain = data.get('domain', '')

        type_dist[otype or '(empty)'] += 1
        domain_dist[domain or '(empty)'] += 1

        if otype not in canonical_types:
            non_canonical_type += 1
        if domain not in canonical_domains:
            non_canonical_domain += 1

    print('\n=== objects quality ===')
    print(f'total: {total}')
    print(f'non_canonical_type: {non_canonical_type}')
    print(f'non_canonical_domain: {non_canonical_domain}')
    print('type_dist:', dict(type_dist.most_common(10)))
    print('domain_dist:', dict(domain_dist.most_common(10)))


if __name__ == '__main__':
    measure_concepts()
    measure_relations()
    measure_objects()
