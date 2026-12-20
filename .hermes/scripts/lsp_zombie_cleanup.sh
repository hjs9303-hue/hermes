#!/usr/bin/env bash
# lsp_zombie_cleanup.sh — LSP/워커 좀비 프로세스 정리
set -euo pipefail
pkill -f "pyright" 2>/dev/null || true
pkill -f "yaml-language-server" 2>/dev/null || true
pkill -f "bash-language-server" 2>/dev/null || true
exit 0
