# 2026-08-06 profile-local symlink unification

## 변경 배경
여러 profile-local governance 파일이 실체 파일로 중복 존재해 canonical 과 drift 가 발생하고 있었다.
이 세션에서 SSOT, TRIGGER_MAP, ALERT_SUPPRESSION, CANARY, quarantine 을 심링크로 일원화했다.

## 대상 경로

### 정본 경로
- `SOUL.md` → `/home/fred9303/.hermes/governance/SOUL_COMMON.md`
- `LANGUAGE_RULES.md` → `/home/fred9303/.hermes/governance/RULE/HERMES_LANGUAGE_RULES.md`
- `MEMORY.md` → `/home/fred9303/.hermes/MEMORY.md`
- `SESSION_RESUME.md` → `/home/fred9303/.hermes/governance/SESSION_RESUME.md`
- `governance/SSOT_REGISTRY.yaml` → `/home/fred9303/.hermes/runtime/registry/SSOT_REGISTRY.yaml`
- `governance/TRIGGER_MAP.yaml` → `/home/fred9303/.hermes/profiles/shared/governance/TRIGGER_MAP.yaml`
- `governance/ALERT_SUPPRESSION_POLICY.yaml` → `/home/fred9303/.hermes/governance/ALERT_SUPPRESSION_POLICY.yaml`
- `governance/CANARY_POLICY.yaml` → `/home/fred9303/.hermes/governance/CANARY_POLICY.yaml`
- `governance/quarantine` → `/home/fred9303/.hermes/governance/quarantine`

## 실행 결과
- 6개 봇 + shared/runtime/governance 프로파일 심링크 정상화.
- 백업 위치: `/home/fred9303/.hermes/archive/.pre_symlink_backup_20260806/`
- active 코드 영향: `scripts/session_end_verify.py`, `scripts/security_gate.py` 는 심링크 resolve 로 정상 동작하므로 추가 수정 불필요.

## 발견 이슈
- `/home/fred9303/.hermes/governance/quarantine` 이 자기 자신을 가리키는 심링크로 깨져 있어 실제 디렉터리로 복구했다.
- `profiles/shared/governance/RULE/` 은 canonical 과 내용이 다른 실체 디렉터리였다. quarantine 로 이동 후 canonical 사용으로 정리.
- `profiles/jiwoo_hermes_bot/governance/quarantine` 는 기존에 staging 디렉터리 내용을 옮기지 않아 rmdir 가 실패했으나, staging → 복원 → 심링크 순서로 해결했다.

## 재발 방지
- `hermes-structure-stewardship` 스킬에 디렉터리 심링크 전환 패턴, canonical quarantine 자기참조 금지, SSOT/TRIGGER canonical 경로를 추가했다.
- 향후 new_bot_setup.py 는 canonical 경로를 기준으로 심링크를 생성해야 한다.
