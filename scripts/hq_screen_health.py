#!/usr/bin/env python3
"""hq_screen_health — 화면별 최소 건강검진 (261214-31)

빈틈: 화면 주인을 정해 놨지만, 화면이 깨져도 지우님이 신고해야 티켓이 생긴다
(차트 신선도도 그렇게 뒤늦게 발견됐다). 이 검사기가 대신 본다.

화면마다 다섯 가지를 본다
  1) 200 응답            — urllib 로 직접 받아 본다
  2) 마지막 데이터 갱신    — 그 화면이 쓰는 data/*.json 의 mtime
  3) 화면 크기(넘침)       — 기준선 대비 급변(너무 작으면 렌더 깨짐, 너무 크면 중복 누적)
  4) 자바스크립트 오류 흔적 — 화면 본문(script·style 제외)에 오류 문구가 새어 나왔는지
  5) 응답 시간            — 3초 넘으면 느림으로 기록

이상이면 그 화면 주인에게 티켓을 자동 발주한다. 중복 방지 키 = 화면+증상.
정상이면 아무것도 만들지 않는다(티켓을 늘리지 않는다).

새 타이머는 만들지 않는다 — hq_check_all.py 의 5분 점검 묶음에 붙는다.

--browser 를 주면 playwright 로 실제 넘침(scrollWidth>innerWidth)과 콘솔 오류까지 본다.
기본값은 끔(5분마다 브라우저를 띄우면 N100 이 버티지 못한다).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from html.parser import HTMLParser

HOME = os.path.expanduser('~')
DASH = os.path.join(HOME, '.hermes', 'services', 'runtime', 'dashboard')
DATA = os.path.join(DASH, 'data')
QUEUE = '/home/fred9303/.hermes/local_queue/백로그_큐'
REGISTRY = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/team_registry.json'
STATE = os.path.join(HOME, '.hermes', 'hq', 'screen_health.json')
BOARD = os.path.join(HOME, '.hermes', 'scripts', 'queue_board.py')
BASE = 'http://127.0.0.1:8082'

# 261227 STUDY_V2_SCREEN_HEALTH_V1: 공부방 정본 /study-v2/ 검사(롤백 STUDY_V2_SCREEN_HEALTH_V1=0 → 옛 /study.html·/study-app 규칙).
def study_v2_health_on():
    return os.getenv('STUDY_V2_SCREEN_HEALTH_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no')

# 261228 MUSIC_HEALTH_MARKER_V1: music.html 이 SS+(Liquid Glass) 개편 뒤 옛 표지 'mw-style-base' 가
#   사라져 '구조깨짐(missing)' 오탐이 났다. 현재 정본 뼈대(<nav · mw-lg-ss-boot · display-settings.js · </html>)로 본다.
#   롤백: MUSIC_HEALTH_MARKER_V1=0 → 예전 표지(mw-style-base 포함) 그대로.
def music_health_marker_v1_on():
    return os.getenv('MUSIC_HEALTH_MARKER_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no')

# 화면 → (주소들, 신선도를 볼 데이터 파일들, 신선도 한도(시간))
# team_registry 의 screen_owners_draft 화면 이름과 이 표의 키를 맞춘다.
SCREENS = {
    '음악(music.html)': {
        'paths': ['/music.html'],
        'data': ['music_new_albums.json', 'chart_freshness.json'],
        'max_age_h': 48,
        # 261219-Q90-M1: music.html 이 모듈 분리(music_src/dist)로 693KB -> 73KB 가 되면서
        # 옛 baseline(693,319B) 대비 '화면축소' 오탐이 매번 났다. study/invest 와 같이
        # 바이트 비율 대신 뼈대 표지로 판정한다(실서버 73,891B 와 dist 정합 정상).
        # 261228 MUSIC_HEALTH_MARKER_V1: SS+ 개편으로 mw-style-base 가 없어져 정본 뼈대로 교체(롤백 MUSIC_HEALTH_MARKER_V1=0).
        'structure': {'/music.html': (['<nav', 'mw-lg-ss-boot', 'display-settings.js', '</html>']
                                      if music_health_marker_v1_on() else
                                      ['<nav', 'mw-style-base', 'display-settings.js', '</html>'])},
    },
    '투자(invest)': {
        'paths': ['/invest.html'],
        # 261218-9976: invest.html 이 이동 안내문/iframe 에서 독립 투자 앱(무한매수·VR 5.0)으로
        # 바뀌었다. 이동 목적지 검사를 끄고, 뼈대 표지로 화면 생존을 확인한다.
        'data': ['latest.json', 'overview.json', 'watchlist_snapshot.json'],
        'max_age_h': 48,
        'structure': {'/invest.html': ['<header', 'id="tabs"', 'id="view"',
                                       'id="bnav"', '</html>']},
    },
    '학습(study.html)': {
        'paths': (['/study-v2/'] if study_v2_health_on() else ['/study.html', '/study-app']),
        'data': ['study_planner.json', 'study_question_bank.json'],
        'max_age_h': 24 * 14,
        # 261219-946: 261219-917 내부망(127.0.0.1) PIN 자동통과 뒤 /study-app 이
        # 잠금페이지(2KB) 대신 본 화면(27KB)을 돌려줘 '화면비대' 오탐이 났다.
        # invest/collab 처럼 바이트 비율 대신 뼈대 표지로 판정한다(두 주소 모두).
        # 261227 STUDY_V2_SCREEN_HEALTH_V1: 공부방 정본 /study-v2/ (subject-switcher, SV2.boot) + 최소 크기(10000B)로 검사.
        # 옛 /study.html·/study-app 은 548B/622B 리다이렉트 스텁이고 옛 마커가 사라졌다.
        'structure': (
            {'/study-v2/': ['subject-switcher', 'SV2.boot', '</html>']}
            if study_v2_health_on() else {
                '/study.html': ['<header>', '<main>', 'id="view-home"', 'id="nav"', '</html>'],
                '/study-app': ['<header>', '<main>', 'id="view-home"', 'id="nav"', '</html>'],
            }
        ),
        'min_bytes': ({'/study-v2/': 10000} if study_v2_health_on() else {}),
    },
    '협업관제(collab)': {
        'paths': ['/collab.html'],
        'data': [],
        # 261214-57: queue_state.json 은 queue_board.py sync 를 손으로 부를 때만
        # 갱신되고 아무도 안 부른다(그래서 늘 3시간 초과로 잡혔다). 화면은 실제로
        # 이 폴더를 직접 읽어 그리므로, 폴더 안 최신 티켓 mtime 을 신선도 근거로 쓴다.
        'newest_in': [QUEUE],
        'max_age_h': 3,
        # 261214-215: collab.html 은 대화·티켓을 읽어 매번 다시 그리는 화면이다.
        # 261214-213(긴급도 3단계·새 쪽지) 기능이 들어오며 17KB→35KB 로 커졌는데
        # 바이트 비율로 재면 영원히 '비대' 오탐이 난다. team.html 과 같이 뼈대로 판정한다.
        'structure': {'/collab.html': ['<header>', 'id="tabs"', 'pane-home',
                                       '<footer', '</html>']},
    },
    '홈·팀보드(index/team)': {
        'paths': ['/index.html', '/team.html'],
        'data': ['home_snapshot.json'],
        'extra_mtime': [os.path.join(DASH, 'team.html')],
        'max_age_h': 3,
        # 261214-108: team.html 은 티켓 폴더를 읽어 매번 다시 그리는 데이터 화면이다.
        # 일하는 사람·대기 건수가 적으면 3.9KB, 많으면 8.3KB 로 정상적으로 출렁인다.
        # 바이트 비율로 재면 늘 '축소' 오탐이 나므로 구조 표지로 판정한다.
        # 261228-41: /team.html 이 team_v2(parts/team_v2.html, <header class="topbar">·하단탭 nav)로
        # 바뀌며 '<header>'·'<footer>' 표지가 사라져 구조깨짐 오탐이 났다. v1/v2 공통 뼈대로 바꾼다.
        'structure': {'/team.html': ['<header', 'class="grid"', '기다리는 일',
                                     '</html>']},
    },
}

SLOW_MS = 3000
SIZE_SHRINK = 0.5     # 기준선의 절반 아래로 줄면 렌더가 깨진 것
SIZE_BLOWUP = 2.0     # 기준선의 두 배를 넘으면 중복 누적
COOLDOWN_H = 6        # 같은 키로 다시 티켓을 만드는 최소 간격

# 화면 본문에 새어 나오면 안 되는 오류 문구
BAD_TEXT = re.compile(
    r'(Uncaught|SyntaxError|TypeError|ReferenceError|undefined is not|'
    r'\[object Object\]|NaN%|Cannot read propert|Failed to fetch|'
    r'Internal Server Error|Traceback \(most recent)')


class VisibleText(HTMLParser):
    """script·style 안쪽은 건너뛰고 사람이 보는 글자만 모은다."""

    def __init__(self):
        super().__init__()
        self.chunks = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self._skip = max(0, self._skip - 1)

    def handle_data(self, d):
        if not self._skip and d.strip():
            self.chunks.append(d.strip())


def load_state():
    try:
        return json.loads(open(STATE, encoding='utf-8').read())
    except Exception:
        return {'baseline': {}, 'filed': {}}


def save_state(st):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    tmp = STATE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def owner_map():
    """team_registry 의 screen_owners_draft 를 그대로 쓴다(티켓 본문 지시)."""
    try:
        reg = json.loads(open(REGISTRY, encoding='utf-8').read())
    except Exception as e:
        return {}, {}, 'registry 읽기 실패: %s' % e
    draft = reg.get('screen_owners_draft') or {}
    screens = draft.get('screens') or {}
    names = reg.get('names_kr') or {}
    out = {}
    for k, v in screens.items():
        out[k] = {'owner': (v or {}).get('owner') or '', 'note': (v or {}).get('note') or ''}
    return out, names, ''


def fetch(path, timeout=8, attempts=2):
    """주소를 읽는다.

    261215-07: /invest.html 가 'Remote end closed connection without response' 로
    한 번 끊긴 것을 '응답없음' 으로 기록해 티켓이 만들어졌다. 실제로는 곧바로
    200/1038B 로 정상 응답했다. 응답을 아예 못 받은 경우에만 한 번 더 시도하고,
    끝까지 실패하면 예전처럼 예외를 올린다. 200 이 아닌 응답은 재시도하지 않는다
    (그건 진짜 이상 신호라 그대로 보고해야 한다).
    """
    last = None
    for i in range(attempts):
        t0 = time.time()
        req = urllib.request.Request(BASE + path, headers={'User-Agent': 'hq-screen-health/1'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
                return {'status': r.status, 'bytes': len(body), 'ms': int((time.time() - t0) * 1000),
                        'body': body}
        except Exception as e:
            last = e
            if i + 1 < attempts:
                time.sleep(0.5)
    raise last


def newest_age_h(paths):
    best = None
    for p in paths:
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        age = (time.time() - m) / 3600.0
        if best is None or age < best[1]:
            best = (os.path.basename(p), age)
    return best


def newest_md_age_h(dirs, max_depth=2):
    """폴더 안 최신 .md 파일의 나이(시간). 화면이 실제로 읽는 데이터의 신선도."""
    best = None
    for d in dirs:
        base = str(d).rstrip('/')
        if not os.path.isdir(base):
            continue
        for root, subdirs, files in os.walk(base):
            depth = root[len(base):].count(os.sep)
            if depth >= max_depth:
                subdirs[:] = []
            for f in files:
                if not f.endswith('.md'):
                    continue
                p = os.path.join(root, f)
                try:
                    m = os.path.getmtime(p)
                except OSError:
                    continue
                age = (time.time() - m) / 3600.0
                if best is None or age < best[1]:
                    best = (os.path.basename(p), age)
    return best


def open_tickets():
    """대기·진행중·보류에 있는 티켓 본문을 모아 중복 발주를 막는다."""
    texts = []
    for sub in ('대기', '보류'):
        d = os.path.join(QUEUE, sub)
        if os.path.isdir(d):
            for f in os.listdir(d):
                if f.endswith('.md'):
                    try:
                        texts.append(open(os.path.join(d, f), encoding='utf-8', errors='replace').read())
                    except OSError as _io_exc:
                        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    prog = os.path.join(QUEUE, '진행중')
    if os.path.isdir(prog):
        for who in os.listdir(prog):
            d = os.path.join(prog, who)
            if not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                if f.endswith('.md'):
                    try:
                        texts.append(open(os.path.join(d, f), encoding='utf-8', errors='replace').read())
                    except OSError as _io_exc:
                        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return texts



def redirect_forms(want):
    """같은 목적지의 다른 표기를 함께 돌려준다 (261217-235).

    예: '/#tab-charts' -> ['/#tab-charts', '/index.html#tab-charts']
    화면이 index.html 로 명시해 써도 같은 곳으로 가는 것이므로 정상이다.
    """
    forms = [want]
    m = re.match(r'^/((?:index\.html)?)(#.*)?$', want or '')
    if m:
        tail = m.group(2) or ''
        for head in ('', 'index.html'):
            f = '/' + head + tail
            if f not in forms:
                forms.append(f)
    return forms

def marker(key):
    return '<!-- screen_health:%s -->' % key


def already_open(key, texts):
    m = marker(key)
    return any(m in t for t in texts)


def file_ticket(screen, symptom, owner, names, detail):
    """화면+증상 하나당 티켓 하나. 이미 열려 있으면 만들지 않는다."""
    key = '%s|%s' % (screen, symptom)
    who = owner or 'any'
    kr = names.get(who, who)
    title = '[화면건강] %s — %s' % (screen, symptom)
    content = (
        '자동 발견: 화면 건강검진(hq_screen_health.py)이 5분 점검에서 이상을 봤습니다.\n'
        '화면 주인은 team_registry 의 screen_owners_draft 기준 %s(%s) 입니다.\n\n'
        '## 본 것\n%s\n\n'
        '## 할 일\n'
        '1) 화면을 직접 열어 증상이 지금도 있는지 확인한다.\n'
        '2) 원인이 이번 검사 쪽이면 hq_screen_health.py 를 고치고, 화면 쪽이면 화면을 고친다.\n'
        '3) 정상으로 돌아오면 이 티켓을 닫는다. 검사기는 다음 회차에 저절로 정상으로 본다.\n\n'
        '## 중복 방지\n이 티켓은 %s 키로 한 번만 만들어집니다.\n\n%s\n'
        % (kr, who, detail, key, marker(key))
    )
    cmd = [sys.executable, BOARD, 'add', '--title', title, '--owner', who,
           '--priority', '4', '--size', '작음', '--source', 'screen_health',
           '--content', content]
    # 261226-T4: 보드락 경합 중엔 add가 60초를 기다리다 BoardBusy로 실패한다 → 화면건강은 25초만 기다리고
    #  다음 회차에 다시 본다(허브가 15분을 통째로 쓰지 않게). 타임아웃 예외도 삼켜서 전체 점검이 죽지 않게.
    _env = dict(os.environ)
    _env.setdefault('QUEUE_BOARD_LOCK_TIMEOUT', '25')
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60, env=_env)
    except subprocess.TimeoutExpired:
        return {'rc': 124, 'out': 'timeout:queue_board add 60s'}
    return {'rc': r.returncode, 'out': ((r.stdout or '') + (r.stderr or '')).strip()[-300:]}


def check_browser(path):
    """--browser: 실제 넘침과 콘솔 오류. 기본값은 꺼 둔다."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        return {'오류': 'playwright 없음: %s' % e}
    out = {}
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(args=['--no-sandbox'])
            pg = b.new_page(viewport={'width': 390, 'height': 844})
            errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)[:120]))
            pg.on('console', lambda m: errs.append('console.' + m.type + ': ' + m.text[:100])
                  if m.type == 'error' else None)
            pg.goto(BASE + path, wait_until='load', timeout=20000)
            pg.wait_for_timeout(1500)
            sw = pg.evaluate('document.documentElement.scrollWidth')
            iw = pg.evaluate('window.innerWidth')
            out = {'scrollWidth': sw, 'innerWidth': iw, '넘침': sw > iw + 2,
                   '오류': errs[:5]}
            b.close()
    except Exception as e:
        out = {'오류': '%s: %s' % (type(e).__name__, str(e)[:120])}
    return out


