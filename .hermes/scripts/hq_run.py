#!/usr/bin/env python3
"""hq_run — 타이머를 하나의 러너로 모으는 1단계(관찰 모드)

- 기본은 관찰 모드다. 무엇이 돌 예정인지 계산해 기록만 하고 아무것도 실행하지 않는다.
- 기존 systemd 타이머는 건드리지 않는다(disable·삭제 없음).
- 설정은 ~/.hermes/hq/jobs.json. `--dump-config` 로 지금 타이머에서 그대로 뽑아 만든다.

명령
  hq_run.py dump-config     지금 타이머 81개 → jobs.json
  hq_run.py plan [--hours 24]   앞으로의 실행 계획(겹침·동시성 포함)
  hq_run.py observe         한 틱(1분) 관찰: 지금 돌 차례인 것만 기록
  hq_run.py run             실제 실행(--apply 없으면 observe와 동일)
"""
import os, re, sys, json, glob, argparse, datetime, subprocess, time

HOME = os.path.expanduser('~')
UNIT_DIR = os.path.join(HOME, '.config/systemd/user')
HQ_DIR = os.path.join(HOME, '.hermes/hq')
CONFIG = os.path.join(HQ_DIR, 'jobs.json')
RUNS = os.path.join(HQ_DIR, 'runs.jsonl')
TZ = datetime.timezone(datetime.timedelta(hours=9))


def parse_units():
    jobs = []
    for f in sorted(glob.glob(os.path.join(UNIT_DIR, '*.timer'))):
        name = os.path.basename(f)[:-6]
        try:
            t = open(f, encoding='utf-8', errors='replace').read()
        except Exception:
            continue
        cal = re.findall(r'^OnCalendar=(.+)$', t, re.M)
        act = re.findall(r'^OnUnitActiveSec=(.+)$', t, re.M)
        boot = re.findall(r'^OnBootSec=(.+)$', t, re.M)
        j = {'name': name, 'enabled': True}
        if cal:
            j['kind'] = 'calendar'
            j['spec'] = [c.strip() for c in cal]
        elif act:
            j['kind'] = 'interval'
            j['spec'] = act[0].strip()
        elif boot:
            j['kind'] = 'once_after_boot'
            j['spec'] = boot[0].strip()
        else:
            continue
        if boot and 'kind' in j and j['kind'] != 'once_after_boot':
            j['on_boot'] = boot[0].strip()
        jobs.append(j)
    return jobs


def dump_config(a):
    os.makedirs(HQ_DIR, exist_ok=True)
    jobs = parse_units()
    cfg = {'version': 1,
           'mode': 'observe',
           'defaults': {'concurrency': 3, 'timeout': 300, 'retry': 1},
           'jobs': jobs}
    json.dump(cfg, open(CONFIG, 'w'), ensure_ascii=False, indent=1)
    kinds = {}
    for j in jobs:
        kinds[j['kind']] = kinds.get(j['kind'], 0) + 1
    print('jobs.json 생성: %d개  %s' % (len(jobs), kinds))
    return 0


