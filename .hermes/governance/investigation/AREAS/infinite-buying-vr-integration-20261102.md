# 무한매수법 및 VR 5.0 시스템 연동 운영 점검 일지

## 1. 개요
- 정본 일자: 2026-11-02
- 대상: 노션 무한매수법/VR 정본 및 공식 8대 보조 웹앱 체계
- 연동 범위: 웹 대시보드(투자연구소·홈), 텔레그램 봇(도움말·지식검색), 브리핑 엔진

## 2. 세부 구축 및 연동 내역

1) 웹 대시보드 (포트 8082)
- 위치: services/runtime/dashboard/index.html
- 메인 홈: [🧭 무한매수 & VR 투자연구소] 바로가기 배너 연동 (무한매수, VR 계산, 외부도구 8종 원클릭 점프)
- 투자연구소 서브탭: [무한매수], [VR], [외부 도우미 8종] 3개 탭 구성
- 무한매수 계산기: TQQQ, SOXL, QLD, UPRO 4대 프리셋 버튼 및 최근 일봉 종가 자동 로드
- VR 리밸런싱: TQQQ+SOXL 듀얼 풀, TQQQ 단독 풀 프리셋 및 일봉 종가 로드
- 공식 8대 웹앱 안전 카드: 루프(Lupe), VR 5.0, MKS 백테스팅, 시장 온도계, Fire Gate, QLD 계산기, 무한매수 4.0, QuantStack (새 창 안전 열기 target="_blank")

2) 텔레그램 브리핑 엔진
- knowledge/infinite-buying/NOTION_INFINITE_BUYING_FULL_GUIDE.md: 노션 29개 세부 챕터 원문 지식(78KB, 3,149줄) 영구 보관
- scripts/infinite_buy_briefing.py: 기술분석 함수 인자 순서 오류 수정, VR 5.0 정본 엔진(libs/engines/value_rebalancing_v5.py) 직결, 하단 추천 도구(루프, VR 5.0) 푸터 연동
- scripts/infinite_buy_v22_briefing.py: V2.2 정밀 브리핑 인자 순서 오류 수정 및 추천 보조 도구(루프, 무한매수 4.0) 푸터 연동

3) 텔레그램 봇 및 지식 검색
- profiles/jiwoo_investing_bot/bot.py: /start, /help 안내에 루프 및 VR 5.0 계산기 인라인 버튼 연동
- knowledge/investment/laor_profile.json: 40분할, 별%, 전·후반전, 쿼터손절, SOXL 및 QLD 종목별 원칙 등록
- /지식 무한매수, /지식 VR 5.0, /지식 SOXL, /지식 QLD 검색 지원

## 3. 검증 결과
- 대시보드 실서빙: PASS (HTTP 200, 브라우저 렌더링 확인)
- 브리핑 스크립트 실행: PASS (_build 정상 메시지 생성 확인)
- 지식 검색 호출: PASS (feature_facade.encyclopedia_response 일치 확인)
- 봇 코드 문법: PASS (py_compile 통과)

## 4. 사용자 맞춤 환경변수 설정 가이드 (선택 사항)
사용자의 실제 투자 계좌 규모에 맞추어 아래 환경변수를 프로필 또는 `.env`에 설정하면 브리핑에 자동 반영됩니다.

- `V22_TOTAL_CAPITAL`: 무한매수 총 설정 원금 (기본값: $4,000 ~ $8,400)
- `V22_SPLIT_COUNT`: 분할 매수 횟수 (기본값: 40회)
- `V22_INVESTED`: 현재 누적 매수 체결 금액 (달러)
- `V22_AVG_PRICE`: 현재 계좌 보유 평단가 (달러)
- `VR5_CURRENT_V`: VR 포트폴리오 목표 평가금 V값 (기본값: $9,000)
- `VR5_CURRENT_P`: VR 포트폴리오 대기 현금 P값 (기본값: $1,000)
- `VR5_G`: VR 리밸런싱 완충 계수 G값 (기본값: 10)
- `VR5_MODE`: 운용 방식 (`적립식` / `거치식` / `인출식`, 기본값: 적립식)
- `VR5_BAND_PCT`: 리밸런싱 밴드폭 (기본값: 0.15 = ±15%)
- `VR5_TQQQ_SHARES`: 현재 계좌 TQQQ 보유 주식 수

## 5. 메리츠증권 Open API 실잔고 연동 설정 안내 (조회 전용)
대시보드에서 [내 계좌 잔고 채우기] 버튼을 눌러 TQQQ·SOXL 보유 수량 및 예수금(USD)을 자동 입력하려면 아래 파일을 생성하고 발급받은 인증키를 입력합니다.

- 설정 파일 경로: `runtime/config/meritz_openapi.env`
- 템플릿 파일: `runtime/config/meritz_openapi.env.template`
- 필요 항목:
  - `MERITZ_APP_KEY`: 메리츠증권 Open API 포털에서 발급받은 App Key
  - `MERITZ_APP_SECRET`: 발급받은 Secret Key
  - `MERITZ_ACCOUNT_NO`: 종합계좌번호 8자리
  - `MERITZ_ACCOUNT_PRODUCT_CODE`: 상품코드 (기본값: `01`)
  - `MERITZ_IS_SIMULATION`: 모의투자 여부 (`false` = 실전, `true` = 모의)
- 안전 보장: 본 연동은 주문 권한이 없는 잔고/예수금 단순 조회(Read-Only) 전용이며, 키가 없거나 미설정된 경우에도 안전하게 수동 직접 입력 모드로 작동합니다.
