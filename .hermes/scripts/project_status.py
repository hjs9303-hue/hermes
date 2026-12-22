#!/usr/bin/env python3
"""프로젝트 진행률을 연결 티켓에서 세어 plan.md 의 AUTO 칸을 다시 쓴다. 0토큰.

티켓 261215-45 (keyring_2). 새 타이머를 만들지 않고 hermes-reconcile.service 의
ExecStartPost 에서 돈다.

쓰는 법:
  project_status.py            전체 프로젝트 갱신
  project_status.py --metrics  지표만 출력 (파일 안 씀)
  PROJECTS_ROOT=... QUEUE_ROOT=... project_status.py   시험용 경로

plan.md 양식은 공유/프로젝트/README.md 참고.
"""
import json
import os
import pathlib
import re
import sys
import time

PROJECTS = pathlib.Path(os.environ.get(
    'PROJECTS_ROOT', '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/프로젝트'))
QUEUE = pathlib.Path(os.environ.get(
    'QUEUE_ROOT', '/home/fred9303/.hermes/local_queue/백로그_큐'))

DONE = ('완료', '취소')
BLOCKED = ('보류',)

AUTO_RE = re.compile(r'<!-- AUTO:BEGIN -->.*?<!-- AUTO:END -->', re.S)
# 261217-9911: 티켓 번호는 숫자만이 아니다(261217-AX01·GB02·IB06·DSA04·MH01·PJ01).
TICKET_RE = re.compile(r'^\s*[-*]\s*(?:\[[ xX]\]\s*)?(2\d{5}-[A-Za-z]+\d+|2\d{5}-\d{1,4})\b')


def norm_status(where):
    w = (where or '').strip()
    if not w:
        return ''
    if w.startswith('진행중'):
        return '진행중'
    for k in ('완료', '취소', '보류', '대기', '제안함'):
        if k in w:
            return k
    return w


def queue_status():
    """id → 상태. queue.db(조회 정본)를 먼저 믿고, 없으면 폴더로 찾는다.
    2026-12-22 A담당: queue_state.json 은퇴(대기/진행/완료만 있어
    보류·제안·취소·보조가 빠지고 낡은 숫자를 먼저 믿던 씨앗 제거)."""
    import sqlite3
    m = {}
    db = QUEUE / 'queue.db'  # 실큐에서는 state/queue.db 심볼릭
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        # 같은 id 중복 시 완료/취소가 이긴다(옛 queue_state 순서와 동일)
        for tid, folder in con.execute(
                "SELECT id, folder FROM tickets WHERE id != '' ORDER BY "
                "CASE folder WHEN '완료' THEN 3 WHEN '취소' THEN 3 "
                "WHEN '진행중' THEN 2 ELSE 1 END"):
            m[str(tid).strip()] = norm_status(folder)
        con.close()
    except Exception:
        pass
    return m


def folder_status(tid, cache):
    """queue.db 에 없을 때 폴더에서 파일 이름으로 찾는다(폴더당 한 번만 목록화)."""
    for folder in ('진행중', '완료', '취소', '보류', '대기'):
        if folder not in cache:
            p = QUEUE / folder
            names = []
            if p.is_dir():
                try:
                    for f in p.rglob('*.md'):
                        if '.bak' not in f.name:
                            names.append(f.name)
                except OSError:
                    pass
            cache[folder] = names
        pat = re.compile(r'(?<!\d)' + re.escape(tid) + r'(?!\d)')
        for n in cache[folder]:
            if pat.search(n):
                return folder
    return ''


def linked_ids(text):
    ids = []
    in_sec = False
    for line in text.splitlines():
        if line.startswith('## '):
            in_sec = '연결 티켓' in line or '연결티켓' in line
            continue
        if not in_sec:
            continue
        m = TICKET_RE.match(line)
        if m:
            tid = m.group(1)
            if tid not in ids:
                ids.append(tid)
    return ids


def frontmatter(text):
    if not text.startswith('---'):
        return {}
    end = text.find('\n---', 3)
    if end < 0:
        return {}
    fm = {}
    for line in text[3:end].splitlines():
        if ':' in line and not line.startswith(' '):
            k, v = line.split(':', 1)
            fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


def set_fm(text, key, value):
    lines = text.split('\n')
    if not lines or lines[0].strip() != '---':
        return text
    for i in range(1, len(lines)):
        if lines[i].strip() == '---':
            break
        if lines[i].split(':', 1)[0].strip() == key:
            lines[i] = '%s: "%s"' % (key, value)
            return '\n'.join(lines)
    # 없으면 frontmatter 끝에 붙인다
    for i in range(1, len(lines)):
        if lines[i].strip() == '---':
            lines.insert(i, '%s: "%s"' % (key, value))
            return '\n'.join(lines)
    return text


