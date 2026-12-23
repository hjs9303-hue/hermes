#!/usr/bin/env python3
"""hq_watch — 앱·서버가 죽으면 텔레그램으로 알린다. 5분 근무가 부른다.
상태가 바뀔 때만 보낸다(정상→이상, 이상→정상)."""
import os, json, subprocess, urllib.request, urllib.parse, datetime, socket

HOME = os.path.expanduser('~/.hermes')
STATE = os.path.join(HOME, 'hq', 'watch_state.json')
from hermes_secrets import path as _hs_path  # 2026-12-13 피클4: 비밀 단일 입구
SECRET = str(_hs_path('jiwoo_hermes_bot'))
CHAT = '5579592681'

TARGETS = [
    ('대시보드', 'http', 'http://127.0.0.1:8082/'),
    ('공부앱', 'http', 'http://127.0.0.1:8082/study-app'),
    ('음악앱', 'http', 'http://127.0.0.1:8082/music-app'),
    ('투자앱', 'http', 'http://127.0.0.1:8082/invest-app'),
    ('도커 관리', 'http', 'http://127.0.0.1:5001/'),
    ('NAS', 'ping', '192.168.219.118'),
]


def check(kind, target):
    if kind == 'http':
        try:
            r = subprocess.run(['curl', '-s', '-o', '/dev/null', '-w', '%{http_code}',
                                '-m', '8', target], capture_output=True, text=True, timeout=15)
            code = (r.stdout or '').strip()
            return (code.startswith('2') or code.startswith('3')), code
        except Exception as e:
            return False, str(e)[:40]
    try:
        r = subprocess.run(['ping', '-c', '1', '-W', '3', target],
                           capture_output=True, text=True, timeout=10)
        return r.returncode == 0, 'ping'
    except Exception as e:
        return False, str(e)[:40]


def send(text):
    try:
        token = open(SECRET, encoding='utf-8').read().strip()
        data = urllib.parse.urlencode({'chat_id': CHAT, 'text': text,
                                       'parse_mode': 'HTML'}).encode()
        req = urllib.request.Request(f'https://api.telegram.org/bot{token}/sendMessage', data=data)
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status == 200
    except Exception:
        return False


USAGE = '사용법: hq_watch.py  (무인자=앱·서버 점검, 상태 바뀌면 알림)'


def main():
    import sys
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    if args:
        print(USAGE, file=sys.stderr)
        return 2
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    try:
        prev = json.load(open(STATE, encoding='utf-8'))
    except Exception:
        prev = {}
    cur, changes = {}, []
    for name, kind, target in TARGETS:
        ok, detail = check(kind, target)
        cur[name] = {'ok': ok, 'detail': detail}
        was = prev.get(name, {}).get('ok')
        if was is True and not ok:
            changes.append(f"🔴 <b>{name}</b> 응답 없음 ({detail})")
        elif was is False and ok:
            changes.append(f"🟢 <b>{name}</b> 다시 정상")
    now = datetime.datetime.now().strftime('%m-%d %H:%M')
    if changes:
        head = f"<b>서버 점검 {now}</b>\n"
        send(head + '\n'.join(changes))
    json.dump(cur, open(STATE, 'w', encoding='utf-8'), ensure_ascii=False)
    bad = [k for k, v in cur.items() if not v['ok']]
    print(json.dumps({'ok': True, '이상': bad, '알림': len(changes)}, ensure_ascii=False))


if __name__ == '__main__':
    import sys
    sys.exit(main() or 0)
