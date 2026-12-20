#!/usr/bin/env python3
import argparse, os, pathlib, shutil, subprocess, sys
def main():
    ap = argparse.ArgumentParser(description="Chunk large PDF into 50p batches on /dev/shm and OCR in parallel")
    ap.add_argument("pdf")
    ap.add_argument("--chunk", type=int, default=50)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    import pymupdf as fitz
    doc = fitz.open(args.pdf)
    work = pathlib.Path("/dev/shm/hermes_work") / f"split_{os.getpid()}"
    work.mkdir(parents=True, exist_ok=True)
    parts = []
    for s in range(0, len(doc), args.chunk):
        e = min(len(doc), s + args.chunk)
        sub = fitz.open()
        sub.insert_pdf(doc, from_page=s, to_page=e-1)
        sp = work / f"chunk_{s+1}_{e}.pdf"
        tp = work / f"chunk_{s+1}_{e}.txt"
        sub.save(str(sp)); sub.close()
        subprocess.run([str(pathlib.Path.home() / ".local/bin/ocr_parallel"), str(sp), "--out", str(tp)], check=True)
        parts.append(tp.read_text(encoding="utf-8", errors="ignore"))
    pathlib.Path(args.out).write_text("\n\n".join(parts), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    print(f"SPLIT_OCR_DONE pages={len(doc)} out={args.out}")
if __name__ == "__main__": main()
