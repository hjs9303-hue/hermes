# V2 설계 세션 참고 문서 (2026-08-07)

이 세션에서 실측된 사실, 오답, 교정, 패턴을 모은 문서다.

## 실측된 중복 패턴
- config.yaml: 7개 거의 동일, `gateway.profile_routes.bot_id`만 다름
- telegram_channels.json: 7개에 동일 내용
- auth.json: 7개에 동일 토큰 구조
- `.skills_prompt_snapshot.json`: 런타임 자동 생성, V2 state/로 이동 대상

## 오답 및 교정
- 영향도 조사에서 "PHASE1_TELEGRAM.md 누락" 오탐지
  - 원인: 검증 스크립트 경로가 `/home/fred9303/.hermes-v2/`에 없어서 2회 실패
  - 교정: `/home/fred9303/.hermes-v2/verify_paradox_test.py`와 `/home/fred9303/.hermes-v2/verify_feature_coverage.py`를 `/home/fred9303/.hermes/v2-design/` 원본에 대한 심링크로 연결
  - 규칙: 동일 대상 다중 검증 금지. 첫 검증 결과를 신뢰하고 다음 단계 진행

## 봇 YAML 구조 교정
- 첫 시도: `bots:` 키로 감싸서 중복 구조 발생
- 교정: 각 파일이 단일 봇 설정이 되도록 수정
- 규칙: 봇 파일 생성 전 반드시 "단일 책임" 테스트 실행

## 검증 스크립트 표준
- Phase 1 검증: paradox test 4/4 PASS, feature coverage 10/10 PASS
- 검증 스크립트 경로:
  - `/home/fred9303/.hermes-v2/verify_paradox_test.py`
  - `/home/fred9303/.hermes-v2/verify_feature_coverage.py`

## 다음 세션 우선순위
1. V2 설계 문서 번호 부여: `/home/fred9303/.hermes/v2-design/*.md`에 논리 순서 번호 부여
   - 예: `01_SYSTEM.md`, `02_SERVICES.md`, ...
   - 영향도: `v2-design/` 내 8개 파일 rename 뿐, 내용 변경 없음
2. Phase 2 Monitor Service 시작
