#!/usr/bin/env python3
"""무인자 감시자용 공통 인자 가드 (261220-338).

상시/타이머로 무인자 실행되는 스크립트에 붙인다:
  -h/--help -> 사용법 출력 rc0, 그 밖의 인자 -> 사용법 stderr rc2, 무인자 -> 그대로 진행.
인자를 받는 도구(argparse 등)에는 쓰지 않는다.
"""
import sys


def guard_no_args(usage, argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(usage)
        raise SystemExit(0)
    if args:
        print(usage, file=sys.stderr)
        raise SystemExit(2)
    return None


if __name__ == "__main__":
    guard_no_args("사용법: arg_guard.py  (라이브러리 — 무인자만 통과)")
    print("arg_guard ok (무인자 통과)")
