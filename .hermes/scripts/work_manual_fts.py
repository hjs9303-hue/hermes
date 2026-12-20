#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""업무앱 매뉴얼(고장처치 매뉴얼 원문·자료실) Postgres 전문검색 (261217-DB05).

work-app/data.json 의 fault_manual(30쪽)·library(17건)을 Postgres 테이블 work_manual_fts 에 넣고
tsvector(simple) GIN 색인 + pg_trgm 부분어 검색으로 '고장 증상 → 매뉴얼 조항'을 찾는다.
원본 문장은 그대로 보존한다. 외부로 내보내지 않는다(로컬 DB 전용).

쓰는 법:
  python3 work_manual_fts.py build      # 색인 만들기/갱신
  python3 work_manual_fts.py search "출입문 열림"
  python3 work_manual_fts.py bench      # 전후 시간·정확도 표본 측정
"""
import importlib.util, json, os, sys, time
from pathlib import Path

DASH = Path('/home/fred9303/.hermes/services/runtime/dashboard')
DATA = DASH / 'work-app' / 'data.json'
TABLE = 'work_manual_fts'


def conn():
    sys.path.insert(0, str(DASH))
    spec = importlib.util.spec_from_file_location('srv_wm', DASH / 'server.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    c = m._get_pg_connection('db5434.env')
    if c is None:
        raise SystemExit('Postgres 연결 실패')
    return c


def load_rows():
    d = json.loads(DATA.read_text(encoding='utf-8'))
    rows = []
    for x in d.get('fault_manual') or []:
        rows.append(('fault', int(x.get('page') or 0), str(x.get('title') or ''), str(x.get('body') or '')))
    for x in d.get('library') or []:
        rows.append(('library', 0, str(x.get('title') or ''), str(x.get('body') or '')))
    return rows


DDL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
  id serial PRIMARY KEY, kind text NOT NULL, page int NOT NULL DEFAULT 0,
  title text NOT NULL, body text NOT NULL, tsv tsvector,
  UNIQUE (kind, page, title)
);
CREATE INDEX IF NOT EXISTS {TABLE}_tsv_gin ON {TABLE} USING gin (tsv);
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS {TABLE}_title_trgm ON {TABLE} USING gin (title gin_trgm_ops);
CREATE INDEX IF NOT EXISTS {TABLE}_body_trgm ON {TABLE} USING gin (body gin_trgm_ops);
"""


def validate_rows(rows):
    fault=[r for r in rows if r[0]=='fault' and r[2].strip() and r[3].strip()]
    lib=[r for r in rows if r[0]=='library' and r[2].strip() and r[3].strip()]
    if not fault or not lib:
        raise SystemExit(f'빈 자료 방어: fault={len(fault)} library={len(lib)} 색인 삭제하지 않음')
    return fault, lib

def check_shrink(new_n, old_n):
    # 자료가 깨져 급감한 채 색인을 통째 교체하면 매뉴얼 검색이 빈약해진다. 절반 미만이면 거부.
    if old_n and new_n * 2 < old_n:
        raise SystemExit(f'자료 급감 방어: 새 자료 {new_n}건 < 기존 색인 {old_n}건의 절반, 색인 교체하지 않음')

def build():
    rows = load_rows()
    fault, lib = validate_rows(rows)
    valid = fault + lib
    # 중복 키(kind,page,title)는 ON CONFLICT로 조용히 빠진다. 실제로 들어갈
    # 고유 건수가 유효자료 절반 미만이면 기존 색인을 지우기 전에 거부한다.
    uniq = {}
    for r in valid:
        uniq.setdefault((r[0], r[1], r[2]), r)
    if len(uniq) * 2 < len(valid):
        raise SystemExit(f'삽입 급감 방어: 고유 자료 {len(uniq)}건 < 유효자료 {len(valid)}건의 절반, 색인 교체하지 않음')
    c = conn(); cur = c.cursor()
    cur.execute(DDL)
    cur.execute(f"SELECT count(*) FROM {TABLE}")
    check_shrink(len(uniq), cur.fetchone()[0])
    cur.execute(f"DELETE FROM {TABLE}")
    for kind, page, title, body in uniq.values():
        cur.execute(
            f"INSERT INTO {TABLE} (kind, page, title, body) VALUES (%s,%s,%s,%s) "
            f"ON CONFLICT DO NOTHING", (kind, page, title, body))
    cur.execute(f"UPDATE {TABLE} SET tsv = to_tsvector('simple', coalesce(title,'') || ' ' || coalesce(body,''))")
    cur.execute(f"SELECT count(*), count(*) FILTER (WHERE tsv IS NOT NULL) FROM {TABLE}")
    n, nt = cur.fetchone()
    if n * 2 < len(valid) or nt < n:
        c.rollback(); c.close()
        raise SystemExit(f'삽입 급감 방어: 실제 색인 {n}건(tsv {nt}건) < 유효자료 {len(valid)}건의 절반, 되돌림')
    c.commit()
    cur.execute(f"ANALYZE {TABLE}")
    c.commit()
    print(json.dumps({'rows': n, 'tsv_rows': nt, 'source': str(DATA)}, ensure_ascii=False))
    c.close()


