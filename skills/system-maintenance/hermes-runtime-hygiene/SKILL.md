---
name: hermes-runtime-hygiene
description: Clean Hermes tmp/cache/logs and disable unused services without changing
  models.
index_description: Clean Hermes tmp/cache/logs and disable unused services without
  changing models.
trigger:
- Clean
- Hermes
- tmp
- cache
- logs
- 청소해줘
- 서버 청소
- 좀비 청소
- 정리해줘
category: system-maintenance
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- llm-provider-runtime-verification
- skill-library-maintenance
- systemd-operational-verification
- skill-library-stewardship
---

# Hermes Runtime Hygiene

Optimize Hermes disk usage and runtime clarity without changing models or providers.

## 빠른 실행 (Fast Execution Path)
사용자가 "청소해줘", "좀비 프로세스 정리해줘", "컴퓨터 청소해줘" 등 일상어로 청소를 요청하면:
1. `bash /home/fred9303/.hermes/scripts/autorun_zombie_cleanup.sh` 를 즉시 실행한다.
2. 정리된 stale 프로세스 개수와 로그 결과를 사용자에게 친절하게 요약 보고한다.

## Core Principle
- Model/config unchanged. Only runtime artifacts, caches, logs, and unused automation are touched.
- Default for cleanup/archive classes is archive-only: move to an archive folder; do not delete unless the user explicitly authorizes deletion.
- Preserve operational traceability: never delete audit/dump files unless user explicitly authorizes.
- Disable-with-record beats deletion for services: keeps recovery cheap and state unambiguous.

## Cleanup Sequence

### 1. Service retirement
```bash
systemctl --user disable --now <service>.timer <service>.service
systemctl --user stop <service>.timer <service>.service 2>/dev/null || true
```
Then in `~/.hermes/cron/registry.yaml`, set:
```yaml
lifecycle:
  status: disabled
  disable_reason: '<why>'
  disable_date: 'YYYY-MM-DD'
```
Keep unit files for cheap recovery.

### 2. Temporary files
```bash
du -sh ~/.hermes/tmp
lsof ~/.hermes/tmp/<target> 2>/dev/null || echo "no open handles"
find ~/.hermes/tmp -maxdepth 1 -type f -mtime +7 -delete 2>/dev/null
find ~/.hermes/tmp -type d -empty -delete 2>/dev/null
```
Never touch `/tmp/tess_*` while OCR pipeline is running.

### 3. Cache
```bash
find ~/.hermes/cache -type f -mtime +30 -delete 2>/dev/null
find ~/.hermes/cache -type d -empty -delete 2>/dev/null
```

### 4. Log rotation
Check if crontab has logrotate:
```bash
crontab -l | grep logrotate || echo "missing"
```
If missing, add:
```bash
(crontab -l 2>/dev/null; echo "0 3 * * * /usr/sbin/logrotate --state ~/.hermes/logrotate.state ~/.hermes/logrotate.conf") | crontab -
```
If logrotate fails on /var/log/hermes with permission denied:
```bash
sudo chown -R fred9303:fred9303 /var/log/hermes
```
Then run logrotate once manually.

### 5. Symlink hygiene
Find circular or broken symlinks:
```bash
find ~/.hermes -type l -exec readlink {} \; | grep -E '^$|^\./$'  # broken/self-ref
```
Remove only confirmed useless ones. Preserve symlinks that are referenced in config or code.

### 6. Session files
Default: preserve. Only delete with explicit user authorization. They serve as governance audit trail.

## Cleanup Inventory & Archive-Only Workflow

This section overrides the Fast Execution Path for archive/audit requests; do not use autorun_zombie_cleanup when the request is inventory/archive-only.

Use this when the request is a cleanup/audit: timers, scripts, profiles/bots, or a parent cleanup ticket.

