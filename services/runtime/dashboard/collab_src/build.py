#!/usr/bin/env python3
import hashlib, json, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parent
MAN = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
TARGET = (ROOT / MAN["target"]).resolve()

def assemble() -> bytes:
    chunks = [(ROOT / "modules" / name).read_bytes() for name in MAN["parts"]]
    return b"".join(chunks)

def build(check_only: bool = False) -> int:
    data = assemble()
    new_sha = hashlib.sha256(data).hexdigest()
    cur_sha = hashlib.sha256(TARGET.read_bytes()).hexdigest() if TARGET.exists() else ""
    if check_only:
        ok = (new_sha == cur_sha)
        print(f"check={'OK' if ok else 'DIFF'} parts={len(MAN['parts'])} bytes={len(data)} sha={new_sha[:12]}")
        return 0 if ok else 1
    TARGET.write_bytes(data)
    print(f"built parts={len(MAN['parts'])} bytes={len(data)} sha={new_sha[:12]}")
    return 0

USAGE = "사용법: build.py [--check|--write]  (인자 없음/--write=조립해서 collab.html 쓰기, --check=검사만, -h/--help=이 도움말)"
if __name__ == "__main__":
    _args = sys.argv[1:]
    if _args in (["-h"], ["--help"]):
        print(USAGE); sys.exit(0)
    if _args not in ([], ["--check"], ["--write"]):
        print(USAGE, file=sys.stderr); sys.exit(2)
    sys.exit(build(check_only=_args == ["--check"]))
