# Duplicate Detection Integration Notes

## Overview
`duplicate-asset-detector` standalone logic is now embedded in `asset_gc.py` as `detect_duplicates()`.

## Detection Rule
- Same `category` + same `owner` combination appearing more than once.
- First alphabetically sorted id is kept as `duplicate_of` target.
- Marked as `priority: high` automatically.

## Where It Runs
- Inside `asset_gc.py` `run()` after candidate collection, before `apply_limits()`.
- Affects both `candidates` and `skipped` lists.

## Migration Note
If `duplicate-asset-detector` 스킬 is adopted later, merge this content into it and remove duplication from `asset-생명주기-management`.
