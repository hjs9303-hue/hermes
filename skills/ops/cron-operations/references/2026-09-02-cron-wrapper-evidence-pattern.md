# 크론 표준 래퍼 패턴 (cron_wrapper.sh)

## 개요
2026-09-02 세션에서 도입된 표준 실행 래퍼. 모든 `no_agent: true` 크론은 이 래퍼를 거쳐 실행한다.

## 문제
- 스크립트 경로 검증 로직이 profile scripts 디렉터리 밖 경로를 차단한다.
- 상태값(`last_status`)만 있고 실제 실행 증거가 없다.
- 다음 세션에서 "어떤 스크립트가 어떻게 실행되었나?"를 알 수 없다.

## 해결
1. `jobs.json`의 `script` 필드를 `cron_wrapper.sh`로 통일한다.
2. 원본 스크립트 이름은 `script_args` 필드에 보관한다.
3. `cron_wrapper.sh`는 다음을 수행한다:
   - `profiles/<profile>/scripts/` → `scripts/` → 다른 profile scripts/ 순으로 검색
   - 스크립트 실행 및 출력 캡처
   - `governance/evidence/cron/`에 실행 증거 JSON 저장
   - 원본 출력 그대로 전달

## 검증
- `python3 scripts/cron_health_verify.py`에서 모든 no_agent 크론이 `cron_wrapper.sh`로 표시된다.
- `governance/evidence/cron/`에 실행 증거 파일이 생성된다.

## 관련 파일
- `scripts/cron_wrapper.sh` — 표준 래퍼 스크립트
- `scripts/cron_health_verify.py` — 건강도 검증
- `scripts/meta_loop_verify.py` — 메타루프 종합 검증
