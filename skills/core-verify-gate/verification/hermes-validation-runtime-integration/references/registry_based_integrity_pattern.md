# Registry-based Integrity Verification Pattern

## Problem
Scripts like `session_script_integrity_verify.py` hardcode file hashes or path lists.
Every file change requires 운영설명서 hash updates, creating a 5-year maintenance burden
and a silent 드리프트 리스크 when updates are missed.

## Pattern
1. Load `SSOT_REGISTRY.yaml` `execution_paths` section.
2. Filter by target directory and naming pattern.
3. For 레지스트리-mapped names, use the 레지스트리 path as 표준.
4. Fallback: discover remaining candidates from the filesystem using the same pattern.
5. Compute live hashes; compare only against live values.
6. Do not fail on 레지스트리 gaps—discover and report instead.

## Contract
- Missing 레지스트리 entry: info/warning, not fatal, if discovery finds the file.
- Hardcoded hash dict: remove; live hash is the source of truth.
- Pattern regex: must match 레지스트리 keys and discovered filenames exactly.

## Example: session_script_integrity_verify.py
- Before: `CANONICAL_SCRIPTS = {name: hash, ...}` (19 hardcoded entries).
- After: `load_registry_execution_paths()` + `discover_session_scripts()` union.
- Verification result: passed=20, failed=0, 드리프트=0 on first run.
