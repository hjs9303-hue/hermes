#!/usr/bin/env bash
set -euo pipefail
cd /home/fred9303/.hermes
export HERMES_HOME=/home/fred9303/.hermes

# 5435 정본에서 접속정보를 읽어 환경변수로 주입
set -a
source /home/fred9303/.hermes/runtime/config/db5435.env
set +a

# YouTube 브릿지에서 사용하는 DATABASE_URL과 동일한 형태로 조립
if [ -n "${DB_PASSWORD:-}" ]; then
  export YOUTUBE_POSTGRES_URL="postgresql://${DB_USER}:***@${DB_HOST}:${DB_PORT}/${DB_NAME}"
else
  export YOUTUBE_POSTGRES_URL="postgresql://${DB_USER}@${DB_HOST}:${DB_PORT}/${DB_NAME}"
fi

# YouTube 자동 처리 시작
python3 services/youtube/youtube_worker.py --video_id "E2E5435TSTS" --transcript "E2E automation transcript" --summary "E2E automation summary" --title "E2E Automation Test" >/tmp/youtube_auto_run.log 2>&1 || true
python3 scripts/knowledge_base/youtube_knowledge_bridge.py --video-id "E2E5435TSTS" >>/tmp/youtube_auto_run.log 2>&1 || true
