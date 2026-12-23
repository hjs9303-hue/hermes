# Change Gate Wrapper/CLI Alignment

Date: 2026-08-06
Status: accepted

## Problem
`tools/change_control/change_gate.sh` called `check_protected_change.py`, while 표준 `scripts/change_gate.py` had no `decide` subcommand. This caused 오탐s: patches and tests appeared to succeed, but the real operational path was different.

## Fix
1. Restored 표준 file:
   - `cp scripts/사용 중지_lock_20260806/change_gate.py scripts/change_gate.py`
2. Added CLI subcommand:
   - `python3 scripts/change_gate.py decide --target_path <path> ...`
   - Legacy positional args still supported.
3. Updated wrapper:
   - `python3 ~/.hermes/scripts/change_gate.py decide "$TARGET"`

## Commands
```bash
grep -n "python3" tools/change_control/change_gate.sh
ls -la scripts/change_gate.py
python3 scripts/change_gate.py decide --target_path quarantine --operation write --session_id SESSION-TEST-LESSON
```

## Lessons
- Always grep the wrapper's actual call target before patching.
- A missing 표준 file is a stronger signal than a passing test.
- Wrapper/CLI 계약 must be explicit; positional-only CLIs are fragile under wrapper changes.
