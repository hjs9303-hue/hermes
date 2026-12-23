#!/usr/bin/env python3
import argparse, collections, re, subprocess, sys
def main():
    ap = argparse.ArgumentParser(description="Compress journal or log file into top patterns")
    ap.add_argument("--unit", default="")
    ap.add_argument("--file", default="")
    ap.add_argument("--lines", type=int, default=400)
    args = ap.parse_args()
    if args.unit:
        txt = subprocess.check_output(["journalctl", "--user", "-u", args.unit, "-n", str(args.lines), "--no-pager"], text=True, errors="ignore", timeout=60)
    elif args.file:
        txt = "\n".join(open(args.file, errors="ignore").read().splitlines()[-args.lines:])
    else:
        txt = sys.stdin.read()
    cnt = collections.Counter()
    for line in txt.splitlines():
        if any(k in line.lower() for k in ("err", "fail", "warn", "exception", "timeout", "503", "401")):
            norm = re.sub(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}[^ ]*", "<TS>", line)
            norm = re.sub(r"\b\d+\b", "<N>", norm)
            cnt[norm[:160]] += 1
    for msg, n in cnt.most_common(15): print(f"{n:4d}x | {msg}")
    print("UNIQUE_ISSUES:", len(cnt))
if __name__ == "__main__": sys.exit(main())
