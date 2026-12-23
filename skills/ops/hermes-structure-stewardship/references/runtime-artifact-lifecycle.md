# Runtime Artifact Lifecycle

lock/pid/state/backup artifact의 생성→사용→종료→정리 책임을 단일 registry로 관리하는 패턴이다.

## SSOT

`런타임/레지스트리/runtime_artifact_registry.json`

필수 항목:
- `artifacts.<name>.type`: lock/pid/state/backup/scratch
- `artifacts.<name>.owner`: 생성/정리 책임 주체
- `artifacts.<name>.ttl`: 보존 기간
- `artifacts.<name>.cleanup_policy`: owner_check / delete_candidate
- `policies.<type>.cleanup_before_start`: systemd 시작 전 정리 여부
- `policies.<type>.orphan_threshold`: orphan 판정 기준
- `lifecycle.*`: 생성/심박/정리/증거/preflight 담당

## 연결 표준

- `cleanup_ttl_enforcer.py`: `--registry <registry_path>` 지원
- `state_db_retention.py`: `HERMES_ARTIFACT_REGISTRY` 환경변수로 registry 참조
- `archive_ttl_enforcer.py`: archive 전용, registry 참조 optional
- `quarantine_delete_watch.py`: quarantine 전용

## 검증

- 삭제 전 owner 확인
- process_alive 검증이 필요한 artifact는 running process만 허용
- 삭제 후 evidence 기록 필수
- systemd restart 전 preflight 검증 항목에 포함

## 금지

- 새 cleanup 스크립트 추가로 문제를 해결하지 않는다.
- registry 없이 artifact 삭제 정책을 운영하지 않는다.
- 운영 artifact를 설명문만 보고 삭제하지 않는다.
