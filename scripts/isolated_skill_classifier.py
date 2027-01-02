#!/usr/bin/env python3
"""고립 스킬 자동 분류 스크립트."""
import json
import re
from pathlib import Path
from collections import defaultdict

SKILLS_DIR = Path('/home/fred9303/.hermes/skills')
DEP_MAP_PATH = Path('/home/fred9303/.hermes/runtime/state/skill_dependency_map.json')
REPORT_PATH = Path('/home/fred9303/.hermes/runtime/state/isolated_skill_report.json')

def load_dep_map():
    data = json.loads(DEP_MAP_PATH.read_text())
    return data['stats']['isolated'], data['graph']

def scan_skill_meta():
    meta = {}
    for md in SKILLS_DIR.rglob('SKILL.md'):
        skill_name = md.parent.name
        try:
            text = md.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            continue
        rel = md.relative_to(SKILLS_DIR)
        category = rel.parts[0] if len(rel.parts) > 1 else 'root'
        triggers = []
        m = re.search(r'trigger:\s*\[([^\]]+)\]', text)
        if m:
            for t in re.split(r'[,\n]+', m.group(1)):
                t = t.strip().strip('"').strip("'")
                if t:
                    triggers.append(t)
        desc_match = re.search(r'description:\s*(.+)', text)
        desc = desc_match.group(1).strip() if desc_match else ''
        meta[skill_name] = {
            'category': category,
            'triggers': triggers[:5],
            'description': desc[:120]
        }
    return meta

def classify_isolated(isolated, graph, meta):
    groups = defaultdict(list)
    no_meta = []
    for name in isolated:
        if name in meta:
            cat = meta[name]['category']
            groups[cat].append(name)
        else:
            no_meta.append(name)
    
    sorted_groups = sorted(groups.items(), key=lambda x: -len(x[1]))
    
    recommendations = []
    for cat, names in sorted_groups:
        if len(names) >= 10:
            recommendations.append({
                'group': cat,
                'count': len(names),
                'action': '워크플로 매핑 필요',
                'skills': names[:10]
            })
        elif len(names) >= 5:
            recommendations.append({
                'group': cat,
                'count': len(names),
                'action': '그룹화 검토',
                'skills': names[:5]
            })
    
    return {
        'total_isolated': len(isolated),
        'groups': {cat: len(names) for cat, names in sorted_groups},
        'no_meta': len(no_meta),
        'recommendations': recommendations
    }

def main():
    isolated, graph = load_dep_map()
    meta = scan_skill_meta()
    report = classify_isolated(isolated, graph, meta)
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print('saved:', REPORT_PATH)
    print('total_isolated=', report['total_isolated'])
    print('groups=', len(report['groups']))
    print('recommendations=', len(report['recommendations']))
    for rec in report['recommendations'][:10]:
        print(f"  {rec['group']}: {rec['count']} skills - {rec['action']}")

if __name__ == '__main__':
    main()
