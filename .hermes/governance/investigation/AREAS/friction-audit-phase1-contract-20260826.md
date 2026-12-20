유형: area
상태: 확정
검증상태: 미검증
마지막검증일: 2026-08-30
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:

# Hermes 표준 진입점 실행 계약서
> Phase 1 산출물. 기존 정본은 수정하지 않고, 호출 계약만 확정한다.

## 1. 확정 원칙

- 정본 구현은 기존 경로에 둔다.
- `scripts/bin/`은 표준 진입점만 제공한다.
- 레거시 제거는 참조 0 확인 후 1개월 관찰 기간을 거친다.
- 실행 계약은 호출자·입력·환경·출력·종료코드·부작용 6가지로 정의한다.

## 2. 표준 진입점

| 진입점 | 위임 정본 | 책임 |
|--------|----------|------|
| `scripts/bin/verify` | `scripts/runtime_verify.py` | 런타임 검증 |
| `scripts/bin/session` | `scripts/evolution_loop.py` | 세션 종료 오케스트레이션 |
| `scripts/bin/cleanup` | `scripts/session_cleanup_protocol.sh` | 세션 정리·하베스트·검증 |
| `scripts/bin/backup` | `scripts/backup_integrity.py` / `scripts/backup_ttl_enforcer.py` | 백업 운영 |
| `scripts/bin/runtime-health` | `scripts/health_check.sh` | 런타임 건강검사 |

## 3. 기존 진입점 실행 계약

### 3.1 `scripts/runtime_verify.py`

| 항목 | 내용 |
|------|------|
| 호출자 | `resources/cron/jobs.json`, `evolution_loop.py`, `run_runtime_verify.py`, `registry.yaml` |
| 인자 | 정책·모듈 기반, 외부 인자 없음 |
| 환경변수 | `HERMES_HOME`, `HERMES_PROFILE` |
| 종료코드 | `0=PASS`, `1=FAIL` |
| 출력 | stdout/stderr + `runtime/registry/` 결과 |
| 부작용 | 검증 결과 기록 |

### 3.2 `scripts/evolution_loop.py`

| 항목 | 내용 |
|------|------|
| 호출자 | `session_cleanup_protocol.sh`, `runner_cycle.py` |
| 인자 | `run`, `--mode session-end`, `--dry-run` |
| 환경변수 | `HERMES_HOME`, `HERMES_PROFILE` |
| 종료코드 | `0=성공`, `1=실패` |
| 출력 | `runtime/evolution_runs/<RUN_ID>/` JSON 산출물 |
| 부작용 | 스냅샷, 하베스트, 지식 파이프라인, 검증, 리포트 생성 |

### 3.3 `scripts/session_cleanup_protocol.sh`

| 항목 | 내용 |
|------|------|
| 호출자 | 세션 종료 훅, 수동 실행 |
| 인자 | 선택적 `SESSION_ID`, `SESSION_SUMMARY` |
| 환경변수 | `HERMES_HOME`, `HERMES_PROFILE`, `HERMES_VERIFY_AUTO_REPAIR` |
| 종료코드 | `0=정상`, `1=실패` |
| 출력 | append-only `SESSION_RESUME.md`, snapshot, archive, harvest findings |
| 부작용 | 파일 쓰기, 프로세스 정리 (`pkill pyright` 등) |

### 3.4 `scripts/session_harvest.py`

| 항목 | 내용 |
|------|------|
| 호출자 | `evolution_loop.py`, `session_cleanup_protocol.sh`, `session_harvest_protocol.sh` |
| 인자 | `session_file out_file ts events_dir promotion_queue` |
| 환경변수 | `HERMES_HOME`, `AUTO_PROMOTION_ENABLED` |
| 종료코드 | `0=성공`, `1=실패` |
| 출력 | `harvest_findings.json`, 조사지도 등록, 이벤트 JSONL |
| 부작용 | 파일 쓰기, 조사지도 자동 등록 |

### 3.5 `scripts/backup_integrity.py`

| 항목 | 내용 |
|------|------|
| 호출자 | 크론, 수동 |
| 인자 | `check`, `full-restore <tmpdir> [backup]` |
| 환경변수 | `HERMES_HOME` |
| 종료코드 | `0=PASS`, `1=FAIL` |
| 출력 | stdout 해시 결과 |
| 부작용 | `full-restore` 시 임시 디렉터리에 복원 테스트 |

### 3.6 `scripts/backup_ttl_enforcer.py`

| 항목 | 내용 |
|------|------|
| 호출자 | 크론 (`cleanup_ttl_enforcer.py` 아님), 수동 |
| 인자 | 없음 |
| 환경변수 | `HERMES_HOME` |
| 종료코드 | `0=정상` |
| 출력 | `logs/backup_ttl_enforcer.log` |
| 부작용 | 7일 초과 백업 정리 |

### 3.7 `scripts/cleanup_ttl_enforcer.py`

| 항목 | 내용 |
|------|------|
| 호출자 | 크론 (`resources/cron/jobs.json`), 수동 |
| 인자 | `--policy <yaml> --dry-run --report <jsonl>` |
| 환경변수 | `HERMES_HOME` |
| 종료코드 | `0=정상` |
| 출력 | stdout 요약 + JSONL 리포트 |
| 부작용 | 정책 기반 리소스 정리 |

### 3.8 `scripts/health_check.sh`

| 항목 | 내용 |
|------|------|
| 호출자 | 모니터링, 수동 |
| 인자 | 없음 |
| 환경변수 | `HERMES_HOME` |
| 종료코드 | `0=정상` |
| 출력 | `state/health_report.json` |
| 부작용 | 파일 쓰기 |

## 4. 레거시 제거 정책

1. 코드 참조 0 확인
2. 스킬 참조 0 확인
3. 크론 참조 0 확인
4. 후크 참조 0 확인
5. 서비스 참조 0 확인
6. 문서 참조 0 확인
7. 실행 로그 1개월 미확인
8. 제거 판정

## 5. 다음 단계

1. `scripts/bin/` 표준 진입점 생성
2. 크론 → `bin/` 전환
3. 후크 → `bin/` 전환
4. E2E 검증
5. `scripts/core/` 생성 검토
