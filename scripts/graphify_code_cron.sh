#!/bin/bash
# 270101 graphify 코드 그래프 0토큰 일1회 갱신 (매일 04:55 크론 · 인자 없음)
#   1) extract --code-only --no-cluster --exclude (AST만, LLM 0토큰, 증분 갱신)
#   2) cluster-only --no-label --no-viz (Louvain 군집·GRAPH_REPORT 갱신, 0토큰)
#   ※ graphify update 금지(--out 무시하고 스캔 폴더에 graphify-out 생성).
#   1초 롤백: GRAPHIFY_CODE_CRON_V1=0 → 아무것도 안 하고 rc=0 종료.
set -u
if [ "${GRAPHIFY_CODE_CRON_V1:-1}" = "0" ]; then
  echo "[graphify_code_cron] skipped (GRAPHIFY_CODE_CRON_V1=0)"
  exit 0
fi
cd /home/fred9303/.hermes/data/graphify_code || exit 1
G=/home/fred9303/.local/bin/graphify
export PYTHONDONTWRITEBYTECODE=1
echo "[graphify_code_cron] start $(date)"
"$G" extract /home/fred9303/.hermes/scripts --code-only --no-cluster \
  --exclude "_archive*" --exclude "backups*" --exclude "split_drafts_*" --exclude "_staging*" \
  --out /home/fred9303/.hermes/data/graphify_code
rc=$?
echo "[graphify_code_cron] extract rc=$rc $(date)"
if [ "$rc" -ne 0 ]; then
  exit "$rc"
fi
"$G" cluster-only /home/fred9303/.hermes/data/graphify_code --no-label --no-viz
rc2=$?
echo "[graphify_code_cron] cluster-only rc=$rc2 $(date)"
if [ "$rc2" -eq 0 ] && [ "${GF_OSS_WIRE_V1:-1}" != "0" ]; then
  python3 /home/fred9303/.hermes/scripts/build_file_graph.py
  rc3=$?
  echo "[graphify_code_cron] build_file_graph rc=$rc3 $(date)"
fi
exit "$rc2"
