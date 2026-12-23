# Recurring Problem Patterns Template

## 패턴 정의 형식

```yaml
patterns:
  P1_pattern_id:
    name: 한글 이름
    severity: CRITICAL|HIGH|MEDIUM|LOW
    frequency: N
    description: >
      자연어 설명
    root_cause: |
      1. 원인 1
      2. 원인 2
    증거:
      - INCIDENT: 파일명
      - logs: 패턴
      - files: 파일 경로
    prevention:
      - rule: 자동차단 규칙
      - auto_block: true/false
      - detection: 검사 주기
```

## 우선순위 규칙

- CRITICAL 먼저
- 같은 심각도면 frequency 높은 순
- 상위 5개만 policy로, 나머지는 관찰
