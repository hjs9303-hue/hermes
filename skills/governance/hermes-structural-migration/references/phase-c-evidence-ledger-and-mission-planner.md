# Phase C 구현 노트

## Evidence Ledger v0

파일: `runtime/evidence/evidence_ledger.py`

### 버그: hash 체인 깨짐

원인: `write()`에서 payload에 `hash` 필드를 포함한 상태로 해시 계산 → record마다 hash가 달라짐.

수정: `_hash_payload()`에서 `payload.pop("hash", None)`로 계산 대상에서 제외.

### 검증

- 3개 record 작성 → `verify()` PASS
- record 0 변조 → `verify()` FAIL 정상 감지

## Mission Planner v0

파일: `governance/runtime/mission_planner.py`

### 버그: schema enum 파싱 오류

원인: `mission_schema.yaml`의 `priority: enum(low, medium, high, critical)` 형태를 코드에서 `field_types.priority.enum`으로 기대했으나, yaml.safe_load 결과는 문자열이어서 `.get()` 호출 실패.

수정:
- 스키마 형식을 `{type: enum, values: [...]}` dict 구조로 변경
- 코드에서 `field_types.priority.get("values", [...])` 로 읽도록 수정

### 검증

- create: created
- duplicate: BLOCKED
- propose_intents: proposed, requires_approval=True
- missing mission: ERROR
- Evidence Ledger: mission.created, mission.intents_proposed 기록 확인

## Cron Worker Validator

파일: `governance/runtime/cron_worker_validator.py`

### 상태 분리

- `direct_profile_reference`: FAIL → 운영 중단 필요
- `worker_id_missing`: WARN → 점진적 정리 유도

한 번에 43개를 error로 올리면 운영이 깨지므로, 직접 호출만 BLOCK 레벨로 차단하고 worker_id 누락은 WARN으로 유도하는 전략을 사용한다.
