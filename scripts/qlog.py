#!/usr/bin/env python3
"""조사기록 — 한 번 조사한 것을 다시 조사하지 않게 한다.

사용:
  qlog.py add --q "질문" --a "결론" [--ev "근거 경로"] [--tags a,b] [--agent keyring_2] [--ttl 180]
  qlog.py find "검색어" [--limit 5] [--all]
  qlog.py recent [--n 10]
  qlog.py stats
  qlog.py stale [--days 90]
  qlog.py backfill [--dry-run]

DB: ~/.hermes/investigation_log.db  (FTS5 trigram — 한국어 부분일치 OK)
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
DB = os.environ.get("QLOG_DB") or os.path.join(HOME, ".hermes", "investigation_log.db")
KST = timezone(timedelta(hours=9))


def now():
    return datetime.now(KST).strftime("%Y-%m-%d %H:%M")


def connect(path=DB, create=True):
    if not create and not os.path.exists(path):
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = sqlite3.connect(path, timeout=30)
    c.execute("PRAGMA journal_mode=WAL")
    if os.environ.get("HERMES_SQLITE_TUNE", "1") != "0":  # 261226 133탄 심화2탄 (HERMES_SQLITE_TUNE=0 롤백)
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA busy_timeout=5000")
        c.execute("PRAGMA cache_size=-4096")
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS entries(
          id INTEGER PRIMARY KEY,
          fp TEXT UNIQUE,          -- 질문 지문(중복 방지)
          question TEXT NOT NULL,
          answer TEXT NOT NULL,
          evidence TEXT DEFAULT '',
          tags TEXT DEFAULT '',
          agent TEXT DEFAULT '',
          source TEXT DEFAULT 'manual',
          created TEXT NOT NULL,
          last_used TEXT,
          uses INTEGER DEFAULT 0,
          ttl_days INTEGER DEFAULT 180
        );
        CREATE INDEX IF NOT EXISTS idx_entries_created ON entries(created);
        CREATE INDEX IF NOT EXISTS idx_entries_agent ON entries(agent);
        CREATE TABLE IF NOT EXISTS links(
          a INTEGER NOT NULL,
          b INTEGER NOT NULL,
          relation_type TEXT DEFAULT 'shared_topic',
          confidence REAL DEFAULT 0,
          evidence TEXT DEFAULT '',
          created TEXT NOT NULL,
          PRIMARY KEY (a,b)
        );
        CREATE INDEX IF NOT EXISTS idx_links_a ON links(a);
        CREATE INDEX IF NOT EXISTS idx_links_b ON links(b);
        CREATE TABLE IF NOT EXISTS hits(
          id INTEGER PRIMARY KEY,
          entry_id INTEGER NOT NULL,
          ts TEXT NOT NULL,
          by_agent TEXT DEFAULT '',
          query TEXT DEFAULT ''
        );
        """
    )
    # FTS5 trigram (한국어 부분일치). 없으면 만들고, 실패하면 LIKE 로 대체.
    try:
        c.execute(
            """CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
                 question, answer, tags, content='entries', content_rowid='id',
                 tokenize='trigram')"""
        )
        c.execute(
            """CREATE TRIGGER IF NOT EXISTS entries_ai AFTER INSERT ON entries BEGIN
                 INSERT INTO entries_fts(rowid, question, answer, tags)
                 VALUES (new.id, new.question, new.answer, new.tags);
               END;"""
        )
        c.execute(
            """CREATE TRIGGER IF NOT EXISTS entries_ad AFTER DELETE ON entries BEGIN
                 INSERT INTO entries_fts(entries_fts, rowid, question, answer, tags)
                 VALUES('delete', old.id, old.question, old.answer, old.tags);
               END;"""
        )
        c.execute(
            """CREATE TRIGGER IF NOT EXISTS entries_au AFTER UPDATE ON entries BEGIN
                 INSERT INTO entries_fts(entries_fts, rowid, question, answer, tags)
                 VALUES('delete', old.id, old.question, old.answer, old.tags);
                 INSERT INTO entries_fts(rowid, question, answer, tags)
                 VALUES (new.id, new.question, new.answer, new.tags);
               END;"""
        )
        c.execute("SELECT count(*) FROM entries_fts LIMIT 1")
    except sqlite3.Error:
        pass
    c.commit()
    return c


