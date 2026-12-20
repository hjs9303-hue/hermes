#!/usr/bin/env python3
import concurrent.futures, glob, json, os, pathlib, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
H = {"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}
OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/01_입력_지시서/ocr_검수/진리_이미지113쪽_비전해독.md"
def scan_one(fp):
    req = urllib.request.Request("http://127.0.0.1:8090/vision", data=json.dumps({"image_path": fp, "prompt": "이 문제/해설 이미지를 텍스트·수식·선지·정답까지 빠짐없이 마크다운으로 정리해줘."}).encode(), headers=H)
    res = json.loads(urllib.request.urlopen(req, timeout=60).read().decode())
    return os.path.basename(fp), res.get("answer", "")
def main():
    import argparse
    ap = argparse.ArgumentParser(description="Batch decode Jinri image-only PNGs via /vision")
    ap.add_argument("--dir", default="/mnt/nas_10tb/hermes/04_에이전트_협업/01_입력_지시서/ocr_검수/진리_이미지")
    ap.add_argument("--out", default=OUT)
    args = ap.parse_args()
    pngs = sorted(glob.glob(os.path.join(args.dir, "*.png")))
    if not pngs:
        print("NO_PNG_IN_DIR:", args.dir); return
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(scan_one, pngs))
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("# 진리 이미지 전용 페이지 비전 해독본\n\n")
        for fn, ans in rows:
            f.write(f"## {fn}\n{ans}\n\n")
    print(f"VISION_JINRI_DONE count={len(rows)} out={args.out}")
if __name__ == "__main__": main()
