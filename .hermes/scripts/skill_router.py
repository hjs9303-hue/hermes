#!/usr/bin/env python3
"""스킬/도구 라우터 (기본 출력 그대로) + MCP 3종 선택 로드 힌트(--mcp).

--mcp 모드: 티켓 글에서 필요한 MCP 한 종만 골라 이름을 한 줄로 낸다(없으면 빈 줄).
  기본은 load_gate(load1 < 4.0, D상태 < 3)를 통과할 때만 이름을 낸다(막히면 exit 3).
  동시 실행 1개: --lock 을 함께 주면 ~/.hermes/state/mcp_one.lock 에 flock 비차단 잠금을 잡고,
  이미 잡혀 있으면 exit 4 로 물러난다(작업 끝나면 프로세스 종료로 자동 해제).
"""
import sys
import os
import re
import json
import glob

ROUTES=[
 ('디자인','human-ui-design'),('UI','human-ui-design'),('ui','human-ui-design'),('도식','human-ui-design'),('SVG','human-ui-design'),('화면','human-ui-design'),
 ('선작업','prework-supply'),('휴먼','human-limit'),('한도','human-limit'),
 ('소통','ack-communication'),('수신','ack-communication'),
 ('대시보드','dashboard-qa'),('음악','music-qa'),('폰','phone-qa'),
 ('백업','backup-restore'),('복원','backup-restore'),
 ('티켓 합치','ticket-merge'),('중복 티켓','ticket-merge'),
 ('무기록','stall-reclaim'),('멈춤','stall-reclaim'),
 ('완료 증거','completion_verification'),('가짜 완료','completion_verification'),
 ('문제','problem-solving'),('개선점','improvement-discovery'),
 ('학습','study-material'),('투자','investment-info'),
 ('제안','proposal-loop'),('새벽','dawn-load'),('부하','dawn-load'),
 ('비밀','secret-handling'),('열쇠','access-keys'),
 ('토큰','token-efficiency'),('인수인계','handoff'),('결정','decision-record'),
 ('감독관','supervisor-integrity'),('큐','supervisor-integrity'),
]

# MCP 선택 로드 규칙: 앞에서부터 먼저 맞는 한 종만 (기본 OFF, 온디맨드 1샷)
MCP_ROUTES=[
 ('#앱QA','playwright'),('앱qa','playwright'),('앱 QA','playwright'),
 ('플레이라이트','playwright'),('playwright','playwright'),('390px','playwright'),
 ('가로스크롤','playwright'),('클릭 검수','playwright'),
 ('법령','korean_law'),('법제처','korean_law'),('조문','korean_law'),
 ('판례','korean_law'),('korean law','korean_law'),('korean_law','korean_law'),
 ('kordoc','kordoc'),('.hwp','kordoc'),('hwpx','kordoc'),('한글문서','kordoc'),
 ('한글 문서','kordoc'),
]

SHARED_ROUTER = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬/skill_router.py'
LOCK_PATH=os.path.expanduser('~/.hermes/state/mcp_one.lock')
HERE=os.path.dirname(os.path.abspath(__file__))

# ---- 261221 SR_DEDUP_GATE: 입구 중복 제목·빈 depends_on 게이트 (SR_DEDUP_GATE=0 즉시 OFF) ----
SR_DEDUP_GATE = os.environ.get('SR_DEDUP_GATE', '1') != '0'
QUEUE_ROOT = os.environ.get('HERMES_QUEUE_ROOT', os.path.expanduser('~/.hermes/local_queue/백로그_큐'))

def _dedup_key(title):
    return ''.join(str(title or '').split()).lower()[:18]

def dedup_gate(text, root=None):
    if not SR_DEDUP_GATE:
        return {'ok': True, 'disabled': True, 'blocked': False, 'warn': False,
                'depends_on_empty': False, 'normalized_text': str(text or '')}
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
                if '.bak' in f or any(x.startswith('_') or x == '아카이브' for x in parts[1:-1]): continue
                try: head = open(f, encoding='utf-8', errors='ignore').read(3000)
                except OSError: continue
                mm = re.search(r'^title:\s*"?([^"\n]+)', head, re.M)
                if mm and _dedup_key(mm.group(1)) == key:
                    dup = os.path.relpath(f, r); break
            if dup: break
    return {'ok': not dup, 'blocked': bool(dup), 'warn': bool(dup), 'title_key': key,
            'depends_on_empty': empty_dep, 'duplicate': dup, 'normalized_text': t}


def route(text):
    hits=[]
    for k,v in ROUTES:
        if k in text and v not in hits:hits.append(v)
    return hits or ['problem-solving']


def mcp_pick(text):
    """필요한 MCP 한 종(없으면 None)."""
    for k,v in MCP_ROUTES:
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


def main(argv):
    if argv and argv[0] == '--dedup-gate':
        rest = [a for a in argv[1:] if a != '--json']
        text = open(rest[0], encoding='utf-8', errors='ignore').read() if rest and os.path.isfile(rest[0]) else ' '.join(rest)
        res = dedup_gate(text)
        if '--json' in argv:
            print(json.dumps(res, ensure_ascii=False))
        elif res.get('disabled'): print('SR_DEDUP_GATE=0 (OFF)')
        elif res.get('blocked'): print('WARN 중복 제목(앞18자): %s ~ %s' % (res['title_key'], res['duplicate']))
        elif res.get('depends_on_empty'): print('OK(빈 depends_on 제거 대상)')
        else: print('OK')
        return 2 if res.get('blocked') else 0
    if argv and argv[0] == '--match':
        import subprocess
        return subprocess.call([sys.executable, SHARED_ROUTER] + list(argv))
    if '--mcp' in argv:
        rest=[a for a in argv if a != '--mcp']
        load1=d_count=None
        if '--load1' in rest:
            i=rest.index('--load1'); load1=float(rest[i+1]); del rest[i:i+2]
        if '--d' in rest:
            i=rest.index('--d'); d_count=int(rest[i+1]); del rest[i:i+2]
        want_lock='--lock' in rest
        if want_lock:
            rest=[a for a in rest if a != '--lock']
        pick=mcp_pick(' '.join(rest))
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
    print('\n'.join(route(' '.join(argv))))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
# [261221-QUANT1] 퀀트 키워드: 퀀트, 백테스트, 샤프, MDD, 켈리, ATR, 포지션 -> stock-analysis
