#!/usr/bin/env python3
"""N100 정본 스킬 라우터 (13개 core-* 기둥) — 2026-12-26 스킬 허브 통합.

정본(SSOT):
  맵   ~/.hermes/skills/skill_map.json   (13개 core-* 기둥 키워드·정본 경로)
  경로 ~/.hermes/skills/core-*/.../SKILL.md
  옛 NAS `공유/스킬/<이름>/SKILL.md` 경로·맵은 더 이상 반환하지 않는다.
  `.archive/` · `archive/` · `스킬_원본보관_*` · `github-curated-skills/` · `domain/` 등
  보관·구버전 폴더는 매칭 후보에서 명시적으로 제외한다(_excluded_reason).

롤백(1초): SKILL_ROUTER_N100=0 이면 옛 NAS 라우터 사본(LEGACY_ROUTER=공유/스킬/skill_router_nas_legacy.py)으로 그대로 위임한다.
  다른 ENV 플래그(SKILL_WIRE4_V1 · SKILL_ROUTING_LEDGER · SR_DEDUP_GATE · SLASH_CMD_V1) 유지.

사용법
  skill_router.py "대시보드 화면 검수"      이름<TAB>경로 1~3줄 + 안내 3줄
  skill_router.py --json "..."             기계용 {"count":N,"capped":true,"skills":[...]}
  skill_router.py --match "..."            skill_map.json 키워드로 최대 2개(0원 매칭)
  skill_router.py --list                   검색용 13기둥 목록(통독 금지)
  skill_router.py --stats                  티켓당 읽은 스킬 수 집계(원장 skill_routing_ledger.jsonl)
  skill_router.py --selftest               상한 3 강제·JSON·경로·보관제외 자체 시험(rc 1 = 실패)
  skill_router.py --dedup-gate <파일|글> [--json]   입구 중복 제목·빈 depends_on 게이트
  skill_router.py --mcp [--load1 N] [--d N] [--lock]  필요한 MCP 한 종 선택 로드 힌트
  skill_router.py --expand "/회고 ..."     8대 단축 명령 확장

규칙: 어떤 입력이든 1~3개. 스킬 목록·SKILL.md 전체를 통째로 읽지 않고, 라우터가 고른
것만 읽는다. 이 밖의 스킬은 필요할 때만 다시 묻는다.
"""
import glob
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS_ROOT = os.path.expanduser(os.environ.get('SKILL_ROUTER_SKILLS_ROOT') or '~/.hermes/skills')
SKILL_MAP = os.environ.get('SKILL_MAP_PATH') or os.path.join(SKILLS_ROOT, 'skill_map.json')
MAX_SKILLS = 3
MAX_MATCH = 2
TOP25_V1 = os.environ.get('SKILL_ROUTER_TOP25_V1', '1') != '0'
# 261228 SKILL_ROUTER_HASH_FIX_V1(=0 1초 롤백): 빈 tag/id가 '#' 한 글자로 매칭되거나
# #alphabet이 #alpha 를 고르던 오매칭(+50점) 수리 — 비어있지 않은 정확한 태그 경계만 매칭.
SKILL_ROUTER_HASH_FIX_V1 = os.environ.get('SKILL_ROUTER_HASH_FIX_V1', '1') != '0'
LEDGER = os.environ.get('SKILL_ROUTING_LEDGER') or os.path.expanduser(
    '~/.hermes/runtime/state/skill_routing_ledger.jsonl')
SKILL_WIRE4_V1 = os.environ.get('SKILL_WIRE4_V1', '1') != '0'
SKILL_ROUTER_N100 = os.environ.get('SKILL_ROUTER_N100', '1') != '0'
LEGACY_ROUTER = os.environ.get('SKILL_ROUTER_LEGACY') or '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬/skill_router_nas_legacy.py'
LOCK_PATH = os.path.expanduser('~/.hermes/state/mcp_one.lock')

