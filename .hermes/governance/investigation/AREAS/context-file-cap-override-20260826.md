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

# context-file-cap-override-20260826

## 상태
확정

## last_verified
2026-08-26T00:48:00Z

## source
Hermes session runtime verification

## path
/home/fred9303/.hermes/config.yaml
/home/fred9303/.hermes/hermes-agent/AGENTS.md

## finding
- config.yaml에 agent.context_file_max_chars=80000 override 존재
- /home/fred9303/.hermes/hermes-agent/AGENTS.md 크기 68900자로 새 상한 이내
- prompt_builder.py가 context_file_max_chars를 읽는 실행 경로 존재 확인
- 이 파일은 hermes-agent 소스 repo의 개발 가이드이며, 프로젝트 규칙 자동 주입 대상이지만 상한 확장으로 절단 경고는 해소됨

## keywords
context_file_max_chars, AGENTS.md, runtime verification, config override
