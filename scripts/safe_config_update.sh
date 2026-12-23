#!/usr/bin/env bash
# =============================================================================
# Safe Configuration Update Script for Hermes
# Generic script to safely update Hermes configuration with backup, baseline,
# verification, and automatic rollback on failure.
#
# Usage:
#   ./safe_config_update.sh --key memory.memory_char_limit --value 3300 --profiles jiwoo_hermes_bot,jiwoo_investing_bot
#   ./safe_config_update.sh --key model.provider --value nous --profiles all
#
# Features:
#   - Full profile backup (tar.gz) BEFORE any change (hermes config set applies immediately!)
#   - Baseline recording of the target configuration value and service status
#   - Automatic verification after change (YAML parse + runtime check)
#   - Automatic rollback on any failure (all-or-nothing)
#   - Key whitelist (unknown keys are BLOCKED, fail-closed)
#   - Detailed logging and verification steps
#
# NOTE: hermes config set has NO --dry-run / --write-to support — every set
#       applies IMMEDIATELY. There is no CLI dry-run. Use a SEPARATE test
#       profile for code-level dry testing, never assume a dry-run flag.
#
# Customization:
#   To adjust verification logic (e.g., add custom checks), edit the
#   "verify_profile" function below.
# =============================================================================

set -euo pipefail

# -------------------------- Defaults --------------------------
DRY_RUN_FLAG=""
WRITE_TO_SUPPORTED=0
START_TIME=$(date --iso-8601=seconds)
STAMP=$(date +%F_%H%M%S)
BASELINE_FILE=~/.hermes/baseline_${STAMP}.json
BACKUP_DIR=~/.hermes/backup/pre_config_change_$STAMP
PROFILES=()  # will be filled from --profiles argument
KEY=""
VALUE=""
DRY_RUN=false

# -------------------------- Helper Functions --------------------------

usage() {
    cat <<EOF
Usage: $0 --key <config_key> --value <value> --profiles <profile1,profile2,...> [--dry-run] [--help]

Options:
  --key         Configuration key to set (e.g., memory.memory_char_limit, model.provider)
  --value       Value to set for the key
  --profiles    Comma-separated list of profile names, or "all" for all profiles
  --help        Show this help message

Example:
  $0 --key memory.memory_char_limit --value 3300 --profiles jiwoo_hermes_bot,jiwoo_investing_bot
EOF
    exit 1
}

log() {
    echo "[$(date +'%H:%M:%S')] $*"
}

error() {
    echo "[$(date +'%H:%M:%S')] ERROR: $*" >&2
}

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --key)
            KEY="$2"
            shift 2
            ;;
        --value)
            VALUE="$2"
            shift 2
            ;;
        --profiles)
            IFS=',' read -ra PROFILES <<< "$2"
            shift 2
            ;;
        --dry-run)
            DRY_RUN=true
            shift
            ;;
        --help)
            usage
            ;;
        *)
            error "Unknown option: $1"
            usage
            ;;
    esac
done

