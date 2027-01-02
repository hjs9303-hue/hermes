#!/usr/bin/env python3
"""timer_survival — 조용히 죽은 타이머·서비스를 잡아낸다 (261214-30, 키링2).

왜 만들었나
  2026-12-14 06:52 에 타이머 10개가 한꺼번에 멈췄는데 아무도 몰랐다.
  기존 timer_guard 는 '켜져 있나(disabled/masked)' 만 본다. 그래서
  **켜져 있는데 결과가 안 나오는** 경우(=조용한 죽음)는 못 잡는다.
  예외(에러)만 보는 감시는 '매번 똑같이 실패'도 못 잡는다.

무엇을 보나
  1) 마지막 실행이 기대 주기의 2배를 넘겼는가  (멈춤)
  2) 한 번도 안 돌았는데 켜진 지 기대 주기의 2배가 넘었는가  (죽은 채로 설치됨)
  3) 켜짐/꺼짐 상태가 지난 회차와 달라졌는가  (즉시 알림)
  4) 핵심 결과 파일의 갱신 시각이 오래됐는가  (일은 도는데 저장이 안 됨)
  5) events.jsonl 이 무한히 커지는가 → 30일 지난 줄은 gzip 으로 압축 보관(삭제 아님)

새 타이머는 만들지 않는다. hq-checks 5분 묶음(hq_check_all.py)에 붙는다.

쓰는 법
  python3 timer_survival.py            검사 + 상태가 바뀐 것만 알림
  python3 timer_survival.py --dry-run  판정만 (알림·파일 쓰기 없음)
  python3 timer_survival.py --json     기계용 (마지막 줄이 JSON)
"""
import json
import os
import re
import subprocess
import sys
import time
import gzip
import datetime

HOME = os.path.expanduser('~')
STATE = os.path.join(HOME, '.hermes', 'timer_survival.state.json')
LOG = os.path.join(HOME, '.hermes', 'timer_survival.log')
# 261227-156: 직접 게시는 queue_board_notify.post_event 정본으로 교체 (실패 시 Redis 폴백)

GRACE_S = 300          # 주기 2배에 더 주는 여유(초)
EVENTS_FILE = '/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl'
EVENTS_KEEP_DAYS = 30

# 일은 도는데 저장이 안 되는 경우를 잡는다. (경로, 기대 주기 초, 설명)
FRESH = [
    # 2026-12-23 키링 공장점검 #92: hq-checks 는 timer-hub-core009(watch, 2분)로 합쳐져 900초 throttle → 실효 주기 16분.
    # 기준 900초 그대로면 매번 '15분 전 낡음' 오탐(12-21 21:26 bottle-15m 이후 49회). 2배 여유 1800초.
    # 2027-01-02 키링1: hq-checks 는 timer_hub_core038 1h 버킷(매시 :02 실행) → 주기 3600초. 1800 기준이면 매시 후반 오탐(07:26·09:27·10:27·14:02). 80분으로 확대.
    (os.path.join(HOME, '.hermes', 'hq', 'last_check.json'), 4800, 'hq 5분 점검 결과'),
    (os.path.join(HOME, '.hermes', 'hq', 'screen_health.json'), 900, '화면 건강 결과'),
    (os.path.join(HOME, '.hermes', 'hq', 'watch_state.json'), 900, '서버 점검 상태'),
]

# 판정에서 빼는 타이머 (일부러 안 도는 것 / 실패할 때만 도는 것)
SKIP = re.compile(r'failure-notify@|hermes-orphan-cleanup|^hermes-worker\.timer$')  # 2026-12-19 지우님 결정으로 의도적 격리


def sh(args, t=30):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=t)
        return p.stdout or ''
    except Exception:
        return ''


def now_us():
    return int(time.time() * 1000000)


def list_timers():
    out = sh(['systemctl', '--user', 'list-timers', '--all', '--output=json', '--no-pager'])
    try:
        return json.loads(out)
    except Exception:
        return []


