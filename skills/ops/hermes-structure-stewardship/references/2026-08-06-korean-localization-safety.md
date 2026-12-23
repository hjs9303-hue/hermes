# 2026-08-06 Korean Localization Safety Review

## Finding
- Self-referential 깨진 심링크 `skills/skills` caused `session_start_verify.py` FAIL.
- Root cause: 2026-08-05 structure migration left a self-reference; 검증 excluded only `quarantine`/`archive`, so this was detected.
- Fix: delete the self-referential symlink; no target exists under `/home/fred9303/skills`.

## New rules
- Code-block protection: during Korean localization, never translate inside fenced code blocks, inline code, code paths, or system identifiers. Only prose descriptions are translated.
- Self-reference detection obligation: after structural changes, broken-symlink 검증 must include self-referential patterns such as `skills/skills`. If the target does not exist, delete it or confirm intent before declaring PASS.

## Runtime 검증
- `session_start_verify.py`: PASS after removing `skills/skills`
- 깨진 심링크s: 0
- phantom cron: 0
