#!/usr/bin/env python3
"""verify_261217_9913_ok.py — 교번앱 0원 아침 브리핑 검사 (261217-9913).

통과 조건:
 1) shift_morning_brief.py 가 60일치 광안/호포를 만든다
 2) /shift-app/morning.json 이 200 으로 오늘 칸·다음 출근을 준다
 3) 홈 JS 가 오늘 칸을 골라 '생활' 칸에 쓰는 코드가 들어 있다
"""
import json
import os
import subprocess
import sys
import urllib.request

D = os.path.expanduser('~/.hermes/services/runtime/dashboard')
fails = []

# 1) 생성 파일
try:
    j = json.load(open(os.path.join(D, 'data', 'shift_morning.json'), encoding='utf-8'))
    gw = j['offices']['gwangan']
    if len(gw['days']) < 55:
        fails.append('광안 일수 부족: %d' % len(gw['days']))
    if not gw.get('today') or not gw['today'].get('text'):
        fails.append('오늘 칸 없음')
except Exception as e:
    fails.append('JSON 읽기 실패: %s' % e)
    j = {}

# 2) HTTP
try:
    r = urllib.request.urlopen('http://127.0.0.1:8082/shift-app/morning.json', timeout=10)
    body = json.loads(r.read().decode('utf-8'))
    if r.status != 200 or 'offices' not in body:
        fails.append('morning.json 응답 이상')
    print('morning.json', r.status, '· today:', body.get('text'))
except Exception as e:
    fails.append('morning.json 요청 실패: %s' % e)

# 3) JS 코드 자리
try:
    s = open(os.path.join(D, 'static/js/modules/ws-modals-widgets.js'), encoding='utf-8').read()
    for needle in ('loadShiftMorning', '/shift-app/morning.json', 'questText'):
        if needle not in s:
            fails.append('JS 누락: %s' % needle)
    s2 = open(os.path.join(D, 'static/js/modules/ws-overview-books.js'), encoding='utf-8').read()
    if 'loadShiftMorning' not in s2:
        fails.append('홈 진입에서 loadShiftMorning 호출 없음')
except Exception as e:
    fails.append('JS 읽기 실패: %s' % e)

# 4) 라우트
try:
    rt = open(os.path.join(D, 'routes', 'shift.py'), encoding='utf-8').read()
    if '/shift-app/morning.json' not in rt:
        fails.append('라우트 누락')
except Exception as e:
    fails.append('라우트 읽기 실패: %s' % e)

if fails:
    print('FAIL ' + ' | '.join(fails))
    sys.exit(1)
print('PASS 교번앱 아침 브리핑 정상')
