#!/usr/bin/env bash
set -euo pipefail
DEST="/mnt/nas_10tb/hermes/05_야간백업"
mkdir -p "$DEST/local_queue" "$DEST/state" "$DEST/dashboard"
rsync -a --timeout=60 /home/fred9303/.hermes/local_queue/ "$DEST/local_queue/"
rsync -a --timeout=60 /home/fred9303/.hermes/state/ "$DEST/state/"
rsync -a --timeout=60 /home/fred9303/.hermes/services/runtime/dashboard/ "$DEST/dashboard/"
echo "NAS_NIGHTLY_RSYNC_OK $(date -Iseconds)"

# restic encrypted snapshot before NAS rsync
RESTIC_PASSWORD_FILE=/home/fred9303/.hermes/state/.restic_key RESTIC_REPOSITORY=/home/fred9303/.hermes/state/restic_repo /home/fred9303/.local/bin/restic backup /home/fred9303/.hermes/scripts /home/fred9303/.hermes/state/error_immunity.json >/dev/null 2>&1 || true

RESTIC_PASSWORD_FILE=/home/fred9303/.hermes/state/.restic_key RESTIC_REPOSITORY=/home/fred9303/.hermes/state/restic_repo /home/fred9303/.local/bin/restic forget --keep-daily 7 --keep-weekly 4 --prune >/dev/null 2>&1 || true
