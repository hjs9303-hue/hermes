#!/usr/bin/env python3
"""exec_queue_batch.py — 정기작업을 exec 큐 한곳(timer_config.yaml)에서 돌리는 실행기.

- 설정: ~/.hermes/timer_config.yaml (timer_config: 타이머 목록 + merge_groups)
- 각 묶음은 jobs(셸 명령)를 순서대로 exec_queue.py 로 돌린다(부하 게이트·중복 합치기).
- 새 타이머를 만들지 않는다. 이 스크립트는 타이머를 켜거나 끄지 않는다.
쓰는 법:
  python3 exec_queue_batch.py --list
  python3 exec_queue_batch.py --dry-run <group>
  python3 exec_queue_batch.py --run <group>
"""
import json, os, subprocess, sys, time, datetime

ROOT = os.path.expanduser('~/.hermes')
CFG = os.environ.get('TIMER_CONFIG', os.path.join(ROOT, 'timer_config.yaml'))
LOG = os.path.join(ROOT, 'logs', 'exec_queue_batch.jsonl')
EXECQ = os.path.join(ROOT, 'scripts', 'exec_queue.py')


def load():
    # 261220-1413: 깨진·없는·비객체 설정은 traceback이 아니라 또렷한 실패로
    try:
        with open(CFG, encoding='utf-8') as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"설정을 읽지 못했어요: {CFG} ({e})") from e
    if not isinstance(cfg, dict):
        raise ValueError(f"설정 형식이 이상해요: {CFG}")
    groups_list = cfg.get('merge_groups', [])
    if not isinstance(groups_list, list):
        raise ValueError("merge_groups가 목록이 아니에요")
    for g in groups_list:
        if not isinstance(g, dict) or not isinstance(g.get('id'), str) or not g.get('id'):
            raise ValueError("merge_groups 항목에 id가 없어요")
        if not isinstance(g.get('jobs', []), list) or not all(isinstance(j, str) for j in g.get('jobs', [])):
            raise ValueError(f"묶음 {g.get('id')} jobs가 문자열 목록이 아니에요")
        if not isinstance(g.get('timers', []), list):
            raise ValueError(f"묶음 {g.get('id')} timers가 목록이 아니에요")
    return cfg


def log(entry):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write(json.dumps(entry, ensure_ascii=False) + '\n')


def groups(cfg):
    return {g['id']: g for g in cfg.get('merge_groups', [])}


def main(argv):
    args = argv[1:]
    if args in (['-h'], ['--help']):
        print('usage: --list | --dry-run <id> | --run <id>')
        return 0
    if args and args != ['--list'] and not (len(args) == 2 and args[0] in ('--dry-run', '--run')):
        print('usage: --list | --dry-run <id> | --run <id>')
        return 2
    try:
        cfg = load()
    except ValueError as e:
        print(e, file=sys.stderr); return 1
    if '--list' in argv or len(argv) < 2:
        for g in cfg.get('merge_groups', []):
            print('%-16s %-34s timers=%2d jobs=%d' % (g['id'], g.get('label', '')[:34], len(g.get('timers', [])), len(g.get('jobs', []))))
        print('counts:', json.dumps(cfg.get('counts', {}), ensure_ascii=False))
        return 0
    mode, gid = argv[1], argv[2] if len(argv) > 2 else ''
    g = groups(cfg).get(gid)
    if not g:
        print('없는 묶음:', gid); return 2
    jobs = g.get('jobs', [])
    if mode == '--dry-run':
        print('DRY-RUN', gid, 'timers=', g.get('timers'), 'jobs=', len(jobs))
        for j in jobs:
            print('  $', j[:160])
        return 0
    if mode != '--run':
        print('usage: --list | --dry-run <id> | --run <id>'); return 2
    ok = 0
    for j in jobs:
        t0 = time.time()
        r = subprocess.run([sys.executable, EXECQ, j], capture_output=True, text=True, timeout=660)
        dt = round(time.time() - t0, 1)
        entry = {'ts': datetime.datetime.now().astimezone().isoformat(timespec='seconds'), 'group': gid, 'job': j, 'rc': r.returncode, 'sec': dt, 'out': (r.stdout or '')[-300:]}
        log(entry)
        print(('OK ' if r.returncode == 0 else 'FAIL ') + j[:90], 'rc=%d %.1fs' % (r.returncode, dt))
        if r.returncode == 0:
            ok += 1
    print('done %d/%d' % (ok, len(jobs)))
    return 0 if ok == len(jobs) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
