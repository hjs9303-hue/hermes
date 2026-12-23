# Skill Distribution SSOT Policy

Date: 2026-08-05
Status: Active

## Canonical Source of Truth

SSOT:
  ~/.hermes/skills/

Profile-local:
  ~/.hermes/profiles/<profile>/skills/

Policy:
  profile-local은 runtime mirror이다.
  canonical 수정이 profile-local에 자동 반영되지 않는다.
  모든 품질 검사는 SSOT 기준으로 실행한다.

## Drift Tolerance

허용:
  동일 hash 복사본

금지:
  profile-local에서의 임의 수정
  canonical 미반영 분기

## Future Direction

Phase Skill Distribution Architecture v2:
  global SSOT
      |
    symlink
      |
  profile-local

목표:
  수정 불필요
  drift 0 보장
