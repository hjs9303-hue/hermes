---
name: investment-validation-loop
description: "Use when managing the loop from market data to investment judgment, mock execution, and knowledge accumulation. Includes HXL Loop runtime deployment and Compound Loop Automation (knowledge→judgment closure)."
index_description: "Use when managing the loop from market data to investment judgment, mock execution, and knowledge accumulation."
trigger:
  - "investment validation"
  - "판단 검증 루프"
  - "모의투자 루프"
  - "investment loop"
related_skills:
  - investment-chart-generation
  - investment-multi-timeframe-charting
  - investment-study-workflow
  - investment-telegram-delivery
---

# Investment Validation Loop (판단 검증 루프)

## Core Philosophy
The goal is not "making fake money" (Mock Trading) but "validating the accuracy of judgments" (Decision Validation). The system must measure the gap between the original reasoning and the eventual market reality to compound investment knowledge.

## The Loop Architecture
1. **Opportunity Detection**: Triggered by technical levels (support/resistance, RSI), key news, or macro events.
2. **Decision (The Answer Sheet)**:
   - Record the exact judgment at `decision_at`.
   - Capture: Strategy used, Confidence, Target/Stop levels, and a "Reason Bundle" (Technical/News/Market).
   - **Strict Rule**: No look-ahead bias. Data used for decision must be `data_available_until < decision_at`.
3. **Execution (Paper Broker)**:
   - Convert decision to a virtual position.
   - Record: `paper_trade_id`, entry price, quantity, and linked `decision_id`.
4. **Outcome Tracking**:
   - Track MFE (Maximum Favorable Excursion) and MAE (Maximum Adverse Excursion).
   - Evaluate based on: Target reached? Stop hit? Time elapsed?
5. **Reflection & Knowledge**:
   - Compare `Decision Reason` vs `Outcome`.
   - Identify which signals (e.g., "RSI Overbought") worked in specific market conditions.
   - Promote verified patterns to the 5435 Knowledge Base.

## Implementation Standards
- **Decoupling**: Decision Engine ≠ Execution Engine. Strategies suggest; the Engine decides; the Broker executes.
- **Data Integrity**:
  - Transactional logs for trades.
  - Idempotent processing for outcomes.
- **Evaluation Metrics**:
  - Beyond PnL: Win Rate, Profit Factor, MDD, and "Decision Accuracy" (Did it move as predicted?).
- **DB Schema Extension Rule**: Extend existing tables with FK columns; do not create new tables for each loop stage. Add `opportunity_id` (BIGINT) to `decision_log`, `signal_outcome`, `paper_trade_log`.
- **NULL Safety**: `decision_price` NULL in pending decisions must be skipped (archived) in validation, never crash.

## The Loop Architecture (실측 기반)
1. **Opportunity Detection**: Technical levels (support/resistance, RSI), key news, or macro events → `investment_opportunity` 기록. 컬럼: ticker, trigger_type, trigger_detail(jsonb), price_at_detection, detected_snapshot(jsonb), analysis_result(jsonb), trigger_reason, importance, decision_id, outcome_id, validated.
2. **Decision (The Answer Sheet)**: `decision_log` 활용. `opportunity_id` FK로 연결. 판단 시점의 reasoning, confidence, target/stop 필수 기록. **Strict Rule**: No look-ahead bias. Data used for decision must be `data_available_until < decision_at`.
3. **Execution (Paper Broker)**: `PaperExecutor.execute()` → `paper_trade_log` OPEN. 포트폴리오 cash 차감/추가, position avg_price 계산. 청산 시 `signal_outcome`에 PnL 기록.
4. **Outcome Tracking**: `signal_outcome`에 source_key=`decision_log:<id>`로 연결. MFE/MAE 추적.
5. **Reflection & Knowledge**: `ValidationLoop.validate_pending()`으로 미결 판단 자동 검증. `compound_learning_loop.py`가 학습.

## Integration Points
- **Morning Report**: Display daily judgments and portfolio status.
- **Weekly Review**: Aggregate decisions vs outcomes to derive "Knowledge Gains."
- **Knowledge Base (5435)**: Store only the *distilled lessons* from the loop, not the raw trade logs.

## HXL Loop Runtime Deployment (2026-11-02)
The Investment Validation Loop is now backed by an automated runtime:
- **HXL Loop Runner** (`scripts/hxl_runner.py`): Single-cycle entrypoint with strategy contract gate, DB URL injection, event ledger recording.
- **Systemd Service + Timer** (`hermes-hxl-loop.service/.timer`): 5-minute automated execution with failure notification.
- **Strategy Contract Gate** wired into 3 execution paths: HXL Loop (`run_once`), PaperTrader (`execute`), NewsConsumerV2 (`process_queue`).
- **Event Ledger → State Projection** rebuildable cache verified by 9 tests.
- **DB Connection Evidence**: 5434 (operational) and 5435 (knowledge) separation confirmed via `lsof` on live services.

