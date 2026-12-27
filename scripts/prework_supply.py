#!/usr/bin/env python3
import os, sys
if os.environ.get("PREWORK_LEGACY_ENABLE") != "1": sys.exit(0)
"""선작업 공급 (261217-120 개선판 · keyring_3_2)

7가지 입구 좁히기를 이 한 파일에 합쳤다(새 문지기 없음).
 1) 앞줄 티켓만: 대기 후보를 (prio, mtime) 순으로 정렬해 앞줄 N건에만 선작업을 만든다
 2) 본티켓 하나에 선작업 하나: 대기·진행중·보류·취소·완료 어디든 prework_for 가 있으면
    새로 만들지 않는다(중복 차단 수를 센다 — 기존 선작업에 결과는 자동으로 이어 붙는다)
 3) 확인 시각 + 24시간 지나면 낡음 표시 (결과 블록에 적고, 낡은 블록에는 낡음 줄을 붙인다)
 4) 큐잉이 쉬면 총괄팀 빈 사람을 임시 확인 대타로 지정(prework_daeta)
 5) 헤르메스는 선작업만 — queue_board.usable/factory_supervisor 의 기존 차단이 담당(여기서 다시 안 만든다)
 6) 성과는 개수가 아니라 '본티켓이 붙은 결과를 보고 실제로 시작했는가'로 잰다(prework_perf.json)
 7) 부하 10 초과면 선작업 생성 0건
"""

# === SINGLE_INSTANCE_FLOCK (pickle_2 2026-12-20) ===
import fcntl as _fcntl, sys as _sys
try:
    _lock_fp = open("/tmp/prework_supply.flock", "w")
    _fcntl.flock(_lock_fp, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
except OSError:
    _sys.exit(0)
# === /SINGLE_INSTANCE_FLOCK ===
import pathlib, re, subprocess, datetime, os, json, sys, time

Q = pathlib.Path(os.environ.get('PREWORK_SUPPLY_ROOT', '/home/fred9303/.hermes/local_queue/백로그_큐'))
WAIT, DOING, DONE = Q / '대기', Q / '진행중', Q / '완료'
# 261217-9910: 선작업은 '보조' 레인(폴더)에 산다. 대기/ 는 실제 실행 대기만 센다.
LANE = Q / '보조'
STATE = pathlib.Path(os.environ.get('PREWORK_SUPPLY_STATE', str(pathlib.Path.home() / '.hermes/state')))
KST = datetime.timezone(datetime.timedelta(hours=9))
NOW = datetime.datetime.now(KST)


def _now_iso():
    return NOW.strftime('%Y-%m-%dT%H:%M:%S+09:00')


def _ts(s):
    """'YYYY-MM-DDTHH:MM:SS+09:00' → datetime (없거나 이상하면 None)"""
    s = (s or '').strip()
    if not s:
        return None
    try:
        d = datetime.datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=KST)
    return d


def _stamp(d):
    return d.astimezone(KST).strftime('%Y-%m-%d %H:%M') if d else NOW.strftime('%Y-%m-%d %H:%M')


def _prework_cap_reason(wait, doing, root, today_iso, cap_wait, cap_daily):
    # 261216-308: 자동 선작업 발행 상한 — 대기 선작업 수와 오늘 생성 수
    cap_wait = int(cap_wait); cap_daily = int(cap_daily)
    _lane = root / '보조'
    wait_seon = (([x for x in _lane.glob('*.md')] if _lane.exists() else [])
                 + ([x for x in wait.glob('*.md') if '선작업' in x.name] if wait.exists() else []))
    if len(wait_seon) >= cap_wait:
        return f'대기 선작업 {len(wait_seon)}건 >= 상한 {cap_wait}'
    cands = []
    for d in (wait, root / '완료', root / '취소', root / '보류'):
        if d.exists():
            cands += [x for x in d.glob('*.md') if '선작업' in x.name]
    if doing.exists():
        cands += [x for x in doing.glob('*/*.md') if '선작업' in x.name]
    today_n = 0; seen = set()
    for x in cands:
        try:
            k = str(x)
            if k in seen:
                continue
            seen.add(k)
            if datetime.date.fromtimestamp(x.stat().st_mtime).isoformat() == today_iso:
                today_n += 1
        except OSError:
            pass
    if today_n >= cap_daily:
        return f'오늘 만든 선작업 {today_n}건 >= 상한 {cap_daily}'
    return ''


