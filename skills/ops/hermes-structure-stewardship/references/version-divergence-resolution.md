# Version Divergence Resolution

Governance 파일이 profile-local과 global canonical 간에 표현/경로만 다른 상태를 해소하는 실행 기록이다.

## 감지 기준

- diff 출력에서 정책/구조 변경 라인이 0
- 변경이 경로 문자열, 파일명, 링크 표현만 포함
- 예: `governance/` → `거버넌스/`, `runtime.md` → `런타임.md`

## 금지

- profile-local을 먼저 심링크로 전환하지 않는다.
- global canonical을 덮어쓰기 전 백업하지 않고 진행하지 않는다.
- 내용 변경이 있는 ownership_conflict를 version_divergence로 분류하지 않는다.

## 절차

1. `governance/evidence/ownership_diff/`에 diff 생성
2. `CANONICAL_PROMOTION-YYYYMMDD.yaml` 생성
3. global canonical 백업
4. profile-local 내용으로 global canonical 업데이트
5. hash 동일 확인
6. profile-local 심링크 전환
7. `session_start_verify.py` PASS 확인

## evidence 위치

- diff: `governance/evidence/ownership_diff/<FILE>.diff`
- 승격 기록: `governance/evidence/ownership_diff/CANONICAL_PROMOTION-YYYYMMDD.yaml`
- 백업: `governance/evidence/ownership_diff/backup_<timestamp>/`
