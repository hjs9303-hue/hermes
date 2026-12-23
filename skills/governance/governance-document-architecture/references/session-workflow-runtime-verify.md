# Session Workflow Runtime Verification Pattern

## Trigger
Use this pattern when integrating 런타임 계약 검증 into session start/end workflows.

## Problem
Cron-only 검증 is a secondary safety net. If cron fails, is paused, or uses local-only delivery, the user never learns that 검증 broke. Session workflow integration is the primary guarantee.

## Solution
Add `verify_runtime_contract()` to `session_end_auto_verify.py` (or equivalent session-end script). The function should assert:
- source hash matches 런타임 frontmatter
- system_prompt reads 런타임 file, not raw source
- 런타임 계약 contains required sections
- single generator exists and compiles
- 검증 script exists and exits 0

## Integration Point
Call `verify_runtime_contract(hermes_home)` from the session-end script after 거버넌스 artifact checks, before final PASS/FAIL exit. This ensures 검증 runs at session boundary, not on a cron schedule.

## Why This Works
Session boundaries are guaranteed to execute when the user interacts. Cron schedules can 드리프트, fail silently, or use local-only delivery. Workflow integration makes 검증 part of the normal session 생명주기.

## Example
See `shared/scripts/session_end_auto_verify.py` for the implemented pattern. The 런타임 검증 block is appended after the standard 거버넌스 artifact checks, and its result contributes to the final PASS/FAIL exit code.
