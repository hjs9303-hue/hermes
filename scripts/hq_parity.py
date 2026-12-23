#!/usr/bin/env python3
"""hq_parity — 관찰 모드 러너가 '타이머가 실제로 돈 시각'을 제대로 따라가는지 대조한다.

2단계(타이머 82개 → 러너 하나)로 넘어가기 전에 필요한 검사:
러너가 기록한 '돌 차례'가 실제 systemd 타이머 발화와 같은가?
- 맞으면: 러너 하나로 옮겨도 빠지는 일이 없다.
- 틀리면: 아직 옮기면 안 된다.

사용
  hq_parity.py [--hours 3]
"""
import os, sys, json, subprocess, time, re
from datetime import datetime, timedelta

RUNS = os.path.expanduser('~/.hermes/hq/runs.jsonl')


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=25).stdout
    except Exception:
        return ''


def last_triggers():
    """유닛별 마지막 발화 시각(UTC epoch). 실패는 None."""
    out = {}
    units = sh("systemctl --user list-timers --all --no-pager --output=json 2>/dev/null")
    try:
        for u in json.loads(units):
            name = (u.get('unit') or '').replace('.timer', '')
            us = u.get('last') or 0
            out[name] = (us / 1e6) if us else None
    except Exception:
        # 폴백: 텍스트 파싱
        for line in sh("systemctl --user list-timers --all --no-pager").splitlines():
            m = re.search(r'(\S+\.timer)\s', line)
            if m:
                out.setdefault(m.group(1).replace('.timer', ''), None)
    return out


def runner_records(hours):
    recs = {}
    if not os.path.exists(RUNS):
        return recs
    cut = time.time() - hours * 3600
    for line in open(RUNS, encoding='utf-8', errors='replace'):
        try:
            d = json.loads(line)
        except Exception:
            continue
        ts = d.get('at') or d.get('ts') or ''
        try:
            t = datetime.fromisoformat(ts.replace('Z', '+00:00')).timestamp()
        except Exception:
            continue
        if t < cut:
            continue
        for job in d.get('due', []) or []:
            recs.setdefault(job, []).append(t)
    return recs


USAGE = '사용법: hq_parity.py [--hours 시간]  (무인자=최근 3시간 대조)'


def main():
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    hours = 3
    if args:
        if len(args) != 2 or args[0] != '--hours':
            print(USAGE, file=sys.stderr)
            return 2
        try:
            hours = int(args[1])
        except ValueError:
            print(USAGE, file=sys.stderr)
            return 2
        if hours <= 0:
            print(USAGE, file=sys.stderr)
            return 2
    trig = last_triggers()
    recs = runner_records(hours)
    cut = time.time() - hours * 3600

    recent = {k: v for k, v in trig.items() if v and v >= cut}
    print('최근 %d시간 안에 실제로 돈 타이머: %d개' % (hours, len(recent)))
    print('러너가 기록한 잡: %d종\n' % len(recs))

    hit, miss, near = [], [], []
    for unit, t in sorted(recent.items(), key=lambda x: -x[1]):
        times = recs.get(unit, [])
        if not times:
            miss.append(unit)
            continue
        best = min(abs(x - t) for x in times)
        (hit if best <= 120 else near).append((unit, best))

    for unit, best in near:
        print('  ±차이 %4.0f초  %s' % (best, unit))
    rate = len(hit) * 100.0 / len(recent) if recent else 0
    print('\n== 결과')
    print('  러너가 같은 시각에 잡음: %d개' % len(hit))
    print('  ±2분 넘게 어긋남: %d개' % len(near))
    print('  러너가 아예 못 봄: %d개 %s' % (len(miss), ', '.join(miss[:5])))
    print('  **일치율 %.0f%%**' % rate)
    print('\n판단: 90%% 이상이면 2단계(러너로 이관) 파일럿 가능. 미만이면 관찰을 더 한다.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
