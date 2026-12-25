#!/usr/bin/env python3
"""hq_backup — 백업이 조용히 멈췄는지 본다. 마지막 성공 시각 vs 기대 주기."""
import json, subprocess, datetime, sys

def sh(c):
    return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=30).stdout

now = datetime.datetime.now().timestamp()
try:
    timers = json.loads(sh('systemctl --user list-timers --all --no-pager --output=json'))
except Exception:
    print(json.dumps({'ok': False, 'items': []})); sys.exit(0)

KEY = ('backup', 'restore', 'snapshot', 'drill', '백업', '복원')
items = []
for t in timers:
    unit = t.get('unit') or ''
    if not any(k in unit.lower() for k in KEY):
        continue
    last = (t.get('last') or 0) / 1e6
    nxt = (t.get('next') or 0) / 1e6
    age_h = round((now - last) / 3600, 1) if last else None
    interval = round((nxt - last) / 3600, 1) if (last and nxt and nxt > last) else None
    svc = (t.get('activates') or '').strip()
    result, code, started = '', '', ''
    if svc:
        out = sh(f'systemctl --user show -p Result -p ExecMainStatus -p ExecMainStartTimestamp {svc}')
        for line in out.splitlines():
            if line.startswith('Result='):
                result = line.split('=', 1)[1]
            if line.startswith('ExecMainStatus='):
                code = line.split('=', 1)[1]
            if line.startswith('ExecMainStartTimestamp='):
                started = line.split('=', 1)[1].strip()

    # 타이머의 last가 0이어도 서비스는 돈 적이 있을 수 있다 → 서비스 실행 시각으로 보완
    if not last and started:
        try:
            dt = datetime.datetime.strptime(started, '%a %Y-%m-%d %H:%M:%S %Z')
            last = dt.timestamp()
            age_h = round((now - last) / 3600, 1)
        except Exception:
            pass

    if not last:
        status = '기록 없음'
    elif interval and age_h is not None and age_h > interval * 1.6 and age_h > 1:
        status = '늦음'
    elif not nxt and last:
        status = '멈춤'
    elif not nxt:
        status = '멈춤'
    elif interval and age_h is not None and age_h > interval * 1.6 and age_h > 1:
        status = '늦음'
    else:
        status = '정상'

    items.append({'unit': unit.replace('.timer', ''), 'age_h': age_h, 'interval_h': interval,
                  'status': status, 'result': result, 'code': code})

order = {'멈춤': 0, '늦음': 1, '기록 없음': 2, '정상': 3}
items.sort(key=lambda x: (order.get(x['status'], 9), -(x['age_h'] or 0)))
bad = [i for i in items if i['status'] != '정상']
print(json.dumps({'ok': True, 'bad': len(bad), 'items': items}, ensure_ascii=False))
