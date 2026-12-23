# systemd Timer Automation Pattern for Knowledge Pipelines

> Documented: 2026-10-28 | Session: Pipeline automation & bug fixes for YouTube/NAS/Telegram/Book

## Overview
All 6 knowledge pipelines now run on systemd timers with zero manual intervention. This reference captures the patterns, unit files, and bug fixes applied.

---

## Timer/Service Unit Pattern

### Standard Service Template
```ini
# /home/fred9303/.config/systemd/user/hermes-<pipeline>.service
[Unit]
Description=Hermes <Pipeline> — <Purpose>
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=/home/fred9303/.hermes
Environment="PATH=/home/fred9303/.hermes/hermes-agent/.venv/bin:/usr/local/bin:/usr/bin:/bin"
Environment="HERMES_HOME=/home/fred9303/.hermes"
Environment="PYTHONPATH=/home/fred9303:/home/fred9303/.hermes/libs:/home/fred9303/.hermes/scripts"
EnvironmentFile=-/home/fred9303/.hermes/runtime/secrets/common.env
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python3 /home/fred9303/.hermes/scripts/knowledge_base/<pipeline>_pipeline.py <subcommand> --limit <N>
Restart=on-failure
RestartSec=15
StandardOutput=journal
StandardError=journal
TimeoutStartSec=120

[Install]
WantedBy=default.target
```

### Standard Timer Template
```ini
# /home/fred9303/.config/systemd/user/hermes-<pipeline>.timer
[Unit]
Description=Hermes <Pipeline> Timer
After=network-online.target

[Timer]
OnBootSec=<stagger>min
OnUnitActiveSec=<interval>
Persistent=true
Unit=hermes-<pipeline>.service

[Install]
WantedBy=timers.target
```

### Staggered Boot Times (Prevent Thundering Herd)
| Pipeline | OnBootSec | OnUnitActiveSec |
|----------|-----------|-----------------|
| NAS OCR | 10min | 6h |
| YouTube Worker | 15min | 4h |
| YouTube Bridge | 20min | 6h |
| Telegram Bridge | 25min | 2h |
| Book Pipeline | 30min | 12h |
| News Consumer | 1min | 1min (continuous) |

---

## Pipeline-Specific Details

### 1. NAS OCR (`hermes-nas-ocr`)
- **Script**: `nas_job_wrapper.py --run-new --mode all`
- **Env**: `NAS_OCR_MAX_WORKERS=1`, `NAS_OCR_BATCH_LIMIT=5`, `NAS_OCR_BATCH_MAX_SECONDS=900`
- **Memory**: High=2G, Max=3G
- **Frequency**: 6h
- **Verified**: 2026-10-28 14:29 — 5 extracted, 36 cached, 0 failed

### 2. YouTube Worker (`hermes-youtube-worker`)
- **Script**: `youtube_pipeline.py batch --limit 20`
- **Frequency**: 4h
- **Bug Fixed (2026-10-28)**: View threshold `transcript > 2000` → `> 1000` in `v_educational_assets_linkage`
  - Before: 0 READY_FOR_GENERATION
  - After: 525 READY_FOR_GENERATION
- **Bottleneck**: FFmpeg thumbnail extraction (~1.5h for 20 videos)

### 3. YouTube Bridge (`hermes-youtube-bridge`)
- **Script**: `youtube_pipeline.py bridge --limit 50`
- **Frequency**: 6h
- **Deduplication**: Reads `bridge_status/*.json` to skip already-bridged videos
- **Status**: No pending work (all 814 assets already bridged)

### 4. Telegram Bridge (`hermes-telegram-bridge`)
- **Script**: `telegram_knowledge_bridge_runner.py`
- **Frequency**: 2h
- **Bug Fixed (2026-10-28)**: Added `parse_status` update on success/failure
  ```python
  # Success
  cur.execute("UPDATE telegram_messages SET parse_status = 'BRIDGED' WHERE id = %s", (msg_id,))
  # Failure  
  cur.execute("UPDATE telegram_messages SET parse_status = 'BRIDGE_FAILED' WHERE id = %s", (msg_id,))
  ```
- **Options**: `--limit N`, `--sleep SEC`, `--status SUCCESS|PENDING`
- **Verified**: 50/50 in 10s, 100 total BRIDGED, 207 SUCCESS remaining

### 5. Book Pipeline (`hermes-book-pipeline`)
- **Script**: `book_pipeline.py sync|review|quality|status`
- **Frequency**: 12h
- **Commands Implemented**:
  - `sync`: Recovers stalled jobs via `jobs.recoverable()`
  - `review`: Schedules review for `educational_materials` with `current_status='active'`
  - `quality`: Runs `assess_report_quality()` on recent materials
- **Verified**: sync→no_work, review→5 scheduled, quality→3 evaluated (all needs_review)

