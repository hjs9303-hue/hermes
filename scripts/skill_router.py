#!/usr/bin/env python3
"""scripts/skill_router.py — 공용 라우터(skill_router.py) 단일화 래퍼 + MCP 힌트.

정본은 공유 쪽 한 곳이다:
  /mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬/skill_router.py

이 파일은 정본을 다시 구현하지 않는다(경로표 중복 금지, 261222-SIMPL-D4-E2).
  기본·--json·--match·--list·--stats·--selftest → 정본에 그대로 넘긴다(출력·rc 그대로).
  이 파일에만 있는 것(정본에 없는 기능)만 여기서 처리한다:
    --dedup-gate <파일|글> [--json]   입구 중복 제목·빈 depends_on 게이트 (261221 SR_DEDUP_GATE)
    --mcp [--load1 N] [--d N] [--lock] 필요한 MCP 한 종 선택 로드 힌트(load_gate 통과 시만)
"""
import json
import os
import subprocess
import sys

SHARED_ROUTER = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬/skill_router.py'
LOCK_PATH = os.path.expanduser('~/.hermes/state/mcp_one.lock')
HERE = os.path.dirname(os.path.abspath(__file__))

# ---- MCP 선택 로드 규칙: 앞에서부터 먼저 맞는 한 종만 (기본 OFF, 온디맨드 1샷) ----
MCP_ROUTES = [
    ('#앱QA', 'playwright'), ('앱qa', 'playwright'), ('앱 QA', 'playwright'),
    ('플레이라이트', 'playwright'), ('playwright', 'playwright'), ('390px', 'playwright'),
    ('가로스크롤', 'playwright'), ('클릭 검수', 'playwright'),
    ('법령', 'korean_law'), ('법제처', 'korean_law'), ('조문', 'korean_law'),
    ('판례', 'korean_law'), ('korean law', 'korean_law'), ('korean_law', 'korean_law'),
    ('kordoc', 'kordoc'), ('.hwp', 'kordoc'), ('hwpx', 'kordoc'), ('한글문서', 'kordoc'),
    ('한글 문서', 'kordoc'),
]

# ---- 261221 SR_DEDUP_GATE: 입구 중복 제목·빈 depends_on 게이트 (SR_DEDUP_GATE=0 즉시 OFF) ----
SR_DEDUP_GATE = os.environ.get('SR_DEDUP_GATE', '1') != '0'
QUEUE_ROOT = os.environ.get('HERMES_QUEUE_ROOT', os.path.expanduser('~/.hermes/local_queue/백로그_큐'))

# ---- 261222-CMD-1-ROUTER: 8대 단축 명령 자동 확장 (SLASH_CMD_V1=0 즉시 OFF, /진행 제외) ----
SLASH_CMD_V1 = os.environ.get('SLASH_CMD_V1', '1') != '0'
CMD_MAP = {
    '/회고': '원점(지시/한것/안한것) -> 잘못된판단 -> 비효율 -> 재발방지1줄 -> 스킬후보1 -> 문서·백로그·보고1줄 (두 번째 재발만 5-Why)',
    '/본질': '한줄정의(사람이 얻는 것) -> 왜3줄 -> 안하면손해 -> 지금정할것1 + 버릴것 (5줄 이내, 코드용어 금지)',
    '/영향도': '역참조수[실측] -> 없음/조금/많음 -> 많음만 5-Why -> 백업/문법/최소시험/롤백 -> 못 한 것 포함',
    '/균형': '전팀스캔 -> 이미됨/오늘적용/나중 -> 정본1곳만수정 -> 치우침점검 -> 마무리3줄',
    '/검증': '주장1줄 -> 증거경로 -> 최소실제시험출력 -> 됨/안됨/모름 -> 롤백1줄 (가짜 완료 차단)',
    '/다음': '열린일[실측] -> 막는것1 -> 작은이득큰순 3개 -> 첫10분명령1줄 -> 결정할것1줄',
    '/백로그': '한일/안한일 -> 티켓생성(제목·담당·우선·파일) -> 증거경로 -> 롤백1줄 -> 미확인',
    '/상태': '잘됨/주의/막힘1줄 -> 숫자3(대기·진행·막힘) -> 오늘변동만 -> 기다리는승인 (3줄 이내)',
}


def expand_slash_cmd(text):
    """8대 단축 명령(/회고~/상태)을 정본 확장문으로 바꾼다. /진행 제외, SLASH_CMD_V1=0 시 즉시 OFF."""
    raw = str(text or '')
    if not SLASH_CMD_V1 or os.environ.get('SLASH_CMD_V1', '1') == '0':
        return raw
    s = raw.strip()
    for cmd, body in CMD_MAP.items():
        if s == cmd:
            return f'{cmd} {body}'
        if s.startswith(cmd) and s[len(cmd)].isspace():
            rest = s[len(cmd):].strip()
            return f'{cmd} {body} {rest}'.strip()
    return raw


def _dedup_key(title):
    return ''.join(str(title or '').split()).lower()[:18]


