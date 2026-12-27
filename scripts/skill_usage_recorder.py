#!/usr/bin/env python3
"""스킬 사용 기록 자동 집계 스크립트.

261227-40 REAL_SAVED_ONLY_V1: '실제 모델 회피 영수증' 게이트(소비자 측 보강).
  work_core_runs(또는 _archive)에 같은 티켓의 영수증이 실제로 있고
  slot_saved is True · verify.ok is True · outcome == CANDIDATE_DONE · status == READY_TO_CLOSE
  일 때만 '절감'으로 집계한다. work_core.py 는 건드리지 않는다.
  롤백: REAL_SAVED_ONLY_V1=0 → 옛처럼 게이트 없이 집계.

261227-363 GITBAP3 학습 폐루프(173·80·125·S39·S70):
  - 단순 조회(lookup_count) vs 실제 업무 해결(used_success_count) 분리 집계
  - 오추천(wrong_recommend_count)·놓친 누락(missed_count) 2카운터
  - 적중률(hit_rate)·우선순위 점수(priority_score) → ranked_skills()/rank_order()
  - 롤백: GITBAP3_LOOP_V1=0(전체) · SKILL_USAGE_SPLIT_V1=0(분리 집계만 옛 동작으로)
"""
import json
import os
import sys
from pathlib import Path
from datetime import datetime, timezone

SKILL_USAGE_PATH = Path.home() / '.hermes/runtime/state/skill_usage.json'
SESSION_LOG_PATH = Path.home() / '.hermes/runtime/state/skill_usage_session.jsonl'
WORK_CORE_RUNS_DIR = Path.home() / '.hermes/state/work_core_runs'
REAL_SAVED_ENV = 'REAL_SAVED_ONLY_V1'
SPLIT_ENV = 'SKILL_USAGE_SPLIT_V1'
GITBAP3_ENV = 'GITBAP3_LOOP_V1'
SPLIT_COUNTERS = ('lookup_count', 'used_success_count', 'wrong_recommend_count', 'missed_count')


def split_enabled():
    """261227-363: 기본 ON. GITBAP3_LOOP_V1=0 또는 SKILL_USAGE_SPLIT_V1=0 이면 옛 동작(롤백)."""
    if str(os.environ.get(GITBAP3_ENV, '1')).strip() == '0':
        return False
    return str(os.environ.get(SPLIT_ENV, '1')).strip() != '0'



def real_saved_only_enabled():
    """기본 ON(1). REAL_SAVED_ONLY_V1=0 이면 옛 동작(롤백)."""
    return str(os.environ.get(REAL_SAVED_ENV, '1')).strip() != '0'


def _receipt_paths(runs_dir=None):
    base = Path(runs_dir) if runs_dir else WORK_CORE_RUNS_DIR
    for d in (base, base / '_archive'):
        try:
            if d.is_dir():
                for p in sorted(d.glob('run_*.json')):
                    yield p
        except OSError:
            continue


def verify_saved_receipt(ticket, lease_token=None, runs_dir=None):
    """같은 티켓의 '실제 무토큰 검증 완료' work_core 영수증이 있는지 확인한다.

    조건: ticket 일치(+ lease_token 이 주어지면 일치), slot_saved is True,
          verify.ok is True, outcome == 'CANDIDATE_DONE', status == 'READY_TO_CLOSE'.
    최신 영수증부터 본다. 반환 dict: verified / reason / receipt / receipt_name.
    """
    tk = str(ticket or '').strip()
    if not tk:
        return {"verified": False, "reason": "no_ticket", "receipt": None, "receipt_name": None}
    lt = str(lease_token or '').strip()
    found_any = False
    lease_ok_any = False
    saw_slot_saved = False
    for p in sorted(_receipt_paths(runs_dir), key=lambda x: x.name, reverse=True):
        try:
            d = json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        if str(d.get('ticket') or '').strip() != tk:
            continue
        found_any = True
        if lt and str(d.get('lease_token') or '').strip() != lt:
            continue
        lease_ok_any = True
        if d.get('slot_saved') is not True:
            continue
        saw_slot_saved = True
        if d.get('status') != 'READY_TO_CLOSE' or d.get('outcome') != 'CANDIDATE_DONE':
            continue
        v = d.get('verify')
        if not (isinstance(v, dict) and v.get('ok') is True):
            continue
        return {"verified": True, "reason": "ok", "receipt": str(p), "receipt_name": p.name}
    if not found_any:
        return {"verified": False, "reason": "receipt_missing", "receipt": None, "receipt_name": None}
    if lt and not lease_ok_any:
        return {"verified": False, "reason": "lease_token_mismatch", "receipt": None, "receipt_name": None}
    if not saw_slot_saved:
        return {"verified": False, "reason": "slot_saved_not_true", "receipt": None, "receipt_name": None}
    return {"verified": False, "reason": "receipt_not_verified", "receipt": None, "receipt_name": None}


