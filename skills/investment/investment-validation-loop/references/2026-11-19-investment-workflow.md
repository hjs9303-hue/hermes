# Investment Workflow Integration (2026-11-19)

## Overview
Single-screen investment workflow: ticker input → chart 4종 + strategy briefing + textbook links in one click.
Part of the complete Investment Validation Loop (Judgment → Execution → Outcome → Knowledge).

## API Endpoints Added (DashboardHandler)

### 1. `/api/investment/workflow?ticker=BTC-USD&include_textbooks=true`
**Response:**
```json
{
  "status": "success",
  "ticker": "BTC-USD",
  "charts": {
    "available": true,
    "paths": {
      "weekly_chart.png": "/home/fred9303/.hermes/charts/BTC-USD_weekly_chart.png",
      "daily_chart.png": "/home/fred9303/.hermes/charts/BTC-USD_daily_chart.png",
      "4h_chart.png": "/home/fred9303/.hermes/charts/BTC-USD_4h_chart.png",
      "technical_analysis_report.pdf": "/home/fred9303/.hermes/charts/BTC-USD_technical_analysis_report.pdf"
    }
  },
  "strategy": { "full_report": "...", "stance": "⏳ 수렴 관망", "composite_score": 39, ... },
  "textbooks": [{ "filename": "...", "path": "...", "size": 12345, "modified": "..." }],
  "generated_at": "2026-11-19T12:44:05.693835+00:00"
}
```

### 2. `/api/investment/strategy-briefing?ticker=BTC-USD`
Single ticker strategy briefing from `trading_strategy_engine.generate_briefing_for_ticker()`

### 3. `/api/textbooks/by-ticker?ticker=BTC-USD`
Textbook list matching ticker in filename (from `textbook_builder._TEXTBOOKS_DIR`)

### 4. `/api/investment/charts-artifacts?ticker=BTC-USD`
Chart artifact metadata (exists, size, modified) from `chart_delivery.chart_artifact_paths()`

### 5. `POST /api/jobs/queue` with `{"action": "generate_chart", "ticker": "BTC-USD"}`
Triggers background chart generation via existing dashboard job queue

## Implementation Details

### Key Fixes Applied
1. **Private import**: `from scripts.knowledge_base.textbook_builder import _TEXTBOOKS_DIR` (not `TEXTBOOKS_DIR`)
2. **Indentation**: Handler methods must stay at 4-space indent inside `DashboardHandler` class
3. **Job polling**: `generateChartAndStrategy()` → `pollWorkflowJob(jobId, ticker)` with 5s interval until `COMPLETED`

### Data Sources
- **Charts**: `scripts/chart_delivery.deliver_chart_multi_timeframe()` → `~/.hermes/charts/{ticker}_*.png/.pdf`
- **Strategy**: `scripts/investment/trading_strategy_engine.generate_briefing_for_ticker()`
- **Textbooks**: `scripts/knowledge_base/textbook_builder._TEXTBOOKS_DIR` (classification subdirs, *.md files)

### UI: 투자연구소 → 🚀 통합 워크플로 탭
- Input: `workflow-ticker` (default BTC-USD)
- Buttons: [🚀 실행] 조회, [📊 차트+전략 생성] 백그라운드 생성+자동 폴링
- Sections: 차트 4종 상태 그리드, 전략 브리핑 (monospace full_report), 교재 리스트

## Verification
```bash
# Health check
curl -s http://127.0.0.1:8082/api/investment/workflow?ticker=BTC-USD

# Strategy only
curl -s http://127.0.0.1:8082/api/investment/strategy-briefing?ticker=BTC-USD

# Chart artifacts
curl -s http://127.0.0.1:8082/api/investment/charts-artifacts?ticker=BTC-USD

# Textbooks
curl -s http://127.0.0.1:8082/api/textbooks/by-ticker?ticker=BTC-USD
```

## Common Pitfalls
| Issue | Fix |
|-------|-----|
| ImportError TEXTBOOKS_DIR | Use `_TEXTBOOKS_DIR` (private variable) |
| IndentationError in async def | Keep methods at class indent level (4 spaces) |
| Chart generation not completing | Check job queue `/api/jobs/status?job_id=...`, verify chart_delivery.py works standalone |
| Textbooks empty | Run `/textbook` command first to generate textbooks, or check `_TEXTBOOKS_DIR` structure |

## Relation to Validation Loop
This workflow provides the **Judgment + Execution** stages in one screen:
- **Judgment**: Strategy briefing shows the decision rationale
- **Execution**: Chart generation triggers paper trade setup
- **Outcome**: Dashboard validation loop tab tracks completion
- **Knowledge**: Related textbooks provide the learning context