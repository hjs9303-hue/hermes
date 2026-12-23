# Runtime Contract Reconciliation — 2026-08-06

## 개요

`runtime_verify.py`의 expected 모듈 목록과 실제 `scripts/validation/` 파일이 불일치하는 실행 연동 격차 사례.

## 관측

- `runtime_verify.py` FAIL(13)
- 원인: 13개 모듈이 정책/목록에는 존재하지만 실제 파일이 없음
- git history에서도 해당 파일들의 추가 기록이 없음 → 원래부터 없었거나, 정책만 먼저 등록된 상태

## 조치

1. `runtime/module_contract.yaml` 생성 — expected→actual 매핑, 상태·판정·증거 기록
2. 상태 분류:
   - `active_missing`: 실제 기능이 필요해서 복구 (`state_db_retention`, `verification_gate`)
   - `pending_review`: 계약 여부 불명, 검토 필요 (나머지 11개)
3. `runtime_verify.py` 수정 — 계약 상태별 처리:
   - `active_missing` → FAIL
   - `deprecated_missing` → PASS + warning
   - `planned` → IGNORE

## 교훈

"없는 모듈을 삭제해서 PASS 만들기"는 근본 해결이 아니다. 실행 계약의 출처와 의도를 먼저 확인하고, 상태별로 분류한 뒤에 정리해야 한다.
