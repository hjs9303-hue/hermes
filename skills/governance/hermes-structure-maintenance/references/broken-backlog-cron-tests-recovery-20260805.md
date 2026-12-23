# Broken backlog/cron/tests/promotion recovery — 2026-08-05

Session 증거 for reusable recovery patterns.

## Observed 드리프트 after cleanup
- `P2_BACKLOG.md` missing at both global and profile-local.
- `refresh_views.py` missing at both global and profile-local, so backlog auto-refresh was broken.
- `tests/` missing globally; only profile-local tests existed.
- `PROMOTION_QUEUE` missing globally, but profile-local had 30+ items.
- 2 cron jobs had empty `script` fields but referenced real scripts inside `프롬프트`.

## Cron path cross-check recipe
- Extract script name from `script` field with regex.
- If missing, extract from `프롬프트` with same regex.
- Compare against actual file existence; distinguish PATH_WRONG from MISSING.
- Always write back normalized `script` field to avoid silent 드리프트.

## Backlog recovery pattern
- Recreate minimal `P2_BACKLOG.md` from `SESSION_RESUME.md` pending items if original is missing.
- Keep `<!-- AUTO:REFRESH_VIEWS -->` marker if `refresh_views.py` is expected to manage it.
- Do not depend on `refresh_views.py` existing; fall back to 운영설명서 recovery.

## Tests 표준ization pattern
- If global `tests/` is missing but profile-local tests exist, copy them to global.
- Prefer global 표준 path for shared 검증 tests.

## Promotion gate blocked classification
- `skill_promotion_gate` output contains `blocked` list and `references` map.
- Classification rule: `references == 0` => unused/blocked; `references > 0` => used, do not deprecate.
- 정책="warn_only" is acceptable operational 상태.
