유형: area
상태: 확정
검증상태: 미검증
마지막검증일: 2026-08-30
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:

# session-retro-inefficiency-20260826

## 상태
확정

## last_verified
2026-08-26T02:30:00+09:00

## source
Hermes session retro discipline / 이번 세션 직접 실측

## finding
- 비효율 패턴: 컨텍스트 파일 경로·용도 확인 없이 상한 올리기만 시도
- 비효율 패턴: AGENTS.md 위치 혼동, 도구 출력 폭발 대응 실패, ad-hoc 스크립트 과생성
- 비효율 패턴: 같은 ad-hoc 검증 스크립트를 3회 이상 같은 인자로 재실행
- 비효율 패턴: 스킬 사전 로드 없이 운영 문제에 즉시 접근
- 비효율 패턴: 실제 차단 요인이 아닌 부가 ImportError에 시간 소비
- 교정: session-retro-discipline 스킬에 4가지 패턴 추가, related_skills 연결
- 교정: skill-architecture-design frontmatter 정규화
- 교정: code_guard stale pyc 감지·자동삭제 추가
- 5년 유지: 컨텍스트 파일 원인 조사 패턴, 도구 루프 방지 패턴, stale pyc 방지 패턴을 기존 스킬에 통합
- 스킬 연결: session-retro-discipline -> code_guard -> runtime-verification-protocol

## keywords
retro, 비효율, 교정, context_file_max_chars, AGENTS.md, 도구 루프, ad-hoc 과생성, code_guard, stale-pyc, runtime-verify
