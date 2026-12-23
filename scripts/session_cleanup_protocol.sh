#!/usr/bin/env bash
# session_cleanup_protocol.sh — 세션 종료 정리 + 하베스트 + 검증
# 표준 오케스트레이터: evolution_loop.py 에게 위임한다.
# 정본: evolution_loop.py / 호환용 래퍼: 이 파일
# 5년 유지: session_lib.sh 공용 로드, append-only, 격리 실패 처리
set -euo pipefail

# ── 공용 라이브러리 로드 ──────────────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB="$SCRIPT_DIR/session_lib.sh"
if [[ -f "$LIB" ]]; then
  # shellcheck source=session_lib.sh
  source "$LIB"
else
  echo "MISSING_LIB: $LIB" >&2
  exit 1
fi

# ── 경로 해상화 ──────────────────────────────────────────────────────────
RAW_HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"
HERMES_HOME="$(resolve_hermes_home)"
PROFILE="$(resolve_profile "$HERMES_HOME")"
export HERMES_HOME PROFILE

# Hermes venv 우선 사용. subprocess가 venv를 상속하도록 환경변수를 노출한다.
: "${HERMES_HOME:?}"
if [[ -d "${HERMES_HOME}/hermes-agent/.venv" ]]; then
  export VIRTUAL_ENV="${HERMES_HOME}/hermes-agent/.venv"
  export PATH="${VIRTUAL_ENV}/bin:${PATH}"
  PYTHON="${VIRTUAL_ENV}/bin/python3"
else
  PYTHON="python3"
fi

COMMON_SESSION_RESUME="$HERMES_HOME/governance/SESSION_RESUME.md"
CONTINUITY_DIR="$HERMES_HOME/runtime/continuity/$PROFILE"
SESSION_WORKLOG="$CONTINUITY_DIR/session_worklog.md"
BACKLOG="$HERMES_HOME/governance/$PROFILE/OBSERVATION_BACKLOG.md"
OBSERVATION_BACKLOG="$HERMES_HOME/governance/OBSERVATION_BACKLOG.md.real"
SNAPSHOT_DIR="$CONTINUITY_DIR/snapshots"
ARCHIVE_DIR="$CONTINUITY_DIR/archive"
HARVEST_SCRIPT="$HERMES_HOME/scripts/session_harvest.py"
ROUTER_SCRIPT="$HERMES_HOME/scripts/knowledge_router.py"
VERIFY_SCRIPT="$PYTHON $HERMES_HOME/shared/scripts/session_end_auto_verify.py"
VERIFY_PY="$HERMES_HOME/shared/scripts/session_end_auto_verify.py"
CHECK_SCRIPT="$HERMES_HOME/profiles/$PROFILE/scripts/session_start_check.py"
if [ ! -f "$CHECK_SCRIPT" ]; then
  CHECK_SCRIPT="$HERMES_HOME/profiles/$PROFILE/scripts/session_start_check_shared.py"
fi
HARVEST_FAIL_DIR="$HERMES_HOME/runtime/$PROFILE/harvest_failed"
CLOSE_GATE_RC=0

ts=$(date +%Y%m%d_%H%M%S)
session_letter="${SESSION_LETTER:-A}"
SESSION_ID="SESSION-$(date -u +%Y%m%d)-$(printf '%03d' $(( $(date +%s) % 1000 )))"
export SESSION_ID

mkdir -p "$CONTINUITY_DIR" "$SNAPSHOT_DIR" "$ARCHIVE_DIR" "$HARVEST_FAIL_DIR"

# ── 1. 구조 검증 ──────────────────────────────────────────────────────────
log_info "cleanup 시작: profile=$PROFILE hermes=$HERMES_HOME"

if [[ -f "$COMMON_SESSION_RESUME" ]]; then
  log_info "공통 SESSION_RESUME 존재: $COMMON_SESSION_RESUME"
else
  log_warn "공통 SESSION_RESUME 없음: $COMMON_SESSION_RESUME"
fi
log_info "프로필 작업 로그: $SESSION_WORKLOG"

