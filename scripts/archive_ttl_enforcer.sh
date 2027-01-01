#!/usr/bin/env bash
# archive-ttl-enforcer: archive TTL policy enforcement
# 270101: TTL_ENFORCER_SAFE_V1 default 0 — archive TTL auto-delete re-enabled (rollback: TTL_ENFORCER_SAFE_V1=1)
# Policy: 2026-08-15
set -euo pipefail
HERMES_HOME="${HERMES_HOME:-/home/fred9303/.hermes}"
ARCHIVE_DIR="$HERMES_HOME/archive"
RETENTION_DAYS="${ARCHIVE_TTL_DAYS:-30}"
SNAPSHOT_RETENTION_DAYS="${ARCHIVE_SNAPSHOT_TTL_DAYS:-365}"
LOG_TAG="archive-ttl-enforcer"
TTL_PREVIEW=1
case "${DRY_RUN+x}:${DRY_RUN-}:${TTL_ENFORCER_SAFE_V1:-0}" in
  x:0:*|::0) TTL_PREVIEW=0 ;;
esac

log() {
  echo "[$LOG_TAG] $*"
}

# TTL enforcement for dated operational backups (YYYYMMDD or YYYY-MM-DD prefix)
enforce_dated_ttl() {
  local dir
  local now
  now=$(date +%s)
  while IFS= read -r dir; do
    [ -d "$dir" ] || continue
    local name
    name=$(basename "$dir")
    # Extract date from name like *_YYYYMMDD or *_YYYYMMDD_HHMMSS
    local d
    d=$(echo "$name" | grep -oE '[0-9]{8}' | head -1 || true)
    if [ -z "$d" ]; then
      continue
    fi
    local dir_ts
    dir_ts=$(date -d "$d" +%s 2>/dev/null || date -d "${d:0:4}-${d:4:2}-${d:6:2}" +%s 2>/dev/null || true)
    if [ -z "$dir_ts" ]; then
      continue
    fi
    local age_days
    age_days=$(( (now - dir_ts) / 86400 ))
    if [ "$age_days" -gt "$RETENTION_DAYS" ]; then
      log "Expiring: $dir (${age_days}d > ${RETENTION_DAYS}d)"
      if [ "$TTL_PREVIEW" = 0 ]; then rm -rf -- "$dir"; fi
    fi
  done < <(find "$ARCHIVE_DIR" -maxdepth 1 -mindepth 1 -type d ! -name 'snapshots-skills-*' ! -name 'legacy_state_files_*' ! -name 'backups' ! -name 'misc' ! -name '.quarantine_*' 2>/dev/null)
}

# Snapshot retention: keep one per month, expire older
enforce_snapshot_ttl() {
  local dir
  local now
  now=$(date +%s)
  while IFS= read -r dir; do
    [ -d "$dir" ] || continue
    local name
    name=$(basename "$dir")
    local d
    d=$(echo "$name" | grep -oE '[0-9]{8}' | head -1 || true)
    if [ -z "$d" ]; then
      continue
    fi
    local dir_ts
    dir_ts=$(date -d "$d" +%s 2>/dev/null || date -d "${d:0:4}-${d:4:2}-${d:6:2}" +%s 2>/dev/null || true)
    if [ -z "$dir_ts" ]; then
      continue
    fi
    local age_days
    age_days=$(( (now - dir_ts) / 86400 ))
    if [ "$age_days" -gt "$SNAPSHOT_RETENTION_DAYS" ]; then
      log "Expiring snapshot: $dir (${age_days}d > ${SNAPSHOT_RETENTION_DAYS}d)"
      if [ "$TTL_PREVIEW" = 0 ]; then rm -rf -- "$dir"; fi
    fi
  done < <(find "$ARCHIVE_DIR" -maxdepth 1 -mindepth 1 -type d \( -name 'snapshots-skills-*' -o -name 'legacy_state_files_*' \) 2>/dev/null)
}

enforce_evolution_runtime_ttl() {
  # evolution snapshot/run retention has a separate filename-aware cleaner.
  # Keep this call behind the existing weekly timer entrypoint so there is
  # one operational trigger and no second scheduler definition.
  if [ "$TTL_PREVIEW" = 1 ]; then
    log "Dry run: skipping evolution runtime cleaner"
    return 0
  fi
  local cleaner="$HERMES_HOME/scripts/snapshot_retention.py"
  if [ -f "$cleaner" ]; then
    log "Applying evolution runtime retention"
    /usr/bin/python3 "$cleaner"
  else
    log "Evolution runtime cleaner missing: $cleaner"
  fi
}

log "Starting archive TTL enforcement (preview=$TTL_PREVIEW)"
log "Retention: ${RETENTION_DAYS}d operational, ${SNAPSHOT_RETENTION_DAYS}d snapshots"
enforce_dated_ttl
enforce_snapshot_ttl
enforce_evolution_runtime_ttl
log "Archive TTL enforcement complete"
