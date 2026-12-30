#!/usr/bin/env bash
# SPEED_PACK_V1 · fast_index_lookup 공용 CLI 래퍼 (Step 1 · 읽기 전용 실배선)
# 스위치: SPEED_PACK_V1 기본 "1"(ON) · 0=롤백 → 모듈이 DISABLED JSON 출력 (261229 기본 ON 승격)
# DB:   ~/.hermes/data/speed_pack_fast_index.db  (운영 nvme_fts_index.db 무접촉)
# 사본: ~/.hermes/data/speed_pack_sources/  ← NAS 원본 이름 변경 없이 SSD 사본만 모듈이 요구하는 3개 이름으로 유지
#
# 사용:
#   SPEED_PACK_V1=1 ~/.hermes/scripts/speed_fast_index.sh refresh
#   SPEED_PACK_V1=1 ~/.hermes/scripts/speed_fast_index.sh search "교번표"
#   ~/.hermes/scripts/speed_fast_index.sh status
set -u
export SPEED_PACK_V1="${SPEED_PACK_V1:-1}"
# 261229 SPEED_DIRECT_SOURCE_V1: 기본 1 = NAS 원본 3파일 직독(사본 갱신 0) · 0 = 예전 SSD 사본 경로(롤백)
export SPEED_DIRECT_SOURCE_V1="${SPEED_DIRECT_SOURCE_V1:-1}"

HOME_DIR="${HOME:-/home/fred9303}"
MODULE="$HOME_DIR/.hermes/scripts/speed_pack_modules/fast_index_lookup.py"
WARM_MODULE="$HOME_DIR/.hermes/scripts/speed_pack_modules/fast_index_warm.py"
DB="$HOME_DIR/.hermes/data/speed_pack_fast_index.db"
SRC_DIR="$HOME_DIR/.hermes/data/speed_pack_sources"

SHARE="/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
D1="$SRC_DIR/조사지도_INDEX.md";         N1="$SHARE/조사지도/INDEX.md"
D2="$SRC_DIR/그래프_맵.md";              N2="$SHARE/조사지도/그래프_맵.md"
D3="$SRC_DIR/기존_티켓_1줄_색인.md";      N3="$SHARE/기존_티켓_1줄_색인.md"

action="${1:-}"
shift || true

sync_one() {
  local src="$1" dst="$2" tmp
  [ -r "$src" ] || { echo "SOURCE_MISSING: $src" >&2; return 2; }
  if [ -f "$dst" ] && cmp -s "$src" "$dst"; then
    return 0
  fi
  tmp="$dst.tmp.$$"
  # 내용이 다를 때만 SSD 사본을 원자적으로 교체하고, 사본 mtime을 지금 시각으로 갱신한다
  # (원본 mtime이 그대로인 편집이라도 모듈 증분 갱신이 놓치지 않게).
  cp -p "$src" "$tmp" && mv -f "$tmp" "$dst" && touch "$dst"
}

case "$action" in
  refresh)
    case "$(printf '%s' "$SPEED_DIRECT_SOURCE_V1" | tr '[:upper:]' '[:lower:]')" in
      0|false|off|no)
        if [ "$SPEED_PACK_V1" = "1" ]; then
          mkdir -p "$SRC_DIR" || exit 2
          sync_one "$N1" "$D1" || exit 2
          sync_one "$N2" "$D2" || exit 2
          sync_one "$N3" "$D3" || exit 2
        fi
        exec python3 "$MODULE" --db "$DB" refresh --source "$D1" --source "$D2" --source "$D3"
        ;;
    esac
    # 261229 SPEED_DIRECT_SOURCE_V1=1(기본): 사본 복사·touch 없이 NAS 원본을 그대로 색인한다.
    exec python3 "$MODULE" --db "$DB" refresh --source "$N1" --source "$N2" --source "$N3"
    ;;
  search)
    [ $# -ge 1 ] || { echo "usage: speed_fast_index.sh search <question>" >&2; exit 64; }
    # 261230 PLUG_SPEED_261230: SPEED_PACK_V1=1 이면 기존 웜 소켓 서버(fast_index_warm.py)로 먼저 조회한다.
    #   서버는 첫 조회 때 그 모듈이 자동 기동하고 유휴 180초 뒤 스스로 종료한다(nice19·단일 flock·새 타이머 0).
    #   웜 응답이 OK 가 아니거나 모듈이 없으면 기존 콜드 CLI(fast_index_lookup.py)로 폴백한다.
    #   롤백: SPEED_PACK_V1=0 → 웜 0 · 콜드 DISABLED(기존 롤백 그대로).
    if [ "$SPEED_PACK_V1" = "1" ] && [ -f "$WARM_MODULE" ]; then
      _warm_out="$(python3 "$WARM_MODULE" --query "$1" 2>/dev/null || true)"
      case "$_warm_out" in
        *'"status":"OK"'*) [ -n "$_warm_out" ] && { printf '%s\n' "$_warm_out"; exit 0; } ;;
      esac
    fi
    exec python3 "$MODULE" --db "$DB" search "$1"
    ;;
  status)
    python3 - "$DB" "$SRC_DIR" "$N1" "$N2" "$N3" <<'PY'
import hashlib, json, os, pathlib, sys
db = pathlib.Path(sys.argv[1]); src_dir = pathlib.Path(sys.argv[2])
out = {"switch": os.getenv("SPEED_PACK_V1", "1"),
       "enabled": os.getenv("SPEED_PACK_V1", "1") == "1",
       "direct_source_flag": os.getenv("SPEED_DIRECT_SOURCE_V1", "1").strip().lower() not in ("0", "false", "off", "no"),
       "db": str(db), "db_exists": db.exists(),
       "db_bytes": db.stat().st_size if db.exists() else 0,
       "sources": []}
names = ["조사지도_INDEX.md", "그래프_맵.md", "기존_티켓_1줄_색인.md"]
for i, n in enumerate(names):
    p = src_dir / n
    nas = pathlib.Path(sys.argv[3 + i])
    item = {"name": n, "copy": str(p), "copy_exists": p.exists(), "nas": str(nas)}
    if p.exists():
        b = p.read_bytes()
        item.update(copy_bytes=len(b),
                    copy_sha256=hashlib.sha256(b).hexdigest()[:16],
                    copy_mtime_ns=p.stat().st_mtime_ns)
    try:
        st = nas.stat()
        item.update(nas_exists=True, nas_bytes=st.st_size, nas_mtime_ns=st.st_mtime_ns)
    except OSError:
        item["nas_exists"] = False
    out["sources"].append(item)
print(json.dumps(out, ensure_ascii=False))
PY
    ;;
  *)
    echo "usage: speed_fast_index.sh {refresh|search <question>|status}" >&2
    exit 64
    ;;
esac
