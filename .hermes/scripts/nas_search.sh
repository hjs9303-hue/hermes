#!/bin/bash
# NAS에 뭐가 있는지 먼저 찾아요. (2원칙 중 1번)
# 브리지 NAS 목록(28,857개 파일)을 직접 물어봐요. find나 grep -r 대신 이걸 써요.
# 사용: nas_search.sh <찾을 말> [몇 개까지, 기본 20]
# 예: nas_search.sh 부교공_진리해설 10
set -u
DB="/home/fred9303/hot_cache/nas_index.db"
Q="${1:-}"
N="${2:-20}"
if [ -z "$Q" ]; then echo "찾을 말을 적어주세요. 예: nas_search.sh 부교공"; exit 2; fi
case "$Q" in *['$`";']* | *$'\n'*) echo "찾을 말에 \$ \` \" ; 는 못 써요."; exit 2;; esac
if [ ! -f "$DB" ]; then echo "NAS 목록 파일이 없어요. 브리지 /nas/search를 써요."; exit 3; fi
# ' % _ 를 찾아도 안전하게 바꿔요.
ESC=$(printf '%s' "$Q" | sed -e "s/'/''/g" -e 's/%/\\%/g' -e 's/_/\\_/g')
sqlite3 -readonly -noheader -list "$DB" \
  "SELECT path FROM files WHERE name LIKE '%${ESC}%' ESCAPE '\' ORDER BY mtime DESC LIMIT ${N};"
