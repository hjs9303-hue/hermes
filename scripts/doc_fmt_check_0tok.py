#!/usr/bin/env python3
"""Read-only 0-token markdown format checker (advisory only, never overwrites)."""
import re, sys
from pathlib import Path

def needs_format(text: str) -> bool:
    t = text.replace("\r\n", "\n").replace("\r", "\n")
    t = "\n".join(ln.rstrip(" \t") for ln in t.split("\n"))
    t = re.sub(r"\n{4,}", "\n\n\n", t)
    if t and not t.endswith("\n"):
        t += "\n"
    return t != text

def main(paths):
    flagged = []
    for raw in paths:
        p = Path(raw)
        if not p.is_file() or p.suffix.lower() != ".md" or ".bak" in p.name:
            continue
        try:
            if needs_format(p.read_text(encoding="utf-8")):
                flagged.append(str(p))
        except Exception:
            pass
    print(f"CHECKED={len(paths)} FLAGGED={len(flagged)}")
    for f in flagged[:50]:
        print(f"  NEEDS_FMT: {f}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
