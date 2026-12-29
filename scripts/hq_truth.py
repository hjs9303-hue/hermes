#!/usr/bin/env python3
"""hq_truth — 정본 지도 + '두 벌' 감시.
정본(canonical)은 하나. 나머지는 생성물이거나 사본이어야 한다.
사본이 정본보다 새로워지면 그 순간 진실이 둘이 되므로 경고한다."""
import os
import sys
import time
import re, glob, json, subprocess, datetime

import pathlib

def _resolve_home() -> pathlib.Path:
    h = pathlib.Path.home()
    if (h / '.hermes/resources/secrets/telegram/bots').exists() and (h / '.hermes/state/queue.db').exists():
        return h
    fb = pathlib.Path('/home/fred9303')
    return fb if (fb / '.hermes/state/queue.db').exists() else h

HOME = str(_resolve_home())
SHARE = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유'
Q = os.path.join(HOME, '.hermes/local_queue/백로그_큐')
QUEUE_DB = os.path.join(HOME, '.hermes/state/queue.db')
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
        'canonical': '~/.hermes/local_queue/백로그_큐/',
        'kind': '폴더+거울',
        'desc': '정본=작업판 폴더 · 조회거울=~/.hermes/state/queue.db (집계는 qdb_query.counts_all() 한곳, 어긋나면 폴더 믿고 거울 재동기화)',
        'copies': ['~/.hermes/state/queue.db'],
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
    if p.startswith('~/'):
        return os.path.join(HOME, p[2:])
    if p == '~':
        return HOME
    return os.path.expanduser(p) if p.startswith('~') else p


def mtime(p):
    try:
        return os.path.getmtime(expand(p))
    except Exception:
        return 0


def fmt(ts):
    return datetime.datetime.fromtimestamp(ts).strftime('%m-%d %H:%M') if ts else '-'


_SKIP_DIR_NAMES = {'_아카이브', '아카이브', '_백업', '.claim_locks', '__pycache__'}
_SKIP_DIR_PREFIXES = ('_아카이브', '아카이브', '_백업', 'archive')


def _archive_subdir_skip_v1():
    # 261229 HERMES355: 하위 아카이브 폴더(예: 대기/_아카이브_기반영중복_261228, 보류/archive/dup)의 md를
    # 큐 티켓으로 세어 내던 거짓 경보를 막는다. HQ_TRUTH_ARCHIVE_SKIP_V1=0 → 예전 동작(1초 롤백).
    return os.environ.get('HQ_TRUTH_ARCHIVE_SKIP_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no')


def _skip_dir_name(d):
    if d in _SKIP_DIR_NAMES:
        return True
    return _archive_subdir_skip_v1() and any(d.startswith(p) for p in _SKIP_DIR_PREFIXES)


def count_md(folder):
    total = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not _skip_dir_name(d) and not d.startswith('.')]
        total += sum(1 for f in files if f.endswith('.md') and '.bak' not in f and not f.startswith('.'))
    return total


def db_count():
    try:
        import sqlite3
        if not os.path.exists(QUEUE_DB):
            return None
        con = sqlite3.connect(f'file:{QUEUE_DB}?mode=ro', uri=True, timeout=3)
        try:
            row = con.execute("SELECT count(*) FROM tickets WHERE status='대기'").fetchone()
            return int(row[0]) if row else 0
        finally:
            con.close()
    except Exception:
        return None




def _store_drift_once():
    """정본 폴더(대기·진행중·보류)와 조회 거울(queue.db)의 상태가 어긋난 티켓을 센다."""
    import sqlite3
    qroot = pathlib.Path(Q)
    if not os.path.exists(QUEUE_DB):
        return ['거울 DB 없음: %s' % QUEUE_DB], 0
    md_map = {}
    for folder in ('대기', '진행중', '보류'):
        sub = qroot / folder
        if not sub.exists():
            continue
        for root, dirs, files in os.walk(sub):
            dirs[:] = [d for d in dirs if not _skip_dir_name(d) and not d.startswith('.')]
            for fn in files:
                if fn.endswith('.md') and '.bak' not in fn and not fn.startswith('.'):
                    rel = str((pathlib.Path(root) / fn).relative_to(qroot))
                    md_map[rel] = folder
    try:
        con = sqlite3.connect(f'file:{QUEUE_DB}?mode=ro', uri=True, timeout=3)
        try:
            db_map = {
                str(r[0]): str(r[1])
                for r in con.execute("SELECT filename, status FROM tickets WHERE status IN ('대기','진행중','보류')")
            }
        finally:
            con.close()
    except Exception as e:
        return ['거울 DB를 열 수 없음: %s' % str(e)[:60]], len(md_map)

    bad = []
    for rel in sorted(set(md_map) - set(db_map)):
        bad.append(f'{rel}: 폴더={md_map[rel]}, 거울(queue.db)에 없음')
    for rel in sorted(set(db_map) - set(md_map)):
        bad.append(f'{rel}: 거울={db_map[rel]}, 폴더에 없음')
    for rel in sorted(set(md_map) & set(db_map)):
        if md_map[rel] != db_map[rel]:
            bad.append(f'{rel}: 폴더={md_map[rel]} vs 거울={db_map[rel]}')
    global _REWORK_SKIPPED, _DUP_SKIPPED
    _REWORK_SKIPPED = []
    _DUP_SKIPPED = []
    return bad, len(md_map)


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
         '> 단일 판정: 상태 정본은 작업판 폴더(`~/.hermes/local_queue/백로그_큐`), 조회 거울은 `queue.db`(`~/.hermes/state/queue.db`). '
         '공지·대시보드 숫자는 `qdb_query.counts_all()` 한곳만 읽고, 폴더와 거울이 어긋나면 폴더를 믿고 거울을 다시 맞춘다.\n',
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