def txt(p):
    try:
        return p.read_text(encoding='utf-8', errors='ignore')
    except Exception:
        return ''


def field(t, k):
    m = re.search(rf'(?m)^{k}:\s*"?([^"\n]+)"?\s*$', t)
    return m.group(1).strip() if m else ''


def tid(name):
    m = re.search(r'(2612\d{2}-[A-Za-z0-9]+)', name)
    return m.group(1) if m else ''


def _age_hours(s):
    d = _ts(s)
    if not d:
        return None
    return (NOW - d).total_seconds() / 3600.0


# ---------- 3) 결과 붙이기: 확인 시각 + 하루 지난 결과에 낡음 표시 ----------
for f in list(DONE.glob('*.md')) + list(DONE.glob('*/*.md')):
    t = txt(f)
    parent = field(t, 'prework_for')
    if not parent or 'prework_attached: 1' in t:
        continue
    parents = [p for p in Q.rglob(f'*{parent}*.md') if p != f]
    if not parents:
        continue
    p = parents[0]
    pt = txt(p)
    lines = [x for x in t.splitlines() if any(k in x for k in ['증거', '확인한', '건수', '파일:', '결과:'])][:8]
    checked = _ts(field(t, 'completed_at')) or _ts(field(t, 'claimed_at')) or NOW
    ah = _age_hours(field(t, 'completed_at')) or 0.0
    block = '\n\n## 선작업 결과 (' + tid(f.name) + ')\n- 확인 시각: ' + _stamp(checked)
    if ah >= 24:
        block += ' · 낡음: 확인 뒤 %d시간 지남 — 다시 확인이 필요해요' % int(ah)
    block += '\n' + '\n'.join(lines or ['- 증거 파일과 완료 기록을 확인하세요.']) + '\n'
    if block.strip() not in pt:
        if pt.startswith('---') and '\n---' in pt[3:]:
            _i = pt.find('\n---', 3) + 4
            p.write_text(pt[:_i] + block + pt[_i:].lstrip('\n'), encoding='utf-8')
        else:
            p.write_text(block.lstrip('\n') + '\n' + pt, encoding='utf-8')
    f.write_text(t + '\nprework_attached: 1\n', encoding='utf-8')
    print('attached', tid(f.name), '->', parent)

# 3-b) 이미 붙은 결과 블록이 하루 넘었는데 낡음 표시가 없으면 붙인다
_stale_marked = 0
for _sub in ('대기', '보류'):
    for _p in list((Q / _sub).glob('*.md')):
        _t = txt(_p)
        if '## 선작업 결과 (' not in _t or '낡음' in _t:
            continue
        _new = _t
        for _m in re.finditer(r'## 선작업 결과 \([^)]+\)\n- 확인 시각: (\d{4}-\d\d-\d\d \d\d:\d\d)', _t):
            try:
                _d = datetime.datetime.strptime(_m.group(1), '%Y-%m-%d %H:%M').replace(tzinfo=KST)
            except ValueError:
                continue
            _ah = (NOW - _d).total_seconds() / 3600.0
            if _ah >= 24:
                _new = _new.replace(
                    _m.group(0),
                    _m.group(0) + ' · 낡음: 확인 뒤 %d시간 지남 — 다시 확인이 필요해요' % int(_ah), 1)
                _stale_marked += 1
        if _new != _t:
            _p.write_text(_new, encoding='utf-8')
print('stale-marked', _stale_marked)

# 261215-148: 대상 티켓이 이미 완료·취소인데 대기에 남은 선작업은 닫는다.
# ---------- 2) 닫힌 대상·살아 있는 대상 ----------
def _closed_ids():
    """완료/취소 폴더에 실제로 있는 대상 번호만. 진행중은 넣지 않는다."""
    ids = {}
    for _d in (DONE, Q / '취소'):
        if not _d.exists():
            continue
        for _p in list(_d.glob('*.md')) + list(_d.glob('*/*.md')):
            _i = tid(_p.name)
            if _i:
                ids[_i] = _d.name
    return ids


