# Version Divergence Resolution

governance 파일이 profile-local과 global canonical으로 분기된 상태에서, diff 분석 결과 내용 변경이 아니라 경로/표현만 다른 경우의 해소 표준.

## Classification

- ownership_conflict: 내용 자체가 다름. diff에 정책/구조 변경이 있으면 즉시 이동 금지.
- version_divergence: 내용은 같고 표현/경로만 다름. 예: `governance/` → `거버넌스/` 한글화, 링크 파일명 변경.

## Workflow

1. `governance/evidence/ownership_diff/<file>.diff` 생성
2. `diff_type`과 `diff_conclusion` 판정
3. version_divergence 판정 시 `governance/evidence/ownership_diff/CANONICAL_PROMOTION-YYYYMMDD.yaml` 생성
4. global canonical 백업: `backup_<timestamp>/`
5. profile-local 최신본으로 global canonical 업데이트
6. hash 검증: profile-local == global canonical
7. profile-local 심링크 전환
8. `session_start_verify.py` PASS 확인

## Important

절대 profile-local을 먼저 심링크로 바꾸지 말고, canonical 최신화 후 전환한다.

## Pitfall

depth별 심링크 경로 계산 오류. profile-local `governance/` 아래 파일의 canonical 심링크는:
- `EXISTING_ASSET_MAP.md`: `../../governance/RULE/`
- `ROLE_MAP.md`: `../../../governance/`
- `constitution.md`, `GOVERNANCE_MAP.md`, `OBSERVATION_BACKLOG.md`: `../../../governance/`

`../governance/`는 자기 자신을 가리켜 broken 심링크가 된다.
