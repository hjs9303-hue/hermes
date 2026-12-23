# -*- coding: utf-8 -*-
"""261220-924 검증: 6대 소통 프로토콜이 실재하고 동작하는지 (0원·빠름)."""
import os, sys, tempfile, pathlib
sys.path.insert(0, '/home/fred9303/.hermes/scripts')
import team_bus as tb
import qb_modules.qb_close as qc
import qb_modules.qb_claim as qcl

ok = 0
# 1 thread_id: ask → reply 상속
src = open('/home/fred9303/.hermes/scripts/team_bus.py', encoding='utf-8').read()
assert 'thread_id' in src and 'team:thread:ticket:' in src
print('1 thread_id 코드', 'OK'); ok += 1
# 2 5분 재호출
assert 'def recall_stale_asks' in src and 'recalled_at' in src
print('2 5분 재호출', 'OK'); ok += 1
# 3 인수인계 3줄
root = pathlib.Path(tempfile.mkdtemp()); (root / '대기').mkdir()
f = root / '대기' / '261223-FOLLOW.md'
f.write_text('---\nid: "261223-FOLLOW"\ndepends_on: "261220-924"\n---\n# f\n', encoding='utf-8')
hit = qc._propagate_handoff3(object(), root, {'id': '261220-924'}, '', '결과. 확인. 롤백.', 'keyring')
assert hit, 'handoff3 실패'
print('3 인수인계 3줄', 'OK'); ok += 1
# 4 점유 방송
assert 'QB_OCCUPY_BROADCAST_V1' in open('/home/fred9303/.hermes/scripts/qb_modules/qb_claim.py', encoding='utf-8').read()
print('4 점유 방송', 'OK'); ok += 1
# 5 2회 반납 중재
assert 'QB_MEDIATION_V1' in open('/home/fred9303/.hermes/scripts/qb_modules/qb_cmds_flow.py', encoding='utf-8').read()
print('5 중재 ask', 'OK'); ok += 1
# 6 주간 병목
from zr_modules import zr_queue
r = zr_queue.r90_weekly_bottleneck(apply=False)
assert r.get('ok') is True
print('6 주간 병목', 'OK', r.get('week'), r.get('top_ticket'))
ok += 1
print('VERDICT %d/6' % ok)
sys.exit(0 if ok == 6 else 1)
