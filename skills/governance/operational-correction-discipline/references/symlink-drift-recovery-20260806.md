# 2026-08-06 Symlink Drift Recovery

## 이번 세션에서 확인된 패턴

### 구조 정리 후 심링크 드리프트 발생
- 원인: 2026-08-05 5년 구조 재설계 시 `EXISTING_ASSET_MAP.md` 등 파일 이동 후 profile-local 심링크 갱신 누락
- 영향: `session_start_verify.py` 깨진 심링크_non_quarantine FAIL
- 복구: 작업 기록(`RETRO-2026-08-05_5y-redesign-final.md`, `reclassification_queue/pending/`)에서 의도 확인 후 심링크 재생성

### 유령 크론 실제 missing
- 원인: jobs.json에 존재하지 않는 스크립트 경로 4건 (`longevity_verify.py`, `ssot_drift_check.py`, `model_verify.py`, `registry_history_report.py`)
- 확인: `archive/사용 중지_scripts_20260806/`에 3건 사용 중지 확인 → 의도적 사용 중단
- 조치: jobs.json에서 4건 제거 → 유령 크론 PASS

### 검증 결과
- `session_start_verify.py`: PASS (0 failures)
- 깨진 심링크_non_quarantine: PASS
- 유령 크론: PASS

## 교훈
- 구조 변경 후 cleanup 메커니즘이 없으면 메타데이터가 실제 파일 시스템과 불일치함
- 알려진 문제 등록은 예외 허용이지 cleanup 면제가 아님
- TTL이 없는 known issue는 영구 방치됨
