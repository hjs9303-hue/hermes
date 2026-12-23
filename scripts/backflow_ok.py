#!/usr/bin/env python3
"""261214-53 확인 스크립트 — 환류가 실제로 도는지 눈으로 확인한다."""
import json
import os
import subprocess
import sys
import urllib.request

S = os.path.expanduser('~/.hermes/scripts')
Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
ok = True


def say(cond, msg):
    global ok
    print(('OK   ' if cond else 'FAIL ') + msg)
    if not cond:
        ok = False


# 1) 스크립트가 있고 문법이 맞는가
p = os.path.join(S, 'proposal_backflow.py')
say(os.path.isfile(p), 'proposal_backflow.py 있음')
r = subprocess.run(['python3', '-m', 'py_compile', p], capture_output=True, timeout=60)
say(r.returncode == 0, 'proposal_backflow.py 문법 통과')

# 2) hq_do 완료 훅에 배선됐는가
hq = open(os.path.join(S, 'hq_do.py'), encoding='utf-8').read()
say('proposal_backflow.py' in hq, 'hq_do.py 완료 훅에 환류 배선됨')

# 3) 결재함이 '처리됨'을 실제로 내려 주는가
try:
    with urllib.request.urlopen('http://127.0.0.1:8082/api/debates', timeout=15) as resp:
        d = json.loads(resp.read().decode('utf-8'))
    its = d.get('items') or []
    n_done = sum(1 for i in its if i.get('status') == '처리됨')
    say(d.get('ok') is True, '/api/debates 응답 ok')
    say(n_done >= 1, "'처리됨' 으로 내려간 제안 %d건" % n_done)
except Exception as exc:
    say(False, '/api/debates 조회 실패: %s' % exc)

# 4) 서버 코드에 판정이 들어갔는가
col = open(os.path.join(os.path.expanduser('~/.hermes/services/runtime/dashboard'),
                        'routes/collab.py'), encoding='utf-8').read()
say('## 처리 결과' in col and '처리됨' in col, 'collab.py 에 결과 판정 있음')

# 5) 화면 JS 가 '처리됨'을 안다
js = open(os.path.join(os.path.expanduser('~/.hermes/services/runtime/dashboard'),
                       'static/js/collab_debates.js'), encoding='utf-8').read()
say('처리됨' in js, 'collab_debates.js 가 처리됨 표시')

print('VERDICT', 'OK' if ok else 'FAIL')
sys.exit(0 if ok else 1)