1. Inventory first and report actual counts, not the requested counts. Timers: `systemctl --user list-timers --all` and `list-unit-files`. Scripts: a wiring/orphan tool plus a bounded broad reference scan. Bots/profiles: units, profile directories, logs/process/registry entries. If the requested count differs from the inventory, say so; the discrepancy is a finding.
2. Classify by evidence, not by age or file count. Last execution/state for timers; references (timer/cron/another script import/call/governance/evidence/shared doc) for scripts; live process, cron/registry/service-map entry, and active reader/writer for profiles/bots. Only move what is confirmed unused or unreferenced. Keep ambiguous or unverified items and list them.
3. Archive-only: move, never delete. For each moved target, record the pre-move fingerprint (path, size, mtime, sha256), reason, reference-check result, destination, and what else changed. Write the manifest before `mv` so the pre-move state is captured; update it with the destination afterward.
4. Do not enable/start/restart a timer or service during a cleanup review unless the user explicitly authorizes it. If it is still needed, write an activation plan (enable/start once, verify health, keep schedule) and leave execution for approval.
5. Check for a parent/cleanup ticket and any queue review before closing anything. If the review has not run or evidence is incomplete, append a short decision basis (done, pending, close conditions) and keep the ticket open. Do not close or claim completion just because the local moves are done.
6. Report in the cleanup/audit shape: one-line conclusion; list and evidence numbers; verification method; not-yet-verified; next action. Separate "moved by me" from "already archived" and re-measure immediately before reporting.

## Verification

After each step, run `du -sh` on the target to confirm reduction. Final report should include before/after sizes.

## Cron Job Hygiene
When a cron job consistently errors (e.g., missing script, no data to send):
1. Check if the error is real (missing file) or benign (no data = normal).
2. For benign empty-data errors: change script to `[SILENT]` output + exit 0 instead of exit 1.
3. For missing scripts: fix the path or replace with existing equivalent script.
4. Never leave a cron job in error state without a documented reason.

## Pitfalls
- Do NOT delete `/tmp/tess_*` while nas_ocr_pipeline_v2.py is running.
- Do NOT delete request_dump_* session files without user approval; they are governance audit artifacts.
- Do NOT remove symlinks that are referenced in config.yaml, systemd units, or code.
- logrotate on /var/log/hermes may fail if files are root-owned; chown first.
- Empty directory cleanup with `find -delete` is safe but audit the paths first.
- Backup staging archives can be corrupt when the backup service is killed mid-tar (SIGTERM during `tar`/NAS sync). Never delete a staging `hermes_full_*.tar.gz` on age alone — run `gzip -t` first. In one case 6 of 7 files were truncated and only the 17 GB one passed.
- The weekly backup service has been observed terminating with status=15/TERM repeatedly (journal: `hermes-weekly-backup.service`), leaving incomplete staging files and no NAS copy. Check `journalctl --user -u hermes-weekly-backup.service` before trusting staging retention.
- Concurrent cleanup counts move under you. Re-measure immediately before reporting; another worker may have archived the same target. Say "moved by me" vs "already archived"; do not re-archive or claim the change.
- `mv` to an archive folder is not an archive record. Write a manifest (original path, reason, hash, backup, reference check) or the next worker cannot tell whether the move was deliberate.
- A unit that reports `disabled`/`static` is not necessarily unused. Check `systemctl --user list-timers --all` (LAST/PASSED columns) and `is-active` before archiving a timer/service as unused — other units can start a disabled unit, and `Restart=always` keeps it cycling.
- A cleanup request may already have an approved ticket that defines scope (batch order, archive-only, evidence format). Find it in the pending/hold queue and the investigation log before moving anything; a target already moved by another worker is a verification, not a to-do.
- Write the manifest before the move, not after. A post-move manifest cannot capture the pre-move size/mtime/hash; record the fingerprint first, then `mv`, then update the manifest with the destination.
- Do not treat a narrow wiring scan as the whole reference check. A file can be flagged orphan by a top-level/systemd/cron scan while governance SKILL.md, evidence reports, or shared docs call it; run a bounded broad reference check and keep anything with a strong reference. Terminal cache/log mentions are weak, not functional usage.
- Do not enable/start/restart a timer or service during a cleanup review unless the user explicitly authorizes it. If the unit is still needed, write an activation plan (enable/start once, verify, schedule) and leave execution for approval.
- Do not close a parent/cleanup ticket just because the cleanup steps are done. Check the actual folder/status and any queue review; if the review has not run or evidence is incomplete, append a decision basis (done/pending/close conditions) and keep it open.
- A child prework ticket can be canceled with a false "parent already completed/canceled" reason. Check the parent's actual folder/status before accepting it; append a correction note instead of closing.
- Re-measure the parent folder immediately before reporting; another worker may have moved the same target. Say "moved by me" vs "already archived"; do not re-archive or claim the change.

