# 2026-09-03 cron_wrapper.sh 버그 수정 기록

## 증상
- `cron_wrapper.sh cleanup_ghost_jobs.py` 실행 시 `line 22: [: missing \`]\`` 오류 발생
- 동일 symptom으로 `5435-지식품질-모니터`, `투자-워치독`, `기술분석-런타임검증` 크론이 `Script not found` / `last_status=error`로 표시됨
- 실제 스크립트는 존재하므로 `script=None` ghost 문제가 아니라 래퍼 버그였다.

## 원인
1. `find_script()` 내 `if [ -f "$d/$SCRIPT_NAME"; then` 에 닫는 `]` 누락
2. 함수 인자 `$1`을 `local name="$1"` 로 저장한 뒤, 루프에서 `"$d/$name"` 대신 `"$d/$SCRIPT_NAME"` 을 써야 하는데 반대로 사용되어 함수 로컬 `name` 이 참조됨

## 수정
- `]` 추가
- 루프 조건을 `"$d/$SCRIPT_NAME"` 으로 통일
- `cleanup_ghost_jobs.py`에 실행 권한 부여

## 검증
- `bash -n cron_wrapper.sh` → 문법 통과
- `cron_wrapper.sh cleanup_ghost_jobs.py` → PASS
- `cron_wrapper.sh analysis_runtime_verify.py` → PASS
- `cron_wrapper.sh run_signal_outcome_tracker.sh` → PASS

## 재발 방지
- `cron_wrapper.sh` 변경 후 반드시 직접 실행 테스트를 포함한다.
- 여러 enabled 크론이 동시에 `Script not found` 로 실패하면 `cron_wrapper.sh` 를 먼저 의심한다.
