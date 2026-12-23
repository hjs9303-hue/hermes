#!/usr/bin/env bash
set -euo pipefail
SRC="$HOME/.hermes/state/events.jsonl"
DST="/mnt/nas_10tb/hermes_mirror/events.jsonl"
if [ -f "$SRC" ] && [ -d "/mnt/nas_10tb" ]; then
  mkdir -p "$(dirname "$DST")"
  flock -n /tmp/hermes_nas_io.flock rsync -a --append-verify "$SRC" "$DST" || true
fi
