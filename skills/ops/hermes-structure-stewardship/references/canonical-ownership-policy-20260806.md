# Canonical Path Ownership Policy — 2026-08-06 Evidence

## Trigger
- canonical 파일을 복원한 직후 반복 삭제되는 경우
- inventory → archive 이동 중 canonical 경로 파일이 사라지는 경우
- 구조 정리 전 소유권·자동 정리기 확인을 생략한 경우

## Canonical Path Ownership Policy

Canonical 파일은 소유자와 보호 상태가 명시되어야 한다. 정책은 5가지 규칙으로 구성된다:
1. canonical 파일은 owner가 지정되고, archive 이동은 Change Gate를 통과해야 한다.
2. 자동 cleanup은 canonical 대상에서 제외한다. cleanup 정책 파일에 `protect_paths` 목록을 두고 검증한다.
3. deprecated 이동기는 이동 전 보호 목록을 확인한다.
4. 파일 이동 발생 시 `거버넌스/증거/changes/`에 evidence를 생성한다.
5. canonical 복원 직후 `.canonical_recovery_lock` 마커를 두고, 주기적 검증으로 삭제 여부를 감시한다.

## 다중 경로 스크립트 정리 패턴

구조 드리프트 정리는 다음 순서로 진행한다:
1. inventory: cron 참조, import 참조, 마지막 실행 시간, owner, evidence 생성 위치를 수집한다.
2. canonical 지정: 현재 cron이 사용하는 것, evidence 생성 가능 여부, 테스트 존재 여부, registry 등록 여부를 기준으로 1개를 선택한다.
3. canonical lock: `.canonical_recovery_lock`을 생성하고 3~5초 관찰로 안정성을 검증한다.
4. 중복 archive: profile-local 중복만 `archive/deprecated_scripts_YYYYMMDD/structure_drift_canonical/`으로 이동한다. archive/backups/runtime/snapshots/nas_learnings/archive/shared/archive/systemd/archive/state/archive는 정리 대상에서 제외한다.
5. evidence 기록: canonical hash, 중복 파일 수, cron 참조 단일화 상태를 기록한다.
6. runtime verify: `stat` polling 또는 해시 비교로 canonical이 유지되는지 검증한다.

## Broken cron 잡 정리 패턴

`script=None`이거나 실행 불가한 cron 잡은 다음 기준으로 처리한다:
- 의도가 명확하면 `paused_reason`을 기록하고 일시중지한다.
- 의도가 불명확하면 제거한다.
- 제거 전 jobs.json 백업과 evidence 기록을 남긴다.

## 2026-08-06 Structure Drift Evidence

### Inventory 결과
- canonical scanner: `/home/fred9303/.hermes/scripts/structure_drift_detector.py` (5033 bytes)
- canonical reporter: `/home/fred9303/.hermes/scripts/structure-drift-prevention.sh` (1812 bytes)
- profile-local 중복: 14개, 모두 canonical과 바이트 단위 일치
- cron 참조: `structure-drift-detect-v2` → `scripts/structure_drift_detector.py`, `structure-drift-detect` → `structure-drift-prevention.sh`

### 정리 결과
- 14개 profile-local 중복 모두 `archive/deprecated_scripts_20260806/structure_drift_canonical/`로 이동
- `.canonical_recovery_lock` 생성
- broken cron `state-db-retention-daily` (`script=None`) 1개 제거

### 자동 삭제 주체 조사 결과
- 실행 중인 Hermes 워커/gate_watch/cron/timer 중 구조 드리프트 파일을 직접 삭제하는 프로세스 없음
- `cleanup_ttl_enforcer.py`: `governance/verification/quarantine/cleanup_ttl`만 대상
- `prevent_drift.py`: archive/backup 경로만 제외하고 drift 감지, 직접 삭제 아님
- `gate_watch.py`: 요청 게이트 큐 파일 이동만, 구조 드리프트 파일과 무관
- `drift-watch.timer`: inactive dead 상태

### 교훈
- canonical 복원 직후 10초 이상 관찰로 안정성 검증 필수
- inventory 시 archive/backups/runtime/snapshots/nas_learnings/archive/shared/archive/systemd/archive/state/archive 디렉터리는 제외
- 구조 정리 순서: inventory → canonical lock → archive → evidence 기록
- broken cron 잡은 즉시 제거하거나 의도 기록
