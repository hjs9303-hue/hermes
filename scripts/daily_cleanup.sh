#!/bin/bash
# Hermes daily cleanup — 04:00 KST via hermes-daily-cleanup.timer
# Built by Pickle, 2026-12-11. Safe by design:
#   * docker: dangling images + build cache older than 168h only.
#     never touches running containers, volumes, networks or in-use images.
#   * /tmp/bridge_jobs/*.json older than 7 days, ~/.hermes/logs/*.gz older than 14 days
#   * MEMORY.md size check (warn only, never deletes)
#   * posts one summary event to the pickle bridge /events
set -uo pipefail

DRY="${DRY_RUN:-0}"
H=/home/fred9303/.hermes
JOBS=/tmp/bridge_jobs
LOGF=$H/logs/daily_cleanup.log
BRIDGE=http://127.0.0.1:8090
MEM=$H/memories/MEMORY.md
MEM_LIMIT=4900

mkdir -p "$H/logs"
exec > >(tee -a "$LOGF") 2>&1

ts() { date '+%Y-%m-%d %H:%M:%S'; }
say() { echo "[$(ts)] $*"; }
say "=== daily cleanup start (dry_run=$DRY) ==="

# ---------------------------------------------------------------- 1. docker
img_reclaimed="-"; bld_reclaimed="-"; dangling=0; docker_note="docker 없음/데몬 응답 없음"
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  dangling=$(docker images -f dangling=true -q 2>/dev/null | wc -l | tr -d ' ')
  df_before=$(docker system df --format '{{.Type}}={{.Size}}({{.Reclaimable}})' 2>/dev/null | tr '\n' ' ')
  say "docker before: $df_before / dangling=$dangling"
  if [ "$DRY" = "1" ]; then
    img_reclaimed="dry-run: dangling ${dangling}개 대상"
    bld_reclaimed="dry-run: 168h 초과 캐시 대상"
    docker_note="dry-run"
  else
    out_img=$(docker image prune -f 2>&1); rc_img=$?
    img_reclaimed=$(printf '%s\n' "$out_img" | grep -Ei 'reclaimed space|^Total' | tail -1)
    [ -z "$img_reclaimed" ] && img_reclaimed="회수 0B (rc=$rc_img)"
    out_bld=$(docker builder prune -f --filter "until=168h" 2>&1); rc_bld=$?
    bld_reclaimed=$(printf '%s\n' "$out_bld" | grep -Ei 'reclaimed space|^Total' | tail -1)
    [ -z "$bld_reclaimed" ] && bld_reclaimed="회수 0B (rc=$rc_bld)"
    docker_note="rc_img=$rc_img rc_bld=$rc_bld"
    say "image prune: $img_reclaimed"
    say "builder prune: $bld_reclaimed"
    df_after=$(docker system df --format '{{.Type}}={{.Size}}({{.Reclaimable}})' 2>/dev/null | tr '\n' ' ')
    say "docker after: $df_after"
  fi
fi

# ------------------------------------------------- 2. job files / old gz logs
jobs_removed=0; jobs_left=0
if [ -d "$JOBS" ]; then
  jobs_total=$(find "$JOBS" -maxdepth 1 -type f -name '*.json' 2>/dev/null | wc -l | tr -d ' ')
  jobs_old=$(find "$JOBS" -maxdepth 1 -type f -name '*.json' -mtime +7 2>/dev/null | wc -l | tr -d ' ')
  if [ "$DRY" != "1" ] && [ "$jobs_old" != "0" ]; then
    find "$JOBS" -maxdepth 1 -type f -name '*.json' -mtime +7 -delete 2>/dev/null
  fi
  jobs_removed=$jobs_old
  jobs_left=$(find "$JOBS" -maxdepth 1 -type f -name '*.json' 2>/dev/null | wc -l | tr -d ' ')
  say "bridge_jobs: total=$jobs_total removed_7d=$jobs_removed left=$jobs_left"
else
  say "bridge_jobs: 없음"
fi

gz_removed=0; gz_left=0
if [ -d "$H/logs" ]; then
  gz_old=$(find "$H/logs" -maxdepth 1 -type f -name '*.gz' -mtime +14 2>/dev/null | wc -l | tr -d ' ')
  if [ "$DRY" != "1" ] && [ "$gz_old" != "0" ]; then
    find "$H/logs" -maxdepth 1 -type f -name '*.gz' -mtime +14 -delete 2>/dev/null
  fi
  gz_removed=$gz_old
  gz_left=$(find "$H/logs" -maxdepth 1 -type f -name '*.gz' 2>/dev/null | wc -l | tr -d ' ')
  say "logs: gz_removed_14d=$gz_removed gz_left=$gz_left $(du -sh "$H/logs" 2>/dev/null | cut -f1)"
fi