def selftest():
    """탐지기가 실제로 무는지 합성 입력으로 확인한다.
    늘 0건만 내는 검사기는 없는 것과 같으므로, 여기서 한 번씩 물려 본다."""
    bad = []
    # 오류 문구는 잡고, script/style 안쪽은 건너뛴다
    p = VisibleText()
    p.feed('<div>ok</div><script>var x = "Uncaught"</script>'
           '<p>TypeError: x is not a function</p><style>.a{}</style>')
    hits = [c for c in p.chunks if BAD_TEXT.search(c)]
    if not any('TypeError' in h for h in hits):
        bad.append('오류문구를 못 잡음')
    if any('Uncaught' in h for h in hits):
        bad.append('script 안쪽 글자를 화면 글자로 읽음')
    # 없는 주소는 예외로 잡혀야 한다
    try:
        fetch('/__selftest_no_such_page__.html')
        bad.append('404 를 정상으로 읽음')
    except Exception:
        pass
    # 크기 판정 경계
    if not (0.4 < SIZE_SHRINK and 2.5 > SIZE_BLOWUP):
        bad.append('크기 판정 경계가 뒤집힘')
    # 이동 안내문 판정 재료
    stub = '<meta http-equiv="refresh" content="0;url=/#tab-charts">'
    if '/#tab-charts' not in stub:
        bad.append('이동 안내문 판정 재료 깨짐')
    # 중복 방지 마커는 화면·증상마다 달라야 한다
    if marker('a|b') == marker('a|c'):
        bad.append('중복 방지 키가 증상 구분을 못 함')
    # 화면 주인표를 읽는가
    owners, names, err = owner_map()
    if err:
        bad.append('레지스트리 못 읽음: ' + err)
    if not owners:
        bad.append('화면 주인표가 비었음')
    # 정상 화면은 200 으로 읽히는가
    try:
        got = fetch('/index.html')
        if got['status'] != 200:
            bad.append('홈 화면이 200 이 아님')
    except Exception as e:
        bad.append('홈 화면을 못 읽음: %s' % e)
    print(json.dumps({'ok': not bad, '실패': bad, '화면주인': len(owners)},
                     ensure_ascii=False))
    return 0 if not bad else 1


