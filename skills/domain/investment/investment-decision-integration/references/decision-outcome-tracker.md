# Decision Outcome Tracker

## Location
`/home/fred9303/.hermes/scripts/decision_outcome_tracker.py`

## Purpose
Post-decision verification and learning loop. Tracks whether past investment judgments were correct by checking actual prices after +3d, +7d, +30d.

## Usage
```bash
python3 /home/fred9303/.hermes/scripts/decision_outcome_tracker.py check 3
python3 /home/fred9303/.hermes/scripts/decision_outcome_tracker.py report
```

## Trace File Format
Expected JSON files in `investment_decisions/`:
- `infinite_buy.json`
- `vr_signal.json`
- `market.json`

Each record should contain:
- `trace_id`: unique decision ID
- `date`: decision date (YYYY-MM-DD)
- `symbol`: ticker symbol
- `judgment`: HOLD/BUY/SELL or descriptive judgment
- `market.close`: entry price reference
- `portfolio.avg_price`: alternative entry price

## Outcome Record Fields
After verification, `outcome` dict is added/updated:
- `outcome.checked_3d`: boolean
- `outcome.checked_at_3d`: ISO timestamp
- `outcome.price_at_3d`: actual price
- `outcome.return_pct_3d`: percentage return
- Same pattern for 7d and 30d
- `outcome.max_drawdown`: to be filled manually or by enhanced tracker
- `outcome.outcome`: "correct"/"incorrect"/"pending" - manual evaluation

## Accuracy Report
`report` command aggregates:
- `total_evaluated`: decisions with outcome != pending
- `correct`: outcomes marked correct
- `accuracy`: percentage
- `by_action`: breakdown by judgment type

## Important Rules
- Initial mode: result collection ONLY, no automatic learning
- Human approval REQUIRED before any Risk Policy update
- Never auto-adjust score thresholds based on outcomes
- This is a recording and reporting system, not an auto-tuning system

## Integration Points
- `morning_briefing.py` emits trace via `_emit_trace()`
- `infinite_buy_briefing.py` saves trace after each briefing
- `value_rebalancing_briefing.py` saves VR signal trace
- `decision_outcome_tracker.py` reads all trace files and updates them

## Future Enhancements (not implemented)
- Max drawdown calculation from price series
- Outcome classification by reason type
- Integration with Knowledge Core for lesson extraction
- Automated accuracy reporting to Telegram (weekly/monthly)