## Quarantine-based Cleanup Pattern

When removing or consolidating runtime artifacts, move them into `runtime/quarantine/<category>/` instead of deleting outright. This preserves recoverability and creates an auditable trail.

### Pattern
```bash
QUAR="$HERMES_HOME/runtime/quarantine"
mkdir -p "$QUAR/<category>"
mv <target> "$QUAR/<category>/"
find "$QUAR/<category>" -maxdepth 1 -type f -printf '%f %s bytes\n' > "$QUAR/<category>/manifest.txt"
```

### Active use cases
- Backup files: `backups_consolidated/`
- SSOT backups: `ssot_registry_backups/`
- Model cache copies: `models_dev_cache_backups/`

## models_dev_cache.json Deduplication

`models_dev_cache.json` is read from `$HERMES_HOME/models_dev_cache.json` by `hermes-agent/agent/models_dev.py::_get_cache_path()`. Profile-local and runtime-state copies are not read by active code, but they accumulate and cause confusion.

### Consolidation
1. Ensure canonical cache exists at `$HERMES_HOME/models_dev_cache.json`
2. Quarantine all other copies under `runtime/quarantine/models_dev_cache_backups/`
3. Record manifest with original path and size

### Verification
```bash
find "$HERMES_HOME" -name 'models_dev_cache.json' -type f
# Expected: only $HERMES_HOME/models_dev_cache.json
```

## Memory Path Canonicalization

Hermes memory has two live paths:
- `memories/MEMORY.md` (profile-local symlink target)
- `resources/state/memories/active/MEMORY.md` (canonical)

Canonicalize to `resources/state/memories/active/` and make `memories/MEMORY.md` a symlink to it. Remove broken profile-local symlinks that point elsewhere.

### Cleanup
```bash
CANONICAL="$HERMES_HOME/resources/state/memories/active"
ln -sfn "$CANONICAL/MEMORY.md" "$HERMES_HOME/memories/MEMORY.md"
ln -sfn "$CANONICAL/USER.md" "$HERMES_HOME/memories/USER.md"
find -L "$HERMES_HOME/memories" -maxdepth 2 -type l -delete
```

## Systemd Dead Service Triage

Hermes installs many systemd user services. Inventory and decide per unit: enable/disable or remove. Do not assume "installed = needed".

### Triage
```bash
systemctl --user list-units --type=service --state=inactive --no-pager --all | grep hermes
```

For each unit:
- `enable --now` if it should be active
- `disable --now` if it should stay off but be recoverable
- Remove unit file only if function is deprecated

### Profile/bot retirement (profile directory, not just a unit)

A profile directory can be unused even when a unit still points at it, and it can be in use even when no process is running (registered gateway worker). Check both before moving.

Decision table:
- cron/jobs.json has jobs, or a registry/service map lists it as an active worker → keep. Record why.
- Only references are stale docs/backups/archive/session dumps → treat as no live reference, but confirm with a bounded grep across config, registry, scripts, services, governance (excluding the profile itself, archives, backups, logs, cache).
- No live process, no cron jobs, no registry/service-map entry, no active reader/writer → archive candidate.
- Ambiguous (registered but not running, or references only in old reports) → keep and list as unverified; do not archive.

