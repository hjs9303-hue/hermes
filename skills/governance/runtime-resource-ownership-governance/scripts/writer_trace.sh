#!/usr/bin/env bash
set -euo pipefail

PID="${1:?usage: writer_trace.sh <PID>}"

echo "=== PID ${PID} ==="
echo "cmdline:"
tr '\0' ' ' < "/proc/${PID}/cmdline" 2>/dev/null || true
echo
echo "environ:"
tr '\0' '\n' < "/proc/${PID}/environ" 2>/dev/null | grep -E "^(HERMES_HOME|HOME|XDG_STATE_HOME|PATH)=" || true
echo
echo "cwd:"
readlink "/proc/${PID}/cwd" 2>/dev/null || true
echo
echo "fd trace:"
ls -la "/proc/${PID}/fd" 2>/dev/null | grep -E "(gateway_state|gateway.lock|gateway.pid|state.db)" || true
echo
echo "process start time:"
awk '{print $22}' "/proc/${PID}/stat" 2>/dev/null || true
