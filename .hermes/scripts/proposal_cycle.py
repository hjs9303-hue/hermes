# -*- coding: utf-8 -*-
"""제안함 순환 현황 — 읽기 전용 점검(삭제·이동 없음).

세 가지를 한 번에 본다:
 1. 오래된 제안 기준: 미판정 제안의 나이 분포와 '결정 필요' 후보(기본 7일 이상).
 2. 정리 후보 목록: 기본 30일 이상 미판정 (목록만 남기고 삭제는 사람이 결정).
 3. 승인 → 티켓 연결: 결재함 '승인' 문서 수와 전자결재 출처 티켓 수.
"""
import json, re, sys, time
from pathlib import Path

BOX = Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/제안함')
QUEUE = Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐')
DECIDED = Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/아카이브/결정됨')
OLD_DECIDE_DAYS = 7
OLD_CLEAN_DAYS = 30
DECISION_WORDS = ('지우님 결정', '지우님 승인', '결정 필요', '방향 결정', '승인 필요')

def judged(t):
    return bool(re.search(r'^verdict:', t, re.M) or re.search(r'^##\s*✅\s*상태', t, re.M)
                or '## 처리 결과' in t or '## 결재함 이관' in t)

now = time.time()
rows = []
for f in sorted(BOX.glob('*.md')):
    if '.bak' in f.name:
        continue
    t = f.read_text(encoding='utf-8', errors='ignore')
    age = (now - f.stat().st_mtime) / 86400.0
    words = [w for w in DECISION_WORDS if w in t[:2000]]
    rows.append({'name': f.name, 'age_days': round(age, 2), 'judged': judged(t),
                 'decision_words': words})

unjudged = [r for r in rows if not r['judged']]
decide = [r for r in unjudged if r['age_days'] >= OLD_DECIDE_DAYS or r['decision_words']]
clean = [r for r in unjudged if r['age_days'] >= OLD_CLEAN_DAYS]

approved_docs = [p for p in DECIDED.glob('*.md') if '.bak' not in p.name] if DECIDED.is_dir() else []
ejsrc = 0
for d in ('대기', '보류', '완료'):
    for p in (QUEUE / d).rglob('*.md'):
        try:
            if '전자결재' in p.read_text(encoding='utf-8', errors='ignore')[:2000]:
                ejsrc += 1
        except Exception:
            pass

# 20261221 갈래D: 하위 포함 총수(220) 착시 방지 — 실질/아카이브/보강요청 분리 표시
def _sub_count(sub):
    d = BOX / sub
    return len([p for p in d.rglob('*.md') if '.bak' not in p.name]) if d.is_dir() else 0
_meta_missing = 0
_titles = {}
_dup_titles = []
for _f in sorted(BOX.glob('*.md')):
    if '.bak' in _f.name: continue
    _t = _f.read_text(encoding='utf-8', errors='ignore')
    _head = _t[:2000]
    if not all(re.search(rf'^{k}:', _head, re.M) for k in ('id', 'title', 'ready')):
        _meta_missing += 1
    _m = re.search(r'^title:\s*"?([^"\n]+)', _head, re.M) or re.search(r'^#\s+(.+)$', _t, re.M)
    if _m:
        _key = re.sub(r'[^0-9a-z가-힣]+', '', _m.group(1).lower())
        if _key in _titles: _dup_titles.append([_titles[_key], _f.name])
        else: _titles[_key] = _f.name
out = {
    '제안함_실질_top': len(rows),
    '제안함_아카이브': _sub_count('아카이브') + _sub_count('_아카이브') + _sub_count('_archive_20261216'),
    '제안함_보강요청': _sub_count('보강요청'),
    '제안함_하위포함총수_참고만': len([p for p in BOX.rglob('*.md') if '.bak' not in p.name]),
    '메타누락_id_title_ready': _meta_missing,
    '중복제목_실질내': _dup_titles,
    '제안함_문서': len(rows),
    '판정됨': len(rows) - len(unjudged),
    '미판정': len(unjudged),
    '결정필요_기준일': OLD_DECIDE_DAYS,
    '결정필요_후보': [r['name'] for r in decide],
    '정리후보_기준일': OLD_CLEAN_DAYS,
    '정리후보': [r['name'] for r in clean],
    '가장_오래된_일': max([r['age_days'] for r in rows], default=0),
    '결재함_승인_문서': len(approved_docs),
    '전자결재_출처_티켓': ejsrc,
    '규칙': {
        '결정필요': f'미판정이고 나이 {OLD_DECIDE_DAYS}일 이상이거나 본문에 결정/승인 요청 낱말이 있으면 결정 필요 목록에 올린다.',
        '정리후보': f'미판정이고 나이 {OLD_CLEAN_DAYS}일 이상이면 정리 후보 목록에만 적는다. 삭제·이동은 사람이 목록과 근거를 확인한 뒤 결정한다.',
        '자동삭제': False,
    },
}

