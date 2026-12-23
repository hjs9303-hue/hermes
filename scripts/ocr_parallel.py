#!/usr/bin/env python3
import argparse, concurrent.futures, os, pathlib, shutil, subprocess, sys, time
def _ocr_one(args):
    idx, img_path = args
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    r = subprocess.run(["nice", "-n", "19", "tesseract", str(img_path), "stdout", "-l", "kor+eng", "--psm", "6"], capture_output=True, text=True, env=env, timeout=120)
    return idx, r.stdout
def main():
    ap = argparse.ArgumentParser(description="3-worker parallel Tesseract OCR using /dev/shm RAM disk")
    ap.add_argument("pdf")
    ap.add_argument("--out", default="")
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    import pymupdf as fitz
    t0 = time.time()
    work = pathlib.Path("/dev/shm/hermes_work") / f"ocr_{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(args.pdf)
    imgs = []
    for i, page in enumerate(doc):
        pix = page.get_pixmap(dpi=220)
        ip = work / f"p{i+1:04d}.png"
        pix.save(str(ip))
        imgs.append((i+1, ip))
    results = []
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
        for idx, txt in ex.map(_ocr_one, imgs):
            results.append((idx, txt))
    results.sort()
    out_txt = "\n\n".join(f"<!-- p.{idx} -->\n{txt.strip()}" for idx, txt in results)
    if args.out: pathlib.Path(args.out).write_text(out_txt, encoding="utf-8")
    else: print(out_txt[:1000])
    shutil.rmtree(work, ignore_errors=True)
    print(f"OCR_PAR_OK pages={len(imgs)} workers={args.workers} elapsed={time.time()-t0:.2f}s", file=sys.stderr)
if __name__ == "__main__": main()
