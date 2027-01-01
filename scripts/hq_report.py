"""hq_report — tips·debt·merge 통합 (2026-12-13, 파일 3개를 1개로)"""
import sys, argparse, os, json, re, glob, collections, itertools, datetime
import subprocess

# ---------- tips ----------
import os, re, sys, glob, json, argparse, urllib.request

Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
SCRIPTS = os.path.expanduser('~/.hermes/scripts')
MEILI = 'http://127.0.0.1:7700'
from hermes_secrets import read as _hs_read  # 비밀 단일 입구
KEY = _hs_read("shared_a7a71514")
sys.path.insert(0, SCRIPTS)

try:
    import hq_tag
except Exception:
    hq_tag = None


def meili(path, body):
    data = json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(MEILI + path, data=data, method='POST',
                                 headers={'Authorization': 'Bearer ' + KEY,
                                          'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def find_file(tid):
    for p in glob.glob(os.path.join(Q, '*', '**', '*%s*' % tid), recursive=True):
        b = os.path.basename(p)
        if '.bak' in b or not b.endswith('.md'):
            continue
        return p
    return None


def search(filter_expr, limit=3):
    try:
        r = meili('/indexes/archive/search', {'q': '', 'filter': filter_expr, 'limit': limit})
        return r.get('hits', [])
    except Exception:
        return []


def show(tags, title=''):
    app = [t for t in tags if t.startswith('앱/')]
    sym = [t for t in tags if t.startswith('증상/')]
    print('이 티켓의 태그:', ', '.join(tags) or '(없음)')
    if not app and not sym:
        print('  같은 종류의 지난 일을 고를 근거가 없습니다.')
        return
    seen = set()
    if app:
        print('\n== 같은 앱(%s)으로 끝난 일' % app[0])
        for h in search('tags = "%s"' % app[0]):
            if h['key'] in seen:
                continue
            seen.add(h['key'])
            print('  · %s (%s)' % (h['title'][:52], h.get('owner', '')))
            if h.get('snippet'):
                print('    결과: %s' % h['snippet'][:110])
    if sym:
        print('\n== 같은 증상(%s)으로 끝난 일' % sym[0])
        for h in search('tags = "%s"' % sym[0]):
            if h['key'] in seen:
                continue
            seen.add(h['key'])
            print('  · %s (%s)' % (h['title'][:52], h.get('owner', '')))
            if h.get('snippet'):
                print('    결과: %s' % h['snippet'][:110])
    print('\n(막힌 지점은 완료색인에서 `python3 비슷한지난일_찾기.py \'%s\'`로 더 볼 수 있습니다)' % title[:24])


def main_tips():
    ap = argparse.ArgumentParser()
    ap.add_argument('--id')
    ap.add_argument('--files')
    ap.add_argument('--text')
    a = ap.parse_args()
    if a.text:
        raw = 'title: "%s"\n%s' % (a.text[:120], a.text)
    else:
        p = a.files or (find_file(a.id) if a.id else None)
        if not p or not os.path.exists(p):
            print('티켓을 못 찾음')
            return 1
        raw = open(p, encoding='utf-8', errors='replace').read()
    tags = hq_tag.pick(raw) if hq_tag else []
    show(tags, a.text or '')
    return 0

# ---------- debt ----------
import os, glob, json, datetime, subprocess

HOME = os.path.expanduser('~')
HIST = os.path.join(HOME, '.hermes', 'hq', 'debt.jsonl')
SCRIPTS = os.path.join(HOME, '.hermes', 'scripts')
SHARE = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유'
RULES = os.path.join(SHARE, '규칙집_자동생성_2026-12-13.md')
Q = os.path.join(SHARE, '백로그_큐')


def count(folder, ext='*.md'):
    return len([f for f in glob.glob(os.path.join(folder, ext)) if '.bak' not in f])


def _dup_candidate_pairs():
    """열린 티켓(대기·보류·진행중) 제목 쌍 중 뜻 있는 낱말 2개 이상 겹치는 쌍 수."""
    try:
        import dup_words
    except Exception:
        return None
    items = []
    for sub in ('대기', '보류', '진행중'):
        for p in glob.glob(os.path.join(Q, sub, '**', '*.md'), recursive=True):
            b = os.path.basename(p)
            if '.bak' in b:
                continue
            try:
                t = open(p, encoding='utf-8', errors='replace').read()
            except OSError:
                continue
            m = re.search(r'^title:\s*"?(.+?)"?$', t, re.M)
            items.append(m.group(1) if m else b[:-3])
    if len(items) < 2:
        return 0
    n = 0
    for a, b in itertools.combinations(items, 2):
        if dup_words.is_dup_candidate(a, b):
            n += 1
    return n


def _kst_today():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()


def _debt_status():
    if not os.path.exists(HIST):
        print(json.dumps({'state': 'NOT_FOUND', 'last_date': None, 'days_stale': None, 'rows': 0}, ensure_ascii=False))
        return
    valid_rows = []
    try:
        with open(HIST, encoding='utf-8') as f:
            for raw in f:
                s = raw.strip()
                if not s:
                    continue
                obj = json.loads(s)
                if not isinstance(obj, dict):
                    raise ValueError('non-dict debt row')
                valid_rows.append(obj)
    except Exception:
        print(json.dumps({'state': 'ERROR', 'last_date': None, 'days_stale': None, 'rows': len(valid_rows)}, ensure_ascii=False))
        return
    if not valid_rows:
        print(json.dumps({'state': 'ERROR', 'last_date': None, 'days_stale': None, 'rows': 0}, ensure_ascii=False))
        return
    last_date = valid_rows[-1].get('날짜')
    try:
        last_dt = datetime.date.fromisoformat(str(last_date))
    except Exception:
        print(json.dumps({'state': 'ERROR', 'last_date': None, 'days_stale': None, 'rows': len(valid_rows)}, ensure_ascii=False))
        return
    days_stale = (_kst_today() - last_dt).days
    if days_stale < 0:
        state = 'ERROR'
    elif days_stale == 0:
        state = 'FOUND'
    else:
        state = 'STALE'
    print(json.dumps({'state': state, 'last_date': last_dt.isoformat(), 'days_stale': days_stale, 'rows': len(valid_rows)}, ensure_ascii=False))


def main_debt(status=False, force=False):
    if status and os.environ.get('DEBT_STATUS_V1', '1') != '0':
        _debt_status()
        return
    guard_on = os.environ.get('DEBT_WRITE_GUARD_V1', '0') != '0'
    today_iso = _kst_today().isoformat() if guard_on else datetime.date.today().isoformat()
    m = {
        '날짜': today_iso,
        '도구_스크립트': len(glob.glob(os.path.join(SCRIPTS, '*.py'))),
        'hq_도구': len(glob.glob(os.path.join(SCRIPTS, 'hq_*.py'))),
        '공유문서': count(SHARE),
        '대기티켓': count(os.path.join(Q, '대기')),
        '완료티켓': count(os.path.join(Q, '완료')),
        '보류티켓': count(os.path.join(Q, '보류')),
        # 261214-51: 중복 후보 쌍 수 — 껍데기 단어를 뺀 토큰으로 센다(오탐률 측정용)
        '중복후보': _dup_candidate_pairs(),
    }
    try:
        t = open(RULES, encoding='utf-8').read()
        import re
        mm = re.search(r'반복해서 막힌 모양.*?\(많이 나온 순\)', t)
        m['실패모양_종류'] = len(re.findall(r'^- \*\*', t.split('## 2.')[1].split('## 3.')[0], re.M)) if '## 2.' in t else None
        m['재사용_종류'] = len(re.findall(r'^- \*\*', t.split('## 1.')[1].split('## 2.')[0], re.M)) if '## 1.' in t else None
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)

    os.makedirs(os.path.dirname(HIST), exist_ok=True)
    prev = {}
    same_date_exists = False
    if os.path.exists(HIST):
        if guard_on:
            bad_count = 0
            last_bad = None
            try:
                with open(HIST, encoding='utf-8') as f:
                    for raw in f:
                        s = raw.strip()
                        if not s:
                            continue
                        try:
                            obj = json.loads(s)
                            if not isinstance(obj, dict):
                                raise ValueError('non-dict debt row')
                            prev = obj
                            if obj.get('날짜') == m['날짜']:
                                same_date_exists = True
                        except Exception as _row_exc:
                            bad_count += 1
                            last_bad = _row_exc
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
            if bad_count > 0:
                print(f"[io_warn] debt.jsonl broken_lines={bad_count} last={last_bad}", file=sys.stderr)
        else:
            try:
                lines = [json.loads(l) for l in open(HIST, encoding='utf-8') if l.strip()]
                if lines:
                    prev = lines[-1]
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
    if guard_on and same_date_exists and not force:
        print(json.dumps({'ok': True, 'skipped': 'same_date', '날짜': m['날짜']}, ensure_ascii=False))
        return
    with open(HIST, 'a', encoding='utf-8') as f:
        f.write(json.dumps(m, ensure_ascii=False) + '\n')

    if not prev:
        print(json.dumps({'ok': True, '첫측정': m}, ensure_ascii=False)); return

    delta = {k: (m.get(k) or 0) - (prev.get(k) or 0) for k in
             ('도구_스크립트', '공유문서', '대기티켓', '완료티켓', '실패모양_종류', '중복후보')}
    warn = []
    if delta['도구_스크립트'] > 5:
        warn.append(f"도구가 {delta['도구_스크립트']}개 늘었습니다 (재사용 없이 늘면 나쁜 증가)")
    if delta['공유문서'] > 10:
        warn.append(f"공유 문서가 {delta['공유문서']}장 늘었습니다")
    if delta['대기티켓'] > 0:
        warn.append(f"대기 티켓이 {delta['대기티켓']}건 늘었습니다")
    if (delta['실패모양_종류'] or 0) > 0:
        warn.append(f"같은 실패 모양이 {delta['실패모양_종류']}종 늘었습니다")
    if (delta.get('중복후보') or 0) >= 3:
        warn.append(f"중복 후보 쌍이 {delta['중복후보']}쌍 늘었습니다 — 제목이 겹치는 티켓 확인")

    print(json.dumps({'ok': True, '이번': m, '지난': prev, '변화': delta,
                      '경고': warn}, ensure_ascii=False))

# ---------- merge ----------
import glob, json, os, re, collections, itertools, datetime

Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
STOP = set('''그리고 그래서 하지만 이것 저것 우리 지금 오늘 이번 다음 위한 대한 통해 관련 대한
하는 하기 되게 만들기 정리 확인 점검 수정 추가 삭제 진행 작업 티켓 후속 자동 감지 막기
있게 없애기 넣기 바꾸기 맞추기 올리기 보여주기 돌리기 잡기 닫기'''.split())


def toks(s):
    # 261214-51: 껍데기 단어(날짜·접두어·화면이름·일반어)는 공유/중복_제외어.txt 로 뺀다.
    try:
        import dup_words
        return dup_words.words(s, extra_stop=STOP)
    except Exception:
        s = re.sub(r'[^가-힣A-Za-z0-9 ]', ' ', s)
        out = []
        for w in s.split():
            if len(w) < 2 or w in STOP or w.isdigit():
                continue
            out.append(w)
        return set(out)


def load():
    items = []
    for sub, owner_from_dir in (('대기', False), ('보류', False), ('진행중', True)):
        for p in glob.glob(os.path.join(Q, sub, '**', '*.md'), recursive=True):
            b = os.path.basename(p)
            if '.bak' in b:
                continue
            t = open(p, encoding='utf-8', errors='replace').read()
            title = re.search(r'^title:\s*"?(.+?)"?$', t, re.M)
            title = title.group(1) if title else b[:-3]
            tags = re.findall(r'앱/[가-힣]+|종류/[가-힣]+', t)
            tid = b.split('_')[0]
            if tid == 'auto' and '_' in b:
                tid = 'auto_' + b.split('_')[1]
            items.append({'id': tid, 'file': b, '제목': title,
                          'where': sub, '토큰': toks(title), '태그': set(tags),
                          '나이h': round((datetime.datetime.now().timestamp()
                                          - os.path.getmtime(p)) / 3600, 1)})
    return items


def main_merge():
    items = load()
    groups, used = [], set()
    # 1) 제목 토큰 2개 이상 겹치거나, 같은 태그 2개 이상 + 토큰 1개 이상
    for a, b in itertools.combinations(items, 2):
        if a['id'] in used and b['id'] in used:
            continue
        shared = a['토큰'] & b['토큰']
        shared_tags = a['태그'] & b['태그']
        score = len(shared) + len(shared_tags)
        if len(shared) >= 2 or (len(shared) >= 1 and len(shared_tags) >= 2):
            key = tuple(sorted(shared))[:3]
            groups.append({'묶음': list(key), '점수': score,
                           '티켓': [a, b]})
            used.update([a['id'], b['id']])

    # 묶음 안에서 3개 이상인 것 합치기: 같은 대표 토큰
    merged = collections.defaultdict(list)
    for g in groups:
        lead = g['묶음'][0] if g['묶음'] else ''
        for t in g['티켓']:
            if t not in merged[lead]:
                merged[lead].append(t)
    out = []
    for lead, ts in merged.items():
        if len(ts) < 2:
            continue
        out.append({'대표낱말': lead, '개수': len(ts),
                    '티켓': [{'id': t['id'], '제목': t['제목'][:50], '곳': t['where'],
                              '나이h': t['나이h']} for t in ts]})
    out.sort(key=lambda x: -x['개수'])
    print(json.dumps({'ok': True, '열린티켓': len(items), '묶음후보': len(out),
                      '묶음': out[:8]}, ensure_ascii=False))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['tips', 'debt', 'merge'])
    if os.environ.get('DEBT_STATUS_V1', '1') != '0':
        ap.add_argument('--status', action='store_true')
    if os.environ.get('DEBT_WRITE_GUARD_V1', '0') != '0':
        ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    sys.argv = ['hq_report']
    if a.cmd == 'debt':
        main_debt(status=getattr(a, 'status', False), force=getattr(a, 'force', False))
        return
    {'tips': main_tips, 'merge': main_merge}[a.cmd]()


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
