#!/usr/bin/env bash
# 바쁠 때는 건너뛰고 한가할 때만 돌기 (2026-12-11 muse 병목 개선)
LOAD1_INT=$(cut -d' ' -f1 /proc/loadavg | cut -d. -f1)
if [ "${LOAD1_INT:-0}" -gt 10 ]; then
  echo "news-consumer: 부하 ${LOAD1_INT} > 10, 이번 실행 건너뜀" >&2
  exit 0
fi
set -a
# 역할: db5434.env + common.env 읽어서 환경변수 구성, python 실행
# 5434 접속정보 정본: runtime/config/db5434.env
while IFS= read -r line; do
  case "$line" in
    '#'*|'') ;;
    DB_HOST=*|DB_PORT=*|DB_NAME=*|DB_USER=*|DB_PASSWORD=*) eval "$line" ;;
  esac
done < /home/fred9303/.hermes/runtime/config/db5434.env
# 5434 DATABASE_URL 구성
if [ -n "$DB_HOST" ] && [ -n "$DB_PORT" ] && [ -n "$DB_NAME" ] && [ -n "$DB_USER" ]; then
  if [ -n "$DB_PASSWORD" ]; then
    ENCODED_PASSWORD=$(python3 -c "import urllib.parse; print(urllib.parse.quote_plus('${DB_PASSWORD}'))")
    DATABASE_URL="postgresql://${DB_USER}:${ENCODED_PASSWORD}@${DB_HOST}:${DB_PORT}/${DB_NAME}"
  else
    DATABASE_URL="postgresql://${DB_USER}@${DB_HOST}:${DB_PORT}/${DB_NAME}"
  fi
  export DATABASE_URL
fi
# 5435 API 키 등: runtime/secrets/common.env
while IFS= read -r line; do
  case "$line" in
    '#'*|'') ;;
    NVIDIA_API_KEY=*|NVIDIA_API_KEY=*) eval "export $line" ;;
    HERMES_NOUS_KEYS=*) eval "export $line" ;;
  esac
done < /home/fred9303/.hermes/runtime/secrets/common.env

export PYTHONPATH="/home/fred9303:/home/fred9303/.hermes/libs:/home/fred9303/.hermes/scripts/knowledge_base:/home/fred9303/.hermes/services:${PYTHONPATH:-}"

# Queue claims are atomic in news_consumer_v2, so independent processes safely
# increase throughput.  Keep one worker for RETRY so failed/repair work cannot
# starve LIVE news.  Override with NEWS_CONSUMER_WORKERS for operations.
WORKERS="${NEWS_CONSUMER_WORKERS:-4}"
export WORKERS
case "$WORKERS" in
  ''|*[!0-9]*) echo "invalid NEWS_CONSUMER_WORKERS: $WORKERS" >&2; exit 2 ;;
esac
if [ "$WORKERS" -lt 1 ] || [ "$WORKERS" -gt 8 ]; then
  echo "NEWS_CONSUMER_WORKERS must be between 1 and 8" >&2
  exit 2
fi

# Stability-first autoscaling.  When the proxy reports cooldown or saturation,
# reduce consumers before they create more 503s.  Recovery returns to the
# configured ceiling on the next batch without touching the Telegram gateway.
AUTO_WORKERS=$(python3 - <<'PY'
import json
import os
import urllib.request

configured = int(os.environ.get("WORKERS", "4"))
try:
    with urllib.request.urlopen("http://127.0.0.1:18081/health", timeout=2) as response:
        health = json.load(response)
    nvidia = health.get("nvidia", {})
    cooldown = int(nvidia.get("keys_in_cooldown", 0) or 0)
    in_flight = int(nvidia.get("in_flight", 0) or 0)
    if cooldown >= 4 or in_flight >= 12:
        print(max(2, configured // 2))
    elif cooldown >= 2 or in_flight >= 8:
        print(max(3, configured - 1))
    else:
        print(configured)
except Exception:
    print(configured)
PY
)
WORKERS="$AUTO_WORKERS"
export WORKERS

# RETRY lane sizing: the backlog is mostly RETRY/PARTIAL repair work, so more
# than one worker may hold that lane. LIVE still gets the rest, and if the LIVE
# queue is empty those workers exit immediately (no cost).
RETRY_WORKERS="${NEWS_CONSUMER_RETRY_WORKERS:-2}"
case "$RETRY_WORKERS" in ''|*[!0-9]*) RETRY_WORKERS=2 ;; esac
if [ "$RETRY_WORKERS" -lt 1 ]; then RETRY_WORKERS=1; fi
if [ "$RETRY_WORKERS" -ge "$WORKERS" ]; then RETRY_WORKERS=$((WORKERS - 1)); fi
if [ "$RETRY_WORKERS" -lt 1 ]; then RETRY_WORKERS=1; fi
export RETRY_WORKERS
echo "lanes: LIVE=$((WORKERS - RETRY_WORKERS)) RETRY=$RETRY_WORKERS (workers=$WORKERS)" >&2

pids=()
for worker in $(seq 1 "$WORKERS"); do
  lane="LIVE"
  if [ "$worker" -gt $((WORKERS - RETRY_WORKERS)) ]; then
    lane="RETRY"
  fi
  NEWS_CONSUMER_LANE="$lane" \
    /home/fred9303/.hermes/hermes-agent/.venv/bin/python3 \
    /home/fred9303/.hermes/libs/core/news_consumer_v2.py "$@" &
  pids+=("$!")
done

# 유닛 실패 판정은 '전 레인 실패'일 때만 (2026-12-15 키링1).
# 종전: 워커 하나만 exit 1 이어도 유닛이 failed 가 되어, RETRY 레인 1건 실패 +
# LIVE 레인 정상 처리 같은 정상 배치가 하루 100회 넘게 failed 로 기록되고
# OnFailure 텔레그램 알림(시간당 1회 스로틀)이 계속 나갔다.
# 워커별 exit 1 은 journal ERROR 로 그대로 남고, 여기서는 전원 실패만 유닛 실패로 올린다.
ok=0
fail=0
for pid in "${pids[@]}"; do
  if wait "$pid"; then
    ok=$((ok + 1))
  else
    fail=$((fail + 1))
  fi
done
if [ "$fail" -gt 0 ] && [ "$ok" -eq 0 ]; then
  echo "news-consumer: 모든 레인 실패 (fail=$fail) — 유닛 실패로 기록" >&2
  exit 1
fi
if [ "$fail" -gt 0 ]; then
  echo "news-consumer: 일부 레인만 실패 (ok=$ok fail=$fail) — 배치 자체는 진행됨, 유닛은 성공 처리" >&2
fi
exit 0
