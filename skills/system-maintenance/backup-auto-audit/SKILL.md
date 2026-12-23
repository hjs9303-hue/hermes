> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: backup-auto-audit
description: 백업체계 자동 점검 스킬. weekly 풀백업 disabled, Redis dump.rdb 미포함, NAS 경로 동일 IP(offsite
  아님), 휴지통 잔해를 자동 탐지하고 P0 복원 필요 여부를 보고한다.
index_description: Use when auditing backup health for disabled weekly jobs, missing
  Redis dumps, or fake offsite NAS paths.
trigger:
- backup audit
- 백업 점검
- 백업 체크
- weekly 백업
category: system-maintenance
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- llm-provider-runtime-verification
- skill-library-maintenance
- systemd-operational-verification
- skill-library-stewardship
---

# 백업체계 자동 점검 스킬

## 사용 시점
weekly 풀백업이 disabled된 상태에서 복구가 필요한 경우, 백업 체계 전수조사, 또는 백업 정책 점검을 사용자가 요청한 경우 사용한다.

## 점검 항목

### 1. weekly 풀백업 상태
- cron/systemd에서 weekly 백업 잡이 실제로 등록되어 있고 enabled인지 확인한다.
- disabled 감지 시 P0 복원 필요로 표시한다.

### 2. 운영 자원 경로 단일화
- quarantine 디렉터리에 오래된 백업 스크립트가 남아 있으면 active 경로와 혼동되므로 정리한다.
- active 경로는 `scripts/`로 통일한다. `runtime/quarantine/*.sh`는 오래된 잔재일 가능성이 높다.

### 3. Offsite 여부
- 두 NAS 경로가 동일 서버 IP를 가리키면 물리적 offsite가 아니다.
- 실제 마운트·연결 경로를 확인하고 서버 IP를 비교한다.
- offsite가 동일 NAS이면 3-2-1 규칙의 offsite 요구를 충족하지 않는다. 정책에 명시적으로 기록한다.

### 4. 복구 검증 스크립트 경로
- 정책 문서가 존재하지 않는 검증 스크립트를 참조하면 문서-운영 드리프트다.
- 실제 운영 경로: `scripts/verify_restore_drills.py`, `scripts/snapshot_integrity.py`
- journalctl 우선, 파일 로그는 rotated logs까지 확인한다.

### 5. 스냅샷 보존 규칙
- `scripts/snapshot_retention.py`의 대상 경로가 실제 스냅샷 분포와 일치하는지 확인한다.
- 빈 디렉터리를 대상으로 보존 규칙을 적용하면 무의미한 정리로 이어진다.
- 실제 분포: `runtime/runtime/*/evolution_snapshot_*.json`, `runtime/jiwoo_*bot/*`, `runtime/quarantine/*`

### 6. Learning 백업 자동화
- `learning/backup.py`의 `run_daily_backup()` 함수가 존재해도 호출 경로가 없으면 자동화되지 않는다.
- systemd timer가 없으면 `scripts/run_learning_backup.py` wrapper를 생성해 타이머를 등록한다.
- manifest 존재 여부로 백업 기록 여부를 확인한다.

### 7. Git remote 정책
- 운영 코드 저장소(`.hermes`, `governance`)의 remote 존재 여부를 확인한다.
- remote가 없으면 local-only 정책인지, 누락인지 사용자 정책에 따라 다르다.
- `GIT_POLICY.md` 또는 유사 파일로 정책이 명시되어 있으면 따르고, 없으면 사용자에게 확인한다.

## 보고 형식
- 정상: 항목별 정상 상태를 간결하게 보고
- 문제: P0/P1/P2로 구분하여 보고, 사용자가 판단에 필요한 사실·근거·의미를 전달

## 주의사항
- 파일 존재 여부만으로 운영 상태를 판단하지 않는다. 실제 실행 경로, import 경로, 마운트 상태를 확인한다.
- "그 위치에 없다"는 사실만으로 "사용되지 않는다"고 결론하지 않는다.
- quarantine 디렉터리에 오래된 백업 스크립트가 남아 있으면 active 경로와 혼동되므로 정리한다.
- offsite가 동일 NAS 서버이면 3-2-1 규칙의 offsite 요구를 충족하지 않는다. 정책에 명시적으로 기록한다.
## 참고
- 연관 스킬 로드: `skill_view(name='llm-provider-runtime-verification')`
