import os
#!/usr/bin/env python3
"""hq — 큐 위에 얹는 얇은 관제 도구 (피클4, 2026-12-13)

원칙
- 기존 스크립트(queue_board.py 등)를 고치지 않는다. 위에서 부른다.
- 변경 명령은 --apply 없이는 아무것도 쓰지 않는다(dry-run).
- 진실은 하나: 티켓 파일과 기존 보드 명령.

명령
  hq health                 큐 건강 요약
  hq locks [--repair]       지금 잡힌 파일과 보유자 (충돌 표시)
  hq gate --id ID           이 티켓이 완료에 무엇을 더 요구하는지
  hq reclaim [--apply]      30분 넛지 / 60분 회수 후보
  hq adopt [--apply]        tier·files 기본값 채우기(제안만)

종료코드: 0 정상, 1 할 일 있음, 2 관찰 실패
"""
import os, re, sys, json, glob, argparse, datetime, hashlib, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get('HQ_ROOT', '/home/fred9303/.hermes/local_queue/백로그_큐')
BOARD = os.path.expanduser('~/.hermes/scripts/queue_board.py')
TZ = datetime.timezone(datetime.timedelta(hours=9))
NUDGE_MIN = 30
RECLAIM_MIN = 60
STALE_QUEUE_MIN = 180
CODE_TIERS = ('code', 'ops')

# 용어 통일표(공유/용어통일표_2026-12-13.md) 기준 — 사람에게 보여줄 때는 한글 정본

# 표시 이름 한글화 (2026-12-13 지우님 지시) — 식별자(owner·경로·systemd 유닛)는 그대로 두고 화면에만 쓴다
NICK = {
    'pickle': '피클', 'pickle_2': '피클2', 'pickle_3': '피클3', 'pickle_4': '피클4',
    'keyring': '키링', 'keyring_2': '키링2', 'keyring_3': '키링3', 'keyring_4': '키링4',
    'muse': '뮤즈', 'muse_2': '뮤즈2',
    'queing': '큐잉', 'queing_2': '큐잉2', "queing": '큐잉',
    'hermes': '헤르메스', 'hermes_2': '헤르메스2',
    'gemini': '제미나이', 'gemini_2': '제미나이2', 'gemini_3': '제미나이3',
    'gemini_4': '제미나이4', 'gemini_5': '제미나이5',
    'supervisor': '감독관', 'factory_supervisor': '감독관',
    'queue_renotify': '재알림', 'queue_auto_verify': '자동검증',
    'system': '시스템', 'any': '아무나',
}


STATE_KO = {'queued': '대기', 'claimed': '진행', 'running': '진행', 'verify': '검증',
            'done': '완료', 'held': '보류', 'reserved': '예약', 'released': '반납',
            'waiting': '대기', 'observe': '관찰'}


def ks(state):
    return STATE_KO.get((state or '').strip(), state)


def ko(name):
    n = (name or '').strip().strip('"')
    return NICK.get(n, n)


KIND = {'code': '코드', 'verify': '검사', 'ops': '운영', 'doc': '문서', 'decision': '결정',
        '코드': '코드', '검사': '검사', '운영': '운영', '문서': '문서', '결정': '결정'}
STATE = {'queued': '대기', 'claimed': '예약', 'running': '진행', 'verify': '검증',
         'done': '완료', 'blocked': '보류', 'returned': '반납'}


def now():
    return datetime.datetime.now(TZ)


def parse(path):
    try:
        t = open(path, encoding='utf-8', errors='replace').read()
    except OSError:
        # 목록을 뜬 뒤 다른 일꾼이 옮기거나 지운 티켓. 2026-12-16 실측:
        # 이 한 줄이 OSError 를 그대로 올려 `hq health` 가 rc2 '관찰 실패'로 죽었다.
        return {'_path': path, '_text': '', '_missing': True}
    d = {'_path': path, '_text': t}
    for k in ('id', 'title', 'owner', 'state', 'tier', 'size', 'created', 'taken_at',
              'quick_rejects', 'needs_strong', 'verify_cmd', 'evidence', 'why', 'review_at', 'asset'):
        m = re.search(r'^%s:\s*(.+)$' % k, t, re.M)
        if m:
            d[k] = m.group(1).strip().strip('"')
    m = re.search(r'^files:\s*\[(.*?)\]', t, re.M)
    if m:
        d['files'] = [x.strip().strip('"\'') for x in m.group(1).split(',') if x.strip()]
    else:
        m = re.search(r'^files:\s*(.+)$', t, re.M)
        if m:
            d['files'] = [x.strip().strip('"\'') for x in re.split(r'[,\s]+', m.group(1)) if x.strip()]
    return d


