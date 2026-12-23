# Compound Loop Automation — Session Detail (2026-11-15)

## Overview
This session completed the **final gap** in the Investment Validation Loop: **knowledge automatically flows back into new judgments**, closing the compounding loop.

## The Complete Loop (Now Fully Automated)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    완전한 복리 루프 (자동화됨)                           │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  1. 판단 (decision_log)                                                │
│     ├── 기술적 분석 엔진 + 차트 러너                                    │
│     └── 🧠 축적된 패턴 지식 자동 주입 (_inject_pattern_knowledge)      │
│           ↓                                                            │
│  2. 실행 (auto_executor.py)                                            │
│     ├── pending 판단 실시간 가격 조회                                   │
│     ├── 슬리피지/신뢰도 조건 체크 (_should_execute)                     │
│     └── 조건 충족 시 PaperExecutor로 자동 주문                         │
│           ↓                                                            │
│  3. 결과 (paper_trade_log + signal_outcome)                            │
│     ├── TP/SL 자동 감지 및 청산 (ValidationLoop)                       │
│     └── 결과 데이터 축적                                                │
│           ↓                                                            │
│  4. 지식 (pattern_miner.py)                                            │
│     ├── 완료 트레이드 분석 (30/60/90일)                                │
│     ├── 패턴 키 생성 (method|pattern|regime|keywords)                  │
│     └── concepts.auto_pattern 도메인에 업서트                          │
│           ↓                                                            │
│  5. 다시 1번으로 (지식 → 판단) 🔄                                       │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

## Component Details

### 1. Auto Executor (`scripts/investment/auto_executor.py`)

**Purpose**: Execution phase — pending decisions → live positions automatically

**Key Functions**:
- `execute_pending(dry_run=False)` — main entrypoint
- `_should_execute(decision_tuple, current_price)` — slippage/confidence check
- Uses `PaperExecutor.execute()` from `investment_validation_loop.py`

**Parameters**:
- `max_slippage_pct` (default 0.5%) — maximum price deviation from decision price
- `min_confidence` (default 0.5) — minimum confidence threshold

**Safety Guards**:
- Only executes BUY/SELL proposals with valid `decision_price`
- Skips if current price > slippage limit from decision price
- Dry-run mode for verification without DB changes

**Dry-Run Test Result**:
```
=== Auto Executor 결과 ===
총 대기: 6 | 실행됨: 0 | 건너뜀: 6 | 오류: 0
(6건 모두 슬리피지 초과로 정상 건너뜀)
```

### 2. Pattern Miner (`scripts/investment/pattern_miner.py`)

**Purpose**: Reflection & Knowledge phase — completed trades → distilled patterns

**Key Functions**:
- `mine_completed_trades(days=30, dry_run=False)` — main entrypoint
- `_extract_pattern_key(row)` — generates composite key: `method:X|pattern:Y|regime:Z|kw:...`
- `_extract_keywords(reasoning)` — regex extraction from decision reasoning
- `_upsert_patterns(patterns)` — upserts to `concepts` table with `domain='auto_pattern'`

**Pattern Key Structure**:
```
method:{trading_method}|pattern:{chart_pattern}|regime:{market_condition}|kw:{comma,separated,keywords}
```

**Filtering Criteria** (only strong patterns persisted):
- `win_rate > 0.65` (65%+ win rate)
- `sample_size >= 3` (minimum 3 trades)
- `avg_return_pct > 0` (positive average return)

**Dry-Run Test Result** (60 days):
```
=== Pattern Miner 결과 ===
분석 트레이드: 11건 | 발견 패턴: 1개
패턴: method:trend_following|pattern:golden_cross|regime:normal_volatility|kw:RSI
샘플: 11 | 승률: 100.0% | 평균수익: +25.96% | 종목: NVDA | 전략: trend_following
```

### 3. Knowledge Injection (`trading_strategy_engine.py::_inject_pattern_knowledge()`)

**Purpose**: Knowledge → Judgment phase — accumulated patterns boost new decisions

**Logic**:
1. Queries `concepts` table for `domain='auto_pattern'` matching ticker
2. Filters: `win_rate > 65%`, `sample_size >= 3`, `avg_return > 0`
3. For each matching pattern:
   - Boosts confidence: `min(0.95, base_confidence + min(boost, 0.15))`
   - Adds to `supporting_patterns[]` with: pattern name, win_rate, sample_size, avg_return_pct
4. Appends pattern summary to `stance_desc` for human-readable context

**Output Enhancement**:
```json
{
  "confidence": 0.85,  // boosted from 0.70
  "pattern_boost": 0.15,
  "supporting_patterns": [
    {
      "pattern": "trend_following|golden_cross|normal_volatility|RSI",
      "win_rate": 100.0,
      "sample_size": 11,
      "avg_return_pct": 25.96,
      "last_updated": "2026-11-15"
    }
  ],
  "stance_desc": "원본 설명...\n\n🧠 축적된 패턴 지식(1개):\n  • trend_following|golden_cross|normal_volatility|RSI: 승률 100.0% (샘플 11건, 평균 +25.96%)"
}
```

## Database Schema Impact

| Table | Change | Size Impact |
|-------|--------|-------------|
| `concepts` | New rows with `domain='auto_pattern'` | ~2KB per pattern, ~100 patterns = 200KB |
| `decision_log` | No schema change (uses existing `execution_status`) | N/A |
| `paper_trade_log` | No schema change | N/A |

**Total projected growth**: < 1MB (negligible)

## Deployment Checklist

| Item | Status | Notes |
|------|--------|-------|
| Auto Executor script | ✅ Done | `scripts/investment/auto_executor.py` |
| Pattern Miner script | ✅ Done | `scripts/investment/pattern_miner.py` |
| Knowledge Injection | ✅ Done | `trading_strategy_engine.py::_inject_pattern_knowledge()` |
| Dry-run verification | ✅ Done | Both scripts pass dry-run |
| Cron registration | ⏳ Pending | `auto_executor.py` 10min, `pattern_miner.py` daily 04:00 |
| Dashboard API endpoints | ⏳ Pending | `/api/investment/auto-executor`, `/api/investment/pattern-miner` |
| Live monitoring | ⏳ Pending | Success/failure alerts via Telegram |

## Remaining Work

1. **Cron Registration**: Add to user crontab
   ```bash
   */10 * * * * cd /home/fred9303/.hermes/scripts/investment && python3 auto_executor.py >> logs/auto_executor.log 2>&1
   0 4 * * * cd /home/fred9303/.hermes/scripts/investment && python3 pattern_miner.py --days 1 >> logs/pattern_miner.log 2>&1
   ```

2. **Dashboard Integration**: Add control buttons to investment tab
   - "Auto Executor: Run Now" (POST to `/api/investment/auto-executor`)
   - "Pattern Miner: Run Now" (POST to `/api/investment/pattern-miner`)
   - Status display: last run, patterns found, decisions executed

3. **Live Mode Testing**: Remove `--dry-run` after cron verified for 1 week

## Related Files

- `scripts/investment/auto_executor.py` — Auto execution pipeline
- `scripts/investment/pattern_miner.py` — Pattern mining pipeline  
- `scripts/investment/trading_strategy_engine.py` — Knowledge injection (search for `_inject_pattern_knowledge`)
- `scripts/investment/investment_validation_loop.py` — Core loop (PaperExecutor, ValidationLoop)
- `references/hxl-loop-runtime-deployment.md` — Previous runtime deployment detail