#!/usr/bin/env python3
import os, sys, subprocess

def main():
    if len(sys.argv) < 2:
        print("usage: safe_read.py <file> [query]")
        sys.exit(1)
    fp = sys.argv[1]
    q = sys.argv[2] if len(sys.argv) > 2 else ""
    if not os.path.isfile(fp):
        print(f"NOT_FOUND: {fp}")
        sys.exit(1)
    lines = open(fp, encoding="utf-8", errors="ignore").read().splitlines()
    if len(lines) <= 200 and not q:
        print("\n".join(lines))
        return
    idx = os.path.basename(fp).replace(".", "_")[:24]
    cc = os.path.expanduser("~/.hermes/scripts/ctx_compress.py")
    subprocess.run(["python3", cc, "--index", idx, "--file", fp], capture_output=True, timeout=60)
    cmd = ["python3", cc, "--index", idx, "--query", q or "핵심 요약 P0"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    out = r.stdout.strip()
    if out:
        print(f"[safe_read: {len(lines)}줄 -> 압축검색]\n" + out)
    else:
        print(f"[safe_read: {len(lines)}줄 -> 앞/뒤 30줄]\n" + "\n".join(lines[:30] + ["..."] + lines[-15:]))

if __name__ == "__main__":
    main()
