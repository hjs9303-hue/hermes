# Output Format Optimization — Phase A.5

## Problem
Investment messages had analysis detail immediately after the final judgment, which diluted the conclusion.

## Fix
3-tier output structure in `investment_decision_integrator.py`:

1. **Top block** — final action, 신규 매수 여부, block reasons prioritized, strategy summary, risk + reasons
2. **Reasoning block** — technical, market state with "판단 보류" fallback, conflict note if VR BUY vs technical HOLD
3. **Detail block** — separator only; each script expands its own details below

## Key Changes
- `unknown` market regime → "추세: 판단 보류 / 이유: 시장 국면 데이터 부족"
- Block reasons reordered by importance: 손익비 > 점수 > 성공확률 > 시장 국면
- Leverage ETF auto-increases risk level by one tier
- Conflict note auto-injected when VR BUY contradicts technical HOLD
- "없음" alerts suppressed; only log output remains

## Result
Final judgment stays visible and actionable within 30 seconds, supporting the user's preferred reading flow: 결론 → 이유 → 상세.