### 6. News Pipeline (4 services)
| Service | Frequency | Purpose |
|---------|-----------|---------|
| `bridge-raw-news` | 1min | Telegram → raw_news |
| `hermes-news-consumer` | 1min | raw_news → events → 5435 concepts |
| `hermes-news-repair` | 10min | Retry failed queue items |
| `hermes-news-intelligence` | Daily 06:30 | Macro synthesis |

---

## Bug Fixes Applied (2026-10-28)

| Pipeline | Bug | Fix | Verification |
|----------|-----|-----|--------------|
| YouTube | View threshold 2000 chars excluded 525 videos | `v_educational_assets_linkage`: `length(y.transcript) > 1000` | 525 videos now READY_FOR_GENERATION |
| Telegram Bridge | No status update → reprocessing same 50 | `parse_status = 'BRIDGED'` on success | 100 BRIDGED, queue drains |
| Book Pipeline | Import errors (`evaluate_evidence_quality`, `evaluate_report_quality`) | Use actual function names: `assess_content_depth`, `assess_report_quality` | sync/review/quality all run |
| Book Pipeline | argparse subparser bug | Explicit subparser variables instead of `_choices_actions` | CLI works |

---

## Closure Verification Queries

### YouTube 4-Way Check
```sql
SELECT 
  (SELECT COUNT(*) FROM youtube_assets) as assets,
  (SELECT COUNT(*) FROM concepts WHERE source_type='youtube') as concepts,
  (SELECT COUNT(*) FROM knowledge_objects ko 
   WHERE EXISTS (SELECT 1 FROM concepts c WHERE c.concept_id=ko.concept_id AND c.source_type='youtube')) as objects,
  (SELECT COUNT(*) FROM relations WHERE source='youtube') as relations;
```

### Telegram Bridge Progress
```sql
SELECT parse_status, COUNT(*) FROM telegram_messages GROUP BY 1;
```

### Concepts Freshness
```sql
SELECT source_type, COUNT(*) as concepts, MAX(created_at) as latest
FROM concepts 
WHERE source_type IN ('youtube', 'telegram', 'news', 'book')
GROUP BY source_type ORDER BY latest DESC;
```

### YouTube Lifecycle Distribution
```sql
SELECT lifecycle_status, COUNT(*) 
FROM v_educational_assets_linkage 
GROUP BY 1 ORDER BY 1;
```

---

## Monitoring Checklist (Per Pipeline)

| Check | YouTube | NAS OCR | Telegram | Book | News |
|-------|---------|---------|----------|------|------|
| systemd active | ✅ | ✅ | ✅ | ✅ | ✅ |
| Recent journal logs | ✅ | ✅ | ✅ | ✅ | ✅ |
| 5435 concepts updated | ✅ | ✅ | ✅ | ✅ | ✅ |
| Queue draining | ⚠️ slow | N/A | ✅ | N/A | ✅ |
| Timer next run visible | ✅ | ✅ | ✅ | ✅ | ✅ |

---

## Common Pitfalls

1. **FFmpeg YouTube Thumbnails**: Sequential extraction is slow. Consider parallel or skip if not critical.
2. **LLM JSON Parsing**: NVIDIA `response_format=json_object` returns nested wrappers. Parser must handle both direct and wrapped JSON.
3. **Concept Type Mapping**: LLM returns non-standard types (`ticker`, `sector`). Map to canonical (`asset`, `knowledge_concept`) before upsert.
4. **Bridge SUCCESS ≠ Full Pipeline**: YouTube bridge returns SUCCESS before `youtube_assets` insert. Verify all 4 legs separately.
5. **Relations Source Column**: `relations.source` not `relations.source_type`. Filter correctly.
6. **Environment Variables**: Use `EnvironmentFile` in service units, not hardcoded passwords.

---

## Next Session Quick Verification

```bash
# 1. All timers active
systemctl --user list-timers --all | grep -E "(youtube|nas|book|telegram|news|compound|investment)"

# 2. Concepts freshness
PGPASSWORD='@jwlw939812' psql -U osuser -d personalos -h 127.0.0.1 -p 5435 -c "
SELECT source_type, COUNT(*) c, MAX(created_at) l 
FROM concepts WHERE source_type IN ('youtube','telegram','news','book') 
GROUP BY 1 ORDER BY l DESC;"

# 3. YouTube lifecycle
PGPASSWORD='@jwlw939812' psql -U osuser -d personalos -h 127.0.0.1 -p 5435 -c "
SELECT lifecycle_status, COUNT(*) FROM v_educational_assets_linkage GROUP BY 1;"

# 4. Telegram queue
PGPASSWORD='@jwlw939812' psql -U osuser -d personalos -h 127.0.0.1 -p 5435 -c "
SELECT parse_status, COUNT(*) FROM telegram_messages GROUP BY 1;"
```

---

## Related Skills
- `youtube-textbook-compounding-pipeline` — YouTube batch/bridge entry point
- `telegram-knowledge-bridge-runner` — Telegram bridge runner standard
- `nas-telegram-knowledge-pipeline` — NAS/Telegram large batch ops
- `investment-validation-loop` — Investment decision → outcome → knowledge loop