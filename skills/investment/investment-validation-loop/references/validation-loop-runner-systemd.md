# Validation Loop Runner — Systemd Service (2026-11-17)

## Service Overview
The **Validation Loop Runner** (`validation_loop_runner.py`) runs as a systemd service providing continuous background monitoring and validation for the investment loop.

## Service Definition

**File**: `/etc/systemd/system/hermes-validation-runner.service`

```ini
[Unit]
Description=Hermes Investment Validation Loop Runner
After=network.target postgresql.service
Wants=postgresql.service

[Service]
Type=simple
User=fred9303
WorkingDirectory=/home/fred9303
Environment=PYTHONPATH=/home/fred9303
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/investment/validation_loop_runner.py
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=hermes-validation-runner

MemoryMax=512M
CPUQuota=50%

[Install]
WantedBy=multi-user.target
```

## Management Commands

```bash
# Start
sudo systemctl start hermes-validation-runner.service

# Stop
sudo systemctl stop hermes-validation-runner.service

# Restart
sudo systemctl restart hermes-validation-runner.service

# Status
sudo systemctl status hermes-validation-runner.service

# Follow logs
journalctl -u hermes-validation-runner -f

# Enable at boot
sudo systemctl enable hermes-validation-runner.service
```

## What It Runs (4 Background Threads)

| Thread | Interval | Function |
|--------|----------|----------|
| **Scan** | 15min (market hours) / 1hr (after hours) | 13종목 감시 → 분석 → 기회 등록 → 판단 생성 |
| **TP/SL Check** | 30초 | 기존 포지션 실시간 감시 → 자동 청산 (TP/SL) |
| **Validation** | 1시간 | 미결 판단 검증 → 결과 기록 → signal_outcome 업데이트 |
| **Learning** | 주기적 | 완료 트레이드 분석 → 패턴 추출 → strategy_weights 업데이트 |

## Key Configuration (Runner Config)

```python
config = {
    "scan_interval_market_hours": 900,      # 15분
    "scan_interval_after_hours": 3600,      # 1시간
    "tp_sl_check_interval": 30,             # 30초
    "validation_interval": 3600,            # 1시간
    "rebalance_time": "06:00",              # 06:00 KST
    "watchlist": ["005930.KS", "000660.KS", "035420.KS", "035720.KS", 
                  "NVDA", "AAPL", "MSFT", "GOOGL", "TSLA", "AMZN", 
                  "BTC-USD", "SPY", "QQQ"],
    "min_confidence": 0.6,
    "max_positions": 10,
    "default_tp_pct": 10.0,
    "default_sl_pct": -5.0,
    "position_size_pct": 0.1,
    "auto_execute": True,   # 모니터링/자동청산은 자동, 신규 진입은 수동
    "auto_tp_sl": True,
    "auto_validate": True,
    "auto_learn": True
}
```

## Critical Distinction: Runner vs Auto-Executor

| | Validation Loop Runner | Auto Executor |
|---|---|---|
| **Purpose** | Monitoring, TP/SL, Validation, Learning | New decision execution |
| **Auto-trade** | Only closes existing positions (TP/SL) | Would open new positions |
| **User Preference** | ✅ Enabled (monitoring) | ❌ Disabled per "자동매매는 꺼줘" |
| **Deployment** | systemd service (always on) | CLI only (manual trigger) |

## Logs & Monitoring

```bash
# Real-time logs
journalctl -u hermes-validation-runner -f

# Last 50 lines
journalctl -u hermes-validation-runner -n 50

# Since boot
journalctl -u hermes-validation-runner -b

# Check if running
systemctl is-active hermes-validation-runner
```

## Verification Output (Typical Logs)

```
VALIDATION_LOOP_RUNNER: ValidationLoopRunner 초기화 완료
VALIDATION_LOOP_RUNNER: === Validation Loop Runner 시작 ===
VALIDATION_LOOP_RUNNER: 설정: watchlist=13개, auto_execute=True
VALIDATION_LOOP_RUNNER: 스캔 사이클 시작 (간격: 900초)
VALIDATION_LOOP_RUNNER: 모든 백그라운드 스레드 시작됨
VALIDATION_LOOP_RUNNER: Runner 실행 중... (Ctrl+C로 종료)
VALIDATION_LOOP_RUNNER: 다음 리밸런싱: 2026-11-18 06:00 (약 19.6시간 후)
VALIDATION_LOOP_RUNNER: 자동 체결: BUY 005930.KS 46.5503 @ $193,700.00
VALIDATION_LOOP_RUNNER: 자동 청산: NVDA SL(손절가) 도달 (-30.60%) PnL=-30.60%
VALIDATION_LOOP_RUNNER: 스캔 완료: {'scanned': 13, 'opportunities': 13, 'decisions': 13, 'trades': 8, 'errors': 0}
```

## Files
- **Runner Script**: `/home/fred9303/.hermes/scripts/investment/validation_loop_runner.py`
- **Service File**: `/etc/systemd/system/hermes-validation-runner.service`
- **Dashboard API**: `/api/investment/validation-loop` (visualizes runner state)