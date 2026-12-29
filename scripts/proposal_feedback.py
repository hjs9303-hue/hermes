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

ROOT = pathlib.Path('/home/fred9303/.hermes/local_queue/백로그_큐')
BOX = ROOT / '제안함'
TID = re.compile(r'(2\d{5,6}-\d+)')

# 261229 PROPOSAL_TICKET_MATCH_V2: 번호 끝까지 캡처 + 정확 일치 + 인용 문맥 제외.
#   롤백 1줄: PROPOSAL_TICKET_MATCH_V2=0 → 종전 정규식·부분일치 glob 그대로.
TID_FULL = re.compile(r'(?<![0-9A-Za-z-])(2\d{5}-[0-9A-Za-z가-힣_-]+)(?![0-9A-Za-z])')
_NEG_CTX = ('관련 티켓', '원 티켓', '사례', '원인', '근거', '참고', '입구 관문', '관문',
            'ticket_id', 'blocked_reason', 'depends_on', '관측', '재발', '진행중', '회차', '예시', '출처')
_POS_CTX = ('이미 티켓', '중복', '이미 발주', '발주됨', '처리 완료')


def _v2_on():
    return os.environ.get('PROPOSAL_TICKET_MATCH_V2', '1').strip() != '0'


def _strip_auto_blocks(text):
    """자동으로 붙은 '## ✅ 상태 (자동 처리 …)' 블록은 다시 읽지 않는다."""
    out, skip = [], False
    for ln in text.splitlines(keepends=True):
        if ln.lstrip().startswith('## ✅ 상태 (자동 처리'):
            skip = True
            continue
        if skip:
            if '결재함에서 내림' in ln:
                skip = False
            continue
        out.append(ln)
    return ''.join(out)


def ticket_refs_v2(text):
    """본문에서 '이미 티켓'으로 볼 번호만 돌려준다(사례·원인·관련 티켓 같은 인용은 뺀다)."""
    body = _strip_auto_blocks(text)
    out = []
    for ln in body.splitlines():
        if any(k in ln for k in _NEG_CTX):
            continue
        if not any(k in ln for k in _POS_CTX):
            continue
        for m in TID_FULL.finditer(ln):
            out.append(m.group(1))
    return out


def ticket_state_v2(tid):
    """261229: 부분일치 glob 금지 — queue.db tickets 에서 정확 일치 id만 본다."""
    db = ROOT / 'queue.db'
    if not db.is_file():
        return '', '', ''
    try:
        import sqlite3
        con = sqlite3.connect('file:%s?mode=ro' % db, uri=True)
        row = con.execute(
            'SELECT status, filename, title FROM tickets WHERE id=? ORDER BY updated_at DESC LIMIT 1',
            (tid,)).fetchone()
        con.close()
    except Exception:
        return '', '', ''
    if not row:
        return '', '', ''
    st = str(row[0] or '')
    if st not in ('완료', '취소'):
        return ('진행 중' if st in ('대기', '진행중', '보류', '제안함') else ''), str(row[1] or ''), str(row[2] or '')
    return st, str(row[1] or ''), str(row[2] or '')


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
        _v2 = _v2_on()
        if _v2:
            ids = ticket_refs_v2(text)
        else:
            ids = [i for i in TID.findall(text)]
        if not ids:
            continue
        tid = ids[-1]
        summary = ''
        if _v2:
            state, path, summary = ticket_state_v2(tid)
            summary = (summary or '')[:60]
        else:
            state, path = ticket_state(tid)
        if state not in ('완료', '취소'):
            continue
        if not _v2 and path:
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
