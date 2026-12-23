#!/usr/bin/env python3
"""hq_silent — 조용한 실패·사각지대를 찾는다.

'성공'이라고 표시되지만 실제로는 아무 일도 안 한 경우가 있다.
2026-12-13 실측으로 확인한 모양:
  - exec-condition 으로 계속 건너뛰는 일꾼 (gemini 5기가 12시간에 100번 넘게 건너뜀)
  - 로그가 한 줄도 없는데 Result=success 인 유닛 (성공인지 안 돈 건지 알 수 없음)
  - 오류 로그가 있는데 종료 코드는 0 인 유닛

사용
  hq_silent.py            지금 상태만 보여준다
  hq_silent.py --ticket   새로 발견된 것을 티켓으로 만들어 넘긴다
"""
import subprocess, re, sys, json, os, datetime

def sh(c, t=40):
    try:
        return subprocess.run(c, shell=True, capture_output=True, text=True, timeout=t).stdout
    except Exception:
        return ''

SKIP = re.compile(r'건너뜀|skip|Skip', re.I)
ERR = re.compile(r'\b(error|traceback|exception)\b|실패', re.I)
WATCH = ['hermes-worker', 'gemini', 'glm', 'bridge', 'hermes-', 'bot-worker', 'decision-outcome', 'cloudflared']


def units():
    out = sh("systemctl --user list-units --all --no-pager --plain --no-legend 2>/dev/null")
    us = []
    for line in out.splitlines():
        name = line.split()[0] if line.split() else ''
        if not name or name.endswith('.timer'):
            continue
        if 'failure-notify@' in name:      # 실패할 때만 도는 유닛이다. 로그 0줄이 정상.
            continue
        if any(w in name for w in WATCH):
            us.append(name)
    return sorted(set(us))


def check(u):
    log = sh("journalctl --user -u %s --since '12 hours ago' --no-pager -o cat 2>/dev/null | tail -300" % u)
    lines = [l for l in log.splitlines() if l.strip()]
    skips = sum(1 for l in lines if SKIP.search(l))
    # '실패 0'·'"error": ""' 처럼 오류가 없다는 뜻의 줄은 오류로 세지 않는다.
    def real_err(l):
        if re.search(r'실패\s*[:=]?\s*0|errors?\s*[:=]\s*0|"error"\s*:\s*""', l, re.I):
            return False
        return bool(ERR.search(l))
    errs = sum(1 for l in lines if real_err(l))
    ran = sum(1 for l in lines if re.search(r'^\[|OK |완료|done', l))
    res = sh("systemctl --user show %s -p Result -p ExecMainStatus -p ActiveState 2>/dev/null" % u)
    r = dict(re.findall(r'(\w+)=(.*)', res))
    return {'unit': u, 'lines': len(lines), 'skips': skips, 'errs': errs, 'ran': ran,
            'result': r.get('Result', ''), 'status': r.get('ExecMainStatus', ''),
            'active': r.get('ActiveState', '')}


USAGE = '사용법: hq_silent.py [--ticket]  (무인자=상태만, --ticket=새 발견 티켓)'


def main():
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    if args not in ([], ['--ticket']):
        print(USAGE, file=sys.stderr)
        return 2
    rows = [check(u) for u in units()]
    findings = []
    for r in rows:
        # 1) 계속 건너뛰기만 하는 일꾼
        if r['skips'] >= 20 and r['result'] == 'exec-condition':
            findings.append(('건너뛰기만 함', r['unit'],
                             '12시간에 %d회 건너뜀 · 실제 실행 흔적 %d' % (r['skips'], r['ran'])))
        # 2) 로그가 없는데 성공
        elif r['lines'] == 0 and r['result'] == 'success' and r['active'] == 'inactive':
            findings.append(('실행 기록 없음', r['unit'], '12시간 로그 0줄 · 마지막 실행 흔적 없음'))
        # 3) 오류가 있는데 정상 종료
        elif r['errs'] >= 20 and r['result'] == 'success':
            findings.append(('오류인데 성공', r['unit'], '오류 로그 %d줄 · 종료코드 %s' % (r['errs'], r['status'])))

    if not findings:
        print('조용한 실패 없음')
        return 0
    print('조용한 실패·사각지대 %d건\n' % len(findings))
    for kind, unit, why in sorted(findings):
        print('  [%s] %-40s %s' % (kind, unit[:40], why))

    seen_path = os.path.expanduser('~/.hermes/hq/silent_seen.json')
    seen = {}
    if os.path.exists(seen_path):
        try:
            seen = json.load(open(seen_path))
        except Exception:
            seen = {}
    new = [f for f in findings if f[1] not in seen]
    print('\n새로 생긴 것: %d건' % len(new))
    if args == ['--ticket'] and new:
        body = '\n'.join('- [%s] %s — %s' % (k, u, w) for k, u, w in new)
        title = '조용한 실패 %d건 정리 (로그 없이 성공·계속 건너뛰기)' % len(new)
        cmd = ("python3 ~/.hermes/scripts/queue_board.py add --title '%s' --owner any --priority 3 "
               "--size '중간' --source 'hq_silent 자동 감지 %s' --content '조용한 실패 감지 결과입니다.\n\n%s\n\n"
               "할 일: 각 유닛이 (a) 정말 돌고 있는지, (b) 안 돈 다면 왜인지, (c) 성공 표시를 어떻게 믿을지 정한다.'"
               % (title, datetime.datetime.now().strftime('%Y-%m-%d %H:%M'), body))
        print(sh(cmd)[-400:])
    for k, u, w in findings:
        seen[u] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    os.makedirs(os.path.dirname(seen_path), exist_ok=True)
    json.dump(seen, open(seen_path, 'w'), ensure_ascii=False, indent=1)
    return 0


if __name__ == '__main__':
    sys.exit(main())
