#!/bin/bash
# 2026-12-27 STRUCT-C 수리:
#   - 없는 경로 hot_cache/prices.db → 실제 시세 DB .hermes/data/prices.db
#   - 핵심 설정·레지스트리(teams.json·workers_registry.json·bridge_agent_keys.json) 매일 포함
#   - 1초 롤백: NVME_CFG_COVER_V1=0 (기존 목록 그대로)
set -euo pipefail
# 261230 P0: 공통 가드 헬퍼(flock·.partial·심링크 계약). 롤백: BACKUP_P0_GUARD_V1=0
source /home/fred9303/.hermes/scripts/backup_lib.sh
DAY=$(date +%Y-%m-%d)
LOCAL_DIR=/home/fred9303/nvme_backups
NAS_DIR=/mnt/nas_10tb/hermes/99_시스템_운영_백업/일일_스냅샷
CFG_COVER_V1="${NVME_CFG_COVER_V1:-1}"
# 261230 P0: 공통 heavy_backup.lock 직렬화 — 4tb/PG/offsite 와 동시 쓰기 경합 차단
#   대기 초과 시 SKIP 로그 + rc=75(오케스트레이터 skip_lock). 롤백: NVME_HEAVY_LOCK_V1=0
if [[ "${BACKUP_P0_GUARD_V1:-1}" != "0" && "${NVME_HEAVY_LOCK_V1:-1}" != "0" ]]; then
  _hl_t0=$SECONDS
  if ! heavy_lock_acquire "nvme_single_backup" "${HEAVY_BACKUP_LOCK_WAIT_NVME:-3600}"; then
    echo "SKIP nvme_single_backup: heavy_backup.lock 대기 초과(${HEAVY_BACKUP_LOCK_WAIT_NVME:-3600}s) — 다른 백업 실행 중 (rc=75)" >&2
    exit 75
  fi
  _hl_wait=$((SECONDS - _hl_t0))
  if [[ "$_hl_wait" -ge 1 ]]; then
    echo "WARN nvme_single_backup: heavy_backup.lock 대기 ${_hl_wait}s 후 시작" >&2
  fi
fi
mkdir -p "$LOCAL_DIR" "$NAS_DIR"
# 261230 P0-2: 누락된 연구 DB·상태·LLM 설정 백업 편입 + 0B/심링크 경고 가드
#   롤백(1초): NVME_P0_COVER_V1=0 (대상 제외) · NVME_P0_0B_GUARD_V1=0 (가드만 끔)
P0_COVER_V1="${NVME_P0_COVER_V1:-1}"
P0_GUARD_V1="${NVME_P0_0B_GUARD_V1:-1}"
P0_RESEARCH_SNAP="nvme_backups/research_db.snapshot.db"
# 피클 2026-12-11: PostgreSQL 덤프를 먼저 떠서 이 tar 안에 같이 담는다.
PG_FAIL=0
if [ -x /home/fred9303/.hermes/scripts/pg_dump_all.sh ]; then
  /home/fred9303/.hermes/scripts/pg_dump_all.sh >> /home/fred9303/.hermes/logs/pg_dump_all.log 2>&1 \
    || { echo "WARN pg_dump_all failed (core backup continues, final result=partial)" >&2; PG_FAIL=1; }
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

# 261230 P0-2: research.db는 WAL 모드 → sqlite 온라인 백업(.backup)으로 일관 스냅샷을 떠서 담는다.
#   나머지 P0 파일은 직접 담고, 0B·심링크(원문 0B로 담힘)를 경고한다.
P0_CHECK_PATHS=()
if [[ "$P0_COVER_V1" == "1" ]]; then
  if [[ -s /home/fred9303/.hermes/data/research.db ]]; then
    if /usr/bin/sqlite3 /home/fred9303/.hermes/data/research.db ".backup '/home/fred9303/${P0_RESEARCH_SNAP}.tmp.nvme'" 2>/dev/null \
       && mv -f "/home/fred9303/${P0_RESEARCH_SNAP}.tmp.nvme" "/home/fred9303/${P0_RESEARCH_SNAP}"; then
      TAR_PATHS+=("$P0_RESEARCH_SNAP")
      P0_CHECK_PATHS+=("$P0_RESEARCH_SNAP")
    else
      echo "WARN research.db sqlite snapshot failed — live files instead" >&2
      TAR_PATHS+=(.hermes/data/research.db .hermes/data/research.db-wal)
      P0_CHECK_PATHS+=(.hermes/data/research.db)
    fi
  else
    echo "WARN backup source missing/0B: .hermes/data/research.db" >&2
  fi
  TAR_PATHS+=(
    .hermes/state/scan_registry.json
    .hermes/state/llm_router.json
    .hermes/config/providers.yaml
    .hermes/.env
    .hermes/runtime/config/llm-proxy.env
  )
  P0_CHECK_PATHS+=(
    .hermes/state/scan_registry.json
    .hermes/state/llm_router.json
    .hermes/config/providers.yaml
    .hermes/.env
    .hermes/runtime/config/llm-proxy.env
  )
