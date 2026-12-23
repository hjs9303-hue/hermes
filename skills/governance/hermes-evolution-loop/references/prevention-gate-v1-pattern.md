# Prevention Gate v1 Pattern

2026-08-06 세션에서 추가된 실행 가능한 자동차단 부품 패턴.

## 구성

- `governance/prevention/rules.yaml`: 재발 패턴 정의
- `governance/prevention/schema.yaml`: YAML 스키마
- `governance/scripts/prevention_gate.py`: 평가 엔진
- `enforcement_registry.json`의 `RECURRING_PATTERN_PREVENTION`: enforcement 연결

## Change Control 파이프라인

```
Change Request
  -> change_lock
  -> prevention_gate
  -> impact_analyzer
  -> execute_change
```

- change_lock: 동시 수정 충돌 방지
- prevention_gate: 이미 실패했던 일 재시도 검사
- impact_analyzer: 변경 영향 범위 평가
- prevention_gate가 impact_analyzer보다 앞서야 한다.

## 운영 모드

- 처음 WARN 모드로 시작
- 7일간 오탐 없으면 ERROR 승격 검토
- promotion_rule: `7days_without_false_positive`

## Change Executor 연동

- `execute_change()` 시작 부분에서 `prevention_gate.evaluate()` 호출
- BLOCK이면 즉시 중단, evidence 기록 후 반환
- WARN이면 request warnings에 추가하고 실행 허용
- prevention_gate 장애가 변경 실행을 막지 않도록 try/except로 보호

## 참고

- `skills/governance/prevention-governance` SKILL.md 10장에 상세 규칙 있음.