# ----------------------------------------------------------- 3. MEMORY.md size
mem_chars="-"; mem_state="ok"; mem_msg="MEMORY.md 없음"
if [ -f "$MEM" ]; then
  mem_chars=$(python3 -c 'import sys;print(len(open(sys.argv[1],encoding="utf-8",errors="replace").read()))' "$MEM" 2>/dev/null || echo "?")
  if [ "$mem_chars" != "?" ] && [ "$mem_chars" -gt "$MEM_LIMIT" ]; then
    mem_state="warn_over_limit"
    mem_msg="MEMORY.md ${mem_chars}자 — 한도 ${MEM_LIMIT}자 초과. 자동 삭제하지 않음(사람이 정리 판단)"
  else
    mem_msg="MEMORY.md ${mem_chars}자 (한도 ${MEM_LIMIT}자 이내)"
  fi
  say "$mem_msg"
fi

# ------------------------------------------------- 3.5 contract check (261216-79)
# 발행(add) -> 선점(claim) -> 완료(done) 한 바퀴를 임시 보드에서 돌려
# 작업판이 살아 있는지 하루 한 번 스스로 증명한다. 실제 큐는 건드리지 않는다.
# 정상이면 조용하고, 막히면 그 스크립트가 지우님께 한 줄 알린다.
contract_state="ok"
if [ "$DRY" = "1" ]; then
  contract_state="dry-run"
  say "contract check: SKIP (dry-run)"
elif [ -f "$H/scripts/contract_check.py" ]; then
  cout=$(python3 "$H/scripts/contract_check.py" --notify 2>&1); crc=$?
  contract_state=$([ "$crc" = "0" ] && echo ok || echo blocked)
  say "contract check: $contract_state - $(printf '%s' "$cout" | tail -1 | cut -c1-200)"
else
  contract_state="missing"
  say "contract check: SKIP (contract_check.py 없음)"
fi

# ------------------------------------------------------- 4. summary event POST
SUMMARY="도커: dangling ${dangling}개 정리 ${img_reclaimed} / 빌드캐시(168h+) ${bld_reclaimed} / bridge_jobs 7일+ ${jobs_removed}개 삭제(남음 ${jobs_left}) / 로그 .gz 14일+ ${gz_removed}개 삭제 / ${mem_msg}"
SUMMARY="$SUMMARY / 계약검사 ${contract_state:-ok}"
if [ "$DRY" = "1" ]; then SUMMARY="[DRY-RUN] $SUMMARY"; fi

TOKEN=$(python3 - <<'PY' 2>/dev/null
import re
s = open('/home/fred9303/pickle_bridge.py', encoding='utf-8').read()
m = re.search(r'PICKLE_BRIDGE_TOKEN"\)\s*or\s*"([^"]+)"', s) or re.search(r'TOKEN\s*=\s*"([^"]+)"', s)
print(m.group(1) if m else '')
PY
)

EVENT=$(python3 - "$SUMMARY" "$mem_state" "$mem_chars" "$DRY" <<'PY'
import json, sys
summary, mem_state, mem_chars, dry = sys.argv[1:5]
print(json.dumps({
    "source": "hermes",
    "task": "일일 자동 청소",
    "status": "done",
    "summary": summary,
    "detail": {"dry_run": dry == "1", "memory_state": mem_state, "memory_chars": mem_chars,
               "host": "jiwoo-server", "unit": "hermes-daily-cleanup.service"},
    "files": ["/home/fred9303/.hermes/logs/daily_cleanup.log"],
}, ensure_ascii=False))
PY
)

# 2026-12-15 키링2: 아무것도 안 지웠으면(전부 0) 대화창에 올리지 않는다.
#   "0B 회수"를 4분마다 알리던 것이 대화 알림의 큰 부분이었다.
_nothing=0
case "$img_reclaimed" in *0B*) _nothing=$((_nothing+1));; esac
case "$bld_reclaimed" in *0B*) _nothing=$((_nothing+1));; esac
[ "${jobs_removed:-0}" = "0" ] && _nothing=$((_nothing+1))
[ "${gz_removed:-0}" = "0" ] && _nothing=$((_nothing+1))
if [ "$DRY" = "1" ] || [ "$_nothing" -ge 4 ]; then
  say "event post: SKIP (정리한 것 없음 — 조용히 넘어감)"
  say "=== daily cleanup done ==="
  exit 0
fi

if [ -n "$TOKEN" ]; then
  code=$(curl -s -m 10 -o /tmp/dc_event_resp.$$ -w '%{http_code}' \
    -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
    --data-binary "$EVENT" "$BRIDGE/events" 2>/dev/null)
  say "event post: HTTP $code $(cat /tmp/dc_event_resp.$$ 2>/dev/null | head -c 200)"
  rm -f /tmp/dc_event_resp.$$
else
  say "event post: SKIP (토큰 추출 실패)"
fi

say "=== daily cleanup done ==="
