# NAS OCR Runtime Findings - 2026-09-02

## Service Status
- `hermes-nas-ocr.service`: active running
- MainPID: 2069650
- Elapsed: restart 후 안정화 상태
- RestartCounter: 0 (2026-09-01 20:41 이후 stable)
- 환경변수: `NAS_OCR_SUBPROCESS_TIMEOUT=300`, `NAS_OCR_TESSERACT_TIMEOUT=180`

## 2026-09-01 SIGKILL Event
- 13:01:00 SIGKILL (status=9/KILL), consumed 18h53m CPU / 5h17m wall, 1.2G memory peak, 583.7M swap
- systemd restart counter reached 5 (StartLimitBurst=3, but persistent restarts allowed recovery)
- 13:01:11 auto-restart #1
- 13:02:23 SIGKILL again (1m22s wall, 134.6M peak)
- 13:02:33 auto-restart #2
- 13:31:26 SIGKILL (1h36m CPU / 29m wall, 1G peak)
- 13:31:36 auto-restart #3
- 13:32:34 SIGKILL (3.2s CPU / 1m8s wall, 88.2M peak)
- 13:32:44 auto-restart #4
- 13:34:07 SIGKILL (5.6s CPU / 1m33s wall, 125M peak)
- 13:34:18 auto-restart #5
- Stopped manually at 20:38:59, then restarted at 20:41:22 → stable since

## Interpretation
- Memory pressure is possible but unconfirmed; dmesg read failed (Permission denied)
- Fast successive SIGKILLs (1m-3m) suggest timeout or watchdog rather than pure OOM
- Long-running 18h job before first SIGKILL suggests resource exhaustion over time

## Latest Batch Result (from nas_ocr_batch.log)
- total=198, ok=63, fail=62, skip=73
- `pdftoppm` timeout=120s, `tesseract` timeout=90s
- Failures concentrated on large/complex PDFs (NCS books, trading materials, whitepapers)

## Backup Path Status
- `hermes-weekly-backup.service`: running (oneshot, started Sep 02 12:47)
- Backup sequence verified: tar → local integrity → NAS transfer → hash → TTL → offsite → 3-2-1 PASS
- `nas_backup.log`, `nas_backup_3day_local.log`, `nas_backup_3day_trace.log`: 0 bytes
- Lock file `/home/fred9303/.hermes/runtime/locks/nas_backup_3day.lock`: 0 bytes, mtime=2026-08-24 23:17:31
- **Important**: weekly-backup uses `hermes-weekly-backup.service`, not `nas_backup_3day.service`
- `nas_backup_3day.sh` is the script, executed by weekly-backup unit
- The 0-byte `nas_backup_3day_*` logs mean that script has NOT run recently; the weekly-backup uses different log destination via journal

## Environment Variables
- gateway service env: `HERMES_HOME=/home/fred9303/.hermes`
- `nas_ocr_pipeline_v2.py` supports `NAS_OCR_MAX_WORKERS`, `NAS_OCR_BATCH_LIMIT`, `NAS_OCR_SUBPROCESS_TIMEOUT`, `NAS_OCR_TESSERACT_TIMEOUT`
- systemd unit does NOT yet have `NAS_OCR_SUBPROCESS_TIMEOUT` or `NAS_OCR_TESSERACT_TIMEOUT` set

## Pipeline Output Paths
- Source: `/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료`
- Final: `/mnt/nas_10tb/hermes/헤르메스 처리자료/투자자료/OCR텍스트` (0 files at inspection)
- Failed: `/mnt/nas_10tb/hermes/헤르메스 처리자료/투자자료/검증자료/failed` (0 files at inspection)
- Provenance: `/mnt/nas_10tb/hermes/헤르메스 처리자료/투자자료/연결정보/provenance.jsonl` (75 lines)
- Pipeline log: `.../연결정보/pipeline_log.jsonl` (75 lines, last ts 2026-08-30T08:40:57)

## NAS Mount
- `//192.168.219.118/10TB저장소` mounted at `/mnt/nas_10tb`
- 9.1T total, 6.8T used, 2.4T available (75%)
- CIFS mount with `soft` option

## pdf2image timeout Parameter
- `convert_from_path()` supports `timeout: int = None`
- When set, raises `PDFPopplerTimeoutError` after given seconds
- Current call in `nas_ocr_pipeline_v2.py` does NOT pass timeout

## pytesseract timeout
- `pytesseract.image_to_string()`는 **timeout 파라미터를 지원**한다. 미적용 시 느린 이미지 처리 시 스레드가 blocking된다.
- 검증: `inspect.signature(pytesseract.image_to_string)` → `timeout=0` 존재 확인
- 실제 적용: `pytesseract.image_to_string(img, lang=lang, config=cfg, timeout=TESSERACT_TIMEOUT)`

## Modification Applied
- Added `SUBPROCESS_TIMEOUT` (default 300s) and `TESSERACT_TIMEOUT` (default 180s) constants
- Applied `timeout=SUBPROCESS_TIMEOUT` to `convert_from_path()` call
- Applied `timeout=TESSERACT_TIMEOUT` to `pytesseract.image_to_string()` calls in `ocr_page_multi()` and `ocr_pdf2image_extract()`
- Added `NAS_OCR_SUBPROCESS_TIMEOUT=300` and `NAS_OCR_TESSERACT_TIMEOUT=180` to systemd unit `Environment=`
- Restarted `hermes-nas-ocr.service` and verified env exposure via `ps eww -p <MainPID>`
