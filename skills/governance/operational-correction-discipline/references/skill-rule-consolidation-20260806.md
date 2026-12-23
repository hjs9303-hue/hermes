# 2026-08-06 Skill Rule Consolidation Session

## 본질
`HERMES_OPERATION_RULES.md`, `operation_manual_skills.md`, `telegram_sender.py`, `morning_briefing.py`에 분산된 스킬 실행 규칙을 `거버넌스/operational-correction-discipline/SKILL.md`로 단일화한 사례.

## 문제
- 운영규칙 본문에 스킬 실행 규칙 세부가 혼재
- 운영설명서에 스킬 규칙 본문이 중복
- 텔레그램 라우팅 실패 원인이 환경변수 경로 분산 + supervisor `.env` 자동 로드

## 교정
- `거버넌스/skill_policy/SKILL_RULE_OWNERSHIP.md` 신설
- `거버넌스/skill_policy/SKILL_TEMPLATE.md` 신설
- `operational-correction-discipline/SKILL.md`에 `## Rules` 신설, RULE-001~009 등록
- `HERMES_OPERATION_RULES.md` 스킬 관련 항목을 원칙 수준으로 축소
- `operation_manual_skills.md` 본문 실행 규칙 제거, 참조만 유지
- `telegram_sender.py` 모듈 로드 시 `.env` 자동 로드 제거
- `morning_briefing.py` 직접 env 파싱 + `_root = parents[1]` 정정
- 크론 deliver local + 중복 크론 삭제로 supervisor 중복 전송 차단

## 교훈
- 동일 증상 2회 이상 → 메타루프 필수
- 스킬 규칙 분산은 운영규칙 뿐 아니라 운영설명서, 스크립트에도 나타남
- `.env` 자동 로드는 multi-bot 환경에서 오염 위험이 높음
- 경로 계산 `parents[2]` vs `parents[1]` 혼동은 환경별로 다르게 발생

## 적용 규칙
- RULE-001 반복 실패 메타루프
- RULE-006 Skill 규칙 소유권
- RULE-003 자동화 전 검증 우선
