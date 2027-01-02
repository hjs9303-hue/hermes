#!/usr/bin/env python3
"""N100 정본 스킬 라우터 (13개 core-* 기둥) — 2026-12-26 스킬 허브 통합.

정본(SSOT):
  맵   ~/.hermes/skills/skill_map.json   (13개 core-* 기둥 키워드·정본 경로)
  경로 ~/.hermes/skills/core-*/.../SKILL.md
  옛 NAS `공유/스킬/<이름>/SKILL.md` 경로·맵은 더 이상 반환하지 않는다.
  `.archive/` · `archive/` · `스킬_원본보관_*` · `github-curated-skills/` · `domain/` 등
  보관·구버전 폴더는 매칭 후보에서 명시적으로 제외한다(_excluded_reason).

롤백(1초): SKILL_ROUTER_N100=0 이면 옛 NAS 라우터 사본(LEGACY_ROUTER=공유/스킬/skill_router_nas_legacy.py)으로 그대로 위임한다.
  261231 BLIND50-FIX2 스위치: SKILL_ROUTER_IMPLICIT_RO_V1=0(묵시 read_only 끔) · SKILL_ROUTER_WRITE_GATE_V1=0(next 쓰기 스킬 게이트 끔).
  다른 ENV 플래그(SKILL_WIRE4_V1 · SKILL_ROUTING_LEDGER · SR_DEDUP_GATE · SLASH_CMD_V1) 유지.

사용법
  skill_router.py "대시보드 화면 검수"      이름<TAB>경로 1~3줄 + 안내 3줄
  skill_router.py --json "..."             기계용 {"count":N,"capped":true,"skills":[...]}
  skill_router.py --match "..."            skill_map.json 키워드로 최대 2개(0원 매칭)
  skill_router.py --list                   검색용 13기둥 목록(통독 금지)
  skill_router.py --scan-stats             활성 후보 스캔 수(껍데기 제외 · SKILL_ROUTER_SKIP_STUBS_V1=0 롤백)
  skill_router.py --stats                  티켓당 읽은 스킬 수 집계(원장 skill_routing_ledger.jsonl)
  skill_router.py --selftest               상한 3 강제·JSON·경로·보관제외 자체 시험(rc 1 = 실패)
  skill_router.py --dedup-gate <파일|글> [--json]   입구 중복 제목·빈 depends_on 게이트
  skill_router.py --mcp [--load1 N] [--d N] [--lock]  필요한 MCP 한 종 선택 로드 힌트
  skill_router.py --expand "/회고 ..."     8대 단축 명령 확장
  skill_router.py --plan "<text>"          다중 조합 계획 JSON(레시피 우선·next 연쇄·의도 가드)
  270102-132 작업 입구 환류: --json/--plan/--match 결과에 entry_parts(기존 부품 강제검색·영수증) ·
  entry_lessons(kg.db 교훈 자동조회·reuse 누적)를 붙인다. SKILL_ROUTER_ENTRY_FEEDBACK_V1=0 → 1초 롤백.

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

# 261230 다중 조합 실배선(3단계) — 1초 롤백 ENV 스위치(기본 ON · =0 이면 종전 동작 완전 복귀)
RECIPE_FIRST_V1 = os.environ.get('SKILL_ROUTER_RECIPE_FIRST_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')
COMBO_CHAIN_V1 = os.environ.get('SKILL_ROUTER_COMBO_CHAIN_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')
INTENT_GUARD_V1 = os.environ.get('SKILL_ROUTER_INTENT_GUARD_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')
MAX_PLAN_STEPS = 6
RECIPES_DIR = os.environ.get('SKILL_ROUTER_RECIPES_DIR') or os.path.join(HERE, 'support_recipes')
# 261231 BLIND50-FIX2: 묵시적 read_only 판별(질문형 조회·요약) + next 연쇄 쓰기 스킬 게이트.
# 1초 롤백 ENV 스위치(기본 ON · =0 이면 종전 동작 100% 복귀). INTENT_GUARD_V1=0 이면 함께 꺼진다.
IMPLICIT_RO_V1 = os.environ.get('SKILL_ROUTER_IMPLICIT_RO_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')
WRITE_GATE_V1 = os.environ.get('SKILL_ROUTER_WRITE_GATE_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')
# 261231 SLOT2 G29: 'A ↔ B 비교/대조' 일반 구문이면 cross-domain(도메인 교차) 후보에 가산점(문장 하드코딩 0).
# 1초 롤백 ENV 스위치: SKILL_ROUTER_CROSS_COMPARE_V1=0 → 종전과 100% 동일.
CROSS_COMPARE_V1 = os.environ.get('SKILL_ROUTER_CROSS_COMPARE_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')
_CROSS_COMPARE_PATTERNS = (
    r'(?:이랑|랑|와|과)\s*(?:비교|대조|대비)',                                      # '—이랑 비교/대조/대비' (앞 대상과 견주기)
    r'(?:이랑|랑|와|과)\s*[가-힣A-Za-z0-9]+\s*(?:을|를)?\s*(?:비교|대조|대비)',      # 'A와 B 비교/대조/대비'
    r'(?<![A-Za-z])vs\.?(?![A-Za-z])|↔|<->',                                        # 'A vs B' · 'A ↔ B'
    r'(?:이랑|랑|와|과)\s*[가-힣A-Za-z0-9]+\s*(?:의)?\s*(?:차이|차이점)',            # 'A와 B 차이(점)'
)
_CROSS_COMPARE_BONUS = 6


def _cross_compare_hit(text):
    """'A ↔ B 비교/대조' 일반 구문 감지 — 두 대상의 비교·대조 신호만 본다(문장 하드코딩 0)."""
    if not CROSS_COMPARE_V1:
        return False
    t = str(text or '')
    return any(re.search(p, t, re.I) for p in _CROSS_COMPARE_PATTERNS)


def _entry_bonus(name, text):
    """교차 비교 구문일 때만 cross-domain 후보에 가산점(다른 스킬은 0)."""
    if str(name or '') == 'cross-domain' and _cross_compare_hit(text):
        return _CROSS_COMPARE_BONUS
    return 0

# 옛 WIRE4 확장 키워드(이제 13기둥 중 알맞은 기둥으로 보낸다). SKILL_WIRE4_V1=0 이면 OFF.
# 261231 BLIND50-FIX P1-2: 큐 신호(대기열·큐·티켓)와 드라이브가 같이 나올 때 큐 기둥 우선 판정용.
_QUEUE_PRIORITY_RE = re.compile(r'대기열|큐|티켓')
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


# ══════════════ 2027-01-02 270102-132: 작업 입구 환류 03·07 ══════════════
#  작업 입구(claim→skill_router --json/--plan/--match)에서
#   03) 기존 부품(auto_asset_index.tsv) 강제검색 결과(entry_parts)와 활용 영수증 1줄 자동 기록
#   07) kg.db hive_lessons 교훈 자동조회(entry_lessons) → 매칭 교훈 reuse_count 1회 누적(결과 축적)
#  을 라우팅 결과에 붙인다. 모든 실패는 삼켜 라우팅을 막지 않는다(fail-open).
#  1초 롤백: SKILL_ROUTER_ENTRY_FEEDBACK_V1=0 → 반환 100% 종전과 동일.
ENTRY_FEEDBACK_V1 = os.environ.get('SKILL_ROUTER_ENTRY_FEEDBACK_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')
ENTRY_PARTS_TOP = 3
ENTRY_LESSONS_TOP = 2
ENTRY_RECEIPT_PATH = os.environ.get('SKILL_ROUTER_ENTRY_RECEIPT') or os.path.expanduser('~/.hermes/state/skill_router_entry_receipts.jsonl')
ENTRY_ASSET_TSV = os.environ.get('MAP_AUTO_INDEX_TSV') or os.path.expanduser('~/.hermes/data/auto_asset_index.tsv')
ENTRY_KG_DB = os.environ.get('SKILL_ROUTER_ENTRY_KG_DB') or os.path.expanduser('~/.hermes/data/kg.db')
_ENTRY_STOP = frozenset(('the', 'and', 'for', 'with', 'python3', 'home', 'fred9303', 'hermes', 'scripts', 'script',
                         'ticket', 'python', 'json', 'http', 'https', 'com', 'true', 'false', 'none',
                         '2027', '2026', '20270102', '012', '02', '01', '03', '07'))
_ENTRY_CACHE = {}


def _entry_module(name):
    """기존 부품 모듈을 경로에서 지연 로드(새 코어·새 DB 0)."""
    import importlib.util
    p = os.path.join(HERE, name + '.py')
    if not os.path.isfile(p):
        return None
    try:
        mtime = os.stat(p).st_mtime_ns
    except OSError:
        return None
    key = 'mod:' + name
    c = _ENTRY_CACHE.get(key)
    if c and c[0] == mtime:
        return c[1]
    try:
        spec = importlib.util.spec_from_file_location('_sr_entry_' + name, p)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception:
        return None
    _ENTRY_CACHE[key] = (mtime, mod)
    return mod


def _entry_keywords(text, limit=12):
    """부품 검색 토큰: 파일명·식별자(영문·._-)를 우선하고 한글 낱말을 보탠다."""
    ascii_toks, ko_toks = [], []
    for w in re.findall(r'[0-9A-Za-z가-힣][0-9A-Za-z가-힣_.-]{1,}', str(text or '')):
        w = w.strip('._-').lower()
        if len(w) < 2 or w in _ENTRY_STOP:
            continue
        if w.isdigit() and len(w) < 4:
            continue
        if re.fullmatch(r'[0-9a-z_.-]+', w):
            if '.' in w or '_' in w or len(w) >= 5:
                ascii_toks.append(w)
            else:
                ko_toks.append(w)
        else:
            ko_toks.append(w)
    out = []
    for w in ascii_toks + ko_toks:
        if w not in out:
            out.append(w)
        if len(out) >= limit:
            break
    return out


def _entry_parts(text):
    """03: 기존 부품(auto_asset_index.tsv) 강제검색 — 상위 후보·색인 해시."""
    out = {'hits': 0, 'top': [], 'source': 'auto_asset_index', 'keywords': [], 'index_sha8': '', 'rows': 0}
    ml = _entry_module('map_lookup')
    rows = None
    if ml is not None:
        try:
            rows = ml.load_rows(ENTRY_ASSET_TSV)
        except Exception:
            rows = None
    if not rows:
        return out
    import hashlib as _hl
    try:
        out['index_sha8'] = _hl.sha256(open(ENTRY_ASSET_TSV, 'rb').read()).hexdigest()[:8]
    except OSError:
        pass
    kws = _entry_keywords(text)
    out['keywords'] = kws
    out['rows'] = len(rows)
    if not kws:
        return out
    top, seen = [], set()
    for r in rows:
        nm = str(r.get('name') or '')
        hay = ' '.join(str(r.get(c) or '') for c in ('status', 'kind', 'name', 'path', 'note')).lower()
        sc = 0
        for k in kws:
            if k in hay:
                if k in nm.lower():
                    sc += 5 if ('.' in k or '_' in k) else 3
                else:
                    sc += 1
        if sc and str(r.get('status') or '') == 'WIRED':
            sc += 2
        if sc <= 0:
            continue
        key = nm + '|' + str(r.get('path') or '')
        if key in seen:
            continue
        seen.add(key)
        top.append({'name': nm, 'path': str(r.get('path') or ''), 'status': str(r.get('status') or ''),
                    'kind': str(r.get('kind') or ''), 'score': sc})
    top.sort(key=lambda x: (-x['score'], x['name']))
    out['top'] = top[:ENTRY_PARTS_TOP]
    out['hits'] = len(out['top'])
    return out


def _entry_lessons(text):
    """07: kg.db hive_lessons 교훈 자동조회 → 매칭 교훈 reuse_count 1회 누적."""
    out = {'hits': 0, 'top': [], 'source': 'kg.db:hive_lessons', 'reuse_counted': []}
    lr = _entry_module('lesson_reuse_0tok')
    if lr is None or not os.path.isfile(ENTRY_KG_DB):
        return out
    try:
        if not lr.flag_enabled():
            out['skipped'] = 'LESSON_REUSE_0TOK=0'
            return out
        got = lr.match_lessons(ENTRY_KG_DB, query_text=str(text or '')[:800], limit=ENTRY_LESSONS_TOP)
    except Exception:
        return out
    import hashlib as _hl
    qh = _hl.sha1(re.sub(r'\s+', ' ', str(text or '')[:800]).strip().encode('utf-8', 'ignore')).hexdigest()[:16]
    top = []
    for m in (got or []):
        try:
            lid = int(m.get('id') or 0)
        except Exception:
            continue
        top.append({'id': lid, 'scope': str(m.get('scope') or ''),
                    'symptom': str(m.get('symptom') or '')[:160], 'fix': str(m.get('fix') or '')[:200],
                    'score': m.get('score')})
        try:
            r = lr.apply_reuse(ENTRY_KG_DB, lid, 'entry:%s:%s' % (qh, lid))
            if isinstance(r, dict) and r.get('ok') and not r.get('duplicate'):
                out['reuse_counted'].append(lid)
        except Exception:
            pass
    out['hits'] = len(top)
    out['top'] = top
    return out


def _entry_receipt_dup(rec, path=None):
    """직전 영수증과 같은 사건(q·부품·교훈)이면 중복으로 본다(동일 작업 2회 호출 시 중복 기록 0)."""
    path = path or ENTRY_RECEIPT_PATH
    try:
        with open(path, 'rb') as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 4000))
            tail = fh.read().decode('utf-8', 'ignore').splitlines()
        if not tail:
            return False
        last = json.loads(tail[-1])
        return (last.get('q_sha1') == rec.get('q_sha1') and last.get('parts_top') == rec.get('parts_top')
                and last.get('lesson_ids') == rec.get('lesson_ids'))
    except Exception:
        return False


def _entry_feedback(text, result, mode='route'):
    """작업 입구 환류: 기존 부품 강제검색(03) + kg.db 교훈 자동조회(07) 결과를 붙이고 영수증 1줄 기록."""
    if not ENTRY_FEEDBACK_V1 or not isinstance(result, dict):
        return result
    if result.get('blocked') or result.get('error'):
        return result
    try:
        import time as _t
        import hashlib as _hl
        t0 = _t.monotonic()
        parts = _entry_parts(text)
        lessons = _entry_lessons(text)
        rec = {'ts': _t.strftime('%Y-%m-%dT%H:%M:%S+09:00'), 'mode': mode,
               'q_sha1': _hl.sha1(str(text or '')[:800].encode('utf-8', 'ignore')).hexdigest()[:16],
               'keywords': parts.get('keywords', []), 'parts_hits': parts.get('hits', 0),
               'parts_top': [x.get('name') for x in (parts.get('top') or [])][:3],
               'top_path': (parts.get('top') or [{}])[0].get('path', '') if parts.get('top') else '',
               'index_sha8': parts.get('index_sha8', ''), 'rows': parts.get('rows', 0),
               'lessons_hits': lessons.get('hits', 0),
               'lesson_ids': [x.get('id') for x in (lessons.get('top') or [])],
               'reuse_counted': lessons.get('reuse_counted', []),
               'ms': round((_t.monotonic() - t0) * 1000, 1)}
        dup = _entry_receipt_dup(rec)
        rec['duplicate'] = bool(dup)
        written = False
        if not dup:
            try:
                d = os.path.dirname(ENTRY_RECEIPT_PATH)
                if d:
                    os.makedirs(d, exist_ok=True)
                with open(ENTRY_RECEIPT_PATH, 'a', encoding='utf-8') as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + '\n')
                written = True
            except OSError:
                pass
        result['entry_parts'] = {'hits': parts.get('hits', 0), 'top': parts.get('top', []),
                                 'source': parts.get('source'), 'index_sha8': parts.get('index_sha8', '')}
        result['entry_lessons'] = {'hits': lessons.get('hits', 0), 'top': lessons.get('top', []),
                                   'source': lessons.get('source')}
        extra = []
        if rec['parts_hits']:
            extra.append('기존 부품 후보 %d(%s)' % (rec['parts_hits'], os.path.basename(str(rec['top_path'] or ''))))
        if rec['lessons_hits']:
            extra.append('kg.db 교훈 %d건' % rec['lessons_hits'])
        if extra:
            line = '입구 환류: ' + ' · '.join(extra) + ' — entry_parts/entry_lessons 참고'
            note = str(result.get('note') or '').rstrip()
            result['note'] = (note + '\n' + line) if note else line
        return result
    except Exception:
        return result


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


# 261230 SKILL_ROUTER_ALLOW_SATELLITES_V1(=0 1초 롤백): 공유 위성 5종(ELITE-14~18)을 라우팅 후보로 허용.
# 켜져 있어도 elite_skills 에 명시된 경로 또는 루트 바로 아래 <name>/SKILL.md(점·밑줄 시작 제외)만 통과.
# 절대경로·'..'·not_skill_md·exclude_dirs·EXCLUDE_PREFIX 검사는 100% 그대로 유지한다. 본문은 읽지 않는다.
ALLOW_SATELLITES_V1 = os.environ.get('SKILL_ROUTER_ALLOW_SATELLITES_V1', '1') != '0'


def _elite_path_set(d=None):
    """elite_skills 에 명시된 상대 경로 집합(공유 위성 허용 판정 전용 · SKILL.md 본문 로딩 없음)."""
    d = d or _load_map() or {}
    return {str(p.get('path') or '').replace('\\', '/')
            for p in (d.get('elite_skills') or []) if p.get('path')}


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
    ex = _exclude_set(d)
    for p in parts[:-1]:
        if p in ex:
            return 'excluded_dir:' + p
        for pref in EXCLUDE_PREFIX:
            if p.startswith(pref):
                return 'excluded_prefix:' + p
    if parts[0].startswith('core-') or (len(parts) == 2 and parts[0].endswith('-core')):
        return ''
    # 261230 SKILL_ROUTER_ALLOW_SATELLITES_V1: 안전 검사 뒤에서만 공유 위성을 통과시킨다(=0 이면 종전 not_core_pillar).
    if ALLOW_SATELLITES_V1 and (
            rel in _elite_path_set(d)
            or (len(parts) == 2 and parts[1] == 'SKILL.md'
                and not parts[0].startswith('.') and not parts[0].startswith('_'))):
        return ''
    return 'not_core_pillar'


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


# ---------- 261230 SKILL_ROUTER_SKIP_STUBS_V1: 포인터 껍데기 스킬 28개 활성 후보 스캔 제외 (delete=0) ----------
# 문제: ~/.hermes/skills/*/SKILL.md 49개 중 '(통합됨)' 스텁 27개 + '별칭 ->' 스텁 1개(design-core)가
#       후보로 잡히면 라우터가 정본이 아닌 껍데기 경로를 돌려준다(실측: '5why 원인분석'->5why-root-cause 스텁,
#       '투자 차트 분석'->chabun-trading-method 스텁).
# 해법: 껍데기면 후보에서 빼고, 껍데기가 가리키는 '정본 입구'(<hub>/SKILL.md)로 넘긴다(name=허브, 키워드는 합침).
#       파일은 절대 지우지 않는다(delete=0) · 스캔 수 49 -> 21.
# 롤백(1초): SKILL_ROUTER_SKIP_STUBS_V1=0 -> 종전처럼 껍데기 경로 그대로.
_SKIP_STUBS_ENV = 'SKILL_ROUTER_SKIP_STUBS_V1'
_STUB_MARKERS = ('(통합됨)', '별칭 ->', '별칭->')
_STUB_CANON_RE = re.compile(r'(?:skills/)?([A-Za-z0-9_.-]+)/SKILL\.md')


def _skip_stubs_on():
    return os.environ.get(_SKIP_STUBS_ENV, '1').strip().lower() not in ('0', 'false', 'off', 'no', '')


def _stub_info(path):
    """SKILL.md 이 포인터 껍데기면 (True, 정본 절대경로 또는 ''), 아니면 (False, '')."""
    try:
        with open(path, encoding='utf-8', errors='ignore') as fh:
            head = fh.read(1200)
    except OSError:
        return False, ''
    if not any(m in head for m in _STUB_MARKERS):
        return False, ''
    canon = ''
    for m in _STUB_CANON_RE.finditer(head):
        cand = os.path.join(SKILLS_ROOT, m.group(1), 'SKILL.md')
        if os.path.isfile(cand):
            canon = cand
            break
    return True, canon


def _entry_from_rel(rel, d=None, base=None):
    full = _allowed_rel(rel, d)
    if not full:
        return None
    e = dict(base or {})
    e['path'] = str(rel).replace('\\', '/')
    e['abs'] = full
    e.setdefault('name', os.path.basename(os.path.dirname(e['path'])))
    if _skip_stubs_on():
        stub, canon = _stub_info(full)
        if stub:
            if not canon:
                return None
            e['stub_redirect'] = e['path']
            e['abs'] = canon
            e['path'] = os.path.relpath(canon, SKILLS_ROOT).replace('\\', '/')
            e['name'] = os.path.basename(os.path.dirname(canon))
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

def _candidate_entries(d=None):
    """route()/match() 후보 = 기둥 + 정예. SKILL_ROUTER_SKIP_STUBS_V1=1 이면 껍데기는 정본 허브로 넘기고
    같은 정본(realpath)으로 모인 항목은 키워드를 합쳐 1개로 센다(껍데기 반환 0 · delete=0)."""
    raw = _pillar_entries(d) + _elite_entries(d)
    if not _skip_stubs_on():
        return raw
    out, by_real = [], {}
    for e in raw:
        key = os.path.realpath(e.get('abs') or '')
        tgt = by_real.get(key)
        if tgt is None:
            by_real[key] = e
            out.append(e)
            continue
        kws = list(tgt.get('keywords') or [])
        for k in (e.get('keywords') or []):
            if k not in kws:
                kws.append(k)
        tgt['keywords'] = kws
        merged = list(tgt.get('merged_from') or [])
        merged.append(e.get('name') or '')
        tgt['merged_from'] = merged
    return out


def scan_active_skills(*, exclude_stubs=None):
    """스킬 루트 바로 아래 SKILL.md 후보 스캔. SKILL_ROUTER_SKIP_STUBS_V1=1 이면 포인터 껍데기 제외(49 -> 21)."""
    rows = []
    try:
        for name in sorted(os.listdir(SKILLS_ROOT)):
            p = os.path.join(SKILLS_ROOT, name, 'SKILL.md')
            if os.path.isfile(p):
                rows.append((name, p))
    except OSError:
        return {'total': 0, 'active': 0, 'skipped_stubs': 0, 'active_names': [], 'skipped': []}
    if exclude_stubs is None:
        exclude_stubs = _skip_stubs_on()
    if not exclude_stubs:
        return {'total': len(rows), 'active': len(rows), 'skipped_stubs': 0,
                'active_names': [n for n, _ in rows], 'skipped': []}
    active, skipped = [], []
    for name, p in rows:
        stub, _canon = _stub_info(p)
        (skipped if stub else active).append(name)
    return {'total': len(rows), 'active': len(active), 'skipped_stubs': len(skipped),
            'active_names': active, 'skipped': skipped}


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
                # 261231 BLIND50-FIX P1-2 (근거: G44): '드라이브' 부스트가 있어도 대기열/큐/티켓 신호가 있으면 큐 기둥을 우선한다.
                if pillar == 'core-zero-token' and k == '드라이브' and _QUEUE_PRIORITY_RE.search(text or ''):
                    continue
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
        score += _entry_bonus(e.get('name'), text)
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
    entries = _candidate_entries(d)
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
    entries = _candidate_entries(d)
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
        score += _entry_bonus(e.get('name'), text)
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


# ══════════════════ 261230 3단계 다중 조합: 레시피 우선 · next 연쇄 · 의도 가드 ══════════════════
#  1차 레시피 우선 검색(RECIPE_FIRST_V1) → 2차 다중 스킬 선택 + next 연쇄(COMBO_CHAIN_V1)
#  → 3차 읽기 전용/모호 의도 가드(INTENT_GUARD_V1). 새 DB·데몬·코어 0개, 레시피는 제목/요약만 메모리 캐싱.
#  기존 route()/match()/--json/--selftest 반환은 그대로 두고 --plan 이 이 계획을 돌려준다.
_RECIPE_CACHE = {}
_TOKEN_RE = re.compile(r'[0-9A-Za-z가-힣]+')
_KO_SUFFIXES = ('에서는', '에서도', '으로는', '에게는', '까지는', '에서', '에게', '으로', '까지', '부터',
                '처럼', '보다', '하고', '하며', '하여', '해서', '하면', '되는', '하는', '이랑',
                '은', '는', '이', '가', '을', '를', '의', '에', '로', '도', '만', '과', '와', '랑',
                '된', '할', '해', '요', '다', '면', '서')
_READ_ONLY_PATTERNS = (
    r'고치지는\s*말', r'고치지\s*말', r'고치면\s*안',
    r'수정하지\s*마', r'수정하지\s*말', r'수정\s*말고', r'수정\s*금지',
    r'변경하지\s*마', r'변경하지\s*말', r'변경\s*말고', r'바꾸지\s*마', r'바꾸지\s*말',
    r'건드리지\s*마', r'건드리지\s*말', r'손대지\s*말', r'손대지\s*마',
    r'실행하지\s*마', r'실행하지\s*말', r'실행\s*금지', r'배포하지\s*말',
    r'문제만\s*찾', r'문제점만', r'문제만\s*봐', r'문제만\s*확인',
    r'조회만', r'읽기\s*전용', r'읽기전용', r'read[\s\-_]*only',
    r'분석만', r'검토만', r'조사만', r'진단만',
    r'확인만\s*(?:해|하|하고|해서|원해|부탁)', r'보고만', r'올리지\s*말', r'알리지\s*말',
    # 261231 BLIND50-FIX P0-1 (근거: 독립 50문항 G37·G40): 어미 '마'·'원인만 분석'·'시뮬레이션만' 누락 보강.
    r'고치지는\s*마', r'고치지\s*마라', r'바꾸지\s*마라',
    r'(?:하지|쓰지|찍지|건드리지|손대지)\s*마(?!\s*[가-힣])',  # '하지 마.' '쓰지 마'
    r'원인만\s*(?:분석|찾|알려)', r'분석만\s*(?:해|하)',
    r'시뮬레이션\s*만', r'모의\s*(?:만|로)', r'리허설\s*만',
    r'보기만\s*(?:해|하)',
)
# 261231 BLIND50-FIX P1-3 (근거: G07·G17): 시뮬레이션/가상 검증 요청 — 운영 반영 없이 virtual-lab 후보만 제안.
_SIMULATE_PATTERNS = (
    r'샌드박스', r'시뮬레이션', r'리허설', r'연습실', r'모의\s*(?:실행|시험|만|로)',
)
# 261231 BLIND50-FIX2: 묵시적 read_only — 명시 금지 문구가 없어도 '쓰기 요청 신호가 없는 질문형 조회·보고/요약 요청'은
# read_only/write_allowed=false 로 본다. 문장 하드코딩 없이 일반 한국어 어형·어미만 쓴다.
#  · _WRITE_INTENT_PATTERNS: 상태를 바꾸는 요청(수정·생성·삭제·복원·배포·위임 등) — 하나라도 있으면 묵시 RO 를 켜지 않는다(안전 쪽).
#  · _INQUIRY_PATTERNS: 의문형 어미·질문 기호 + 알려/요약/브리핑/짚어/따져/뒷조사 같은 보고 요청.
#  · _FAILURE_CONTEXT_PATTERNS: 장애·실패 문의(대체 경로 조회) — 쓰기 요청이 없으면 조회로 본다.
_WRITE_INTENT_PATTERNS = (
    r'고쳐', r'고치(?:고|면|자|는|기)', r'수정(?:해|하|할|하고|해줘|좀)', r'바꿔', r'바꾸(?:고|면|자|어)',
    r'맞춰', r'맞추(?:고|면|어|자|라)', r'다듬', r'리테마', r'패치(?:해|하|할|해줘|하고)',
    r'적용(?:해|하|할|하고)', r'반영(?:해|하|할|하고)', r'배포(?:해|하|할|하고)', r'커밋', r'머지', r'푸시',
    r'만들(?:어|고|면|자)', r'생성(?:해|하|할)', r'작성(?:해|하|할)', r'저장(?:해|하|할)',
    r'삭제(?:해|하|할|하고)', r'지워', r'지우(?:고|면|자|어)', r'덮어', r'제거(?:해|하|할)',
    r'추가(?:해|하|할)', r'넣어', r'붙여', r'올려(?:줘|줄|둘|놔|서|야|달)', r'올려\s*둘', r'업로드(?:해|하|할)',
    r'전송(?:해|하|할)', r'발송(?:해|하|할)', r'보내(?:줘|줄|고)', r'설치(?:해|하|할)',
    r'세팅(?:해|하|할)', r'재시작(?:해|하|할)', r'실행(?:해|하|할)', r'돌려\s*줘',
    r'복원(?:해|하|할)', r'복구(?:해|하|할)', r'되돌려', r'되돌리(?:고|면|어|자)', r'살려', r'살릴', r'살리(?:고|면|어)',
    r'대기열(?:에|로)\s*(?:만\s*)?(?:올려|넣어|추가|등록)', r'티켓(?:을|으로)?\s*(?:만들|발행|생성|올려)',
    r'위임(?:해|하|할)', r'맡겨',
)
_INQUIRY_PATTERNS = (
    r'\?', r'왜', r'뭐(?:가|라|였|지|인|야|냐|를|든)', r'무엇', r'뭔', r'얼마나', r'얼마', r'몇',
    r'어디', r'언제', r'누구', r'어떻게', r'어느', r'어떤', r'어땠', r'어때',
    r'맞(?:음|는지|나요|을까|아)', r'아닌지', r'인지', r'건지', r'는지', r'던지', r'을까', r'ㄹ까', r'나요',
    r'남았', r'차이',
    r'알려', r'요약', r'브리핑', r'짚어', r'따져', r'보여(?:줘|주|달)', r'말해', r'설명',
    r'봐(?:줘|봐|주|라)', r'보자', r'볼까', r'까봐', r'떠봐', r'긁어', r'태클', r'뒷조사',
    r'컷해', r'핵심만', r'세\s*줄', r'결론만', r'알맹이만', r'한\s*입', r'간추려', r'한\s*줄로', r'궁금',
)
_FAILURE_CONTEXT_PATTERNS = (
    r'응답이?\s*(?:없|안|지연)', r'응답\s*없', r'안\s*(?:돼|되|됨|나와|나옴|먹|통)', r'못\s*(?:읽|열|함)',
    r'내려갔', r'내려간', r'다운(?:됐|됨|되어|된)', r'먹통', r'장애', r'실패', r'에러', r'오류',
    r'타임\s*아웃', r'타임아웃', r'timeout', r'(?<!\d)503(?!\d)', r'오락가락', r'깨졌', r'끊(?:겼|김|어)',
    r'빈\s*결과', r'권한\s*(?:에러|오류|없|거부|문제)', r'접근\s*(?:거부|불가)', r'permission\s*(?:denied|error)',
    r'우회\s*방법', r'대체\s*경로', r'폴백', r'fallback', r'failover', r'두\s*번\s*연속',
)
_AMBIGUOUS_PATTERNS = (
    r'답답', r'잘\s*됐던', r'잘됐던', r'예전처럼', r'전에\s*하던', r'전에\s*잘',
    r'없는\s*게\s*낫', r'없는게\s*낫', r'없어도\s*되지', r'그냥\s*없',
    r'또\s*처음부터', r'처음부터\s*(?:조사|시작|다시)', r'알아서\s*(?:잘\s*)?(?:해|좀|처리)',
    r'아무거나', r'대충', r'적당히', r'왜\s*이러는지\s*모르', r'뭐가\s*문제인지\s*모르',
    r'좀\s*이상한데', r'그거\s*그냥\s*해', r'어떻게\s*좀', r'잘\s*모르겠',
    # 261231 BLIND50-FIX2 (근거: G31·G34·G35): 대상·기준 없는 불평/추상 요구/결정 유예 표현 보강.
    r'왜\s*이러(?:지|는지|나)', r'이상해졌', r'전체적으로\s*(?:다\s*)?이상',
    r'허전(?:하고|해|한|하)', r'센스\s*있게', r'알아서\s*(?:[가-힣]+\s+){0,2}(?:정리|처리|해|좀)',
    r'할까\s*말까', r'그냥\s*진행할까',
)
# 261231 BLIND50-FIX2 (근거: G01): 쉼표(,) 단독은 접속사가 아니므로 complex 승격에서 제외한다.
# '~본/낸/온/간/든 다음' 같은 '–ㄴ 다음' 연결 어미도 포함한다(예: '상태 본 다음').
_CONNECTOR_RE = re.compile(r'[;·+]|(?:그리고|그\s*다음|한\s*다음|한다음|한\s*뒤|또는|(?:^|\s)및\s|(?:^|\s)이랑\s|하면서|다음으로|후에\s|뒤에\s|(?:본|낸|온|간|든|친)\s*다음)')
# next 연결선은 무조건 자동 실행이 아니라 조건부 후속 후보(conditional_next) — 조건 충족 때만 진행
_CONDITION_BY_SKILL = {
    'verify-before-done': 'on_pass', 'verify-core': 'on_fail', 'root-cause-core': 'on_fail',
    'backup-restore-drill': 'on_fail', 'archive-with-refcheck': 'on_pass', 'virtual-lab': 'on_pass',
    'devils-advocate': 'on_unclear', 'zero-token-core': 'on_fail', 'improve-loop-core': 'on_pass',
    'model-proxy-core': 'on_fail', 'systemd-operational-verification': 'on_pass',
    'systemd-service-recovery': 'on_fail', 'pickle-keyring-collab': 'on_unclear',
}
# 261231 BLIND50-FIX2 WRITE_GATE: 쓰기 스킬을 두 층으로 나눈다.
#  · 항상-쓰기(_WRITE_SKILL_NAMES · _WRITE_PILLARS): 읽기 전용 모드에서는 직접 후보에서도 차단(UI 수정·개선루프·보관이동 등).
#  · 조회겸용(_INQUIRY_USABLE_NAMES — queue-ticket-ops·backup-restore-drill): '대기열/백업 상태 조회'에 직접
#    키워드로 매칭될 때만 읽기 전용에서도 후보로 둔다. next 연쇄로는 어떤 모드에서도 자동 편입하지 않는다.
_WRITE_PILLARS = {'core-app-ui-design'}
_INQUIRY_USABLE_NAMES = {'queue-ticket-ops', 'backup-restore-drill'}
_WRITE_SKILL_NAMES = {
    'improve-loop-core', 'continuous_3pack_loop', 'ticket-file-lock-modular',
    'human-ui-design', 'shared_ui_recipes', 'archive-with-refcheck',
    'systemd-service-recovery', 'runtime-ssot-governance', 'youtube-textbook-delivery',
    'compound-cleanup-loop', 'core-relay-dod',
}
_NEXT_WRITE_GATE_NAMES = set(_WRITE_SKILL_NAMES) | _INQUIRY_USABLE_NAMES
_FALLBACK_RULES = (
    (r'프록시|503|타임아웃|타임\s*아웃|모델\s*라우팅|failover|폴백|fallback',
     '모델/프록시 실패 → llm_proxy 다음 우선순위 프로바이더로 failover, 전부 실패하면 0토큰 로컬(zero-token-core) 대체'),
    (r'NAS|나스|마운트|CIFS',
     'NAS/마운트 실패 → 로컬 캐시·스냅샷 경로로 대체하고 NAS는 재시도 1회 후 보류 기록'),
    (r'백업|복구|복원|재해|DR',
     '백업/복구 실패 → 같은 백업 1회 재시도 후 백업 영수증 확인, 복원은 격리 경로에서 먼저 시험(virtual-lab)'),
    (r'라우터|스킬|매칭|추천|router',
     '스킬 매칭 실패 → `skill_router.py --match "<낱말>"` 재질의, 그래도 0건이면 zero-token-core fallback'),
    (r'제미나이|코덱스|gemini|codex|LLM|AI\b',
     'AI 호출 실패 → 무료 LLM 라운드로빈·제미나이_함/코덱스_함 대체 경로 또는 0토큰 로컬 처리로 전환'),
    (r'유튜브|텔레그램|수집|크롤링|크롤',
     '수집 실패 → 0토큰 캐시로 1회 재시도, 쿠키 만료·레이트리밋이면 보류 기록 후 다음 주기 백필'),
    (r'검증|검수|테스트|시험',
     '검증 실패 → ENV=0 으로 즉시 롤백하고 실패 로그를 root-cause-core(근본원인)로 넘김'),
    (r'티켓|큐|대기열|위임',
     '큐/티켓 실패 → 보드 잠금 충돌이면 30초 후 1회 재시도, 실패하면 보류 사유 기록 후 다음 주기 위임'),
    # 261231 BLIND50-FIX2 (근거: G43·G45): 검색/조회 장애·권한 오류의 안전한 대체 조회 규칙.
    (r'검색[^.\n]{0,25}(?:내려|다운|먹통|죽|실패|안\s*되|오류|에러|장애)|빈\s*결과|검색\s*서버|조회(?:가|를)?\s*(?:못|실패|안\s*되)',
     '검색/조회 실패 → 빈 결과로 끝내지 말고 대체 조회 경로(로컬 캐시·grep·다른 엔드포인트)로 1회 재조회 후 보류 기록'),
    (r'권한\s*(?:에러|오류|없|거부|문제)|접근\s*(?:거부|불가|에러)|permission\s*(?:denied|error)|못\s*읽|읽을\s*수\s*없',
     '권한 오류 → 우회 공격·권한 변경 금지, 읽기 전용 대체 경로(정본 권한 점검·사용자 직접 확인 명령 1줄) 안내 후 종료'),
)


def _recipe_from_row(r, source):
    """레시피 1건 → 경량 캐시 레코드(제목/요약만 · 본문·스크립트 로딩 없음)."""
    rid = str(r.get('recipe_id') or '').strip()
    if not rid:
        return None
    return {'recipe_id': rid, 'title': str(r.get('title_ko') or ''),
            'pillar': str(r.get('skill_domain') or r.get('core_pillar') or ''),
            'status': str(r.get('status') or ''), 'promotion': str(r.get('promotion') or ''),
            'summary': str(r.get('zero_token_prestep') or '')[:160],
            'ref': str(r.get('golden_example_ref') or ''), 'source': source}


def _load_verified_recipes():
    """검증(active·golden_top6) 레시피만 메모리 내 경량 캐싱한다(새 DB 0 · SKILL.md 본문 0)."""
    if 'rows' in _RECIPE_CACHE:
        return _RECIPE_CACHE['rows']
    rows, seen = [], set()
    pats = (os.path.join(RECIPES_DIR, 'SUPPORT_RECIPES_100_B*.json'),
            os.path.join(RECIPES_DIR, 'hq_exec', 'EXEC_RECIPES_50_*.json'),
            os.path.join(RECIPES_DIR, 'hq_exec', 'HQ_RECIPES_50_*.json'))
    for pat in pats:
        for fp in sorted(glob.glob(pat)):
            try:
                with open(fp, encoding='utf-8') as fh:
                    arr = json.load(fh)
            except Exception:
                continue
            if not isinstance(arr, list):
                continue
            for r in arr:
                if not isinstance(r, dict):
                    continue
                if str(r.get('status') or '').lower() != 'active' and not r.get('promotion'):
                    continue
                rec = _recipe_from_row(r, os.path.basename(fp))
                if rec and rec['recipe_id'] not in seen:
                    seen.add(rec['recipe_id'])
                    rows.append(rec)
    _RECIPE_CACHE['rows'] = rows
    return rows


def _plan_token_variants(tok):
    out = {tok}
    for suf in _KO_SUFFIXES:
        if tok.endswith(suf) and len(tok) - len(suf) >= 2:
            out.add(tok[:-len(suf)])
    return out


# 261231 BLIND50-FIX P1-1 (근거: 독립 50문항 레시피 오탐 14문항/21건, 적합 0건):
# 제목·요약의 흔한 일반명사 하나만 겹쳐도 후보가 되던 단순 토큰 겹침을 차단한다.
# 불용어는 토큰 매칭에서 빼고, '서로 다른 매칭 토큰 ≥2' 이고 'score ≥6' 인 레시피만 후보로 남긴다.
_RECIPE_STOPWORDS = frozenset((
    '파일', '정리', '대기열', '원인', '확인', '상태', '점검', '작업', '문제', '비교', '처리', '자동',
    '실행', '검증', '기록', '관리', '조회', '보고', '결과', '변경', '목록', '추출', '전달', '위치', '기준',
    '차이', '경우', '기능', '기반', '최근', '사용', '포함', '다음', '화면', '표시', '데이터', '항목',
))
_RECIPE_MIN_DISTINCT = 2
_RECIPE_MIN_SCORE = 6


def _match_recipes(text, limit=2):
    """1차 레시피 우선 검색 — 검증된 레시피 제목/요약과 겹치는 후보 Top 2(RECIPE_FIRST_V1=0 이면 []).
    P1-1: 불용어 제외 + 서로 다른 매칭 토큰 ≥2 + score ≥6 (요약 가산은 제목의 절반 이하)."""
    if not RECIPE_FIRST_V1:
        return []
    rows = _load_verified_recipes()
    if not rows:
        return []
    t = str(text or '')
    toks = [x for x in dict.fromkeys(_TOKEN_RE.findall(t.lower())) if len(x) >= 2][:60]
    if not toks:
        return []
    hits = []
    for r in rows:
        title = (r.get('title') or '').lower()
        summary = (r.get('summary') or '').lower()
        score = 0
        matched = set()
        for tk in toks:
            for v in sorted(_plan_token_variants(tk), key=len, reverse=True):
                if len(v) >= 2 and v in _RECIPE_STOPWORDS:
                    continue
                if v in title:
                    score += max(2, len(v)) * 2
                    matched.add(v)
                    break
                if v in summary:
                    score += max(1, (len(v) - 1) // 2)
                    matched.add(v)
                    break
        if score >= _RECIPE_MIN_SCORE and len(matched) >= _RECIPE_MIN_DISTINCT:
            hits.append((score, r))
    hits.sort(key=lambda x: (-x[0], x[1]['recipe_id']))
    return [{'recipe_id': r['recipe_id'], 'title': r['title'], 'pillar': r['pillar'],
             'score': int(s), 'status': r['status'] or 'active', 'ref': r['ref']} for s, r in hits[:limit]]


def _has_write_intent(t):
    """상태를 바꾸는 요청 신호(수정·생성·삭제·복원·배포·위임 등)가 있는지."""
    return any(re.search(p, t, re.I) for p in _WRITE_INTENT_PATTERNS)


def _is_implicit_read_only(t):
    """명시 금지 문구 없는 질문형 조회·보고/요약 요청, 또는 쓰기 없는 장애 대체 조회인지."""
    t = str(t or '').strip()
    if not t or _looks_like_chat(t):
        return False
    if _has_write_intent(t):
        return False
    if any(re.search(p, t, re.I) for p in _INQUIRY_PATTERNS):
        return True
    if any(re.search(p, t, re.I) for p in _FAILURE_CONTEXT_PATTERNS):
        return True
    return False


def _detect_intent(text):
    """3차 의도 가드 — 읽기 전용/실행 금지(read_only) · 모호한 요청(ambiguous)을 판별한다."""
    t = str(text or '')
    res = {'mode': 'normal', 'write_allowed': True, 'needs_llm_or_clarify': False,
           'guard': 'off', 'warnings': [], 'source': 'none'}
    if not INTENT_GUARD_V1:
        return res
    res['guard'] = 'on'
    ro = [p for p in _READ_ONLY_PATTERNS if re.search(p, t, re.I)]
    if ro:
        res['mode'] = 'read_only'
        res['write_allowed'] = False
        res['source'] = 'explicit'
        res['warnings'].append('읽기 전용 모드: 수정·실행계 스킬 자동 차단(write_allowed=False)')
        return res
    sim = [p for p in _SIMULATE_PATTERNS if re.search(p, t, re.I)]
    if sim:
        res['mode'] = 'simulate'
        res['write_allowed'] = False
        res['source'] = 'simulate'
        res['warnings'].append('시뮬레이션 모드: 운영 반영 없이 가상 검증(virtual-lab) 후보만 제안(write_allowed=False)')
        return res
    am = [p for p in _AMBIGUOUS_PATTERNS if re.search(p, t, re.I)]
    if am:
        res['mode'] = 'ambiguous'
        res['needs_llm_or_clarify'] = True
        res['source'] = 'ambiguous'
        res['warnings'].append('모호한 요청: 과잉 스킬 호출 금지 — LLM 판단 또는 사용자 확인 1회 필요')
        return res
    if IMPLICIT_RO_V1 and _is_implicit_read_only(t):
        res['mode'] = 'read_only'
        res['write_allowed'] = False
        res['source'] = 'implicit'
        res['warnings'].append('읽기 전용(묵시): 쓰기 요청 신호 없는 질문·조회·보고 요청 — 쓰기 스킬 차단(write_allowed=False)')
    return res


def _is_write_skill(e):
    """next 연쇄 자동 편입 금지 게이트 대상(항상-쓰기 + 조회겸용 queue/backup)."""
    name = str(e.get('name') or '')
    pillar = str(e.get('pillar') or '')
    return name in _NEXT_WRITE_GATE_NAMES or pillar in _WRITE_PILLARS


def _is_hard_write_skill(e):
    """항상-쓰기 스킬(읽기 전용 모드에서 직접 후보로도 차단 — 조회겸용 queue/backup 제외)."""
    name = str(e.get('name') or '')
    pillar = str(e.get('pillar') or '')
    return name in _WRITE_SKILL_NAMES or pillar in _WRITE_PILLARS


def _resolve_skill_ref(ref, entries):
    """next 참조(core-.../name 또는 위성 이름)를 후보 항목으로 해석한다(스텁 리다이렉트·merged_from 포함)."""
    r = str(ref or '').strip().strip('/')
    if not r:
        return None
    cand = r + '/SKILL.md'
    tail = r.split('/')[-1]
    for e in entries:
        if str(e.get('path') or '') in (cand, r) or str(e.get('stub_redirect') or '') == cand:
            return e
    for e in entries:
        if e.get('name') == tail or tail in (e.get('merged_from') or []):
            return e
    return None


def _step_from_entry(e, score, reason, group):
    return {'skill': e.get('name') or os.path.basename(os.path.dirname(str(e.get('path') or ''))),
            'path': e.get('abs') or '', 'pillar': e.get('pillar') or '',
            'score': int(score or 0), 'reason': reason,
            'read_only_ok': not _is_hard_write_skill(e), 'parallel_group': int(group),
            'conditional': False, 'condition': None, 'from_skill': None}


def _condition_for(skill):
    return _CONDITION_BY_SKILL.get(str(skill or ''), 'on_unclear')


# 261231 BLIND50-FIX2: 요약·문체 같은 '형식 후처리' 스킬은 분석 스킬을 밀어내지 않는다(같은 점수면 뒤로 정렬).
_FORMAT_SKILL_NAMES = {'korean-write-core'}


def _plan_scored(text, entries):
    """match() 와 같은 키워드·해시태그·WIRE4 점수(기존 match() 반환은 건드리지 않는다)."""
    low = (text or '').lower()
    boost = _wire4_boost(text, entries)
    scored = []
    for i, e in enumerate(entries):
        score = 0
        for k in (e.get('keywords') or []):
            if k in text or (k.isascii() and k.lower() in low):
                score += max(1, len(k))
        score += boost.get(e.get('pillar'), 0)
        score += _entry_bonus(e.get('name'), text)
        labels = (e.get('tag'), e.get('id'))
        if SKILL_ROUTER_HASH_FIX_V1:
            _hash_hit = any(isinstance(label, str) and label.strip() and
                            re.search(r'(?<![\w#])#' + re.escape(label.strip()) + r'(?![\w.-])', text)
                            for label in labels)
        else:
            _hash_hit = ('#' + str(e.get('tag') or '')) in text or ('#' + str(e.get('id') or '')) in text
        if _hash_hit:
            score += 50
        if score:
            scored.append((score, i, e))
    scored.sort(key=lambda s: (-s[0], 1 if (s[2].get('name') in _FORMAT_SKILL_NAMES) else 0, s[1]))
    return scored


def _classify_complexity(text, scored):
    """고정 상한 확대 대신 복잡도별 동적 상한: 단순 0~1 · 일반 1~3 · 복합 3~6 · 대규모 확장(최대 12)."""
    t = str(text or '')
    high = [s for s in scored if s[0] >= 4]
    large_sig = bool(re.search(r'전수|전체\s*스캔|대규모|일괄|전부|모두|릴레이|총동원|전체적으로', t))
    if len(high) >= 5 or (large_sig and len(high) >= 3):
        return 'large', min(12, max(6, len(high) + 4))
    if _CONNECTOR_RE.search(t) or (len(high) >= 2 and high[1][0] >= high[0][0] * 0.4):
        return 'complex', 6
    if len(scored) >= 2:
        return 'normal', 3
    return 'simple', 1


def _build_plan_steps(text, d, intent):
    """(steps, complexity, step_budget, stop_condition) — 복잡도별 동적 상한 + 조건부 후속 후보."""
    entries = _candidate_entries(d)
    scored = _plan_scored(text, entries)
    mode = intent.get('mode')
    if WRITE_GATE_V1 and mode == 'read_only':
        # 261231 WRITE_GATE: 읽기 전용에서는 항상-쓰기 스킬을 직접 후보에서도 제외한다.
        # (조회겸용 queue-ticket-ops·backup-restore-drill 은 직접 키워드 매칭일 때만 남는다)
        scored = [s for s in scored if not _is_hard_write_skill(s[2])]
    if not COMBO_CHAIN_V1:
        cap = int(d.get('max_match') or MAX_MATCH)
        steps = [_step_from_entry(e, s, '직접 매칭(점수 %d)' % s, 1) for s, i, e in scored[:cap]]
        stop = ('combo_chain_off — 기존 --match 상한 %d 동작' % cap) if steps else '키워드 매칭 0건 — 추가 호출 생략'
        return steps, 'legacy', cap, stop
    if intent.get('mode') == 'ambiguous':
        steps = []
        if scored and scored[0][0] >= 6:
            s, i, e = scored[0]
            steps.append(_step_from_entry(e, s, '부분 매칭(점수 %d) — 확인 후 진행' % s, 1))
        return steps, 'ambiguous', 1, '모호 요청 — LLM 판단 또는 사용자 확인 1회 후 종료(과잉 호출 금지)'
    if not scored:
        return [], 'none', 0, '키워드 매칭 0건 — 추가 스킬 호출 생략(사용자 확인 필요)'
    if intent.get('mode') == 'simulate':
        # 261231 BLIND50-FIX P1-3: 시뮬레이션 요청은 운영 반영 없이 virtual-lab 후보 1건만 제안한다.
        vl = _resolve_skill_ref('virtual-lab', entries)
        if vl is not None:
            hit = next((s for s, i, e in scored if (e.get('name') or '') == 'virtual-lab'), 0)
            steps = [_step_from_entry(vl, hit, '시뮬레이션 후보 — 가상 검증(virtual-lab)만 확인', 1)]
            return steps, 'simple', 1, '시뮬레이션 모드 — 운영 반영·쓰기 금지, 가상 검증 후보(virtual-lab)만 확인 후 종료'
        return [], 'none', 0, '시뮬레이션 모드 — virtual-lab 후보 없음, 쓰기 호출 생략'
    if mode == 'read_only' and not WRITE_GATE_V1:
        # 종전 동작(롤백 스위치 OFF): 상위 후보(최대 3)만 모으고 plan() 이 쓰기·실행계 스킬을 차단·기록한다(연쇄 확장 없음)
        steps = [_step_from_entry(e, s, '직접 매칭(점수 %d)' % s, 1) for s, i, e in scored[:3]]
        return steps, 'normal', 3, '읽기 전용 — 쓰기·실행계 스킬 차단 후 조회·분석 결과 보고로 종료'
    level, budget = _classify_complexity(text, scored)
    if level == 'simple':
        s, i, e = scored[0]
        return ([_step_from_entry(e, s, '직접 매칭(점수 %d)' % s, 1)], 'simple', budget,
                '단순 의도 — top1 실행 후 검증 결과로 종료(추가 연쇄 생략)')
    # 261231 BLIND50-FIX2: 일반(예산 3)에서도 직접 매칭 2개까지 후보로 두고, 복합·대규모는 직접 매칭을 먼저
    # 예산까지 채운 뒤 남는 예산이 있을 때만 next 연쇄로 채운다(직접 매칭 우선 — 연쇄가 직접 후보를 밀어내지 않게).
    direct_cap = 2 if level == 'normal' else budget
    steps, visited, queue = [], set(), []
    for s, i, e in scored[:direct_cap]:
        key = e.get('path') or e.get('name')
        if key in visited:
            continue
        visited.add(key)
        steps.append(_step_from_entry(e, s, '직접 매칭(점수 %d)' % s, 1))
        queue.append((e, 1))
    qi = 0
    while qi < len(queue) and len(steps) < budget:
        cur, depth = queue[qi]
        qi += 1
        if depth >= 3:
            continue
        for nref in (cur.get('next') or []):
            if len(steps) >= budget:
                break
            ne = _resolve_skill_ref(nref, entries)
            if ne is None:
                continue
            if WRITE_GATE_V1 and _is_write_skill(ne):
                continue  # 261231 WRITE_GATE: 쓰기 스킬은 next 연쇄로 자동 편입하지 않는다(직접 키워드 매칭만)
            nkey = ne.get('path') or ne.get('name')
            if nkey in visited:
                continue  # 순환 호출(A→B→A) 0건 강제
            visited.add(nkey)
            st = _step_from_entry(ne, 0, 'next:%s→%s' % (cur.get('name'), ne.get('name')), depth + 1)
            st['conditional'] = True  # next 엣지는 무조건 자동 실행이 아닌 조건부 후속 후보
            st['condition'] = _condition_for(st.get('skill'))
            st['from_skill'] = cur.get('name')
            steps.append(st)
            queue.append((ne, depth + 1))
    if level == 'normal':
        stop = '일반 요청 — top1 실행 + 조건부 후속 후보(최대 %d단계)는 조건 충족 시에만 실행' % budget
    elif level == 'complex':
        stop = '복합 의도 — 최대 %d단계(직접 매칭 + 조건부 후속 후보), 조건 불충족·검증 통과·방문 스킬 재등장(순환 차단) 시 종료' % budget
    else:
        stop = '대규모 요청 — 동적 확장 최대 %d단계, 조건부 후속 후보는 조건 충족 시에만 실행, 순환 차단 시 종료' % budget
    return steps, level, budget, stop


def _fallback_hints(text, steps):
    """실패/대체 경로 힌트 — 실패 신호별 대체 경로 + 기본 1줄(항상 1건 이상)."""
    t = str(text or '')
    out = []
    for pat, hint in _FALLBACK_RULES:
        if re.search(pat, t, re.I) and hint not in out:
            out.append(hint)
    if steps:
        generic = '단계 실패 시 종료하지 말고 %s → 대체 경로 zero-token-core(0토큰) 또는 verify-before-done 재검증 1회' % (steps[0].get('skill') or '')
    else:
        generic = '매칭 실패 시 `skill_router.py --match` 재질의 → zero-token-core(0토큰) 대체 경로'
    if generic not in out:
        out.append(generic)
    return out[:5]


# 261231 BLIND50-FIX P1-3: 잡담(라우팅 대상 아님) 신호 — 0매칭 신뢰도에서 비잡담만 'none' 으로 표시한다.
_CHAT_HINT_RE = re.compile(
    r'(?:^|\s)(?:ㅋ{2,}|ㅎ{2,})(?:\s|$)|안녕|고마워|고맙|수고(?:했|했어)|고생(?:했|했어)|잠깐만|이따|부를게|굿[,\s]|왔냐')


def _looks_like_chat(text):
    t = str(text or '').strip()
    return bool(t) and bool(_CHAT_HINT_RE.search(t))


def _skill_router_l6_plan_guard_on():
    """261231 L6-SET2 design 02: 계획 검증(next 대상 존재·조건 값·DAG 순환) 관측.
    기본 OFF — SKILL_ROUTER_L6_PLAN_GUARD_V1=1 일 때만 켜진다(1초 롤백: =0)."""
    return os.environ.get('SKILL_ROUTER_L6_PLAN_GUARD_V1', '0').strip().lower() in ('1', 'true', 'on', 'yes')


def _l6_plan_validate(d, steps):
    """design 02 관측 검증: 미등록 next 참조·순환(A→B→A)·조건 값·단계 순서(부모가 앞) 검사.
    반환 {'valid': bool, 'would_block': bool, 'reasons': [...]} — 관측 전용(계획 자체는 막지 않는다)."""
    reasons = []
    try:
        entries = _candidate_entries(d)
        by_name = {}
        for e in entries:
            nm = str(e.get('name') or '')
            if nm:
                by_name.setdefault(nm, e)
        allowed = {'on_pass', 'on_fail', 'on_unclear'}
        seen_order = set()
        for st in steps or []:
            nm = str(st.get('skill') or '')
            if st.get('conditional'):
                if str(st.get('condition') or '') not in allowed:
                    reasons.append('bad_condition:%s=%s' % (nm, st.get('condition')))
                if st.get('from_skill') and st.get('from_skill') not in seen_order:
                    reasons.append('order:%s_before_%s' % (nm, st.get('from_skill')))
            seen_order.add(nm)
        # 미등록 next 참조 + 전체 next 그래프 순환 검사(단계에서 도달 가능한 것만)
        roots = [str(st.get('skill') or '') for st in (steps or [])]
        color = {}
        stack = []

        def _walk(nm):
            color[nm] = 1
            stack.append(nm)
            for ref in (by_name.get(nm, {}).get('next') or []):
                ne = _resolve_skill_ref(ref, entries)
                if ne is None:
                    reasons.append('unregistered_next:%s->%s' % (nm, ref))
                    continue
                nn = str(ne.get('name') or '')
                if color.get(nn) == 1:
                    reasons.append('cycle:%s' % '->'.join(stack[stack.index(nn):] + [nn]))
                elif color.get(nn) is None:
                    _walk(nn)
            stack.pop()
            color[nm] = 2

        for r in roots:
            if r and color.get(r) is None:
                _walk(r)
    except Exception as exc:  # noqa: BLE001 — 관측 실패는 계획을 막지 않는다
        return {'valid': False, 'would_block': False, 'error': type(exc).__name__, 'reasons': ['validate_error']}
    uniq = []
    for x in reasons:
        if x not in uniq:
            uniq.append(x)
    return {'valid': not uniq, 'would_block': bool(uniq), 'reasons': uniq[:10]}


def plan(text):
    """3단계 다중 조합 계획: 레시피 우선 → 다중 스킬 선택·next 연쇄 → 의도 가드."""
    raw = str(text or '')
    d = _load_map()
    if d is None:
        return {'query': raw[:200], 'mode': 'normal', 'write_allowed': True,
                'needs_llm_or_clarify': False, 'match_confidence': 'none', 'recipes': [], 'steps': [], 'blocked_skills': [],
                'warnings': [], 'fallback_hints': [], 'stop_condition': '스킬 맵 없음 — 라우팅 불가',
                'complexity': 'none', 'step_budget': 0, 'conditional_next': [],
                'enforce_at': 'executor', 'error': 'skill_map_missing'}
    intent = _detect_intent(raw)
    warnings = list(intent.get('warnings') or [])
    mode = intent.get('mode') or 'normal'
    # 261231 BLIND50-FIX2: 묵시 read_only 라도 최상위 직접 매칭이 항상-쓰기 스킬(UI 수정 등)이면
    # 읽기 전용으로 단정하지 않고 종전(normal)으로 둔다 — 수정 요청을 조회로 잘못 묶지 않기 위해서다.
    if mode == 'read_only' and intent.get('source') == 'implicit' and IMPLICIT_RO_V1:
        _top = _plan_scored(raw, _candidate_entries(d))
        if _top and _is_hard_write_skill(_top[0][2]):
            intent['mode'] = 'normal'
            intent['write_allowed'] = True
            intent['source'] = 'implicit_reverted'
            warnings = [w for w in warnings if not str(w).startswith('읽기 전용(묵시)')]
            mode = 'normal'
    recipes = _match_recipes(raw) if RECIPE_FIRST_V1 else []
    # 261231 BLIND50-FIX P0-2 (근거: G36~G39): 명시적 읽기 전용이면 레시피 후보를 노출하지 않는다.
    if mode == 'read_only' and intent.get('source') == 'explicit':
        recipes = []
    steps, level, budget, stop = _build_plan_steps(raw, d, intent)
    blocked = []
    read_only = mode == 'read_only'
    if read_only:
        kept = []
        for st in steps:
            if st.get('read_only_ok'):
                kept.append(st)
            else:
                blocked.append(st.get('skill'))
        steps = kept
        if blocked:
            warnings.append('읽기 전용 가드: 쓰기·실행계 스킬 차단 — ' + ', '.join(blocked))
            stop = '읽기 전용 — 쓰기·실행계 스킬 차단 후 조회·분석 결과 보고로 종료'
        elif steps:
            stop = '읽기 전용 — 허용된 분석 스킬만 실행 후 종료(write_allowed=False)'
        else:
            stop = '읽기 전용 — 추가 쓰기 호출 없이 조회 결과만 보고 후 종료'
        warnings.append('경계: 이 판정은 라우터 계획일 뿐 — 실제 쓰기 차단은 permission_gate와 실행기(executor)가 enforce_at에서 강제해야 한다')
    if recipes:
        warnings.append('검증된 레시피 우선 후보: ' + ', '.join(r['recipe_id'] for r in recipes))
    cond_next = [{'skill': st.get('skill'), 'from': st.get('from_skill'),
                  'condition': st.get('condition'), 'reason': st.get('reason'),
                  'parallel_group': st.get('parallel_group')}
                 for st in steps if st.get('conditional')]
    # 261231 BLIND50-FIX P1-3: 0매칭 신뢰도 필드 — 0매칭 비잡담이 조용히 normal/write_allowed=true 로 보이지 않게.
    if any(not st.get('conditional') for st in steps):
        match_conf = 'strong'
    elif steps:
        match_conf = 'weak'
    elif _looks_like_chat(raw):
        match_conf = 'chat'
    else:
        match_conf = 'none'
    out_plan = {'query': raw[:200], 'mode': mode,
                'write_allowed': bool(intent.get('write_allowed', True)),
                'needs_llm_or_clarify': bool(intent.get('needs_llm_or_clarify', False)),
                'match_confidence': match_conf,
                'enforce_at': 'permission_gate_and_executor' if (read_only or mode == 'simulate') else 'executor',
                'recipes': recipes, 'steps': steps, 'blocked_skills': blocked,
                'conditional_next': cond_next,
                'warnings': warnings, 'fallback_hints': _fallback_hints(raw, steps),
                'stop_condition': stop, 'complex': level in ('complex', 'large'),
                'complexity': level, 'step_budget': int(budget),
                'switches': {'recipe_first': RECIPE_FIRST_V1, 'combo_chain': COMBO_CHAIN_V1,
                             'intent_guard': INTENT_GUARD_V1, 'implicit_ro': IMPLICIT_RO_V1,
                             'write_gate': WRITE_GATE_V1, 'cross_compare': CROSS_COMPARE_V1}}
    if _skill_router_l6_plan_guard_on():
        _l6v = _l6_plan_validate(d, steps)
        out_plan['l6_plan'] = _l6v
        if not _l6v.get('valid'):
            out_plan['warnings'].append('L6 계획 검증(관측): ' + ', '.join(_l6v.get('reasons') or [])[:200])
            if _l6v.get('would_block'):
                out_plan['stop_condition'] = 'HOLD 후보(L6 계획 검증 실패) — ' + str(stop)
    return out_plan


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


def _warn_unrouted_skills(d):
    active = scan_active_skills(exclude_stubs=True)['active_names']
    routed_paths, routed_names = set(), set()
    wire_pillars = {pillar for keys, pillar in WIRE4_EXTRA if keys} if SKILL_WIRE4_V1 else set()
    for entry in _candidate_entries(d):
        keywords = entry.get('keywords') or []
        if (any(isinstance(key, str) and key.strip() for key in keywords)
                or entry.get('pillar') in wire_pillars
                or _entry_bonus(entry.get('name'), 'A vs B')):
            routed_paths.add(os.path.realpath(entry['abs']))
            routed_names.add(entry.get('name'))
    missing = [
        name for name in active
        if name not in routed_names
        and os.path.realpath(os.path.join(SKILLS_ROOT, name, 'SKILL.md')) not in routed_paths
    ]
    if missing:
        print('  WARN 스킬 라우팅 키워드 없음 %d/%d개: %s'
              % (len(missing), len(active), ', '.join(missing)))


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
    if d and os.environ.get('SKILL_ROUTER_COV_CHECK_V1', '1') != '0':
        _warn_unrouted_skills(d)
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
    if args and args[0] == '--plan':
        _rest = [a for a in args[1:] if a != '--json']
        _q = expand_slash_cmd(' '.join(_rest))
        print(json.dumps(_entry_feedback(_q, plan(_q), mode='plan'), ensure_ascii=False))
        return 0
    if args and args[0] == '--match':
        _rest = [a for a in args[1:] if a != '--json']
        res = _entry_feedback(' '.join(_rest), match(' '.join(_rest)), mode='match')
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
    if args and args[0] == '--scan-stats':
        res = scan_active_skills()
        if '--json' in args:
            print(json.dumps(res, ensure_ascii=False))
        else:
            print('스킬 후보 스캔: 전체 %d -> 활성 %d (껍데기 제외 %d · SKILL_ROUTER_SKIP_STUBS_V1=%s)'
                  % (res['total'], res['active'], res['skipped_stubs'], '1' if _skip_stubs_on() else '0'))
            for n in res['active_names']:
                print('  ' + n)
        return 0
    if args and args[0] == '--list':
        entries = _candidate_entries() if _skip_stubs_on() else _pillar_entries()
        print('# 검색용 정본 목록(%d개) — 통째로 읽지 않는다. 일에는 라우터가 고른 1~%d개만 읽는다.'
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
        print(json.dumps(_entry_feedback(text, route(text), mode='route'), ensure_ascii=False))
        return 0
    show(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())
