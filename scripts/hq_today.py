#!/usr/bin/env python3
"""hq_today — '오늘의 큐' 화면에 넣을 하루치 데이터를 만든다(JSON)."""
import os, re, glob, json, datetime, subprocess

Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
IDX = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/완료색인/완료색인.json'
NICK = {'pickle': '피클', 'pickle_2': '피클2', 'pickle_3': '피클3', 'pickle_4': '피클4',
        'keyring': '키링', 'keyring_2': '키링2', 'keyring_3': '키링3', 'keyring_4': '키링4',
        'muse': '뮤즈', 'muse_2': '뮤즈2', 'queing': '큐잉', 'queing_2': '큐잉2', "queing": '큐잉',
        'hermes': '헤르메스', 'hermes_2': '헤르메스2', 'gemini': '제미나이',
        'any': '아무나', 'system': '시스템'}
today = datetime.date.today().isoformat()


def ko(n):
    n = (n or '').strip().strip('"')
    return NICK.get(n, n)


def head(path):
    t = open(path, encoding='utf-8', errors='replace').read()
    m = re.match(r'^---\n(.*?)\n---', t, re.S)
    d = {}
    if m:
        for k in ('id', 'title', 'owner', 'status', '종류', '태그', 'completed_at'):
            mm = re.search(r'^%s:\s*(.+)$' % k, m.group(1), re.M)
            if mm:
                d[k] = mm.group(1).strip().strip('"')
    if 'title' not in d:
        h = re.search(r'^#\s+(.+)$', t, re.M)
        d['title'] = h.group(1).strip() if h else os.path.basename(path)[:-3]
    return d


def collect():
    done_today, blocked, doing = [], [], []
    for p in glob.glob(os.path.join(Q, '완료', '*.md')):
        b = os.path.basename(p)
        if '.bak' in b:
            continue
        d = head(p)
        ts = d.get('completed_at', '')[:10] or datetime.datetime.fromtimestamp(
            os.path.getmtime(p)).date().isoformat()
        if ts == today:
            done_today.append({'title': (d.get('title') or '')[:70], 'owner': ko(d.get('owner')),
                               'time': d.get('completed_at', '')[11:16], 'tags': d.get('태그', '')})
    done_today.sort(key=lambda x: x['time'], reverse=True)

    for p in glob.glob(os.path.join(Q, '보류', '**', '*.md'), recursive=True):
        b = os.path.basename(p)
        if '.bak' in b:
            continue
        d = head(p)
        t = open(p, encoding='utf-8', errors='replace').read()
        rm = re.search(r'blocked_reason:\s*"?(.{0,80})', t) or re.search(r'보류\s*[—-]\s*(.{0,80})', t)
        blocked.append({'title': (d.get('title') or '')[:70], 'owner': ko(d.get('owner')),
                        'reason': (rm.group(1).strip('"') if rm else '이유 미기재')[:70]})

    for p in glob.glob(os.path.join(Q, '진행중', '*', '*.md')):
        b = os.path.basename(p)
        if '.bak' in b:
            continue
        d = head(p)
        doing.append({'title': (d.get('title') or '')[:70],
                      'owner': ko(os.path.basename(os.path.dirname(p)))})

    nxt = []
    try:
        out = subprocess.run(['systemctl', '--user', 'list-timers', '--all', '--no-pager',
                              '--output=json'], capture_output=True, text=True, timeout=20).stdout
        rows = []
        for u in json.loads(out):
            n = u.get('next') or 0
            if n:
                rows.append((n, (u.get('unit') or '').replace('.timer', '')))
        rows.sort()
        for n, unit in rows[:6]:
            t = datetime.datetime.fromtimestamp(n / 1e6)
            nxt.append({'unit': unit, 'at': t.strftime('%H:%M')})
    except Exception:
        pass

    bk = {'bad': 0, 'items': []}
    try:
        r = subprocess.run(['python3', os.path.expanduser('~/.hermes/scripts/hq_backup.py')],
                           capture_output=True, text=True, timeout=40)
        bj = json.loads(r.stdout[r.stdout.index('{'):])
        bk = {'bad': bj.get('bad', 0), 'items': bj.get('items', [])[:5]}
    except Exception:
        pass

    disk = []
    try:
        for label, path in (('서버', '/'), ('NAS 10TB', '/mnt/nas_10tb')):
            st = os.statvfs(path)
            total = st.f_blocks * st.f_frsize
            free = st.f_bavail * st.f_frsize
            pct = round((total - free) / total * 100, 1) if total else 0
            disk.append({'label': label, 'used_pct': pct,
                         'free_gb': round(free / 1024 ** 3, 1)})
    except Exception:
        pass

    return {'disk': disk, 'backups': bk, 'date': today, 'done': done_today[:8], 'done_count': len(done_today),
            'blocked': blocked[:6], 'doing': doing, 'next': nxt,
            'made': datetime.datetime.now().strftime('%H:%M')}


