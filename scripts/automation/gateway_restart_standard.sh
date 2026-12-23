#!/bin/bash
# gateway restart 표준화: 409 방지, full stop + cooldown + 단독 기동
# 사용법: ./gateway_restart_standard.sh [cooldown_seconds]
COOLDOWN="${1:-600}"
echo "=== Gateway 표준 재시작 ==="
echo "1. Gateway 정지..."
systemctl --user stop hermes-gateway.service 2>/dev/null || true
sleep 5
echo "2. Lock/PID 정리..."
rm -f /home/fred9303/.hermes/gateway.pid /home/fred9303/.hermes/gateway.lock 2>/dev/null || true
sleep 2
echo "3. 쿨다운 ${COOLDOWN}초 대기..."
sleep "$COOLDOWN"
echo "4. Gateway 단독 기동..."
systemctl --user start hermes-gateway.service
sleep 10
echo "5. getUpdates probe..."
/home/fred9303/.hermes/scripts/automation/telegram_inbound_probe.sh
PROBE_RESULT=$?
echo "6. worker 기동..."
systemctl --user start bot-worker.service 2>/dev/null || true
echo "완료. probe=$PROBE_RESULT"
exit $PROBE_RESULT
