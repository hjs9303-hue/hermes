# Runtime Contract Generation

소스: `거버넌스/RULE/HERMES_LANGUAGE_RULES.md`
출력: `거버넌스/RULE/HERMES_LANGUAGE_RULES_RUNTIME.md`
생성기: `scripts/generate_runtime_core.py`
설정: `거버넌스/RULE/runtime_profile.yaml`

## 작동 방식

1. `generate_runtime_core.py` 가 정본을 읽는다.
2. YAML frontmatter를 제거하고 본문만 사용한다.
3. `RUNTIME_SECTIONS` 에 지정된 섹션만 추출한다.
4. 각 섹션의 헤더 라인은 제외하고 본문만 유지한다.
5. frontmatter에 `source_hash`, `generated_at`, `generator` 정보를 포함한다.
6. atomic write로 출력 파일을 덮어쓴다.

## 섹션 목록

- 핵심 철학
- 1. 기본 원칙
- 2. 형식 규칙
- 3. 언어 정책
- 4. 설명 방식
- 5. 상황에 맞는 표현
- 6. 표현 주의점

## 드리프트 방지

- 런타임 파일은 자동 생성물이다. 수동 수정 금지.
- 정본 변경 후 반드시 생성기를 실행한다.
- `runtime_profile.yaml` 의 `sections` 목록이 추출 규칙이다.
- `source_hash` 로 정본 변경 여부를 추적할 수 있다.

## 검증

```bash
python3 scripts/generate_runtime_core.py
python3 /tmp/hermes-verify-런타임-계약.py
```