def dedup_gate(text, root=None):
    if not SR_DEDUP_GATE:
        return {'ok': True, 'disabled': True, 'blocked': False, 'warn': False,
                'depends_on_empty': False, 'normalized_text': str(text or '')}
    import re
    import glob
    t = str(text or '')
    empty_dep = bool(re.search(r'^depends_on:\s*\[\s*\]\s*$', t, re.M))
    if empty_dep:
        t = re.sub(r'^depends_on:\s*\[\s*\]\s*\n', '', t, count=1, flags=re.M)
    m = re.search(r'^title:\s*"?([^"\n]+)', t, re.M)
    key = _dedup_key(m.group(1)) if m else ''
    dup = None
    if key:
        r = os.path.expanduser(root or QUEUE_ROOT)
        for folder in ('대기', '진행중', '보류'):
            for f in glob.glob(os.path.join(r, folder, '**', '*.md'), recursive=True):
                parts = os.path.relpath(f, r).split(os.sep)
                if '.bak' in f or any(x.startswith('_') or x == '아카이브' for x in parts[1:-1]):
                    continue
                try:
                    head = open(f, encoding='utf-8', errors='ignore').read(3000)
                except OSError:
                    continue
                mm = re.search(r'^title:\s*"?([^"\n]+)', head, re.M)
                if mm and _dedup_key(mm.group(1)) == key:
                    dup = os.path.relpath(f, r)
                    break
            if dup:
                break
    return {'ok': not dup, 'blocked': bool(dup), 'warn': bool(dup), 'title_key': key,
            'depends_on_empty': empty_dep, 'duplicate': dup, 'normalized_text': t}


def mcp_pick(text):
    """필요한 MCP 한 종(없으면 None)."""
    for k, v in MCP_ROUTES:
        if k.lower() in text.lower():
            return v
    return None


def load_allowed(load1=None, d_count=None):
    """load_gate 로 부하 가드(load1 < 4.0, D상태 < 3). 실패하면 통과로 두지 않는다."""
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import load_gate
        g = load_gate.check(persist=False, load1=load1, d_count=d_count)
        return bool(g.get('allowed')), g
    except Exception as e:  # 게이트를 못 읽으면 켜지 않는다(안전 쪽)
        return False, {'allowed': False, 'reason': 'load_gate_error:%s' % e}


def take_lock():
    """동시 1개 잠금(비차단). 잡으면 fd 반환, 이미 잡혀 있으면 None."""
    import fcntl
    os.makedirs(os.path.dirname(LOCK_PATH), exist_ok=True)
    fd = os.open(LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except OSError:
        os.close(fd)
        return None


def _shared(args):
    """정본에 그대로 넘긴다(출력·종료코드 보존)."""
    try:
        return subprocess.call([sys.executable, SHARED_ROUTER] + list(args))
    except OSError as e:
        print('공용 라우터 호출 실패: %s (%s)' % (SHARED_ROUTER, e), file=sys.stderr)
        return 5


def main(argv):
    if argv and argv[0] == '--dedup-gate':
        rest = [a for a in argv[1:] if a != '--json']
        text = open(rest[0], encoding='utf-8', errors='ignore').read() if rest and os.path.isfile(rest[0]) else ' '.join(rest)
        res = dedup_gate(text)
        if '--json' in argv:
            print(json.dumps(res, ensure_ascii=False))
        elif res.get('disabled'):
            print('SR_DEDUP_GATE=0 (OFF)')
        elif res.get('blocked'):
            print('WARN 중복 제목(앞18자): %s ~ %s' % (res['title_key'], res['duplicate']))
        elif res.get('depends_on_empty'):
            print('OK(빈 depends_on 제거 대상)')
        else:
            print('OK')
        return 2 if res.get('blocked') else 0
    if '--mcp' in argv:
        rest = [a for a in argv if a != '--mcp']
        load1 = d_count = None
        if '--load1' in rest:
            i = rest.index('--load1')
            load1 = float(rest[i + 1])
            del rest[i:i + 2]
        if '--d' in rest:
            i = rest.index('--d')
            d_count = int(rest[i + 1])
            del rest[i:i + 2]
        want_lock = '--lock' in rest
        if want_lock:
            rest = [a for a in rest if a != '--lock']
        pick = mcp_pick(' '.join(rest))
        if not pick:
            print('')
            return 0
        ok, g = load_allowed(load1, d_count)
        if not ok:
            print('', file=sys.stdout)
            print('MCP 보류: %s (load1=%s d=%s)' % (g.get('reason'), g.get('load1'), g.get('d_state')),
                  file=sys.stderr)
            return 3
        if want_lock and take_lock() is None:
            print('', file=sys.stdout)
            print('MCP 보류: 다른 MCP 실행 중(동시 1개)', file=sys.stderr)
            return 4
        print(pick)
        return 0
    if argv and argv[0] == '--expand':
        print(expand_slash_cmd(' '.join(argv[1:])))
        return 0
    # 나머지 전부(기본·--json·--match·--list·--stats·--selftest)는 정본 한 곳으로.
    if argv and argv[0] not in ('--match', '--list', '--stats', '--selftest'):
        if argv[0] == '--json':
            argv = ['--json', expand_slash_cmd(' '.join(argv[1:]))]
        elif not argv[0].startswith('--'):
            argv = [expand_slash_cmd(' '.join(argv))]
    return _shared(argv)


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
