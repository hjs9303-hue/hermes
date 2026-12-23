#!/usr/bin/env python3
"""
knowledge_registry enrichment: domain + hierarchy candidates
입력: knowledge/knowledge_registry.json
출력: knowledge/knowledge_registry.json (갱신)
"""
from __future__ import annotations

import json, re
import os
from collections import defaultdict
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

BASE = HERMES_HOME / "nas_learnings"
reg_path = BASE / 'knowledge/knowledge_registry.json'

with reg_path.open('r', encoding='utf-8') as f:
    data = json.load(f)

concepts = data.get('concepts', {})
if isinstance(concepts, list):
    concepts = {c['concept_id']: c for c in concepts}

# Enhanced domain ontology
DOMAIN_KEYWORDS = {
    '열역학': ['열역학', '카르노', '엔트로피', '내부에너지', '엔탈피', '정적비열', '정압비열', '열기관', '절대일', '열효율', '열평형'],
    '유체역학': ['유체', '압축기', '터빈', '레이놀즈', '마찰계수', '층류', '난류', '가스터빈', '이상사이클', '등적사이클', '연소기'],
    '기계설계': ['기계설계', '응력', '변형', '기어', '베어링', '연삭', '삼각나사', '연성재료', '취성재료', '피로', '강도'],
    '동력전달': ['동력전달', '축', '클러치', '브레이크', '전달장치', '감속기'],
    '열전달': ['열전달', '전도', '대류', '복사', '비열', '열관류', '열저항'],
    '재료역학': ['재료', '인장', '압축', '전단', '탄성', '소성', '경도', '시험'],
    '기계가공': ['가공', '절삭', '연삭', '용접', '주조', '단조', '열처리', '담금질', '템퍼링'],
    '철도운영': ['철도', '코레일', '열차', '신호', '운전', '차량', '선로'],
}

# Hierarchy rules: parent -> children
HIERARCHY_RULES = {
    '열역학': ['정적비열', '정압비열', '엔트로피', '내부에너지', '엔탈피', '절대일', '카르노'],
    '유체역학': ['유체', '압축기', '터빈', '연소기', '레이놀즈'],
    '기계설계': ['응력', '변형', '기어', '베어링', '삼각나사'],
    '열전달': ['정적비열', '정압비열', '비열'],
    '기계가공': ['연삭효율', '삼각나사'],
    '동력전달': ['기어', '베어링', '축'],
}

COMPONENT_RULES = {
    '가스터빈': ['압축기', '연소기', '터빈'],
    '이상사이클': ['압축기', '연소기', '터빈'],
    '등적사이클': ['압축기', '연소기', '터빈'],
}

def infer_domain_enhanced(name: str, definition: str, tags: dict) -> str:
    text = f"{name} {definition}"
    # 1. tags final/auto priority
    tag_list = []
    if isinstance(tags, dict):
        tag_list = (tags.get('final') or []) + (tags.get('auto') or [])
    for tag in tag_list:
        for domain, keywords in DOMAIN_KEYWORDS.items():
            if tag in keywords:
                return domain
    # 2. title keyword
    for domain, keywords in DOMAIN_KEYWORDS.items():
        for kw in keywords:
            if kw in name:
                return domain
    # 3. definition keyword
    best_domain = 'general'
    best_count = 0
    for domain, keywords in DOMAIN_KEYWORDS.items():
        count = sum(1 for kw in keywords if kw in text)
        if count > best_count:
            best_count = count
            best_domain = domain
    return best_domain

def build_hierarchy(concepts: dict[str, dict]) -> dict[str, list[str]]:
    # Initialize
    parents = {cid: [] for cid in concepts}
    children = {cid: [] for cid in concepts}
    name_to_id = {c['name']: cid for cid, c in concepts.items()}
    
    # Apply hierarchy rules
    for parent_name, child_names in HIERARCHY_RULES.items():
        if parent_name in name_to_id:
            pid = name_to_id[parent_name]
            for child_name in child_names:
                if child_name in name_to_id:
                    cid = name_to_id[child_name]
                    if pid not in parents[cid]:
                        parents[cid].append(pid)
                    if cid not in children[pid]:
                        children[pid].append(cid)
    
    # Component rules
    for parent_name, component_names in COMPONENT_RULES.items():
        if parent_name in name_to_id:
            pid = name_to_id[parent_name]
            for comp_name in component_names:
                if comp_name in name_to_id:
                    cid = name_to_id[comp_name]
                    if pid not in parents[cid]:
                        parents[cid].append(pid)
                    if cid not in children[pid]:
                        children[pid].append(cid)
    
    return parents, children

def main():
    parents, children = build_hierarchy(concepts)
    
    domain_counts = defaultdict(int)
    parent_fill = 0
    comp_fill = 0
    
    for cid, c in concepts.items():
        # enrich domain
        domain = infer_domain_enhanced(c.get('name', ''), c.get('definition', ''), c.get('tags', {}))
        c['domain'] = domain
        domain_counts[domain] += 1
        
        # enrich hierarchy
        c['hierarchy'] = {
            'parent_candidates': parents.get(cid, []),
            'child_candidates': children.get(cid, []),
        }
        
        # enrich relations_hint from hierarchy
        comp_of = []
        depends_on = []
        prereq_candidates = []
        expands_candidates = []
        
        for pid in parents.get(cid, []):
            pname = concepts.get(pid, {}).get('name', '')
            depends_on.append(pid)
            prereq_candidates.append(pid)
            if pname in ['열역학', '유체역학', '기계설계']:
                expands_candidates.append(pid)
        
        for chid in children.get(cid, []):
            chname = concepts.get(chid, {}).get('name', '')
            expands_candidates.append(chid)
        
        c['relations_hint'] = {
            'component_of': comp_of,
            'depends_on': depends_on,
            'prerequisite_candidates': prereq_candidates,
            'expands_candidates': expands_candidates,
        }
        
        if parents.get(cid):
            parent_fill += 1
        if comp_of:
            comp_fill += 1
    
    # stats
    total = len(concepts)
    domain_fill = sum(1 for c in concepts.values() if c.get('domain') and c['domain'] != 'general')
    hierarchy_fill = sum(1 for c in concepts.values() if c.get('hierarchy', {}).get('parent_candidates') or c.get('hierarchy', {}).get('child_candidates'))
    
    # write back
    with reg_path.open('w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    print('enriched knowledge_registry')
    print('total', total)
    print('domain distribution', dict(sorted(domain_counts.items(), key=lambda x: -x[1])))
    print('domain fill', round(domain_fill / total, 4))
    print('hierarchy fill', round(hierarchy_fill / total, 4))
    print('parent fill', round(parent_fill / total, 4))
    print('component fill', round(comp_fill / total, 4))

if __name__ == '__main__':
    main()
