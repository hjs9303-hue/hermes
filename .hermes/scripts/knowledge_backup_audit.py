#!/usr/bin/env python3
import glob, os, time
BDIR = "/home/fred9303/.hermes/learning/backups"
files = sorted([(os.path.getmtime(p), os.path.getsize(p), os.path.basename(p)) for p in glob.glob(BDIR + "/*.db")], reverse=True)
print(f"TOTAL_KNOWLEDGE_BACKUPS: {len(files)}, TOTAL_MB: {sum(f[1] for f in files)/1048576:.1f}")
for i, (mt, sz, fn) in enumerate(files[:10]):
    print(f"{'KEEP' if i < 4 else 'CANDIDATE'} | {sz/1048576:.1f}MB | {fn}")
