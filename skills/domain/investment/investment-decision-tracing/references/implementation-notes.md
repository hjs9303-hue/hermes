# Implementation Notes

## Chart Fixes
- `dropna()` 후 개별 인덱스로 SMA plotting
- `_annotate()`: `va`를 ylim 기준으로 계산
- `axhspan`: truthy 검사 대신 `is not None` 사용
- pandas Series truthy 검사는 `ValueError` 발생

## 결정 이력 Fields
- market: judgment, reason, scores.total/trend/momentum/리스크, extra.direction, extra.rsi, extra.close
- infinite_buy: judgment=전반전/후반전, reason=T/별%/phase/quarter_cut, T, star_pct, phase, quarter_cut, market.close, market.rsi
- vr_v50: judgment=signal.action.value, reason=V/band/action, V/P/G/mode/band_pct, market.close, market.rsi

## Evaluation Logic
- 관망: ±2% 이내 적중
- 매수: 결과 양수 적중
- 매도: 결과 음수 적중
- +3일, +7일 각각 계산 후 평균

## Similarity Logic
- RSI 차이 5 이내: 1.0, 10 이내: 0.5
- direction 일치: 1.0
- judgment 일치: 1.0
- total score 차이 5 이내: 1.0, 10 이내: 0.5
- 최대 4.0으로 정규화

## Conflict Resolution
- 매수 2+: 매수 우선
- 매도 2+: 매도 우선
- 혼합: 관망