Archive sequence:
1. Stop/disable any unit that points at the profile; stop before moving the unit file if it is in a restart loop.
2. Move the profile directory to an archive folder (never delete).
3. Move any unit file that points at it to the same archive folder; run `systemctl --user daemon-reload`; `reset-failed` if needed.
4. Write a manifest with original path, archive path, reason, sha256, tar backup, reference-check command/result, and what else changed.
5. Re-measure the parent directory count immediately before reporting. Other workers may be archiving at the same time; separate what you moved from what was already archived. Do not claim credit for moves you did not make.

Pitfall: a profile with a symlinked logs/cache path can look large or active because the target is shared. Resolve symlinks before judging activity.

## Timer Dedup (타이머 중복 정리)

Compare what timers DO, not their names. Normalize each unit's ExecStart (strip `Environment=` prefixes, expand `%h`) and group by script basename: only pairs sharing a script are merge candidates; identical purpose with different scripts still needs a per-pair check against schedule and output target.

- Candidate groups the user names (backup/news/watchdog) often turn out to have zero true duplicates — report the per-timer role table and move nothing rather than forcing a merge. Staggered schedules (02:00/02:05/02:25 backups, 2min/5min/10min watchdogs) are deliberate, not duplication.
- Archiving a `.timer` stops its job just like retiring a service. Treat it with the same manifest + stop/disable sequence, and never archive a timer that still shows in `list-timers` without a stop plan.
- A pair sharing one script (bridge + worker style) is a functional merge, not a cleanup: schedule and batch-size changes need the owner's approval and a revert test before touching units.

## Duplicate Skill Canonicalization

Two skill folders whose SKILL.md differ only in `name:` are one skill with two names. Canonicalize before archiving:

1. Pick the canonical name from real usage, not folder mtime: use_count/last_used in the usage file and the skill index.
2. Update every DIRECT reference so the surviving name resolves: the skills registry entry, the lifecycle plan line, and the lifecycle ledger entry. Remove the duplicate's block rather than renaming it — its stored description may describe a different tool entirely.
3. Patch the derived indexes too (router index, root index stub, tiered indexes, min.jsonl, stats.md). They are generated, but the router serves them immediately and a stale entry can route to the archived folder.
4. Archive the losing folder with the pre-edit copies of the reference files inside it (the archive is the backup), then re-run the index rebuild and verify the losing name no longer appears anywhere.

## Backup File Consolidation

`.bak`, `.old`, `.backup` files scattered across active directories create ambiguity about what is current. Move them into quarantine subdirectories by category rather than deleting.

### Active locations to scan
- `scripts/*.bak.*`
- `config/*.bak.*`
- `governance/*.bak.*`
- `memories/*.bak.*`

Move to `runtime/quarantine/backups_consolidated/` or `runtime/quarantine/ssot_registry_backups/` as appropriate.

## Database Hygiene (state.db 메시지 정리 + VACUUM)

Hermes 각 봇 프로필의 `runtime/state/<profile>/state.db`는 `messages` 테이블에 세션 메시지를 누적한다. 활성 세션이 지속되면서 `active=0` 또는 `compacted=1`인 비활성 메시지가 쌓여 DB가 1GB 이상으로 비대해진다.

### 점검 방법
```bash
# 각 프로필별 메시지 현황
sqlite3 ~/.hermes/runtime/state/<profile>/state.db "SELECT COUNT(*) as total, SUM(CASE WHEN active=1 THEN 1 ELSE 0 END) as active, SUM(CASE WHEN active=0 OR compacted=1 THEN 1 ELSE 0 END) as inactive FROM messages;"
```

### 정리 절차
1. **비활성 메시지 삭제**: `active=0 OR compacted=1`인 레코드 삭제
2. **VACUUM 실행**: 삭제 후 공간 회수 (SQLite는 DELETE만으로는 파일 크기 줄어들지 않음)
3. **WAL 체크포인트**: `PRAGMA wal_checkpoint(TRUNCATE)`로 WAL 파일 크기 축소

