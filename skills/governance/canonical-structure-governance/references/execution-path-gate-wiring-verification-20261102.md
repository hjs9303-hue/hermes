# Execution Path Gate Wiring Verification — Session Detail (2026-10-31 / 2026-11-02)

## Context
The `strategy_contract_gate` (validation logic) existed as a standalone diagnostic tool called from `long_term_compounding_audit.py`. It was **not wired into any runtime execution path**. This session discovered and fixed this gap.

## The Problem
| Gate | Purpose | Status Before | Status After |
|------|---------|---------------|--------------|
| Strategy Contract Gate | Block strategy-dependent execution when no verified contract selected | Diagnostic only (audit-time) | Wired into 3 runtime paths |
| ApprovalToken Gate | GOLD-003: Block execution without valid approval token | Wired in `paper_trader.py` | Already working |
| Session Start Check | Block session start if handoff/snapshot missing | Wired in cron entry | Already working |

## Root Cause (5Why)
1. **Why were strategy-dependent paths unprotected?** Gate existed but not called from execution paths.
2. **Why wasn't it called?** Developed as audit tool, not runtime guard.
3. **Why audit-only?** Separation of "validation" and "execution" responsibilities was incomplete.
4. **Why incomplete?** Gate tests passed → assumed "done", but test ≠ runtime wiring.
5. **Why test ≠ wiring?** No verification pattern exists for "gate is called in execution path".

## Solution: Wired Strategy Contract Gate into 3 Execution Paths

### Path 1: HXL Loop (`libs/core/hxl_loop.py`)
```python
# In run_once() — first check before any event processing
def run_once(self, event_id: str = None) -> dict:
    # 0. Strategy contract gate
    strategy_result = self._check_strategy_gate()
    if not strategy_result["ok"]:
        return {"steps_done": ["0_strategy_gate_blocked"], 
                "reflection_id": None, 
                "error": f"Strategy gate blocked: {strategy_result['findings']}"}
    # ... rest of 8-step loop
```

### Path 2: PaperTrader (`libs/core/paper_trader.py`)
```python
# In execute() — before token verification
def execute(self, scored_assets, event_summary, approval_token, event_id=None):
    # 0. Strategy contract gate
    gate_result = self._check_strategy_gate()
    if not gate_result["ok"]:
        raise PermissionError(f"Strategy gate blocked: {gate_result['findings']}")
    # [1단계] token verification...
```

### Path 3: NewsConsumerV2 (`libs/core/news_consumer_v2.py`)
```python
# In process_queue() — before batch processing
def process_queue(self, limit=10, lane=None):
    # 0. Strategy contract gate
    gate_result = self._check_strategy_gate()
    if not gate_result["ok"]:
        logger.error(f"Strategy gate blocked: {gate_result['findings']}")
        return 0, 0
    # ... batch processing loop
```

## Shared Gate Logic (`_check_strategy_gate`)
All three paths use identical logic:
```python
def _check_strategy_gate(self) -> dict:
    contract_dir = Path(__file__).resolve().parents[2] / "runtime" / "contracts"
    contracts = list(contract_dir.glob("*.yaml"))
    if not contracts:
        return {"ok": False, "findings": ["no_strategy_contracts_found"]}
    for path in contracts:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if data.get("status") == "verified":
            return validate_strategy_contract(path)
    return {"ok": False, "findings": ["no_verified_strategy_contract"]}
```

## Verification Pattern (NEW)
**Test passing ≠ Runtime protection**. Every gate must be verified by:

1. **Import/Call Check**: Does the execution path file import and call the gate?
2. **State Contract Alignment**: Does `handoff.json` active_strategy status match gate behavior?
   - `active_strategy.status == "unassigned"` → gate should block
   - `active_strategy.status == "selected"` → gate should pass (if verified)
3. **Behavioral Test**: Remove verified contract → gate blocks all 3 paths. Restore → all 3 pass.

## Drift Detection Rules (Extended)
Added to canonical structure governance:
- Gate called only in diagnostics, not in execution paths → drift
- Handoff state (`unassigned`) vs execution path protection logic mismatch → drift
- Gate test pass treated as runtime protection → false confidence

## Files Modified
- `libs/core/hxl_loop.py` — added import + `_check_strategy_gate()` + call in `run_once()`
- `libs/core/paper_trader.py` — added import + `_check_strategy_gate()` + call in `execute()`
- `libs/core/news_consumer_v2.py` — added import + `_check_strategy_gate()` + call in `process_queue()`
- `scripts/strategy_contract_gate.py` — existing, now used at runtime
- `tests/test_strategy_contract_gate.py` — 6 tests covering gate logic

## Verification Results
| Scenario | HXL Loop | PaperTrader | NewsConsumerV2 |
|----------|----------|-------------|----------------|
| Verified contract exists | PASS (7 steps) | PASS (PermissionError not raised) | PASS (batch runs) |
| No verified contract | BLOCKED (`0_strategy_gate_blocked`) | BLOCKED (`PermissionError`) | BLOCKED (returns 0,0) |

## Related References
- `references/hxl-loop-runtime-deployment.md` — Full deployment detail
- `references/long-term-compound-structure-audit-20261031.md` — Audit context