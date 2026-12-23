# Session Coordination Findings — 2026-08-05

## Observed Failure Modes

### 1. Same-file concurrent edit
- Symptom: Session A rolls back `거버넌스/RULE` to real dir, Session B simultaneously recreates symlink.
- Evidence: Rollback manifest and session transcripts show interleaved restore/create on the same paths.
- Fix: flock + reservation before any 거버넌스 mutation.

### 2. Ad-hoc 검증 loop
- Symptom: Every turn, the system injects "No 표준 test detected" and forces `/tmp/hermes-verify-*` creation.
- Why it loops: Result lives only in conversation context; next turn sees no persisted 검증.
- Fix: Script-level `--verify` option. See `references/ad-hoc-검증-fix.md`.

### 3. Cross-session structure 드리프트
- Symptom: 5Y redesign done in one session is partially reverted by another session that was unaware.
- Root cause: No shared "current 표준 layout" document that all sessions read before acting.
- Fix: `SESSION_RESUME.md` + `session_coordination.json` + runtime_verify.py as the triple source of truth.

### 4. quarantine misclassification by quarantine symlink
- Symptom: `structure_5y.py` treats profile-local quarantine symlink as a violation.
- Root cause: Quarantine single-root check did not follow symlinks.
- Fix: Check symlink target in addition to path.

## Current Structure Gaps (confirmed by survey)

- No `session_coordination.json` exists.
- No file locking (`flock`) observed in scripts that edit 거버넌스.
- No work reservation step before batch edits.
- `PROMOTION_QUEUE` is knowledge-promotion only, not general session coordination.
- `close_reports` are post-hoc logs, not pre-commit coordination.
