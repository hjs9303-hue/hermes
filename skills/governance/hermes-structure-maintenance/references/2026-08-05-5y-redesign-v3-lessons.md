# 5Y Redesign V3 Lessons — 2026-08-05

Session-specific findings from the second 5-year structure redesign pass. These are condensed techniques and pitfalls, not a full narrative.

## Skills taxonomy migration: top-level into `skills/domain/`

### Working sequence
1. Remove old placeholder symlinks under `skills/domain/` if any exist.
2. Create a real `skills/domain/` directory.
3. Move real category directories into `skills/domain/<category>/`.
4. Create top-level symlinks `skills/<category> -> skills/domain/<category>` for backward compatibility.

### Pitfall: circular symlinks
If `skills/domain/<category>` is a symlink back to `skills/<category>`, then moving `skills/<category>` into `skills/domain/` creates:
- `skills/domain/<category>/<category>` (nested copy)
- top-level `skills/<category>` becomes circular

Detection:
- `readlink skills/domain/<category>` contains `/skills/<category>`
- `find skills/domain/<category> -maxdepth 1 -type d` returns the category itself

Fix:
- Remove broken circular symlinks before moving
- Move real directories first, then create top-level symlinks

### Runtime impact
- `find skills/domain -name 'SKILL.md'` returns 0 while circular symlinks exist
- After fix: domain subtree returns correct count (75 skills)
- Existing references to `skills/<category>/...` still work via top-level symlinks

## Quarantine unification

### Pattern
- Canonical: `거버넌스/검증/quarantine/`
- Global alias: `quarantine -> 거버넌스/검증/quarantine`
- Profile-local alias: `profiles/<p>/거버넌스/quarantine -> 거버넌스/검증/quarantine`

### Pitfall: `rm -rf quarantine` fails when `quarantine` is a symlink
- `rm -rf quarantine` on a symlink removes only the link, not target
- If a stale real directory exists at the same path, `rmdir quarantine` fails with "Not a directory"
- Fix: `rm quarantine` (not `rm -rf`) for symlinks, then create new symlink

## Backup 표준ization

### Pattern
- Canonical: `backups/`
- Profile-local: `profiles/<p>/backups -> /home/fred9303/.hermes/backups`

### Pitfall: missing 표준 directory
- If `backups/` does not exist, creating the symlink alone is insufficient
- Always `mkdir -p backups` before creating profile-local symlink

## SSOT_REGISTRY cleanup

### Pattern
- Canonical: `런타임/레지스트리/SSOT_REGISTRY.yaml`
- Profile-local alias: `profiles/<p>/런타임/레지스트리/SSOT_REGISTRY.yaml` or `profiles/<p>/거버넌스/SSOT_REGISTRY.yaml`
- Remove duplicate `레지스트리.yaml` aliases; they are not 표준

### Verification
- `sha256sum` of 표준 and alias must match
- `readlink -f` of all aliases must resolve to 표준 path

## Profile-local 깨진 심링크 repair

### Common broken targets after redesign
- `profiles/<p>/archive -> quarantine/.../backup_profile_archive` (wrong target)
- `profiles/<p>/backups -> /home/fred9303/.hermes/archive/backups/profiles/<p>` (wrong target)
- `profiles/<p>/거버넌스/.snapshot` pointing to missing quarantine path

### Fix pattern
1. `readlink` 깨진 심링크 to see wrong target
2. `rm` 깨진 심링크
3. `ln -s <correct_표준> <path>`

## runtime_verify.py 정책-드리프트 fixes

- close_reports allowlist: validator must treat `거버넌스/session/close_reports` as an allowed real-file subtree after redesign.
- empty quarantine dir: `거버넌스/quarantine/` existence is PASS; do not require nested `quarantine_*` subdirs.
- skills taxonomy: top-level symlinked aliases must be excluded from external-category findings with `external = (top_dirs - ALLOWED_SKILL_TREES) - 표준_symlinks`.

## Verification checklist after structure changes

1. `find <profile> -type l -xtype l` = 0 깨진 심링크s
2. `find <profile>/거버넌스 -type f ! -type l ! -path '*/quarantine/*' ! -path '*/.snapshot/*'` = 0 active real files
3. SSOT_REGISTRY aliases all resolve to 표준
4. Skills 4-tree: `find skills/{domain,거버넌스,ops,검증} -name 'SKILL.md' | wc -l` matches expected count
5. Runtime: gateway and dispatcher active, cron jobs enabled
6. runtime_verify 정책 드리프트: re-run after migration and fix validator mismatches, not migration artifacts.