# 옛 WIRE4 확장 키워드(이제 13기둥 중 알맞은 기둥으로 보낸다). SKILL_WIRE4_V1=0 이면 OFF.
WIRE4_EXTRA = [
    (('secret', 'env', 'session', '급여', '명세', '주민', '계좌', '개인_격리'), 'core-safety-backup-auth'),
    (('중복', '해시', '백필', '드라이브', '수거', '자료올림', 'zip', 'pdf'), 'core-zero-token'),
    (('공부앱', 'study', '투자', 'invest', '교번', 'shift', '배포'), 'core-app-ui-design'),
    (('패치', '수정', '교체', 'os.replace', '.bak', '롤백', '빈파일'), 'core-verify-gate'),
]

# 보관·구버전 폴더 — 라우팅 매칭 후보에서 명시적 제외 (맵 exclude_dirs 와 합집합)
EXCLUDE_DEFAULT = (
    '.archive', 'archive', '스킬_원본보관_20261221', '스킬_원본보관_20261222',
    'github-curated-skills', 'domain', '.curator_backups', '__pycache__',
    'apple', 'creative', 'email', 'media', 'note-taking', 'productivity',
    'research', 'social-media', 'web', 'autonomous-ai-agents', 'scripts',
)
EXCLUDE_PREFIX = ('스킬_원본보관_', '.')

NOTE = ('# 이 밖의 스킬은 필요할 때만 다시 묻기: python3 ' + os.path.join(HERE, 'skill_router.py')
        + ' --match "<더 구체적인 낱말>" — 목록·SKILL.md 전체 통독 금지(13기둥)')
RULES = [
    '# 완료 증거 네 줄 필수: 결과 / 확인 방법 / 증거 자리 / 다시 쓸 것 (실패 모양은 선택, 큰 일만 원인·과정 추가)',
    '# 무기록 기준: 진행 기록 15분 없으면 주인 알림, 30분 넘어도 기록·답 없으면 팀 알림과 회수 후보, 실제 회수는 구조 현행 문서 기준 3시간',
]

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

# 261220-SKL1: 0원 매칭 입구 차단 규칙
_MATCH_BLOCK = ('ready: false', 'ready:false', 'superseded_by', 'dup_of', 'completed_at')
_BLOCK_PATHS = ('인우/', '/인우', 'flag')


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


# ---- 13개 core-* 기둥 맵 (SSOT: ~/.hermes/skills/skill_map.json) ----

def _load_map():
    try:
        with open(SKILL_MAP, encoding='utf-8') as fh:
            d = json.load(fh)
        if not isinstance(d, dict) or not d.get('pillars'):
            return None
        return d
    except Exception:
        return None


def _exclude_set(d=None):
    ex = set(EXCLUDE_DEFAULT)
    for x in ((d or {}).get('exclude_dirs') or []):
        if x:
            ex.add(str(x))
    return ex


def _excluded_reason(rel, d=None):
    """보관·구버전 폴더면 이유를, 후보로 쓸 수 있으면 ''를 돌려준다."""
    if not rel:
        return 'empty_path'
    rel = str(rel).replace('\\', '/')
    if rel.startswith('/') or os.path.isabs(rel):
        return 'absolute_path'
    parts = rel.split('/')
    if any(p in ('', '.', '..') for p in parts):
        return 'unsafe_segment'
    if len(parts) < 2 or parts[-1] != 'SKILL.md':
        return 'not_skill_md'
    if not parts[0].startswith('core-'):
        return 'not_core_pillar'
    ex = _exclude_set(d)
    for p in parts[:-1]:
        if p in ex:
            return 'excluded_dir:' + p
        for pref in EXCLUDE_PREFIX:
            if p.startswith(pref):
                return 'excluded_prefix:' + p
    return ''


def _allowed_rel(rel, d=None):
    """매칭 후보 허용이면 절대경로, 아니면 None. (보관·구버전 폴더 명시 제외)"""
    reason = _excluded_reason(rel, d)
    if reason:
        return None
    full = os.path.join(SKILLS_ROOT, str(rel).replace('\\', '/'))
    try:
        root_real = os.path.realpath(SKILLS_ROOT)
        full_real = os.path.realpath(full)
        if full_real != root_real and not full_real.startswith(root_real + os.sep):
            return None
        if not os.path.isfile(full):
            return None
    except OSError:
        return None
    return full