def _open_ids():
    """아직 살아 있는 대상 — 대기·진행중·보류. 여기 있으면 선작업을 닫지 않는다."""
    ids = set()
    for _d in (WAIT, LANE, Q / '보류', Q / '보류_중복정리'):
        if _d.exists():
            for _p in _d.glob('*.md'):
                _i = tid(_p.name)
                if _i:
                    ids.add(_i)
    if DOING.exists():
        for _p in DOING.rglob('*.md'):
            _i = tid(_p.name)
            if _i:
                ids.add(_i)
    return ids


_closed = _closed_ids()
_open = _open_ids()
for _f in list(WAIT.glob('*.md')) + list(LANE.glob('*.md')):
    _t = txt(_f)
    _pw = field(_t, 'prework_for')
    if not _pw or _pw not in _closed:
        continue
    # 대상이 대기·진행중·보류에 하나라도 살아 있으면 닫지 않는다.
    if _pw in _open:
        print('keep-live-prework', tid(_f.name), '->', _pw, '(대상이 아직 살아 있음)')
        continue
    _i = tid(_f.name)
    if not _i:
        continue
    _r = subprocess.run(['python3', str(pathlib.Path.home() / '.hermes/scripts/queue_board.py'),
                         'cancel', '--id', _i, '--who', 'prework_supply',
                         '--summary', f'대상 {_pw} 가 이미 완료·취소되어 선작업 자동 종료'],
                        capture_output=True, text=True, timeout=30)
    print('closed-stale-prework', _i, '->', _pw, (_r.stdout or '').strip()[-80:])