def ensure_file(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps({"version":1,"last_updated":datetime.now(timezone.utc).isoformat(),"total_skills":0,"skills":{}}, ensure_ascii=False))

def load_usage(path: Path) -> dict:
    ensure_file(path)
    return json.loads(path.read_text())

def save_usage(path: Path, data: dict):
    """운영 파일 보호장치를 적용해 저장한다."""
    # 보호 1: 운영 경로 검증
    expected = (Path.home() / '.hermes/runtime/state/skill_usage.json').resolve()
    if path.resolve() != expected:
        raise ValueError(f"운영 파일 경로 위반: {path} (expected: {expected})")

    # 보호 2: 빈 덮어쓰기 차단
    if not data.get('skills'):
        raise ValueError("운영 파일 덮어쓰기 차단: skills가 비어있음")

    # 보호 3: 쓰기 전 백업
    backup_path = path.parent / (path.name + '.bak')
    if path.exists():
        backup_path.write_bytes(path.read_bytes())

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def record_skills(skill_names, kind='lookup'):
    """운영 skill_usage.json에 사용 기록을 추가한다.

    261227-363: 분리 집계 ON 이면 kind='lookup'(기본)은 lookup_count 만, kind='used_success'는
    used_success_count 와 last_used_at 을 올린다. 롤백(SPLIT_ENV=0 / GITBAP3_LOOP_V1=0)이면 옛 동작 그대로.
    """
    # 보호 4: 시험 데이터 필터
    skill_names = [n for n in skill_names if not str(n).startswith('test_')]
    if not skill_names:
        return
    if kind not in ('lookup', 'used_success'):
        kind = 'lookup'
    split = split_enabled()

    data = load_usage(SKILL_USAGE_PATH)
    now = datetime.now(timezone.utc).isoformat()
    data['last_updated'] = now
    data['version'] = 2  # 갈래A 정본 스키마
    if split:
        data['usage_split_version'] = 1
    for name in skill_names:
        entry = data['skills'].setdefault(name, {
            'view_count': 0,
            'last_viewed_at': None,
            'last_used_at': None,
            'first_seen_at': now,
            'source': 'auto'
        })
        entry['view_count'] = entry.get('view_count', 0) + 1
        entry['last_viewed_at'] = now
        if split:
            _ensure_split_fields(entry)
            if kind == 'used_success':
                entry['used_success_count'] += 1
                entry['last_used_at'] = now
                entry['last_used_success_at'] = now
            else:
                entry['lookup_count'] += 1
            _ensure_split_fields(entry)
        else:
            entry['last_used_at'] = now
    data['total_skills'] = len(data['skills'])
    save_usage(SKILL_USAGE_PATH, data)
    # append session log
    with SESSION_LOG_PATH.open('a', encoding='utf-8') as f:
        row = {'ts': now, 'skills': skill_names}
        if split:
            row['kind'] = kind
        f.write(json.dumps(row, ensure_ascii=False) + '\n')