def show_map(units):
    """한 번의 systemctl show 로 상태·주기 근거를 모은다.

    주의: TimersMonotonic/TimersCalendar 는 같은 유닛에서 **여러 줄로** 나온다
    (예: OnUnitActiveUSec 줄 + OnBootUSec 줄). 덮어쓰면 진짜 주기가 사라지므로
    값은 ' ; ' 로 이어 붙인다.
    """
    if not units:
        return {}
    out = sh(['systemctl', '--user', 'show', '-p', 'Id', '-p', 'UnitFileState',
              '-p', 'ActiveState', '-p', 'ActiveEnterTimestamp', '-p', 'TimersCalendar',
              '-p', 'TimersMonotonic'] + units, t=60)
    d, cur = {}, {}
    for line in out.splitlines():
        line = line.strip()
        if not line:
            if cur.get('Id'):
                d[cur['Id']] = cur
            cur = {}
            continue
        if '=' not in line:
            continue
        k, v = line.split('=', 1)
        if k in ('TimersMonotonic', 'TimersCalendar') and k in cur:
            cur[k] = cur[k] + ' ; ' + v
        else:
            cur[k] = v
    if cur.get('Id'):
        d[cur['Id']] = cur
    return d


_DUR = re.compile(r'(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?|min|minutes?|h|hours?|d|days?|us|µs)')


def parse_duration(text):
    """'3min' · '2h' · '1d 4h' → 초."""
    total, found = 0.0, False
    for num, unit in _DUR.findall(text or ''):
        found = True
        n = float(num)
        u = unit.lower()
        if u in ('us', 'µs'):
            total += n / 1e6
        elif u == 'ms':
            total += n / 1000
        elif u.startswith('s'):
            total += n
        elif u.startswith('min'):
            total += n * 60
        elif u.startswith('h'):
            total += n * 3600
        elif u.startswith('d'):
            total += n * 86400
    return total if found else None


def period_from_spec(spec):
    """OnCalendar 식에서 한 주기를 잰다(systemd-analyze, 6ms)."""
    if not spec or spec.strip() in ('', 'n/a'):
        return None
    # 반복을 넉넉히 봐서 가장 긴 간격을 주기로 쓴다. Mon,Thu,Sun 처럼
    # 간격이 들쭉날쭉하면 처음 두 번(일->월 1일)만 보고 1일 주기로
    # 잘못 잡아 목->일 대기 구간마다 거짓 멈춤 경고가 나갔다(261219-1162).
    out = sh(['systemd-analyze', 'calendar', '--iterations=9', spec.strip()], t=15)
    # 출력 형태: "Next elapse: Mon 2026-12-14 17:35:00 KST" / "Iteration #2: Wed ..."
    stamps = []
    for line in out.splitlines():
        m = re.match(r'^\s*(?:Next elapse|Iteration\s*#?\s*\d+):\s+(.+?)\s*$', line)
        if m:
            stamps.append(m.group(1))
    if len(stamps) < 2:
        return None
    import time as _t

    def to_ts(s):
        s = re.sub(r'\s+[A-Z]{2,4}$', '', s.strip())
        for fmt in ('%a %Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M:%S'):
            try:
                return _t.mktime(datetime.datetime.strptime(s, fmt).timetuple())
            except Exception:
                continue
        return None

    ts_list = [x for x in (to_ts(s) for s in stamps) if x is not None]
    gaps = [b - a for a, b in zip(ts_list, ts_list[1:]) if b > a]
    if not gaps:
        return None
    return max(gaps)


def period_for(unit, row, info):
    """기대 주기(초)를 구한다. 못 구하면 None.

    주의: '다음 - 지난' 을 먼저 쓰면 안 된다. 타이머가 밀렸을 때 systemd 는
    '다음'을 지금부터 다시 계산하므로 그 차이가 커져서 **멈춤을 가린다**.
    그래서 일정식(달력·단조)을 먼저 보고, 그것도 없을 때만 차이로 짐작한다.
    """
    # 1) OnCalendar 식 — 가장 정확
    cal = info.get('TimersCalendar') or ''
    m = re.search(r'OnCalendar=([^;]+)', cal)
    if m:
        p = period_from_spec(m.group(1))
        if p:
            return p
    # 2) 단조 타이머. 반복 주기(OnUnitActiveUSec 등)를 OnBootUSec(부팅 후 첫 지연)보다
    #    먼저 본다. 부팅 지연만 읽으면 '2분마다'가 '2분 주기'로 잘못 잡힌다.
    mon = info.get('TimersMonotonic') or ''
    for key in ('OnUnitActiveUSec', 'OnUnitInactiveUSec', 'OnActiveUSec'):
        m = re.search(key + r'=([^;\s]+)', mon)
        if m:
            p = parse_duration(m.group(1))
            if p and p > 0:
                return p
    for key in ('OnBootUSec', 'OnStartupUSec'):
        m = re.search(key + r'=([^;\s]+)', mon)
        if m:
            p = parse_duration(m.group(1))
            if p and p > 0:
                return p
    # 3) 마지막 수단: 다음 - 지난 (규칙적으로 도는 타이머에서만 맞는다)
    if row.get('last') and row.get('next') and row['next'] > row['last']:
        return (row['next'] - row['last']) / 1e6
    return None