```bash
sqlite3 ~/.hermes/runtime/state/<profile>/state.db "DELETE FROM messages WHERE active=0 OR compacted=1; VACUUM; PRAGMA wal_checkpoint(TRUNCATE);"
```

### 자동화 권장
- `scripts/state_db_retention.py` (90일 정책) 크론 등록
- 주기적 VACUUM 스크립트 별도 생성 후 크론 등록 (예: 주 1회)
- 정리 전후 `du -sh state.db`로 효과 검증

### 주의사항
- 활성 세션 중인 DB는 트랜잭션 락 걸릴 수 있음 → 서비스 중단 시간대(새벽)에 실행
- `messages_fts*` FTS 테이블도 함께 정리되어야 함 (자동 연동됨)
- 프로필별 개별 실행 필요 (동시 실행 시 락 경합)
- **Dry-run 시 FTS 인덱스 카운트 차이로 비활성 메시지 수가 실제보다 많게 나올 수 있음** (2026-11-04 확인: dry-run 47만 건 vs 실제 삭제 10만 건). 실제 삭제는 `active=0 OR compacted=1` 조건에 정확히 부합하는 레코드만 대상.

## Backup Staging Hygiene (NAS 검증 후 로컬 스테이징 정리)

`nas_backup_3day.sh`는 풀백업을 로컬 스테이징(`backups/staging/`)에 만들고 NAS 전송·검증 후 **최신 1개만 남긴다**(그 뒤는 삭제). 스테이징은 백업 본체가 아니라 전송 대기 구역이다.

### 삭제 전 확인 (필수)
- 같은 범위를 덮는 다른 사본이 실제로 있는지 확인한다. 전체 백업, 일일 코어 스냅샷, DB 덤프는 범위가 달라 서로 대체되지 않는다. "NAS에 있다"는 말이나 디렉터리 목록만으로는 부족하고 경로의 날짜·파일 종류·크기를 확인한다.
- 전체 백업을 지우기 전에는 전체 백업 또는 DB를 포함한 복원 가능 세트가 최신으로 있는지 확인한다. 코어 스냅샷만 남아 있으면 전체 복원 경로가 끊길 수 있다.
- 삭제 전에 무엇을 지웠는지(경로·크기·이유)를 기록한다.

### 수동 삭제 순서
```bash
# 압축 무결성은 Pitfalls의 gzip -t 규칙을 따른다.
# 무결성 통과 + 대체 사본 확인 후에만
rm "$file"
```

### 자동화 방향
NAS 전송·해시·복원 검증이 모두 통과한 뒤에만 로컬 원본을 지우는 로직이 가장 안전하다. 스크립트 수정 전에는 보존 정책(최신 1개)을 신뢰해 자동 삭제하지 않고 위 수동 순서를 지킨다.

## Unused Large Venv Detection (미사용 대형 가상환경 탐지)

`tools/` 하위에 생성된 대형 가상환경(megaparse-311: 6.5GB, raganything-env: 201MB 등)이 실제 파이프라인에서 import/실행되는지 확인하고 미사용 시 격리/삭제한다.

### 탐지 방법
```bash
# 1. 크기 순 정렬
du -sh ~/.hermes/tools/*/ | sort -hr

# 2. 최근 30일 내 import/실행 기록 확인
grep -r "megaparse" ~/.hermes/scripts/ ~/.hermes/cron/ ~/.hermes/profiles/*/bot.py 2>/dev/null
grep -r "raganything" ~/.hermes/scripts/ ~/.hermes/cron/ ~/.hermes/profiles/*/bot.py 2>/dev/null

# 3. 시스템 Python에서 import 테스트
~/.hermes/tools/megaparse-311/bin/python -c "import megaparse" 2>&1
```

