---
유형: area
상태: 확정
검증상태: 검증완료
마지막검증일: 2026-09-01
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:
조사결론: "세션 종료 자동 수집기가 systemd timer와 profile hook으로 정상 운영 중이며, 산출물 경로와 스킬 연결이 확인됨."
확정내용: ['정본 스크립트: session_harvest.py', 'systemd timer: hermes-session-harvest@.service', '산출물: harvest_findings.json']
미확인내용: ['5년 유지 시 state 경로 변경 대응']
조사방법: "실행 경로 추적, systemd show, profile hook 확인"
재조사범위: state 경로 변경 시
재조사필요성: 조건부
---


# Session Harvest

> 상태: `확정` | last_verified: 2026-08-24T13:50:00+09:00

## 역할
세션 종료 시 `SESSION_RESUME.md`와 런타임 산출물에서 발견사항을 수집해 조사지도·백로그·회고 교정 항목으로 변환한다.

## 현재 실행 경로
- 스크립트 정본: `/home/fred9303/.hermes/scripts/session_harvest.py`
- profile alias: `/home/fred9303/.hermes/shared/scripts/session_harvest.py` (global 심링크)
- systemd: `hermes-session-harvest@jiwoo_hermes_bot.timer` -> `hermes-session-harvest@.service`
- profile hook: `/home/fred9303/.hermes/runtime/jiwoo_hermes_bot/hooks/session_harvest` -> `session_harvest.py`
- 산출물: `profiles/<profile>/runtime/harvest_findings.json`, `runtime/events`

## 연결된 스킬
- `v2-session-cleanup`: 세션 정리·드리프트 방지
- `session-runtime-retro`: 회고·비효율·5년 유지 구조
- `session-close-protocol`: 세션 종료 정리
- `investigation-map`: 조사지도 등록/검색

## 5년 유지 구조
1. 산출물 경로: `profiles/<profile>/runtime/harvest_findings.json`
2. 관련 경로 변경 시 `registry.yaml` canonical entries 갱신
3. session_harvest.py 인자 변경 시 systemd ExecStart 재검증