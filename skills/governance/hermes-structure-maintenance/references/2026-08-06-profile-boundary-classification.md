# Profile Boundary Classification

Date: 2026-08-06
Session: Phase 1 완료

## 검증 결과

Total profiles checked: 6
Total violations: 34

## 분류

| 분류 | 의미 | 개수 | 조치 |
|---|---|---|---|
| A | 실제 드리프트 | 0 | 개별 조사 |
| B | 구형 migration 대상 | 33 | INTENT 기반 심링크 전환 |
| C | 허용되어야 할 dir | 0 | ALLOWED 목록 추가 |
| D | 잘못 생성 | 0 | 삭제 또는 심링크화 |

## 조치 순서

1. C (허용 목록 추가)
2. D (잘못 생성 정리)
3. B (구형 migration)
4. A (실제 드리프트)

## 산출물

- 검증: 런타임/증거/검증/profile_boundary_check_20260806.json
- 분류: 런타임/증거/검증/profile_boundary_classification_20260806.json
- 스크립트: scripts/validation/profile_boundary_check.py
- 스크립트: scripts/validation/classify_boundary_violations.py

## 핵심 발견

Profile boundary 위반 34개는 "정리 대상"이 아니라 "현재 Hermes 구조가 아직 어떤 경계를 공식적으로 선택하지 않았다"는 증거.

바로 이동/삭제하면 사용 중지 사건과 같은 문제가 다시 발생한다.
분류 후 Intent 기반으로 처리해야 한다.
