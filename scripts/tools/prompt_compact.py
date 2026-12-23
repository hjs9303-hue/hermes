#!/usr/bin/env python3
"""Fail-open lossless prompt compactor (EFF-003 + REPLY #55탄).
Strips trailing spaces and collapses 3+ blank lines outside code fences."""
import sys

def compact(text: str) -> str:
    try:
        out, in_fence, blanks = [], False, 0
        for ln in text.splitlines():
            if ln.strip().startswith("```"):
                in_fence = not in_fence
                blanks = 0
                out.append(ln)
                continue
            if in_fence:
                out.append(ln)
                continue
            s = ln.rstrip()
            if not s:
                blanks += 1
                if blanks <= 1:
                    out.append("")
            else:
                blanks = 0
                out.append(s)
        return "\n".join(out) + ("\n" if text.endswith("\n") else "")
    except Exception:
        return text

if __name__ == "__main__":
    data = sys.stdin.read()
    sys.stdout.write(compact(data))