def _split_counts(entry):
    e = entry if isinstance(entry, dict) else {}
    def _i(k):
        try:
            return int(e.get(k) or 0)
        except (TypeError, ValueError):
            return 0
    return _i('lookup_count'), _i('used_success_count'), _i('wrong_recommend_count'), _i('missed_count')


def skill_hit_rate(entry):
    """적중률 = 실제 업무 해결 / (실제 해결 + 오추천). 기록이 없으면 0.0."""
    _lookup, used, wrong, _missed = _split_counts(entry)
    denom = used + wrong
    return round(used / denom, 4) if denom else 0.0


def skill_priority_score(entry):
    """적중률 높은 레시피·스킬을 상단으로 올리는 우선순위 점수.

    베이즈 평활 적중률 (해결+1)/(해결+오추천+2)×100 + 실제 해결 가산 − 놓친 누락 감점.
    """
    _lookup, used, wrong, missed = _split_counts(entry)
    smoothed = (used + 1.0) / (used + wrong + 2.0)
    return round(smoothed * 100.0 + min(used, 100) * 0.5 - min(missed, 100) * 1.0, 3)


def _ensure_split_fields(entry):
    """기존 v2 엔트리에 분리 집계 필드를 추가하고 적중률·우선순위를 갱신한다."""
    for k in SPLIT_COUNTERS:
        try:
            entry[k] = int(entry.get(k) or 0)
        except (TypeError, ValueError):
            entry[k] = 0
    entry['hit_rate'] = skill_hit_rate(entry)
    entry['priority_score'] = skill_priority_score(entry)
    return entry


def record_counter(skill_names, kind, reason=''):
    """오추천(wrong)·놓친 누락(missed) 카운터를 기록한다(261227-363·80·125·S39·S70).

    kind='wrong'  : 추천·조회했지만 실제 업무 해결로 이어지지 않은 오추천
    kind='missed' : 기존 레시피·스킬이 있었는데 추천·사용되지 않은 놓친 누락
    롤백: GITBAP3_LOOP_V1=0 또는 SKILL_USAGE_SPLIT_V1=0 이면 기록하지 않는다.
    """
    if kind not in ('wrong', 'missed'):
        raise ValueError('kind must be wrong|missed')
    if not split_enabled():
        return {'recorded': False, 'split': False, 'kind': kind, 'reason': 'rollback_switch'}
    names = [n for n in (skill_names or []) if not str(n).startswith('test_')]
    if not names:
        return {'recorded': False, 'split': True, 'kind': kind, 'reason': 'no_skills'}
    field = 'wrong_recommend_count' if kind == 'wrong' else 'missed_count'
    data = load_usage(SKILL_USAGE_PATH)
    now = datetime.now(timezone.utc).isoformat()
    data['last_updated'] = now
    data['usage_split_version'] = 1
    for name in names:
        entry = data['skills'].setdefault(name, {
            'view_count': 0, 'last_viewed_at': None, 'last_used_at': None,
            'first_seen_at': now, 'source': 'auto'})
        _ensure_split_fields(entry)
        entry[field] += 1
        entry['last_wrong_at' if kind == 'wrong' else 'last_missed_at'] = now
        if reason:
            entry['last_counter_reason'] = str(reason)[:160]
        _ensure_split_fields(entry)
    data['total_skills'] = len(data['skills'])
    save_usage(SKILL_USAGE_PATH, data)
    return {'recorded': True, 'split': True, 'kind': kind, 'field': field, 'skills': names}


def _read_usage_readonly():
    try:
        return json.loads(SKILL_USAGE_PATH.read_text(encoding='utf-8'))
    except Exception:
        return {}


