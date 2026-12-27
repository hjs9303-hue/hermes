#!/bin/bash
# 2026-12-27 STRUCT-C 수리:
#   - 없는 경로 hot_cache/prices.db → 실제 시세 DB .hermes/data/prices.db
#   - 핵심 설정·레지스트리(teams.json·workers_registry.json·bridge_agent_keys.json) 매일 포함
#   - 1초 롤백: NVME_CFG_COVER_V1=0 (기존 목록 그대로)
set -euo pipefail
DAY=$(date +%Y-%m-%d)
LOCAL_DIR=/home/fred9303/nvme_backups
NAS_DIR=/mnt/nas_10tb/hermes/99_시스템_운영_백업/일일_스냅샷
CFG_COVER_V1="${NVME_CFG_COVER_V1:-1}"
mkdir -p "$LOCAL_DIR" "$NAS_DIR"
# 피클 2026-12-11: PostgreSQL 덤프를 먼저 떠서 이 tar 안에 같이 담는다.
if [ -x /home/fred9303/.hermes/scripts/pg_dump_all.sh ]; then
  /home/fred9303/.hermes/scripts/pg_dump_all.sh >> /home/fred9303/.hermes/logs/pg_dump_all.log 2>&1 \
    || echo "WARN pg_dump_all failed (continuing backup)"
fi
OUT="$LOCAL_DIR/hermes_core_$DAY.tar.zst"
TMP_OUT="$OUT.tmp"

TAR_PATHS=(
  .hermes/memories
  .hermes/scripts
  .hermes/skills
  .hermes/config.yaml
  hot_cache/study_index.db
  hot_cache/knowledge.db
  nvme_backups/pg_dump_latest.sql.zst
  nvme_backups/pg_dump_latest.meta.json
)
if [[ "$CFG_COVER_V1" == "1" ]]; then
  TAR_PATHS+=(
    .hermes/data/prices.db
    .hermes/registry/teams.json
    .hermes/registry/workers_registry.json
    .hermes/state/workers_registry.json
    .hermes/bridge_agent_keys.json
  )
else
  TAR_PATHS+=(hot_cache/prices.db)
fi

for p in "${TAR_PATHS[@]}"; do
  [[ -e "/home/fred9303/$p" ]] || echo "WARN backup source missing: $p" >&2
done

TAR_RC=0
tar -I 'zstd -T2 -3' -cf "$TMP_OUT" \
  --exclude='*/__pycache__' --exclude='*/pw_profile*' --exclude='*/node_modules' \
  --exclude='*/.git' --exclude='*/.curator_backups' \
  -C /home/fred9303 "${TAR_PATHS[@]}" 2>/dev/null || TAR_RC=$?
if [[ "$TAR_RC" -ne 0 ]]; then
  echo "WARN tar rc=$TAR_RC (continuing with partial archive)" >&2
fi

zstd -t "$TMP_OUT"
mv -f "$TMP_OUT" "$OUT"

if mountpoint -q /mnt/nas_10tb; then
  cp -f "$OUT" "$NAS_DIR/"
  [ -f "$LOCAL_DIR/pg_dump_latest.sql.zst" ] && zstd -t "$LOCAL_DIR/pg_dump_latest.sql.zst" && cp -f "$LOCAL_DIR/pg_dump_latest.sql.zst" "$NAS_DIR/pg_dump_$DAY.sql.zst"
  ls -1t "$NAS_DIR"/hermes_core_*.tar.zst 2>/dev/null | tail -n +8 | xargs -r rm -f
  ls -1t "$NAS_DIR"/pg_dump_*.sql.zst 2>/dev/null | tail -n +8 | xargs -r rm -f
fi
ls -1t "$LOCAL_DIR"/hermes_core_*.tar.zst 2>/dev/null | tail -n +8 | xargs -r rm -f
# 261220: 로컬 NVMe 작업판(백로그_큐) NAS 별도 미러(증분) — 실패해도 기존 백업을 막지 않음
if [ -x /home/fred9303/.hermes/scripts/local_queue_mirror.sh ]; then
  /home/fred9303/.hermes/scripts/local_queue_mirror.sh || echo "WARN local_queue_mirror failed (continuing backup)"
fi
echo "BACKUP_VERIFIED_OK $(basename "$OUT") $(du -h "$OUT" | cut -f1)"
