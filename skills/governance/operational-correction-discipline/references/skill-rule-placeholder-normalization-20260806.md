# Skill Rule Placeholder Normalization

## Context
14개 플레이스홀더 거버넌스 스킬의 `## Rules` 자동 생성 과정에서 발견된 구조적 빈틈. 원본 섹션 제목을 그대로 rule_id로 사용하면 조건/검증 placeholder에 스킬별 명칭 조각이 섞여 들어간다.

## Symptom
- `조건:` 다음 라인이 `- <스킬별 용어> 관련` 형태로 남음
- `검증:` 다음 라인이 `- <스킬별 용어> 이행 확인` 형태로 남음
- 후속 “일괄 치환” 스크립트가 exact match로만 탐지하면 잔여 generic이 남음
- runtime_verify.py는 통과하지만 규칙 해석 품질이 낮음

## Root Cause
규칙 생성 자동화 3단계(추출→정규화→삽입)에서 정규화 단계가 생략되어 원본 `section_title`가 그대로 rule_id로 사용됨. 조건/검증 placeholder가 혼합형으로 남아 후속 치환 스크립트가 일부만 잡음.

## Fix
1. rule_id 정규화 강제: `section_title`를 정규화된 rule_name으로 변환
2. 일괄 치환: `- <rule_name> 관련/이행 확인` → `- <rule_name>이 필요한 상황/결과 확인`
3. grep 잔여 검증 의무화: 치환 후 generic placeholder 잔여 0인지 확인

## Verification
```bash
grep -rn " 관련" skills/governance/*/SKILL.md
grep -rn " 이행 확인" skills/governance/*/SKILL.md
```

## Applied To
2026-08-06: alarm-frequency-manager, archive-migration-pattern, asset-lifecycle-governance, coordination-layer-pitfalls, cron-job-operational-patterns, data-contract-governance, database-env-loader, duplicate-asset-detector, evidence-based-operations, governance-migration-companion, governance-restructure-pattern, knowledge-hygiene-loop, knowledge-index-regenerator, knowledge-governance-layer (14 skills)
