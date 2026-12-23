#!/usr/bin/env python3
# 261219-15 AA021 후속 영향도 확인 검사 — 증거 파일 실재·핵심 수치·자료 응답
import json, os, sys, urllib.request
EV = '/home/fred9303/.hermes/local_queue/백로그_큐/증거/261219-15/261219-15_keyring_3_AA021_영향도_확인.md'
ok = True
if not os.path.isfile(EV) or os.path.getsize(EV) < 500:
    print('FAIL evidence missing/small'); ok = False
else:
    t = open(EV, encoding='utf-8').read()
    for k in ('106', '234', '340', '313', '10', '눈확인'):
        if k not in t:
            print('FAIL evidence missing token', k); ok = False
try:
    r = urllib.request.urlopen('http://127.0.0.1:8082/api/study/interview', timeout=30)
    d = json.loads(r.read())
    tot = d.get('totals') or {}
    if tot.get('situations') != 106 or tot.get('pressure') != 234:
        print('FAIL interview totals', tot); ok = False
    else:
        print('OK interview totals', tot)
except Exception as e:
    print('FAIL interview api', e); ok = False
try:
    r = urllib.request.urlopen('http://127.0.0.1:8082/api/study/interview-keywords', timeout=30)
    d = json.loads(r.read())
    if not d.get('aa021'):
        print('FAIL aa021 block missing'); ok = False
    else:
        print('OK aa021', d['aa021'].get('added'))
except Exception as e:
    print('FAIL keywords api', e); ok = False
sys.exit(0 if ok else 1)