def active_since(info):
    """켜진 시각(초). 못 읽으면 None."""
    s = (info.get('ActiveEnterTimestamp') or '').strip()
    if not s or s in ('n/a', ''):
        return None
    for fmt in ('%a %Y-%m-%d %H:%M:%S %Z', '%a %Y-%m-%d %H:%M:%S'):
        try:
            return time.mktime(datetime.datetime.strptime(s, fmt).timetuple())
        except Exception:
            continue
    return None


def _parse_systemctl_ts(s):
    """systemctl show 의 'Tue 2026-12-22 06:01:11 KST' 꼴 시각을 초로."""
    s = (s or '').strip()
    if not s or s in ('n/a', ''):
        return None
    # 요일 접두가 붙은 경우 떼고 파싱한다.
    s2 = re.sub(r'^[A-Za-z]{3}\s+', '', s)
    for fmt in ('%Y-%m-%d %H:%M:%S %Z', '%Y-%m-%d %H:%M:%S'):
        try:
            import datetime as _dt
            return _dt.datetime.strptime(s2, fmt).timestamp()
        except Exception:
            continue
    return None


def service_show_last_run(unit):
    """systemctl show 로 짝 서비스의 마지막 실행 시각(초).

    왜 필요한가(261213-1062): 저널만 보면 사용자 저널이 회전·중단된 구간에서
    실제로 돈 실행이 통째로 빠진다. 2026-12-22 06:01 실행은 저널에 없고
    systemctl show 의 ExecMainStartTimestamp 에만 남아 있었다.
    """
    if not unit:
        return None
    out = sh(['systemctl', '--user', 'show', unit, '--no-pager',
              '-p', 'ExecMainStartTimestamp', '-p', 'ActiveEnterTimestamp',
              '-p', 'InactiveExitTimestamp'], t=10)
    best = None
    for line in out.splitlines():
        if '=' not in line:
            continue
        k, v = line.split('=', 1)
        ts = _parse_systemctl_ts(v)
        if ts is not None and (best is None or ts > best):
            best = ts
    return best


def service_last_run(unit):
    """짝 서비스가 마지막으로 돈 시각(초). 저널 + systemctl show 중 더 최근.

    왜 둘 다 보나: 끝난 유닛에서는 systemctl show 의 시각이 비어 오는 경우가 있고,
    반대로 사용자 저널이 끊긴 구간에서는 저널에 실행 기록이 없다(2026-12-22 확인).
    한쪽만 믿으면 실제로 돈 서비스를 '멈춤'으로 잘못 읽는다(261221-1642, 261213-1062).
    """
    if not unit:
        return None
    best = None
    # 1) 저널 — 실행 기록이 가장 촘촘하다. 느리므로 짧게 끊는다.
    out = sh(['journalctl', '--user', '-u', unit, '-o', 'json', '--no-pager',
              '--grep=^Start', '-n', '5'], t=20)
    for line in out.splitlines():
        try:
            d = json.loads(line)
            ts = int(d.get('__REALTIME_TIMESTAMP')) / 1e6
        except Exception:
            continue
        if best is None or ts > best:
            best = ts
    # 2) systemctl show — 저널이 비어도 마지막 실행 시각을 들고 있다.
    ts2 = service_show_last_run(unit)
    if ts2 is not None and (best is None or ts2 > best):
        best = ts2
    return best


def judge_run_age(now, period, last_ts, svc_ts):
    """마지막 실행 경과로 판정한다.

    돌려주는 값: 'ok'(정상) · 'last_only'(타이머 LAST만 낙음, 서비스는 돌았음)
             · 'stop'(진짜 멈춤). 경과초도 함께 돌려준다.
    """
    limit = 2 * period + GRACE_S
    if last_ts is None:
        return 'ok', 0
    age = now - last_ts
    if age <= limit:
        return 'ok', age
    if svc_ts is not None and (now - svc_ts) <= limit:
        return 'last_only', age
    return 'stop', age


