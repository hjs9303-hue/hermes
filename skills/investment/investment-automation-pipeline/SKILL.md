---
name: investment-automation-pipeline
description: "Investment automation with systemd socket activation: detect -> judge -> execute -> TP/SL -> validate -> learn."
trigger: ["When building or operating the end-to-end investment automation system that runs continuously in production"]
index_description: "Investment automation with systemd socket activation: detect -> judge -> execute -> TP/SL -> validate -> learn."
---

# Investment Automation Pipeline - 운영 가이드

## 아키텍처 개요

```
Investment Automation Pipeline (systemd service: hermes-validation-runner)
------------------------------------------------------------------

  [Scan Thread: 15분/1시간]          [TP/SL Thread: 30초]
       |                                    |
       v                                    v
  기회 감지 ------> 판단 생성 ------> 자동 체결
  (13종목)      (trading_strategy_engine)   (PaperExecutor)
       |                                    |
       v                                    v
  +----------------------------------------------------------+
  |  Validation Thread (1시간)    |  Rebalance Thread (매일 06:00) |
  |  - 미결 판단 검증              |  - 포트폴리오 리밸런싱           |
  |  - 패턴 학습 > strategy_weights|  - 현금 비중 조정              |
  +----------------------------------------------------------+
                                    |
                                    v
                          WebSocket Broadcast (대시보드 실시간)
```

## 핵심 컴포넌트

| 컴포넌트 | 파일 | 역할 |
|----------|------|------|
| **Runner** | validation_loop_runner.py | 메인 오케스트레이터, 4개 백그라운드 스레드 |
| **OpportunityDetector** | investment_validation_loop.py | 기회 등록/조회 |
| **InvestmentJudge** | investment_validation_loop.py | 판단 생성/저장 |
| **PaperExecutor** | investment_validation_loop.py | 모의 체결/TP/SL/포트폴리오 |
| **ValidationLoop** | investment_validation_loop.py | 검증/결과 기록 |

## 시스템드 배포 (포트 충돌 해결 핵심)

### Socket Activation 패턴
```ini
# /etc/systemd/system/hermes-validation-runner.socket
[Socket]
ListenStream=8082
ReusePort=yes
FreeBind=yes

# /etc/systemd/system/hermes-validation-runner.service
[Service]
Type=notify
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/investment/validation_loop_runner.py
Restart=always
RestartSec=10
```

### 코드에서 소켓 상속 처리
```python
def run_server():
    listen_fds = int(os.environ.get("LISTEN_FDS", "0"))
    if listen_fds > 0:
        # systemd 소켓 활성화: fd 3부터 상속받은 소켓 사용
        inherited_socket = sock_module.fromfd(3, sock_module.AF_INET, sock_module.SOCK_STREAM)
        inherited_socket.listen(128)
        # SocketInheritingServer로 바인딩
    else:
        # 일반 실행
```

**핵심**: `LISTEN_FDS` 환경변수로 systemd 소켓 활성화 감지, fd 3번부터 상속받은 소켓 사용으로 재시작 시 포트 충돌 완전 해결.

## 자동화 파이프라인 상세

### 1. 스캔 사이클 (scan_loop)
```python
# 간격: 장중 15분(900초), 장외 1시간(3600초)
for ticker in watchlist:
    analysis = get_analysis(ticker)  # trading_strategy_engine -> technical_analysis 폴백
    if confidence >= min_confidence and proposal != "HOLD":
        opp = detector.register(...)
        decision = judge.judge(...)
        if auto_execute:
            executor.execute(...)  # 자동 모의 체결
```

### 2. TP/SL 실시간 감시 (tp_sl_loop)
```python
# 30초마다 실행
closed = executor.check_and_trigger_sl_tp(
    default_tp_pct=10.0,   # +10% 익절
    default_sl_pct=-5.0    # -5% 손절
)
```

### 3. 검증/학습 (validation_loop)
```python
# 1시간마다 실행
validator.validate_pending(hours=24)  # 미결 판단 검증
runner.run_pattern_learning()         # 패턴 추출 -> strategy_weights 업데이트
```

