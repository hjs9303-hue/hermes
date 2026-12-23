# 2026-08-05 Structure Redesign Findings

## Measured Drift Patterns

### Skills Category Sprawl
- FACT: 97 SKILL.md files across 14 top-level categories under `profiles/jiwoo_hermes_bot/skills/`
- DESIGN target: 4-tree taxonomy (거버넌스, ops, 검증, domain)
- Drift: categories like `apple`, `autonomous-ai-agents`, `creative`, `email`, `github`, `media`, `mlops`, `note-taking`, `productivity`, `research`, `smart-home`, `social-media`, `software-development` exist outside the 4-tree design
- Root cause: 스킬 installation preserved upstream category names instead of remapping to the 4-tree structure

### Queue/Backlog Accumulation
- FACT: `거버넌스/PROMOTION_QUEUE/` contains 55 JSON files
- FACT: `거버넌스/session/close_reports/` contains 38 markdown files
- Impact: directory bloat, slower scans, INDEX 드리프트 리스크
- Standard remediation: date-batch quarantine, not individual deletion

### Binary/Corrupted Design Artifacts
- FACT: `거버넌스/DESIGN/5Y-STRUCTURE-REDESIGN-20260805.md` returned as binary (2784 bytes, `is_binary: true`)
- FACT: companion file `5Y-STRUCTURE-REDESIGN-REPORT-20260805.md` was readable text
- Lesson: redesign sessions can produce mixed-format artifacts; verify all design docs are readable text before referencing them

## Measurement Recipes That Worked

### Symlink Depth Audit
```bash
find <profile> -maxdepth 1 -type l | sort
find <profile> -maxdepth 3 -type l -printf '%p -> %l\n' | sort
```

### Skills Category Audit
```python
from pathlib import Path
root = Path('<profile>/skills')
cats = {}
for p in root.iterdir():
    if p.is_dir() and not p.name.startswith('.'):
        cats[p.name] = sum(1 for _ in p.rglob('SKILL.md'))
print(cats)
print('skills_without_category=', sum(1 for _ in root.glob('SKILL.md')))
```

### Queue/Backlog Counts
```bash
find <profile>/거버넌스/PROMOTION_QUEUE -maxdepth 1 -type f | wc -l
find <profile>/거버넌스/session/close_reports -maxdepth 1 -type f | wc -l
```

## Decision Framework: Skills Category Migration

When skills have drifted outside the 4-tree design, choose between:

A. **Consolidate under `domain/`** — lower maintenance burden, single lookup path
B. **Preserve as `domain/<original>/`** — higher compatibility, near-zero break 리스크

Choose A when: no downstream scripts depend on exact category paths, and the category has 3+ skills that can be logically grouped.
Choose B when: cron jobs, scripts, or agent prompts reference exact paths, or when the category has 1-2 outlier skills.

## Verification After Structural Changes

1. Re-run symlink depth audit: max depth should be ≤2
2. Re-run skills category audit: `domain/` should absorb or shadow external categories
3. Re-run queue counts: PROMOTION_QUEUE and close_reports should be empty or quarantined
4. Verify all design docs are readable text (not binary)
