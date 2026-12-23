# Cron Migration Registry 템플릿

`runtime/registry/cron_migration.yaml`로 43개 Cron 전환 상태를 관리한다.

```yaml
cron_migration_version: v1
updated_at: "2026-08-06T00:00:00Z"

jobs:
  <job_id_or_name>:
    current_profile: <profile_name | none>
    target_worker: <worker_id | none>
    status: pending | in_progress | completed | blocked
    notes: <변경 이유, 이슈>
```

상태:
- `pending`: 전환 대상
- `in_progress`: 전환 중
- `completed`: worker_id 적용 완료, profile 참조 제거
- `blocked`: 전환 불가, 이슈 있음

사용법:
1. jobs.json의 각 job에 대해 항목 생성
2. `cron_worker_validator.py` 결과와 함께 업데이트
3. 직접 profile 참조가 0개이고 worker_id가 43개면 완료
