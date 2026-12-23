# Golden Dataset v1 Reference
> 프롬프트/모델 변경 시 비교 기준으로 사용하는 Golden Dataset 결과

## 대상 개념
- entropy: 엔트로피
- stress_basics: 응력의_기본
- gear: 기어
- bernoulli: 베르누이_방정식
- railway_safety_law: 철도안전법 총칙

## 결과

### entropy
- score: 100
- revision_rounds: 1
- final_decision: APPROVE
- key_issues_fixed:
  - 단위 불일치 정정
  - 중복 표 통합
  - 시험 포인트 분산 정리

### stress_basics
- score: 95
- revision_rounds: 0
- final_decision: APPROVE
- key_issues_fixed: []

### gear
- score: 95
- revision_rounds: 2
- final_decision: APPROVE
- key_issues_fixed:
  - 압력각 개념 추가
  - 축관계 공식 명시
  - 단위 표기 추가
  - 기어 종류 보강
  - 핵심 암기/개념 지도/복습 카드 복원

### bernoulli
- score: 98
- revision_rounds: 1
- final_decision: APPROVE
- key_issues_fixed:
  - g값 및 단위 환산 예시 추가
  - 기출 스타일 객관식 추가
  - 검색 카드 추가
  - 개념 지도 복원

### railway_safety_law
- score: 96
- revision_rounds: 2
- final_decision: APPROVE
- key_issues_fixed:
  - 처벌 조항 보강
  - 시행일/법률 번호 명시
  - 위반 사례 추가

## 요약
- avg_score: 96.8
- approved_count: 5
- revised_count: 5
- avg_revision_rounds: 1.2
- status: ready_for_batch_generation