def board():
    """팀 보드용 JSON: 사람별로 무엇을 들고 있는지, 조각 진행이 어디까지인지."""
    Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
    한글 = {'pickle_4': '피클4', 'pickle_3': '피클3', 'pickle_2': '피클2', 'pickle': '피클1',
            'keyring_4': '키링4', 'keyring_3': '키링3', 'keyring_2': '키링2', 'keyring': '키링1',
            'muse_2': '뮤즈2', 'muse': '뮤즈', 'queing_2': '큐잉2', 'queing': '큐잉',
            'hermes': '헤르메스'}
    import glob, time
    out = {'사람': [], '대기': [], '갱신': time.strftime('%H:%M')}
    seen = {}
    for f in glob.glob(os.path.join(Q, '진행중', '*', '*.md')):
        b = os.path.basename(f)
        if '.bak' in b:
            continue
        who = os.path.basename(os.path.dirname(f))
        t = open(f, encoding='utf-8', errors='replace').read()
        title = re.search(r'^title:\s*"?(.+?)"?$', t, re.M)
        tid = b.split('_')[0]
        if tid == 'auto':
            tid = 'auto_' + b.split('_')[1]
        # 조각 진행: "- 조각N(이름):" 목록과 그 아래 체크/결과 유무
        chunks = re.findall(r'조각\s*([0-9]+)[^:]*:', t)
        done_chunks = len(re.findall(r'조각\s*[0-9]+[^\n]*(?:끝|완료|됨)', t))
        team = '## 팀 구성' in t
        age = round((time.time() - os.path.getmtime(f)) / 60)
        seen.setdefault(who, []).append({
            'id': tid, '제목': (title.group(1) if title else b[:-3])[:40],
            '조각수': len(chunks), '끝난조각': done_chunks, '팀': team, '조용한분': age,
            'prio': (re.search(r'^prio:\s*(\d)', t, re.M) or [None, '2'])[1],
            '다음': (re.search(r'^다음:\s*(.+)$', t, re.M).group(1).strip() if re.search(r'^다음:\s*(.+)$', t, re.M) else ''),
        })
    order = ['pickle_4', 'pickle_2', 'pickle_3', 'keyring_4', 'keyring_2', 'keyring_3', 'muse_2', 'queing_2', 'hermes']
    for who, items in sorted(seen.items(), key=lambda x: order.index(x[0]) if x[0] in order else 99):
        out['사람'].append({'이름': 한글.get(who, who), '티켓': items})
    for f in glob.glob(os.path.join(Q, '대기', '*.md')):
        b = os.path.basename(f)
        if '.bak' in b:
            continue
        t = open(f, encoding='utf-8', errors='replace').read()
        title = re.search(r'^title:\s*"?(.+?)"?$', t, re.M)
        out['대기'].append({'제목': (title.group(1) if title else b[:-3])[:40],
                            'prio': (re.search(r'^prio:\s*(\d)', t, re.M) or [None, '2'])[1],
                            '팀': '## 팀 구성' in t,
                            '다음': (re.search(r'^다음:\s*(.+)$', t, re.M).group(1).strip() if re.search(r'^다음:\s*(.+)$', t, re.M) else '')})
    print(json.dumps(out, ensure_ascii=False))

if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import sys
    if '--board' in sys.argv:
        board()
    else:
        print(json.dumps(collect(), ensure_ascii=False))