### 조치 기준
- **미사용 확인 시**: `runtime/quarantine/unused_venvs/`로 이동 후 일정 기간(예: 30일) 뒤 삭제
- **사용 중이나 과도한 의존성 시**: 필요한 패키지만 별도 경량 venv로 분리, 원본 격리
- **필수 의존성 시**: 유지하되 크기 모니터링 추가

### 현재 발견 사례 (2026-11-04)
- `tools/megaparse-311/` (6.5GB): nvidia(2.7GB) + torch(1.1GB) + onnxruntime(770MB) 등 ML 스택. 최근 import 기록 없음 → **격리 권장**
- `tools/raganything-env/` (201MB): 사용 여부 추가 확인 필요

### 실행 검증 추가 사항 (2026-11-04)
- `document_parser.py`는 megaparse/raganything을 파서 백엔드 후보로 나열하나, 실제 파이프라인(`multimodal_document_parser.py`, `v2_pipeline_handlers.py`)은 **PyMuPDF, python-pptx, ebooklib, docx2txt, tesseract** 등 시스템 패키지/경량 라이브러리만 사용 중
- `grep -r "megaparse\|raganything" ~/.hermes/scripts/ ~/.hermes/cron/ ~/.hermes/profiles/*/bot.py` → **결과 0건** (import/호출 코드 없음)
- 격리 후에도 문서 파싱 파이프라인 정상 동작 확인 필요 (향후 테스트 시)
### 2026-11-15 Compound Loop Automation — Disk Impact Verification

투자 복리 루프 자동화(3대 컴포넌트) 구현 완료 후 디스크 증가량 검증:

| 컴포넌트 | 저장 방식 | 예상 월 증가량 |
|-----------|-----------|----------------|
| Pattern Miner | `concepts` 테이블 `domain='auto_pattern'` 업서트 | ~2 KB/패턴 × 수백 개 = **< 1 MB** |
| Auto Executor | `paper_trade_log` 행 추가 (기존 스키마) | ~500 B/거래 × 일 100건 = **~50 KB/일** |
| Knowledge Injection | 메모리상 계산만, 디스크 저장 없음 | **0** |

**총 예상 증가: 월 ~2 MB** (이전 백업 폭주 26.5 GB와 무관)

**안전장치:**
- Pattern miner: 최소 표본 3건, 승률 65% 미만 저장 안 함
- Auto executor: 슬리피지/신뢰도/현재가 체크 모두 통과해야 실행
- 크론/시스템드 등록 안 함 (사용자 수동 실행만)
- 드라이런 모드로 사전 검증 가능

**검증 기록**: `skills/investment/investment-validation-loop/references/compound-loop-automation-2026-11-15.md`

### 2026-11-16 Dashboard Reliability Improvements

**Health Endpoint** (`/health`):
- Returns: `{"status":"ok","service":"hermes-dashboard","version":"2.0","timestamp":"...","uptime_seconds":...}`
- Added to `server.py` `do_GET()` with start_time tracking on `ThreadingTCPServer`
- Enables load balancer / monitoring integration

**Log Rotation** (`/home/fred9303/.hermes/logrotate.d/hermes-dashboard`):
- Daily rotation, 14-day retention, compression
- Sharedscripts with `systemctl --user reload hermes-dashboard-web.service` postrotate
- Single wildcard pattern for all `logs/*.log` (no duplicates)

**Approval History API** (`/api/approvals/history`):
- Returns all approvals (pending/approved/rejected) sorted by created_at desc
- In-memory `_PENDING_APPROVALS` dict used as source
- Fixes "지난 승인 내역 못 찾음" problem

**Multi-Source Price Fetching** (via `fetch_price_multi.py`):
- yfinance → pykrx (Korean) → ccxt (Binance crypto) fallback chain
- LRU cache (128 entries) with manual invalidation
- Integrated into `investment_validation_loop.py::fetch_current_price()`
- Verified: 005930.KS, AAPL, NVDA, BTC-USD all working