def _entry_from_rel(rel, d=None, base=None):
    full = _allowed_rel(rel, d)
    if not full:
        return None
    e = dict(base or {})
    e['path'] = str(rel).replace('\\', '/')
    e['abs'] = full
    e.setdefault('name', os.path.basename(os.path.dirname(e['path'])))
    return e


def _pillar_entries(d=None):
    """맵의 13기둥 중 실제 정본 SKILL.md 가 있는 항목만 돌려준다.

    261227-444: `gated_skills` 는 `gated_by` ENV 가 1 일 때만 후보에 더한다
    (ENABLE_COMPOUND_CLEANUP_SKILL 기본 0 → 종전 동작과 100% 동일, 1초 롤백).
    """
    d = d or _load_map() or {}
    out = []
    for p in (d.get('pillars') or []):
        e = _entry_from_rel(p.get('path') or '', d, base=p)
        if e:
            out.append(e)
    for p in (d.get('gated_skills') or []):
        gate = p.get('gated_by') or 'ENABLE_COMPOUND_CLEANUP_SKILL'
        if os.environ.get(gate, '0') != '1':
            continue
        e = _entry_from_rel(p.get('path') or '', d, base=p)
        if e:
            out.append(e)
    return out



def _elite_entries(d=None):
    """261228 SKILL_ROUTER_TOP25_V1: 정예 Top 25 보강 스킬(기둥 대표 13 + 보강 12).
    기본 ON · 1초 롤백: SKILL_ROUTER_TOP25_V1=0 → 보강 0(종전과 100% 동일)."""
    if not TOP25_V1:
        return []
    d = d or _load_map() or {}
    out = []
    for p in (d.get('elite_skills') or []):
        e = _entry_from_rel(p.get('path') or '', d, base=p)
        if e:
            out.append(e)
    return out

def _fallback_entries(d=None):
    d = d or _load_map() or {}
    out = []
    for rel in (d.get('fallback') or []) + ['core-zero-token/zero-token-toolbox/SKILL.md']:
        e = _entry_from_rel(rel, d)
        if e and e['path'] not in [x['path'] for x in out]:
            out.append(e)
    return out


def _wire4_boost(text, entries):
    """옛 WIRE4 키워드로 기둥에 보너스 점수(기본 ON, SKILL_WIRE4_V1=0 이면 OFF)."""
    if not SKILL_WIRE4_V1:
        return {}
    low = (text or '').lower()
    boost = {}
    for keys, pillar in WIRE4_EXTRA:
        for k in keys:
            if k in text or (k.isascii() and k.lower() in low):
                boost[pillar] = boost.get(pillar, 0) + max(1, len(k))
    return boost


def _score_text(text, entries):
    text = text or ''
    low = text.lower()
    boost = _wire4_boost(text, entries)
    scored = []
    for i, e in enumerate(entries):
        score = 0
        for k in (e.get('keywords') or []):
            if k in text or (k.isascii() and k.lower() in low):
                score += max(1, len(k))
        score += boost.get(e.get('pillar'), 0)
        if score:
            scored.append((score, i, e))
    scored.sort(key=lambda s: (-s[0], s[1]))
    return scored


def _skill_dict(e, score):
    return {'name': e.get('name') or os.path.basename(os.path.dirname(e['path'])),
            'path': e['abs'], 'score': int(score), 'pillar': e.get('pillar') or ''}


def route(text):
    """기본 라우팅: 기둥(+정예 보강) 키워드 점수순 상위 3개(1~3개). ON 이면 상한=max_match."""
    d = _load_map()
    entries = _pillar_entries(d) + _elite_entries(d)
    if not entries:
        return {'query': (text or '')[:200], 'count': 0, 'limit': MAX_SKILLS, 'capped': False,
                'matched': 0, 'skills': [], 'note': NOTE, 'error': 'skill_map_missing_or_empty'}
    scored = _score_text(text, entries)
    cap = int(d.get('max_route') or MAX_SKILLS)
    if TOP25_V1:
        cap = min(cap, int(d.get('max_match') or MAX_MATCH))
    hits = scored[:cap]
    if not hits:
        fb = _fallback_entries(d)[:1]
        skills = [_skill_dict(e, 0) for e in fb]
        matched = 0
    else:
        skills = [_skill_dict(e, s) for s, _, e in hits]
        matched = len(scored)
    return {
        'query': (text or '')[:200],
        'count': len(skills),
        'limit': cap,
        'capped': len(scored) > len(hits),
        'matched': matched,
        'skills': skills,
        'note': NOTE,
        'map': os.path.basename(SKILL_MAP),
    }


