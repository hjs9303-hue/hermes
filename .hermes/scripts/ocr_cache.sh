#!/bin/bash
# PDF를 OCR하기 전에, 이미 뽑아둔 글이 있는지 봐요. (2원칙 중 1번)
# 사용: ocr_cache.sh <PDF 경로>
# 순서: NAS 거울 먼저, 다음 N100 로컬. 있으면 HIT + 경로, 없으면 MISS.
# 나갈 때 번호: 0=HIT / 1=MISS
set -u
PDF="$1"
NAS_MIRROR="/mnt/nas_10tb/hermes/01_부산교통공사_운전직/처리자료/OCR_캐시/unified_output"
LOCAL_CACHE="/home/fred9303/.hermes/ocr_extraction/unified_output"
if [ ! -f "$PDF" ]; then echo "MISS (파일이 없어요: $PDF)"; exit 1; fi
SHA=$(sha256sum "$PDF" | cut -c1-64)
SUB="${SHA:0:2}"
for BASE in "$NAS_MIRROR" "$LOCAL_CACHE"; do
  HIT="$BASE/$SUB/$SHA.txt"
  if [ -s "$HIT" ]; then echo "HIT $HIT"; exit 0; fi
done
echo "MISS $SHA"
exit 1
