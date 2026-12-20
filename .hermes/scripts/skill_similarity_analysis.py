#!/usr/bin/env python3
"""Full functional similarity analysis for 920 skills.

Approach:
1. Extract normalized keywords from name + category
2. Find candidate duplicate pairs by keyword overlap (Jaccard)
3. For high-overlap pairs, read actual SKILL.md and compare responsibility/input/output
4. Output merge groups: full-duplicate, partial-duplicate, independent, remove-candidate
"""
import json, re, hashlib
from pathlib import Path
from collections import defaultdict

BASE = Path('/home/fred9303/.hermes')
idx = json.loads((BASE/'runtime/registry/skills_index.json').read_text())['skills']

# Normalize name to keyword set
def name_keywords(name):
    parts = re.split(r'[-_]', name.lower())
    # Remove common stop words
    stops = {'and','the','for','from','to','of','in','on','with','by','vs','v','v2','v3','v4'}
    return {p for p in parts if p and p not in stops and len(p) > 2}

# Candidate pairs: Jaccard >= 0.5 on name keywords
pairs = []
for i in range(len(idx)):
    for j in range(i+1, len(idx)):
        s1, s2 = idx[i], idx[j]
        # Skip if either is a core skill representative
        core_names = {'knowledge-dedup-ops','concept-network-ops','governance-conflict-detector',
                      'knowledge-quality-audit','knowledge-gap-discovery','concept-extraction-ops',
                      'knowledge-temporal-stewardship','knowledge-action-bridge','decision-delta-verifier',
                      'knowledge-system-maintainer'}
        if s1['name'] in core_names or s2['name'] in core_names:
            continue
        k1 = name_keywords(s1['name'])
        k2 = name_keywords(s2['name'])
        if not k1 or not k2:
            continue
        jaccard = len(k1 & k2) / len(k1 | k2)
        if jaccard >= 0.5:
            pairs.append((i, j, jaccard, len(k1 & k2)))

# Sort by overlap desc
pairs.sort(key=lambda x: -x[2])

print(f'Found {len(pairs)} candidate pairs with Jaccard >= 0.5')

# For top candidates, read actual SKILL.md and compare
def read_skill_responsibility(path):
    try:
        text = (BASE / path).read_text(encoding='utf-8', errors='ignore')
        lines = text.splitlines()
        # Extract first 30 lines for quick comparison
        head = '\n'.join(lines[:30])
        # Look for responsibility markers
        resp_markers = []
        for line in lines:
            stripped = line.strip()
            if stripped.startswith('- ') or stripped.startswith('## '):
                resp_markers.append(stripped)
        return {
            'head': head,
            'markers': resp_markers[:20],
            'length': len(text),
        }
    except Exception as e:
        return {'head': '', 'markers': [], 'length': 0, 'error': str(e)}

# Analyze top 200 pairs
analyzed = []
for i, j, jacc, overlap in pairs[:200]:
    s1, s2 = idx[i], idx[j]
    r1 = read_skill_responsibility(s1['path'])
    r2 = read_skill_responsibility(s2['path'])
    
    # Compare responsibility markers
    m1 = set(r1['markers'])
    m2 = set(r2['markers'])
    marker_overlap = len(m1 & m2) / max(len(m1 | m2), 1)
    
    # Compare head similarity (simple word overlap)
    h1 = set(re.findall(r'\w+', r1['head'].lower()))
    h2 = set(re.findall(r'\w+', r2['head'].lower()))
    head_overlap = len(h1 & h2) / max(len(h1 | h2), 1)
    
    # Overall similarity
    overall = (jacc * 0.3 + marker_overlap * 0.4 + head_overlap * 0.3)
    
    analyzed.append({
        'name1': s1['name'],
        'name2': s2['name'],
        'jaccard': jacc,
        'marker_overlap': marker_overlap,
        'head_overlap': head_overlap,
        'overall': overall,
        'path1': s1['path'],
        'path2': s2['path'],
    })

analyzed.sort(key=lambda x: -x['overall'])

# Output top similar pairs
print('\n=== TOP 50 SIMILAR PAIRS (actual content comparison) ===')
for a in analyzed[:50]:
    print(f'\n{a["name1"]} <-> {a["name2"]}')
    print(f'  Jaccard={a["jaccard"]:.2f} marker={a["marker_overlap"]:.2f} head={a["head_overlap"]:.2f} overall={a["overall"]:.2f}')

# Save full analysis
out = BASE / 'profiles/supervisor_bot/_reports/skill_similarity_analysis_20260831.json'
out.write_text(json.dumps(analyzed, ensure_ascii=False, indent=2), encoding='utf-8')
print(f'\nFull analysis saved to {out}')

# Group by similarity threshold
high = [a for a in analyzed if a['overall'] >= 0.7]
medium = [a for a in analyzed if 0.5 <= a['overall'] < 0.7]
low = [a for a in analyzed if a['overall'] < 0.5]
print(f'\nHigh similarity (>=0.7): {len(high)}')
print(f'Medium similarity (0.5-0.7): {len(medium)}')
print(f'Low similarity (<0.5): {len(low)}')