def ranked_skills(limit=None, min_used=0, prefix=None):
    """적중률·우선순위 높은 순으로 스킬·레시피를 돌려준다(261227-363·173). 읽기 전용."""
    data = _read_usage_readonly()
    skills = data.get('skills') if isinstance(data, dict) else {}
    if not isinstance(skills, dict):
        skills = {}
    rows = []
    for name, entry in skills.items():
        if not isinstance(entry, dict):
            continue
        if prefix and not str(name).startswith(prefix):
            continue
        lookup, used, wrong, missed = _split_counts(entry)
        if used < int(min_used or 0):
            continue
        rows.append({
            'name': name,
            'priority_score': skill_priority_score(entry),
            'hit_rate': skill_hit_rate(entry),
            'used_success_count': used,
            'lookup_count': lookup,
            'wrong_recommend_count': wrong,
            'missed_count': missed,
            'last_used_at': entry.get('last_used_at'),
        })
    rows.sort(key=lambda r: (-r['priority_score'], -r['used_success_count'], -r['hit_rate'], r['name']))
    if limit:
        rows = rows[:int(limit)]
    return rows


def rank_order(names):
    """후보 이름 목록을 적중률·우선순위 높은 순으로 정렬한다(모르는 이름·동점은 원래 순서 유지).

    261227-363(173): recipe_exec_engine 등 추천·매칭 소비자가 적중률 높은 레시피를 상단에 두게 한다.
    """
    names = list(names or [])
    data = _read_usage_readonly()
    skills = data.get('skills') if isinstance(data, dict) else {}
    if not isinstance(skills, dict):
        skills = {}
    scored = []
    for idx, nm in enumerate(names):
        entry = skills.get(nm) if isinstance(skills.get(nm), dict) else {}
        scored.append((-float(skill_priority_score(entry)), -int(entry.get('used_success_count') or 0), idx, nm))
    scored.sort()
    return [nm for _s, _u, _i, nm in scored]


def format_ranking(rows):
    if not rows:
        return '[skill_rank] 기록 없음'
    lines = ['[skill_rank] 적중률·우선순위 높은 순 (lookup=단순조회 · used=실제해결 · wrong=오추천 · missed=누락)']
    for i, r in enumerate(rows, 1):
        lines.append(f"  {i}. {r['name']} — score={r['priority_score']} hit={r['hit_rate']} · "
                     f"used={r['used_success_count']} lookup={r['lookup_count']} "
                     f"wrong={r['wrong_recommend_count']} missed={r['missed_count']}")
    return '\n'.join(lines)


def record_saved_skills(skill_names, ticket, lease_token=None, runs_dir=None):
    """261227-40: 영수증이 확인된 무토큰 작업만 '절감'으로 집계한다.

    REAL_SAVED_ONLY_V1=0(롤백)이면 영수증 없이도 옛처럼 기록한다.
    같은 (ticket, receipt) 세대는 한 번만 센다(재호출 중복 0).
    """
    names = [n for n in (skill_names or []) if not str(n).startswith('test_')]
    tk = str(ticket or '').strip()
    gate_on = real_saved_only_enabled()
    vr = {"verified": None, "reason": "gate_off", "receipt": None, "receipt_name": None}
    if gate_on:
        vr = verify_saved_receipt(tk, lease_token=lease_token, runs_dir=runs_dir)
        if not vr.get("verified"):
            return {"recorded": False, "gated": True, "reason": vr.get("reason"),
                    "ticket": tk, "receipt": None}
    elif not tk:
        return {"recorded": False, "gated": False, "reason": "no_ticket", "ticket": tk, "receipt": None}
    if not names:
        return {"recorded": False, "gated": gate_on, "reason": "no_skills", "ticket": tk,
                "receipt": vr.get("receipt_name")}

    record_skills(names, kind='used_success')

    data = load_usage(SKILL_USAGE_PATH)
    sav = data.get('savings')
    if not isinstance(sav, dict):
        sav = {}
        data['savings'] = sav
    items = sav.get('items')
    if not isinstance(items, dict):
        items = {}
        sav['items'] = items
    now = datetime.now(timezone.utc).isoformat()
    key = "%s|%s" % (tk, vr.get('receipt_name') or 'no_receipt')
    newly = key not in items
    if newly:
        items[key] = {
            "ticket": tk,
            "receipt": vr.get("receipt_name"),
            "receipt_path": vr.get("receipt"),
            "skills": names,
            "at": now,
            "lease_token_checked": bool(str(lease_token or '').strip()),
        }
        sav['count'] = int(sav.get('count') or 0) + 1
        sav['last_at'] = now
        sav['version'] = 1
        sav['mode'] = 'receipt_verified' if gate_on else 'gate_off'
        for nm in names:
            e = data.get('skills', {}).get(nm)
            if isinstance(e, dict):
                e['saved_count'] = int(e.get('saved_count') or 0) + 1
        save_usage(SKILL_USAGE_PATH, data)
    return {"recorded": True, "gated": gate_on, "new_saving": newly,
            "savings_count": int(sav.get('count') or 0), "ticket": tk,
            "receipt": vr.get("receipt_name")}