def show(text):
    res = route(text)
    for s in res['skills']:
        print(s['name'] + '\t' + s['path'])
    print(NOTE)
    for line in RULES:
        print(line)


def _match_blocked(text):
    """0원 입구 차단: 비활성 티켓 표시나 개인·비공개 경로가 있으면 매칭 전에 거부."""
    t = (text or '').lower()
    for mark in _MATCH_BLOCK:
        if mark in t:
            return 'inactive_ticket:' + mark.split(':')[0].strip()
    for p in _BLOCK_PATHS:
        if p in (text or ''):
            return 'private_path:' + p
    return ''


def match(text):
    """skill_map.json 의 13개 core-* 기둥 키워드·태그로 최대 2개 정본을 고른다."""
    d = _load_map()
    if d is None:
        return {'query': (text or '')[:200], 'blocked': False, 'blocked_reason': '',
                'count': 0, 'limit': MAX_MATCH, 'skills': [], 'fallback': True,
                'error': 'skill_map_missing'}
    reason = _match_blocked(text)
    if reason:
        return {'query': (text or '')[:200], 'blocked': True, 'blocked_reason': reason,
                'count': 0, 'limit': MAX_MATCH, 'skills': [], 'fallback': False}
    entries = _pillar_entries(d) + _elite_entries(d)
    text = text or ''
    low = text.lower()
    boost = _wire4_boost(text, entries)
    scored = []
    for i, e in enumerate(entries):
        score = 0
        for k in (e.get('keywords') or []):
            if k in text or (k.isascii() and k.lower() in low):
                score += max(1, len(k))
        score += boost.get(e.get('pillar'), 0)
        if SKILL_ROUTER_HASH_FIX_V1:
            labels = (e.get('tag'), e.get('id'))
            _hash_hit = any(isinstance(label, str) and label.strip() and
                            re.search(r'(?<![\w#])#' + re.escape(label.strip()) + r'(?![\w.-])', text)
                            for label in labels)
        else:
            _hash_hit = ('#' + str(e.get('tag') or '')) in text or ('#' + str(e.get('id') or '')) in text
        if _hash_hit:
            score += 50
        if score:
            scored.append((score, i, e))
    scored.sort(key=lambda s: (-s[0], s[1]))
    cap = int(d.get('max_match') or MAX_MATCH)
    hits = scored[:cap]
    fb = False
    if not hits:
        fb = True
        skills = [_skill_dict(e, 0) for e in _fallback_entries(d)[:cap]]
    else:
        skills = [_skill_dict(e, s) for s, _, e in hits]
    return {'query': text[:200], 'blocked': False, 'blocked_reason': '',
            'count': len(skills), 'limit': cap, 'skills': skills,
            'fallback': fb, 'map': os.path.basename(SKILL_MAP)}


def ledger_lines():
    if not os.path.exists(LEDGER):
        return []
    out = []
    try:
        with open(LEDGER, encoding='utf-8', errors='replace') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except Exception:
                    continue
    except OSError:
        pass
    return out