def verify_collab():
    """협업관제 화면 신선도 판정이 정상인지 마지막 점검 결과로 확인한다."""
    st = load_state()
    rep = ((st.get('last') or {}).get('report') or {}).get('협업관제(collab)') or {}
    data = rep.get('data') or {}
    age = data.get('age_h')
    limit = (SCREENS.get('협업관제(collab)') or {}).get('max_age_h', 3)
    ok = age is not None and age < limit
    print(json.dumps({'ok': ok, 'age_h': age, 'limit_h': limit,
                      'file': data.get('file'),
                      '증상': rep.get('증상') or []}, ensure_ascii=False))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true', help='이상이면 실제로 티켓을 만든다')
    ap.add_argument('--browser', action='store_true', help='playwright 로 넘침·콘솔오류까지 본다')
    ap.add_argument('--verbose', action='store_true')
    ap.add_argument('--selftest', action='store_true', help='탐지기 자체를 합성 입력으로 시험한다')
    ap.add_argument('--verify-collab', action='store_true',
                    help='협업관제 신선도 판정이 정상인지 상태 파일로 확인한다(티켓 verify_cmd 용)')
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.verify_collab:
        return verify_collab()

    st = load_state()
    owners, names, reg_err = owner_map()
    texts = open_tickets()
    now = time.time()
    report = {}
    findings = []   # (screen, symptom, detail)

    for screen, cfg in SCREENS.items():
        r = {'paths': {}, '증상': []}
        first_body = None
        for path in cfg['paths']:
            try:
                got = fetch(path)
            except Exception as e:
                r['paths'][path] = {'오류': '%s: %s' % (type(e).__name__, str(e)[:100])}
                findings.append((screen, '응답없음(%s)' % path,
                                 '주소 %s 가 응답하지 않습니다: %s' % (path, e)))
                continue
            body = got.pop('body')
            if first_body is None:
                first_body = body
            r['paths'][path] = got
            if got['status'] != 200:
                findings.append((screen, 'HTTP%s(%s)' % (got['status'], path),
                                 '%s 가 %s 로 응답했습니다.' % (path, got['status'])))
            if got['ms'] > SLOW_MS:
                r['증상'].append('느림(%dms)' % got['ms'])
            # 이동 안내문이면 목적지가 맞는지 보고 크기 비교는 하지 않는다
            want = (cfg.get('redirects') or {}).get(path)
            if want:
                text = body.decode('utf-8', 'replace')
                # 261217-235: 같은 목적지를 다른 표기로 쓴 것을 오탐하지 않는다.
                # (/#tab-charts 와 /index.html#tab-charts 는 같은 화면이다)
                _hit = any(w in text for w in redirect_forms(want))
                # 2026-12-18 (keyring1, 공장점검): invest.html 이 00:30 에 '이동 안내문'에서
                # 목적지를 <iframe> 으로 품는 껍데기로 바뀌었다. 화면은 정상인데
                # refresh/location.replace 만 인정해 매 5분 오탐이 났다. iframe 포함도 통과시킨다.
                if _hit and ('http-equiv="refresh"' in text or 'location.replace' in text
                             or '<iframe' in text):
                    r['paths'][path]['redirect_to'] = want
                    st['baseline'][path] = got['bytes']
                    continue
                findings.append((screen, '이동목적지이상(%s)' % path,
                                 '%s 가 %s 로 이동하지 않습니다.' % (path, want)))
                continue
            # 구조 표지가 정해진 화면은 바이트 수 대신 뼈대가 살아 있는지 본다
            marks = (cfg.get('structure') or {}).get(path)
            if marks:
                text = body.decode('utf-8', 'replace')
                miss = [m for m in marks if m not in text]
                minb = int((cfg.get('min_bytes') or {}).get(path) or 0)
                too_small = bool(minb) and got['bytes'] < minb
                if miss or too_small:
                    why = []
                    if miss:
                        why.append('%s 에서 %s 가 사라졌습니다' % (path, ', '.join(miss)))
                    if too_small:
                        why.append('%s 가 %d바이트로 최소 %d바이트보다 작습니다' % (path, got['bytes'], minb))
                    findings.append((screen, '구조깨짐(%s)' % path,
                                     '%s(렌더가 깨졌습니다).' % ' · '.join(why)))
                r['paths'][path]['structure'] = 'ok' if not (miss or too_small) else ('missing' if miss else 'small')
                st['baseline'][path] = got['bytes']
                continue

            # 화면 크기 급변
            base = st['baseline'].get(path)
            if base and base > 0:
                ratio = got['bytes'] / float(base)
                if ratio < SIZE_SHRINK:
                    findings.append((screen, '화면축소(%s)' % path,
                                     '%s 가 기준선 %d바이트에서 %d바이트로 줄었습니다(%.0f%%).'
                                     % (path, base, got['bytes'], ratio * 100)))
                elif ratio > SIZE_BLOWUP:
                    findings.append((screen, '화면비대(%s)' % path,
                                     '%s 가 기준선 %d바이트에서 %d바이트로 커졌습니다(%.1f배).'
                                     % (path, base, got['bytes'], ratio)))
            else:
                st['baseline'][path] = got['bytes']

        # 자바스크립트 오류 흔적 — 첫 화면 본문에서만 본다
        if first_body:
            p = VisibleText()
            try:
                p.feed(first_body.decode('utf-8', 'replace'))
            except Exception:
                pass
            hits = [c for c in p.chunks if BAD_TEXT.search(c)][:3]
            if hits:
                r['증상'].append('오류문구')
                findings.append((screen, '오류문구노출',
                                 '화면 본문에 오류 문구가 보입니다: %s' % ' / '.join(h[:60] for h in hits)))

        # 마지막 데이터 갱신
        paths = [os.path.join(DATA, f) for f in cfg.get('data', [])]
        paths += list(cfg.get('extra_mtime') or [])
        newest = newest_age_h(paths)
        if cfg.get('newest_in'):
            alt = newest_md_age_h(cfg['newest_in'])
            if alt and (newest is None or alt[1] < newest[1]):
                newest = alt
        if newest:
            r['data'] = {'file': newest[0], 'age_h': round(newest[1], 1)}
            if newest[1] > cfg['max_age_h']:
                findings.append((screen, '데이터오래됨',
                                 '가장 최근 데이터(%s)가 %.1f시간 전입니다(한도 %d시간).'
                                 % (newest[0], newest[1], cfg['max_age_h'])))
        else:
            r['data'] = None

        if a.browser:
            for path in cfg['paths']:
                br = check_browser(path)
                r.setdefault('browser', {})[path] = br
                if br.get('넘침'):
                    findings.append((screen, '가로넘침(%s)' % path,
                                     '%s 가 390px 화면에서 가로로 넘칩니다(scrollWidth %s > %s).'
                                     % (path, br.get('scrollWidth'), br.get('innerWidth'))))
                if br.get('오류') and not br.get('넘침'):
                    errs = br['오류']
                    if isinstance(errs, list) and errs:
                        findings.append((screen, 'JS오류(%s)' % path,
                                         '%s 에서 자바스크립트 오류: %s' % (path, errs[0])))

        report[screen] = r

    # 발주
    filed, skipped = [], []
    for screen, symptom, detail in findings:
        key = '%s|%s' % (screen, symptom)
        last = (st['filed'].get(key) or {}).get('at', 0)
        if already_open(key, texts):
            skipped.append({'key': key, 'why': '이미 열린 티켓'})
            continue
        if now - last < COOLDOWN_H * 3600:
            skipped.append({'key': key, 'why': '쿨다운 %dh' % COOLDOWN_H})
            continue
        if not a.apply:
            skipped.append({'key': key, 'why': 'dry-run'})
            continue
        who = (owners.get(screen) or {}).get('owner') or 'any'
        res = file_ticket(screen, symptom, who, names, detail)
        if res['rc'] == 0:
            st['filed'][key] = {'at': now, 'owner': who, 'out': res['out'][:160]}
            filed.append({'key': key, 'owner': who, 'out': res['out'][:160]})
        else:
            skipped.append({'key': key, 'why': 'add 실패 rc=%d' % res['rc'], 'out': res['out']})

    st['last'] = {'at': now, 'report': report, 'findings': len(findings)}
    save_state(st)

    print(json.dumps({
        'ok': True,
        'apply': a.apply,
        'registry': reg_err or 'ok',
        '화면수': len(SCREENS),
        '증상수': len(findings),
        '증상': [{'화면': s, '증상': y} for s, y, _ in findings],
        '발주': filed,
        '건너뜀': skipped[:10],
    }, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