def norm(s):
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def fingerprint(q):
    return hashlib.sha1(norm(q).encode("utf-8")).hexdigest()[:16]



STOP = set("""그리고 그러나 하지만 이거 저거 이것 무엇 어디 언제 왜 어떻게 우리 지금 그냥 좀 더 잘 안 못
파일 앱 티켓 기록 문제 확인 방법 결과 과정 원인 때거 수 있 하 되 이 그 저""".split())


def _tokens(text):
    ws = re.findall(r"[가-힣]{2,}|[A-Za-z_][A-Za-z0-9_.]{2,}", (text or "").lower())
    return {w for w in ws if w not in STOP}


def autolink(c, new_id, question, answer, tags):
    mine = _tokens(question + " " + answer) | {t.strip().lower() for t in (tags or "").split(",") if t.strip()}
    if not mine:
        return 0
    rows = c.execute("SELECT id, question, answer, tags FROM entries WHERE id != ? ORDER BY id DESC LIMIT 400", (new_id,)).fetchall()
    made = 0
    for rid, rq, ra, rt in rows:
        theirs = _tokens((rq or "") + " " + (ra or "")) | {t.strip().lower() for t in (rt or "").split(",") if t.strip()}
        shared = mine & theirs
        if len(shared) < 2:
            continue
        conf = min(1.0, len(shared) / 6.0)
        ev = ", ".join(sorted(shared)[:5])
        a, b = (new_id, rid) if new_id < rid else (rid, new_id)
        try:
            c.execute("INSERT OR IGNORE INTO links(a,b,relation_type,confidence,evidence,created) VALUES(?,?,?,?,?,?)",
                      (a, b, "shared_topic", round(conf, 3), ev, now()))
            made += 1
        except Exception:
            pass
        if made >= 8:
            break
    return made


def relink_all(c, limit=0):
    rows = c.execute("SELECT id, question, answer, tags FROM entries ORDER BY id").fetchall()
    if limit:
        rows = rows[-limit:]
    total = 0
    for rid, rq, ra, rt in rows:
        total += autolink(c, rid, rq, ra, rt)
    c.commit()
    return total


def cmd_related(a):
    c = connect()
    e = c.execute("SELECT id, question, answer FROM entries WHERE id=?", (a.id,)).fetchone()
    if not e:
        print(json.dumps({"ok": False, "error": "그 id 기록이 없습니다"}, ensure_ascii=False))
        return 1
    if a.link:
        n = autolink(c, a.id, e[1], e[2], "")
        c.commit()
        print(json.dumps({"ok": True, "id": a.id, "linked_now": n}, ensure_ascii=False))
        return 0
    rows = c.execute(
        """SELECT l.confidence, l.evidence, x.id, x.question, x.answer
           FROM links l JOIN entries x ON x.id = CASE WHEN l.a=? THEN l.b ELSE l.a END
           WHERE l.a=? OR l.b=? ORDER BY l.confidence DESC, x.uses DESC LIMIT ?""",
        (a.id, a.id, a.id, a.limit)).fetchall()
    out = [{"id": r[2], "question": r[3], "answer": (r[4] or "")[:160],
            "shared": r[1], "confidence": r[0]} for r in rows]
    print(json.dumps({"ok": True, "id": a.id, "question": e[1], "related": out}, ensure_ascii=False, indent=1))
    return 0

