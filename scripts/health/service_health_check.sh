#!/usr/bin/env bash
set -euo pipefail
export HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
LOG="${HERMES_HOME}/runtime/logs/service_health_checker.log"
STREAK_DIR="${HERMES_HOME}/runtime/state/health_failure_streaks"
# A scheduled smoke result or a topology snapshot can be briefly stale while a
# dependent timer is completing.  Do not turn that single observation into a
# service failure (and a noisy notification); preserve it as a warning and
# escalate only when it survives consecutive health-check windows.
ADVISORY_FAILURE_THRESHOLD="${HEALTH_ADVISORY_FAILURE_THRESHOLD:-3}"
mkdir -p "$(dirname "$LOG")"
mkdir -p "$STREAK_DIR"
ts(){ date -u +"%Y-%m-%dT%H:%M:%SZ"; }
checks=0; passed=0; warnings=0; failed=0
check(){
  local name="$1"; local rc="$2"; local detail="${3:-}"
  checks=$((checks+1))
  if [ "$rc" -eq 0 ]; then
    passed=$((passed+1))
    echo "[$(ts)] OPERATIONAL_PASS $name ${detail}" >> "$LOG"
  else
    failed=$((failed+1))
    echo "[$(ts)] FAIL $name ${detail}" >> "$LOG"
  fi
}
check_advisory(){
  local name="$1"; local rc="$2"; local detail="${3:-}"
  local streak_file="${STREAK_DIR}/${name}"
  local previous=0 streak=0
  checks=$((checks+1))
  if [ "$rc" -eq 0 ]; then
    passed=$((passed+1))
    rm -f "$streak_file"
    echo "[$(ts)] OPERATIONAL_PASS $name ${detail}" >> "$LOG"
    return
  fi
  if [ -f "$streak_file" ]; then
    previous="$(tr -cd '0-9' < "$streak_file" || true)"
    previous="${previous:-0}"
  fi
  streak=$((previous+1))
  printf '%s\n' "$streak" > "${streak_file}.tmp.$$"
  mv "${streak_file}.tmp.$$" "$streak_file"
  if [ "$streak" -ge "$ADVISORY_FAILURE_THRESHOLD" ]; then
    failed=$((failed+1))
    echo "[$(ts)] FAIL_ESCALATED $name streak=${streak} threshold=${ADVISORY_FAILURE_THRESHOLD} ${detail}" >> "$LOG"
  else
    warnings=$((warnings+1))
    echo "[$(ts)] WARNING_TRANSIENT $name streak=${streak} threshold=${ADVISORY_FAILURE_THRESHOLD} ${detail}" >> "$LOG"
  fi
}
check_recovered(){
  local name="$1"; local detail="${2:-}"
  checks=$((checks+1))
  passed=$((passed+1))
  echo "[$(ts)] OPERATIONAL_RECOVERED $name ${detail}" >> "$LOG"
}
gateway_worker_count(){
  # 2026-12-11: Hermes v1 공유 게이트웨이는 7개 정본 프로필을 한 프로세스에서 서비스한다.
  # 개별 자식 워커 프로세스가 없으므로, 게이트웨이가 열고 있는 정본 프로필 state.db 수를 센다.
  local gateway_pid count
  gateway_pid="$(systemctl --user show hermes-gateway.service -p MainPID --value 2>/dev/null || true)"
  if ! [[ "${gateway_pid}" =~ ^[0-9]+$ ]] || [ "${gateway_pid:-0}" -le 0 ]; then
    echo 0
    return
  fi
  count="$(lsof -p "${gateway_pid}" 2>/dev/null \
    | grep -oE 'profiles/(dispatch_bot|jiwoo_hermes_bot|jiwoo_investing_bot|supervisor_bot|hermes_gpt3_bot|hermes_gpt4_bot|hermes_gpt12_bot)/state\.db' \
    | sort -u | wc -l)"
  if [ "${count:-0}" -eq 0 ]; then
    count="$(ps --ppid "${gateway_pid}" -o args= 2>/dev/null | awk '/hermes_cli\.main --profile .* gateway run/ {n++} END {print n+0}')"
  fi
  echo "${count:-0}"
}
systemctl --user is-active --quiet hermes-gateway.service && check hermes_gateway_active 0 || check hermes_gateway_active 1

