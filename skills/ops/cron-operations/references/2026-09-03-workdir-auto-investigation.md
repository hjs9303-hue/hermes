# 2026-09-03 workdir 자동 주입 코드 드리프트 조사

## 발견 배경
회고에서 "jobs.json 생성 시 workdir 기본값 자동 주입 규칙이 코드에 없다"는 지적이 나왔다.
이를 실측으로 확인한 결과다.

## 증거
1. `cron/jobs.py:1110` `_normalize_workdir(None)` → `None` 반환
2. `cron/jobs.py:1294` `create_job(workdir: Optional[str] = None)`
3. 실제 `jiwoo_investing_bot/cron/jobs.json` 모든 enabled job은 수동으로 workdir 설정된 상태

## 코드 드리프트 결론
스킬(`cron-operations`)에는 workdir 규칙이 있지만,
`create_job()` 기본값이 `None`이라 자동 주입되지 않는다.
이것이 반복 오류의 근본 원인이다.

## 교정 위치
`cron/jobs.py:create_job()` 내 `normalized_workdir = _normalize_workdir(workdir)` 뒤,
`None`일 때 canonical workdir를 삽입하도록 수정.

## 검증 패턴
- create_job 테스트에서 workdir 미지정 시 기본값 삽입 확인
- runtime_structure_verify.py check_jobs_workdir() PASS 확인
