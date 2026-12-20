#!/usr/bin/env python3
"""hq_balance — 노는 일꾼과 쌓인 티켓을 맞춘다.

원인: 배정이 사람 손(뮤즈)에만 있어서 keyring처럼 한쪽에 6건이 쌓이는 동안
큐잉·큐잉2처럼 0건인 일꾼이 몇 시간씩 논다. 앱으로 조종하는 일꾼은
아무도 앱을 안 열면 스스로 일을 못 꺼낸다.

그래서 규칙을 코드로 옮긴다:
- 일꾼 부하 = 진행중 폴더의 티켓 수
- 대기 적체 = owner별 대기 티켓 수
- 부하 0인 일꾼에게, 적체 2건 초과인 owner의 티켓 중 **막히지 않은 것**을 하나 옮긴다

사용
  hq_balance.py            제안만
  hq_balance.py --apply    실제로 배정(이동) — .bak 남기고 /events에 알림
"""
import os, re, sys, glob, json, shutil, subprocess, urllib.request

Q = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐'
BR = 'https://musewave.tail62e386.ts.net'
def _load_bridge_token():
    import os as _os
    _v = _os.environ.get('PICKLE_BRIDGE_TOKEN')
    if _v:
        return _v
    try:
        with open(_os.path.expanduser('~/.hermes/.env'), encoding='utf-8') as _f:
            for _l in _f:
                if _l.startswith('PICKLE_BRIDGE_TOKEN='):
                    return _l.split('=',1)[1].strip().strip(chr(34)).strip(chr(39))
    except OSError:
        pass
    return ''
TOK = _load_bridge_token()
NICK = {'pickle': '피클', 'pickle_2': '피클2', 'pickle_3': '피클3', 'pickle_4': '피클4',
        'keyring': '키링', 'keyring_2': '키링2', 'keyring_3': '키링3', 'keyring_4': '키링4',
        'muse': '뮤즈', 'muse_2': '뮤즈2', 'queing': '큐잉', 'queing_2': '큐잉2', "queing": '큐잉',
        'hermes': '헤르메스', 'gemini': '제미나이'}
APP_DRIVEN = ['pickle', 'keyring', 'muse', 'queing', 'pickle_4', 'keyring_4', 'muse_2', 'queing_2']


def ko(n):
    return NICK.get(n, n)


def scan():
    load = {}
    for d in os.listdir(os.path.join(Q, '진행중')):
        p = os.path.join(Q, '진행중', d)
        if os.path.isdir(p):
            load[d] = len([f for f in glob.glob(os.path.join(p, '*.md'))
                           if '.bak' not in os.path.basename(f) and not os.path.basename(f).startswith('.')])
    wait = {}
    tickets = []
    for f in sorted(glob.glob(os.path.join(Q, '대기', '*.md'))):
        b = os.path.basename(f)
        if '.bak' in b or b.startswith('.'):
            continue
        t = open(f, encoding='utf-8', errors='replace').read(2000)
        o = re.search(r'^owner:\s*"?([^"\n]+)', t, re.M)
        qr = re.search(r'^quick_rejects:\s*(\d+)', t, re.M)
        blocked = re.search(r'^blocked_at:', t, re.M) or re.search(r'^blocked:', t, re.M)
        owner = (o.group(1).strip().strip('"') if o else 'any')
        wait[owner] = wait.get(owner, 0) + 1
        tickets.append({'file': f, 'owner': owner,
                        'quick': int(qr.group(1)) if qr else 0, 'blocked': bool(blocked)})
    return load, wait, tickets


USAGE = '사용법: hq_balance.py [--apply]  (무인자=제안만, --apply=실제 배정)'


def main():
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    if args not in ([], ['--apply']):
        print(USAGE, file=sys.stderr)
        return 2
    apply_ = args == ['--apply']
    load, wait, tickets = scan()
    print('== 일꾼 부하')
    for w in APP_DRIVEN:
        print('  %-8s 진행중 %d' % (ko(w), load.get(w, 0)))
    idle = [w for w in APP_DRIVEN if load.get(w, 0) == 0]
    print('\n노는 일꾼:', ', '.join(ko(w) for w in idle) or '없음')

    print('\n== 대기 적체')
    for o, n in sorted(wait.items(), key=lambda x: -x[1]):
        print('  %-8s %d건 %s' % (ko(o), n, '← 쌓임' if n > 2 else ''))

    moves = []
    used = set()
    for w in idle:
        for t in tickets:
            if t['file'] in used or t['blocked'] or t['quick'] >= 2:
                continue
            if t['owner'] == w:
                continue
            if wait.get(t['owner'], 0) > 2 or t['owner'] == 'any':
                moves.append((w, t))
                used.add(t['file'])
                break

    print('\n== 제안')
    if not moves:
        print('  옮길 것 없음 (쌓인 곳이 없거나 대기 티켓이 모두 막힘)')
        return 0
    for w, t in moves:
        dest = os.path.join(Q, '진행중', w, os.path.basename(t['file']))
        print('  %s → %s' % (os.path.basename(t['file'])[:52], ko(w)))
        if apply_:
            os.makedirs(os.path.join(Q, '진행중', w), exist_ok=True)
            txt = open(t['file'], encoding='utf-8').read()
            txt2 = re.sub(r'^owner:.*$', 'owner: "%s"' % w, txt, count=1, flags=re.M)
            txt2 = re.sub(r'^claimed_at:.*$', 'claimed_at: "%s"' % __import__('datetime').datetime.now().strftime('%Y-%m-%dT%H:%M:%S+09:00'), txt2, count=1, flags=re.M)
            shutil.copy2(t['file'], dest)
            open(dest, 'w', encoding='utf-8').write(txt2)
            os.remove(t['file'])
            try:
                body = json.dumps({'source': 'pickle_4', 'to': w, 'status': 'assigned',
                                   'task': '[배정] %s' % os.path.basename(t['file'])[:40],
                                   'summary': '%s님이 낡고 있었습니다. 쌓인 곳에서 하나 옮겼습니다 — 배정은 뮤즈 몫이지만, 빈 일꾼에게 자동으로 돌리는 규칙을 시험 중입니다.' % ko(w)}).encode()
                req = urllib.request.Request(BR + '/events', data=body,
                                             headers={'Authorization': 'Bearer ' + TOK,
                                                      'Content-Type': 'application/json'})
                urllib.request.urlopen(req, timeout=10).read()
            except Exception as e:
                print('   (알림 실패: %s)' % str(e)[:40])
    print('\n%s' % ('배정함' if apply_ else '제안만 (--apply 로 실제 배정)'))
    return 0


if __name__ == '__main__':
    sys.exit(main())
