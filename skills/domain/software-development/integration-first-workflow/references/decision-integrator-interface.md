# Decision Integrator Interface

## EngineOutput
```python
EngineOutput(
    name: str,
    direction: str = "HOLD",
    score: float = 50.0,
    confidence: float = 0.0,
    risk_reward: float | None = None,
    market_state: str = "neutral",
    context: dict[str, Any] | None = None,
)
```

## integrate()
```python
integrate(
    technical: EngineOutput,
    infinite_buy: EngineOutput | None = None,
    vr: EngineOutput | None = None,
    news_context: dict[str, Any] | None = None,
    portfolio_state: dict[str, Any] | None = None,
    historical_context: dict[str, Any] | None = None,
) -> dict[str, Any]
```

## format_message()
Returns a 3-section message:
1. 상태/행동: 한눈에 보는 판단
2. 판단 근거: 기술, 시장, 전략 충돌
3. 상세 데이터: 구분자만 표시

## Output Contract
- `priority_icon`: 🔴/🟡/🟢
- `status_icon`, `status_text`: separate status and action
- `new_entry`, `add_entry`: 신규 진입 / 추가 매수 허용 여부
- `one_line`: 3초 요약 문자열
- `market_state`: trend, confidence, volatility, risk_level
- `conflict_note`: VR/기술 충돌 시 자동 삽입
- `news_context`, `portfolio_state`, `historical_context`: Phase B 확장 슬롯
