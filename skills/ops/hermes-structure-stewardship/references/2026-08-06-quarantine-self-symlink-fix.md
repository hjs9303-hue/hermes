# 2026-08-06 Quarantine Self-Symlink Fix

## Symptom
`ssot_symlink_audit.py` reported all quarantine symlinks as drifted even though `readlink` and `os.path.realpath` showed `/home/fred9303/.hermes/governance/quarantine`.

## Root Cause
The canonical quarantine path itself became a broken self-referential symlink:
`/home/fred9303/.hermes/governance/quarantine -> /home/fred9303/.hermes/governance/quarantine`.

Because the canonical target was itself broken, profile symlinks could never validate, and repeated `rm -f` + `mkdir` + recreate cycles kept being undone by the broken canonical target.

## Fix
1. Move the actual quarantine directory to `/home/fred9303/.hermes/runtime/quarantine`.
2. Recreate all profile quarantine symlinks to the new canonical path.
3. Update `ssot_symlink_audit.py`, `ssot_symlink_enforce.py`, and `new_bot_setup.py` to use the new path.
4. Update design docs and skill references.

## Pitfall
When a canonical symlink target is itself broken, do not loop on recreating child symlinks. Inspect the canonical target first with `stat`/`readlink`/`is_dir`/`is_symlink`.