# ---------- 6) 성과: 개수가 아니라 '붙은 결과를 보고 본티켓이 실제로 시작했는가' ----------
def _prework_perf():
    # 빠르게: 대상 티켓 목록을 한 번만 만든다(완료 폴더가 500장이라 매번 훑으면 느림)
    live = {}
    for d, tag in ((WAIT, 'wait'), (Q / '보류', 'hold')):
        for p in d.glob('*.md'):
            if '선작업' not in p.name:
                live.setdefault(tid(p.name), tag)
    for p in DOING.glob('*/*.md'):
        if '선작업' not in p.name:
            live.setdefault(tid(p.name), 'doing')
    for p in DONE.glob('*/*.md'):
        if '선작업' not in p.name:
            live.setdefault(tid(p.name), 'done')
    rows = []
    done_sel = [f for f in DONE.glob('*/*.md') if '선작업' in f.name] + [f for f in DONE.glob('*.md') if '선작업' in f.name]
    for f in done_sel:
        t = txt(f)
        for_pw = field(t, 'prework_for')
        if not for_pw:
            continue
        attached = 'prework_attached: 1' in t
        started = live.get(for_pw) in ('doing', 'done')
        rows.append({'prework': tid(f.name), 'for': for_pw, 'attached': attached, 'started_after': started})
    n = len(rows)
    att = sum(1 for r in rows if r['attached'])
    st = sum(1 for r in rows if r['started_after'])
    out = {'at': _now_iso(), 'done_prework': n, 'attached': att, 'started_after': st,
           'rate_started': round(100.0 * st / n, 1) if n else 0.0, 'rows': rows[-40:]}
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        (STATE / 'prework_perf.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from kv_state import kv_set
            kv_set("prework:perf", out)
        except Exception:
            pass
    except Exception as exc:
        print('perf-write-err', str(exc)[:60])
    return out


try:
    _perf = _prework_perf()
    print('prework-perf: 완료 선작업 %d · 붙음 %d · 본티켓 시작 %d (%s%%)' % (
        _perf['done_prework'], _perf['attached'], _perf['started_after'], _perf['rate_started']))
except Exception as exc:
    print('perf-err', str(exc)[:80])

# 무료팀(엔비디아팀·오픈라우터팀) 선작업 자동 운용 — 본티켓 선점·완료 판단 금지
try:
    import subprocess as _sp
    _r = _sp.run(['python3', str(pathlib.Path.home() / '.hermes/scripts/free_team_prework.py')],
                 timeout=120, capture_output=True, text=True)
    print((_r.stdout or '').strip().splitlines()[0] if _r.stdout.strip() else 'free-team: no-output')
except Exception as _e:
    print('free-team-err', str(_e)[:80])

# ---------- 7) 부하 10 초과면 새 선작업 0건 ----------
LOAD_MAX = float(os.environ.get('QUEUE_PREWORK_LOAD_MAX', '10'))
try:
    import load_gate as _lg_pws
    load1 = float(_lg_pws.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
except Exception:
    load1 = 0.0
if load1 > LOAD_MAX:
    print('prework-load-skip: load %.2f > %.1f — 선작업 생성 0건' % (load1, LOAD_MAX))
    raise SystemExit

# ---------- 상한 (JIT_PREWORK_V1: 사전 선작업 발행 상한 축소 3/8 -> 1/3) ----------
_jit_pw = os.environ.get('JIT_PREWORK_V1', '1') != '0'
_cap_reason = _prework_cap_reason(WAIT, DOING, Q, datetime.date.today().isoformat(),
                                  os.environ.get('QUEUE_PREWORK_WAIT_CAP', '1' if _jit_pw else '3'),
                                  os.environ.get('QUEUE_PREWORK_DAILY_CAP', '3' if _jit_pw else '8'))
if _cap_reason:
    print('prework-cap-skip:', _cap_reason)
    raise SystemExit


def ready(w):
    try:
        s = json.loads((pathlib.Path.home() / '.hermes/worker_status' / f'{w}.json').read_text()).get('status')
    except Exception:
        s = ''
    return s not in ('human', 'resting', 'limit_waiting', 'near_limit', 'quiet', 'offline', 'blocked', 'error')


def _has_doing(w):
    return bool(list((DOING / w).glob('*.md')))


idle = [w for w in ['hermes', 'hermes_2'] if ready(w) and not _has_doing(w)]
daeta = ''
if not idle:
    # 4) 큐잉이 쉬면(둘 다 진행중 0건) 총괄팀 빈 사람을 임시 확인 대타로 지정
    if not _has_doing('queing') and not _has_doing('queing_2'):
        try:
            reg = json.loads(pathlib.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/team_registry.json').read_text(encoding='utf-8'))
            for w in reg.get('teams', {}).get('총괄팀', []):
                if w == 'pickle':   # 배정 제외 규칙(approval_flow)
                    continue
                if ready(w) and not _has_doing(w):
                    idle = [w]; daeta = w
                    break
        except Exception as exc:
            print('daeta-lookup-err', str(exc)[:60])
if not idle:
    print('prework-idle-none: 빈 헤르메스·대타 없음')
    raise SystemExit

# 2) 어느 폴더든 prework_for 가 있으면 그 대상은 이미 선작업이 있다 — 중복 차단 수를 센다
existing = set()
for _d in (WAIT, LANE, DONE, Q / '보류', Q / '취소'):
    for p in _d.glob('*.md'):
        v = field(txt(p), 'prework_for')
        if v:
            existing.add(v)
for p in DOING.glob('*/*.md'):
    v = field(txt(p), 'prework_for')
    if v:
        existing.add(v)

# 261215-135 수리: 번호는 ticket_number.alloc_id 한 곳에서만 받는다.
_sdir = str(pathlib.Path.home() / '.hermes/scripts')
if _sdir not in sys.path:
    sys.path.insert(0, _sdir)
from ticket_number import alloc_id

parents = []
dup_blocked = 0
for f in WAIT.glob('*.md'):
    t = txt(f); pid = tid(f.name)
    if not pid or field(t, 'prework') or field(t, 'wait_human') == 'yes':
        continue
    if 'status: 보류' in t:
        continue
    if pid in existing:
        dup_blocked += 1
        continue
    pr = 2
    try:
        pr = int(field(t, 'prio') or field(t, 'priority') or '2')
    except ValueError:
        pr = 2
    score = sum(k in f.name for k in ['확인', '목록', '조사', '검증', '제안', '불량', '현황', '대조'])
    parents.append((pr, -score, f.stat().st_mtime, f, t, pid))

# 1) 앞줄만: (prio, mtime) 순 상위 FRONT_N 건 밖은 선작업을 만들지 않는다
FRONT_N = int(os.environ.get('QUEUE_PREWORK_FRONT_N', '3'))
_by_queue = sorted(parents, key=lambda x: (x[0], x[2]))
front_ids = {x[5] for x in _by_queue[:FRONT_N]}
front_blocked = len(parents) - len(front_ids)
parents = [x for x in parents if x[5] in front_ids]

for pr, _, _, f, t, pid in sorted(parents, key=lambda x: (-(x[1]), x[2])):
    if not idle:
        break
    w = idle.pop(0); nid = alloc_id(Q)
    # 261218 1장 3단계: 별도 [선작업] 티켓을 만들지 않고 본티켓에 stage: "선작업" 칸만 채운다.
    if t and not re.search(r"^stage:", t, re.M) and t.startswith("---\n"):
        f.write_text(t.replace("---\n", '---\nstage: "선작업"\n', 1), encoding="utf-8")
    continue
    title = f'[선작업] {pid} 사실 확인과 증거 정리'
    daeta_line = f'prework_daeta: "{w}"\n' if daeta else ''
    daeta_note = ('\n> 임시 확인 대타: %s (큐잉이 쉬어서 잠깐 맡음).\n' % w) if daeta else ''
    body = f'''---
id: "{nid}"
owner: "{w}"
prio: 2
status: 대기
prework: 1
lane: 보조
prework_for: "{pid}"
{daeta_line}title: "{title}"
---
# {title}

원래 티켓 {pid}의 실행 전 확인만 합니다. 코드·화면 수정, 삭제, 완료 판단은 하지 마세요.
{daeta_note}
## 필요한 스킬 추천
- 스킬 라우터로 원래 티켓 제목에 맞는 공용 스킬을 골라 여기에 적으세요.
- 추천 스킬 자리: 공유/스킬/<스킬이름>/SKILL.md

## 조사지도 먼저 보기
- 공유/스킬/통합지도.md, 공유/스킬/흡수지도.md, 공유/스킬/헤르메스_분석/분류표.md를 먼저 보세요.
- 이미 조사된 내용이 있으면 다시 조사하지 말고 그 자리를 적으세요.
- 새 결과가 나오면 조사지도에 되돌릴 한 줄을 남기세요.
- 선작업 책임자는 큐잉1·큐잉2이고, 헤르메스는 보조로 큐잉에게 보고합니다.

## 확인할 것
- 원래 티켓 본문에서 고칠 파일 자리와 현재 건수를 실제로 확인하세요.
- 겹치는 파일이나 먼저 끝나야 할 일이 있으면 적으세요.
- 확인 안 된 것은 미확인으로 적으세요.

## 끝난 모양
- 확인한 자리, 건수, 증거 파일 경로가 모두 있어야 완료입니다.
- 결과는 원래 티켓 {pid}에 자동으로 붙습니다.
'''
    LANE.mkdir(parents=True, exist_ok=True)
    nf = LANE / f'auto_{nid}_선작업_{pid}_사실_확인과_증거_정리.md'
    nf.write_text(body, encoding='utf-8')
    r = subprocess.run(['python3', str(pathlib.Path.home() / '.hermes/scripts/queue_board.py'), 'claim',
                        '--id', nid, '--who', w, '--next', '첫 기록 남기기;사실과 건수 확인;증거 파일 남기기'],
                       capture_output=True, text=True, timeout=60)
    print('created', nid, 'for', pid, '->', w, (r.stdout or '').strip().splitlines()[-1:])

print('prework-gate: 앞줄 밖 차단 %d건 · 중복 차단 %d건 · 낡음 표시 %d건 · 대타 %s' % (
    front_blocked, dup_blocked, _stale_marked, daeta or '-'))
