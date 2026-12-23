# 2026-08-06 Skill Library Rule Drift Audit

## 본질
78개 스킬 SKILL.md를 스캔해 `## Rules/RULE-001~012` 패턴을 기준으로 규칙 분산 위험을 평가한 사례. 대형 스킬일수록 규칙이 scattered 섹션에 흩어져 일관성 유지가 어려움을 확인.

## 문제
- `operational-correction-discipline` 1개만 명시적인 `## Rules` + `RULE-NNN` 패턴 보유
- 나머지 77개 스킬은 규칙이 `## 핵심 규칙`, `## Core Principle`, `## 1.`, `## Rule 1` 등 다양한 섹션에 분산
- 200~500줄급 대형 스킬일수록 번호 체계 붕괴/중복/순서 섞임이 심함
- 예: 모듈-계약-거버넌스(494줄)은 26개 섹션에 번호가 붕괴된 채 추가되어 있음

## 스캔 패턴 (재사용 가능)

### 1. 기준 패턴 확인
```
has_rules_section = regex(^##\s*(Rules|규칙|원칙|Rules/RULE), MULTILINE|IGNORECASE)
has_rule_pattern = regex(RULE-\d+)
```
기준 파일: `operational-correction-discipline/SKILL.md`

### 2. 분산 위험 신호
- `NO_RULES_SECTION`: `## Rules` 섹션 없음
- `NO_RULE_PATTERN`: `RULE-NNN` 패턴 없음  
- `NO_WORKFLOW`: 워크플로 섹션 없음
- 중복 번호: 같은 `## 9`나 `## 12~16`이 반복됨
- scattered 섹션 수 > 10개 (규칙이 한 섹션에 모여있지 않음)

### 3. 우선순위
1. 거버넌스/ 운영 스킬 (47개)
2. 검증 스킬 (10개)
3. ops 스킬 (21개)

## 교정 후보 (Top 10)

| 순위 | 스킬 | 라인 | 분산 위험 |
|------|------|------|-----------|
| 1 | 거버넌스-document-architecture | 478 | 30+ scattered 섹션 |
| 2 | 모듈-계약-거버넌스 | 494 | 26개 섹션, 번호 붕괴 |
| 3 | 증거-operations-cycle | 418 | 16~20 반복 |
| 4 | experience-거버넌스 | 356 | 12~16 반복 |
| 5 | prevention-거버넌스 | 265 | 9번 중복, 11개 섹션 |
| 6 | hermes-structure-maintenance | 243 | 절차/마이그레이션/카나리 분리 |
| 7 | session-boundary-검증 | 260 | 시작/종료 검증 분리 |
| 8 | 검증-discipline | 218 | 15개 규칙 scattered |
| 9 | 런타임-상태-거버넌스 | 289 | 핵심 원칙 단일, 나머지 독립 |
| 10 | 레지스트리-promotion-pipeline | 231 | 핵심 규칙 1개, 파이프라인 분리 |

## 교훈
- 스킬 규칙 분산은 운영규칙 뿐 아니라 SKILL.md 내부에서도 발생
- `RULE-NNN` 패턴이 없어도 실 운영에는 문제 없을 수 있으나, 통합/변경 시 일관성 유지 불가
- 대형 스킬(>200줄)은 규칙 통합 검사를 정기화해야 함
- `NO_WORKFLOW` + `NO_RULES_SECTION` 조합은 문서화 누락 위험이 가장 높음

## 적용 규칙
- RULE-001 반복 실패 메타루프
- RULE-006 Skill 규칙 소유권
- RULE-003 자동화 전 검증 우선
- RULE-010 단계적 고장 격리 (대형 스킬은 단계적 통합)
