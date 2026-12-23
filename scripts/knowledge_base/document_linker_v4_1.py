import os
from pathlib import Path
HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

"""
document_linker v4.1: V2 파이프라인용 문서 연결기
입력: Extractor 출력 concepts dict
출력: relations list (REL- 식별자)
"""
import hashlib, re, json
from collections import defaultdict
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
REG_PATH = HERMES_HOME / "runtime/registry/knowledge_registry.json"
OUT_PATH = HERMES_HOME / "nas_learnings/relations/relation_candidates.json"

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
    if a.get('domain') and b.get('domain') and a['domain'] == b['domain']:
        return True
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
        if not term_a:
            continue
        for cid_b, b in concepts.items():
            if cid_a == cid_b:
                continue
            def_b = _normalize(b.get('definition', ''))
            if term_a in def_b and _domain_match(a, b):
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
            if overlap < 0.30:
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
    name_to_id = {c['name']: cid for cid, c in concepts.items()}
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
            if norm_term in name_to_id:
                cid_b = name_to_id[norm_term]
                if cid_a == cid_b:
                    continue
                if _domain_match(a, concepts[cid_b]):
                    pair = tuple(sorted([cid_a, cid_b]))
                    if pair in seen:
                        continue
                    seen.add(pair)
                    overlap = _token_overlap(content, concepts[cid_b].get('definition', ''))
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

def build_hierarchy_relations(concepts: dict[str, dict]) -> list[dict]:
    links = []
    seen = set()
    for cid, c in concepts.items():
        h = c.get('hierarchy', {}) or {}
        parents = h.get('parent_candidates', []) or []
        children = h.get('child_candidates', []) or []
        for pid in parents:
            if pid == cid:
                continue
            pair = tuple(sorted([cid, pid]))
            if pair in seen:
                continue
            seen.add(pair)
            links.append({
                'relation_id': _relation_id(cid, pid, 'prerequisite'),
                'source_id': pid,
                'target_id': cid,
                'relation': 'prerequisite',
                'confidence': 0.65,
                'source': 'hierarchy_parent',
                'status': 'candidate',
                'reason': f"parent::{concepts.get(pid,{}).get('name','')}->{c.get('name','')}",
            })
        for chid in children:
            if chid == cid:
                continue
            pair = tuple(sorted([cid, chid]))
            if pair in seen:
                continue
            seen.add(pair)
            links.append({
                'relation_id': _relation_id(cid, chid, 'expands'),
                'source_id': cid,
                'target_id': chid,
                'relation': 'expands',
                'confidence': 0.65,
                'source': 'hierarchy_child',
                'status': 'candidate',
                'reason': f"child::{c.get('name','')}->{concepts.get(chid,{}).get('name','')}",
            })
    return links

def build_relations(concepts: dict[str, dict]) -> list[dict]:
    links = []
    links.extend(build_expands(concepts))
    links.extend(build_explains(concepts))
    links.extend(build_prerequisite(concepts))
    links.extend(build_hierarchy_relations(concepts))
    links.sort(key=lambda x: (-x['confidence'], x['source_id'], x['target_id']))
    return links


def main():
    with REG_PATH.open('r', encoding='utf-8') as f:
        data = json.load(f)
    concepts = data.get('concepts', {})
    if isinstance(concepts, list):
        concepts = {c['concept_id']: c for c in concepts}

    links = build_relations(concepts)

    out = {
        'count': len(links),
        'relations': links,
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open('w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    from collections import Counter
    rel_types = Counter(l['relation'] for l in links)
    print('generated', len(links), 'candidates ->', OUT_PATH)
    print('relation types', dict(rel_types))
    print('source types', dict(Counter(l['source'] for l in links)))

if __name__ == '__main__':
    main()
