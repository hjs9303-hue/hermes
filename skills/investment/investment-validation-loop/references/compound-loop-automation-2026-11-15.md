# 2026-11-15 Compound Loop Automation Completion

## 세션 요약
투자 검증 루프(Investment Validation Loop)의 마지막 퍼즐인 **자동화된 복리 루프(판단→실행→결과→지식→판단)**가 완성되었습니다.

## 새로 추가된 3대 컴포넌트

### 1. Auto Executor (`scripts/investment/auto_executor.py`)
**역할**: Execution 단계 자동화 (판단 → 실행)
- `decision_log`에서 `execution_status='pending'`이고 `decision_price` 있는 것 조회
- `_should_execute()`로 슬리피지(기본 0.5%) / 신뢰도(기본 0.5) / 현재가 체크
- 조건 충족 시 `PaperExecutor.execute()`로 자동 주문
- dry-run 모드 지원 (시뮬레이션만)

```bash
python3 auto_executor.py --dry-run
# 총 대기: 6 | 실행됨: 0 | 건너뜀: 6 (슬리피지 초과) | 오류: 0
```

### 2. Pattern Miner (`scripts/investment/pattern_miner.py`)
**역할**: Reflection & Knowledge 단계 자동화 (결과 → 지식)
- `paper_trade_log` CLOSED + `decision_log` JOIN
- 패턴 키: `method:X|pattern:Y|regime:Z|kw:...` (reasoning에서 키워드 추출)
- 최소 3건 표본, 승률 65% 이상, 평균 수익 > 0만 `concepts`에 upsert (`domain='auto_pattern'`)

```bash
python3 pattern_miner.py --dry-run --days 60
# 분석 11건 | 패턴 1개: method:trend_following|pattern:golden_cross|regime:normal_volatility|kw:RSI
# 승률 100% | 평균 +25.96% | 종목: NVDA | 전략: trend_following
```

### 3. Knowledge Injection (`trading_strategy_engine.py::_inject_pattern_knowledge()`)
**역할**: Knowledge → Judgment 단계 자동화 (지식 → 판단)
- `concepts.auto_pattern`에서 티커 관련 패턴 조회
- 승률 65%+ / 샘플 3+ / 평균 수익 > 0인 패턴만 신뢰도 부스트 (+0.15 max)
- `supporting_patterns[]` 배열로 전략 출력에 포함

## 완료된 복리 루프 구조

```
1. 판단 (decision_log)
   ├── 기술적 분석 엔진 + 차트 러너
   └── 🧠 축적된 패턴 지식 자동 주입 (_inject_pattern_knowledge)
         ↓
2. 실행 (auto_executor.py)
   ├── pending 판단 실시간 가격 조회
   ├── 슬리피지/신뢰도 조건 체크 (_should_execute)
   └── 조건 충족 시 PaperExecutor로 자동 주문
         ↓
3. 결과 (paper_trade_log + signal_outcome)
   ├── TP/SL 자동 감지 및 청산 (ValidationLoop)
   └── 결과 데이터 축적
         ↓
4. 지식 (pattern_miner.py)
   ├── 완료 트레이드 분석 (30/60/90일)
   ├── 패턴 키 생성 (method|pattern|regime|keywords)
   └── concepts.auto_pattern 도메인에 업서트
         ↓
5. 다시 1번으로 (지식 → 판단) 🔄
```

## 사용자 선호: 수동 제어 (Critical)

> **사용자 지시: "자동매매는 꺼줘"**

### 구현 영향
- 크론/시스템드 등록 **안 함** (사용자가 직접 칠 때만 실행)
- 대시보드에 ON/OFF 버튼 **없음**
- 매 실행 명시적 명령 필요:
  - `python3 auto_executor.py --dry-run` / `python3 auto_executor.py`
  - `python3 pattern_miner.py --dry-run --days 60`

### Pitfall 방지
**절대 추가하지 말 것** (사용자 명시적 번복 전):
- 크론 등록 (`*/10 * * * * auto_executor.py`)
- systemd 서비스 (`hermes-auto-executor.service`)
- 대시보드 자동 실행 토글 버튼

## 안전장치 (자동화 되어도 작동)
1. **슬리피지 제한** (기본 0.5%) — 시장가 주문으로 비싸게 사는 것 방지
2. **최소 신뢰도** (기본 0.5) — 확신이 낮은 판단은 실행 안 함
3. **현재가 조회 실패 시 차단** — 데이터 없으면 실행 안 함
4. **드라이런 모드** — 실제 주문 전 시뮬레이션 검증
5. **패턴 필터** — 승률 65% 미만 / 샘플 3건 미만 / 평균 수익 ≤ 0 은 지식 저장 안 함

## 디스크 증가량
- Pattern miner: 개념당 ~2KB (기존 concepts 테이블 업서트)
- Auto executor: trade_log 행만 추가 (기존 스키마)
- **월 예상 증가: ~2 MB** (이전 백업 폭주 26GB와 무관)

## 남은 작업 (선택)
- Cron 등록 (사용자 승인 시)
- 대시보드 API 엔드포인트 (`/api/investment/auto-executor`, `/api/investment/pattern-miner`)
- E2E 테스트 시나리오