# Risk Policy

## Market Regime Policies
- bullish: score_min=60, confidence_min=0.40, rr_min=1.0, allow_buy=True
- neutral: score_min=65, confidence_min=0.45, rr_min=1.2, allow_buy=True
- bearish: score_min=75, confidence_min=0.55, rr_min=1.5, allow_buy=False

## Leverage ETF Adjustment
- TQQQ, SOXL, QLD, SSO, UPRO: +10 score_min, +0.3 rr_min
- Applied automatically by `adjust_for_leverage()` in `risk_policy.py`

## Gate Result
```python
gate_result(score, confidence, risk_reward, regime, symbol="") -> tuple[bool, list[str]]
```
Returns (passed, reasons). Reasons are prioritized: 손익비 → 점수 → 성공확률 → 시장 국면.

## Usage
- Call from `screening_alert.py`, `pattern_alert.py`, `investment_decision_integrator.py`.
- Always pass `symbol` for leverage ETF adjustment.
- Empty reasons list = gate passed.
