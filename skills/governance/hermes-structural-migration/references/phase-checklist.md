# Phase 완료 체크리스트

## Phase A: 자원·권한 통제

- [ ] `runtime/registry/resource_registry.yaml`에 공유 자원 owner 선언
- [ ] `runtime/registry/telegram_owner.yaml`에 Telegram 소유자 지정
- [ ] `governance/runtime/capability_manager.py` 생성 및 테스트
- [ ] `scripts/telegram_router.py`를 Resource Manager로 분리
- [ ] Execution Kernel이 capability check를 필수로 수행
- [ ] capability 없는 요청이 BLOCK 되는지 확인
- [ ] Enforcement Registry에 OWNERSHIP-001, CAPABILITY-001 등록

## Phase B-1: Intent 스키마

- [ ] `runtime/schemas/intent_schema.yaml` 생성
- [ ] Execution Kernel이 7개 required 필드를 검증
- [ ] missing/invalid Intent가 BLOCK 되는지 확인
- [ ] Evidence + Event가 BLOCK 경로에서도 기록되는지 확인

## Phase B-2: Event Store

- [ ] `runtime/events/event_store.py` 생성
- [ ] `runtime/schemas/event_schema.yaml` 생성
- [ ] Execution Kernel이 execution.completed / execution.blocked 이벤트를 기록
- [ ] Event 파일이 append-only인지 확인

## Phase B-3: Worker 재정의

- [ ] `runtime/registry/worker_registry.yaml` 생성
- [ ] Capability Manager가 Worker Registry를 우선 적용
- [ ] deny 우선, 미등록 Worker ESCALATE 확인
- [ ] 14개 capability 시나리오 테스트 PASS

## B-3.5: Migration Lock

- [ ] `runtime/registry/migration_lock.yaml` 생성
- [ ] Enforcement Registry에 MIGRATION-001~005 등록
- [ ] Telegram token이 canonical 경로 한 곳만 사용
- [ ] supervisor_bot `.env` token 제거
- [ ] profile 직접 실행 경로 0개 확인

## Cron Worker 전환

- [ ] `HERMES_PROFILE=` 직접 참조 0개
- [ ] `profiles/.../scripts/...` 경로 0개
- [ ] `worker_id` 미등록 Cron 0개
- [ ] `cron_worker_validator.py`가 PASS
- [ ] Cron → Intent → Execution Kernel → Worker → Event → Evidence 흐름 확인
