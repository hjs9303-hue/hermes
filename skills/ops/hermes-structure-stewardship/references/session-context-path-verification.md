# 세션 컨텍스트 경로 검증 패턴

시스템 컨텍스트에 표시된 `Active Hermes profile: supervisor_bot. This session reads and writes /home/fred9303/.hermes/profiles/supervisor_bot/profiles/supervisor_bot/` 같은 경로는 런타임 격리 경로이며, 개별 파일의 canonical path를 직접 보증하지 않는다.

## 검증 순서

1. canonical path 확인
2. `search_files` 또는 `find`로 존재 검증
3. `read_file` 실행

## 동일 이름 파일 분산 문제

같은 이름 파일이 여러 곳에 있으면 "어느 파일인가" 오류가 반복된다.
예: `SESSION_RESUME.md`가 profile 루트와 `governance/` 양쪽에 존재.

권장 해소:
- runtime/session 상태는 `SESSION_RESUME.md`
- 운영 백로그/정책 상태는 `GOVERNANCE_RESUME.md`
처럼 명칭을 분리한다.

## read_file encoding 의심시

`file` 명령이 UTF-8 text 라고 해도 `read_file`이 Binary 라고 뜨면 도구 인코딩 판단 문제일 수 있다. 우회: `terminal`로 `cat`을 사용하거나, `file`, `hexdump -C`로 먼저 확인.
