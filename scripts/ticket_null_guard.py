#!/usr/bin/env python3
"""티켓 파일 널 바이트 검사기 (261220-1017).
동시 쓰기로 파일 중간이 널 바이트로 비는 깨짐을 완료 전·주기 검사에서 잡는다.
사용: ticket_null_guard.py 파일...  (널 있으면 종료코드 1, 없으면 0)
인자 없이 실행하면 도움말만 찍고 0으로 끝난다."""
import sys
from pathlib import Path

def null_count(p):
    return Path(p).read_bytes().count(b"\x00")

def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    bad = 0
    for name in argv:
        p = Path(name)
        if not p.exists():
            print(f"없음: {name}")
            bad += 1
            continue
        n = null_count(p)
        print(f"{name}: 널 {n}개")
        if n:
            bad += 1
    return 1 if bad else 0

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
