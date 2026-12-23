#!/usr/bin/env python3
import argparse, os, sys
def main():
    ap = argparse.ArgumentParser(description="Fast bounded NAS file finder")
    ap.add_argument("keyword", nargs="?", default="")
    ap.add_argument("--root", default="/mnt/nas_10tb/hermes")
    ap.add_argument("--ext", default="")
    ap.add_argument("--depth", type=int, default=4)
    ap.add_argument("--limit", type=int, default=40)
    args = ap.parse_args()
    kw, ext = args.keyword.lower(), args.ext.lower().lstrip(".")
    root = os.path.abspath(args.root)
    if "/인우" in root: sys.exit(2)
    hits, base_d = [], root.rstrip(os.sep).count(os.sep)
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in {"인우", "#recycle", ".git", "__pycache__"}]
        if dp.count(os.sep) - base_d >= args.depth: dns[:] = []
        for fn in fns:
            if ext and not fn.lower().endswith("." + ext): continue
            if kw and kw not in fn.lower() and kw not in dp.lower(): continue
            fp = os.path.join(dp, fn)
            try: sz = os.path.getsize(fp)
            except OSError: sz = 0
            hits.append((sz, fp))
            if len(hits) >= args.limit: break
        if len(hits) >= args.limit: break
    for sz, fp in hits: print(f"{sz/1048576:7.2f}MB | {fp}")
    print(f"TOTAL_SHOWN: {len(hits)}")
if __name__ == "__main__": sys.exit(main())
