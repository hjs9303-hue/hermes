#!/usr/bin/env python3
"""협업 기록 지식검색 — 완료 티켓·증거·공유 규칙 문서를 Postgres(pgvector)에 색인하고 비슷한 옛 기록을 찾는다.

- 임베딩: 외부 모델 없이 로컬 해시 임베딩(문자 3-gram + 단어 토큰 → 512차원, L2 정규화). 결정적이고 토큰 0.
- DB: 5435 지식 정본(personalos), db_config.get_knowledge_db_config() — 비밀번호는 파일에서만 읽는다.
- 표: collab_docs(id, kind, path, title, body, vec vector(512), mtime, indexed_at)
- 쓰는 법:
    collab_kb.py build            # 전체 재색인(변경분 upsert·사라진 것 삭제)
    collab_kb.py search "질의"    # 비슷한 옛 기록 5건
    collab_kb.py stats
- 다른 스크립트에서: from collab_kb import search, related_lines
"""
import sys, os, re, json, math, hashlib, time
from pathlib import Path

SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
QUEUE = SHARE / "백로그_큐"
DIM = 512
BODY_MAX = 2600

sys.path.insert(0, "/home/fred9303/.hermes/libs")


def _db():
    import psycopg2
    from core import db_config
    cn = psycopg2.connect(**db_config.get_knowledge_db_config())
    cn.autocommit = True
    return cn


def _tokens(text):
    """한글·영문 단어 + 문자 3-gram. 한국어는 형태소 분석기 없이도 3-gram 이 비슷한 말을 잘 잡는다.

    깨진 값(숫자·None·바이트)은 예외를 내지 않고 토큰 없음([])으로 넘긴다.
    """
    if not isinstance(text, str):
        return []
    t = text.lower()
    words = re.findall(r"[0-9a-z가-힣]{2,}", t)
    out = list(words)
    for w in words:
        if len(w) >= 3:
            for i in range(len(w) - 2):
                out.append(w[i:i + 3])
    return out


def embed(text):
    """해시 임베딩(512차원): 토큰마다 해시 위치에 가중치 누적. 같은 글이면 언제나 같은 벡터."""
    import numpy as np
    v = np.zeros(DIM, dtype="float32")
    for tok in _tokens(text):
        h = int(hashlib.md5(tok.encode("utf-8")).hexdigest()[:8], 16)
        idx = h % DIM
        sign = 1.0 if (h >> 8) & 1 else -1.0
        v[idx] += sign * (1.0 if len(tok) > 3 else 0.5)
    n = float(np.linalg.norm(v))
    if n > 0:
        v /= n
    return v


def _fm(text, key):
    if not isinstance(text, str) or not isinstance(key, str):
        return ""
    try:
        m = re.search(rf'^{key}:\s*"?([^"\n]*)"?\s*$', text, re.M)
    except re.error:
        return ""
    return m.group(1).strip() if m else ""


def _doc_text(path):
    try:
        t = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return "", ""
    title = _fm(t, "title") or path.stem
    body = re.sub(r"^---.*?---", "", t, count=1, flags=re.S)[:BODY_MAX]
    # 00: 바이너리 섞인 증거 파일에 NUL 이 있어 psycopg2 가 거부한다
    body = body.replace("\x00", "").replace("\ufeff", "")
    title = title.replace("\x00", "")
    return title, body


def _scan():
    docs = []
    for p in QUEUE.glob("완료/**/*.md"):
        docs.append(("ticket", p))
    for p in QUEUE.glob("증거/**/*.md"):
        docs.append(("evidence", p))
    for p in SHARE.glob("*.md"):
        docs.append(("rule", p))
    out = []
    for kind, p in docs:
        try:
            st = p.stat()
        except OSError:
            continue
        out.append((kind, p, st.st_size, st.st_mtime))
    return out


