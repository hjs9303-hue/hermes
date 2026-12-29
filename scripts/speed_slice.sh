#!/usr/bin/env bash
# SPEED_PACK_V1 · code_slice 공용 CLI 래퍼 (Step 1 · 읽기 전용 실배선)
# 스위치: SPEED_PACK_V1 기본 "1"(ON) · 0=롤백 → CODE_SLICE_DISABLED=1 delete=0 (261229 기본 ON 승격)
# 롤백 1줄: SPEED_PACK_V1=0
#
# 사용:
#   SPEED_PACK_V1=1 ~/.hermes/scripts/speed_slice.sh --file ~/.hermes/scripts/work_core.py --symbol stage_verify
#   SPEED_PACK_V1=1 ~/.hermes/scripts/speed_slice.sh --file ~/.hermes/scripts/work_core.py --lines 4969:5117
set -u
export SPEED_PACK_V1="${SPEED_PACK_V1:-1}"
MODULE="${HOME:-/home/fred9303}/.hermes/scripts/speed_pack_modules/code_slice.py"
exec python3 "$MODULE" "$@"
