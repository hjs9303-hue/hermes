#!/usr/bin/env python3
"""Validate frontmatter YAML parseability across active skill files.

Scans active skills under ~/.hermes/skills and reports any with malformed
frontmatter. Exits non-zero if problems are found. Designed for CI, cron,
and rebuild preflight checks.
"""
import re
import sys
import yaml
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
SKILLS_DIR = BASE / 'skills'


def check_frontmatter(path: Path) -> str | None:
    text = path.read_text(encoding='utf-8', errors='ignore')
    m = re.match(r'^---\n(.*?)(\n---\n|\n# |\Z)', text, re.DOTALL)
    if not m:
        return 'missing frontmatter block'
    try:
        yaml.safe_load(m.group(1))
    except Exception as e:
        return str(e).splitlines()[0]
    return None


def main() -> int:
    failures = []
    for p in sorted(SKILLS_DIR.rglob('SKILL.md')):
        if not p.is_file():
            continue
        rel = p.relative_to(SKILLS_DIR)
        # skip archive and trash paths
        if any(part in {'archive', '.trash'} for part in rel.parts):
            continue
        err = check_frontmatter(p)
        if err:
            failures.append((str(rel), err))

    if failures:
        print(f'FAIL frontmatter_quality: {len(failures)} skill(s) malformed')
        for rel, err in failures:
            print(f'  {rel}: {err}')
        return 1

    print('PASS frontmatter_quality: all active skills parseable')
    return 0


if __name__ == '__main__':
    sys.exit(main())
