# 2026-09-03 NAS OCR Relations Closure Findings

## Problem
`_save_extracted_to_5435()` called `extract_knowledge_concepts()` successfully, but saved `relation_count: 0`.

## Root Cause
Relation creation code only ran when target concept IDs already existed in DB.
Extracted concepts/tickers/topics were never inserted before relation creation, so every `if cur.fetchone():` check failed.

## Fix
Add `_ensure_concept()` before relation creation in `_save_extracted_to_5435()`.
It upserts concepts if missing, with canonical type mapping:
- `ticker` → `asset`
- `topic`, `sector`, `macro`, `company`, `metric` → `knowledge_concept`

Also fixed:
- `save_to_5435.py` `_CANONICAL_RELATION_SOURCES` added `"nas_ocr_pipeline_v2"` and `"ocr"`
- `nas_ocr_pipeline_v2.py` imported `timezone` for `datetime.now(timezone.utc)`
- `event_extractor.py` increased `max_tokens` from 2048 to 4096 for complete JSON responses

## Verification
Direct call to `_save_extracted_to_5435()` → `status: SUCCESS`, `relation_count: 59`
DB query: `SELECT source, count(*) FROM relations WHERE source='ocr' GROUP BY source` shows real growth.
Service running and generating relations at 15:12:05+.
