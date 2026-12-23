# Language Rules Table Formatting Fix — 2026-09-03

## 문제
- `HERMES_LANGUAGE_RULES.md` 1.8~1.21 절대 규칙 라인이 표에서 `|||` 서브 row처럼 보임.
- 실제로는 규칙 내용이 정상인데, 마크다운 표 들여쓰기/구분선이 불일치해 가독성이 저하됨.

## 수정
- 정본의 절대 규칙 표에서 1.8~1.21 라인을 `| 1.x ... |` 표준 라인으로 통일.
- `|||` 서브 row 마커를 제거하고 정규 규칙 행으로 전환.

## 검증
- 런타임 재생성: `python3 /home/fred9303/.hermes/scripts/generate_runtime_core.py`
  - exit 0, source hash 정상 출력.
- 주입 검증: `python3 /home/fred9303/.hermes/skills/verification/hermes-prompt-injection-verification/scripts/verify_language_rules_injection.py`
  - `PASS: source SSOT prompt injection verified`

## 교훈
- 출력규칙 표 가독성 문제는 먼저 들여쓰기/구분선 일관성을 검증한다.
- 표/형식만 변경해도 런타임 재생성·주입 검증 절차를 반드시 진행한다.
- `HERMES_LANGUAGE_RULES_RUNTIME.md`는 수동 편입 대상이 아니다.
