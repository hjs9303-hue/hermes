#!/usr/bin/env python3
"""스킬 의존성 자동 매핑 스크립트."""
import json
import re
from pathlib import Path

SKILLS_DIR = Path('/home/fred9303/.hermes/skills')
INDEX_PATH = Path('/home/fred9303/.hermes/runtime/registry/skills_index.json')
OUT_PATH = Path('/home/fred9303/.hermes/runtime/state/skill_dependency_map.json')

def load_index():
    data = json.loads(INDEX_PATH.read_text())
    skills = data.get('skills', []) if isinstance(data, dict) else data
    return {s.get('name'): s for s in skills}

def scan_skill_refs():
    refs = {}
    for md in SKILLS_DIR.rglob('SKILL.md'):
        skill_name = md.parent.name
        try:
            text = md.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            continue
        names = set(re.findall(r'skill_view\(name=[\'"]([^\'"]+)[\'"]\)', text))
        names |= set(re.findall(r'skill_manage\(name=[\'"]([^\'"]+)[\'"]\)', text))
        names |= set(re.findall(r'related_skills:\s*\[([^\]]+)\]', text))
        for block in re.findall(r'related_skills:\s*\[([^\]]+)\]', text):
            for n in re.split(r'[,\n]+', block):
                n = n.strip()
                if n:
                    names.add(n)
        # Also parse block-style YAML list: related_skills:\n  - name\n  - name2
        block_skills = re.findall(r'related_skills:\n((?:\s*-\s*[^\n]+\n)+)', text)
        for block in block_skills:
            for line in block.splitlines():
                m = re.match(r'\s*-\s*(.+)', line)
                if m:
                    names.add(m.group(1).strip())
        if names:
            refs.setdefault(skill_name, [])
            refs[skill_name].extend(sorted(names - set(refs.get(skill_name, []))))
    return refs

def build_graph(index, refs):
    graph = {}
    for src, dsts in refs.items():
        graph.setdefault(src, [])
        for dst in dsts:
            if dst in index:
                graph.setdefault(src, [])
                if dst not in graph[src]:
                    graph[src].append(dst)
    return graph

def classify(index, graph):
    nodes = set(index.keys())
    in_degree = {n: 0 for n in nodes}
    out_degree = {n: 0 for n in nodes}
    for src, dsts in graph.items():
        for dst in dsts:
            out_degree[src] = out_degree.get(src, 0) + 1
            in_degree[dst] = in_degree.get(dst, 0) + 1

    isolated = sorted([n for n in nodes if in_degree.get(n,0) == 0 and out_degree.get(n,0) == 0])
    hubs = sorted([n for n in nodes if (in_degree.get(n,0) + out_degree.get(n,0)) >= 10], key=lambda n: -(in_degree.get(n,0)+out_degree.get(n,0)))
    cycles = []
    return {'nodes': len(nodes), 'edges': sum(len(v) for v in graph.values()), 'isolated': isolated, 'hub': hubs, 'cycles': cycles}

def main():
    index = load_index()
    refs = scan_skill_refs()
    graph = build_graph(index, refs)
    stats = classify(index, graph)
    OUT_PATH.write_text(json.dumps({'stats': stats, 'graph': graph, 'refs': refs}, ensure_ascii=False, indent=2))
    print('saved:', OUT_PATH)
    print('nodes=', stats['nodes'], 'edges=', stats['edges'], 'isolated=', len(stats['isolated']), 'hub=', len(stats['hub']), 'cycles=', len(stats['cycles']))

if __name__ == '__main__':
    main()