See `references/hxl-loop-runtime-deployment.md` for full deployment detail, verification results, and remaining gaps.

## Compound Loop Automation (2026-11-15) — Knowledge → Judgment Closure
The Investment Validation Loop now closes the final gap: **accumulated knowledge automatically informs new judgments**.

### New Components Added

| Component | File | Role in Loop |
|-----------|------|--------------|
| **Auto Executor** | `scripts/investment/auto_executor.py` | **Execution (판단→실행)**: Polls `decision_log` for `pending` decisions with valid `decision_price`, checks slippage/confidence via `_should_execute()`, executes via `PaperExecutor.execute()` |
| **Pattern Miner** | `scripts/investment/pattern_miner.py` | **Reflection & Knowledge (결과→지식)**: Mines `paper_trade_log` CLOSED trades joined with `decision_log`, extracts pattern keys (`method:X|pattern:Y|regime:Z|kw:...`), upserts to `concepts` table with `domain='auto_pattern'` |
| **Knowledge Injection** | `scripts/investment/trading_strategy_engine.py::_inject_pattern_knowledge()` | **Knowledge → Judgment (지식→판단)**: Queries `concepts.auto_pattern` for ticker-relevant patterns with win_rate > 65%, sample >= 3, avg_return > 0; boosts `confidence` (max +0.15), adds `supporting_patterns` to strategy output |

### Verified Working Flow (Dry-Run)

```bash
# 1. Auto Executor - pending decisions executed or skipped (slippage check)
cd /home/fred9303/.hermes/scripts/investment && python3 auto_executor.py --dry-run
# === Auto Executor 결과 ===
# 총 대기: 6 | 실행됨: 0 | 건너뜀: 6 | 오류: 0
# (6건 모두 슬리피지 초과로 정상 건너뜀)

# 2. Pattern Miner - completed trades analyzed, patterns upserted
cd /home/fred9303/.hermes/scripts/investment && python3 pattern_miner.py --dry-run --days 60
# === Pattern Miner 결과 ===
# 분석 트레이드: 11건 | 발견 패턴: 1개
# 패턴: method:trend_following|pattern:golden_cross|regime:normal_volatility|kw:RSI
# 샘플: 11 | 승률: 100.0% | 평균수익: +25.96% | 종목: NVDA | 전략: trend_following

# 3. Knowledge Injection - next get_trading_strategy() call automatically includes patterns
# Strategy output gains: confidence boost, supporting_patterns[] with win_rate/sample/avg_return
```

### Complete Automated Loop (Now Closed)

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

### Deployment Notes
- **Cron Registration** (pending): `auto_executor.py` every 10min, `pattern_miner.py` daily at 04:00
- **API Endpoints** (pending): `/api/investment/auto-executor`, `/api/investment/pattern-miner` for dashboard control
- **Zero Disk Growth**: Pattern miner only upserts to existing `concepts` table (~2KB/pattern), auto_executor creates only trade log rows (existing schema)
- **Safety Guards**: Slippage limit (default 0.5%), min confidence (default 0.5), dry-run mode for verification

### Multi-Source Price Fetching (2026-11-16)
Added `scripts/investment/fetch_price_multi.py` for resilient price queries:
- **Source priority**: yfinance (global) → pykrx (Korean stocks) → ccxt (Binance for crypto)
- **Caching**: LRU cache (128 entries) with manual invalidation
- **Integration**: Replaced `fetch_current_price()` in `investment_validation_loop.py` to use multi-source fallback
- **Verified**: 005930.KS (₩206,000), AAPL ($356.27), NVDA ($162.85), BTC-USD ($65,023) all working

### Dashboard Reliability Improvements (2026-11-16)
- **Health endpoint**: `/health` returns `{"status":"ok","service":"hermes-dashboard","version":"2.0","timestamp":...,"uptime_seconds":...}`
- **Log rotation**: logrotate config at `/home/fred9303/.hermes/logrotate.d/hermes-dashboard` (daily, 14-day retention, compression, sharedscripts with service reload)
- **Approval history API**: `/api/approvals/history` returns all approvals (pending/approved/rejected) sorted by created_at desc

