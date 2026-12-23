#!/bin/bash
# 실행 중인 도커 PostgreSQL 4개를 pg_dumpall 로 한 파일에 모아 zstd 압축한다.
# 출력: /home/fred9303/nvme_backups/pg_dump_latest.sql.zst (+ .meta.json)
# nvme_single_backup.sh 가 매일 먼저 호출하고, 그 tar 안에 이 파일이 들어간다.
# (호스트 네이티브 5435 personalos 는 6GB 텍스트라 여기 넣지 않고
#  pg_dump_personalos.sh 가 주 1회 -Fc 로 따로 뜬다.)
set -u
OUT=/home/fred9303/nvme_backups/pg_dump_latest.sql.zst
META=/home/fred9303/nvme_backups/pg_dump_latest.meta.json
LOG=/home/fred9303/.hermes/logs/pg_dump_all.log
WORK=$(mktemp -d /home/fred9303/nvme_backups/.pgdump_work.XXXXXX)
trap 'rm -rf "$WORK"' EXIT
rc=0
: > "$WORK/all.sql"
: > "$WORK/meta.parts"

log() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" | tee -a "$LOG"; }

started=$(date +%s)
add() { # add <label> <file>
  local label="$1" f="$2" bytes
  if [ -s "$f" ]; then
    bytes=$(stat -c%s "$f")
    printf '\n-- ==== %s (%s bytes) ====\n' "$label" "$bytes" >> "$WORK/all.sql"
    cat "$f" >> "$WORK/all.sql"
    printf '{"target":"%s","bytes":%s},' "$label" "$bytes" >> "$WORK/meta.parts"
    log "OK $label $((bytes/1024/1024))MB"
  else
    log "FAIL $label (empty)"
    rc=1
  fi
}

for spec in "postgres-db:osuser" "fred9303-db-1:dockge" "hermes-postgres:hermes" "paperless_postgres:paperless"; do
  ctr="${spec%%:*}"; usr="${spec##*:}"
  f="$WORK/$ctr.sql"
  if sudo -n docker exec "$ctr" pg_dumpall -U "$usr" > "$f" 2>"$WORK/$ctr.err"; then
    add "docker:$ctr" "$f"
  else
    log "FAIL docker:$ctr $(tail -1 "$WORK/$ctr.err" 2>/dev/null)"
    rc=1
  fi
done

if [ ! -s "$WORK/all.sql" ]; then
  log "FAIL nothing dumped"
  exit 1
fi

mkdir -p "$(dirname "$OUT")"
if zstd -q -f -T2 -3 --long=27 "$WORK/all.sql" -o "$OUT.part"; then
  mv -f "$OUT.part" "$OUT"
else
  log "FAIL zstd"; rm -f "$OUT.part"; exit 1
fi

elapsed=$(( $(date +%s) - started ))
raw=$(stat -c%s "$WORK/all.sql")
comp=$(stat -c%s "$OUT")
printf '{"ok":%s,"file":"%s","raw_bytes":%s,"zst_bytes":%s,"seconds":%s,"finished":"%s","targets":[%s]}\n' \
  "$([ $rc -eq 0 ] && echo true || echo false)" "$OUT" "$raw" "$comp" "$elapsed" \
  "$(date '+%Y-%m-%d %H:%M:%S')" "$(sed 's/,$//' "$WORK/meta.parts")" > "$META"
log "DONE raw=$((raw/1024/1024))MB zst=$((comp/1024/1024))MB ${elapsed}s rc=$rc"
cat "$META"
exit $rc
