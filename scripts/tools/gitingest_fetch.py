#!/usr/bin/env python3
"""Read-only GitHub repo summary wrapper (MIT coderamp-labs/gitingest).
Gracefully checks if gitingest is installed; enforces timeout & blocks local secrets."""
import shutil, subprocess, sys

def main() -> int:
    if len(sys.argv) < 2:
        print("usage: gitingest_fetch.py <https://github.com/owner/repo>", file=sys.stderr)
        return 2
    url = sys.argv[1].strip()
    if not url.startswith("https://github.com/"):
        print("error: public https://github.com/ URLs only", file=sys.stderr)
        return 2
    exe = shutil.which("gitingest")
    if not exe:
        print("gitingest CLI not installed yet (install via: uv tool install gitingest)", file=sys.stderr)
        return 3
    r = subprocess.run([exe, url, "-o", "-"], capture_output=True, text=True, timeout=45)
    print(r.stdout[:20000])
    return r.returncode

if __name__ == "__main__":
    sys.exit(main())
