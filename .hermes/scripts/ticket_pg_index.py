#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""큐 티켓 앞머리(JSON)와 본문을 Postgres(hermes 5434)에 색인하고 변경을 감사기록으로 남긴다 (261217-DB18).

쓰는 법:
  python3 ticket_pg_index.py build            # 색인 갱신 + 변경 감사기록
  python3 ticket_pg_index.py search "교번앱"    # 본문·제목 검색 (시간 ms 출력)
  python3 ticket_pg_index.py json '{"owner":"any","project":"협업관제"}'
  python3 ticket_pg_index.py audit --limit 10  # 최근 감사기록
  python3 ticket_pg_index.py bench            # 검색 시간 표본

비밀번호는 ~/.hermes/runtime/config/db5434.env 에서만 읽는다(코드·로그·출력에 남기지 않는다).
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

Q = Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐')
FOLDERS = ['대기', '진행중', '완료', '보류', '보류_중복정리', '취소', '제안함', '증거']
TABLE = 'ticket_index'
AUDIT = 'ticket_index_audit'


def conn():
    sys.path.insert(0, '/home/fred9303/.hermes')
    from libs.core.db_config import get_operational_db_config
    import psycopg2
    c = get_operational_db_config()
    return psycopg2.connect(host=c['host'], port=c['port'], user=c['user'],
                            password=c['password'], dbname=c['dbname'], connect_timeout=5)


DDL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
  path text PRIMARY KEY,
  tid text, folder text, title text, status text, owner text, claimed_by text,
  prio text, project text, ready text,
  front jsonb NOT NULL DEFAULT '{{}}'::jsonb,
  body text,
  tsv tsvector,
  mtime double precision,
  indexed_at timestamp NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS {TABLE}_tsv_gin ON {TABLE} USING gin (tsv);
