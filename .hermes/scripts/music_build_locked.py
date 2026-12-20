#!/usr/bin/env python3
"""music_build_locked — 모듈 여러 명이 고쳐도 빌드는 한 번에 하나만 (2026-12-14 키링1)

여러 사람이 music_src/modules/*.js 를 각자 고친 뒤 각자 build.py --write 를 돌리면
같은 라이브 music.html 을 동시에 덮어써 마지막 사람 것만 남는다. 이 래퍼는 파일 락으로
빌드를 직렬화하고, 빌드 뒤 검증까지 한 번에 한다.

쓰는 법
  python3 ~/.hermes/scripts/music_build_locked.py           # 검사만(dry-run)
  python3 ~/.hermes/scripts/music_build_locked.py --write   # 실제 반영 + 검증
"""
import fcntl
import json
import os
import subprocess
import sys
import time

D = os.path.expanduser('~/.hermes/services/runtime/dashboard')
SRC = os.path.join(D, 'music_src')
LOCK = '/tmp/music_build.lock'
VERIFY = os.path.expanduser('~/.hermes/tmp/verify_136_pk2.py')


def run():
    args = [sys.executable, os.path.join(SRC, 'build.py')]
    if '--write' in sys.argv:
        args.append('--write')
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=240, cwd=SRC)
    except subprocess.TimeoutExpired:
        print('build 시간초과 (240초)')
        return 1
    out = {}
    try:
        out = json.loads(r.stdout)
    except Exception:
        print('build 출력 파싱 실패 rc=%s' % r.returncode)
        print((r.stdout or '')[-600:])
        print((r.stderr or '')[-400:])
        return 1
    if not isinstance(out, dict):
        print('build 출력 모양 이상 rc=%s: 사전이 아님(%s)' % (r.returncode, type(out).__name__))
        print((r.stdout or '')[-600:])
        return 1
    print(json.dumps({k: out.get(k) for k in (
        'slices', 'modules_drift', 'body_identical', 'html_identical_to_live', 'written')},
        ensure_ascii=False))
    # 261220-1751D: 빈 사전·필수 키 없음·실패 이유를 검사 성공으로 숨기지 않는다
    _need = ('slices', 'modules_drift', 'body_identical', 'html_identical_to_live', 'written')
    if out.get('why') or out.get('error'):
        print('!! 빌드 실패:', out.get('why') or out.get('error'))
        return 1
    if any(k not in out for k in _need) or not isinstance(out.get('slices'), int) or isinstance(out.get('slices'), bool):
        print('!! 빌드 출력 모양 이상: 필수 키가 없거나 slices가 숫자가 아님')
        return 1
    if r.returncode != 0:
        print('!! 빌드 실패 rc=%s' % r.returncode)
        print((r.stderr or '')[-400:])
        return 1

    if '--write' not in sys.argv:
        print('검사만. 반영하려면 --write')
        return 0
    if out.get('written') is not True:
        print('!! 반영 안 됨:', out.get('why') or out.get('error') or '이유 없음')
        return 2

    if not os.path.exists(VERIFY):
        print('!! 검증기 없음 — 반영 검증 못 함')
        return 3
    try:
        v = subprocess.run([sys.executable, VERIFY], capture_output=True, text=True, timeout=240, cwd=D)
    except (subprocess.TimeoutExpired, OSError) as e:
        print('!! 검증 실행 실패:', type(e).__name__, str(e)[:160])
        return 3
    tail = [l for l in (v.stdout or '').splitlines() if l.strip()][-3:]
    print('검증:', ' | '.join(tail))
    return 0 if v.returncode == 0 else 3


USAGE = '사용법: python3 music_build_locked.py [--write]  (인자 없음: 검사만, --write: 실제 반영+검증)'


def main():
    args = sys.argv[1:]
    if any(a not in ('--write', '-h', '--help') for a in args):
        print(USAGE, file=sys.stderr)
        return 2
    if '-h' in args or '--help' in args:
        print(USAGE)
        return 0
    try:
        fd = open(LOCK, 'w')
    except OSError as e:
        print('!! 빌드 잠금 파일 못 엶:', str(e)[:160])
        return 4
    waited = 0.0
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except BlockingIOError:
            if waited == 0:
                print('다른 사람이 빌드 중 — 기다립니다(최대 300초)')
            time.sleep(2)
            waited += 2
            if waited > 300:
                print('!! 빌드 락 300초 초과. 나중에 다시')
                fd.close()
                return 4
    try:
        fd.write('%d %s\n' % (os.getpid(), time.strftime('%F %T')))
        fd.flush()
        return run()
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        fd.close()


if __name__ == '__main__':
    sys.exit(main())
