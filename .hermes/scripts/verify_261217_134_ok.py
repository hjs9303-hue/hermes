"""261217-134 검사: 닫힌 번호·중복 번호 차단 문과 이름 역할 구분이 실제로 도는지 확인한다.
읽기 전용. 임시 큐(/tmp/qbt134_verify)에서만 만져 본다. rc 0 = 통과.
(2026-12-18 keyring_2: 소스가 사라져 __pycache__ 바이트코드에서 되살림.
 명부가 2026-12-18 에 '총괄 제미나이'→'총괄 코어' 로 바뀌어 역할 기대값만 현재 명부에 맞춤 —
 '총괄' 포함 + 퇴역 아님까지 함께 확인하므로 검사는 약해지지 않는다.)
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, '/home/fred9303/.hermes/scripts')
sys.path.insert(0, '/home/fred9303/bridge_modules')

import queue_board as qb

fails = []


def check(name, cond, detail=''):
    print(('OK   ' if cond else 'FAIL ') + name + (' — ' + detail if detail else ''))
    if not cond:
        fails.append(name)


check('gate_fn', callable(getattr(qb, '_closed_dup_reason', None)))
check('closed_path_fn', callable(getattr(qb, '_closed_path_of', None)))

closed = qb._closed_path_of(qb.ROOT, '261217-132')
check('closed_132_found', closed is not None, str(closed))

fake = qb.ROOT / '대기' / '_verify_fake_ticket.md'
msg = qb._closed_dup_reason(qb.ROOT, fake, {'id': '261217-132', 'title': '검사용'})
check('closed_id_block', str(msg).startswith('CLOSED_ID'), str(msg)[:80])

msg2 = qb._closed_dup_reason(qb.ROOT, fake, {'id': '261217-999', 'superseded_by': '261217-132'})
check('superseded_block', str(msg2).startswith('CLOSED_ID'), str(msg2)[:80])

msg3 = qb._closed_dup_reason(qb.ROOT, fake, {'id': '261217-8888', 'title': '검사용'})
check('normal_not_blocked', msg3 == '', str(msg3)[:80])

tmp = Path('/tmp/qbt134_verify')
if tmp.exists():
    shutil.rmtree(tmp)
for lane in ('대기', '진행중', '완료', '취소'):
    (tmp / lane).mkdir(parents=True, exist_ok=True)
(tmp / '번호매핑.md').write_text('# 번호매핑\n\n| 번호 | id | 경로 |\n|---|---|---|\n', encoding='utf-8')


def mk(lane, tid, title, who=''):
    d = tmp / lane / who if who else tmp / lane
    d.mkdir(parents=True, exist_ok=True)
    p = d / f'{tid}_{title.replace(" ", "_")}.md'
    p.write_text(
        f'---\nid: "{tid}"\ntitle: "{title}"\nstatus: "진행중"\nclaimed_by: "{who}"\n---\n# {title}\n',
        encoding='utf-8')
    return p


try:
    qb._FILE_LIST_CACHE.update({'pending': None, 'active': None, 'done': None, 'ts': 0})
except Exception:
    pass

mk('진행중', '261217-V1', '같은 일', who='keyring_2')
wait = mk('대기', '261217-V1', '같은 일')
m4 = qb._closed_dup_reason(tmp, wait, {'id': '261217-V1', 'title': '같은 일'})
check('dup_same_title_block', str(m4).startswith('DUP_ID'), str(m4)[:80])

mk('진행중', '261217-V2', '다른 일', who='keyring_2')
wait2 = mk('대기', '261217-V2', '새 일')
m5 = qb._closed_dup_reason(tmp, wait2, {'id': '261217-V2', 'title': '새 일'})
check('dup_other_title_warn_only', m5 == '', str(m5)[:80])

shutil.rmtree(tmp, ignore_errors=True)

import team_roster as tr

role = tr.role_of('gemini_agent')
check('role_gemini_agent', ('총괄' in role) and not tr.is_retired('gemini_agent'), role)
check('role_gemini_2_retired', '퇴역' in tr.role_of('gemini_2'), tr.role_of('gemini_2'))
check('is_retired', tr.is_retired('gemini_3') and not tr.is_retired('gemini_agent'))
check('retired_team', len(tr.retired_team().get('members') or []) >= 5, str(tr.retired_team())[:120])

src = Path('/home/fred9303/.hermes/scripts/queue_board.py').read_text(encoding='utf-8')
check('retired_in_claim', ('"gemini_2"' in src) and ('RETIRED_WORKER' in src))

print('RESULT', 'PASS' if not fails else 'FAIL:' + ','.join(fails))
sys.exit(0 if not fails else 1)
