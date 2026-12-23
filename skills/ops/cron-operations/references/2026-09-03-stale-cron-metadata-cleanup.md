# 2026-09-03 크론 메타데이터 정리 + 실행 경로 권한 갭 기록

## stale last_status/last_error 정리
- `cron_wrapper.sh` 버그로 여러 enabled 크론이 동시에 `last_status=error` + `Script not found` 상태가 될 수 있다.
- wrapper를 고쳐도 `jobs.json`의 메타데이터는 **자동 복구되지 않는다**.
- **정리 순서**:
  1. `jobs.json`에서 `last_error`가 stale한 enabled job 식별
  2. `last_status`, `last_error`, `last_delivery_error`를 `null`로 설정
  3. 재실행 테스트로 실제 성공 확인
- `enabled=False`인 ghost job의 `last_status`는 점수 계산에서 제외되므로, enabled jobs만 우선 정리한다.

## cron_wrapper.sh 직접 실행 시 Permission denied
- `cron_wrapper.sh`는 스크립트를 **직접 실행**한다: `"$SCRIPT_PATH" "$@"`.
- Python 스크립트에 shebang이 있어도 **실행 비트가 없으면** `Permission denied`로 실패한다.
- **규칙**: `profiles/<profile>/scripts/*.py`는 cron_wrapper가 직접 호출하므로 항상 `chmod +x`를 확인한다.
- **증상**: wrapper 테스트에서 `Permission denied`가 나오면 스크립트 파일 권한을 먼저 확인한다.

## 존재하지 않는 모듈 import 구조적 갭
- 크론 스크립트가 존재하지 않는 모듈을 import하면 `ModuleNotFoundError`로 실패한다.
- 예: `run_technical_outcome_tracker.py` → `analysis.technical.outcome_evaluator`는 현재 코드베이스에 없다.
- 이는 wrapper 버그가 아니라 **코드 구조 갭**이다.
- **triage**:
  1. 모듈이 실제로 필요한 기능인지 확인
  2. 대체 경로가 있는지 검색 (`grep -rn 'evaluate_judgment'` 등)
  3. 정본을 복원하거나, 해당 크론 잡을 비활성화
- 불확실한 모듈을 새로 생성하기보다, 먼저 기존 코드에서 해당 책임이 어디로 이동했는지 확인한다.

## 고아 크론 자동 정리 복리 구조
- `cleanup_ghost_jobs.py`는 여러 profile의 `jobs.json`을 전수 검사해 `script=None` 잡을 비활성화한다.
- 정리 스크립트만 있고 **자동 실행 크론이 없으면 효과가 일회성**으로 그친다.
- **구조 교정**: 매일 자동 실행하는 `고아크론-일일정리` 잡을 추가한다.
  - schedule: `0 4 * * *`
  - script: `cleanup_ghost_jobs.py`
  - workdir: profile scripts 디렉터리
- 검증: `cron_wrapper.sh cleanup_ghost_jobs.py` 직접 실행으로 정상 작동 확인.