def _parse_cli(argv):
    """옛 사용법(위치 인자만) 그대로 + 분리 집계·순위 플래그(261227-363)."""
    skills, ticket, lease = [], None, None
    opts = {'kind': None, 'wrong': False, 'missed': False, 'reason': '', 'rank': False,
            'json': False, 'limit': None, 'min_used': 0, 'prefix': None}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--ticket' and i + 1 < len(argv):
            ticket = argv[i + 1]; i += 2; continue
        if a.startswith('--ticket='):
            ticket = a.split('=', 1)[1]; i += 1; continue
        if a == '--lease-token' and i + 1 < len(argv):
            lease = argv[i + 1]; i += 2; continue
        if a.startswith('--lease-token='):
            lease = a.split('=', 1)[1]; i += 1; continue
        if a in ('--lookup', '--used-success'):
            opts['kind'] = 'lookup' if a == '--lookup' else 'used_success'; i += 1; continue
        if a == '--wrong':
            opts['wrong'] = True; i += 1; continue
        if a == '--missed':
            opts['missed'] = True; i += 1; continue
        if a in ('--rank', '--ranking'):
            opts['rank'] = True; i += 1; continue
        if a == '--json':
            opts['json'] = True; i += 1; continue
        if a == '--reason' and i + 1 < len(argv):
            opts['reason'] = argv[i + 1]; i += 2; continue
        if a == '--limit' and i + 1 < len(argv):
            opts['limit'] = int(argv[i + 1]); i += 2; continue
        if a == '--min-used' and i + 1 < len(argv):
            opts['min_used'] = int(argv[i + 1]); i += 2; continue
        if a == '--prefix' and i + 1 < len(argv):
            opts['prefix'] = argv[i + 1]; i += 2; continue
        skills.append(a); i += 1
    return skills, ticket, lease, opts


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: python skill_usage_recorder.py [--lookup|--used-success|--wrong|--missed|--rank] skill1 skill2 ...\n'
              '       python skill_usage_recorder.py --ticket <티켓ID> [--lease-token <토큰>] skill1 ...')
        sys.exit(1)
    skills, ticket, lease, opts = _parse_cli(sys.argv[1:])
    if opts['rank']:
        rows = ranked_skills(limit=opts['limit'], min_used=opts['min_used'], prefix=opts['prefix'])
        print(json.dumps(rows, ensure_ascii=False, indent=1) if opts['json'] else format_ranking(rows))
        sys.exit(0)
    if ticket is not None:
        res = record_saved_skills(skills, ticket, lease_token=lease)
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res.get('recorded') else 3)
    if opts['wrong'] or opts['missed']:
        res = record_counter(skills, 'wrong' if opts['wrong'] else 'missed', reason=opts['reason'])
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res.get('recorded') else 3)
    if not skills:
        print('Usage: python skill_usage_recorder.py [--lookup|--used-success|--wrong|--missed|--rank] skill1 ...')
        sys.exit(1)
    kind = opts['kind'] or 'lookup'
    record_skills(skills, kind=kind)
    print(f'recorded: {skills}' + (f' (kind={kind})' if split_enabled() else ''))
