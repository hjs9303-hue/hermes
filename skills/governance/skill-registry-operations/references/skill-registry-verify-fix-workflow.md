# Skill Registry Verify + Fix Workflow

Observed on 2026-08-06 from `스킬 레지스트리 verify daily` cron output.

## Problem class

`skill_registry_verify.py` reports:
- inflated total count
- phantom duplicate names
- false schema failures

## Root causes

1. Multiple profiles symlink `skills/` to the same global source, so one real SKILL.md appears 7 times in `find_skills_roots()`.
2. Some skills have malformed frontmatter:
   - `description: # Title` instead of `description: Title`
   - missing `index_description`
   - missing `trigger`
   - `index_description` > 120 chars
3. Empty `trigger: []` inserted by naive auto-fix scripts is still invalid.
4. `유령 크론` style path resolution bug: `Path(script).name` returns `file.py --text` when arguments are embedded.

## Verified fix sequence

1. Patch `skill_registry_verify.py`:
   - add `런타임`, `snapshots` to `EXCLUDED_SKILL_DIRS`
   - deduplicate collected `files` by `p.resolve()` before schema/드리프트 checks
2. Auto-fix frontmatter:
   - normalize `description: # ...` -> `description: ...`
   - truncate `index_description` to 120 chars
   - insert inferred `index_description`/`trigger`/`description` from body H1
   - do NOT insert empty `trigger: []`; omit the field if unknown
3. Re-run `python3 scripts/skill_registry_verify.py` and confirm:
   - `총 <real_count>개`
   - `스키마 오류 0개`
   - `중복 이름 0개`
   - `드리프트 0개`

## Commands

```bash
cd /home/fred9303/.hermes
python3 scripts/skill_registry_verify.py
```

## Pitfalls

- `find_skills_roots()` returns symlinked directories; `rglob` follows them. Always dedupe by resolved real path.
- `description: # Title` is parsed as `# Title`, which is non-empty, so `missing_description` may not fire but semantic quality is still broken.
- Frontmatter `---` boundaries matter. Some skills had double-frontmatter after earlier migration scripts; split on `---` with maxsplit=2 when normalizing.
