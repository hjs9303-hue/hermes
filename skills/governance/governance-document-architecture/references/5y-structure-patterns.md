# 5-Year Structure Patterns

Proven patterns from the 2026-08-05 Hermes 5-year maintainable structure redesign.

## Skill Library Taxonomy

Use exactly 4 trees under profile-local `skills/`:
- 거버넌스/
- ops/
- 검증/
- domain/

No 스킬 directories outside these 4 trees. When reorganizing, move existing skills into the appropriate tree rather than creating new top-level directories.

## Cron Path Enforcement

Rule: cron jobs must reference only scripts that actually exist on disk.

Broken-cron cleanup sequence:
1. Scan all cron job `script` fields.
2. For each script, check existence under `~/.hermes/scripts/`, profile-local `scripts/`, and `skills/*/scripts/`.
3. If missing, pause the cron job rather than creating dummy scripts.
4. Report missing scripts for later restoration or retirement.

This prevents phantom watchdogs and silent failures.

Session 증거 2026-08-05:
- 12 cron jobs were paused because their script paths were missing from `~/.hermes/scripts/`.
- `memory_connectivity_verify.py` existed only in `shared/archive/scripts_retired/`; it was not promoted back to active scripts.
- Recovery must be explicit: create/replace the script, then resume. Do not fabricate placeholder scripts.

## Cleanup Policy Hub

`cleanup_policy.yaml` is the single source of truth for:
- 유예기간 values
- Limits
- Artifact paths
- Rule order

All cleanup scripts must read this file rather than hardcoding thresholds.

Implementation rules:
- Generate as a single YAML document. Extra `---` after frontmatter causes `ComposerError: expected a single document`.
- Keep `description` short; put body 정책 under block scalars or outside YAML parsing keys to avoid `safe_load` misparsing text as mappings.
- Use snake_case for limit keys.

## SSOT Cross-Check After Skill Moves

After moving skills between directories:
1. Read `SSOT_REGISTRY.yaml`
2. Search for old path strings
3. Replace with new paths
4. Verify no stale references remain

Stale 스킬 paths in SSOT_REGISTRY break 런타임 references even though the skills themselves work.

## Verification Shortcuts

- Single-document YAML check: `len(list(yaml.safe_load_all(text))) == 1`
- Cron 드리프트 check: resolve each job script under `~/.hermes/scripts/` first, then `skills/*/scripts/`
- Broken symlink detection: `p.resolve().exists()` for each symlink under profile-local 거버넌스/
- Binary `.md` probe: if `read_file` fails with binary error, use `read_bytes()` + `read_text(errors='replace')`

## Canonical Path Discipline

- Skill body paths must use profile-local absolute paths or `hermes_path.거버넌스()` / `hermes_path.profile_local()`.
- Relative paths like `거버넌스/xxx` are forbidden because they depend on execution directory.
- Script paths are limited to `~/.hermes/scripts/` or `skills/<tree>/<name>/scripts/`.