CREATE INDEX IF NOT EXISTS {TABLE}_front_gin ON {TABLE} USING gin (front jsonb_path_ops);
CREATE INDEX IF NOT EXISTS {TABLE}_tid_idx ON {TABLE} (tid);
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX IF NOT EXISTS {TABLE}_title_trgm ON {TABLE} USING gin (title gin_trgm_ops);
CREATE TABLE IF NOT EXISTS {AUDIT} (
  seq bigserial PRIMARY KEY,
  at timestamptz NOT NULL DEFAULT now(),
  path text NOT NULL, tid text,
  action text NOT NULL,           -- new | moved | changed | removed
  actor text, field text, old_value text, new_value text
);
CREATE INDEX IF NOT EXISTS {AUDIT}_at_idx ON {AUDIT} (at DESC);
"""


def _scalar(v):
    s = str(v).strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1]
    return s


def parse_ticket(p: Path):
    """앞머리(--- ... ---) 를 dict 로, 나머지를 본문으로. YAML 값이 단순 목록이면 list 로."""
    try:
        text = p.read_text(encoding='utf-8', errors='replace').replace('\x00', '')
    except OSError:
        return {}, ''
    front, body = {}, text
    if text.startswith('---'):
        lines = text.split('\n')
        end = None
        for i in range(1, min(len(lines), 80)):
            if lines[i].strip() == '---':
                end = i
                break
        if end:
            for ln in lines[1:end]:
                if ':' not in ln or ln.lstrip().startswith('#'):
                    continue
                k, v = ln.split(':', 1)
                k = k.strip()
                v = v.strip()
                if not k:
                    continue
                if v.startswith('[') and v.endswith(']'):
                    try:
                        front[k] = json.loads(v.replace("'", '"'))
                        continue
                    except Exception:
                        pass
                front[k] = _scalar(v)
            body = '\n'.join(lines[end + 1:])
    return front, body


def scan():
    """(path, folder, tid, front, body, mtime) 목록."""
    out = []
    for fo in FOLDERS:
        d = Q / fo
        if not d.exists():
            continue
        for p in d.rglob('*.md'):
            if p.name.startswith('_') or '/_' in str(p):
                continue
            front, body = parse_ticket(p)
            tid = front.get('id') or ''
            if not tid:
                import re
                m = re.search(r'(\d{6}-[0-9A-Za-z]+)', p.name)
                tid = m.group(1) if m else p.stem
            try:
                mt = p.stat().st_mtime
            except OSError:
                mt = 0
            out.append((str(p), fo, str(tid), front, body, mt))
    return out


def build(verbose=True):
    rows = scan()
    c = conn()
    cur = c.cursor()
    cur.execute(DDL)
    cur.execute(f"SELECT path, folder, status, owner, claimed_by, title, front, mtime, tid FROM {TABLE}")
    prev = {r[0]: r for r in cur.fetchall()}
    seen = set()
    n_new = n_chg = n_rem = 0
    for path, folder, tid, front, body, mt in rows:
        seen.add(path)
        status = str(front.get('status') or folder)
        owner = str(front.get('owner') or '')
        claimed = str(front.get('claimed_by') or '')
        title = str(front.get('title') or '')
        if not title:
            for _ln in body.splitlines():
                _t = _ln.strip()
                if _t.startswith('# '):
                    title = _t[2:].strip(); break
        prio = str(front.get('prio') or '')
        project = str(front.get('project') or '')
        ready = str(front.get('ready') or '')
        old = prev.get(path)
        actor = claimed or owner or 'sync'
        if old is None:
            cur.execute(
                f"INSERT INTO {TABLE} (path,tid,folder,title,status,owner,claimed_by,prio,project,ready,front,body,tsv,mtime) "
                f"VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,to_tsvector('simple', %s),%s)",
                (path, tid, folder, title, status, owner, claimed, prio, project, ready,
                 json.dumps(front, ensure_ascii=False), body, f"{title} {body}", mt))
            cur.execute(f"INSERT INTO {AUDIT} (path,tid,action,actor,field,new_value) VALUES (%s,%s,'new',%s,%s,%s)",
                        (path, tid, actor, 'title', title))
            n_new += 1
            continue
        o_folder, o_status, o_owner, o_claimed, o_title, o_front, o_mt = old[1], old[2], old[3], old[4], old[5], old[6], old[7]
        ch = []
        if o_folder != folder:
            if folder == '진행중' or o_folder == '진행중':
                pass
            ch.append(('folder', o_folder, folder))
        for fld, ov, nv in (('status', o_status, status), ('owner', o_owner, owner),
                            ('claimed_by', o_claimed, claimed), ('title', o_title, title)):
            if (ov or '') != (nv or ''):
                ch.append((fld, ov, nv))
        if (o_front or {}) != front:
            ch.append(('front', json.dumps(o_front, ensure_ascii=False)[:2000], json.dumps(front, ensure_ascii=False)[:2000]))
        if ch or abs((o_mt or 0) - mt) > 1e-6:
            cur.execute(
                f"UPDATE {TABLE} SET tid=%s,folder=%s,title=%s,status=%s,owner=%s,claimed_by=%s,prio=%s,project=%s,"
                f"ready=%s,front=%s::jsonb,body=%s,tsv=to_tsvector('simple',%s),mtime=%s,indexed_at=now() WHERE path=%s",
                (tid, folder, title, status, owner, claimed, prio, project, ready,
                 json.dumps(front, ensure_ascii=False), body, f"{title} {body}", mt, path))
            for fld, ov, nv in ch:
                cur.execute(f"INSERT INTO {AUDIT} (path,tid,action,actor,field,old_value,new_value) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            (path, tid, 'moved' if fld == 'folder' else 'changed', actor, fld, ov, nv))
            if ch:
                n_chg += 1
    for path, o in prev.items():
        if path not in seen:
            cur.execute(f"DELETE FROM {TABLE} WHERE path=%s", (path,))
            cur.execute(f"INSERT INTO {AUDIT} (path,tid,action,actor,field,old_value) VALUES (%s,%s,'removed','sync','folder',%s)",
                        (path, o[8] if len(o) > 8 else None, o[1]))
            n_rem += 1
    c.commit()
    cur.execute(f"SELECT count(*), count(*) FILTER (WHERE tsv IS NOT NULL) FROM {TABLE}")
    total = cur.fetchone()
    cur.execute(f"SELECT count(*) FROM {AUDIT}")
    na = cur.fetchone()[0]
    c.close()
    if verbose:
        print(json.dumps({'scanned': len(rows), 'indexed': total[0], 'tsv': total[1],
                          'new': n_new, 'changed': n_chg, 'removed': n_rem, 'audit_rows': na}, ensure_ascii=False))
    return {'scanned': len(rows), 'indexed': total[0], 'new': n_new, 'changed': n_chg,
            'removed': n_rem, 'audit_rows': na}


def search(q, limit=5):
    c = conn()
    cur = c.cursor()
    t0 = time.time()
    cur.execute(
        f"SELECT tid, folder, title, ts_rank(tsv, plainto_tsquery('simple', %s)) AS r, left(body, 90) "
        f"FROM {TABLE} WHERE tsv @@ plainto_tsquery('simple', %s) OR title ILIKE %s "
        f"ORDER BY r DESC, tid DESC LIMIT %s", (q, q, f'%{q}%', limit))
    rs = cur.fetchall()
    ms = (time.time() - t0) * 1000
    c.close()
    return rs, ms


def search_json(j, limit=10):
    c = conn()
    cur = c.cursor()
    t0 = time.time()
    cur.execute(f"SELECT tid, folder, title, status, owner FROM {TABLE} WHERE front @> %s::jsonb ORDER BY tid DESC LIMIT %s",
                (json.dumps(j, ensure_ascii=False), limit))
    rs = cur.fetchall()
    ms = (time.time() - t0) * 1000
    c.close()
    return rs, ms


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest='cmd')
    sub.add_parser('build')
    sp = sub.add_parser('search'); sp.add_argument('q'); sp.add_argument('--limit', type=int, default=5)
    sp = sub.add_parser('json'); sp.add_argument('j'); sp.add_argument('--limit', type=int, default=10)
    sp = sub.add_parser('audit'); sp.add_argument('--limit', type=int, default=10)
    sub.add_parser('bench')
    a = ap.parse_args()
    if a.cmd == 'build':
        build()
    elif a.cmd == 'search':
        rs, ms = search(a.q, a.limit)
        print(json.dumps({'q': a.q, 'ms': round(ms, 2), 'hits': len(rs)}, ensure_ascii=False))
        for r in rs:
            print(f"  [{r[0]}] {r[1]} | {r[2][:50]}")
    elif a.cmd == 'json':
        rs, ms = search_json(json.loads(a.j), a.limit)
        print(json.dumps({'filter': json.loads(a.j), 'ms': round(ms, 2), 'hits': len(rs)}, ensure_ascii=False))
        for r in rs:
            print(f"  [{r[0]}] {r[1]} | {r[3]} | {r[2][:50]}")
    elif a.cmd == 'audit':
        c = conn(); cur = c.cursor()
        cur.execute(f"SELECT seq, at, tid, action, actor, field, left(coalesce(old_value,''),30), left(coalesce(new_value,''),40) "
                    f"FROM {AUDIT} ORDER BY seq DESC LIMIT %s", (a.limit,))
        for r in cur.fetchall():
            print(r)
        c.close()
    elif a.cmd == 'bench':
        qs = ['교번앱', 'Redis', '사번 다중사용자', '디자인 시안', '브릿지']
        out = []
        for q in qs:
            rs, ms = search(q, 3)
            out.append((q, len(rs), round(ms, 2)))
        print(json.dumps({'bench': out, 'avg_ms': round(sum(x[2] for x in out) / len(out), 2)}, ensure_ascii=False))
    else:
        ap.print_help()


if __name__ == '__main__':
    main()
