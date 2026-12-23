# Execution Kernel Phase 5.5 Pattern

Phase 5.5에서 실제 생성하고 검증한 운영 커널 패턴. Phase 5.5-A/B/C 결과를 압축한 실행 참고서다.

## 생성된 부품

- `governance/runtime/execution_kernel.py` — 단일 진입점
- `runtime/evidence/evidence_writer.py` — 단일 evidence 저장
- `governance/runtime/verification_router.py` — 기존 검증기 래핑
- `governance/runtime/enforcement_registry.json` v2 — 실행 계약 registry
- `governance/runtime/kernel_observer.py` — 읽기 전용 관찰

## 실행 계약 스키마 v1

모든 운영 요청은 동일 형식이다.

```json
{
  "operation_id": "CHANGE-YYYYMMDD-NNN",
  "operation_type": "modify_file|create_file|run_command",
  "target": {"path": "...", "type": "..."},
  "rule": "RULE-001",
  "executor": {"command": "...", "cwd": "..."},
  "verification": {"required": true, "verify_command": "..."},
  "evidence": {"required": true, "category": "changes"}
}
```

파일 변경인지 크론 변경인지 구분하지 않고 동일 계약으로 처리한다.

## 커널 흐름

```
request
  -> preflight
  -> registry_lookup
  -> registry_contract
  -> path_contract
  -> lock_check
  -> verification_router
  -> execution
  -> evidence_writer
```

차단 시 상태: `BLOCKED`. 성공 시: `PASSED`. 모든 단계는 `execution_kernel_log.jsonl`에 기록된다.

## 핵심 규칙

### RULE-KERNEL-01 단일 진입점
모든 운영 변경은 `execution_kernel.py`를 거쳐야 한다. 직접 스크립트 실행은 허용하지 않는다.

### RULE-KERNEL-02 Registry contract
registry에 `entrypoint`, `verification.command`, `evidence_path`가 없으면 등록 불가.

커널은 다음 상태로 차단한다:
- `RULE_NOT_FOUND`
- `ENTRYPOINT_CONTRACT_MISSING`
- `VERIFY_CONTRACT_MISSING`
- `PATH_CONTRACT_FAILED`
- `LOCK_HELD`
- `VERIFICATION_FAILED`
- `EVIDENCE_WRITE_FAILED`

### RULE-KERNEL-03 Path contract
허용 기준은 registry의 `allowed_target_roots` 또는 기본 `HERMES_HOME`이다. `/tmp` 등 비표준 경로는 차단한다.

### RULE-KERNEL-04 Evidence 단일 경로
evidence는 `runtime/evidence/<category>/`에만 저장한다. 다른 경로 저장은 허용하지 않는다.

### RULE-KERNEL-05 기존 부품 비파괴 통합
기존 gate/validator/observer는 삭제하지 않고 커널 내 adapter로 편입한다. deprecated는 7일 관찰 후 이동한다.

## 검증기 래핑 규칙

`verification_router.py`는 기존 검증기를 그대로 호출한다. 삭제하지 않는다.

- `.py` 파일은 `python3 <path>`로 실행
- 존재하지 않거나 실행 불가하면 검증 실패로 기록
- registry의 `verify_command`가 우선, rule에 없으면 요청의 `verification.verify_command` 사용

## Evidence Writer 규칙

`evidence_writer.py`만 evidence를 쓴다. 직접 `open()` 쓰기는 금지한다.

- category: `changes`, `incidents`, `verification`, `prevention`, `health`, `lifecycle`
- 파일명: `<event_id>-<timestamp>.json` 또는 `.jsonl`
- 디렉터리는 자동 생성

## 관찰 규칙

`kernel_observer.py`는 읽기 전용이다. 다음을 집계한다:
- status 분포
- block reason 분포
- evidence_missing count
- bypass candidates

Registry entrypoint로 등록되지 않은 운영 스크립트를 bypass 후보로 분류한다.

## Phase 5.5-C KPI

1. evidence_missing = 0
2. kernel bypass candidates 감소 추이
3. 기존 검증기와 Kernel routed 결과 일치율
4. registry coverage 증가

## 트러블슈팅

### subprocess.run stderr 오류
`stderr=subprocess` 대신 `stderr=subprocess.PIPE, text=True, encoding="utf-8"`을 사용한다.

### evidence import 경로
`runtime/evidence/`는 패키지로 import해야 한다. `sys.path`에 `RUNTIME_DIR`을 추가하고 `from evidence.evidence_writer import write`로 import한다.

### Registry entrypoint 불일치
registry의 `entrypoint`는 `execution_kernel.py`로 고정한다. 다른 값이면 `ENTRYPOINT_MISMATCH`로 차단한다.

## 금지 사항

Phase 5.5-C 관찰 기간 동안 다음을 금지한다:
- Execution Kernel 기능 추가
- 기존 gate 삭제
- Registry 대규모 변경
- cron migration
- gateway 통합
