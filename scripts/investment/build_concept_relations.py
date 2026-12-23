#!/usr/bin/env python3
"""
150개 구조화 개념 → 관계 후보 자동 생성
- 같은 태그 공유 → 관련성 후보
- 정의 문장 키워드 중복 → 관련성 후보  
- 기존 5435 concept과 의미 유사도 → 후보
- confidence 점수 부여
"""
import json, re
from pathlib import Path
from collections import defaultdict, Counter

BASE = Path('/home/fred9303/.hermes/nas_learnings')
structured_path = BASE / 'concepts' / 'investment_concepts_150_structured.json'
out_path = BASE / 'concepts' / 'investment_concepts_150_relations.json'

# 5435 existing concepts: fetch via DB
existing_names = []
try:
    import psycopg2
    from libs.core.db_config import get_knowledge_db_config
    conn = psycopg2.connect(**get_knowledge_db_config())
    cur = conn.cursor()
    cur.execute("SELECT concept_id, name FROM concepts WHERE domain = 'investment_knowledge' OR domain = 'investment'")
    existing_names = [(str(r[0]), str(r[1])) for r in cur.fetchall()]
    cur.close()
    conn.close()
except Exception as e:
    print('DB fetch failed:', e)

obj = json.loads(structured_path.read_text(encoding='utf-8'))
items = obj.get('items', [])

# 1. tag-based relations
tag_to_indices = defaultdict(list)
for it in items:
    for t in it.get('tags', []):
        if t != 'noise':
            tag_to_indices[t].append(it['index'])

# 2. keyword extraction from definition
stop = {
    'the','a','an','is','are','was','were','be','been','being','have','has','had',
    'do','does','did','will','would','could','should','may','might','shall','can',
    'this','that','these','those','it','its','i','me','my','we','our','you','your',
    'he','she','they','them','their','what','which','who','whom','when','where','why',
    'how','all','each','every','both','few','more','most','other','some','such','no',
    'not','only','own','same','so','than','too','very','just','because','but','and',
    'or','if','while','although','though','even','from','to','in','out','on','off',
    'over','under','again','further','then','once','here','there','up','down','with',
    'about','against','between','through','during','before','after','above','below',
    'into','through','above','below','between','through','during','before','after',
    'of','at','by','for','with','about','against','between','into','through','during',
    'before','after','above','below','to','from','up','down','in','out','on','off',
    'over','under','again','further','then','once'
}

def keywords(text: str) -> set:
    words = re.findall(r'[a-zA-Z]{3,}', text.lower())
    return {w for w in words if w not in stop}

relations = []

# tag-based candidates
seen_pairs = set()
for tag, idxs in tag_to_indices.items():
    if len(idxs) < 2:
        continue
    for a in idxs:
        for b in idxs:
            if a >= b:
                continue
            pair = (a, b)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            shared = [tag]
            confidence = 0.6 if len(idxs) <= 5 else 0.5
            relations.append({
                'source_index': a,
                'target_index': b,
                'relation_type': 'related_by_tag',
                'confidence': confidence,
                'tags_shared': shared,
                'status': 'candidate',
            })

# keyword-overlap candidates
for i in range(len(items)):
    for j in range(i+1, len(items)):
        if (i+1, j+1) in seen_pairs:
            continue
        ki = keywords(items[i].get('definition', '') + ' ' + items[i].get('name', ''))
        kj = keywords(items[j].get('definition', '') + ' ' + items[j].get('name', ''))
        overlap = ki & kj
        if len(overlap) >= 3:
            seen_pairs.add((i+1, j+1))
            confidence = min(0.9, 0.4 + 0.1 * len(overlap))
            relations.append({
                'source_index': i+1,
                'target_index': j+1,
                'relation_type': 'related_by_keyword',
                'confidence': round(confidence, 2),
                'keywords': sorted(overlap)[:10],
                'status': 'candidate',
            })

# existing-5435 matches
for it in items:
    name = it.get('name', '')
    defn = it.get('definition', '')
    if not name:
        continue
    n_lower = name.lower()
    d_lower = defn.lower()
    for cid, ename in existing_names:
        if ename.lower() == n_lower or (len(ename) > 3 and ename.lower() in d_lower):
            it['existing_concept_id'] = cid
            relations.append({
                'source_index': it['index'],
                'target_id': cid,
                'relation_type': 'matches_existing',
                'confidence': 0.9,
                'existing_name': ename,
                'status': 'candidate',
            })
            break

out = {
    'items': items,
    'relations': relations,
    'count': len(items),
    'relation_count': len(relations),
    'status': 'relation_candidates',
}
out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
print('wrote', out_path)
print('relations generated:', len(relations))
print('by type:')
for k,v in Counter(r['relation_type'] for r in relations).most_common():
    print(v, k)
