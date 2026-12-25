#!/usr/bin/env python3
"""hq_truth — 정본 지도 + '두 벌' 감시.
정본(canonical)은 하나. 나머지는 생성물이거나 사본이어야 한다.
사본이 정본보다 새로워지면 그 순간 진실이 둘이 되므로 경고한다."""
import os
import sys
import time
import re, glob, json, subprocess, datetime

HOME = os.path.expanduser('~')
SHARE = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유'
Q = os.path.join(SHARE, '백로그_큐')
MAP_OUT = os.path.join(SHARE, '00_시스템_지도_마스터.md')

# 주제: 정본 하나 + 생성물/사본들 (사람이 채우는 표는 이 다섯 줄이 전부다)
def _newest_struct_doc():
    """구조 현행 문서는 날짜가 바뀌면 새 이름으로 넘어간다(2026-12-14 실제로 겪음).
    이름을 코드에 박아 두면 문서만 새로 생기고 검사는 '정본 없음'을 울린다.
    그래서 있는 것 중 가장 새 파일을 정본으로 삼는다."""
    cands = sorted(glob.glob(os.path.join(SHARE, '구조_현행_*.md')))
    if not cands:
        # 261225: 구조_현행_*.md 가 12-24 대청소 뒤 없다 → 실제 입구 문서 BOOT.md 를 정본으로 쓴다
        return '~/.hermes/local_rules/BOOT.md'
    return cands[-1]


CANON = {
    '텔레그램 열쇠': {
        'canonical': '~/.hermes/resources/secrets/telegram/bots/',
        'kind': '저장소',
        'desc': '봇별 텔레그램 열쇠 파일(*.secret)',
        'copies': ['~/.hermes/registry/secrets/'],
    },
    '큐 상태': {
        # 261225: ~/.hermes/hq/queue.db 는 없는 옛 자리 → queue_board.py 가 읽고 쓰는 실제 정본
        'canonical': '~/.hermes/state/queue.db',
        'kind': 'db',
        'desc': '도구 /home/fred9303/.hermes/scripts/queue_board.py · 폴더가 상태 정본, 이 db 는 조회 거울',
        'copies': ['/home/fred9303/.hermes/local_queue/백로그_큐/대기/'],
    },
    '완료 색인': {
        'canonical': os.path.join(SHARE, '완료색인/', '완료색인.json'),
        'kind': 'json',
        'desc': '완료 티켓 검색 색인',
        'copies': [],  # 옛 중복은 2026-12-13 격리됨
    },
    '구조 문서': {
        'canonical': _newest_struct_doc(),
        'kind': '문서',
        'desc': '입구 ~/.hermes/local_rules/BOOT.md · 조사지도 ~/.hermes/local_rules/조사지도/INDEX.md · 규칙 게이트 ~/.hermes/scripts/policy_gate.py',
        'copies': [os.path.join(SHARE, '팀구조_새설계.md'),
                   os.path.join(SHARE, '팀체제_안정운영_설계.md')],
    },
    '봇 설정': {
        'canonical': '~/.hermes/resources/config/bots/',
        'kind': '설정',
        'desc': '봇별 설정 파일',
        'copies': [],
    },
}


def expand(p):
    return os.path.expanduser(p) if p.startswith('~') else p


def mtime(p):
    try:
        return os.path.getmtime(expand(p))
    except Exception:
        return 0


def fmt(ts):
    return datetime.datetime.fromtimestamp(ts).strftime('%m-%d %H:%M') if ts else '-'


def count_md(folder):
    return len([f for f in glob.glob(os.path.join(folder, '*.md')) if '.bak' not in f])


def db_count():
    try:
        out = subprocess.run(['python3', os.path.join(HOME, '.hermes/scripts/hq.py'), 'health'],
                             capture_output=True, text=True, timeout=40).stdout
        import re
        m = re.search(r'대기\s*(\d+)', out)
        return int(m.group(1)) if m else None
    except Exception:
        return None