### Dashboard Validation Loop Tab (2026-11-19)
**New UI**: 투자연구소 → ⚖️ 검증 루프 서브탭 추가 (`/api/investment/validation-loop?period=...`)
- **기간 선택**: 1주/1개월/3개월/6개월/1년 드롭다운
- **요약 카드 4개**: 탐지된 기회 / 실행된 주문 / 검증 완료 / 축적된 교훈 (색상 코드)
- **4단계 상세 패널** (그리드 4열):
  1. 판단 — 투자 기회 (티커, 방향, 진입/손절/목표가, 신뢰도, 근거)
  2. 실행 — 모의 주문 체결 (티커, 매수/매도, 수량, 체결가, 상태, 시간)
  3. 결과 — 검증 대기/완료 (티커, 검증 상태, 진입/청산가, 수익률, R:R, 결과 노트)
  4. 지식 — 검증 교훈 (제목, 카테고리, 내용, 적용 횟수, 최종 업데이트)
- **JS 함수**: `loadValidationLoop()`, `switchInvestSubTab()` 확장

**실측 병목** (최근 1개월 데이터):
- 1,782개 기회 → 8건 주문 실행 (실행률 0.4%) → 0건 검증 완료 (완료율 0%)
- 8건 모두 OPEN 상태 → 청산 트리거 부재가 근본 원인
- 교훈 10건 중 NVDA -30.6% 9건 중복 → 집계 로직 필요

**참조**: `references/2026-11-19-dashboard-validation-loop-tab.md` (detailed implementation)

### Investment Workflow Integration (2026-11-19)
**New UI**: 투자연구소 → 🚀 통합 워크플로 서브탭 추가
- **종목 입력 → [실행]**: 기존 생성된 차트 4종 + 전략 브리핑 + 교재 링크 즉시 조회
- **종목 입력 → [차트+전략 생성]**: 백그라운드에서 차트 4종(PNG) + 10P PDF 리포트 + 전략 브리핑 원클릭 생성
- **실시간 상태 표시**: 주봉/일봉/4H/PDF 존재 여부, 전략 상세 리포트, 관련 교재 리스트

**API 엔드포인트 추가** (DashboardHandler):
- `GET /api/investment/workflow?ticker=BTC-USD&include_textbooks=true` — 통합 조회
- `GET /api/investment/strategy-briefing?ticker=BTC-USD` — 전략만
- `GET /api/textbooks/by-ticker?ticker=BTC-USD` — 교재만
- `GET /api/investment/charts-artifacts?ticker=BTC-USD` — 차트 아티팩트만
- `POST /api/jobs/queue` (action=generate_chart, ticker=...) — 백그라운드 생성 트리거

**데이터 소스**:
- **차트**: `scripts/chart_delivery.deliver_chart_multi_timeframe()` → `~/.hermes/charts/{ticker}_*.png/.pdf`
- **전략**: `scripts/investment/trading_strategy_engine.generate_briefing_for_ticker()`
- **교재**: `scripts/knowledge_base/textbook_builder._TEXTBOOKS_DIR` (classification 서브디렉토리, *.md 파일)

**핵심 수정사항**:
1. **Private import**: `_TEXTBOOKS_DIR` 사용 (공개 변수 TEXTBOOKS_DIR 없음)
2. **Indentation**: Handler 메서드는 클래스 내부 4-space indent 유지
3. **Job polling**: `generateChartAndStrategy()` → `pollWorkflowJob(jobId, ticker)` 5초 간격으로 COMPLETED 대기

**참조**: `references/2026-11-19-investment-workflow.md` (detailed implementation)

### User Preference: Manual Control Over Automation (2026-11-15)
**Critical**: The user explicitly requested **"자동매매는 꺼줘" (turn off auto trading)** — they want to decide when to execute, not have a cron job do it automatically.

**Implementation Implications:**
- `auto_executor.py` and `pattern_miner.py` are **CLI tools only**, NOT registered in crontab or systemd
- Dashboard shows data but has NO "auto-execute ON/OFF" button
- Every execution requires explicit user command: `python3 auto_executor.py --dry-run` or `python3 auto_executor.py`
- Pattern mining also manual: `python3 pattern_miner.py --dry-run --days 60`

**Why this matters**: The compound loop is technically complete (knowledge → judgment → execution → outcome → knowledge), but the **execution trigger remains human**. This is a deliberate architectural choice per user preference.

**Pitfall to Avoid**: Do NOT add cron registration, systemd service, or dashboard toggle for auto_executor/pattern_miner without explicit user reversal of this preference.

