#!/usr/bin/env python3
"""승인된 제안서에 티켓 결과를 되돌려 쓴다(261214-53). 0토큰, 2026-12-15 pickle_4.

동작:
  제안함/*.md 중 본문에 티켓 번호(예 261215-12)가 있고 아직 결과 절이 없는 것만 본다.
  그 티켓이 완료/ 또는 취소/ 에 있으면 제안서 끝에 결과 한 절을 붙인다.
  티켓이 아직 열려 있으면 아무것도 하지 않는다(다음 실행에서 다시 본다).
"""
import glob
import os
import pathlib
import re
import time

ROOT = pathlib.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐')
BOX = ROOT / '제안함'
TID = re.compile(r'(2\d{5,6}-\d+)')


def ticket_state(tid):
    for folder, label in (('완료', '완료'), ('취소', '취소')):
        hits = glob.glob(str(ROOT / folder / '**' / ('*' + tid + '*')), recursive=True)
        hits = [h for h in hits if h.endswith('.md') and '.bak' not in h]
        if hits:
            return label, hits[0]
    for folder in ('대기', '진행중', '보류'):
        hits = glob.glob(str(ROOT / folder / '**' / ('*' + tid + '*')), recursive=True)
        hits = [h for h in hits if h.endswith('.md') and '.bak' not in h]
        if hits:
            return '진행 중', hits[0]
    return '', ''


def main():
    updated = 0
    for p in BOX.glob('*.md'):
        if '.bak' in p.name:
            continue
        try:
            text = p.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        if '## ✅ 결과' in text:
            continue
        ids = [i for i in TID.findall(text)]
        if not ids:
            continue
        tid = ids[-1]
        state, path = ticket_state(tid)
        if state not in ('완료', '취소'):
            continue
        summary = ''
        if path:
            try:
                body = open(path, encoding='utf-8', errors='ignore').read()
                m = re.search(r'^title:\s*"?([^"\n]+)', body, re.M)
                summary = (m.group(1).strip() if m else '')[:60]
            except OSError:
                pass
        block = ('\n\n## ✅ 결과 (' + time.strftime('%Y-%m-%d') + ')\n\n'
                 '- 티켓 ' + tid + ' → **' + state + '**'
                 + (' · ' + summary if summary else '') + '\n'
                 '- 이 제안은 처리되었습니다. 다시 승인 대상으로 올라오지 않습니다.\n')
        try:
            p.write_text(text.rstrip() + block, encoding='utf-8')
            updated += 1
        except OSError as exc:
            print('write fail', p.name, exc)
    print('feedback updated', updated)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
