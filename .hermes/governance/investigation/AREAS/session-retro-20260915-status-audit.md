# 2026-09-15 세션 원점 회고·상태 명령 재검증

- 상태: 확인됨
- 범위: 이번 세션의 5개 체감 기능, `/status` 집계, queue·incident·handoff 연결, 런타임 검증

## 놓친 점과 교정

1. 새 상태 명령에 전용 회귀 테스트가 없어 다음 변경에서 출력 계약이 깨질 수 있었다.
   - 교정: `tests/test_status_command_regression.py` 추가, queue 집계·단일 조회·상태 판정을 고정했다.
2. `FAILED_FINAL` 누적 이력을 현재 실패로 합산해 정상 처리 중인 시스템도 계속 경고할 수 있었다.
   - 교정: 활성 `FAILED`와 종결 `FAILED_FINAL`을 분리 표시하고 전체 상태 판정에서는 활성 실패만 사용한다.
3. `/status`가 queue를 두 번 조회해 같은 응답 안에서 서로 다른 시점의 수치를 섞을 수 있었다.
   - 교정: 한 번 읽은 counts를 재사용한다.
4. first-failure 증거가 있어도 Telegram health 파일만 보면 최근 이상 없음으로 표시될 수 있었다.
   - 교정: 상태 요약에 incident evidence 존재를 반영한다.
5. 초기 서비스 범위가 collector까지였고 실제 queue consumer·pipeline meta loop를 누락했다.
   - 교정: 실제 queue 실행 경로의 두 서비스를 핵심 상태에 포함했다.

## 현재 확인된 리스크

- 핵심 서비스 8/8 active.
- 뉴스 queue는 PENDING 15,373, RETRY 536, PROCESSING 2로 처리 지연 상태다.
- `hermes_doctor.py`는 runtime manifest stale와 execution ledger FAILED_FINAL 100건을 경고한다.
- Antigravity/Codex 봇은 코드가 갱신됐지만 현재 대화 세션 보호 규칙 때문에 재시작하지 않아 새 명령의 Telegram 실응답은 미확인이다.

## 5년 유지성 판정

구조는 기존 SSOT와 실행 주체를 재사용하고, 상태 명령은 읽기 전용으로 유지되어 장기 유지 가능하다. 다만 queue SLA·runtime manifest·execution ledger를 하나의 정상 판정으로 섞지 말고 각각 독립 증거로 유지해야 한다.

## 재발 방지

- 상태 요약 변경마다 출력 회귀 테스트와 queue 단일 조회 검사를 실행한다.
- `FAILED_FINAL`은 종결 이력으로, `FAILED`는 현재 장애로 취급한다.
- 서비스 Active와 기능 정상, queue SLA, runtime manifest를 별도 판정한다.
- 봇 코드 변경 뒤에는 서비스 재시작 전까지 Telegram 실응답을 `미확인`으로 기록한다.

## 후속 누락 교정: 9봇 공통 적용

- 최초 구현이 독립 봇 2개에만 명령 핸들러를 추가한 것은 잘못된 판단이었다.
- 실제 공통 정본은 `hermes-agent/gateway/slash_commands.py`와 `gateway/run.py`였다.
- gateway registry에 `/queue-status`·`/뉴스상태`, `/handoff`·`/인계`, `/incident`·`/장애`를 등록하고 `/status`·`/strategy`를 공통 handler에 연결했다.
- `hermes-gateway.service` 재시작 후 7개 worker가 모두 새 코드로 시작된 것을 확인했다.
- 관련 gateway 테스트 9개 PASS, 7개 profile process 실행 확인.
- 독립 Antigravity/Codex는 AGENTS.md 보호 규칙 때문에 재시작하지 않았으며, 소스 반영은 완료·Telegram 실응답은 미확인이다.
