# Runtime Artifact Registry Pattern

lock/pid/state/runtime artifact는 "정리 대상"이 아니라 "생성 → 사용 → 종료 → 정리 생명주기"를 가진 운영 자산이다. 새 cleanup 스크립트를 만들기 전에 기존 부품의 소유권을 정리한다.

## Registry SSOT

`/home/fred9303/.hermes/runtime/registry/runtime_artifact_registry.json`

필수 항목:
- `artifacts.<name>.owner`: 생성 주체
- `artifacts.<name>.type`: lock/pid/state/backup/scratch
- `artifacts.<name>.ttl`: 수명
- `artifacts.<name>.cleanup_policy`: owner_check/delete_candidate
- `policies.<type>.cleanup_before_start`: systemd 시작 전 정리 여부
- `lifecycle.*`: 생성/운영/정리/evidence 책임자

## Script Connection

기존 스크립트에 최소 변경으로 registry 참조를 추가한다.

- `cleanup_ttl_enforcer.py`: `--registry` 옵션 추가, YAML policy fallback 유지
- `state_db_retention.py`: `HERMES_ARTIFACT_REGISTRY` 환경변수로 registry 경로 읽어 TTL override
- `archive_ttl_enforcer.py`: archive 전용으로 제한, registry 참조 없음

## Cron Integration

모든 프로필에 동일 cron job을 등록한다:
- name: `cleanup-ttl-lifecycle-daily`
- schedule: `0 3 * * *`
- script: `/home/fred9303/.hermes/scripts/cleanup_ttl_enforcer.py --registry runtime/registry/runtime_artifact_registry.json --report <profile>/runtime/verification/cleanup_ttl_report.json --dry-run`

## Verification

- cleanup dry-run: scanned > 0, candidates 0이 정상
- `session_start_verify.py`: broken_symlinks_non_quarantine PASS
- 새 cron job 직후 phantom_cron FAIL 가능 → 재실행으로 PASS 확인