def dur_to_min(s):
    m = re.match(r'^(\d+)\s*(s|sec|m|min|h)?$', str(s).strip())
    if not m:
        # 60 처럼 단위 없는 값은 초로 본다(systemd 관례)
        try:
            return max(1, int(float(s)) // 60)
        except Exception:
            return 0
    v, u = int(m.group(1)), (m.group(2) or 's')
    if u.startswith('h'):
        return v * 60
    if u.startswith('m'):
        return v
    return max(1, v // 60)


def load():
    if not os.path.exists(CONFIG):
        print('설정이 없습니다. 먼저 dump-config', file=sys.stderr)
        sys.exit(2)
    return json.load(open(CONFIG))


def due_in_window(cfg, start, minutes):
    """[start, start+minutes) 사이 실행 시각 목록 (job, datetime)."""
    out = []
    for j in cfg['jobs']:
        if j.get('kind') == 'interval':
            step = dur_to_min(j['spec'])
            if step <= 0:
                continue
            t = start.replace(second=0, microsecond=0)
            # 분 단위로 정렬된 위상(예: 5분이면 :00,:05)
            off = t.minute % step
            if off:
                t += datetime.timedelta(minutes=step - off)
            while t < start + datetime.timedelta(minutes=minutes):
                out.append((t, j['name']))
                t += datetime.timedelta(minutes=step)
        elif j.get('kind') == 'calendar':
            for spec in j['spec']:
                out.extend(_expand_calendar(spec, j['name'], start, minutes))
    return sorted(out)


def _expand_calendar(spec, name, start, minutes):
    """자주 쓰는 OnCalendar 형식만 지원: *-*-* HH:MM(:SS), *:0/N, hourly, daily, weekly,
    Mon,Thu,Sun *-*-* HH:MM, *-*-01 HH:MM"""
    res = []
    end = start + datetime.timedelta(minutes=minutes)
    s = spec.strip()
    m = re.match(r'^\*-\*-\*\s+(\d{1,2}):(\d{2})(?::(\d{2}))?', s)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        d = start.date()
        for day_add in (0, 1):
            cand = datetime.datetime.combine(d + datetime.timedelta(days=day_add),
                                             datetime.time(hh, mm), tzinfo=TZ)
            if start <= cand < end:
                res.append((cand, name))
        return res
    m = re.match(r'^\*:(\d+)/(\d+)$', s)
    if m:
        base, step = int(m.group(1)), int(m.group(2))
        t = start.replace(second=0, microsecond=0)
        off = (t.minute - base) % step
        if off:
            t += datetime.timedelta(minutes=step - off)
        while t < end:
            res.append((t, name))
            t += datetime.timedelta(minutes=step)
        return res
    if s == 'hourly':
        t = (start.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1))
        while t < end:
            res.append((t, name))
            t += datetime.timedelta(hours=1)
        return res
    if s == 'daily':
        cand = (start + datetime.timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        if cand < end:
            res.append((cand, name))
        return res
    if s in ('weekly',):
        cand = (start + datetime.timedelta(days=7 - start.weekday())).replace(hour=0, minute=0)
        if cand < end:
            res.append((cand, name))
        return res
    m = re.match(r'^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)(,(Mon|Tue|Wed|Thu|Fri|Sat|Sun))*\s+\*-\*-\*\s+(\d{1,2}):(\d{2})', s)
    if m:
        days = {'Mon': 0, 'Tue': 1, 'Wed': 2, 'Thu': 3, 'Fri': 4, 'Sat': 5, 'Sun': 6}
        want = {days[x] for x in re.findall(r'Mon|Tue|Wed|Thu|Fri|Sat|Sun', s.split()[0])}
        hh, mm = int(m.group(4)), int(m.group(5))
        for day_add in range(0, 9):
            dt = start.date() + datetime.timedelta(days=day_add)
            if dt.weekday() in want:
                cand = datetime.datetime.combine(dt, datetime.time(hh, mm), tzinfo=TZ)
                if start <= cand < end:
                    res.append((cand, name))
        return res
    m = re.match(r'^\*-\*-01\s+(\d{1,2}):(\d{2})', s)
    if m:
        for day_add in range(0, 35):
            dt = start.date() + datetime.timedelta(days=day_add)
            if dt.day == 1:
                cand = datetime.datetime.combine(dt, datetime.time(int(m.group(1)), int(m.group(2))), tzinfo=TZ)
                if start <= cand < end:
                    res.append((cand, name))
        return res
    return res


def plan(a):
    cfg = load()
    start = datetime.datetime.now(TZ)
    fs = due_in_window(cfg, start, a.hours * 60)
    print('앞으로 %d시간 실행 예정: %d건' % (a.hours, len(fs)))
    per_min = {}
    for t, n in fs:
        per_min[t.replace(second=0)] = per_min.get(t.replace(second=0), 0) + 1
    if per_min:
        top = sorted(per_min.items(), key=lambda x: -x[1])[:5]
        print('가장 몰리는 시각:')
        for t, c in top:
            print('  %s  %d건' % (t.strftime('%m-%d %H:%M'), c))
    by_job = {}
    for t, n in fs:
        by_job[n] = by_job.get(n, 0) + 1
    heavy = sorted(by_job.items(), key=lambda x: -x[1])[:8]
    print('자주 도는 잡:', ', '.join('%s %d회' % (n, c) for n, c in heavy))
    cap = cfg.get('defaults', {}).get('concurrency', 3)
    print('러너 동시성 %d — 한 분에 %d건을 넘으면 큐에서 기다린다' % (cap, cap))
    return 0


def live_due(window_back=90, window_fwd=75):
    """systemd가 계산한 '다음 실행 시각'을 그대로 읽는다.

    예전에는 jobs.json(설정을 뜬 시점의 타이머 파일)로 스스로 계산했다.
    새로 생긴 타이머는 목록에 없었고, 간격형(OnUnitActiveSec)은 계산이 밀렸다.
    2026-12-13 실측: 실제 발화한 타이머 중 러너가 본 것은 4할 정도였다.
    """
    try:
        out = subprocess.run(['systemctl', '--user', 'list-timers', '--all',
                              '--no-pager', '--output=json'],
                             capture_output=True, text=True, timeout=20).stdout
        data = json.loads(out)
    except Exception:
        return []
    now_us = time.time() * 1e6
    due = []
    for u in data:
        unit = (u.get('unit') or '').replace('.timer', '')
        nxt = u.get('next') or 0
        last = u.get('last') or 0
        if nxt and now_us - window_back * 1e6 <= nxt <= now_us + window_fwd * 1e6:
            due.append(unit)
        elif last and now_us - window_back * 1e6 <= last <= now_us:
            due.append(unit)
    return sorted(set(due))


def tick(a):
    live = live_due()
    if live:
        now = datetime.datetime.now(TZ).replace(second=0, microsecond=0)
        mode = 'run' if a.apply else 'observe'
        rec = {'ts': now.isoformat(), 'mode': mode, 'due': live, 'source': 'systemd'}
        os.makedirs(HQ_DIR, exist_ok=True)
        with open(RUNS, 'a') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        print('%s  %s  돌 차례 %d건 (systemd 기준): %s' % (
            now.strftime('%H:%M'), mode, len(live), ', '.join(live[:6])))
        return 0

    cfg = load()
    now = datetime.datetime.now(TZ).replace(second=0, microsecond=0)
    due = [n for t, n in due_in_window(cfg, now, 1)]
    os.makedirs(HQ_DIR, exist_ok=True)
    mode = 'run' if a.apply else 'observe'
    rec = {'ts': now.isoformat(), 'mode': mode, 'due': due}
    with open(RUNS, 'a') as f:
        f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    print('%s  %s  돌 차례 %d건%s' % (now.strftime('%H:%M'), mode, len(due),
                                  ': ' + ', '.join(due[:6]) if due else ''))
    if due and not a.apply:
        print('(관찰 모드 — 실행하지 않았습니다)')
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hours', type=int, default=24)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('cmd', choices=['dump-config', 'plan', 'observe', 'run'])
    a = ap.parse_args()
    return {'dump-config': dump_config, 'plan': plan,
            'observe': tick, 'run': tick}[a.cmd](a) or 0


if __name__ == '__main__':
    sys.exit(main())