def age_min(ts):
    if not ts:
        return None
    ts = str(ts).strip().strip('"')
    for fmt in ('%Y-%m-%dT%H:%M:%S%z', '%Y-%m-%dT%H:%M%z', '%Y-%m-%dT%H:%M:%S', '%Y-%m-%d'):
        try:
            d = datetime.datetime.strptime(ts, fmt)
            if d.tzinfo is None:
                d = d.replace(tzinfo=TZ)
            return int((now() - d).total_seconds() // 60)
        except Exception:
            continue
    return None


def guessed_files(t):
    """files: 가 없을 때 본문에서 파일명 추정(읽기 전용 휴리스틱)."""
    bad = {'.env', 'auth.json'}
    out = []
    for f in re.findall(r'[\w./-]+\.(?:html|py|js|json|sh|yaml|yml|sql)\b', t):
        b = os.path.basename(f)
        if b in bad or b.endswith('.md'):
            continue
        if re.search(r'%s.{0,40}(읽지|건드리지|수정하지|금지)' % re.escape(b), t):
            continue
        if b not in out:
            out.append(b)
    return out[:12]


def cmd_health(a):
    wait = sorted(glob.glob(os.path.join(ROOT, '대기', '*.md')))
    prog = sorted(glob.glob(os.path.join(ROOT, '진행중', '**', '*.md'), recursive=True))
    hold = sorted(glob.glob(os.path.join(ROOT, '보류', '**', '*.md'), recursive=True))
    prop = sorted(glob.glob(os.path.join(ROOT, '제안함', '*.md')))
    prop = [p for p in prop if not re.search(r'\.bak', os.path.basename(p))]
    print('대기 %d · 진행중 %d · 보류 %d · 제안 %d' % (len(wait), len(prog), len(hold), len(prop)))
    frozen = []
    for p in wait:
        d = parse(p)
        qr = re.sub(r'\D', '', str(d.get('quick_rejects', '0')) or '0') or '0'
        if int(qr) >= 2:
            frozen.append(os.path.basename(p))
    stale = [x for x in prog if (age_min(parse(x).get('taken_at') or parse(x).get('created')) or 0) > NUDGE_MIN]
    if frozen:
        print('동결(빠른거절 2회+): %d건 — %s' % (len(frozen), ', '.join(f[:22] for f in frozen[:3])))
    if stale:
        print('진행중 %d분 초과: %d건' % (NUDGE_MIN, len(stale)))
    return 1 if (frozen or stale) else 0


def cmd_locks(a):
    holders = {}
    for p in sorted(glob.glob(os.path.join(ROOT, '진행중', '**', '*.md'), recursive=True)):
        d = parse(p)
        who = os.path.relpath(p, os.path.join(ROOT, '진행중')).split(os.sep)[0]
        tid = d.get('id', os.path.basename(p)[:14])
        files = d.get('files') or guessed_files(d['_text'])
        for f in files:
            holders.setdefault(os.path.basename(f), []).append((who, tid, bool(d.get('files'))))
    clash = 0
    for f, hs in sorted(holders.items()):
        owners = sorted({h[0] for h in hs})
        mark = ''
        if len(owners) > 1:
            mark = '  <-- 충돌!'
            clash += 1
        print('%-26s %s%s' % (f, ', '.join('%s(%s)%s' % (ko(o), t, '' if e else '*') for o, t, e in hs), mark))
    print('\n파일 %d개, 충돌 %d개  (* = files: 필드 없이 본문에서 추정)' % (len(holders), clash))
    if a.repair:
        lockdir = os.path.join(ROOT, '.locks')
        n = 0
        if os.path.isdir(lockdir):
            for f in glob.glob(os.path.join(lockdir, '*.json')):
                try:
                    j = json.load(open(f))
                except Exception:
                    continue
                tid = j.get('ticket')
                if tid and not _id_hits(tid):
                    if a.apply:
                        os.remove(f)
                    n += 1
        print('고아 락 %d개%s' % (n, ' 정리함' if a.apply else ' (--apply 로 정리)'))
    return 1 if clash else 0


def _id_hits(tid):
    """파일명 '접두 위치'에서만 번호를 찾는다.

    티켓 파일명 규칙은 auto_<id>_<제목> 또는 <id>_<제목> 이다.
    제목 안에 다른 티켓 번호가 들어가도(예: 'auto_261215-131_선작업_261215-97') 그건 잡지 않는다.
    261214-21 이 261214-210 을 잡지 않게도 된다(뒤가 숫자면 제외).
    """
    t = str(tid)
    pat = re.compile(r'(?:^|_)' + re.escape(t) + r'(?:_|$|[^0-9])')
    out = []
    for base in (os.path.join(ROOT, '*'), os.path.join(ROOT, '*', '*')):
        for p in glob.glob(os.path.join(base, '*.md')):
            name = os.path.basename(p)
            # 접두에서만: 'auto_<id>_' 또는 '<id>_' 로 시작해야 한다
            if re.match(r'(?:auto_)?' + re.escape(t) + r'_(?![0-9])', name) or name == t + '.md':
                out.append(p)
    return out


def cmd_gate(a):
    hits = _id_hits(a.id)
    # 같은 id가 여러 폴더에 있을 수 있다(자동 채번 충돌). 살아 있는 것부터 고른다.
    PRI = {'진행중': 0, '대기': 1, '보류': 2, '완료': 3, '취소': 4}
    def _rank(h):
        rel = os.path.relpath(h, ROOT).split(os.sep)
        return (PRI.get(rel[0], 9), 1 if '.bak' in os.path.basename(h) else 0)
    hits = sorted(hits, key=_rank)
    if len(hits) > 1:
        print('※ 같은 번호의 파일이 %d개 있습니다: %s' % (
            len(hits), ', '.join(os.path.relpath(h, ROOT) for h in hits[:3])))
    if not hits:
        print('티켓을 찾지 못했습니다: %s' % a.id)
        return 2
    d = parse(hits[0])
    tier = (d.get('tier') or 'code').strip()
    files = d.get('files') or guessed_files(d['_text'])
    # (키, 사람이 읽는 이름, 갖고 있나)
    need = []
    if tier == 'verify':
        need.append(('evidence', '증거: 문서경로 (코드 변경 불필요)', bool(d.get('evidence'))))
    elif tier == 'ops':
        need.append(('run_id', '실행기록: 러너가 남기는 run id', bool(d.get('run_id'))))
        need.append(('verify_cmd', '확인결과: 결과를 보여주는 명령', bool(d.get('verify_cmd'))))
    else:
        need.append(('files', '바꾼파일: 변경한 파일 목록', bool(files)))
        need.append(('verify_cmd', '확인결과: 통과를 보여주는 명령', bool(d.get('verify_cmd'))))
    have = ['%s(%s)' % (lbl.split(':')[0], '파일 %d개' % len(files) if k == 'files' else '있음')
            for k, lbl, ok in need if ok]
    print('티켓 %s · 종류=%s · 담당=%s' % (d.get('id', a.id), KIND.get(tier, tier), ko(d.get('owner'))))
    print('충족: %s' % (', '.join(have) if have else '없음'))
    missing = [lbl for k, lbl, ok in need if not ok]
    for m in missing:
        print('필요: %s' % m)
    return 1 if missing else 0


def cmd_reclaim(a):
    rows = []
    for p in sorted(glob.glob(os.path.join(ROOT, '진행중', '**', '*.md'), recursive=True)):
        d = parse(p)
        who = os.path.relpath(p, os.path.join(ROOT, '진행중')).split(os.sep)[0]
        taken = age_min(d.get('taken_at') or d.get('created'))
        # 마지막 활동 = 티켓 파일이 마지막으로 움직인 시각 (touch·수정 모두 잡힌다)
        try:
            act = int((now().timestamp() - os.path.getmtime(p)) // 60)
        except Exception:
            act = taken
        if act is None:
            continue
        if act >= RECLAIM_MIN:
            rows.append(('reclaim', who, d.get('id', '?'), act, os.path.basename(p)))
        elif act >= NUDGE_MIN:
            rows.append(('nudge', who, d.get('id', '?'), act, os.path.basename(p)))
    q = []
    for p in sorted(glob.glob(os.path.join(ROOT, '대기', '*.md'))):
        d = parse(p)
        age = age_min(d.get('created'))
        if age and age >= STALE_QUEUE_MIN:
            q.append(('queued', d.get('owner', '?'), d.get('id', '?'), age, os.path.basename(p)))
    for kind, who, tid, age, f in sorted(rows + q, key=lambda x: -x[3]):
        print('%-8s %-10s %-10s %5d분  %s' % (ks(kind), ko(who), tid, age, f[:46]))
    if not rows and not q:
        print('회수·넛지 대상 없음')
        return 0
    if not a.apply:
        print('\n(dry-run) 실제로 옮기려면 --apply. 회수는 총괄팀 승인 후에.')
        return 1
    rc = 0
    for kind, who, tid, age, f in rows:
        if kind != 'reclaim':
            continue
        cmd = ['python3', BOARD, 'release', '--id', tid, '--who', who,
               '--summary', '%d분 무소식으로 대기 복귀(hq 회수)' % age]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        print('release %s → rc=%d %s' % (tid, r.returncode, (r.stdout or r.stderr).strip()[:80]))
        rc = rc or r.returncode
    return rc



def confident_files(t):
    """files: 가 없을 때 본문에서 '고칠 파일'만 좁혀 추정한다.

    guessed_files 는 참고로 언급된 파일까지 잡아 과잠금을 만든다. 여기서는 파일 이름이
    수정 동사와 같은 줄에 있거나 '수정 파일 위치' 같은 선언 줄에 있을 때만 인정한다.
    """
    out = []
    verbs = re.compile(r'수정|고치|고칩|변경|작업|편집|추가|만들|구현|붙이|없애|줄이|늘리|바꾸|고쳐')
    # 검사·확인 줄은 '고칠 파일'이 아니다: 응답코드·rc·md5·존재확인·curl 같은 표시가 있으면 뺀다.
    checks = re.compile(
        r'\b(?:rc=|md5|py_compile|node --check|curl|wc -c|존재|응답|status)\b'
        r'|(?:^|\s)/\S*\s+200\b|:\s*200\b'
        r'|확인 방법|증거 자리|검증|자동검증|응답 ?코드|결과 ?:|테스트')
    for f in guessed_files(t):
        ok = False
        for line in re.findall(r'^.*%s.*$' % re.escape(f), t, re.M):
            if checks.search(line):
                continue
            if verbs.search(line):
                ok = True
                break
        if ok and f not in out:
            out.append(f)
    return out[:8]

def cmd_adopt(a):
    """files: 칸이 빈 대기 티켓에 '고칠 파일'을 채운다.

    2026-12-14 (키링2): 예전에는 --apply 를 줘도 아무것도 쓰지 않아(제안만 출력)
    대기 티켓 30건이 전부 files 칸 없이 남았고, 그래서 파일 잠금이 작동하지 않았다.
    이제 --apply 면 frontmatter 에 files: 한 줄을 실제로 쓴다.
    """
    n = 0
    written = 0
    skipped = 0
    for p in sorted(glob.glob(os.path.join(ROOT, '대기', '*.md'))):
        d = parse(p)
        if d.get('files'):
            continue
        files = confident_files(d['_text'])
        if not files:
            skipped += 1
            continue
        n += 1
        print('%s  files=%s' % (os.path.basename(p)[:46], ','.join(files)))
        if not a.apply:
            continue
        try:
            t = open(p, encoding='utf-8').read()
            if not t.startswith('---'):
                print('  건너뜀(앞머리 없음): %s' % os.path.basename(p))
                continue
            end = t.find('\n---', 3)
            if end <= 0:
                print('  건너뜀(앞머리 닫는 줄 없음): %s' % os.path.basename(p))
                continue
            head = t[:end]
            if re.search(r'^files:', head, re.M):
                continue
            open(p, 'w', encoding='utf-8').write(head + '\nfiles: ' + ','.join(files) + t[end:])
            written += 1
        except OSError as exc:
            print('  쓰기 실패 %s: %s' % (os.path.basename(p), exc))
    print('\n파일 칸 채울 티켓 %d건 · 실제 기록 %d건 · 추정 못 해 건너뜀 %d건%s'
          % (n, written, skipped, '' if a.apply else ' (제안만 — --apply 로 반영)'))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default=None)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--repair', action='store_true')
    ap.add_argument('--id')
    ap.add_argument('cmd')
    a = ap.parse_args()
    global ROOT
    if a.root:
        ROOT = a.root
    known = {'health': cmd_health, 'locks': cmd_locks, 'gate': cmd_gate,
             'reclaim': cmd_reclaim, 'adopt': cmd_adopt}
    if a.cmd not in known:
        # 도구는 하나의 입구로: hq <이름> 은 hq_<이름>.py 로 넘긴다 (2026-12-13)
        import subprocess
        target = os.path.join(HERE, 'hq_%s.py' % a.cmd.replace('-', '_'))
        if not os.path.exists(target):
            print('모르는 명령: %s (있는 것: %s)' % (a.cmd, ', '.join(sorted(known) + sorted(
                f[3:-3] for f in os.listdir(HERE) if f.startswith('hq_') and f.endswith('.py')))),
                file=sys.stderr)
            return 2
        return subprocess.call([sys.executable, target] + sys.argv[2:])
    try:
        rc = known[a.cmd](a)
    except Exception as e:
        print('관찰 실패: %s' % e, file=sys.stderr)
        return 2
    return rc or 0


if __name__ == '__main__':
    sys.exit(main() or 0)
