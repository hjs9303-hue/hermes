#!/usr/bin/env bash
set -a
# 5434 operational DB env
while IFS= read -r line; do
  case "$line" in
    '#'*|'') ;;
    DB_HOST=*|DB_PORT=*|DB_NAME=*|DB_USER=*|DB_PASSWORD=*) eval "$line" ;;
  esac
done < /home/fred9303/.hermes/runtime/config/db5434.env
# 5435/common secrets: only LLM keys
while IFS= read -r line; do
  case "$line" in
    '#'*|'') ;;
    NVIDIA_API_KEY=*|NVIDIA_API_KEY=*) eval "$line" ;;
    HERMES_NOUS_KEYS=*) eval "$line" ;;
  esac
done < /home/fred9303/.hermes/runtime/secrets/common.env
export HOME=/home/fred9303
export HERMES_HOME=/home/fred9303/.hermes
exec /home/fred9303/.hermes/hermes-agent/.venv/bin/python3 /home/fred9303/.hermes/scripts/knowledge_base/pipeline_meta_loop.py "$@"
