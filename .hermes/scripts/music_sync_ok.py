#!/usr/bin/env python3
"""music_sync_ok.py — 음악앱 '라이브 = 모듈 빌드' 인지 한 줄로 판정한다.

`music_sync_gate.py` 를 돌려 '본문_같음' 이 true 면 종료코드 0, 아니면 1.
티켓 verify_cmd 에 따옴표를 여러 겹 쓰지 않으려고 만든 얇은 껍데기(261213-115).
"""
import json
import os
import subprocess
import sys

USAGE = "사용법: music_sync_ok.py [--help]\n  인자 없이 실행하면 라이브와 모듈 빌드본이 같은지 판정합니다(같으면 종료코드 0).\n  -h/--help: 이 도움말만 보여주고 판정 없이 끝납니다."

def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE); return 0
    if args:
        print(USAGE, file=sys.stderr); return 2
    GATE = os.path.expanduser("~/.hermes/scripts/music_sync_gate.py")

    try:
        r = subprocess.run([sys.executable, GATE], capture_output=True, text=True, timeout=300)
    except (subprocess.TimeoutExpired, OSError) as e:
        # 261220-270: 시간초과·게이트 실행 불가는 traceback이 아니라 판정 실패(rc1)
        print("판정 실패:", type(e).__name__, e)
        return 1
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        print("판정 실패:", (r.stdout or r.stderr)[-300:])
        return 1
    # 261220-194: 사전이 아닌 게이트 출력은 죽지 말고 판정 실패로 돌려준다
    if not isinstance(d, dict):
        print("판정 실패:", (r.stdout or r.stderr)[-300:])
        return 1

    # 261220-1432: 문자열 false·게이트 실패를 통과로 읽지 않는다
    same = d.get("본문_같음") is True and r.returncode == 0
    print(("통과 — 라이브 = 빌드본" if same else "어긋남 — --write 금지"),
          "| 라이브", d.get("라이브_md5"), "| 빌드본", d.get("빌드본_md5"))
    return 0 if same else 1

if __name__ == "__main__":
    raise SystemExit(main())
