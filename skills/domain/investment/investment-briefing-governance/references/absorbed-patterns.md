# Absorbed Patterns

## Vibe-Trading
- Evidence-based briefing: data source + collected_at + source_status
- Data source fallback chain: cache → primary → fallback → failure
- Silent failure prevention: empty/0/NaN treated as missing

## a-stock-data
- Ticker normalization: unified format, no silent mapping
- Stale data detection: fresh/stale/expired
- No fabrication: missing data stays missing

## NautilusTrader
- Deterministic execution: same input → same output
- Environment consistency: cwd, PYTHONPATH, interpreter explicit
- Reproducibility: seed/timestamp/environment in output

## ai-berkshire / vectorbt
- Decimal-first calculation
- No float estimation
- Rounding rules: 2 decimal places for amounts, 4 for ratios

## machine-learning-for-trading
- ML pipeline stage standard: 01-27 stages
- Use stage names in briefing for traceability

## ai-berkshire / TradingAgents-astock
- Multi-perspective cross-validation: at least 2 independent analyses
- Bull/bear/risk discussion structure
- Policy pressure tracking
- Crowding tracking
- Stock pool management: discovery → research queue → human verification → inclusion

## Qlib / LLM_QUANT_FACTORY
- Research auditability: data source, model/assumptions, reproducibility, change history
- Feature catalog standard
- Experiment tracking

## Qlib RD-Agent
- R&D automation: idea → implementation → verification → next action

## Scrapling / Agent-Reach
- Data collection anti-blocking patterns
- Multi-source CLI integration reference

## code-review-graph
- Change impact analysis pattern
