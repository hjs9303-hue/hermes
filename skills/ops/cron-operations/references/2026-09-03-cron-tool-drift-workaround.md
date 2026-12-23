# 2026-09-03 크론 도구 드리프트 우회 기록

## 오류 1: `cronjob update`에서 `repeat='forever'` 버그
- 증상: `cronjob action=update job_id=... repeat='forever'`
- 결과: `'<=' not supported between instances of 'str' and 'int'`
- 원인: `cronjob` 도구 내부에서 문자열 repeat와 정수 비교가 섞여 발생.
- 영향: 도구로는 `repeat` 수정이 불가능하다.
- 우회: 실제 `jobs.json`을 직접 편집한다.
  - 대상 profile의 `cron/jobs.json`을 읽는다.
  - 대상 job의 `repeat`를 `{"times": None, "completed": 0}`로 정상화한다.
  - 저장 후 재읽기로 변경 반영을 확인한다.

## 오류 2: `cronjob create`에서 `workdir` 전달 버그
- 증상: `cronjob create ... workdir='/home/fred9303/.hermes'`
- 결과: 동일 `'<=' not supported between instances of 'str' and 'int'`
- 우회: `workdir`를 생략하고 `script`만 지정한 뒤 생성한다.
- 생성 후 실제 jobs.json에 workdir가 필요하면 직접 편집으로 추가한다.

## script 경로 이중 접두사 버그
- 증상: `cronjob list`에서 `script: scripts/analysis_runtime_verify.py`로 보이나 실제 실행은 `scripts/scripts/analysis_runtime_verify.py`로 시도.
- 원인: runner가 workdir 기반으로 절대 경로를 재구성할 때 접두사가 이중화.
- 영향: `Script not found`로 크론이 실패한다.
- 우회: jobs.json의 `script`를 **절대 경로**로 직접 정정한다.
  - 예: `/home/fred9303/.hermes/scripts/analysis_runtime_verify.py`
- 편집 전후로 `last_error`의 script 경로와 jobs.json의 `script` 값이 일치하는지 확인한다.

## 글로벌 목록과 실제 저장 위치 분리
- `cronjob list`에 job이 보여도, profile `cron/jobs.json`에 해당 id가 없으면 **별도 등록 필요** 상태다.
- 다음 경로를 전수 확인해야 한다:
  - `/home/fred9303/.hermes/resources/cron/jobs.json`
  - `/home/fred9303/.hermes/profiles/<profile>/cron/jobs.json`
  - `/home/fred9303/.hermes/state/<profile>/cron/jobs.json`

## 실측 검증
- 편집 후 다음을 확인한다:
  1. `repeat` 필드가 dict인지
  2. `enabled=true`, `state='scheduled'`인지
  3. `last_error`에 더 이상 잘못된 경로가 없어야 함