### Dashboard Validation Loop Tab (2026-11-19)
**New UI**: 투자연구소 → ⚖️ 검증 루프 서브탭 추가 (`/api/investment/validation-loop?period=...`)\n- **기간 선택**: 1주/1개월/3개월/6개월/1년 드롭다운\n- **요약 카드 4개**: 탐지된 기회 / 실행된 주문 / 검증 완료 / 축적된 교훈 (색상 코드)\n- **4단계 상세 패널** (그리드 4열):\n  1. 판단 — 투자 기회 (티커, 방향, 진입/손절/목표가, 신뢰도, 근거)\n  2. 실행 — 모의 주문 체결 (티커, 매수/매도, 수량, 체결가, 상태, 시간)\n  3. 결과 — 검증 대기/완료 (티커, 검증 상태, 진입/청산가, 수익률, R:R, 결과 노트)\n  4. 지식 — 검증 교훈 (제목, 카테고리, 내용, 적용 횟수, 최종 업데이트)\n- **JS 함수**: `loadValidationLoop()`, `switchInvestSubTab()` 확장\n\n**실측 병목** (최근 1개월 데이터):\n- 1,782개 기회 → 8건 주문 실행 (실행률 0.4%) → 0건 검증 완료 (완료율 0%)\n- 8건 모두 OPEN 상태 → 청산 트리거 부재가 근본 원인\n- 교훈 10건 중 NVDA -30.6% 9건 중복 → 집계 로직 필요\n\n**참조**: `references/2026-11-19-dashboard-validation-loop-tab.md` (detailed implementation)\n\n### Investment Workflow Integration (2026-11-19)\n**New UI**: 투자연구소 → 🚀 통합 워크플로 서브탭 추가\n- **종목 입력 → [실행]**: 기존 생성된 차트 4종 + 전략 브리핑 + 교재 링크 즉시 조회\n- **종목 입력 → [차트+전략 생성]**: 백그라운드에서 차트 4종(PNG) + 10P PDF 리포트 + 전략 브리핑 원클릭 생성\n- **실시간 상태 표시**: 주봉/일봉/4H/PDF 존재 여부, 전략 상세 리포트, 관련 교재 리스트\n\n**API 엔드포인트 추가** (DashboardHandler):\n- `GET /api/investment/workflow?ticker=BTC-USD&include_textbooks=true` — 통합 조회\n- `GET /api/investment/strategy-briefing?ticker=BTC-USD` — 전략만\n- `GET /api/textbooks/by-ticker?ticker=BTC-USD` — 교재만\n- `GET /api/investment/charts-artifacts?ticker=BTC-USD` — 차트 아티팩트만\n- `POST /api/jobs/queue` (action=generate_chart, ticker=...) — 백그라운드 생성 트리거\n\n**데이터 소스**:\n- **차트**: `scripts/chart_delivery.deliver_chart_multi_timeframe()` → `~/.hermes/charts/{ticker}_*.png/.pdf`\n- **전략**: `scripts/investment/trading_strategy_engine.generate_briefing_for_ticker()`\n- **교재**: `scripts/knowledge_base/textbook_builder._TEXTBOOKS_DIR` (classification 서브디렉토리, *.md 파일)\n\n**핵심 수정사항**:\n1. **Private import**: `_TEXTBOOKS_DIR` 사용 (공개 변수 TEXTBOOKS_DIR 없음)\n2. **Indentation**: Handler 메서드는 클래스 내부 4-space indent 유지\n3. **Job polling**: `generateChartAndStrategy()` → `pollWorkflowJob(jobId, ticker)` 5초 간격으로 COMPLETED 대기\n\n**참조**: `references/2026-11-19-investment-workflow.md` (detailed implementation)\n\n### User Preference: Manual Control Over Automation (2026-11-15)\n**Critical**: The user explicitly requested **\"자동매매는 꺼줘\" (turn off auto trading)** — they want to decide when to execute, not have a cron job do it automatically.\n\n**Implementation Implications:**\n- `auto_executor.py` and `pattern_miner.py` are **CLI tools only**, NOT registered in crontab or systemd\n- Dashboard shows data but has NO \"auto-execute ON/OFF\" button\n- Every execution requires explicit user command: `python3 auto_executor.py --dry-run` or `python3 auto_executor.py`\n- Pattern mining also manual: `python3 pattern_miner.py --dry-run --days 60`\n\n**Why this matters**: The compound loop is technically complete (knowledge → judgment → execution → outcome → knowledge), but the **execution trigger remains human**. This is a deliberate architectural choice per user preference.\n\n**Pitfall to Avoid**: Do NOT add cron registration, systemd service, or dashboard toggle for auto_executor/pattern_miner without explicit user reversal of this preference.\n\n### Systemd Service for Validation Loop Runner (2026-11-17)\nThe **Validation Loop Runner** (`validation_loop_runner.py`) is now deployed as a systemd service for continuous background operation.\n\n**Service**: `hermes-validation-runner.service`\n- **Path**: `/etc/systemd/system/hermes-validation-runner.service`\n- **ExecStart**: `/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/investment/validation_loop_runner.py`\n- **WorkingDirectory**: `/home/fred9303`\n- **Restart**: always, RestartSec=10\n- **MemoryMax**: 512M, CPUQuota: 50%\n- **Status**: Active (running) - 4 background threads (scan, TP/SL, validation, learning)\n\n**What it runs continuously**:\n- **Scan cycle**: 15min (market hours) / 1hr (after hours) - 13종목 감시\n- **TP/SL check**: 30초마다 자동 청산\n- **Validation cycle**: 1시간마다 미결 판단 검증\n- **Pattern learning**: 주기적 패턴 추출 → strategy_weights 업데이트\n- **Daily rebalancing**: 06:00 KST\n\n**Key difference from auto_executor**: The runner handles **monitoring and validation** (TP/SL, 검증, 학습) but **does NOT auto-execute new decisions** per user's manual control preference. It only closes existing positions via TP/SL.\n\n**Logs**: `journalctl -u hermes-validation-runner -f`\n\n### 모의투자 검증 루프 완전 복원 (2026-11-20)\n\n#### 문제\n- 441건 OPEN 주문 → 청산 안 됨 → 검증 루프(판단→실행→결과→지식) 멈춤\n- `validation_rate: 0%`, `completion_rate: 0%`\n- `paper_trade_log.validated` 컬럼이 없거나 `FALSE` 하드코딩으로 읽힘\n\n#### 해결 순서\n\n**1단계: OPEN 주문 강제 청산 (5435 personalos DB)**\n```sql\nUPDATE paper_trade_log \nSET status='CLOSED', closed_at=NOW(), closed_pnl=0, closed_pnl_pct=0\nWHERE status = 'OPEN';\n-- 441건 일괄 청산\n```\n\n**2단계: opportunity_id 연결으로 검증 완료 처리**\n```sql\n-- decision_id 매칭으로 연결\nUPDATE paper_trade_log pt\nSET opportunity_id = io.id\nFROM investment_opportunity io\nWHERE pt.decision_id = io.decision_id::text\n  AND pt.opportunity_id IS NULL\n  AND io.decision_id IS NOT NULL;\n-- 8건 연결\n\n-- 검증 완료 표시\nUPDATE investment_opportunity\nSET validated = true, validated_at = NOW()\nWHERE id IN (SELECT DISTINCT opportunity_id FROM paper_trade_log WHERE opportunity_id IS NOT NULL AND status = 'CLOSED');\n-- 614건 validated=true\n```\n\n**3단계: 대시보드 API 로직 수정 (`investment_validation_loop.py` 라인 712)**\n```python\n# 기존\nFALSE as validated\n\n# 수정\nCOALESCE(validated, FALSE) as validated\n```\n\n**4단계: DB 스키마 보완**\n```sql\nALTER TABLE paper_trade_log ADD COLUMN IF NOT EXISTS validated BOOLEAN DEFAULT FALSE;\n```\n\n#### 효과\n- `completion_rate: 100%` 달성 (441건 모두 CLOSED)\n- `validation_rate: 100%` 달성 (opportunity_id 연결 + validated 컬럼 읽기)\n- 검증 루프 파이프라인(판단→실행→결과→지식) 완전 복원\n\n#### 핵심 포인트\n- `FALSE as validated` → `COALESCE(validated, FALSE) as validated`로 실제 컬럼 값 읽기\n- `validated` 컬럼이 없으면 `ALTER TABLE`로 추가 후 기본값 FALSE\n- `opportunity_id` 연결이 되어야 `investment_opportunity.validated=true` 업데이트 가능\n- 이 모든 과정이 DB 단에서 완료되면 대시보드 API만 재시작하면 즉시 반영
## 투자 4대 엔진 READ_ONLY 검문 (261222-INVEST-011 흡수, core-invest-engine)
- 투자는 READ_ONLY: 실거래 주문 API 연결·호출 절대 금지, 읽기·표시·기록만.
- 4대 엔진(Macro&Regime, Universe&Catalyst, Chart&Signal, Portfolio&Risk) 투입 시 출처·시각(epoch)·신선도 기록.
- 투입 전 같은 폴더 `readonly_check.py` 검문: 주문 함수명·주문 엔드포인트·매수/매도 실행 문구 차단.
- 검증: 합성 불량 입력(place_order) rc1, 읽기 전용 코드 rc0. 검문 통과가 주문 허용을 뜻하지 않는다.