def stats():
    rows = ledger_lines()
    if not rows:
        print('원장 기록 없음: %s (티켓을 잡으면 한 줄씩 쌓입니다)' % LEDGER)
        return 0
    last = {}
    for r in rows:
        last[str(r.get('ticket_id') or '?')] = int(r.get('count') or 0)
    counts = list(last.values())
    dist = {}
    for c in counts:
        dist[c] = dist.get(c, 0) + 1
    over3 = sum(1 for c in counts if c > 3)
    print('원장 %s' % LEDGER)
    print('기록 %d줄 · 티켓 %d개 · 티켓당 평균 %.2f개 · 최대 %d개 · 최소 %d개 · 3개 초과 %d개(%.1f%%) · 3개 이하 %.1f%%'
          % (len(rows), len(last), sum(counts) / float(len(counts)), max(counts), min(counts),
             over3, 100.0 * over3 / len(counts), 100.0 - 100.0 * over3 / len(counts)))
    print('분포(스킬수:티켓수) ' + json.dumps(dict(sorted(dist.items())), ensure_ascii=False))
    recent = rows[-5:]
    print('최근 %d줄:' % len(recent))
    for r in recent:
        print('  %s · %s · %s · %d개 %s' % (str(r.get('ts'))[:19], r.get('ticket_id'),
                                            r.get('agent'), int(r.get('count') or 0),
                                            ','.join(r.get('skills') or [])))
    return 0