def ensure_table(cn):
    cur = cn.cursor()
    cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS collab_docs(
            id TEXT PRIMARY KEY,
            kind TEXT,
            path TEXT,
            title TEXT,
            body TEXT,
            vec vector(%d),
            mtime DOUBLE PRECISION,
            indexed_at TIMESTAMPTZ DEFAULT now()
        )""" % DIM)


def build(verbose=True):
    cn = _db()
    ensure_table(cn)
    cur = cn.cursor()
    cur.execute("SELECT id, mtime FROM collab_docs")
    have = dict(cur.fetchall() or [])
    seen = set()
    added = updated = skipped = 0
    rows = _scan()
    if not rows:
        # 261220-1744D: 빈 스캔(NAS 안 붙음 등)으로 기존 색인을 전부 지우지 않는다
        cn.close()
        raise RuntimeError("스캔 0건이라 기존 지식색인을 그대로 둬요 (삭제 안 함)")
    # 261220-1826B: 한 종류만 스캔 0건(부분 NAS 장애 등)이면 그 종류 색인이
    # gone 삭제로 전부 사라진다. 쓰기 전에 종류별로 대조해 중단한다.
    _scanned_kinds = {k for k, *_ in rows}
    _have_kinds = {k.split(":", 1)[0] for k in have}
    _missing = sorted(_have_kinds - _scanned_kinds)
    if _missing:
        cn.close()
        raise RuntimeError("부분 스캔 의심(%s 0건)이라 기존 지식색인을 그대로 둬요 (삭제 안 함)" % ",".join(_missing))
    to_add = []
    for kind, p, size, mtime in rows:
        did = f"{kind}:{p}"
        seen.add(did)
        # 261220-415: 색인시각이 비었거나 문자면 건너뛰지 말고 다시 색인한다
        try:
            _same = did in have and abs(float(have[did]) - mtime) < 1e-6
        except (TypeError, ValueError):
            _same = False
        if _same:
            skipped += 1
            continue
        title, body = _doc_text(p)
        vec = embed(title + "\n" + body)
        to_add.append((did, kind, str(p), title[:200], body, vec.tolist(), mtime))
    for i in range(0, len(to_add), 100):
        chunk = to_add[i:i + 100]
        for did, kind, path, title, body, vec, mtime in chunk:
            cur.execute("""
                INSERT INTO collab_docs(id, kind, path, title, body, vec, mtime)
                VALUES (%s,%s,%s,%s,%s,%s::vector,%s)
                ON CONFLICT (id) DO UPDATE SET kind=EXCLUDED.kind, path=EXCLUDED.path,
                    title=EXCLUDED.title, body=EXCLUDED.body, vec=EXCLUDED.vec,
                    mtime=EXCLUDED.mtime, indexed_at=now()""",
                        (did, kind, path, title, body, json.dumps(vec), mtime))
            if did in have:
                updated += 1
            else:
                added += 1
    gone = [k for k in have if k not in seen]
    # 261220-1826B: 기존의 절반 넘게 사라진 스캔은 장애로 보고 삭제를 건너뛴다
    if have and len(gone) > len(have) // 2:
        gone = []
    for k in gone:
        cur.execute("DELETE FROM collab_docs WHERE id=%s", (k,))
    cur.execute("SELECT count(*) FROM collab_docs")
    total = cur.fetchone()[0]
    cn.close()
    res = {"docs_total": total, "added": added, "updated": updated, "skipped": skipped,
           "removed": len(gone), "scanned": len(rows)}
    if verbose:
        print(json.dumps(res, ensure_ascii=False))
    return res


def _qwords(q):
    if not isinstance(q, str):
        return []
    return [w for w in set(re.findall(r"[0-9a-z가-힣]{2,}", q.lower())) if len(w) >= 2]


def search(q, limit=5, kinds=None):
    """벡터(해시 임베딩) 후보 60건을 뽑아 단어 일치로 다시 매긴다(혼합 점수).

    해시 임베딩은 글자 3-gram 만 보므로 '가사 별칭' 같은 말을 잘 못 가린다.
    질의 단어가 제목·본문에 그대로 있으면 가점해 실제로 찾던 기록이 위로 오게 한다.

    깨진 질의(문자열이 아니거나 토큰이 하나도 없음)는 DB 를 치지 않고 빈 결과를 준다.
    """
    if not isinstance(q, str) or not _tokens(q):
        return []
    # 261220-383: 결과개수 음수는 빈 결과, 숫자가 아니면 기본 5개
    try:
        lim = 5 if isinstance(limit, bool) else int(limit)
    except (TypeError, ValueError, OverflowError):
        lim = 5
    if lim <= 0:
        return []
    cn = _db()
    ensure_table(cn)
    cur = cn.cursor()
    vec = embed(q)
    sql = "SELECT id, kind, title, path, round((1 - (vec <=> %s::vector))::numeric, 3) AS sim, body FROM collab_docs"
    args = [json.dumps(vec.tolist())]
    if kinds:
        sql += " WHERE kind = ANY(%s)"
        args.append([kinds] if isinstance(kinds, str) else list(kinds))
    sql += " ORDER BY vec <=> %s::vector LIMIT 80"
    args += [json.dumps(vec.tolist())]
    cur.execute(sql, args)
    rows = cur.fetchall()
    cn.close()
    qw = _qwords(q)
    scored = []
    for r in rows:
        try:
            sim = float(r[4])
        except (TypeError, ValueError):
            sim = 0.0
        t_title = r[2] if isinstance(r[2], str) else ""
        t_body = r[5] if isinstance(r[5], str) else ""
        hay = (t_title + " " + t_body).lower()
        hit = sum(1 for w in qw if w in hay)
        score = sim + 0.12 * hit
        scored.append({"id": r[0], "kind": r[1], "title": r[2], "path": r[3],
                       "sim": sim, "word_hits": hit, "score": round(score, 3)})
    scored.sort(key=lambda x: -x["score"])
    return scored[:lim]


def related_lines(q, limit=3, min_sim=0.05):
    """선작업 메모에 붙일 한 줄 목록. 실패하면 빈 목록(검수를 막지 않는다)."""
    try:
        hits = search(q, limit=limit)
        return [h for h in hits if h["score"] >= min_sim]
    except Exception:
        return []


def stats():
    cn = _db()
    ensure_table(cn)
    cur = cn.cursor()
    cur.execute("SELECT kind, count(*) FROM collab_docs GROUP BY kind ORDER BY 2 DESC")
    by = cur.fetchall()
    cur.execute("SELECT count(*) FROM collab_docs")
    total = cur.fetchone()[0]
    cn.close()
    print(json.dumps({"total": total, "by_kind": {k: n for k, n in by}}, ensure_ascii=False))


USAGE = "사용법: collab_kb.py [build | search 질의 | stats]  (인자 없음: build)"

def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if a and a[0] in ("-h", "--help"):
        if len(a) > 1:
            print(USAGE, file=sys.stderr); return 2
        print(USAGE); return 0
    try:
        if not a or a == ["build"]:
            build()
        elif a[0] == "search":
            q = " ".join(a[1:]).strip()
            if not q:
                print(USAGE, file=sys.stderr); return 2
            for h in search(q):
                title = h.get('title') if isinstance(h.get('title'), str) else ''
                print(f"{h['score']:.3f} (sim {h['sim']:.2f}, w{h['word_hits']}) [{h['kind']}] {title[:70]} | {h['id']}")
        elif a == ["stats"]:
            stats()
        else:
            print(USAGE, file=sys.stderr); return 2
    except Exception as exc:
        # DB·색인 실패는 traceback 대신 또렷한 실패로 알린다
        print(f"지식검색 실패: {type(exc).__name__}: {str(exc)[:160]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