def notify(text):
    body = {'source': 'timer_survival', 'status': 'warn', 'to': 'any',
            'task': '[생존감시] 타이머·서비스 이상', 'summary': text}
    try:
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in sys.path:
            sys.path.insert(0, _d)
        from queue_board_notify import post_event  # 261227-156 정본 (Redis 폴백)
        return post_event(body, quiet=True) is not None
    except Exception:
        return False


def log(line):
    try:
        with open(LOG, 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'), line))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def archive_events(dry):
    """30일 지난 줄은 gzip 으로 옮긴다(삭제 아님)."""
    if not os.path.exists(EVENTS_FILE):
        return {'ok': True, 'skipped': '파일 없음'}
    cutoff = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))) \
        - datetime.timedelta(days=EVENTS_KEEP_DAYS)
    keep, old = [], []
    try:
        with open(EVENTS_FILE, encoding='utf-8', errors='replace') as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    ts = json.loads(line).get('ts') or ''
                    d = datetime.datetime.fromisoformat(ts)
                    (old if d < cutoff else keep).append(line)
                except Exception:
                    keep.append(line)          # 못 읽는 줄은 건드리지 않는다
    except Exception as e:
        return {'ok': False, 'error': str(e)[:80]}
    if not old:
        return {'ok': True, 'archived': 0, 'kept': len(keep)}
    if dry:
        return {'ok': True, 'archived': len(old), 'kept': len(keep), 'dry': True}
    name = os.path.join(os.path.dirname(EVENTS_FILE),
                        'events_archive_%s.jsonl.gz' % datetime.datetime.now().strftime('%Y-%m'))
    try:
        with gzip.open(name, 'at', encoding='utf-8') as g:
            g.writelines(old)
        tmp = EVENTS_FILE + '.tmp_survival'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.writelines(keep)
        os.replace(tmp, EVENTS_FILE)
    except Exception as e:
        return {'ok': False, 'error': str(e)[:80], 'archived': 0}
    return {'ok': True, 'archived': len(old), 'kept': len(keep), 'file': os.path.basename(name)}


