---
name: backup-restore-drill
description: N100 백업 상태 점검, 부분 복원 테스트(backup_restore_test.py), 월간 복구 드릴(hermes-monthly-restore-drill), Google Drive(rclone jiwoo:) 연결 확인을 수행하는 공용 스킬.
---

# N100 백업·복원 드릴 공용 스킬

## 1. 핵심 스크립트 및 타이머
- **부분 복원 테스트**: `python3 ~/.hermes/scripts/backup_restore_test.py`
  - 대상 목록: `--list` (9종: `hermes-weekly-backup`, `hermes-4tb-backup`, `hermes-dr-backup`, `nvme-nas-backup`, `restic-backup-share`, `important-data-backup`, `pg-dump-personalos`, `nas-mirror-weekly`, `study-nas-backup`)
  - 단건 실행: `--only <유닛명> --json` (원격 `/exec`처럼 50초 제한이 있을 때는 `--only`로 나눠 실행)
  - 결과 기록: `~/.hermes/data/backup_restore_tests.json`
- **월간 자동 드릴**: `hermes-monthly-restore-drill.timer` → `~/.hermes/scripts/hermes-monthly-restore-drill.sh`
  - 매월 1일 02:00 자동 실행, 로그 `~/.hermes/logs/monthly-drill.log`
- **Google Drive 백업 원격지**: `rclone lsd jiwoo: --max-depth 1`

## 2. 참조 문서
- 운영 구조(3계층 백업·경로): `~/.hermes/docs/backup-operational-structure.md`
- 재해 복구 절차(시나리오 A/B): `~/.hermes/governance/knowledge/RESTORE_PROCEDURE.md`

## 3. 점검 기준
- `backup_restore_test.py` 각 유닛 `ok: true` 여부 및 `detail` 확인(부분 복원/목차/해시 등 실제 범위 그대로 보고).
- `systemctl --user show <백업서비스> -p Result,ExecMainStatus,StateChangeTimestamp`로 최근 실행 성공 여부 확인.