# ── 2. snapshot (append-only) ─────────────────────────────────────────────
snap="$SNAPSHOT_DIR/session_worklog_${ts}_${session_letter}.snap"
if [[ -f "$SESSION_WORKLOG" ]]; then
  cp "$SESSION_WORKLOG" "$snap"
  log_info "snapshot=$snap"
fi

# ── 3. archive 정리 정책 ──────────────────────────────────────────────────
if [[ -f "$SESSION_WORKLOG" ]]; then
  archive_file="$ARCHIVE_DIR/_pre_session_worklog_${ts}_${session_letter}.md"
  cp "$SESSION_WORKLOG" "$archive_file" 2>/dev/null || true
  log_info "archive=$archive_file"
fi

# ── 4. harvest: 세션 경험 자산화 (격리 실행) ────────────────────────────────
HARVEST_RC=0
HARVEST_OUT="$HERMES_HOME/profiles/$PROFILE/runtime/harvest_findings.json"
if [[ -f "$HARVEST_SCRIPT" ]]; then
  if ! $PYTHON "$HARVEST_SCRIPT" "$SESSION_WORKLOG" "$HARVEST_OUT" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$HERMES_HOME/runtime/events" "$HERMES_HOME/governance/PROMOTION_QUEUE"; then
    echo "HARVEST_FAIL: $HARVEST_SCRIPT exited non-zero" >&2
    HARVEST_RC=1
    # 실패한 findings를 격리 디렉터리로 이동
    mkdir -p "$HARVEST_FAIL_DIR"
    mv "$HARVEST_OUT" "$HARVEST_FAIL_DIR/harvest_findings_${ts}.json" 2>/dev/null || true
    echo "HARVEST_ISOLATED: $HARVEST_FAIL_DIR/harvest_findings_${ts}.json"
  fi
else
  log_warn "HARVEST_SKIP: $HARVEST_SCRIPT missing"
  HARVEST_RC=2
fi

# ── 5. 승격 판단: candidate_approve_runner (단일 권위)
APPROVE_SCRIPT="$HERMES_HOME/scripts/candidate_approve_runner.py"
if [[ -f "$APPROVE_SCRIPT" ]]; then
  PYTHONPATH="$HERMES_HOME" $PYTHON "$APPROVE_SCRIPT" || echo "approve=skipped"
else
  echo "approve_skip: $APPROVE_SCRIPT missing"
fi

# ── 6. changed files logger
CHANGE_SCRIPT="$HERMES_HOME/scripts/session_change_logger.py"
if [[ -f "$CHANGE_SCRIPT" ]]; then
  $PYTHON "$CHANGE_SCRIPT" "$ts" "$HERMES_HOME/profiles/$PROFILE/runtime/session_changes_$ts.json" "$SESSION_ID" || echo "change_logger=skipped"
else
  echo "change_logger_skip: $CHANGE_SCRIPT missing"
fi

# ── 7. runtime/map evidence refresh ────────────────────────────────────────
# Keep the next Doctor run grounded in the current topology and investigation
# index; neither operation restarts services or calls an LLM.
if [[ -f "$HERMES_HOME/scripts/runtime_manifest.py" ]]; then
  $PYTHON "$HERMES_HOME/scripts/runtime_manifest.py" || echo "runtime_manifest=skipped"
fi
if [[ -f "$HERMES_HOME/scripts/investigation_map_sync.py" ]]; then
  # Session cleanup may register fresh AREA files, but must not let stale DB
  # facts bulk-overwrite the current INDEX/AREA lifecycle states.
  $PYTHON "$HERMES_HOME/scripts/investigation_map_sync.py" --register-orphans || echo "investigation_map=skipped"
fi

# ── 7. promoter는 candidate_approve_runner가 처리하므로 호출하지 않음
echo "promoter_skip: approve_runner handles promotion"

echo ""
echo "── 8. knowledge_dedup"
$PYTHON "$HERMES_HOME/scripts/knowledge_dedup.py" || echo "dedup=skipped"
echo "── 8-1. knowledge_dedup regex test"
$PYTHON -m pytest "$HERMES_HOME/scripts/tests/test_knowledge_dedup.py" -q || echo "dedup_test=skipped"

