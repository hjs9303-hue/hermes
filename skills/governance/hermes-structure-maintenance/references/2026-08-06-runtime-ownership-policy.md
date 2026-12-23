# Runtime Ownership Policy
# Date: 2026-08-06
# Session: Hermes 5-year structure redesign, Phase 2.5

## 핵심 발견

`profile-local 런타임/` 존재 자체를 위반으로 보는 정책은 오탐를 유발한다.

### 실제 데이터

- `jiwoo_investing_bot/런타임/`: 25개 파일
- `hermes_gpt3_bot/런타임/`: 7개 파일
- 모두 profile-local 운영 데이터 (session_changes, runner_cycle.log, outbox)

### 데이터 소유권 기준

Global runtime에 속하는 데이터:
- 시스템 전체 상태
- 공통 검증 결과
- 글로벌 이벤트

Profile-local runtime에 속하는 데이터:
- 개별 실행 기록
- 봇별 로그
- 출력 큐
- 세션 기록

## 정책 결정

`profile_boundary_check.py` 규칙:
- `BLOCKED_DIRS`: skills, scripts만 유지
- `런타임/`은 소유권 기준으로 분류, profile-local 허용
- `skills/`는 비어있으면 의도된 최소 프로파일로 허용

## 기준치

Canary Migration 대상 선정 기준:
- 런타임 데이터: 0 또는 7개 이하
- skills/scripts: 비어있음
- 롤백 쉬움
- boundary 위반 적음

## Lessons

- 위치만 보고 글로벌로 통합하면 데이터 소유권이 파괴되고 운영 분석이 오염된다.
- 검증기는 "의도"를 구분하지 못하므로, 오탐가 예상되는 규칙은 설계 단계에서 예외를 둔다.
- Baseline 기반 영향도 측정: migration 전/후 비교로 신규 위반만 분리한다.
