#!/usr/bin/env python3
"""일 시작 전에 관련 정예 교훈·조사기록·스킬을 찾아 붙인다.

2026-12-17 (261217-9905) 통폐합: 교훈 부분은 정본 lesson_store.py 읽기 한 곳만 쓴다.
남은 것(조사기록 qlog·스킬 라우터·옛 대화)은 그대로 둔다 — 교훈이 아니라 다른 저장소다.

사용: lesson_attach.py "티켓 제목"
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHARED = Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유')
STORE = HERE / 'lesson_store.py'


def run(cmd, limit=12):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        lines = [l for l in (r.stdout or '').splitlines() if l.strip()]
        return lines[:limit] if lines else ['(관련 기록 없음)']
    except Exception as e:
        return ['(조회 실패: %s)' % e]


def main():
    title = ' '.join(sys.argv[1:]).strip()
    if not title:
        print('사용: lesson_attach.py "티켓 제목"')
        return 2
    print('[먼저 볼 것] %s' % title)
    try:
        import datetime
        log = SHARED / '지표' / '교훈사용기록.txt'
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open('a', encoding='utf-8') as fh:
            fh.write('%s %s\n' % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), title))
    except Exception:
        pass

    print('관련 교훈:')
    try:
        r = subprocess.run([sys.executable, str(STORE), 'read', title, '--limit', '5'],
                           capture_output=True, text=True, timeout=20)
        out = (r.stdout or '').strip()
        if not out or out.startswith('(관련'):
            print('  (관련 기록 없음)')
        else:
            for line in out.splitlines():
                print('  ' + line)
    except Exception as e:
        print('  (조회 실패: %s)' % e)

    print('조사기록:')
    word = title.split()[0] if title.split() else title
    try:
        r = subprocess.run([sys.executable, str(HERE / 'qlog.py'), 'find', word],
                           capture_output=True, text=True, timeout=15)
        hits = json.loads(r.stdout).get('hits', [])[:3]
        if hits:
            for h in hits:
                print('  ' + str(h.get('question', ''))[:100])
        else:
            print('  (관련 기록 없음)')
    except Exception as e:
        print('  (조회 실패: %s)' % e)

    print('맞는 스킬:')
    for l in run([sys.executable, str(SHARED / '스킬' / 'skill_router.py'), title], 6):
        print('  ' + l)
    return 0


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
