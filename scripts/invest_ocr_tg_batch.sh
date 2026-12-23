#!/bin/bash
# 텔레그램 채널 자료 이미지 OCR — 배치 단위 실행 (CIFS 32,769장 → 한 번에 다 돌리면 멈춤)
# 사용법: invest_ocr_tg_batch.sh [배치크기=150]
set -u
export OMP_THREAD_LIMIT=1   # tesseract OpenMP 스레드가 놀며 CPU를 태우지 않게 1로 고정
export OMP_THREADS=1
LIMIT=${1:-150}
OUT=/home/fred9303/hot_cache/invest_ocr_out
LIST=/home/fred9303/hot_cache/tg_imgs.txt
D="/mnt/nas_10tb/hermes/02_투자_자산/투자자료/텔레그램 채널 자료"
mkdir -p "$OUT" /tmp/ocr_stage
if [ ! -s "$LIST" ] || [ $(find "$LIST" -mmin +1440 2>/dev/null | wc -l) -eq 1 ]; then
  timeout 300 find "$D" -type f \( -iname "*.png" -o -iname "*.jpg" -o -iname "*.jpeg" -o -iname "*.webp" \) 2>/dev/null | grep -v "_thumb" > "$LIST"
fi
TOTAL=$(wc -l < "$LIST")
# 261216-221: 어두운(검은 배경) 이미지는 그대로 OCR 하면 결과가 0 이라 매번 같은 150장만 돌았다.
#   → 미리 밝기를 재서 INVERT/PLAIN 표시를 붙이고, ocr_one 이 그에 맞게 뒤집어 읽는다.
python3 - "$OUT" "$LIMIT" <<PY > /tmp/ocr_todo.txt
import sys, pathlib
out = pathlib.Path(sys.argv[1]); limit = int(sys.argv[2])
done = {p.stem for p in out.glob("*.txt")}
try:
    from PIL import Image
except Exception:
    Image = None
todo = []
for line in open("$LIST", encoding="utf-8", errors="replace"):
    p = line.strip()
    if not p: continue
    if pathlib.Path(p).stem in done: continue
    flag = "PLAIN"
    if Image is not None:
        try:
            im = Image.open(p).convert("L").resize((32, 32))
            px = im.tobytes()
            if sum(px) / max(1, len(px)) < 110:
                flag = "INVERT"
        except Exception:
            pass
    todo.append(flag + "\t" + p)
    if len(todo) >= limit: break
print("\n".join(todo))
PY
TODO=$(wc -l < /tmp/ocr_todo.txt)
echo "total=$TOTAL todo_batch=$TODO $(date +%H:%M:%S)"
ocr_one() {
  spec="$1"
  flag="${spec%%$'\t'*}"
  fp="${spec#*$'\t'}"
  stem=$(basename "$fp"); stem="${stem%.*}"
  tmp=/tmp/ocr_stage/"$stem".img
  if ! cp "$fp" "$tmp" 2>/dev/null; then
    printf "# %s\n(원본 복사 실패 — OCR 불가로 표시)\n" "$fp" > "$OUT/$stem.txt"
    return 0
  fi
  src="$tmp"
  if [ "$flag" = "INVERT" ]; then
    if python3 -c "from PIL import Image, ImageOps; ImageOps.invert(Image.open('$tmp').convert('RGB')).save('$tmp.png')" 2>/dev/null; then
      src="$tmp.png"
    fi
  fi
  txt=$(timeout 90 nice -n 15 tesseract "$src" stdout -l kor+eng --psm 6 2>/dev/null)
  if [ -z "$txt" ]; then
    txt=$(timeout 90 nice -n 15 tesseract "$src" stdout -l kor+eng --psm 11 2>/dev/null)
  fi
  # 결과가 비어도 파일을 남긴다 — 안 남기면 같은 이미지가 매 배치마다 다시 잡혀 진전이 0 이 된다.
  printf "# %s\n%s\n" "$fp" "$txt" > "$OUT/$stem.txt"
  rm -f "$tmp" "$tmp.png"
}
export -f ocr_one; export OUT
tr "\n" "\0" < /tmp/ocr_todo.txt | xargs -0 -r -P 2 -I{} bash -c 'ocr_one "$1"' _ {}
echo "done=$(ls "$OUT" | wc -l) total=$TOTAL $(date +%H:%M:%S)"
