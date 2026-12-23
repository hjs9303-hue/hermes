#!/bin/bash
set -euo pipefail
# cross_profile_edit.sh - global/shared 경로를 단일 명령으로 편집
# 사용: bash cross_profile_edit.sh <경로> <백업접미사> --
#       -- 뒤에 stdin으로 새 파일 내용 전달
# 특징: 기존 파일 백업(.bak/<suffix>) 후 원자 덮어쓰기
if [ $# -lt 3 ]; then
  echo "Usage: $0 <path> <backup_suffix> --" >&2
  exit 1
fi
target="$1"; shift
suffix="$1"; shift
if [ "$1" != "--" ]; then
  echo "expected '--' before content" >&2
  exit 1
fi
shift
if [ ! -e "$target" ]; then
  echo "TARGET_MISSING $target" >&2
  exit 1
fi
backup="/home/fred9303/.hermes/backups/cross_profile_edits/${target//\//_}.${suffix}.bak"
mkdir -p "$(dirname "$backup")"
cp -f "$target" "$backup"
tmp="$(mktemp "${target}.tmp.XXXXXX")"
cat > "$tmp"
mv -f "$tmp" "$target"
echo "OK backup=$backup target=$target"
