# NAS OCR Runtime Findings - 2026-09-02 Session Update

## Confirmed Unclosed Pipeline Event
- Symptom: `nas_ocr_pipeline_v2.py all` remained running after `batch_end`.
- Evidence:
  - `nas_ocr_progress.jsonl` last event: `{"event":"batch_end","total":93,"ok":48,"fail":0,"skip":45}`
  - `/tmp/nas_ocr_pipeline_v2.lock` size=0, mtime older than batch start
  - No `tesseract` child processes, but main PID still alive
- Root cause class: main process does not hard-close after batch completion; no batch runtime cap.

## Applied Fix
- Added optional batch runtime cap via `NAS_OCR_BATCH_MAX_SECONDS` using `SIGALRM`.
- Default off (`0`) in code and systemd unit.
- Verified:
  - `py_compile` PASS
  - service restart succeeded
  - new PID active, env unchanged
  - `/tmp/nas_ocr_pipeline_v2.lock` refreshed by new process

## Stale /tmp Lock Hygiene
- 258 old `/tmp/nas_ocr_*.txt.lock` files older than 1 hour observed.
- Not necessarily an active failure, but residual state from prior runs.
- Cleanup rule: only when `nas_ocr_pipeline_v2.py` process is absent.

## Runtime State at Session End
- Service: active running
- Main PID: 2276292
- Uptime since fix deployment: 2026-09-02 17:57 KST
- Batch state: in progress or newly started; no confirmed completion yet
- Env: `NAS_OCR_SUBPROCESS_TIMEOUT=300`, `NAS_OCR_TESSERACT_TIMEOUT=180`
- Unit file: `/home/fred9303/.config/systemd/user/hermes-nas-ocr.service`
