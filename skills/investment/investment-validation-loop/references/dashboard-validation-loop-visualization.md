# Dashboard Validation Loop Visualization — Implementation Reference

**Session**: 2026-11-16
**Scope**: Added validation loop sub-tab to existing compound visualization tab in Hermes dashboard, visualizing the full investment validation loop flow

## Backend Changes

### New API Endpoint: `/api/investment/validation-loop?period=1m`

**File**: `services/runtime/dashboard/server.py` - `serve_validation_loop()` method

**Implementation Pattern**:
```python
def serve_validation_loop(self, query: dict):
    from scripts.investment.investment_validation_loop import \
        get_recent_opportunities, get_recent_trades, get_recent_lessons
    
    period = query.get("period", ["1m"])[0]
    days_map = {"1w": 7, "1m": 30, "3m": 90, "6m": 180, "1y": 365}
    days = days_map.get(period, 30)
    
    opportunities = get_recent_opportunities(days=days)
    trades = get_recent_trades(days=days)
    validated_trades = [t for t in trades if t.get("validated")]
    pending_trades = [t for t in trades if not t.get("validated")]
    lessons = get_recent_lessons(days=days)
    
    # Calculate rates
    execution_rate = (len(trades) / len(opportunities) * 100) if opportunities else 0
    completion_rate = (len([t for t in trades if t.get("status") == "CLOSED"]) / len(trades) * 100) if trades else 0
    validation_rate = (len(validated_trades) / len([t for t in trades if t.get("status") == "CLOSED"]) * 100) if [t for t in trades if t.get("status") == "CLOSED"] else 0
    
    return {
        "status": "success",
        "period": period,
        "summary": {...},
        "opportunities": opportunities[:20],
        "recent_trades": trades[:20],
        "validated_trades": validated_trades[:10],
        "pending_trades": pending_trades[:10],
        "lessons": lessons[:10]
    }
```

### Data Source Functions in `investment_validation_loop.py`

**Added functions** (lines 686-737):
- `get_recent_opportunities(days=30)` — queries `investment_opportunity`
- `get_recent_trades(days=30)` — queries `paper_trade_log` with column mapping
- `get_recent_lessons(days=30)` — queries `signal_outcome` with `updated_at`

**Schema Compatibility Fixes**:
| Table | Assumed Column | Actual Column | Fix Applied |
|-------|----------------|---------------|-------------|
| `paper_trade_log` | `pnl` | `closed_pnl` | `closed_pnl as pnl` |
| `paper_trade_log` | `pnl_pct` | `closed_pnl_pct` | `closed_pnl_pct as pnl_pct` |
| `paper_trade_log` | `validated` | (missing) | `FALSE as validated` |
| `signal_outcome` | `created_at` | `updated_at` | `updated_at as created_at` |

## Frontend Changes

### 1. New Sub-tab Button
**File**: `services/runtime/dashboard/index.html` (line ~2474)
```html
<button id="compound-tab-validation" class="pill-btn" onclick="switchCompoundTab('validation', this)">🔍 검증 루프</button>
```

### 2. New View Container
**File**: `services/runtime/dashboard/index.html` (lines 2591-2675)
```html
<div id="compound-view-validation" class="compound-view" style="display: none;">
    <!-- 6 metric cards -->
    <!-- 5-step flow visualization -->
    <!-- Opportunity list -->
    <!-- Trade/validation list -->
    <!-- Lessons list -->
</div>
```

### 3. Tab Switch Handler
**File**: `services/runtime/dashboard/index.html` (lines 9913-9931)
```javascript
function switchCompoundTab(tab, el) {
    // ... existing tab switching ...
    document.getElementById('compound-view-validation').style.display = tab === 'validation' ? 'block' : 'none';
    
    if (tab === 'validation') {
        loadValidationLoop();
    } else {
        loadCompoundVisualization();
    }
}
```

### 4. Data Loading & Rendering Functions
**File**: `services/runtime/dashboard/index.html` (lines 9907-10050)
- `loadValidationLoop()` — fetches API, calls `renderValidationView()`
- `renderValidationView(data)` — updates 6 metric cards, 5 step descriptions, 3 lists

## Database Queries Verification

Run before implementing:
```bash
# Check actual column names
python3 -c "
import sys; sys.path.insert(0, '.hermes/scripts/investment')
from investment_validation_loop import get_db
conn = get_db()
with conn.cursor() as cur:
    for table in ['paper_trade_log', 'investment_opportunity', 'signal_outcome']:
        cur.execute(f\"SELECT column_name FROM information_schema.columns WHERE table_name = '{table}' ORDER BY ordinal_position\")
        print(f'\n{table}:')
        for c in cur.fetchall(): print(f'  {c[0]}')
conn.close()
"
```

## Key Lessons Learned

1. **Always verify DB schema first** — `psycopg2.errors.UndefinedColumn` occurs when assuming column names. Use `information_schema.columns` queries.

2. **Handle missing columns gracefully** — Use SQL aliases: `FALSE as validated`, `updated_at as created_at`, `closed_pnl as pnl`.

3. **Period mapping consistency** — Use same mapping across all investment APIs: `{"1w": 7, "1m": 30, "3m": 90, "6m": 180, "1y": 365}`

4. **Frontend metric update pattern** — Use helper functions:
   ```javascript
   const updateMetric = (id, value, fallback = '-') => {
       const el = document.getElementById(id);
       if (el) el.textContent = value !== undefined && value !== null ? value : fallback;
   };
   ```

5. **Step description updates** — Map data counts to flow visualization:
   ```javascript
   updateStepDesc('v-step1-desc', `${opportunities.length}개 기회 감지`);
   updateStepDesc('v-step3-desc', `${trades.length}건 주문 체결`);
   updateStepDesc('v-step5-desc', `${lessons.length}건 검증 완료`);
   ```

## Testing Commands

```bash
# Test API directly
curl -s "http://localhost:8082/api/investment/validation-loop?period=1m" | jq .

# Restart dashboard after changes
pkill -f "services/runtime/dashboard/server.py"
sleep 1
cd /home/fred9303 && python3 .hermes/services/runtime/dashboard/server.py &
```

## Related Files Modified

- `services/runtime/dashboard/server.py` — Added `serve_validation_loop()` endpoint
- `services/runtime/dashboard/index.html` — Added validation sub-tab, view, and rendering functions
- `.hermes/scripts/investment/investment_validation_loop.py` — Added 3 query functions with schema-compatible SQL