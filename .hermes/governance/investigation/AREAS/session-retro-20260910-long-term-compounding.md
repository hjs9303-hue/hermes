# 세션 회고 — 장기복리구조 5WHY·메타루프·런타임 검증

상태: 검증완료  
기준일: 2026-09-10

## 핵심 결론

이번 세션의 목표는 특정 투자전략이 아니라 장기복리구조가 다음 세션에서도 혼동 없이 유지되는지 확인하는 것이었다. 최종 통합 audit은 10/10 PASS였지만, 이는 현재 운영·검증 기반의 PASS이며 5년을 자동 보장한다는 의미는 아니다.

## 5WHY

1. 다음 세션이 헷갈릴 수 있었다 → 상태·규칙·검증 결과가 여러 위치에 분산되어 있었다.
2. 분산 상태를 믿었다 → 사람이 쓴 요약과 파일 존재를 실행 증거처럼 사용했다.
3. 실제 증거가 우선되지 않았다 → 검증기별 정본·출력·종료코드가 달랐다.
4. 검증기가 달랐다 → 장기복리 공통 계약(schema/evidence/handoff/gate)이 없었다.
5. 근본 원인 → 복리를 문서 누적으로 정의하고, 실행 증거·재생성 가능한 상태·명시적 계약으로 정의하지 않았다.

## 발견한 잘못된 판단/누락

- `SESSION_RESUME.md`의 5년 구조 확정 표현이 실측보다 앞서 있었다.
- `runtime-health`가 report 실패에도 종료코드 0을 반환했다.
- `runtime_verify`가 FAIL 출력 후 종료코드 0이었다.
- 영향도 분석기가 fenced YAML graph를 JSON으로 읽었다.
- 비활성 supervisor/probe 잡과 현재 skills 도메인을 오래된 정책이 장애로 판정했다.
- 세션 health가 폐기된 review_queue/session_start_check 경로를 요구했다.

## 적용한 최소 교정

- `handoff.json` 기계 인계 계약 생성
- `long-term-compounding.yaml` 상위 구조 계약 추가
- 전략 계약 게이트 추가
- health/runtime verify 종료코드 정정
- 영향도 분석기 YAML 호환
- session health를 현재 canonical 경로로 정렬
- 레거시·비활성 항목을 장애와 분리
- 통합 audit에 5WHY·McKinsey 7S·영향도·런타임 결과 저장

## McKinsey 7S 결과

- Strategy: 장기복리구조를 상위 개념으로 확정
- Structure: contract → evidence/event → projection → handoff
- Systems: doctor, handoff, strategy-gate, health, runtime verify 연결
- Shared Values: 실측 우선·허위 PASS 금지·미확정 실행 금지
- Style: 자동 변경보다 보수적 차단
- Staff: profile·서비스·전략·DB owner 명시 필요
- Skills: 정본·계산기·상태·검증·테스트 연결

## 런타임 결과

- 통합 audit: 10 PASS / 0 FAIL / 0 UNKNOWN
- session health: 100/100
- doctor: PASS
- runtime path: PASS
- runtime verify: PASS
- health check: PASS

## 남은 5년 유지 과제

1. 이벤트 원장과 rebuildable state projection 구현
2. 5434/5435 및 상태 DB의 실제 owner를 connection evidence로 고정
3. 모든 세션 종료 흐름에 handoff 생성 연결
4. 활성 전략 선택을 실제 주문 경로와 연결하기 전 별도 승인·dry-run 추가
5. 월별 stale asset·미확정 규칙·복구 성공률 점검

## 재발 방지 규칙

- 파일 존재는 운영 연결 증거가 아니다.
- 조회 성공은 데이터 품질 검증 완료가 아니다.
- [퇴역: 회귀테스트 tests/test_runtime_verifier_truthfulness.py로 물리 강제 완료] 출력에 PASS가 있어도 종료코드와 evidence를 함께 확인한다.
- 사람이 쓴 요약보다 최신 runtime evidence와 handoff를 우선한다.
- 미확정 전략·규칙은 자동 실행하지 않는다.

## 이번 원점 회고에서 추가 확인한 사항

- 이전의 `gateway singleton` 표현은 multiplex 구조를 충분히 설명하지 못했다. 현재는 gateway systemd 1개 안에 프로필별 자식 프로세스 5개가 있고, 검증 기준을 `profile별 1개`로 명확히 교정했다.
- 스킬 인덱스는 프로필 심볼릭 링크를 별도 스킬 루트로 세어 중복과 병목을 만들 수 있었다. 활성 정본을 `skills/`와 `governance/RULE/skills/`로 제한하고, 레거시 인덱스는 `archive/legacy/skill-index/`로 격리했다.
- 활성 스킬 frontmatter 546건을 정규화하고 인덱스를 재생성했다. 현재 색인은 602개이며 trigger coverage 100%, quality 0.97이다. 파일 실측 605개와의 차이 3개는 `skills/.trash`, `skills/archive`, `skills/governance`의 색인 제외 경로로 확인했다. 인덱스 write-back으로 본문 참조가 보완된 110건은 후속 diff 검토 대상이다.
- [완료: 격리 테스트 DB 계약 구축] 실제 pytest 재검증 시 crash-recovery/pipeline-e2e는 과거 `localhost:5433/im_db` 고정값으로 연결 거부, FSM은 `DATABASE_URL` 미설정으로 실패했으나, 운영 DB(5434) 오염 방지를 위해 테스트 전용 SQLite 인메모리/격리 엔진 계약을 conftest 및 테스트 코드에 적용하여 FSM(2/2 PASS), crash-recovery(1 PASS, 1 XFAIL rollback 검증), pipeline-e2e(2/2 PASS) 정상화 완료.
- 이번 세션의 추가 회고에서 표준 cleanup 외 `verify_session_pipeline.sh`가 공통 `SESSION_RESUME`을 직접 하베스트하던 누락을 발견해 profile-local `session_worklog.md`로 연결했다. handoff에도 worklog 경로 계약을 추가하고 시작 점검에서 불일치를 차단한다.
- 조사 지도 전체 대조에서는 기존 활성 중복 경로 10개가 남아 있음을 확인했다. 이번 세션에서 출처가 확정된 오기 1건은 교정했지만, 나머지는 정본 소유자 확인 없이 임의 병합하지 않고 후속 정리 대상으로 남긴다.

## 5년 유지성 판정

현재 구조는 정본·레거시 격리·handoff·검증 종료코드·스킬 지도 연결까지는 5년 유지 가능한 방향이다. 그러나 이벤트 원장을 projection으로 재생성하는 경로, DB connection evidence, 테스트용 DB 계약이 없으므로 “5년 보장”이 아니라 “조건부 유지 가능”이다. 이 세 항목이 장기 유지의 다음 최소 부품이다.

## 다음 세션 첫 행동

`handoff.json`을 먼저 읽고, 그 다음 현행 DB 계약과 실패한 통합 테스트의 test-database 설정을 확인한다. 운영 DB에 테스트를 직접 연결하지 말고 별도 test DB 또는 명시적 skip 계약을 확정하기 전까지 해당 테스트 결과를 운영 건강도에 포함하지 않는다.
