유형: area
상태: 확정
검증상태: 미검증
마지막검증일: 2026-08-30
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:


## 상태: 미확인
# YouTube Pipeline Completed=N False-Positive Fix

**Date**: 2026-08-18  
**Issue**: `youtube_pipeline.py` returned `existing_asset` based solely on `JobState.status == "완료"` without verifying actual asset file or database row existence. This caused false positives where `completed=N` in JobState but asset/DB was missing.

## Root Cause

1. **JobState-only completion check**: `run_youtube_pipeline()` returned `existing_asset` when `JobState.status == "완료"` without verifying the asset file or 5435 DB row actually exists.
2. **Unsafe resume skip in `process_single()`**: Stage 3 skipped if `resume_info.get("asset_saved")` was true, but didn't check if the file actually exists. Stage 4 skipped if `resume_info.get("postgres_saved")` was true, but didn't verify the DB row.
3. **Credential exposure in DSN building**: `_build_postgres_dsn()` constructed DSN strings with plaintext passwords, which could appear in logs.

## Fix Applied

### `youtube_pipeline.py` changes:

1. **Added `_is_completed_asset_verified(video_id)`**:
   - Checks `_YOUTUBE_DIR / f"{video_id}.md"` exists
   - Checks 5435 `youtube_assets` table has the row
   - Returns `True` only if BOTH exist

2. **Modified `run_youtube_pipeline()` completion check**:
   - Before: `if existing.get("status") == "완료": return existing_asset`
   - After: `if existing.get("status") == "완료": if _is_completed_asset_verified(video_id): return existing_asset`
   - If verification fails, marks job as `running` again for re-processing

3. **Modified `process_single()` Stage 3 (asset save)**:
   - Before: `if resume_info.get("asset_saved") and _YOUTUBE_DIR.glob(f"{video_id}.md"):`
   - After: `if resume_info.get("asset_saved") and asset_path.exists():`
   - Uses explicit path existence check instead of glob

4. **Modified `process_single()` Stage 4 (postgres save)**:
   - Before: `if resume_info.get("postgres_saved"):`
   - After: `if resume_info.get("postgres_saved") and _is_completed_asset_verified(video_id):`
   - Verifies DB row exists before skipping

5. **Replaced `_build_postgres_dsn()` with `_pg_connect()`**:
   - Uses `psycopg2.connect(**kwargs)` directly
   - No DSN string construction, no password exposure in logs
   - Handles `YOUTUBE_POSTGRES_URL`, `DATABASE_URL`, or `DB_*` env vars

### `verify_youtube_batch.py` changes:

- Replaced `psycopg2.connect(os.environ["YOUTUBE_POSTGRES_URL"], ...)` with `_postgres_connection_kwargs()` pattern
- Added graceful fallback when credentials are missing
- No hard dependency on `YOUTUBE_POSTGRES_URL` env var

## Verification

```bash
# Test import
python3 -c "from youtube_pipeline import _is_completed_asset_verified, _pg_connect; print('OK')"

# Test with actual video ID (requires 5435 DB access)
python3 -c "from youtube_pipeline import _is_completed_asset_verified; print(_is_completed_asset_verified('dQw4w9WgXcQ'))"
```

## Impact

- **Before**: JobState `completed=완료` → immediate skip, even if asset/DB missing
- **After**: JobState `completed=완료` → verify asset file + DB row → skip only if both exist, otherwise re-process

## Related Issues Fixed

- `db_no_completed` false positives in `verify_youtube_batch.py`
- Profile-local vs canonical path drift (asset exists in one, not other)
- Resume flag stale after partial failures
