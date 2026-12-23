# 2026-11-19 투자 검증 루프 탭 추가 세션 기록

## 배경
- 3순위 추천: 투자 워크플로 통합 대시보드 (모닝 브리핑·전략 브리핑·차트·교재 원클릭)
- 투자연구소 탭에 **검증 루프** 서브탭 추가로 Judgment → Execution → Outcome → Knowledge 4단계 파이프라인 가시화

## 구현 내용

### 1. 백엔드 API (이미 존재: `server.py` line 3858)
```python
def serve_validation_loop(self, query: dict):
    from scripts.investment.investment_validation_loop import get_recent_opportunities, get_recent_trades, get_recent_lessons
    period = query.get("period", ["1m"])[0]
    # 기회: investment_opportunity 테이블 (trigger_type, price_at_detection, decision_id 등)
    # 주문: paper_trade_log 테이블 (status, fill_price, pnl, validated 등)
    # 교훈: validation_lessons 테이블 (ticker, signal_direction, pnl_1d_pct, is_correct 등)
```

### 2. 프론트엔드 UI 추가 (`index.html`)

#### 투자연구소 탭 서브탭바에 버튼 추가
```html
<button id="subtab-btn-validation" onclick="switchInvestSubTab('validation', this)">⚖️ 검증 루프</button>
```

#### 서브탭 섹션 HTML (`invest-subview-validation`)
- **기간 선택 드롭다운**: 1주/1개월/3개월/6개월/1년
- **요약 카드 4개**: 탐지된 기회 / 실행된 주문 / 검증 완료 / 축적된 교훈 (색상 코드)
- **4단계 상세 패널** (그리드 4열):
  1. 판단 — 투자 기회 (티커, 방향, 진입/손절/목표가, 신뢰도, 근거)
  2. 실행 — 모의 주문 체결 (티커, 매수/매도, 수량, 체결가, 상태, 시간)
  3. 결과 — 검증 대기/완료 (티커, 검증 상태, 진입/청산가, 수익률, R:R, 결과 노트)
  4. 지식 — 검증 교훈 (제목, 카테고리, 내용, 적용 횟수, 최종 업데이트)

#### JavaScript 함수 추가
- `loadValidationLoop()`: 기간 파라미터 포함 API 호출 → 4단계 데이터 렌더링
- `switchInvestSubTab()` 확장: validation 서브탭 처리 추가

## 테스트 결과

### 검증 루프 API 응답 (최근 1개월)
```json
{
  "status": "success",
  "period": "1m",
  "summary": {
    "total_opportunities": 1782,
    "total_trades": 8,
    "executed_trades": 0,
    "validated_trades": 0,
    "pending_validation": 8,
    "execution_rate": 0.4,
    "completion_rate": 0.0,
    "validation_rate": 0
  },
  "opportunities": [...],  // 20건 (QQQ, SPY, BTC, ETH, TSLA, GOOGL, MSFT, AAPL, NVDA, 한국 종목)
  "recent_trades": [...],  // 8건 모두 OPEN 상태 (GOOGL, MSFT, AAPL, NVDA, 035720.KS, 035420.KS, 000660.KS, 005930.KS)
  "validated_trades": [],
  "pending_trades": [...], // 8건 동일
  "lessons": [...]  // 10건 (GOOGL -17.5%, NVDA -30.6% 중복 9건)
}
```

## 핵심 병목 발견
- **실행률 0.4%**: 1,782개 기회 중 8건만 주문 실행
- **완료율 0%**: 실행된 8건 모두 OPEN 상태 → 청산/검증 불가
- **교훈 품질**: NVDA -30.6% 중복 9건 → 중복 제거/집계 로직 필요

## 주요 학습사항

1. **데이터 스키마 불일치**: API 응답 키(`opportunities`, `recent_trades`, `pending_trades`, `lessons`)와 프론트엔드 렌더링 기대 키가 정확히 매핑되어야 함
2. **기간 파라미터 전달**: `?period=1m` 쿼리 스트링으로 백엔드에 전달
3. **빈 상태 처리**: `validated_trades`가 빈 배열일 때 UI가 "데이터 로드 중..."에서 멈추지 않도록 기본 메시지 필요
4. **중복 교훈 데이터**: 같은 종목/시그널이 여러 번 저장되는 문제 → `investment_validation_loop` 수집 로직에서 중복 제거 필요

## 다음 단계 (권장)

1. **중복 교훈 집계**: `validation_lessons` 테이블에서 ticker+signal_direction 기준 최신 1건만 유지하거나 집계 뷰 생성
2. **청산 트리거**: 모의 주문 자동 청산 로직(목표가/손절가 도달 시) 추가 → 검증 루프 순환 가능하게
3. **실행률 개선**: 기회 탐지 후 자동 주문 실행 파이프라인 연결 (현재는 수동/반자동)
4. **트렌드 차트**: 기간별 실행률/완료률/수익률 추이 시계열 그래프 추가
5. **알림 연동**: 검증 완료/손실 초과 시 텔레그램 알림