### 4. 전략 가중치 학습 (pattern_learning)
```sql
-- strategy_weights 테이블
CREATE TABLE strategy_weights (
    strategy_id TEXT PRIMARY KEY,
    weight FLOAT DEFAULT 0.5,      # 0.1~1.0 범위
    win_rate FLOAT DEFAULT 0.0,
    avg_pnl FLOAT DEFAULT 0.0,
    sample_count INTEGER DEFAULT 0,
    updated_at TIMESTAMP DEFAULT NOW()
);

-- 가중치 계산: win_rate * 0.5 + (avg_pnl/100) * 0.5
-- 최소 3건 이상 시에만 업데이트
```

## 중요 수정 사항 (피트폴)

### Decimal/Float 곱셈 오류
```python
# ERROR: decimal.Decimal * float
position_value = cash * self.config.position_size_pct  # cash가 Decimal

# FIX: float 변환
cash = float(portfolio.get("cash", 0))
position_value = cash * self.config.position_size_pct
expected_stop = float(price) * (1 + self.config.default_sl_pct/100)
```
PostgreSQL NUMERIC 타입이 Python `decimal.Decimal`로 반환되므로 산술 연산 전 `float()` 변환 필수.

### 포트폴리오 현금 조회
```python
# paper_trade_log에서 현금 계산 시
cash = float(portfolio.get("cash", 0))  # Decimal -> float
positions = portfolio.get("positions", {})
```

## 2026-11-20 Stabilization: Chart Generation Pipeline & Ledger Integration

### Chart Generation Pipeline Fix
**Timeout fix**: `est_seconds=60` for chart generation (was 18s, too short for 4-chart + PDF)
**Ledger state mapping**: `completed`→`SUCCEEDED`, `failed`→`FAILED_FINAL` in `_finish_job`
**Dashboard normalization**: `SUCCEEDED`→`completed`, `FAILED_FINAL`→`failed` in `serve_action_jobs`
**Polling**: `pollWorkflowJob` with 5s interval until COMPLETED

### Chart Artifacts Structure
- 주봉/일봉/4H PNG + 10P PDF 리포트 in `~/.hermes/charts/{ticker}_*.png/.pdf`
- Artifact paths: `chart_delivery.chart_artifact_paths(ticker)` returns dict with paths

### Integration with Bot Health Monitoring
Chart generation jobs tracked via ledger with idempotency key `dashboard:{job_id}`
Job status polled via `/api/jobs/status?job_id={job_id}` with 5s interval
Completed jobs → chart artifacts immediately available via `/api/investment/charts-artifacts?ticker={ticker}`

## 설정 파라미터 (RunnerConfig)

| 파라미터 | 기본값 | 설명 |
|----------|--------|------|
| scan_interval_market_hours | 900 | 장중 스캔 간격(초) |
| scan_interval_after_hours | 3600 | 장외 스캔 간격(초) |
| tp_sl_check_interval | 30 | TP/SL 체크 간격(초) |
| validation_interval | 3600 | 검증/학습 간격(초) |
| rebalance_time | "06:00" | 일일 리밸런싱 시간 |
| watchlist | 13종목 | 감시 종목 리스트 |
| min_confidence | 0.60 | 최소 신뢰도 |
| max_positions | 10 | 최대 동시 포지션 |
| default_tp_pct | 10.0 | 기본 익절 % |
| default_sl_pct | -5.0 | 기본 손절 % |
| position_size_pct | 0.10 | 포지션당 계좌 비중 |
| auto_execute | True | 자동 체결 여부 |
| auto_tp_sl | True | 자동 TP/SL 여부 |
| auto_validate | True | 자동 검증 여부 |
| auto_learn | True | 자동 학습 여부 |

## 운영 명령어

```bash
# 서비스 상태 확인
sudo systemctl status hermes-validation-runner

# 로그 실시간 확인
sudo journalctl -u hermes-validation-runner -f

# 최근 50줄 로그
sudo journalctl -u hermes-validation-runner -n 50 --no-pager

# 재시작
sudo systemctl restart hermes-validation-runner

# 수동 실행 (디버깅)
cd /home/fred9303 && /home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/investment/validation_loop_runner.py
```

## 모니터링 포인트

| 지표 | 정상 범위 | 알림 임계값 |
|------|-----------|-------------|
| 스캔 사이클 완료 | 15분마다 | 30분 이상 미완료 |
| TP/SL 체크 | 30초마다 | 2분 이상 미실행 |
| 자동 체결 성공률 | > 90% | < 50% |
| 검증 완료 | 1시간마다 | 2시간 이상 미완료 |
| 메모리 사용량 | < 512MB | > 450MB |
| 에러 카운트 | 0 | > 5/시간 |