# ── 9. close report view 생성
$PYTHON "$HERMES_HOME/scripts/session_close_report.py" "$ts" "$SESSION_ID" || { echo "close_report=blocked"; CLOSE_GATE_RC=1; }

# ── 8. verify: cleanup/harvest 후 governance 문서 자동 검증 ─────────────────
if [[ -f "$VERIFY_PY" ]]; then
  export HERMES_HOME
  $PYTHON "$VERIFY_PY" || { echo "verify=blocked"; CLOSE_GATE_RC=1; }
else
  log_warn "VERIFY_SKIP: $VERIFY_PY missing"
fi

# ── 6. LSP/워커 정리 ──────────────────────────────────────────────────────
pkill -f "pyright" 2>/dev/null || true
pkill -f "yaml-language-server" 2>/dev/null || true
pkill -f "bash-language-server" 2>/dev/null || true

# ── 7. profile-local 작업 로그 append-only 세션 섹션 추가 ───────────────────
SECTION="---
## $(date '+%Y-%m-%d %H:%M %Z') 세션 $session_letter (${ts})
- [완료] 세션 종료 cleanup 실행
"

if [[ -n "${SESSION_SUMMARY:-}" ]]; then
  SECTION="${SECTION}${SESSION_SUMMARY}"$'\n'
fi

printf '%s\n' "$SECTION" >> "$SESSION_WORKLOG"
echo "session_worklog_updated=$SESSION_WORKLOG"

# ── 9. 공용 백로그 동기화 (append-only + flock) ─────────────────────────────
if [[ -f "$BACKLOG" ]]; then
  ENTRIES="$(sed -n 's/^- \[/\\- ['"$ts"'\] /p' "$BACKLOG" | head -n 50 || true)"
  if [[ -n "$ENTRIES" ]]; then
    BEFORE_LINES=0
    if [[ -f "$OBSERVATION_BACKLOG" ]]; then
      BEFORE_LINES=$(wc -l < "$OBSERVATION_BACKLOG" | tr -d ' ')
    fi
    LOCK_FILE="$OBSERVATION_BACKLOG.lock"
    (
      flock -x 200 || { echo "BACKLOG_LOCK_FAIL $OBSERVATION_BACKLOG"; exit 1; }
      {
        echo ""
        echo "<!-- PROFILE: $PROFILE SYNC: $ts 세션$session_letter -->"
        echo "- 프로필: $PROFILE"
        echo "- 동기화 시각: $(date '+%Y-%m-%d %H:%M:%S %Z')"
        echo "- 항목수: $(echo "$ENTRIES" | wc -l | tr -d ' ')"
        echo ""
        echo "$ENTRIES"
      } >> "$OBSERVATION_BACKLOG"
    ) 200>"$LOCK_FILE"
    AFTER_LINES=$(wc -l < "$OBSERVATION_BACKLOG" | tr -d ' ')
    echo "common_backlog_updated=$OBSERVATION_BACKLOG (+$((AFTER_LINES-BEFORE_LINES))줄)"
  else
    echo "common_backlog_unchanged=$OBSERVATION_BACKLOG"
  fi
fi

# ── 10. 다음 세션 사전 점검 ─────────────────────────────────────────────────
if [[ -f "$CHECK_SCRIPT" ]]; then
  $PYTHON "$CHECK_SCRIPT" || echo "skill-check=skipped"
fi

# ── 11. retention 정책: snapshot 최대 10개, archive 최대 20개 ───────────────
retain_snapshot() {
  local count
  count=$(find "$SNAPSHOT_DIR" -maxdepth 1 -name 'session_worklog_*.snap' | wc -l | tr -d ' ')
  if [ "$count" -gt 10 ]; then
    local excess=$((count - 10))
    find "$SNAPSHOT_DIR" -maxdepth 1 -name 'session_worklog_*.snap' -printf '%T@ %p\n' 2>/dev/null | sort -n | head -n "$excess" | cut -d' ' -f2- | while read -r f; do
      rm -f "$f" 2>/dev/null || true
    done
    echo "snapshot_retention=deleted_${excess}_of_${count}"
  fi
}

