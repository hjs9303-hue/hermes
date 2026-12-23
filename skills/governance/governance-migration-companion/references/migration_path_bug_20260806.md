# Governance Migration Path Bug — 5WHY + 7S + 메타루프
Date: 2026-08-06

## 현상
companion script execute가 거버넌스 정책 파일 18건을 잘못된 위치로 이동함.
- 12건: 루트 `정책/`로 이동
- 6건: `criteria/`, `investment/` 하위 경로가 깨져 파일 유실

## 5WHY
1. 왜 파일이 루트 정책/로 이동되었나? execute 함수가 목적지 경로를 `HERMES_HOME / item["to"]`로 계산했기 때문.
2. 왜 HERMES_HOME을 기준으로 경로를 계산했나? dry-run도 동일 기준으로 경로를 생성했고, 일관성을 유지하려고 했음.
3. 왜 dry-run도 HERMES_HOME 기준이었나? 초기 설계 시 모든 경로를 HERMES_HOME 기준으로 단순화하려는 설계 오류가 있었음.
4. 왜 설계 시 경로 기준을 잘못 잡았나? HERMES_HOME 자동 탐지 로직을 넣으면서 경로 계산이 복잡해지는 것을 피하려고 모든 경로를 HERMES_HOME 기준으로 통일했음.
5. 왜 설계 오류가 검증되지 못했나? dry-run 출력에 경로 유효성 검증 단계가 없었음. 테스트 시나리오에 거버넌스 내부 이동만 있고 루트 정책/로의 이동은 없었음.

## 근본 원인
- 경로 계산 기준을 HERMES_HOME으로 단순화하면서 거버넌스 하위 경로 반영 누락
- dry-run 출력에 대한 사전 경로 유효성 검증 부재

## 재발 방지 대책
1. companion script execute에서 목적지 경로는 GOVERNANCE 하위로 제한 검증
2. dry-run 출력에 허용된 destination prefix 목록 추가
3. verify 단계에 moved files integrity check 추가

## 7S + 메타루프
- companion script가 자기 자신의 dry-run 결과를 검증 없이 실행에 사용하는 구조적 결함
- execute 전 destination prefix whitelist 검증 게이트 추가로 해결
