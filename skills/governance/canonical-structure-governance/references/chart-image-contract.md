# generate_chart() 시그니처 계약

정본 진입점: `scripts/chart_image.py`

## 파라미터
- symbol: 종목 티커
- timeframe: 1d / 1w / 4h / 1M
- days: 표시 기간
- save_path: 저장 경로
- dark: 다크/라이트 모드
- send_telegram: 텔레그램 전송 여부
- fvg_zones: FVG 존 리스트
- ob_zones: OB 존 리스트
- fib_levels: 피보나치 레벨 리스트
- liquidity_levels: 유동성 레벨 리스트
- ema_series: EMA 시리즈 리스트
- current_price: 현재가
- previous_close: 전일 마감가
- support_resistance: 지지/저항 리스트
- event_markers: 이벤트 마커 리스트
- volume_profile: Volume profile 리스트
- trendlines: 추세선 리스트
- chart_patterns: 패턴 리스트
- vwap: VWAP 리스트
- ichimoku: 일목균형표 dict

## 오버레이 모듈 규칙
1. 새 기능은 `scripts/chart/overlays/<name>.py` 에 생성
2. `apply_overlays()` 에 조건 분기 추가
3. `chart.overlays.__init__.py` 에 export 추가
4. 함수 시그니처: `(ax_price, df, <data>, dark: bool = False)`
5. 공유 헬퍼는 `chart.overlays.base` 에만 둔다

## 금지
- overlay 함수 내에서 matplotlib import 누락 금지
- `plt` 미사용 상태로 legend 생성 금지
- 기존 함수 시그니처 변경 금지
- `chart_image.py` 에 overlay 로직을 직접 구현하지 않는다
