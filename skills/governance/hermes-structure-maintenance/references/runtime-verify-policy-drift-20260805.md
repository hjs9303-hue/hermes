# runtime_verify 정책-드리프트 repair — 2026-08-05

Session-specific finding: after 5Y redesign, `runtime_verify.py` can report structural failures that are actually validator-vs-정책 드리프트, not real breakage.

## Symptoms
- `close_reports 원본 경로 잔존` even when close_reports is an explicit operational 예외
- `quarantine 디렉터리 없음` even when `거버넌스/quarantine/` exists but is empty
- `skills 외부 카테고리` listing top-level categories that are valid symlinked aliases

## Fix pattern
1. Confirm operational 예외 in current 거버넌스 정책 first.
2. Update validator 모듈 to match 정책:
   - close_reports: allowlist real files/symlinks; only flag unexpected real files outside allowed subtree
   - quarantine: treat existence as PASS; only flag missing directory
   - skills taxonomy: `external = (top_dirs - ALLOWED_SKILL_TREES) - 표준_symlinks`
3. Re-run `runtime_verify.py` and compare counts before/after.

## Result
- supervisor_bot runtime_verify FAIL: 18 -> 0
- Remaining global failures reduced to non-supervisor profiles.