def main():
    dry = '--dry-run' in sys.argv
    want_json = '--json' in sys.argv
    now = time.time()
    rows = [r for r in list_timers() if not SKIP.search(r.get('unit', ''))]
    infos = show_map([r['unit'] for r in rows])

    problems, notes, cur = [], [], {}
    last_only = []
    for r in rows:
        unit = r['unit']
        info = infos.get(unit, {})
        state = (info.get('UnitFileState') or '?').strip()
        active = (info.get('ActiveState') or '?').strip()
        cur[unit] = {'enabled': state, 'active': active}
        # (3) 상태가 꺼짐/비활성으로 바뀌었나 — 즉시
        if state == 'masked':
            notes.append('%s masked(일부러 끔)' % unit)
            continue
        if state == 'disabled' and active != 'active':
            notes.append('%s disabled(일부러 끔)' % unit)
            continue
        if active not in ('active', 'waiting'):
            problems.append('%s 꺼짐 (%s/%s)' % (unit, state, active))
            continue
        period = period_for(unit, r, info)
        if not period or period <= 0:
            notes.append('%s 주기 못 잼' % unit)
            continue
        last = r.get('last')
        svc_ts = None
        if last:
            verdict, age = judge_run_age(now, period, last / 1e6, None)
            if verdict == 'stop':
                # 타이머 LAST 만 보면, 타이머를 다시 시작한 뒤 옛 LAST 가 남아
                # 실제로는 주기 안에 돈 서비스를 '멈춤'으로 잘못 읽는다(261221-1642).
                svc_ts = service_last_run(r.get('activates'))
                verdict, age = judge_run_age(now, period, last / 1e6, svc_ts)
            if verdict == 'stop':
                problems.append('%s 멈춤 — 마지막 %s (주기 %s)'
                                % (unit, _ago(age), _dur(period)))
            elif verdict == 'last_only':
                last_only.append('%s 타이머 LAST만 낡음(%s) — 서비스는 %s에 정상 실행'
                                 % (unit, _ago(age), _ago(now - svc_ts)))
        else:
            # 한 번도 안 돈 경우는 기존 판단 그대로(켜진 지 기대 주기의 2배).
            since = active_since(info)
            if since and (now - since) > 2 * period + GRACE_S:
                problems.append('%s 한 번도 안 돎 — 켜진 지 %s (주기 %s)'
                                % (unit, _ago(now - since), _dur(period)))

    # (4) 결과 파일 신선도
    for path, limit, label in FRESH:
        try:
            age = now - os.path.getmtime(path)
        except OSError:
            problems.append('%s 없음 — %s' % (label, path))
            continue
        if age > limit:
            problems.append('%s %s 낡음 — %s (기준 %s)'
                            % (label, _ago(age), os.path.basename(path), _dur(limit)))

    # (5) 이벤트 로그 무한 증가
    arch = archive_events(dry)

    # (6) Z68 주기 작업 중복 실행(겹침) 감시 (롤백: SCHED_OVERLAP_GUARD=0)
    try:
        _z68_runs = json.load(open(STATE, encoding='utf-8')).get('recent_runs', [])
    except Exception:
        _z68_runs = []
    z68_res = check_z68_sched_overlap(_z68_runs if isinstance(_z68_runs, list) else [])
    if z68_res.get('status') == 'ALERT':
        for _zf in (z68_res.get('findings') or [])[:5]:
            problems.append('%s 주기 겹침(%.1fs) — %s/%s' % (
                _zf.get('job'), float(_zf.get('overlap_seconds') or 0),
                _zf.get('prev_run_id'), _zf.get('run_id')))

    # 상태 변화만 알린다
    try:
        prev = json.load(open(STATE, encoding='utf-8')).get('units', {})
    except Exception:
        prev = {}
    changes = []
    for unit, s in cur.items():
        p = prev.get(unit)
        if not p:
            continue
        if p.get('active') == 'active' and s.get('active') != 'active':
            changes.append('🔴 %s 꺼짐(%s)' % (unit, s.get('active')))
        elif p.get('active') != 'active' and s.get('active') == 'active':
            changes.append('🟢 %s 다시 켜짐' % unit)
        if p.get('enabled') != s.get('enabled') and s.get('enabled') in ('disabled', 'masked'):
            changes.append('🔴 %s %s' % (unit, s.get('enabled')))

    alerted = 0
    # 같은 이상을 5분마다 되풀이해 알리지 않는다: 바뀌었거나 6시간 지났을 때만.
    try:
        pstate = json.load(open(STATE, encoding='utf-8'))
    except Exception:
        pstate = {}
    # 261217-47: problems 문구에는 '마지막 6.7시간 전' 같은 경과시간이 들어가 검사마다
    # 서명이 달라진다. 표시 문구는 그대로 두고 서명만 정규화한다(괄호 안 시간·'… 전' 제거).
    import re as _re
    def _sig_norm(s):
        s = _re.sub(r'\s*[-—–]\s*마지막\s+[^()]*?전', '', s)
        s = _re.sub(r'켜진 지\s+[^()]*?전', '켜진 지 오래', s)
        s = _re.sub(r'(낡음\s*—\s*)[^()]*?(\(기준)', r'\1오래됨 \2', s)
        return s.strip()
    sig = '|'.join(sorted(_sig_norm(x) for x in problems))
    last_sig = pstate.get('alert_sig') or ''
    last_at = pstate.get('alert_at') or 0
    due = (sig != last_sig) or (time.time() - last_at > 6 * 3600)
    if (problems or changes) and due and not dry:
        msg = '\n'.join((changes + problems)[:12])
        if notify(msg):
            alerted = 1
            log('알림: ' + msg.replace('\n', ' | '))
            last_sig, last_at = sig, time.time()

    # 261217-47: '이상→정상' 전환도 한 번만 알리고 서명을 비운다.
    # 서명을 비우지 않으면 같은 이상이 다시 생겨도 sig 가 같아 영영 조용해진다.
    if (not problems) and (not changes) and last_sig and not dry:
        if notify('✅ 이상 해소 — 이전 경고: ' + last_sig.replace('|', ' / ')):
            alerted = 1
            log('알림: 이상 해소')
        last_sig, last_at = '', 0

    if not dry:
        try:
            json.dump({'ts': datetime.datetime.now().isoformat(timespec='seconds'),
                       'units': cur, 'problems': problems,
                       'alert_sig': last_sig, 'alert_at': last_at},
                      open(STATE, 'w', encoding='utf-8'), ensure_ascii=False)
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        log('검사 %d개 · 이상 %d · 변화 %d' % (len(cur), len(problems), len(changes)))

    result = {'ok': len(problems) == 0, 'timers': len(rows), '이상': len(problems),
              '타이머LAST만낙음': len(last_only),
              '목록': problems[:12], '변화': len(changes), '알림': alerted,
              '이벤트압축': arch, '주기못잼': len(notes),
              'z68_sched_overlap': {'status': z68_res.get('status'), 'findings': z68_res.get('finding_count', 0)}}
    if want_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print('타이머 %d개 · 이상 %d · 변화 %d · 알림 %d'
              % (len(rows), len(problems), len(changes), alerted))
        for p in problems[:12]:
            print('  ! ' + p)
        for c in changes[:6]:
            print('  ' + c)
        print(json.dumps(result, ensure_ascii=False))
    return 0