def _q(q):
    return """WITH qq AS (SELECT websearch_to_tsquery('simple', %s) AS t)
      SELECT kind, page, title,
      ts_rank(tsv, (SELECT t FROM qq)) AS rank,
      (SELECT count(*) FROM unnest(string_to_array(%s, ' ')) AS w
        WHERE w <> '' AND title ILIKE '%%' || w || '%%') AS title_words
      FROM {t}
      WHERE tsv @@ (SELECT t FROM qq) OR title ILIKE %s OR body ILIKE %s
      ORDER BY title_words DESC, (title ILIKE %s) DESC,
               ts_rank(tsv, (SELECT t FROM qq)) DESC,
               length(title), length(body)
      LIMIT %s""".format(t=TABLE)


def search(q, limit=5, _conn=None):
    c = _conn or conn(); cur = c.cursor()
    cur.execute(f"SELECT count(*) FROM {TABLE}")
    if not cur.fetchone()[0]:
        if _conn is None:
            c.close()
        raise SystemExit('검색색인이 비어 있어요: build부터 실행하세요')
    like = '%' + q + '%'
    t0 = time.perf_counter()
    cur.execute(_q(q), (q, q, like, like, like, limit))
    out = cur.fetchall()
    ms = (time.perf_counter() - t0) * 1000
    if _conn is None:
        c.close()
    return [{'kind': k, 'page': p, 'title': t,
             'rank': round(float(r), 4), 'title_words': tw} for k, p, t, r, tw in out], ms


def baseline(q, rows):
    """이전 방식: 파이썬으로 data.json 전체를 훑어 부분 문자열 검사."""
    t0 = time.perf_counter()
    hits = [r for r in rows if q in r[2] or q in r[3]]
    ms = (time.perf_counter() - t0) * 1000
    return [{'kind': r[0], 'page': r[1], 'title': r[2]} for r in hits], ms


BENCH = [
    ('출입문 열림', '3. 전체 출입문 열림 불능시'),
    ('PSD', '5. PSD 열림 불능시'),
    ('제동', '7. 제동 불완해'),
    ('VVVF', '11. VVVF OFF 시'),
    ('주공기관', '21. 주공기관(MRP)파열시'),
]


def bench():
    rows = load_rows()
    c = conn(); cur = c.cursor()
    cur.execute(f"SELECT count(*) FROM {TABLE}")
    n = cur.fetchone()[0]
    # 웜업: 첫 호출의 연결·계획 준비 시간을 빼고 색인 조회만 잰다
    for q, _ in BENCH:
        search(q, 5, _conn=c)
    res = []
    for q, expect in BENCH:
        b, bms = baseline(q, rows)
        f, fms = search(q, 5, _conn=c)
        top = f[0]['title'] if f else ''
        top3 = [r['title'] for r in f[:3]]
        hit = any(expect.replace(' ', '')[:8] in t.replace(' ', '')[:14] for t in top3)
        res.append({'q': q, 'baseline_ms': round(bms, 3), 'fts_ms': round(fms, 3),
                    'baseline_hits': len(b), 'fts_hits': len(f),
                    'top1': top, 'top3': top3, 'expect': expect, 'hit': hit})
    c.close()
    hits = sum(1 for r in res if r['hit'])
    print(json.dumps({'ok': hits == len(res), 'rows_indexed': n, 'bench': res,
                      'baseline_ms_avg': round(sum(r['baseline_ms'] for r in res) / len(res), 3),
                      'fts_ms_avg': round(sum(r['fts_ms'] for r in res) / len(res), 3),
                      'top1_hits': hits, 'total': len(res)},
                     ensure_ascii=False, indent=1))
    return 0 if hits == len(res) else 1


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'bench'
    if cmd in ('-h','--help'):
        print(__doc__)
    elif cmd == 'build':
        build()
    elif cmd == 'search':
        q=' '.join(sys.argv[2:]).strip()
        if not q: raise SystemExit('검색어가 비었습니다')
        print(json.dumps(search(q)[0], ensure_ascii=False, indent=1))
    elif cmd == 'bench':
        raise SystemExit(bench())
    else:
        print(f'모르는 명령: {cmd} (build|search|bench)', file=sys.stderr); raise SystemExit(2)