def cmd_add(a):
    c = connect()
    fp = fingerprint(a.q)
    row = c.execute("SELECT id, question, answer FROM entries WHERE fp=?", (fp,)).fetchone()
    if row:
        # 같은 질문이 이미 있다 → 답을 새 것으로 갱신하고 재사용 횟수를 올린다
        c.execute(
            "UPDATE entries SET answer=?, evidence=?, tags=?, agent=?, created=?, last_used=? WHERE id=?",
            (a.a, a.ev, a.tags, a.agent, now(), now(), row[0]),
        )
        try:
            _n = autolink(c, row[0], a.q, a.a, a.tags)
        except Exception:
            _n = 0
        c.commit()
        print(json.dumps({"ok": True, "action": "updated", "id": row[0], "linked": _n}, ensure_ascii=False))
        return 0
    cur = c.execute(
        """INSERT INTO entries(fp, question, answer, evidence, tags, agent, source, created, ttl_days)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        (fp, a.q, a.a, a.ev, a.tags, a.agent, a.source, now(), a.ttl),
    )
    try:
        _n = autolink(c, cur.lastrowid, a.q, a.a, a.tags)
    except Exception:
        _n = 0
    c.commit()
    print(json.dumps({"ok": True, "action": "added", "id": cur.lastrowid, "linked": _n}, ensure_ascii=False))
    return 0


def _fts_query(q):
    # trigram 은 3글자 이상 질의가 필요하다. 짧으면 LIKE 로.
    toks = [t for t in re.split(r"\s+", q.strip()) if t]
    if not toks:
        return None, []
    if any(len(t) < 3 for t in toks):
        return None, toks
    # OR 로 넓게 잡고 bm25 점수로 줄 세운다(AND 는 띄어쓰기만 달라도 0건이 된다).
    expr = " OR ".join('"%s"' % t.replace('"', "") for t in toks)
    return expr, toks


STATUS_KR = {"raw": "새 기록", "saved": "확인됨", "verified": "검증됨", "active": "쓰는 중"}


def _status_raw(c, rid):
    try:
        row = c.execute("SELECT status FROM entries WHERE id=?", (rid,)).fetchone()
        return (row[0] if row else "") or "raw"
    except Exception:
        return "raw"


def _status_of(c, rid):
    return STATUS_KR.get(_status_raw(c, rid), _status_raw(c, rid))


def cmd_find(a):
    c = connect(create=False)
    if c is None:
        print(json.dumps({"ok": False, "reason": "db 없음"}, ensure_ascii=False))
        return 1
    expr, toks = _fts_query(a.query)
    rows = []
    if expr:
        # 흔한 낱말(파일·앱·티켓)이 bm25 순위를 지배해 정작 원하는 기록이 묻힌다.
        # 넉넉히 받아 '모든 토큰이 다 나오는 것'을 앞으로 재정렬한다(2026-12-14).
        wide = max(a.limit * 12, 60)
        try:
            cand = c.execute(
                """SELECT e.id, e.question, e.answer, e.evidence, e.agent, e.created,
                          e.uses, e.ttl_days, bm25(entries_fts) AS score
                   FROM entries_fts f JOIN entries e ON e.id=f.rowid
                   WHERE entries_fts MATCH ? AND e.status != 'dup' ORDER BY score LIMIT ?""",
                (expr, wide),
            ).fetchall()
        except sqlite3.Error:
            cand = []
        low = [t.lower() for t in toks]
        def covered(r):
            blob = ((r[1] or "") + " " + (r[2] or "")).lower()
            return sum(1 for t in low if t in blob)
        if len(low) > 1 and cand:
            cand.sort(key=lambda r: (-covered(r), r[8]))
        rows = cand[: a.limit]
    if not rows:
        # 띄어쓰기·조사가 달라도 걸리게 토큰별 OR 로 찾는다.
        conds, params = [], []
        for t in toks:
            conds.append("(question LIKE ? OR answer LIKE ? OR tags LIKE ?)")
            params += ["%" + t + "%"] * 3
        where = " OR ".join(conds) if conds else "1=0"
        wide2 = max(a.limit * 12, 60)
        cand = c.execute(
            """SELECT id, question, answer, evidence, agent, created, uses, ttl_days, 0
               FROM entries WHERE (%s) AND COALESCE(status,'') != 'dup'
               ORDER BY uses DESC, created DESC LIMIT ?""" % where,
            tuple(params) + (wide2,),
        ).fetchall()
        # 흔한 낱말이 많은 기록이 uses 로 앞서는 것을 막는다(2026-12-14).
        low = [t.lower() for t in toks]
        if len(low) > 1 and cand:
            def _cov(r):
                blob = ((r[1] or "") + " " + (r[2] or "")).lower()
                return sum(1 for t in low if t in blob)
            RANK = {"verified": 0, "saved": 1, "raw": 2}
            cand = sorted(cand, key=lambda r: (-_cov(r), RANK.get(_status_raw(c, r[0]), 2), -(r[6] or 0)))
        rows = cand[: a.limit]
    if not rows:
        print(json.dumps({"ok": True, "hits": [], "note": "기록 없음 — 새로 조사해도 됨"}, ensure_ascii=False))
        return 0
    # 조회 기록을 남긴다(재사용률 측정용)
    ts = now()
    for r in rows:
        c.execute("INSERT INTO hits(entry_id, ts, by_agent, query) VALUES(?,?,?,?)", (r[0], ts, a.agent, a.query))
        c.execute("UPDATE entries SET uses=uses+1, last_used=? WHERE id=?", (ts, r[0]))
    c.commit()
    out = []
    for r in rows:
        created = r[5] or ""
        ttl = r[7] or 180
        try:
            age = (datetime.now(KST) - datetime.strptime(created, "%Y-%m-%d %H:%M").replace(tzinfo=KST)).days
        except Exception:
            age = -1
        out.append(
            {
                "id": r[0],
                "question": r[1],
                "answer": r[2],
                "evidence": r[3],
                "agent": r[4],
                "created": created,
                "age_days": age,
                "stale": (age > ttl) if age >= 0 else False,
                "uses": r[6],
                "status": _status_of(c, r[0]),
            }
        )
    # 1위 기록에 이어진 기록을 함께 보여 준다(5435 relations 방식, 2026-12-14).
    if out:
        try:
            nb = c.execute(
                """SELECT l.evidence, x.id, x.question
                   FROM links l JOIN entries x ON x.id = CASE WHEN l.a=? THEN l.b ELSE l.a END
                   WHERE l.a=? OR l.b=? ORDER BY l.confidence DESC LIMIT 3""",
                (out[0]["id"], out[0]["id"], out[0]["id"])).fetchall()
            if nb:
                out[0]["also"] = [{"id": x[1], "question": x[2], "shared": x[0]} for x in nb]
        except Exception:
            pass
    print(json.dumps({"ok": True, "hits": out, "count": len(out)}, ensure_ascii=False, indent=1))
    return 0


def cmd_recent(a):
    c = connect(create=False)
    if c is None:
        print("기록 없음")
        return 0
    for r in c.execute(
        "SELECT id, created, agent, question, uses FROM entries ORDER BY id DESC LIMIT ?", (a.n,)
    ):
        print("%3d  %s  %-10s  %s  (조회 %d)" % (r[0], r[1], r[2] or "-", r[3][:70], r[4]))
    return 0


def cmd_stats(a):
    c = connect(create=False)
    if c is None:
        print(json.dumps({"entries": 0}, ensure_ascii=False))
        return 0
    total = c.execute("SELECT count(*) FROM entries").fetchone()[0]
    hit_total = c.execute("SELECT count(*) FROM hits").fetchone()[0]
    reused = c.execute("SELECT count(*) FROM entries WHERE uses>0").fetchone()[0]
    used_sum = c.execute("SELECT COALESCE(sum(uses),0) FROM entries").fetchone()[0]
    week = (datetime.now(KST) - timedelta(days=7)).strftime("%Y-%m-%d")
    new_week = c.execute("SELECT count(*) FROM entries WHERE created>=?", (week,)).fetchone()[0]
    hit_week = c.execute("SELECT count(*) FROM hits WHERE ts>=?", (week,)).fetchone()[0]
    by_agent = c.execute(
        "SELECT COALESCE(NULLIF(agent,''),'-'), count(*) FROM entries GROUP BY 1 ORDER BY 2 DESC LIMIT 8"
    ).fetchall()
    print(
        json.dumps(
            {
                "entries": total,
                "entries_last_7d": new_week,
                "lookups_total": hit_total,
                "lookups_last_7d": hit_week,
                "reused_entries": reused,
                "reuse_rate": round(reused / total * 100, 1) if total else 0,
                "reuse_count": used_sum,
                "by_agent": {k: v for k, v in by_agent},
            },
            ensure_ascii=False,
            indent=1,
        )
    )
    return 0


def cmd_stale(a):
    c = connect(create=False)
    if c is None:
        print("기록 없음")
        return 0
    cut = (datetime.now(KST) - timedelta(days=a.days)).strftime("%Y-%m-%d")
    rows = c.execute(
        "SELECT id, created, question FROM entries WHERE created < ? ORDER BY created LIMIT ?", (cut, a.n)
    ).fetchall()
    print("기준 %s 이전 기록 %d건 (다시 확인 필요)" % (cut, len(rows)))
    for r in rows:
        print("  %3d  %s  %s" % (r[0], r[1], r[2][:70]))
    return 0


# ---------- 기존 자료에서 채우기 ----------
def _from_tickets(c, dry):
    """완료 티켓의 진행 기록(원인·과정·결과)에서 조사성 지식을 뽑는다."""
    base = "/home/fred9303/.hermes/local_queue/백로그_큐/완료"
    if not os.path.isdir(base):
        return 0, 0
    n = 0
    skipped = 0
    files = []
    try:
        # 2026-12-18 keyring_3(지우님 지시: 조사기록 자동 남기기):
        # 완료 티켓의 대부분이 완료/<앱>/폴더 안에 있어 listdir(base) 만 보면
        # 20건만 읽고 1,100여건을 건너뛰어 자동 적재가 조용히 비었다(261217-143·261218-13 누락 실측).
        for _root, _dirs, _fs in os.walk(base):
            for _f in _fs:
                if _f.endswith(".md") and ".bak" not in _f:
                    files.append(os.path.join(_root, _f))
    except OSError:
        return 0, 0
    files.sort()
    for p in files[:2000]:
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        # 진행 기록 절만 본다
        idx = txt.rfind("## 진행 기록")
        block = txt[idx:] if idx >= 0 else ""
        if not block:
            continue

        def grab(label):
            m = re.search(r"^[-*]\s*%s\s*[:：]\s*(.+)$" % re.escape(label), block, re.M)
            return m.group(1).strip() if m else ""

        cause, process = grab("원인"), grab("과정")
        result, check = grab("결과"), grab("확인 방법")
        if not (cause or process or result):
            skipped += 1
            continue
        _fn = os.path.basename(p)
        title = re.sub(r"^(auto_)?\d{6}-\d+_?", "", _fn[:-3]).replace("_", " ")
        q = "티켓 %s: %s" % (re.search(r"(\d{6}-\d+)", _fn).group(1) if re.search(r"(\d{6}-\d+)", _fn) else "", title[:70])
        parts = []
        if cause:
            parts.append("원인: " + cause)
        if process:
            parts.append("과정: " + process)
        if result:
            parts.append("결과: " + result)
        if check:
            parts.append("확인: " + check)
        ans = "\n".join(parts)
        if len(ans) < 40:
            skipped += 1
            continue
        fp = fingerprint(q)
        exists = c.execute("SELECT 1 FROM entries WHERE fp=?", (fp,)).fetchone()
        if exists:
            skipped += 1
            continue
        n += 1
        if dry:
            continue
        c.execute(
            """INSERT INTO entries(fp, question, answer, evidence, tags, agent, source, created, ttl_days)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (fp, q, ans, p, "티켓,완료기록", "", "ticket", now(), 365),
        )
    return n, skipped


