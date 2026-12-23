#!/usr/bin/env bash
# N100 Disaster Recovery Master Script (DRY-RUN DEFAULT — never mutates without --execute)
set -euo pipefail
MODE="${1:---dry-run}"
H="${HOME}/.hermes"

echo "[DR] mode=${MODE} home=${H}"
for f in "state/zero_core.json" "state/scan_registry.json" "state/llm_router.json" "state/tools_registry.json" "config/providers.yaml" "config/llm-proxy.env"; do
  if [ -f "${H}/${f}" ]; then
    echo "  [OK] ${f}"
  else
    echo "  [MISSING] ${f}"
  fi
done
echo "  [CHECK] systemd --user active timers: $(systemctl --user list-timers --no-pager --no-legend 2>/dev/null | wc -l)"
echo "  [CHECK] docker running containers: $(docker ps -q 2>/dev/null | wc -l)"
echo "  [CHECK] NAS mounts: 10tb=$(mountpoint -q /mnt/nas_10tb && echo YES || echo NO) 4tb=$(mountpoint -q /mnt/nas_4tb && echo YES || echo NO)"
if [ "${MODE}" = "--dry-run" ]; then
  echo "[DR] dry-run complete (no changes made). See docs/DR_MASTER_MANUAL.md for 30-min restore steps."
  exit 0
fi
echo "[DR] execute mode intentionally gated — follow docs/DR_MASTER_MANUAL.md step by step."
exit 0