def selftest():
    """상한 3 강제·경로 형식·보관 제외·--match 정본 경로를 스스로 시험한다. 실패가 있으면 rc 1."""
    cases = [
        ('', 1, 3),
        ('오늘 날씨 어때', 1, 3),
        ('대시보드 화면 검수', 1, 3),
        ('티켓 병렬 위임 큐 백업 복원 검증 UI 디자인 플레이북', 1, 3),
        ('문제 원인 소통 큐 대시보드 음악 백업 무기록 팀 규칙 폰 비밀 투자 제안 토큰 인수인계 결정 디자인', 1, 3),
    ]
    fails = []
    root_real = os.path.realpath(SKILLS_ROOT)
    for text, lo, hi in cases:
        res = route(text)
        if not (lo <= res['count'] <= hi):
            fails.append('개수 범위 밖 %d (%s)' % (res['count'], text[:30]))
        if len(res['skills']) != res['count']:
            fails.append('skills 길이 불일치 (%s)' % text[:30])
        for key in ('count', 'capped', 'skills', 'limit'):
            if key not in res:
                fails.append('JSON 키 없음 %s' % key)
        for s in res['skills']:
            p = s.get('path', '')
            if not p.endswith('/SKILL.md'):
                fails.append('경로 형식 이상 %s' % p)
            elif not os.path.isfile(p):
                fails.append('정본 파일 없음 %s' % p)
            elif not os.path.realpath(p).startswith(root_real + os.sep):
                fails.append('스킬 루트 밖 경로 %s' % p)
            elif '/mnt/nas' in p or '/공유/스킬/' in p:
                fails.append('옛 NAS 경로 반환 %s' % p)
            else:
                rel = os.path.relpath(p, SKILLS_ROOT)
                if _excluded_reason(rel):
                    fails.append('보관 폴더 경로 반환 %s (%s)' % (p, _excluded_reason(rel)))
    # 보관·구버전 폴더 명시 제외 확인
    bad_rels = ['.archive/x/SKILL.md', 'archive/x/SKILL.md', '스킬_원본보관_20261221/x/SKILL.md',
                '스킬_원본보관_20261222/x/SKILL.md', 'github-curated-skills/x/SKILL.md',
                'domain/x/SKILL.md', '../core-verify-gate/x/SKILL.md', 'core-verify-gate/../../x/SKILL.md']
    for rel in bad_rels:
        if not _excluded_reason(rel):
            fails.append('보관 제외 누락 %s' % rel)
    # 13기둥 정본 실재 확인
    d = _load_map()
    if not d:
        fails.append('맵 없음/파싱 실패 %s' % SKILL_MAP)
    else:
        if len(d.get('pillars') or []) != 13:
            fails.append('기둥 수 13 아님: %d' % len(d.get('pillars') or []))
        for p in (d.get('pillars') or []):
            if not _allowed_rel(p.get('path') or '', d):
                fails.append('기둥 정본 경로 불가 %s (%s)' % (p.get('path'), _excluded_reason(p.get('path') or '', d)))
    # --match 실측 3종
    for q, want in (('UI 디자인 플레이북', 'core-app-ui-design/'),
                    ('티켓 병렬 위임 큐', 'core-queue-ops/'),
                    ('백업 복원 검증', ('core-safety-backup-auth/', 'core-verify-gate/'))):
        m = match(q)
        paths = [s.get('path', '') for s in (m.get('skills') or [])]
        wants = want if isinstance(want, tuple) else (want,)
        if not paths or not any(any(w in p for w in wants) for p in paths):
            fails.append('--match 실패 %s -> %s' % (q, paths))
        if any('/mnt/nas' in p for p in paths):
            fails.append('--match 옛 NAS 경로 %s' % paths)
    # 실제 티켓 표본(읽기만)
    root = QUEUE_ROOT
    files = []
    for sub in ('대기', '진행중', '완료'):
        files += [p for p in glob.glob(os.path.join(root, sub, '**', '*.md'), recursive=True) if '.bak' not in p]
    files.sort(key=lambda f: os.path.getmtime(f), reverse=True)
    sample = 0
    for p in files[:20]:
        try:
            raw = open(p, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        res = route(raw[:800])
        sample += 1
        if not (1 <= res['count'] <= 3):
            fails.append('티켓 표본 %d개: %s' % (res['count'], os.path.basename(p)))
    total = len(cases) + len(bad_rels) + sample + 3
    print('자체 시험 %d건 중 실패 %d건 (합성 %d건 + 보관제외 %d건 + 매칭 3건 + 티켓 표본 %d건, 상한 %d)'
          % (total, len(fails), len(cases), len(bad_rels), sample, MAX_SKILLS))
    for f in fails:
        print('  FAIL ' + f)
    return 1 if fails else 0


def _legacy(args):
    """SKILL_ROUTER_N100=0 롤백: 옛 NAS 라우터 사본으로 그대로 위임."""
    if not os.path.exists(LEGACY_ROUTER):
        print('롤백 대상 없음: %s' % LEGACY_ROUTER, file=sys.stderr)
        return 5
    try:
        return subprocess.call([sys.executable, LEGACY_ROUTER] + list(args))
    except OSError as e:
        print('롤백 위임 실패: %s (%s)' % (LEGACY_ROUTER, e), file=sys.stderr)
        return 5


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not SKILL_ROUTER_N100:
        return _legacy(args)
    if args and args[0] == '--dedup-gate':
        rest = [a for a in args[1:] if a != '--json']
        text = open(rest[0], encoding='utf-8', errors='ignore').read() if rest and os.path.isfile(rest[0]) else ' '.join(rest)
        res = dedup_gate(text)
        if '--json' in args:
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
    if '--mcp' in args:
        rest = [a for a in args if a != '--mcp']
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
    if args and args[0] == '--expand':
        print(expand_slash_cmd(' '.join(args[1:])))
        return 0
    if args and args[0] == '--match':
        _rest = [a for a in args[1:] if a != '--json']
        res = match(' '.join(_rest))
        if '--json' in args[1:]:
            print(json.dumps(res, ensure_ascii=False))
            if res.get('blocked'):
                return 3
            if res.get('error'):
                return 1
            return 0
        if res.get('blocked'):
            print('BLOCKED ' + str(res.get('blocked_reason')))
            return 3
        elif res.get('error'):
            print('ERROR ' + str(res.get('error')))
            return 1
        else:
            for s in res['skills']:
                print(s['name'] + '\t' + s['path'])
            return 0
    if args and args[0] == '--list':
        entries = _pillar_entries()
        print('# 검색용 13기둥 정본 목록(%d개) — 통째로 읽지 않는다. 일에는 라우터가 고른 1~%d개만 읽는다.'
              % (len(entries), MAX_SKILLS))
        for e in entries:
            print('%s\t%s' % (e.get('name') or '', e['abs']))
        print(NOTE)
        return 0
    if args and args[0] == '--stats':
        return stats()
    if args and args[0] == '--selftest':
        return selftest()
    as_json = bool(args) and args[0] == '--json'
    if as_json:
        args = args[1:]
    text = expand_slash_cmd(' '.join(args))
    if as_json:
        print(json.dumps(route(text), ensure_ascii=False))
        return 0
    show(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
