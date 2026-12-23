# Change Gate LESSON Integration

Date: 2026-08-06
Status: accepted

## Problem
Governance had LESSON files, but they were not searchable from Change Gate. Experience bootstrap created DECISION entries only, so LESSON-backed caution signals were invisible during 리스크 calculation.

## Fix
1. Wrapper path correction: `tools/change_control/change_gate.sh` now calls `python3 ~/.hermes/scripts/change_gate.py decide "$TARGET"`.
2. CLI compatibility: `scripts/change_gate.py` now supports `decide --target_path ...` plus 구형 positional args.
3. Experience index merge: `scripts/experience.py build_index()` preserves existing entries and merges bootstrap 구형 data (INCIDENT/LESSON/DECISION/FINDING).
4. LESSON 리스크 boost: Change Gate treats LESSON hits as preventive signals.
5. LESSON cap: total LESSON-derived boost is capped at 20 to avoid dominating 리스크.

## Commands
```bash
python3 scripts/change_gate.py decide --target_path quarantine --operation write --session_id SESSION-TEST-LESSON
python3 scripts/experience.py index
python3 scripts/module_identity_verify.py check
```

## Golden Case
`거버넌스/experience/TEST-CHANGE-GATE-LESSON-001.yaml`
Input: write quarantine
Expected: require_warning, MEDIUM, LESSON detected, trace created
Actual: PASS

## Lessons
- 표준 path != operational path; wrapper must be traced before patching.
- bootstrap data should merge, not overwrite.
- YAML test artifacts must be valid YAML or mutation verifier warns.
