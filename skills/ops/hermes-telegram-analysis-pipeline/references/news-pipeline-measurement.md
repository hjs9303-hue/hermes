# Telegram News Pipeline KPI + Registry

## Daily KPI Report

`bot/scripts/daily_kpi_report.py` computes 24h metrics.

```bash
DATABASE_URL=postgresql://hermes:hermes@127.0.0.1:5434/hermes \
  /home/fred9303/bot/venv/bin/python /home/fred9303/bot/scripts/daily_kpi_report.py
```

Output: JSON to stdout + `--- TELEGRAM ---` section for messaging.

Key metrics:
- `input_news` — raw_news collected in window
- `filter.pass` / `filter.discard` / rates
- `filter.keyword_match_rate` — matched_news / input_news
- `filter.avg_rule_score_pass`
- `llm.calls` — news_queue COMPLETED in window
- `llm.call_reduction_rate` — `(input_news - llm_calls) / input_news`
- `events.saved` / `events.conversion_rate`
- `events.avg_confidence`
- `signal_outcomes`

Cron: daily 07:00 KST, Telegram delivery, JSON saved to `/home/fred9303/.hermes/런타임/logs/daily_kpi_report/latest.json`.

Pitfall: pass_rate/discard_rate must divide by `total_filtered`, not `input_news`. `llm_call_reduction` must use `(input_news - llm_calls) / input_news`, not `discard_rate`.

## Keyword Registry SSOT

`keyword_registry` table:
- `표준_name` PK
- `aliases[]` — alternate spellings
- `category` — crypto/macro/equity/etf/regulatory/market_sentiment/general
- `enabled`, `priority`, timestamps

Migration: read `keywords.json`, group by 표준, insert with `ON CONFLICT DO UPDATE`. Do not leave `keywords.json` as sole SSOT after migration.

Registry-backed matching:
- Load 레지스트리 lazily via `load_registry(conn)`
- `category_of(text, conn)` returns category or None
- Prefilter should prefer 레지스트리 matches over raw `keywords.json` for alias coverage

## Filter Reason Codes (current)

Actual strings used today:
- `keyword_match` — pass via keyword
- `rule_engine_pass` — pass via rule score >= 0.45
- `no_investment_keyword` — discard

Future enum candidates:
`KW_MATCH`, `RULE_PASS`, `RULE_FAIL`, `NO_KEYWORD`, `LOW_CONFIDENCE`, `NO_ENTITY`, `DUPLICATE`

## Shadow Mode Concept

Log hypothetical decisions alongside real ones:
```sql
INSERT INTO filter_log (..., metadata) VALUES (..., '{"shadow": true, "hypothetical_decision": "discard"}')
```
Compare counts later without affecting live pipeline.
