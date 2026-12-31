#!/bin/bash
# k173 (2026-12-31): jiwoo_hermes_bot 프로필 아카이브(02:22)로 옛 경로가 사라져 정본 runner 로 교체.
# 원본 백업: /home/fred9303/.hermes/backups/k173_run_telegram_bridge_fix_20261231/
exec /home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/knowledge_base/telegram_knowledge_bridge_runner.py "$@"
