#!/usr/bin/env bash
set -uo pipefail
# 세션 정리 프로토콜: runner_cycle.py 실행
# 공유 세션 라이브러리에서 프로파일/HERMES_HOME을 정확히 계산한다.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
HERMES_HOME="$(cd "$SCRIPT_DIR/.." && pwd -P)"
# shellcheck disable=SC1090
source "$HERMES_HOME/shared/scripts/session_lib.sh"
RESOLVED_HOME="$(resolve_hermes_home "${HERMES_HOME:-$HOME/.hermes}")"
RESOLVED_PROFILE="$(resolve_profile "$RESOLVED_HOME" "${HERMES_PROFILE:-jiwoo_hermes_bot}")"
PROFILE="$RESOLVED_HOME/profiles/$RESOLVED_PROFILE"
# HERMES_PROFILE is a profile name in Python components.  Keep the absolute
# path local for file lookup, otherwise downstream steps build duplicated
# paths such as profiles/<name>/profiles/<name>/...
export HERMES_PROFILE="$RESOLVED_PROFILE"
RUNNER="$PROFILE/scripts/runner_cycle.py"
if [ ! -f "$RUNNER" ]; then
  echo "ERROR: runner_cycle.py not found at $RUNNER"
  exit 1
fi
cd "$PROFILE" || exit 1
exec python3 "$RUNNER" --cycle=auto
