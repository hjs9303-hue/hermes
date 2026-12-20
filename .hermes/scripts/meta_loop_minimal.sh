#!/usr/bin/env bash
# DEPRECATED: 2026-08-25 meta-loop-minimal.service가 직접 python 진입점을 사용하도록 정리됨.
# 본 래퍼는 시스템d 환경변수 로딩 참고용으로만 남음.
set -a
source /home/fred9303/.hermes/runtime/config/news/.env 2>/dev/null || true
set +a

read -r BOT_TOKEN ADMIN_CHAT < <(
  /home/fred9303/.hermes/hermes-agent/.venv/bin/python3 -c "
import yaml, sys
p = '/home/fred9303/.hermes/resources/config/bots/jiwoo_hermes_bot.yaml'
with open(p, 'r', encoding='utf-8') as f:
    cfg = yaml.safe_load(f)
tg = cfg.get('telegram', {})
print(tg.get('bot_token', ''), tg.get('home_channel', ''))
" 2>/dev/null
)
if [ -n "$BOT_TOKEN" ]; then
  export TELEGRAM_BOT_TOKEN="$BOT_TOKEN"
fi
if [ -n "$ADMIN_CHAT" ]; then
  export TELEGRAM_ADMIN_CHAT_ID="$ADMIN_CHAT"
fi

exec /home/fred9303/.hermes/hermes-agent/.venv/bin/python3 /home/fred9303/.hermes/scripts/meta_loop_minimal.py "$@"