# Validate required arguments
if [[ -z "$KEY" || -z "$VALUE" || ${#PROFILES[@]} -eq 0 ]]; then
    error "Missing required arguments: --key, --value, and --profiles are required"
    usage
fi

# If profiles includes "all", get all profile directories
if [[ " ${PROFILES[*]} " == *" all "* ]]; then
    mapfile -t PROFILES < <(ls -1 ~/.hermes/profiles/)
fi

# -------------------------- Helper Functions --------------------------

# Read a config value from a profile's config.yaml by parsing the YAML block
# directly (indentation-aware). This mirrors the runtime loader in
# hermes-agent/tools/memory_tool.py: load_on_disk_store() reads
#   mem_cfg = config.get("memory", {})
#   memory_char_limit = int(mem_cfg.get("memory_char_limit", 2200))
# so the SAME fallback (2200) must be replicated here for verification parity.
#
# NOTE (RC-0 fix): hermes config get does NOT exist; hermes config show does
# NOT emit memory_* keys. So we parse config.yaml directly — the real
# source of truth — instead of relying on a CLI that lies by omission.
get_config_value() {
    local profile=$1
    local key=$2          # expected dotted form, e.g. memory.memory_char_limit
    local config_file="/home/fred9303/.hermes/resources/config/bots.yaml"
    [[ -f "$config_file" ]] || { error "config file missing: $config_file"; return 1; }

    local leaf="${key##*.}"   # memory.memory_char_limit -> memory_char_limit
    # Parse the YAML block directly. Use -c (not heredoc) so it works inside $().
    python3 -c "
import sys, yaml
path, leaf = sys.argv[1], sys.argv[2]
cfg = yaml.safe_load(open(path)) or {}
mem = cfg.get('memory', {}) or {}
if not isinstance(mem, dict):
    mem = {}
defaults = {'memory_char_limit': 2200, 'user_char_limit': 1375}
if leaf in mem:
    print(mem[leaf])
elif leaf in defaults:
    print(defaults[leaf])
else:
    print('')
" "$config_file" "$leaf"
}

# Block unknown keys (RC-1 fix). Only schema-known dotted keys are allowed.
# hermes config set silently ignores unknown keys, so we must refuse them
# BEFORE attempting any change (fail-closed).
ALLOWED_KEYS=(
    "memory.memory_char_limit"
    "memory.user_char_limit"
    "model.provider"
    "model.default"
)
validate_key() {
    local k="$1"
    for a in "${ALLOWED_KEYS[@]}"; do
        [[ "$k" == "$a" ]] && return 0
    done
    error "UNKNOWN KEY BLOCKED: '$k' is not in the schema whitelist. Aborting (fail-closed)."
    error "Allowed keys: ${ALLOWED_KEYS[*]}"
    exit 1
}

# Set configuration value using hermes config set
# WARNING: hermes config set applies IMMEDIATELY (no --dry-run / --write-to).
# Backups must already exist before calling this.
set_config_value() {
    local profile=$1
    local key=$2
    local value=$3
    # KEY is already validated against the whitelist by the caller.
    local cmd=(hermes config set "$key" "$value" --profile "$profile")
    if [[ "$DRY_RUN" == true && -n "$DRY_RUN_FLAG" ]]; then
        cmd+=("$DRY_RUN_FLAG")
    elif [[ $WRITE_TO_SUPPORTED -eq 1 ]]; then
        local TMP_CFG
        TMP_CFG=$(mktemp)
        cmd+=("--write-to" "$TMP_CFG")
        "${cmd[@]}"
        # For write-to, we don't actually apply; we'll handle verification separately
        rm -f "$TMP_CFG"
        return 0
    else
        "${cmd[@]}"
    fi
}

# Verify a profile after change
verify_profile() {
    local profile=$1
    local key=$2
    local expected_value=$3
    local start_time=$4

    log "Verifying profile: $profile"

    # Check service status if service unit exists
    if systemctl --user list-unit-files | grep -q "^${profile}\\.service"; then
        local active
        active=$(systemctl --user is-active "${profile}.service" 2>/dev/null || echo "inactive")
        if [[ "$active" != "active" ]]; then
            error "Service not active: $profile (state: $active)"
            return 1
        fi
        if systemctl --user is-failed "${profile}.service" 2>/dev/null; then
            error "Service in failed state: $profile"
            return 1
        fi
        local substate
        substate=$(systemctl show -p SubState --value "${profile}.service" 2>/dev/null || echo "unknown")
        if [[ "$substate" != "running" ]]; then
            error "Service substate not running: $profile ($substate)"
            return 1
        fi
    else
        log "Service unit not found for $profile, skipping service checks"
    fi

    # Check logs for errors since start_time
    if journalctl --user -u "${profile}.service" --since "$start_time" 2>/dev/null \
       | grep -Ei "error|fail|critical|panic|exception|traceback|oomkilled"; then
        error "Log error detected since $start_time for $profile"
        return 1
    fi

    # Check the configuration value
    local current_val
    current_val=$(get_config_value "$profile" "$key")
    if [[ "$current_val" != "$expected_value" ]]; then
        error "Configuration mismatch for $profile: expected $key=$expected_value, got $key=$current_val"
        return 1
    fi

    return 0
}

# Rollback a profile from backup
rollback_profile() {
    local profile=$1
    log "Rolling back profile: $profile"
    # 1) Remove current profile directory
    rm -rf ~/.hermes/profiles/"$profile"
    # 2) Restore from backup
    tar -xzf "$BACKUP_DIR/${profile}_profile.tar.gz" -C ~/.hermes/profiles
    # 3) Restart service if it exists
    if systemctl --user list-unit-files | grep -q "^${profile}\\.service"; then
        systemctl --user restart "${profile}.service"
    else
        log "Service unit not found for $profile, skipping restart"
    fi
}

# -------------------------- Main Script --------------------------

# RC-1 fix: validate the key against the whitelist BEFORE anything else.
validate_key "$KEY"

log "Starting safe configuration update"
log "Key: $KEY, Value: $VALUE"
log "Profiles: ${PROFILES[*]}"
if [[ "$DRY_RUN" == true ]]; then
    log "Dry run mode: ON"
fi

# NOTE (RC-0 fix): hermes config set has NO --dry-run / --write-to support
# (confirmed by `hermes config set --help` -> only [key] [value] and -h).
# Therefore set ALWAYS applies immediately. We do NOT claim dry-run support.
DRY_RUN_FLAG=""
WRITE_TO_SUPPORTED=0
log "WARNING: hermes config set applies IMMEDIATELY — backups must precede every set."
log "No --dry-run / --write-to support; use a separate test profile for code-level dry testing."

# Create backup directory
mkdir -p "$BACKUP_DIR"
log "Backup directory: $BACKUP_DIR"

# Step 1: Backup profiles
log "Backing up profiles..."
for p in "${PROFILES[@]}"; do
    if [[ -d "$HOME/.hermes/profiles/$p" ]]; then
        tar -czf "$BACKUP_DIR/${p}_profile.tar.gz" -C "$HOME/.hermes/profiles" "$p"
        log "Backed up $p"
    else
        error "Profile directory not found: $p"
        exit 1
    fi
done

# Step 2: Baseline recording
log "Recording baseline..."
declare -A BASELINE   # key = "<metric>.<profile>"
for p in "${PROFILES[@]}"; do
    BASELINE["mem,$p"]=$(get_config_value "$p" "$KEY")
    if systemctl --user list-unit-files | grep -q "^${p}\\.service"; then
        BASELINE["act,$p"]=$(systemctl --user is-active "$p.service")
    else
        BASELINE["act,$p"]="N/A"
    fi
done
# Save baseline as JSON
first=1
{
    echo "{"
    for k in "${!BASELINE[@]}"; do
        [[ $first -eq 1 ]] && first=0 || echo ","
        printf '"%s": "%s"' "$k" "${BASELINE[$k]}"
    done
    echo
    echo "}"
} > "$BASELINE_FILE"
log "Baseline saved to $BASELINE_FILE"

# Step 3: Main loop (apply change)
log "Applying configuration change..."
PATCHED=()
FAILED=()
for p in "${PROFILES[@]}"; do
    log "Processing profile: $p"
    # Dry-run or pre-check
    if [[ -n "$DRY_RUN_FLAG" ]]; then
        if ! hermes config set "$KEY" "$VALUE" --profile "$p" $DRY_RUN_FLAG; then
            error "Dry-run failed for $p"
            FAILED+=("$p")
            continue
        fi
    else
        if [[ $WRITE_TO_SUPPORTED -eq 1 ]]; then
            TMP_CFG=$(mktemp)
            hermes config set "$KEY" "$VALUE" --profile "$p" --write-to "$TMP_CFG"
            ORIG_VAL=$(get_config_value "$p" "$KEY")
            if [[ "$ORIG_VAL" == "$VALUE" ]]; then
                log "Already set to $VALUE for $p, no change needed"
            elif [[ -n "$ORIG_VAL" && "$ORIG_VAL" != "$VALUE" ]]; then
                error "Current value differs from target: $ORIG_VAL vs $VALUE for $p"
                FAILED+=("$p")
                rm -f "$TMP_CFG"
                continue
            fi
            rm -f "$TMP_CFG"
        else
            : # no pre-check; will apply and verify below
        fi
    fi

    # Apply change
    if ! hermes config set "$KEY" "$VALUE" --profile "$p"; then
        error "Failed to apply configuration for $p"
        FAILED+=("$p")
        continue
    fi

    # Immediate verification
    if ! verify_profile "$p" "$KEY" "$VALUE" "$START_TIME"; then
        error "Immediate verification failed for $p"
        FAILED+=("$p")
        continue
    fi

    # Wait 20 seconds for delayed issues
    log "Waiting 20 seconds for observation..."
    sleep 20

    # Re-verification after wait
    if ! verify_profile "$p" "$KEY" "$VALUE" "$START_TIME"; then
        error "Re-verification after wait failed for $p"
        FAILED+=("$p")
        continue
    fi

    log "Successfully processed $p"
    PATCHED+=("$p")
done

# Step 4: Handle failures (rollback all if any failed)
if [[ ${#FAILED[@]} -gt 0 ]]; then
    error "Failed profiles: ${FAILED[*]}"
    echo "Rolling back all profiles (successful and failed)..."
    ROLLBACK_TARGETS=("${PATCHED[@]}" "${FAILED[@]}")
    for p in "${ROLLBACK_TARGETS[@]}"; do
        rollback_profile "$p"
    done
    # Verify rollback
    log "Verifying rollback..."
    for p in "${ROLLBACK_TARGETS[@]}"; do
        CURRENT_VAL=$(get_config_value "$p" "$KEY")
        if [[ "$CURRENT_VAL" != "${BASELINE[\"mem,$p\"]}" ]]; then
            error "Rollback verification failed for $p: expected ${BASELINE[\"mem,$p\"]}, got $CURRENT_VAL"
        else
            log "Rollback verified for $p"
        fi
    done
    exit 1
fi

# Step 5: Final system verification (optional)
log "Running final system verification..."
if ! hermes skill run hermes-system-verification 2>/dev/null; then
    log "Warning: system verification exited with non-zero (manual check advised)"
fi

log "All profiles processed successfully. Backup retained at $BACKUP_DIR"
exit 0