def render(pid, ids, status_of, closed_note=None):
    done = [t for t in ids if status_of(t) in DONE]
    blocked = [t for t in ids if status_of(t) in BLOCKED]
    doing = [t for t in ids if status_of(t) == '진행중']
    total = len(ids)
    pct = int(round(100.0 * len(done) / total)) if total else 0
    bits = ['<!-- AUTO:BEGIN -->',
            '- **측정 시각** ' + time.strftime('%Y-%m-%d %H:%M'),
            '- **진행률** %d/%d (%d%%) · 진행중 %d · 막힘 %d' % (
                len(done), total, pct, len(doing), len(blocked))]
    if blocked:
        bits.append('- **막힌 티켓** ' + ', '.join(blocked))
    if total == 0:
        bits.append('- **연결 티켓 없음** — 1장짜리는 프로젝트로 묶지 않는다')
    bits.append('- 이 칸은 project_status.py 가 다시 씁니다 — 손으로 고치지 않는다')
    bits.append('<!-- AUTO:END -->')
    return '\n'.join(bits)


def main():
    metrics = '--metrics' in sys.argv
    if not PROJECTS.is_dir():
        print('no projects dir: %s' % PROJECTS)
        return 0
    qs = queue_status()
    cache = {}

    def status_of(tid):
        s = qs.get(tid, '')
        if s:
            return s
        return folder_status(tid, cache)

    rows = []
    for d in sorted(PROJECTS.iterdir()):
        if not d.is_dir() or not d.name.startswith('P-'):
            continue
        plan = d / 'plan.md'
        if not plan.is_file():
            continue
        text = plan.read_text(encoding='utf-8')
        fm = frontmatter(text)
        ids = linked_ids(text)
        done = [t for t in ids if status_of(t) in DONE]
        blocked = [t for t in ids if status_of(t) in BLOCKED]
        total = len(ids)
        pct = int(round(100.0 * len(done) / total)) if total else 0
        closed = fm.get('status', 'open') == 'closed'
        newly_closed = False
        if not metrics:
            block = render(d.name, ids, status_of)
            if AUTO_RE.search(text):
                new = AUTO_RE.sub(lambda m: block, text, count=1)
            else:
                new = text.rstrip() + '\n\n## 진행률\n' + block + '\n'
            # 자동 종료: 연결 티켓이 다 완료·취소이고 막힘이 없을 때
            if total and len(done) == total and not blocked and not closed:
                new = set_fm(new, 'status', 'closed')
                new = set_fm(new, 'closed_at', time.strftime('%Y-%m-%dT%H:%M:%S+09:00'))
                if '## 닫기 요약' not in new:
                    new = new.rstrip() + (
                        '\n\n## 닫기 요약\n'
                        '- 무엇을: 연결 티켓 %d장이 모두 완료·취소로 닫혀 프로젝트를 닫음\n'
                        '- 근거: project_status.py 가 %s 에서 %d/%d 완료를 확인\n'
                        '- 남긴 한계: 자동 요약은 티켓 상태만 본다 — 내용 검토는 사람이 한다\n'
                        % (total, time.strftime('%Y-%m-%d %H:%M'), len(done), total))
                newly_closed = True
            if new != text:
                bak = plan.with_name('plan.md.bak_ps_' + time.strftime('%Y%m%d_%H%M%S'))
                try:
                    bak.write_text(text, encoding='utf-8')
                except OSError:
                    pass
                plan.write_text(new, encoding='utf-8')
        rows.append({'id': d.name, 'total': total, 'done': len(done),
                     'blocked': len(blocked), 'pct': pct,
                     'closed': closed or (total and len(done) == total and not blocked),
                     'newly_closed': newly_closed})

    closed_n = [r for r in rows if r['closed']]
    print('프로젝트 %d개 · 닫힘 %d개 · 진행중 %d개' % (
        len(rows), len(closed_n), len(rows) - len(closed_n)))
    for r in rows:
        print('  %s  %d/%d (%d%%)%s%s' % (
            r['id'], r['done'], r['total'], r['pct'],
            '  [닫힘]' if r['closed'] else '',
            '  ← 이번에 닫음' if r['newly_closed'] else ''))
    if metrics:
        # 평균 완료 기간: 닫힌 프로젝트의 created → closed_at
        spans = []
        for d in sorted(PROJECTS.iterdir()):
            if not d.is_dir() or not d.name.startswith('P-'):
                continue
            p = d / 'plan.md'
            if not p.is_file():
                continue
            fm = frontmatter(p.read_text(encoding='utf-8'))
            if fm.get('status') == 'closed' and fm.get('created') and fm.get('closed_at'):
                try:
                    a = time.mktime(time.strptime(fm['created'][:19], '%Y-%m-%dT%H:%M:%S'))
                    b = time.mktime(time.strptime(fm['closed_at'][:19], '%Y-%m-%dT%H:%M:%S'))
                    spans.append((b - a) / 3600.0)
                except Exception:
                    pass
        print('닫힌 비율 %.0f%% · 평균 완료 %.1f시간 · 프로젝트가 만든 티켓 0장(설계상 0이 정상)' % (
            (100.0 * len(closed_n) / len(rows)) if rows else 0.0,
            (sum(spans) / len(spans)) if spans else 0.0))
    return 0


if __name__ == '__main__':
    sys.exit(main())
