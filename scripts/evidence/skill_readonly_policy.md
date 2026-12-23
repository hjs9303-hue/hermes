# Skill Registry Read-Only Policy

Date: 2026-08-05
Status: Active

## Canonical Region

읽기 전용:
  ~/.hermes/skills/

허용:
  검증 도구 읽기
  검색 도구 읽기
  snapshot 읽기

금지:
  직접 편집
  직접 삭제
  직접 이동/rename

## Profile-Local Region

보호:
  ~/.hermes/profiles/<profile>/skills/

허용:
  profile별 운영 mirrored copy 유지

금지:
  profile 간 직접 복사/이동
  cross_profile write

## Enforcement

모든 변경은 다음 경로를 통과해야 함:
  scripts/
    ├ snapshot_then_patch.py
    ├ skill_change_lock.py
    └ change_impact.py

Emergency:
  EMERGENCY_FIX=true로 기록
  24시간 내 사후 검증