# Canonical topology: one shared gateway owns exactly seven profile workers.
# Keep this read-only and fail closed so a retired individual unit cannot
# silently return to service without being noticed.
if python3 "${HERMES_HOME}/scripts/runtime_ownership_preflight.py" --json >"${HERMES_HOME}/runtime/state/gateway_ownership_preflight.json" 2>/dev/null; then
  check_advisory gateway_ownership_preflight 0
else
  check_advisory gateway_ownership_preflight 1
fi
worker_count="$(gateway_worker_count)"
if [ "${worker_count}" -eq 7 ]; then
  check gateway_worker_count 0 "count=${worker_count}"
else
  # The gateway supervisor normally replaces a dead profile worker within seconds.
  # Preserve the first observation, then distinguish a completed recovery from a
  # persistent capacity loss without adding a second monitor or state file.
  initial_worker_count="${worker_count}"
  sleep 20
  worker_count="$(gateway_worker_count)"
  if [ "${worker_count}" -eq 7 ]; then
    check_recovered gateway_worker_count "initial_count=${initial_worker_count} recovered_count=${worker_count} recovery_window_seconds=20"
  else
    check gateway_worker_count 1 "initial_count=${initial_worker_count} current_count=${worker_count} expected=7 recovery_window_seconds=20"
  fi
fi

systemctl --user is-active --quiet hermes-news-collector.service && check news_collector_active 0 || check news_collector_active 1
systemctl --user is-active --quiet hermes-llm-proxy.service && check llm_proxy_active 0 || check llm_proxy_active 1
if python3 "${HERMES_HOME}/scripts/llm_reliability_snapshot.py" >/dev/null 2>&1; then
  check llm_reliability_snapshot 0
else
  check_advisory llm_reliability_snapshot 1
fi
if python3 "${HERMES_HOME}/scripts/llm_model_evaluation.py" >/dev/null 2>&1; then
  check_advisory llm_model_evaluation 0
else
  check_advisory llm_model_evaluation 1
fi
if docker inspect -f '{{.State.Running}}' hermes-redis-exporter 2>/dev/null | rg -q '^true$' \
  && curl -fsS --max-time 5 http://127.0.0.1:9121/metrics 2>/dev/null | rg -q '^redis_up 1$'; then
  check_advisory redis_exporter_operational 0
else
  check_advisory redis_exporter_operational 1
fi
lane_check_output="$(python3 "${HERMES_HOME}/scripts/health/news_queue_lane_check.py" 2>&1 || true)"
if [[ "${lane_check_output}" == *"'status': 'PASS'"* ]]; then
  check news_queue_lane_invariant 0 "${lane_check_output}"
else
  check news_queue_lane_invariant 1 "${lane_check_output}"
fi
e2e_gate_output="$(python3 "${HERMES_HOME}/scripts/health/news_e2e_gate_check.py" 2>&1 || true)"
if [[ "${e2e_gate_output}" == news_e2e_gate:\ PASS* ]]; then
  check_advisory news_e2e_smoke_gate 0 "${e2e_gate_output}"
else
  check_advisory news_e2e_smoke_gate 1 "${e2e_gate_output}"
fi
# 2026-12-11: rg -q 가 조기 종료하면 ss가 SIGPIPE(141)로 죽어 pipefail이 실패로 만든다.
# 전체 입력을 끝까지 읽는 grep으로 바꿔 오탐을 없앤다.
if ss -ltn 2>/dev/null | grep ':5435 ' >/dev/null; then check db_5435_listen 0; else check db_5435_listen 1; fi
if [ -f "${HERMES_HOME}/resources/config/bots/jiwoo_hermes_bot.yaml" ]; then check config_exists 0; else check config_exists 1; fi
if [ -d "${HERMES_HOME}/runtime/state" ]; then check runtime_state_exists 0; else check runtime_state_exists 1; fi
summary="checks=${checks} passed=${passed} warnings=${warnings} failed=${failed} advisory_threshold=${ADVISORY_FAILURE_THRESHOLD}"
echo "[$(ts)] SUMMARY ${summary}" >> "$LOG"
if [ "$failed" -gt 0 ]; then exit 1; fi
exit 0
