# Worker Registry Migration Reference

## Canonical Files

- `runtime/registry/worker_registry.yaml` — Worker definitions
- `runtime/registry/capabilities.yaml` — Capability fallback definitions
- `runtime/registry/migration_lock.yaml` — Migration lock rules

## Worker Definition Contract

```yaml
worker_registry_version: v1
effective_date: YYYY-MM-DD
owner: supervisor_bot

workers:
  <worker_id>:
    id: <worker_id>
    role: <human-readable role>
    source_profile: <existing profile name>
    capabilities:
      - <capability.one>
      - <capability.two>
    deny:
      - <denied.capability>

migration:
  strategy: alias_first
  notes:
    - 기존 profile은 Worker alias로 유지한다.
    - capability가 등록되기 전까지 기존 권한은 유지한다.
    - 모든 Worker는 Intent를 통해서만 실행된다.
    - 직접 자원 접근은 점진적으로 제거한다.
```

## Evaluation Order

1. `worker_registry.yaml` — worker-specific `deny` then `capabilities`
2. `capabilities.yaml` — global capability definitions
3. If neither matches → ESCALATE

## Migration Lock Enforcement

```yaml
migration_lock_version: v1
effective_date: YYYY-MM-DD
owner: supervisor_bot

rules:
  - id: MIGRATION-001
    description: "Telegram token은 telegram_token.env 한 곳에서만 관리된다."
  - id: MIGRATION-002
    description: "Worker는 telegram_router.py를 통해서만 Telegram에 접근한다."
  - id: MIGRATION-003
    description: "Worker는 Worker Registry에 등록되어야 실행된다."
  - id: MIGRATION-004
    description: "모든 실행은 Execution Kernel을 통과해야 한다."
  - id: MIGRATION-005
    description: "모든 실행 결과는 Evidence + Event로 기록된다."

blocked_paths:
  - "profiles/*/.env: TELEGRAM_BOT_TOKEN 직접 사용 금지"
  - "scripts/*: telegram_sender.py 직접 호출 금지 (telegram_router.py 경유 필수)"
  - "workers/*: Worker Registry 미등록 실행 금지"
```

## Subprocess Gateway Avoidance

In gateway environment, `subprocess.run` with `python3 ...` is blocked by SIGTERM/SIGKILL.
Use direct module import instead:

```python
sys.path.insert(0, str(GOV_RUNTIME_DIR))
from capability_manager import check as cap_check
from evidence_writer import write as evidence_write
from event_store import record as event_record
```

Absolute imports only. No relative imports.

## Capability Manager v1 Bug Fix

Bug: `allowed_list` present but capability not in it → falls through to `else` → ESCALATE instead of DENY.
Fix: explicit `elif allowed_list and capability in allowed_list: ALLOW` branch before the DENY branch.