# --- AA060 제안함 속도 균형 (2026-12-19) ---
# 만드는 속도가 결정 속도를 넘으면 새 제안 생성을 멈추라고 권고하고,
# 오래된 제안을 자료·결정·종료 후보로 분류한다. 삭제·이동은 하지 않는다.
BOX_CAP = 30  # 제안함 총량 상한. 넘으면 생성 멈춤 권고
def speed_balance(rows, decided_today, now_ts):
    today = time.strftime('%Y-%m-%d', time.localtime(now_ts))
    created_today = sum(1 for r in rows if r.get('mtime_day') == today)
    net = created_today - decided_today
    stop = len(rows) > BOX_CAP or net > 0
    classify = {'자료': [], '결정': [], '종료후보': []}
    for r in rows:
        if r['judged']:
            classify['자료'].append(r['name'])
        elif r['age_days'] >= OLD_CLEAN_DAYS:
            classify['종료후보'].append(r['name'])
        elif r['age_days'] >= OLD_DECIDE_DAYS or r['decision_words']:
            classify['결정'].append(r['name'])
    return {'오늘_생성': created_today, '오늘_결정': decided_today,
            '순증가': net, '총량상한': BOX_CAP,
            '생성멈춤권고': stop, '오래된제안_분류': classify}

if '--selftest' in sys.argv:
    t = time.time(); today = time.strftime('%Y-%m-%d', time.localtime(t))
    fake = [
        {'name': 'a.md', 'age_days': 0.1, 'judged': False, 'decision_words': [], 'mtime_day': today},
        {'name': 'b.md', 'age_days': 0.2, 'judged': False, 'decision_words': [], 'mtime_day': today},
        {'name': 'c.md', 'age_days': 40, 'judged': False, 'decision_words': [], 'mtime_day': '2026-11-01'},
        {'name': 'd.md', 'age_days': 9, 'judged': False, 'decision_words': ['결정 필요'], 'mtime_day': '2026-12-10'},
        {'name': 'e.md', 'age_days': 3, 'judged': True, 'decision_words': [], 'mtime_day': '2026-12-16'},
    ]
    r1 = speed_balance(fake, decided_today=0, now_ts=t)
    assert r1['오늘_생성'] == 2 and r1['순증가'] == 2 and r1['생성멈춤권고'] is True, r1
    assert r1['오래된제안_분류'] == {'자료': ['e.md'], '결정': ['d.md'], '종료후보': ['c.md']}, r1
    r2 = speed_balance(fake, decided_today=5, now_ts=t)
    assert r2['순증가'] == -3 and r2['생성멈춤권고'] is False, r2
    print('SELFTEST_OK', json.dumps(r1, ensure_ascii=False))
    raise SystemExit

for r, f in zip(rows, sorted([x for x in BOX.glob('*.md') if '.bak' not in x.name])):
    r['mtime_day'] = time.strftime('%Y-%m-%d', time.localtime(f.stat().st_mtime))
_today = time.strftime('%Y-%m-%d', time.localtime(now))
_decided_today = sum(1 for p2 in approved_docs
                     if time.strftime('%Y-%m-%d', time.localtime(p2.stat().st_mtime)) == _today)
out['속도균형'] = speed_balance(rows, _decided_today, now)
out['규칙']['속도균형'] = '오늘 생성>오늘 결정이거나 제안함 총량이 상한을 넘으면 새 제안 생성을 멈추라고 권고한다. 오래된 제안은 자료·결정·종료후보로 분류만 하고 삭제·이동은 사람이 결정한다.'
print(json.dumps(out, ensure_ascii=False, indent=1))
