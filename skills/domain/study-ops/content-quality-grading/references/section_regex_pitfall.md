# Section Regex Termination Pitfall

## Symptom
- 사례/비교/시험포인트 섹션이 0~55자만 캡처됨
- `### ` 서브헤딩이 있는 파일만 특이적으로 점수 낮음
- 스캐너가 `case=0`, `bullets=1`로 보고

## Root Cause
종료 정규식에 `\n##`만 사용하면 `### 헷갈리는 개념` 같은 서브헤딩에서도 매치되어 조기 종료된다.

## Fix
```python
SECTION_RX = re.compile(r"#{1,3}\s*(패턴).*?\n(.+?)(?:\n---|\n##(?=\s|$)|\Z)", re.S)
```
핵심은 `\n##(?=\s|$)` lookahead. `### ` 뒤에 공백/줄바꿈만 허용하면 `## `만 종료로 인식한다.

## Related
- YAML 루프 키 언래핑: `gate_root.get('<domain>_grade_gate', gate_root)`
- wrong_choice_analysis: 전용 필드 길이 검사, answer+explanation 텍스트 매칭 금지