def _dur(s):
    if s >= 86400:
        return '%.1f일' % (s / 86400)
    if s >= 3600:
        return '%.1f시간' % (s / 3600)
    return '%d분' % max(1, s // 60)


def _ago(s):
    return _dur(s) + ' 전'


# 261226-ZG-B2-SELECT4: Z68 Scheduler Overlap Monitor (롤백: SCHED_OVERLAP_GUARD=0)
def _parse_iso_z68(ts):
    s = str(ts).strip()
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    d = datetime.datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    return d


def check_z68_sched_overlap(runs=None):
    """Detect overlapping executions of the same scheduled job (Z68)."""
    if (
        os.environ.get('ZERO_GUARDS_TOP10_B2_V1', '1').strip() == '0'
        or os.environ.get('SCHED_OVERLAP_GUARD', '1').strip() == '0'
    ):
        return {
            'id': 'Z68',
            'status': 'SKIPPED_ROLLBACK',
            'finding_count': 0,
            'excluded_count': 0,
            'findings': [],
            'excluded': [],
            'details': {'reason': 'SCHED_OVERLAP_GUARD=0'},
        }
    items = runs or []
    by_job = {}
    for r in items:
        job = str(r.get('job', 'unknown'))
        by_job.setdefault(job, []).append(r)
    findings, excluded = [], []
    for job, records in by_job.items():
        records_sorted = sorted(records, key=lambda x: _parse_iso_z68(x['start']))
        prev_end = None
        prev_run_id = None
        for idx, rec in enumerate(records_sorted):
            start_t = _parse_iso_z68(rec['start'])
            end_t = _parse_iso_z68(rec['end'])
            run_id = str(rec.get('run_id', f'{job}#{idx}'))
            if prev_end is not None and start_t < prev_end:
                overlap_sec = round((min(end_t, prev_end) - start_t).total_seconds(), 2)
                if rec.get('allow_overlap'):
                    excluded.append({'job': job, 'run_id': run_id, 'overlap_seconds': overlap_sec, 'reason': 'allow_overlap_meta'})
                else:
                    findings.append({'job': job, 'prev_run_id': prev_run_id, 'run_id': run_id, 'overlap_seconds': overlap_sec, 'reason': 'execution_overlap'})
            if prev_end is None or end_t > prev_end:
                prev_end = end_t
                prev_run_id = run_id
    return {
        'id': 'Z68',
        'status': 'ALERT' if findings else 'OK',
        'finding_count': len(findings),
        'excluded_count': len(excluded),
        'findings': findings,
        'excluded': excluded,
        'details': {'jobs_checked': len(by_job), 'runs_checked': len(items)},
    }


USAGE = "사용법: timer_survival.py [--dry-run] [--json] [--selftest]  (무인자=타이머 검사·변화 알림)"

if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    _args = sys.argv[1:]
    if _args in (['-h'], ['--help']):
        print(USAGE); sys.exit(0)
    if _args and not set(_args) <= {'--dry-run', '--json', '--selftest'}:
        print(USAGE, file=sys.stderr); sys.exit(2)
    if '--selftest' in sys.argv:
        # 판정 규칙을 스스로 확인한다(단위시험). 고친 뒤 여기로 바로 검사할 수 있게 둔다.
        import subprocess
        sys.exit(subprocess.call([sys.executable,
                                  os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                               'verify_timer_survival.py')]))
    sys.exit(main() or 0)
