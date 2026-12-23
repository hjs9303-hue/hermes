# 2026-08-06 Bot Registry Driven Onboarding

보완: 봇 추가 절차에서 사람이 직접 수정하는 파일을 최소화하기 위해
`profiles/registry/bots.yaml`만 수정하면Builder가 나머지를 생성하는 구조로 설계.

## 현재 상태
- registry: `profiles/registry/bots.yaml`
- 각 봇 정보: name, profile, bot_id, platform, enabled
- 수동으로 생성해야 하는 것: gateway profile_routes, systemd 유닛, 심링크

## 목표
- 사람은 `bots.yaml`만 수정
- 자동화: 심링크, 디렉터리, 초기 상태 생성

## 관련 스크립트
- `scripts/new_bot_setup.py`: 심링크 8개 자동 생성

## 5년 유지성
- 봇 추가 절차가 1개 파일 수정 + 1개 스크립트 실행으로 단순화
- 분산 생성 위험 제거
