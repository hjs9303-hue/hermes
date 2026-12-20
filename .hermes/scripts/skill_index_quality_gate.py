#!/usr/bin/env python3
"""Skill index quality gate.

Verifies the canonical skills index after rebuild.
Exits non-zero when quality is below threshold.
"""

import json
import sys
from pathlib import Path

INDEX = Path('/home/fred9303/.hermes/runtime/registry/skills_index.json')
THRESHOLDS = {
    'min_total': 28,
    'max_empty_related_ratio': 0.05,
    'min_trigger_coverage': 0.90,
    'min_quality_score': 0.90,
}


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', type=Path, default=INDEX)
    parser.add_argument('--core', action='store_true')
    parser.add_argument('--min-total', type=int)
    args = parser.parse_args()
    index = args.index
    core_mode = args.core
    min_total_override = args.min_total

    if not index.exists():
        print(f'FAIL: index missing: {index}')
        return 1

    try:
        idx = json.loads(index.read_text(encoding='utf-8'))
    except Exception as e:
        print(f'FAIL: invalid JSON: {e}')
        return 1

    skills = idx.get('skills', [])
    total = idx.get('total', len(skills))
    quality = idx.get('quality', {})

    active = [s for s in skills if s.get('status') != 'archived']
    archived = [s for s in skills if s.get('status') == 'archived']
    active_total = len(active)
    archived_total = len(archived)
    empty_rel = sum(1 for s in active if not s.get('related_skills'))
    empty_trig = sum(1 for s in active if not s.get('trigger'))
    quality_score = quality.get('score', 0.0)

    thresholds = dict(THRESHOLDS)
    if core_mode:
        thresholds['min_total'] = 1
        thresholds['max_empty_related_ratio'] = 0.50
        thresholds['min_trigger_coverage'] = 0.80
        thresholds['min_quality_score'] = 0.70
    if min_total_override is not None:
        thresholds['min_total'] = min_total_override

    # FRONTMATTER COMPLETENESS CHECK (2026-09-07 추가)
    # Active 스킬은 name, description, category, trigger, status를 모두 갖추어야 한다.
    # _normalize에서 setdefault로 자동 보완되지만, 보완되지 않은 스킬은 index 품질 저하 원인이다.
    REQUIRED_FIELDS = ['name', 'description', 'category', 'trigger', 'status']
    missing_frontmatter = []
    for s in active:
        for f in REQUIRED_FIELDS:
            val = s.get(f)
            if val is None or (isinstance(val, str) and not val.strip()) or (isinstance(val, list) and not val):
                missing_frontmatter.append(f'{s.get("name", "?")}:{f}')
    ok = True
    if missing_frontmatter:
        print(f'FAIL: missing frontmatter in {len(missing_frontmatter)} active skills')
        for m in missing_frontmatter[:20]:
            print(f'  - {m}')
        if len(missing_frontmatter) > 20:
            print(f'  ... and {len(missing_frontmatter)-20} more')
        ok = False

    if active_total < thresholds["min_total"]:
        print(f'FAIL: total={total} < {thresholds["min_total"]}')
        ok = False
    if empty_rel / max(active_total, 1) > thresholds['max_empty_related_ratio']:
        print(f'FAIL: empty_related={empty_rel}/{active_total} exceeds threshold')
        ok = False
    if (active_total - empty_trig) / max(active_total, 1) < thresholds['min_trigger_coverage']:
        print(f'FAIL: trigger_coverage={(active_total-empty_trig)/active_total*100:.1f}% < {thresholds["min_trigger_coverage"]*100:.1f}%')
        ok = False
    if quality_score < thresholds['min_quality_score']:
        print(f'FAIL: quality_score={quality_score} < {thresholds["min_quality_score"]}')
        ok = False

    if ok:
        print(f'PASS: total={total} active={active_total} archived={archived_total} quality={quality_score} trigger_cov={(active_total-empty_trig)/active_total*100:.1f}% empty_rel={empty_rel}/{active_total}')
        return 0
    return 1


if __name__ == '__main__':
    sys.exit(main())
