#!/usr/bin/env python3
"""Read-only MarkItDown wrapper reusing existing /home/fred9303/.local/bin/markitdown.
Blocks /mnt/nas_10tb/인우, .env, secrets/. Timeout enforced."""
import pathlib, subprocess, sys

BLOCKED = ("/mnt/nas_10tb/인우", ".env", "/secrets/")
BIN = "/home/fred9303/.local/bin/markitdown"

def convert(src: str, timeout_s: int = 30) -> str:
    p = str(pathlib.Path(src).resolve())
    if any(b in p for b in BLOCKED):
        raise PermissionError(f"blocked path: {p}")
    r = subprocess.run([BIN, p], capture_output=True, text=True, timeout=timeout_s)
    if r.returncode != 0:
        raise RuntimeError(f"markitdown rc={r.returncode}: {r.stderr.strip()[:200]}")
    return r.stdout

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: markitdown_convert.py <file>", file=sys.stderr)
        sys.exit(2)
    print(convert(sys.argv[1]))
