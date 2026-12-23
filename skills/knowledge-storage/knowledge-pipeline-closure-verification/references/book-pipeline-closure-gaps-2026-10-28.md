# Book Pipeline Closure Gaps — Resolution Log (2026-10-28)

## Summary
All 8 Book pipeline components were resolved in a single session. The pipeline is now fully automated.

## Resolution Timeline

### 1. Bot Entry Point (register_book_feature)
**File created**: `/home/fred9303/.hermes/profiles/jiwoo_hermes_bot/bot.py`
- Minimal bot.py that imports `register_book_feature` from shared Book feature
- Calls `register_book_feature(bot, profile, is_authorized)` at module load
- Now `/book` command works on jiwoo_hermes_bot profile

### 2. Web Library (Book 교재관)
**Files created**:
- `/home/fred9303/.hermes/scripts/knowledge_base/book/web_library.py` — FastAPI app
- `/home/fred9303/.config/systemd/user/hermes-book-library.service` — systemd service
- `/home/fred9303/.config/systemd/user/hermes-book-library.timer` — systemd timer (1h interval)

**API Endpoints**:
- `GET /api/stats` — Statistics (248 books, 273 concepts)
- `GET /api/books` — Paginated list with status filter
- `GET /api/books/{material_id}` — Detail with section_data
- `GET /api/books/{material_id}/download?format=pdf|md` — File download

**Fixed**: `educational_materials` table has no `source_type` column; used `material_type='textbook' OR source_video_id IS NOT NULL` for book counting.

### 3. NAS Scanner
**Modified**: `/home/fred9303/.hermes/scripts/knowledge_base/book/book_pipeline.py`
- `_scan_nas_books(limit)` — Scans 2 NAS paths, 1 level deep, PDF/EPUB only
- `_create_book_job_from_nas(candidate)` — Creates job in `book_jobs` SQLite with `nas_filepath` payload
- `cmd_sync(limit)` — Scans NAS, registers new candidates, reschedules recoverable jobs

**Test Result**: 5 new books queued (투자 레터, 차트 강의 등). Duplicate prevention via `nas_filepath` tracking.

### 4. Book Pipeline Connection
**Modified**: `book_pipeline.py:cmd_sync` → calls `generate_and_save()` via existing `book_report_service`
- Actually connects the queue to the generation engine
- Retry logic with exponential backoff (5s, 10s)
- Batch failure logging for monitoring

### 5. Model Fallback Chain
**Files**:
- `writer_adapter.py`: `writer_model()` priority chain → explicit env > NVIDIA > OpenAI > Codex
- `book_report_service.py`: Codex failure → NVIDIA proxy fallback before evidence-only
- `writer_adapter.py`: `writer_model_provider()` for routing decisions

**Environment**: `BOOK_REPORT_MODEL=nvidia/nemotron-3-ultra-550b-a55b` works via NVIDIA proxy

### 6. Pipeline Audit (3-Way Closure Verification)
**Files created**:
- `/home/fred9303/.hermes/scripts/pipeline_audit.py`
- `/home/fred9303/.config/systemd/user/hermes-pipeline-audit.service`
- `/home/fred9303/.config/systemd/user/hermes-pipeline-audit.timer` (6h interval)

**Checks**:
1. Process: systemd services (always-active + timer-triggered oneshot)
2. Logs: journalctl recent execution logs
3. DB: 6h recent inserts for youtube/telegram/book/news sources

**Result**: All PASS on first run.

## Systemd Timers Added
| Timer | Interval | Target |
|-------|----------|--------|
| `hermes-book-pipeline.timer` | 12h | `book_pipeline.py sync` |
| `hermes-book-library.timer` | 1h | FastAPI server (uvicorn) |
| `hermes-pipeline-audit.timer` | 6h | 3-way closure verification |

## Verification Queries
```sql
-- Book stats
SELECT COUNT(*) FROM educational_materials WHERE material_type='textbook' OR source_video_id IS NOT NULL;
-- 248

SELECT COUNT(*) FROM concepts WHERE source_type='book';
-- 273

-- Web library stats API
curl http://localhost:8085/api/stats
-- {"total_books":248,"total_concepts":273,"status_distribution":{"active":257},...}
```

## Key Learnings
1. **educational_materials has no source_type column** — use `material_type='textbook'` or `source_video_id IS NOT NULL`
2. **educational_materials stores section_data as JSONB** — contains full textbook structure for web display
3. **FastAPI on port 8085** — internal only, no auth (internal network assumption)
4. **NAS scan 1-level deep** — avoids recursive glob timeout, covers top folders + immediate subdirs
5. **book_jobs SQLite** — uses `nas_filepath` in payload for deduplication