#!/usr/bin/env python3
import argparse, collections, hashlib, os, sys
def main():
    ap = argparse.ArgumentParser(description="Read-only duplicate file scanner")
    ap.add_argument("root")
    ap.add_argument("--min-kb", type=int, default=100)
    args = ap.parse_args()
    if "/인우" in args.root: sys.exit(2)
    by_sz = collections.defaultdict(list)
    for dp, dns, fns in os.walk(args.root):
        dns[:] = [d for d in dns if d not in {"인우", "#recycle", "99_구판"}]
        for fn in fns:
            fp = os.path.join(dp, fn)
            try:
                sz = os.path.getsize(fp)
                if sz >= args.min_kb * 1024: by_sz[sz].append(fp)
            except OSError: pass
    dups = 0
    for sz, paths in by_sz.items():
        if len(paths) < 2: continue
        by_h = collections.defaultdict(list)
        for p in paths:
            by_h[hashlib.md5(open(p,"rb").read(262144)).hexdigest()].append(p)
        for ps in by_h.values():
            if len(ps) > 1:
                dups += 1
                print(f"DUP ({sz/1048576:.2f}MB): " + " == ".join(ps))
    print("DUP_GROUPS:", dups)
if __name__ == "__main__": sys.exit(main())
