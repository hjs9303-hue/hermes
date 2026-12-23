#!/usr/bin/env python3
"""구조 정본 문서의 AUTO 칸을 지금 숫자로 다시 쓴다. 0토큰, 2026-12-15 pickle_4."""
import glob
import os
import pathlib
import re
import stat
import time

ROOT = pathlib.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유')
QUEUE = ROOT / '백로그_큐'


def count(folder):
    p = QUEUE / folder
    if not p.is_dir():
        return 0
    return len([x for x in p.rglob('*.md') if '.bak' not in x.name])


def newest_doc():
    docs = sorted(glob.glob(str(ROOT / '구조_현행_*.md')))
    docs = [d for d in docs if '.bak' not in d]
    return pathlib.Path(docs[-1]) if docs else None


def timers(directory='/home/fred9303/.config/systemd/user'):
    try:
        return len([n for n in os.listdir(directory) if n.endswith('.timer')])
    except OSError:
        return 0


def main():
    doc = newest_doc()
    if not doc:
        print('no structure doc')
        return 1
    body = '\n'.join([
        '<!-- AUTO:BEGIN -->',
        '- **측정 시각** ' + time.strftime('%Y-%m-%d %H:%M'),
        '- **대기** %d · **진행중** %d · **보류** %d · **제안함** %d' % (
            count('대기'), count('진행중'), count('보류'), count('제안함')),
        '- **편제** 총괄 5 · 실행 7 · 지원 4 (전체 16명)',
        '- **타이머** %d개 (보호 규칙: 신규 생성 금지)' % timers(),
        '- 이 칸은 struct_auto.py 가 다시 씁니다 — 손으로 고치지 않는다',
        '<!-- AUTO:END -->',
    ])
    mode = doc.stat().st_mode
    ro = not (mode & stat.S_IWUSR)
    try:
        if ro:
            doc.chmod(0o644)
        s = doc.read_text(encoding='utf-8')
        if '<!-- AUTO:BEGIN -->' not in s:
            print('no AUTO marker')
            return 0
        s2 = re.sub(r'<!-- AUTO:BEGIN -->.*?<!-- AUTO:END -->', body, s, flags=re.S)
        if s2 != s:
            doc.write_text(s2, encoding='utf-8')
            print('updated', doc.name)
        else:
            print('unchanged')
    finally:
        if ro:
            doc.chmod(0o444)
    return 0


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
