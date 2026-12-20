#!/bin/bash
# 용량 비대 방지 점검: 매일 기록, 기준 초과 시 경고 기록, 오래된 설치 찌꺼기만 정리
LOG="$HOME/.hermes/logs/capacity.log"
mkdir -p "$HOME/.hermes/logs"
{
echo "== $(date '+%F %T')"
df -h / /mnt/nas_10tb /mnt/nas_4tb 2>/dev/null | tail -n +2
for d in "$HOME/.hermes/tmp" "$HOME/.hermes/backups" "$HOME/db_backup" "$HOME/.hermes/runtime" "$HOME/.hermes/cache" "$HOME/.hermes/charts"; do
  [ -d "$d" ] && du -sh "$d" 2>/dev/null
done
# 경고 기준: 서버 80%, NAS 85%
for m in / /mnt/nas_10tb /mnt/nas_4tb; do
  pct=$(df --output=pcent "$m" 2>/dev/null | tail -1 | tr -dc '0-9')
  limit=80; [ "$m" = "/mnt/nas_4tb" ] && limit=75  # 261221 갈래C: 4TB 76% 무감시 -> 75% 경고
  if [ -n "$pct" ] && [ "$pct" -ge "$limit" ]; then echo "경고: $m 사용률 ${pct}% (기준 ${limit}%)"; fi
done
# 백업 쌓임 경고 (지우지 않음)
staging=$(ls "$HOME/.hermes/backups/staging"/*.tar.gz 2>/dev/null | wc -l)
[ "$staging" -gt 2 ] && echo "경고: 전체 백업 임시본 ${staging}개, 최신 2개만 남기는 정리 필요"
dumps=$(ls "$HOME/db_backup/operating_os"/*.dump 2>/dev/null | wc -l)
[ "$dumps" -gt 14 ] && echo "경고: 자료 백업 ${dumps}개, 오래된 것 정리 필요"
# 안전한 정리: 하루 넘은 설치 찌꺼기만
find "$HOME/.hermes/tmp" -maxdepth 1 -name 'pip-unpack-*' -mtime +1 -exec rm -rf {} + 2>/dev/null
echo "정리: 하루 넘은 설치 찌꺼기 제거 완료"
} >> "$LOG" 2>&1
# 기록 파일 상한: 최근 2000줄만
tail -n 2000 "$LOG" > "$LOG.tmp" && mv "$LOG.tmp" "$LOG"

# 261221 갈래C: 경고가 로그에만 남던 것을 팀버스 알림으로 연결 (하루 1회)
if grep -q "경고:" "$LOG" && tail -n 30 "$LOG" | grep -q "경고:"; then
  STATE="$HOME/.hermes/state/capacity_alert_state"
  TODAY=$(date +%F)
  if [ "$(cat "$STATE" 2>/dev/null)" != "$TODAY" ]; then
    WARN=$(tail -n 30 "$LOG" | grep "경고:" | head -3 | tr '\n' ' ')
    python3 "$HOME/.hermes/scripts/team_bus.py" send '#총괄' "[용량 경고] $WARN" --from muse_4 --kind wake >> "$LOG" 2>&1 \
      && echo "$TODAY" > "$STATE" && echo "용량 경고 알림 전송" >> "$LOG"
  fi
fi
