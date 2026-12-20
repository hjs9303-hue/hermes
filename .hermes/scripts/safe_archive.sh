#!/usr/bin/env bash
set -euo pipefail
# safe_archive: move file/dir to .hermes/archive/bak/YYYYMMDD preserving path
# 261217-02: 크론이 부르는 래퍼를 옮기지 않는다.
# 261218-10021: 파일·디렉터리 모두 '실제 참조 경로'로 검사하고, 이동 뒤 끊긴 참조를 한 줄 보고한다.
if [ $# -lt 1 ] || [ -z "${1:-}" ] || [ ! -e "$1" ]; then
  echo "Usage: safe_archive.sh <file_or_dir>"
  exit 1
fi
SRC="$(realpath "$1")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GUARD="$SCRIPT_DIR/cron_ref_guard.py"

# 파일과 디렉터리 모두 검사한다(-f 조건 없음). rc=0 이면 참조/보호 대상, 1 이면 이동 가능.
if python3 "$GUARD" --quiet "$SRC"; then
  echo "REFUSED: $(basename "$SRC") 는 크론·코드가 참조하거나 보호 경로입니다. 옮기지 않았습니다."
  exit 3
else
  rc=$?
  if [ "$rc" -ne 1 ]; then
    echo "REFUSED: 참조 가드 실행 실패(rc=$rc). 안전하게 옮기지 않았습니다."
    exit 3
  fi
fi

TS="$(date +%Y%m%d_%H%M%S)"
REL="${SRC#/home/fred9303/}"
DEST="/home/fred9303/.hermes/archive/bak/${TS}/${REL}"
mkdir -p "$(dirname "$DEST")"
mv -f "$SRC" "$DEST"
echo "ARCHIVED: $SRC -> $DEST"

# 이동 직후 참조가 끊긴 경로가 있는지 한 줄로 보고(REF_CHECK: ...)
python3 "$GUARD" --check-broken "$SRC" || true
