#!/bin/bash
# ensure_reality_gate_timer.sh
# 목적: hermes-reality-gate-refresh timer가 어떤 환경에서도 살아있도록 보장.
# 재발 방지: 시스템 리셋, 프로필 복원, 새 머신에서도 자동 활성화.
# cron에서 매일 1회 실행되도록 등록 권장.

set -euo pipefail

SERVICE_FILE="/home/fred9303/.config/systemd/user/hermes-reality-gate-refresh.service"
TIMER_FILE="/home/fred9303/.config/systemd/user/hermes-reality-gate-refresh.timer"

# 1) service unit이 없으면 생성
if [ ! -f "$SERVICE_FILE" ]; then
    mkdir -p "$(dirname "$SERVICE_FILE")"
    cat > "$SERVICE_FILE" <<'UNIT'
[Unit]
Description=Hermes Reality Gate Refresh (evidence freshness)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/env python3 /home/fred9303/.hermes/scripts/reality_gate.py
WorkingDirectory=/home/fred9303/.hermes
Environment=HOME=/home/fred9303
StandardOutput=journal
StandardError=journal
TimeoutStopSec=30
UNIT
    echo "service 파일 생성됨"
fi

# 2) timer unit이 없으면 생성
if [ ! -f "$TIMER_FILE" ]; then
    cat > "$TIMER_FILE" <<'UNIT'
[Unit]
Description=Refresh Reality Gate evidence every 5 minutes
After=network.target

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Persistent=true
Unit=hermes-reality-gate-refresh.service

[Install]
WantedBy=timers.target
UNIT
    echo "timer 파일 생성됨"
fi

# 3) systemd reload + enable
systemctl --user daemon-reload

# 4) timer가 inactive이면 enable + start
TIMER_STATE=$(systemctl --user is-active hermes-reality-gate-refresh.timer 2>/dev/null || echo "inactive")
if [ "$TIMER_STATE" != "active" ] && [ "$TIMER_STATE" != "waiting" ]; then
    systemctl --user enable --now hermes-reality-gate-refresh.timer
    echo "timer 활성화 및 시작됨"
else
    echo "timer 이미 활성 상태 ($TIMER_STATE)"
fi

# 5) 마지막 reality_gate 갱신이 30분 이상 전이면 즉시 1회 실행
LATEST=$(ls -t /home/fred9303/.hermes/governance/evidence/runtime/*_reality_gate.yaml 2>/dev/null | head -1)
if [ -z "$LATEST" ]; then
    python3 /home/fred9303/.hermes/scripts/reality_gate.py
    echo "reality_gate 실행 (이전 evidence 없음)"
elif [ $(($(date +%s) - $(stat -c %Y "$LATEST"))) -gt 1800 ]; then
    python3 /home/fred9303/.hermes/scripts/reality_gate.py
    echo "reality_gate 실행 (evidence가 오래됨)"
fi

echo "OK"