def _store_drift_once():
    """저장소(state.db)와 md 폴더의 상태가 어긋난 티켓을 센다. 2026-12-13 파일럿."""
    Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
    SRC = Q + '/제안함/복리구조-시제품'
    try:
        import sys
        if SRC not in sys.path:
            sys.path.insert(0, SRC)
        from state_store import StateStore
        st = StateStore(os.path.expanduser('~/.hermes/hq/state.db'))
    except Exception as e:
        return ['저장소를 열 수 없음: %s' % str(e)[:60]], 0
    MAP = {'대기': '대기', '진행중': '진행', '보류': '보류'}
    md = {}
    for folder, state in MAP.items():
        for f in glob.glob(os.path.join(Q, folder, '**', '*.md'), recursive=True):
            b = os.path.basename(f)
            if '.bak' in b:
                continue
            # 2026-12-13 피클4: 파일 이름을 잘라 id 를 만들면 auto_lyr_…·auto_chain_… 이
            # 'auto_lyr'·'auto_chain' 으로 뭉개져 저장소에 없는 것처럼 보였다(어긋남 4건의 정체).
            # 티켓이 스스로 적은 id 를 먼저 믿는다.
            tid = ''
            try:
                head = open(f, encoding='utf-8', errors='replace').read(600)
                m = re.search(r'^id:\s*"?([A-Za-z0-9_\-]+)"?\s*$', head, re.M)
                if m:
                    tid = m.group(1)
            except Exception:
                tid = ''
            if not tid:
                # 파일 이름에서 뽑을 때도 한 번에: auto_lyr_·auto_chain_ 접두어를 붙여 자르지 않는다.
                if b.startswith(('auto_lyr_', 'auto_chain_')):
                    # 2026-12-13 피클4: 가사·연쇄 티켓은 id 줄에 한글 제목이 섞여 정규식이 못 읽는다.
                    # 이때만 이름 전체(stem)를 id 로 쓴다 — 저장소 기록도 같은 규칙을 쓴다.
                    tid = b[:-3]
                m2 = None if tid else re.match(r'^(auto_\d{6}-\d+|\d{6}-\d+)', b)
                if m2:
                    tid = m2.group(1)
                elif not tid:
                    tid = b.split('_')[0]
                    if tid == 'auto':
                        tid = 'auto_' + b.split('_')[1]
            md[tid] = state
    bad = []
    # 2026-12-15 피클4: 가짜 완료로 되돌아온 재작업 티켓은 md 가 열려 있어도
    # 저장소는 '완료'로 닫혀 있다(저장소가 완료→대기 되돌림을 허용하지 않는다).
    # 이건 어긋남이 아니라 설계된 예외라 따로 세고 issues 에는 넣지 않는다.
    rework_ids = set()
    try:
        for _sub in ('대기', '진행중'):
            for _f in glob.glob(os.path.join(Q, _sub, '*.md')):
                if '.bak' in _f:
                    continue
                _head = open(_f, encoding='utf-8', errors='ignore').read(1200)
                if 'rework_from:' in _head or 'rework_count:' in _head:
                    _m = re.search(r'(\d{6}-\d+)', os.path.basename(_f))
                    rework_ids.add(_m.group(1) if _m else os.path.basename(_f)[:-3])
    except Exception:
        rework_ids = set()
    rework_skipped = []
    # 2026-12-15: 같은 id 의 md 가 완료/취소 폴더에도 있으면, 열린 폴더의 것은
    # '옮기다 남은 사본'이다. 상태 어긋남과 섞으면 진짜 문제를 가리므로 따로 센다.
    dup_ids = set()
    try:
        for _sub in ('완료', '취소'):
            for _f in glob.glob(os.path.join(Q, _sub, '*.md')):
                if '.bak' in _f:
                    continue
                _m = re.search(r'(\d{6}-\d+)', os.path.basename(_f))
                if _m:
                    dup_ids.add(_m.group(1))
    except Exception:
        dup_ids = set()
    dup_skipped = []
    # 2026-12-13 피클4: 저장소 행의 id 도 같은 규칙으로 정규화해 맞춘다.
    # 'auto_261213-132' 와 '261213-132' 를 다른 티켓으로 세면 없는 문제가 생긴다.
    def _norm(x):
        m = re.search(r'(\d{6}-\d+)', str(x or ''))
        return m.group(1) if m else str(x or '').strip()

    by_norm = {}
    try:
        for _row in st.list_all() if hasattr(st, 'list_all') else []:
            by_norm[_norm(_row.get('id'))] = _row
    except Exception:
        by_norm = {}
    for tid, state in md.items():
        row = None
        cand_norm = _norm(tid)
        if by_norm:
            row = by_norm.get(cand_norm) or by_norm.get(_norm(tid.replace('auto_', '')))
        if row is None:
            for cand in (tid, tid.replace('auto_', ''), tid.replace('auto_261213-', ''), tid.replace('auto_261212-', '')):
                try:
                    row = st.get(cand)
                except Exception:
                    row = None
                if row is not None:
                    break
        if row is None:
            bad.append('%s: md=%s, 저장소에 없음' % (tid, state))
            continue
        if _norm(tid) in dup_ids:
            dup_skipped.append(tid)
            continue
        if row.get('state') != state:
            if row.get('state') in ('완료', '반납') and _norm(tid) in rework_ids:
                rework_skipped.append(tid)
                continue
            bad.append('%s: md=%s vs 저장소=%s' % (tid, state, row.get('state')))
    global _REWORK_SKIPPED, _DUP_SKIPPED
    _REWORK_SKIPPED = rework_skipped
    _DUP_SKIPPED = dup_skipped
    return bad, len(md)