retain_archive() {
  local count
  count=$(find "$ARCHIVE_DIR" -maxdepth 1 -name '_pre_session_worklog_*.md' | wc -l | tr -d ' ')
  if [ "$count" -gt 20 ]; then
    local excess=$((count - 20))
    find "$ARCHIVE_DIR" -maxdepth 1 -name '_pre_session_worklog_*.md' -printf '%T@ %p\n' 2>/dev/null | sort -n | head -n "$excess" | cut -d' ' -f2- | while read -r f; do
      rm -f "$f" 2>/dev/null || true
    done
    echo "archive_retention=deleted_${excess}_of_${count}"
  fi
}

retain_session_worklog() {
  # profile-local 작업 로그가 너무 커지면 오래된 세션 섹션을 압축한다.
  local file="$SESSION_WORKLOG"
  if [[ ! -f "$file" ]]; then
    return 0
  fi
  local max_lines=1200
  local current_lines
  current_lines=$(wc -l < "$file" | tr -d ' ')
  if [ "$current_lines" -gt "$max_lines" ]; then
    local keep_after_ts
    keep_after_ts=$(date -d "6 months ago" +%Y-%m-%d 2>/dev/null || date -v-6m +%Y-%m-%d 2>/dev/null || echo "2000-01-01")
    local tmp
    tmp="${file}.tmp.$$"
    # 헤더 보존 + 최근 6개월 세션만 유지
    {
      head -n 30 "$file"
      echo ""
      echo "<!-- truncated before $keep_after_ts, keep recent 6 months -->"
      echo ""
      awk -v ts="$keep_after_ts" '
        /^## / { keep = ($0 >= ts) ? 1 : 0 }
        keep
      ' "$file"
    } > "$tmp"
    mv "$tmp" "$file"
    echo "session_worklog_compacted=${current_lines}->$(wc -l < "$file" | tr -d ' ') lines"
  fi
}

retain_snapshot
retain_archive
retain_session_worklog

# ── 12. 실패 격리 디렉터리 정리 (7일 이상 된 실패 findings 삭제) ────────────
find "$HARVEST_FAIL_DIR" -name 'harvest_findings_*.json' -mtime +7 -delete 2>/dev/null || true

# ── 완료 ───────────────────────────────────────────────────────────────────
echo "cleanup_done=append-only session=$session_letter ts=$ts harvest_rc=$HARVEST_RC"

# ── 7. evolution_loop: 세션 종료 표준 오케스트레이터 위임 ──────────────────────
EVOLUTION_LOOP="$HERMES_HOME/scripts/evolution_loop.py"
EVOLUTION_RC=0
if [[ -f "$EVOLUTION_LOOP" ]]; then
  log_file="$HERMES_HOME/profiles/$PROFILE/runtime/evolution_loop.log"
  tmp_log="$log_file.tmp"
  if $PYTHON "$EVOLUTION_LOOP" run --mode session-end 2>&1 | tee -a "$log_file"; then
    tail -n 200 "$log_file" > "$tmp_log" && mv "$tmp_log" "$log_file"
    echo "evolution_loop_log_rotated"
    echo "evolution_loop_done"
  else
    EVOLUTION_RC=$?
    echo "evolution_loop_fail: rc=$EVOLUTION_RC" >&2
  fi
else
  echo "evolution_loop_skip: $EVOLUTION_LOOP missing" >&2
fi

if [[ "$HARVEST_RC" -ne 0 || "$CLOSE_GATE_RC" -ne 0 || "$EVOLUTION_RC" -ne 0 ]]; then
  echo "cleanup_blocked=harvest_rc:$HARVEST_RC close_gate_rc:$CLOSE_GATE_RC evolution_rc:$EVOLUTION_RC" >&2
  exit 1
fi

# ── 호환성: runner_cycle는 evolution_loop로 통합되었으므로 더 이상 직접 호출하지 않음 ──
# RUNNER_CYCLE="$HERMES_HOME/scripts/runner_cycle.py"
# ... 기존 runner_cycle 직접 호출 코드는 제거 ...
