#!/usr/bin/env python3
"""제안서 환류 — 승인으로 발주된 티켓이 끝나면 그 결과를 제안서에 자동으로 되돌려 적는다.

왜: 승인 → 티켓 → 완료 뒤에 결과가 제안서로 돌아오지 않아, 이미 처리된 제안이
결재함에 '대기'로 남아 같은 제안이 다시 올라왔다(티켓 261214-53).

쓰는 법:
  python3 proposal_backflow.py                 # 전체 훑어 보기만 (dry-run)
  python3 proposal_backflow.py --apply         # 실제로 제안서 끝에 결과 절을 붙인다
  python3 proposal_backflow.py 261214-14 --apply   # 티켓 하나만 (hq_do 완료 훅에서 부름)
  python3 proposal_backflow.py --stale         # 승인 대기 14일 지난 제안 표시
"""
import argparse
import datetime
import json
import os
import re
import sys

Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
PROP = os.path.join(Q, '제안함')
DECIDED = os.path.join(Q, '아카이브', '결정됨')
REJECTED = os.path.join(Q, '아카이브', '기각됨')
FLOW = os.path.join(PROP, '_결재검토상태.json')
FOLDERS = ('완료', '취소', '보류', '진행중', '대기')
MARK = '## 처리 결과'
STALE_DAYS = 14


def now_str():
    return datetime.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M')


def read(path):
    try:
        with open(path, encoding='utf-8', errors='ignore') as fh:
            return fh.read()
    except OSError:
        return None


def find_ticket(tid):
    """티켓 파일을 큐 폴더에서 찾아 (폴더, 경로, 본문) 을 돌려준다."""
    for folder in FOLDERS:
        base = os.path.join(Q, folder)
        if not os.path.isdir(base):
            continue
        for root, _dirs, files in os.walk(base):
            for name in files:
                if not name.endswith('.md') or '.bak' in name:
                    continue
                if ('_%s_' % tid) not in name and not name.startswith('%s_' % tid) \
                        and ('_%s.' % tid) not in name:
                    continue
                path = os.path.join(root, name)
                txt = read(path)
                if txt is None:
                    continue
                if re.search(r'^id:\s*"?%s"?\s*$' % re.escape(tid), txt, re.M) or \
                        ('_%s_' % tid) in name or name.startswith('%s_' % tid):
                    return folder, path, txt
    return None, None, None


def ticket_summary(txt):
    m = re.search(r'^summary:\s*"?(.+?)"?\s*$', txt, re.M)
    if m and m.group(1).strip():
        return m.group(1).strip()[:300]
    m = re.search(r'^-\s*결과\s*[:：]\s*(.+)$', txt, re.M)
    if m:
        return m.group(1).strip()[:300]
    m = re.search(r'^title:\s*"?(.+?)"?\s*$', txt, re.M)
    return ('%s (요약 없음)' % m.group(1).strip())[:300] if m else '(요약 없음)'


def proposal_targets():
    """{티켓ID: [제안서 경로, ...]} — 결재검토상태.json + 아카이브 frontmatter 양쪽에서 모은다."""
    out = {}
    try:
        with open(FLOW, encoding='utf-8') as fh:
            flow = json.load(fh)
    except Exception:
        flow = {}
    if isinstance(flow, dict):
        for name, entry in flow.items():
            if not isinstance(entry, dict):
                continue
            tid = str(entry.get('ticket') or '').strip()
            if not tid:
                continue
            for d in (PROP, DECIDED, REJECTED):
                p = os.path.join(d, name)
                if os.path.isfile(p):
                    out.setdefault(tid, []).append(p)
                    break
    for d in (DECIDED, REJECTED, PROP):
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if not name.endswith('.md') or '.bak' in name:
                continue
            p = os.path.join(d, name)
            txt = read(p)
            if txt is None:
                continue
            m = re.search(r'^from_ticket:\s*"?([0-9]{6}-[0-9]+)"?\s*$', txt, re.M)
            if m:
                lst = out.setdefault(m.group(1), [])
                if p not in lst:
                    lst.append(p)
    return out


def append_result(path, tid, folder, summary, apply=False):
    txt = read(path)
    if txt is None:
        return 'skip(읽기 실패)'
    if MARK in txt and tid in txt.split(MARK, 1)[1]:
        return 'skip(이미 기록)'
    verdict = '완료' if folder == '완료' else ('취소' if folder == '취소' else folder)
    block = ('\n\n%s (%s)\n- 티켓: %s\n- 상태: %s\n- 요약: %s\n- 기록: proposal_backflow.py 자동 환류\n'
             % (MARK, now_str(), tid, verdict, summary))
    if not apply:
        return 'would-append(%s)' % verdict
    try:
        with open(path, 'a', encoding='utf-8') as fh:
            fh.write(block)
    except OSError as exc:
        return 'fail(%s)' % exc
    return 'appended(%s)' % verdict


def run_one(tid, apply=False):
    folder, _path, txt = find_ticket(tid)
    if not folder:
        return None
    if folder not in ('완료', '취소'):
        return None
    targets = proposal_targets().get(tid, [])
    if not targets:
        return None
    summary = ticket_summary(txt)
    res = []
    for p in targets:
        res.append((os.path.basename(p), append_result(p, tid, folder, summary, apply)))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('ticket', nargs='?', default='')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--stale', action='store_true')
    ap.add_argument('--days', type=int, default=STALE_DAYS)
    a = ap.parse_args()

    if a.stale:
        return do_stale(a)
    if a.ticket:
        r = run_one(a.ticket, a.apply)
        print(('환류: %s' % r) if r else '환류 대상 아님(티켓이 안 끝났거나 제안서 없음)')
        return 0

    changed = 0
    for tid, paths in sorted(proposal_targets().items()):
        folder, _p, txt = find_ticket(tid)
        if not folder or folder not in ('완료', '취소'):
            continue
        summary = ticket_summary(txt)
        for p in paths:
            st = append_result(p, tid, folder, summary, a.apply)
            if st.startswith('appended'):
                changed += 1
            print('%-10s %-40s %s' % (tid, os.path.basename(p)[:40], st))
    print('환류 %d건%s' % (changed, '' if a.apply else ' (보기만 — --apply 로 반영)'))
    return 0


def do_stale(a):
    """승인 대기 14일 지난 제안서에 만료 후보 표시를 붙인다(한 번만)."""
    if not os.path.isdir(PROP):
        print('제안함 없음')
        return 1
    cutoff = datetime.datetime.now().timestamp() - a.days * 86400
    n = 0
    for name in sorted(os.listdir(PROP)):
        if not name.endswith('.md') or '.bak' in name:
            continue
        p = os.path.join(PROP, name)
        try:
            mtime = os.path.getmtime(p)
        except OSError:
            continue
        if mtime > cutoff:
            continue
        txt = read(p) or ''
        if '만료 후보' in txt or MARK in txt:
            continue
        age = int((datetime.datetime.now().timestamp() - mtime) / 86400)
        line = '\n\n> 만료 후보: 승인 대기 %d일 경과 (%s 기준). 필요 없으면 닫아 주세요.\n' % (age, now_str())
        print('%-55s %s' % (name[:55], '만료 후보'))
        if a.apply:
            try:
                with open(p, 'a', encoding='utf-8') as fh:
                    fh.write(line)
                n += 1
            except OSError:
                pass
    print('만료 후보 %d건%s' % (n, '' if a.apply else ' (보기만 — --apply 로 반영)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