fi

for p in "${TAR_PATHS[@]}"; do
  [[ -e "/home/fred9303/$p" ]] || echo "WARN backup source missing: $p" >&2
done

if [[ "$P0_GUARD_V1" != "0" && ${#P0_CHECK_PATHS[@]} -gt 0 ]]; then
  for p in "${P0_CHECK_PATHS[@]}"; do
    f="/home/fred9303/$p"
    if [[ -L "$f" ]]; then
      echo "WARN backup source is symlink (0B로 담힘): $p -> $(readlink "$f")" >&2
    elif [[ -f "$f" && ! -s "$f" ]]; then
      echo "WARN backup source is 0B: $p" >&2
    elif [[ ! -e "$f" ]]; then
      echo "WARN backup source missing: $p" >&2
    fi
  done
fi

TAR_RC=0
tar -I 'zstd -T2 -3' -cf "$TMP_OUT" \
  --exclude='*/__pycache__' --exclude='*/pw_profile*' --exclude='*/node_modules' \
  --exclude='*/.git' --exclude='*/.curator_backups' \
  -C /home/fred9303 "${TAR_PATHS[@]}" 2>/dev/null || TAR_RC=$?
# 261228 코드팩4: tar 치명실패(rc>=2)는 부분 아카이브를 승격하지 않는다.
#   zstd -t 는 압축 틀만 검사해 빠진 파일을 못 잡으므로, 종전엔 성공으로 찍혔다.
#   rc=1(읽는 중 변경)만 경고 후 검증 진행. 롤백: NVME_TAR_RC_V1=0
if [[ "$TAR_RC" -ge 2 && "${NVME_TAR_RC_V1:-1}" != "0" ]]; then
  echo "FAIL tar rc=$TAR_RC fatal; partial archive not promoted, previous $OUT preserved" >&2
  exit 1
elif [[ "$TAR_RC" -ne 0 ]]; then
  echo "WARN tar rc=$TAR_RC (changed during read, verifying archive)" >&2
fi

zstd -t "$TMP_OUT"
# 261230 P0-2: 아카이브 안에 실제로 0B 아닌 크기로 들어갔는지 재확인
if [[ "$P0_GUARD_V1" != "0" && ${#P0_CHECK_PATHS[@]} -gt 0 ]]; then
  _tl="$(tar --zstd -tvf "$TMP_OUT" 2>/dev/null || true)"
  for p in "${P0_CHECK_PATHS[@]}"; do
    _sz="$(printf '%s\n' "$_tl" | awk -v n="$p" '$6==n {print $3; exit}')"
    if [[ -z "$_sz" ]]; then
      echo "WARN backup archive entry missing: $p" >&2
    elif [[ "$_sz" == "0" ]]; then
      echo "WARN backup archive entry is 0B: $p" >&2
    fi
  done
fi
# 261230 P0: 심링크 계약 검증 — (원래경로, 실경로, 크기, SHA256) 기록 + 아카이브 실파일 대조
#   비밀 원문은 읽지 않고 해시만 계산한다. 롤백: BACKUP_SYMLINK_CONTRACT_V1=0
if [[ "${BACKUP_P0_GUARD_V1:-1}" != "0" && "${BACKUP_SYMLINK_CONTRACT_V1:-1}" != "0" ]]; then
  symlink_contract_check_all || echo "WARN symlink contract: 일부 계약 불일치(위 FAIL 참조)" >&2
  _c_real=/home/fred9303/.hermes/runtime/config/llm-proxy.env
  if [[ -s "$_c_real" && ! -L "$_c_real" ]]; then
    _c_sz=$(stat -c%s "$_c_real"); _c_sha=$(file_sha256 "$_c_real")
    _a_sz=$(tar --zstd -tvf "$TMP_OUT" 2>/dev/null | awk '$6==".hermes/runtime/config/llm-proxy.env" {print $3; exit}')
    _a_sha=$(tar --zstd -xOf "$TMP_OUT" .hermes/runtime/config/llm-proxy.env 2>/dev/null | /usr/bin/sha256sum | cut -d' ' -f1)
    if [[ -n "$_c_sha" && "$_c_sha" == "$_a_sha" && "$_c_sz" == "$_a_sz" ]]; then
      echo "SYMLINK_CONTRACT_ARCHIVE_OK entry=.hermes/runtime/config/llm-proxy.env size=$_c_sz sha256=$_c_sha"
    else
      echo "WARN symlink contract archive mismatch: entry=.hermes/runtime/config/llm-proxy.env live_size=$_c_sz archive_size=${_a_sz:-missing}" >&2
    fi
  else
    echo "WARN symlink contract real file missing/0B/symlink: $_c_real" >&2
  fi
fi
mv -f "$TMP_OUT" "$OUT"

NAS_UPLOAD_FAIL=0
if mountpoint -q /mnt/nas_10tb; then
  if [[ "${BACKUP_P0_GUARD_V1:-1}" != "0" && "${NVME_PARTIAL_V1:-1}" != "0" ]]; then
    # 261230 P0: .partial 임시이름 → 크기/SHA256 재확인 → mv 원자 확정. 실패 시 이전 정상 백업 보존.
    _core_name="$(basename "$OUT")"
    _core_partial="$NAS_DIR/${_core_name}.partial"
    if cp -f "$OUT" "$_core_partial" && nas_partial_verify_commit "$OUT" "$_core_partial" "$NAS_DIR/$_core_name"; then
      echo "NAS_ATOMIC_COMMIT ok $_core_name"
    else
      echo "WARN NAS atomic upload 실패 — 이전 정상 백업 보존: $_core_name" >&2
      rm -f "$_core_partial" 2>/dev/null || true
      NAS_UPLOAD_FAIL=1
    fi
    if [ -f "$LOCAL_DIR/pg_dump_latest.sql.zst" ] && zstd -t "$LOCAL_DIR/pg_dump_latest.sql.zst"; then
      _pg_src="$LOCAL_DIR/pg_dump_latest.sql.zst"
      _pg_name="pg_dump_$DAY.sql.zst"
      _pg_partial="$NAS_DIR/${_pg_name}.partial"
      if cp -f "$_pg_src" "$_pg_partial" && nas_partial_verify_commit "$_pg_src" "$_pg_partial" "$NAS_DIR/$_pg_name"; then
        echo "NAS_ATOMIC_COMMIT ok $_pg_name"
      else
        echo "WARN NAS atomic upload 실패 — 이전 정상 백업 보존: $_pg_name" >&2
        rm -f "$_pg_partial" 2>/dev/null || true
        NAS_UPLOAD_FAIL=1
      fi
    fi
    if [[ "$NAS_UPLOAD_FAIL" -eq 0 ]]; then
      ls -1t "$NAS_DIR"/hermes_core_*.tar.zst 2>/dev/null | tail -n +8 | xargs -r rm -f
      ls -1t "$NAS_DIR"/pg_dump_*.sql.zst 2>/dev/null | tail -n +8 | xargs -r rm -f
    fi
  else
    cp -f "$OUT" "$NAS_DIR/"
    [ -f "$LOCAL_DIR/pg_dump_latest.sql.zst" ] && zstd -t "$LOCAL_DIR/pg_dump_latest.sql.zst" && cp -f "$LOCAL_DIR/pg_dump_latest.sql.zst" "$NAS_DIR/pg_dump_$DAY.sql.zst"
    ls -1t "$NAS_DIR"/hermes_core_*.tar.zst 2>/dev/null | tail -n +8 | xargs -r rm -f
    ls -1t "$NAS_DIR"/pg_dump_*.sql.zst 2>/dev/null | tail -n +8 | xargs -r rm -f
  fi
fi
ls -1t "$LOCAL_DIR"/hermes_core_*.tar.zst 2>/dev/null | tail -n +8 | xargs -r rm -f
# 261220: 로컬 NVMe 작업판(백로그_큐) NAS 별도 미러(증분) — 실패해도 기존 백업을 막지 않음
if [ -x /home/fred9303/.hermes/scripts/local_queue_mirror.sh ]; then
  /home/fred9303/.hermes/scripts/local_queue_mirror.sh || echo "WARN local_queue_mirror failed (continuing backup)"
fi
if [[ "$PG_FAIL" -ne 0 && "${NVME_TAR_RC_V1:-1}" != "0" ]]; then
  echo "BACKUP_PARTIAL pg_dump_failed core_archive=$(basename "$OUT")" >&2
  exit 1
fi
if [[ "${NAS_UPLOAD_FAIL:-0}" -ne 0 ]]; then
  echo "BACKUP_PARTIAL nas_upload_failed core_archive=$(basename "$OUT") (로컬 백업·이전 NAS 정상본 보존)" >&2
  exit 1
fi
echo "BACKUP_VERIFIED_OK $(basename "$OUT") $(du -h "$OUT" | cut -f1)"
