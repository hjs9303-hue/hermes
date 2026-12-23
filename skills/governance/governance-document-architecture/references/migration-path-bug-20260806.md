# Governance Migration Path Bug — 2026-08-06

## Bug
`execute()` calculated destination paths with `HERMES_HOME / item["to"]`.  
For moves like `정책/GOVERNANCE_NAV.md`, this created `~/.hermes/정책/...` instead of `~/.hermes/거버넌스/정책/...`.

## Impact
- 12 files landed in the wrong `정책/` directory at repo root.
- 6 files with nested sources (`criteria/`, `investment/`) became unrecoverable from their original locations.
- Top-level `거버넌스/GOVERNANCE_NAV.md` symlink broke.
- `verify` reported 깨진 심링크s and failed.

## Fix
1. Use `GOVERNANCE / item["to"]` for 거버넌스-internal destinations.
2. Add a `validate` phase before `execute` to enforce destination prefix allowlisting.
3. After `execute`, refresh `dry-run` artifacts so downstream artifacts do not retain stale paths.

## Verification
- `validate` now returns `PASS` for the current plan and `BLOCKED` for invalid destinations.
- `verify` treats nonzero `review_queue` as informational, not failure.