def _from_index(c, dry):
    """기존 조사지도(INDEX.yaml) 중 살아있는 항목만 옮긴다."""
    p = os.path.join(HOME, ".hermes", "governance", "investigation", "INDEX.yaml")
    if not os.path.exists(p):
        return 0, 0
    try:
        import yaml
    except ImportError:
        return 0, 0
    try:
        d = yaml.safe_load(open(p, encoding="utf-8")) or {}
    except Exception:
        return 0, 0
    alive_status = {"확정", "검증완료", "검증됨", "verified", "완료", "completed"}
    n = skipped = 0
    for a in d.get("areas") or []:
        if a.get("status") not in alive_status:
            skipped += 1
            continue
        path = a.get("path") or ""
        if not path:
            skipped += 1
            continue
        title = a.get("title") or os.path.basename(path)
        q = "정본 확인: %s" % title[:70]
        ans = "정본 위치: %s\n상태: %s / 마지막 확인: %s" % (
            path,
            a.get("status"),
            a.get("last_verified", "?"),
        )
        fp = fingerprint(q)
        if c.execute("SELECT 1 FROM entries WHERE fp=?", (fp,)).fetchone():
            skipped += 1
            continue
        n += 1
        if dry:
            continue
        c.execute(
            """INSERT INTO entries(fp, question, answer, evidence, tags, agent, source, created, ttl_days)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (fp, q, ans, os.path.join(HOME, ".hermes", path), "정본,조사지도", "", "index", now(), 365),
        )
    return n, skipped


def cmd_backfill(a):
    c = connect()
    t_n, t_s = _from_tickets(c, a.dry_run)
    i_n, i_s = _from_index(c, a.dry_run)
    if not a.dry_run:
        c.commit()
    d_n = 0
    if not a.dry_run:
        # 2026-12-17 ORG04: 비슷한 질문+답 중복을 만든 자리에서 계속 정리한다(30분 타이머 backfill).
        try:
            import argparse as _ap
            import io as _io
            import contextlib as _cl
            _buf = _io.StringIO()
            with _cl.redirect_stdout(_buf):
                cmd_dedup(_ap.Namespace(apply=True))
            _r = json.loads(_buf.getvalue().strip().splitlines()[-1])
            d_n = _r.get("marked_dup", 0)
        except Exception:
            d_n = 0
    print(
        json.dumps(
            {
                "ok": True,
                "dry_run": bool(a.dry_run),
                "from_tickets": {"added": t_n, "skipped": t_s},
                "from_index": {"added": i_n, "skipped": i_s},
                "auto_dedup": d_n,
            },
            ensure_ascii=False,
        )
    )
    return 0



def _dedup_tokens(text):
    ws = re.findall(r"[가-힣]{2,}|[A-Za-z_][A-Za-z0-9_.]{2,}", (text or "").lower())
    return {w for w in ws if w not in STOP}


def cmd_dedup(a):
    """비슷한 질문+답이 여러 번 쌓인 기록을 하나로 묶는다(삭제 아님, status='dup')."""
    c = connect()
    cols = {r[1] for r in c.execute("PRAGMA table_info(entries)")}
    if "dup_of" not in cols:
        c.execute("ALTER TABLE entries ADD COLUMN dup_of TEXT DEFAULT ''")
        c.commit()
    rows = c.execute(
        "SELECT id, question, answer, status, uses, created FROM entries "
        "WHERE COALESCE(status,'') != 'dup' ORDER BY id"
    ).fetchall()
    n = len(rows)
    qs = {r[0]: _dedup_tokens(r[1]) for r in rows}
    an = {r[0]: _dedup_tokens(r[2]) for r in rows}
    parent = {r[0]: r[0] for r in rows}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def uni(x, y):
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[ry] = rx

    ids = [r[0] for r in rows]
    for i in range(n):
        a_id = ids[i]
        qa = qs[a_id]
        if not qa:
            continue
        for j in range(i + 1, n):
            b_id = ids[j]
            qb = qs[b_id]
            if not qb:
                continue
            inter = len(qa & qb)
            if inter * 100 < len(qa | qb) * 86:      # 질문 유사도 0.86 미만
                continue
            aa, ab = an[a_id], an[b_id]
            if not aa or not ab:
                continue
            union = len(aa | ab)
            if union and len(aa & ab) / union < 0.8:  # 답 유사도 0.8 미만
                continue
            uni(a_id, b_id)

    groups = {}
    for r in rows:
        groups.setdefault(find(r[0]), []).append(r)

    RANK = {"verified": 0, "saved": 1, "raw": 2}
    keep, drop = [], []
    for root, g in groups.items():
        if len(g) < 2:
            continue
        g.sort(key=lambda r: (RANK.get(r[3] or "raw", 3), -(r[4] or 0), r[5] or ""), reverse=False)
        # keep: 상태가 가장 높고, uses 많고, 최신
        g.sort(key=lambda r: (RANK.get(r[3] or "raw", 3), -(r[4] or 0), -(len(r[5] or ""))))
        keeper = g[0]
        keep.append((keeper[0], len(g)))
        for r in g[1:]:
            drop.append((r[0], keeper[0], r[1][:60]))

    print(json.dumps({
        "ok": True, "total": n, "groups": len(keep),
        "duplicates": len(drop), "apply": bool(a.apply),
        "sample": [{"drop": d[0], "keep": d[1], "q": d[2]} for d in drop[:8]],
    }, ensure_ascii=False, indent=1))

    if not a.apply:
        print("\n보기만 했습니다. 실제로 표시하려면 --apply")
        return 0

    ts = now()
    for did, kid, _ in drop:
        c.execute("UPDATE entries SET status='dup', dup_of=?, promoted_at=? WHERE id=?",
                  (str(kid), ts, did))
    c.commit()
    left = c.execute("SELECT count(*) FROM entries WHERE COALESCE(status,'')!='dup'").fetchone()[0]
    print(json.dumps({"ok": True, "marked_dup": len(drop), "active_left": left}, ensure_ascii=False))
    return 0

def main():
    ap = argparse.ArgumentParser(description="조사기록")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("add")
    p.add_argument("--q", required=True, help="조사한 질문")
    p.add_argument("--a", required=True, help="결론")
    p.add_argument("--ev", default="", help="근거 경로")
    p.add_argument("--tags", default="", help="태그 쉼표")
    p.add_argument("--agent", default="")
    p.add_argument("--source", default="manual")
    p.add_argument("--ttl", type=int, default=180)
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("find")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--agent", default="")
    p.add_argument("--all", action="store_true")
    p.set_defaults(func=cmd_find)

    p = sub.add_parser("recent")
    p.add_argument("--n", type=int, default=10)
    p.set_defaults(func=cmd_recent)

    p = sub.add_parser("stats")
    p.set_defaults(func=cmd_stats)

    p = sub.add_parser("stale")
    p.add_argument("--days", type=int, default=90)
    p.add_argument("--n", type=int, default=30)
    p.set_defaults(func=cmd_stale)

    p = sub.add_parser("relink")
    p.add_argument("--limit", type=int, default=0, help="최근 N건만(0=전체)")
    p.set_defaults(func=lambda a: (print(json.dumps({"ok": True, "links": relink_all(connect(), a.limit)}, ensure_ascii=False)) or 0))

    p = sub.add_parser("related")
    p.add_argument("id", type=int)
    p.add_argument("--limit", type=int, default=8)
    p.add_argument("--link", action="store_true", help="이 기록의 연결을 지금 계산해 채운다")
    p.set_defaults(func=cmd_related)

    p = sub.add_parser("backfill")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_backfill)

    p = sub.add_parser("dedup")
    p.add_argument("--apply", action="store_true")
    p.set_defaults(func=cmd_dedup)

    a = ap.parse_args()
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
