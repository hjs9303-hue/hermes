# 조사 지도 갱신 — 2026-09-19 세션 정리

## 本次调查更新

### 新增确认项
1. **session_start_verify.py 경로 정규화 버그** — `Path(script).name`으로 basename만 추출하여 `chart/watch_checker.py` 같은 하위 디렉터리 경로를 `watch_checker.py`로 잘라서 탐색. 수정 완료.
2. **jobs.json script 경로 형식 불일치** — `python3 /full/path --args`, `relative/path.py`, `basename.py`가 공존. basename-only 정책으로 통일.
3. **phantom cron 잔재** — `hermes_gpt12_bot`, `jiwoo_hermes_bot`의 경로 정규화 완료.

### 수정된 파일
- `scripts/session_start_verify.py` — 경로 정규화 버그 수정
- `profiles/hermes_gpt12_bot/cron/jobs.json` — script 경로 정규화
- `profiles/jiwoo_hermes_bot/cron/jobs.json` — script 경로 정규화

### 새로 생성된 파일
- `scripts/tts/voice_tts_utils.py` — TTS 폴백 체인 중앙화
- `scripts/investment/engine/` — 모듈화 준비 (5개 모듈)
- `scripts/validate_cron_paths.py` — 경로 탐색 검증 스크립트

### 조사 지도 상태
- INDEX.yaml: 321 항목 (확정 87, 폐기 182, 미확인 18, 완료 10, 진행중 2, 검증됨 1, 검증완료 1, 확인됨 1)
- AREAS/: 258 파일
- 깨진 경로: 0