def main():
    issues, rows = [], []

    for topic, spec in CANON.items():
        c = expand(spec['canonical'])
        exists = os.path.exists(c)
        rows.append((topic, spec['kind'], c, exists))
        if not exists:
            issues.append(f"정본 없음: {topic} → {c}")
        # 261225: 설명(desc)에 적은 도구·문서 경로도 실제 존재하는지 함께 확인한다
        for _p in re.findall(r'(?:/|~/)[^\s`·]+?\.(?:py|md|db|sh)', spec.get('desc') or ''):
            if not os.path.exists(expand(_p)):
                issues.append(f"안내 경로 없음: {topic} → {_p}")

    # 1) 열쇠: 같은 이름이 두 보관함에 있으면 두 벌
    a = {os.path.basename(f) for f in glob.glob(os.path.expanduser('~/.hermes/resources/secrets/telegram/bots/*.secret'))}
    b = {os.path.basename(f) for f in glob.glob(os.path.expanduser('~/.hermes/registry/secrets/*.secret'))}
    for name in sorted(a & b):
        pa = os.path.expanduser(f'~/.hermes/resources/secrets/telegram/bots/{name}')
        pb = os.path.expanduser(f'~/.hermes/registry/secrets/{name}')
        same = open(pa, 'rb').read() == open(pb, 'rb').read()
        if not same:
            issues.append(f"열쇠 두 벌 값 다름: {name} (정본=resources)")

    # 2) 큐: md 장수 vs db 건수
    md = count_md(os.path.join(Q, '대기'))
    dbn = db_count()
    if dbn is not None and md and abs(md - dbn) / max(md, 1) > 0.05:
        issues.append(f"큐 두 벌 차이: 대기 md {md}장 vs db {dbn}건")

    # 3) 색인: 사본이 정본보다 새로우면 진실이 둘
    for cp in CANON['완료 색인']['copies']:
        if mtime(cp) > mtime(CANON['완료 색인']['canonical']):
            issues.append(f"색인 사본이 더 새로움: {os.path.basename(cp)} ({fmt(mtime(cp))})")
    drift, total = store_drift()
    if _DUP_SKIPPED:
        print('참고: 완료·취소 폴더에 같은 번호가 있어 남은 사본 %d건(정리는 승인 필요) — %s'
              % (len(_DUP_SKIPPED), ', '.join(_DUP_SKIPPED[:5])), file=sys.stderr)
    if _REWORK_SKIPPED:
        print('참고: 재작업 티켓 %d건은 장부가 완료로 닫힌 채 남아 있습니다(설계된 예외) — %s'
              % (len(_REWORK_SKIPPED), ', '.join(_REWORK_SKIPPED[:5])), file=sys.stderr)
    if drift:
        issues.append("저장소 vs md 어긋남 %d건 (열린 %d건 중) — 예: %s" % (len(drift), total, drift[0]))

    # 4) 구조 문서: 정본 외에 AUTO 구역 없는 구조 문서
    for cp in CANON['구조 문서']['copies']:
        p = expand(cp)
        if os.path.exists(p):
            t = open(p, encoding='utf-8', errors='replace').read(4000)
            if 'AUTO:현황' not in t and '폐기' not in t and '⛔' not in t:
                issues.append(f"안내 없는 옛 구조 문서: {os.path.basename(cp)}")

    now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    L = ['# 정본 지도 (2026-12-13)\n',
         f'> 정본은 하나, 나머지는 생성물이나 사본입니다. 두 벌이 생기면 진실이 둘이 됩니다. '
         f'이 표는 `hq_truth.py`가 검사하고, 마지막 확인 {now}\n',
         '| 주제 | 종류 | 정본 | 있음 | 설명 | 사본·생성물 |',
         '| --- | --- | --- | --- | --- | --- |']
    for topic, kind, path, exists in rows:
        copies = ', '.join(os.path.basename(c.rstrip('/')) or c for c in CANON[topic]['copies']) or '—'
        desc = CANON[topic].get('desc') or '—'
        L.append(f"| {topic} | {kind} | {path} | {'있음' if exists else '**없음**'} | {desc} | {copies} |")
    L.append('\n## 지금 걸린 것\n')
    if issues:
        L += [f'- {i}' for i in issues]
    else:
        L.append('- 없음 (정본 하나로 유지되고 있습니다)')
    L.append('\n---\n※ 정본을 바꿀 때는 이 표를 먼저 고치고, 사본은 손으로 고치지 않습니다.')
    open(MAP_OUT, 'w', encoding='utf-8').write('\n'.join(L))

    print(json.dumps({'ok': True, '걸린것': len(issues), '목록': issues, '지도': MAP_OUT},
                     ensure_ascii=False))


_REWORK_SKIPPED = []
_DUP_SKIPPED = []


def store_drift():
    """어긋남을 2초 간격으로 두 번 재서, 두 번 다 남은 것만 보고한다.

    2026-12-13 피클4: 티켓은 실시간으로 움직인다. 한 번만 재면 방금 잡힌 티켓이
    '어긋남'으로 잡혀 없는 문제가 생긴다(3건이 모두 그런 것이었다)."""
    first, total = _store_drift_once()
    if not first:
        return first, total
    time.sleep(2)
    second, total2 = _store_drift_once()
    keep = set(second)
    return [b for b in first if b in keep], total2

if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
