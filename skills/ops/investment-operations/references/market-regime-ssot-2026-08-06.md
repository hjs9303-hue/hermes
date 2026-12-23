# Market Regime SSOT 세션 세부사항

날짜: 2026-08-06

## SSOT 파일

경로: `/home/fred9303/.hermes/runtime/state/market_state.yaml`

필드:
- `trend`: up / down / neutral / unknown
- `volatility`: medium / high
- `regime`: bullish / bearish / neutral / unknown
- `confidence`: 0.0 ~ 1.0
- `source`: market_regime_engine
- `updated_at`: YYYY-MM-DD HH:MM

## 작성자

`market_regime_engine.classify_market()`과 `market_state_for()`가 호출될 때마다 자동으로 SSOT를 갱신한다.
PyYAML로 직렬화하며, 부모 디렉터리는 자동 생성한다.

## 사용처

- `investment_decision_integrator.py`는 `_load_market_state_ssot()`로 읽는다.
- `morning_briefing.py`도 같은 헬퍼로 읽는다.
- 실패시 예외를 삼키고 빈 dict를 반환한다.

## 주의

- 시장 국면 판단은 `market_regime_engine` 단일 출처다.
- 각 엔진/브리핑이 개별로 국면을 추정하면 `unknown` 또는 충돌이 발생한다.
- SSOT 파일이 없거나 오래된 경우 `unknown`으로 표기한다.
