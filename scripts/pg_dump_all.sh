#!/bin/bash
# 실행 중인 도커 PostgreSQL 4개를 pg_dumpall 로 한 파일에 모아 zstd 압축한다.
# 출력: /home/fred9303/nvme_backups/pg_dump_latest.sql.zst (+ .meta.json)
# nvme_single_backup.sh 가 매일 먼저 호출하고, 그 tar 안에 이 파일이 들어간다.
# (호스트 네이티브 5435 personalos 는 6GB 텍스트라 여기 넣지 않고
#  pg_dump_personalos.sh 가 주 1회 -Fc 로 따로 뜬다.)
# 261229 BACKUP_DUMP_MANIFEST_V1 (261229-206 흡수): meta 에 expected/dumped/skipped/failed 를
#   모두 적어 4곳 중 몇 곳이 왜 빠졌는지 탐지 가능하게 한다. 의도적 중지는 skipped(not_running),
#   실행 중인데 실패하면 failed+partial=true+rc=1. 롤백: PG_DUMP_MANIFEST_V1=0 은 탐지 쪽만 끈다.
# 261229 PG_DUMP_REUSE_V1: 6시간 내 완료본이 있고 컨테이너 상태가 명세와 같으면 재덤프 생략
#   (재시도마다 3.3GB 재덤프 방지). 롤백: PG_DUMP_REUSE_V1=0.
set -u
OUT=/home/fred9303/nvme_backups/pg_dump_latest.sql.zst
META=/home/fred9303/nvme_backups/pg_dump_latest.meta.json
LOG=/home/fred9303/.hermes/logs/pg_dump_all.log
SPECS=("postgres-db:osuser" "fred9303-db-1:dockge" "hermes-postgres:hermes" "paperless_postgres:paperless")
EXPECTED=${#SPECS[@]}

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG"; }

RUNNING=(); RUNNING_LABELS=(); SKIPPED=()
for spec in "${SPECS[@]}"; do
  ctr="${spec%%:*}"
  running=$(sudo -n docker inspect -f '{{.State.Running}}' "$ctr" 2>/dev/null)
  if [ "$running" = "true" ]; then RUNNING+=("$spec"); RUNNING_LABELS+=("docker:$ctr"); else SKIPPED+=("docker:$ctr"); fi
done

if [ "${PG_DUMP_REUSE_V1:-1}" != "0" ] && [ -s "$OUT" ] && [ -s "$META" ]; then
  if OUT="$OUT" META="$META" REUSE_SEC="${PG_DUMP_REUSE_SEC:-21600}" \
     RUNNING_CSV="$(printf '%s,' "${RUNNING_LABELS[@]}")" \
     SKIPPED_CSV="$(printf '%s,' "${SKIPPED[@]}")" python3 - <<'PYEOF'
import datetime, json, os, sys
try:
    m = json.load(open(os.environ["META"], encoding="utf-8"))
    fin = datetime.datetime.strptime(m["finished"], "%Y-%m-%d %H:%M:%S")
    age = (datetime.datetime.now() - fin).total_seconds()
    running = {x for x in os.environ["RUNNING_CSV"].split(",") if x}
    skipped = {x for x in os.environ["SKIPPED_CSV"].split(",") if x}
    dumped = set(m.get("dumped") or [])
    mskipped = {s.get("target") if isinstance(s, dict) else s for s in (m.get("skipped") or [])}
    ok = (m.get("ok") is True and not m.get("partial") and not (m.get("failed") or [])
          and dumped == running and mskipped == skipped
          and 0 <= age < float(os.environ["REUSE_SEC"])
          and os.path.getsize(os.environ["OUT"]) == m.get("zst_bytes"))
except Exception:
    ok = False
sys.exit(0 if ok else 1)
PYEOF
  then
    log "REUSE pg_dump completed_dump_reused dumped=${#RUNNING[@]}/$EXPECTED skipped=${#SKIPPED[@]} (재덤프 생략)"
    cat "$META"
    exit 0
  fi
fi

WORK=$(mktemp -d /home/fred9303/nvme_backups/.pgdump_work.XXXXXX)
trap 'rm -rf "$WORK"' EXIT
: > "$WORK/all.sql"
: > "$WORK/meta.parts"
DUMPED=(); FAILED=()
started=$(date +%s)

add() { # add <label> <file>
  local label="$1" f="$2" bytes
  if [ -s "$f" ]; then
    bytes=$(stat -c%s "$f")
    printf '\n-- ==== %s (%s bytes) ====\n' "$label" "$bytes" >> "$WORK/all.sql"
    cat "$f" >> "$WORK/all.sql"
    printf '{"target":"%s","bytes":%s},' "$label" "$bytes" >> "$WORK/meta.parts"
    DUMPED+=("$label")
    log "OK $label $((bytes/1024/1024))MB"
  else
    FAILED+=("$label")
    log "FAIL $label (empty)"
  fi
}

for label in "${SKIPPED[@]}"; do log "SKIP $label (not running)"; done
for spec in "${RUNNING[@]}"; do
  ctr="${spec%%:*}"; usr="${spec##*:}"
  f="$WORK/$ctr.sql"
  if sudo -n docker exec "$ctr" pg_dumpall -U "$usr" > "$f" 2>"$WORK/$ctr.err"; then
    add "docker:$ctr" "$f"
  else
    FAILED+=("docker:$ctr")
    log "FAIL docker:$ctr $(tail -1 "$WORK/$ctr.err" 2>/dev/null)"
  fi
done

rc=0; [ ${#FAILED[@]} -gt 0 ] && rc=1
mkdir -p "$(dirname "$OUT")"
raw=0; comp=0
if [ ${#RUNNING[@]} -eq 0 ]; then
  log "WARN no running containers; manifest only, previous dump preserved"
elif [ ! -s "$WORK/all.sql" ]; then
  log "FAIL nothing dumped dumped=0/$EXPECTED skipped=${#SKIPPED[@]} failed=${#FAILED[@]}"
  exit 1
else
  if zstd -q -f -T2 -3 --long=27 "$WORK/all.sql" -o "$OUT.part"; then
    mv -f "$OUT.part" "$OUT"
  else
    log "FAIL zstd"; rm -f "$OUT.part"; exit 1
  fi
  raw=$(stat -c%s "$WORK/all.sql")
  comp=$(stat -c%s "$OUT")
fi

elapsed=$(( $(date +%s) - started ))
OUT="$OUT" META="$META" EXPECTED="$EXPECTED" RAW="$raw" COMP="$comp" ELAPSED="$elapsed" RC="$rc" \
DUMPED_CSV="$(printf '%s,' "${DUMPED[@]}")" SKIPPED_CSV="$(printf '%s,' "${SKIPPED[@]}")" \
FAILED_CSV="$(printf '%s,' "${FAILED[@]}")" TARGETS_JSON="[$(sed 's/,$//' "$WORK/meta.parts")]" \
FINISHED="$(date '+%Y-%m-%d %H:%M:%S')" python3 - <<'PYEOF'
import json, os
def csv(name):
    return [x for x in os.environ.get(name, "").split(",") if x]
dumped, skipped, failed = csv("DUMPED_CSV"), csv("SKIPPED_CSV"), csv("FAILED_CSV")
expected = int(os.environ["EXPECTED"])
meta = {
    "ok": not failed and len(dumped) + len(skipped) == expected,
    "partial": bool(failed) or len(dumped) + len(skipped) != expected,
    "expected": expected,
    "dumped": dumped,
    "skipped": [{"target": t, "reason": "not_running"} for t in skipped],
    "failed": failed,
    "file": os.environ["OUT"],
    "raw_bytes": int(os.environ["RAW"]),
    "zst_bytes": int(os.environ["COMP"]),
    "seconds": int(os.environ["ELAPSED"]),
    "finished": os.environ["FINISHED"],
    "targets": json.loads(os.environ["TARGETS_JSON"] or "[]"),
}
with open(os.environ["META"], "w", encoding="utf-8") as f:
    f.write(json.dumps(meta, ensure_ascii=False) + "\n")
PYEOF
log "DONE raw=$((raw/1024/1024))MB zst=$((comp/1024/1024))MB ${elapsed}s rc=$rc dumped=${#DUMPED[@]}/$EXPECTED skipped=${#SKIPPED[@]} failed=${#FAILED[@]}"
cat "$META"
exit $rc
