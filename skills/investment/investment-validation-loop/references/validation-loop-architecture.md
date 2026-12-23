# 2026-09-27 실측 발견 — 판단 검증 루프 재구성

## 실측 DB 스키마 (2026-09-27 확인)

| 테이블 | 행 수 | 핵심 컬럼 | 비고 |
|---|---|---|---|
| decision_log | 1,032 | id, ticker, proposal, confidence, trading_method, execution_status | 1,023건 archived, 6건 pending, 3건 RETRY |
| signal_outcome | 7 | source_key='decision_log:<id>'로 연결됨 | 1d/3d/7d 평가 컬럼 있음 |
| investment_opportunity | 0 (빈 상태) | ticker, trigger_type, trigger_detail, price_at_detection | 감지 기록 테이블이나 데이터 없음 |
| paper_portfolio | 1 (main) | cash=100M, positions jsonb | 모의계좌 |
| paper_trade_log | 0 | trade_id, symbol, side, price, quantity, status | 체결 기록 없음 |

## 실행 경로 발견

- `/chart` → `scripts/chart_delivery.py` `deliver_chart_multi_timeframe` (단일 진입점)
- `/strategy` → `scripts/investment/trading_strategy_engine.py` `build_trading_strategy_briefing`
- `/textbook` → `scripts/knowledge_base/youtube_textbook_service.py`
- `/morning` → `scripts/investment/morning_investment_report.py`
- 판단 엔진: `scripts/investment/investment_validation_loop.py` (MVP, 비어 있었음)
- 복습 루프: `scripts/investment/compound_learning_loop.py`
- 복기 브릿지: `scripts/investment/investment_replay_bridge.py`
- 결과 기록: `scripts/investment/decision_outcome_writer.py`

## 5Why 분석 결과

- Why 1: `investment_opportunity`가 비어 있음 → 감지→판단 연결 안 됨
- Why 2: `investment_validation_loop.py`가 MVP로만 존재, 실제 감지와 실행 연동 안 됨
- Why 3: 판단 엔진이 시장 상태 시뮬레이션용으로만 구현됨
- Why 4: `decision_log` 1,032건이 `archived`로 묶여 있고, `signal_outcome` 7건만 연결됨
- Why 5: 판단→체결→결과 고리가 3개 테이블에 흩어져 있음. 한쪽향 실행체로 설계됨

## 구현 결과 (2026-09-27)

- `investment_validation_loop.py` 재구성 (19,675 bytes, lint OK)
- 스키마 확장: `opportunity_id` FK를 `decision_log`, `signal_outcome`, `paper_trade_log`에 추가
- `investment_opportunity`에 `analysis_result`, `trigger_reason`, `importance`, `decision_id`, `outcome_id`, `validated` 컬럼 추가
- `PaperExecutor`: BUY/SELL 모의 체결, cash 차감/추가, position avg_price 계산
- `ValidationLoop`: pending decision 자동 검증, `decision_price=NULL` 건은 SKIP 후 archived
- 전체 루프 실행 성공: 기회 감지 → 판단 → 체결 → 검증 완료
- 포트폴리오: 현금 $99,945,280, NVDA 300주 보유

## 패치 히스토리

- 최초 실행: `float(None)` TypeError 발생 → `decision_price` NULL 검증 추가
- cursor 이미 닫힘 오류: `validate_pending`에서 `continue` 전에 `self.conn.commit()` 호출 후 커서 사용 시도 → 커서 범위 밖에서 UPDATE 실행하도록 재배치