#!/usr/bin/env python3
"""🧠 pgvector 의미 기반 하이브리드 검색 (hermes-postgres + Meilisearch).

구성 (0토큰 로컬)
  - 저장소: hermes-postgres(pgvector/pg16, 127.0.0.1:5434)의 `doc_embeddings` 테이블
  - 임베딩: 코퍼스 IDF 가중 해시 TF-IDF 벡터(2000차원). 한글 음절 2·3gram + 단어 토큰을
            부호 해시로 접어 넣고, 문서빈도 IDF로 흔한 글자무리(조사·어미)를 깎은 뒤
            L2 정규화한다. 외부 임베딩 API·유료 모델 없이 로컬에서만 만든다.
            IDF 표는 같은 테이블의 메타 행(`__meta__:idf`)에 저장한다.
  - 키워드: Meilisearch(:7700)의 `invest_library` · `study_wife_core` · `auto_digest` 인덱스.
            Meili 후보는 DB 본문에 질의 어간이 실제로 들어있는지 검증한 뒤 쓴다
            (한글 오타허용 매칭으로 무관한 문서가 섞이는 것을 막는다).
  - 결합  : RRF(Reciprocal Rank Fusion, k=20) — 벡터 순위 0.6 + 키워드 순위 0.4 가중

색인 대상
  - invest_library     : 투자서재 78단원 (static/invest_library_chapters.json)
  - study_jinri_notes  : 기계의 진리 오답노트 1,493건 (data/study_jinri_notes.json)
  - auto_digest        : 자동 소화기(auto_digest_pipeline.py)가 넣은 문서

사용 예
  python3 pgvector_hybrid_search.py index
  python3 pgvector_hybrid_search.py search "무매 손절" --top 3
  python3 pgvector_hybrid_search.py search "응고와 변태" --top 3 --json
  python3 pgvector_hybrid_search.py "반도체 ETF"
  python3 pgvector_hybrid_search.py stats
"""
from __future__ import annotations

import argparse
import hashlib
from concurrent.futures import ThreadPoolExecutor
import json
import math
import os
import pathlib
import re
import sys
import time
import unicodedata
import urllib.request
from functools import lru_cache

# ───────────────────────── 경로·상수 ─────────────────────────
HERMES = pathlib.Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
SCRIPTS = HERMES / "scripts"
DASH = HERMES / "services" / "runtime" / "dashboard"
INVEST_JSON = DASH / "static" / "invest_library_chapters.json"
INVEST_JSON_FALLBACK = HERMES / "hot_cache" / "invest_library_chapters.json"
JINRI_JSON = DASH / "data" / "study_jinri_notes.json"
ENV_PATH = HERMES / ".env"

MEILI_URL = os.environ.get("MEILI_URL", "http://127.0.0.1:7700")
MEILI_TARGETS = ("invest_library", "study_wife_core", "auto_digest")
MEILI_SECRET_NAME = "shared_a7a71514"

EMBED_DIM = 2000  # HNSW 상한(2000)과 맞춤
IDF_ROW_ID = "__meta__:idf"
RRF_K = 20
W_VEC = 0.6
W_KW = 0.4
CONTENT_MAX = 20000

_TOKEN_RE = re.compile(r"[0-9a-zA-Z가-힣]+")

# 한국어 조사 꼬리 — 키워드 어간 추출·검증용
_PARTICLES = sorted(
    (
        "에서는", "에게서", "으로는", "에서", "에게", "한테", "부터", "까지", "처럼", "보다",
        "으로", "라는", "이나", "라도", "은", "는", "이", "가", "을", "를", "의", "에",
        "와", "과", "도", "만", "로", "나",
    ),
    key=len, reverse=True,
)

# 도메인 동의어 확장 (질의 임베딩에만 0.45 가중으로 더한다)
SYNONYMS = {
    "무매": ["무한매수", "쿼터손절", "40분할"],
    "무한매수": ["무매", "쿼터손절", "별지점"],
    "손절": ["쿼터손절", "손절가", "손실제한"],
    "응고": ["응고점", "응고시간", "수축여유", "주조"],
    "변태": ["변태점", "동소변태", "자기변태"],
    "반도체": ["HBM", "파운드리", "SOXX", "코스피"],
    "etf": ["분산투자", "인덱스", "TQQQ", "SOXL"],
    "분산투자": ["ETF", "포트폴리오"],
    "배당": ["배당금", "배당수익률", "리츠"],
}


# ───────────────────────── 임베딩 (로컬 IDF 가중 해시 TF-IDF) ─────────────────────────
@lru_cache(maxsize=262144)
def _bucket(key: str) -> tuple[int, float]:
    h = hashlib.blake2b(key.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(h[:4], "little") % EMBED_DIM, (1.0 if (h[4] & 1) else -1.0)


def _stem_token(tok: str) -> str:
    """한국어 조사 꼬리를 한 번 떼어낸 어간."""
    for p in _PARTICLES:
        if len(tok) >= len(p) + 2 and tok.endswith(p):
            return tok[: -len(p)]
    return tok


def _features(text: str, weight: float = 1.0):
    """텍스트 -> (feature_key, weight) 목록. 한글은 음절 bigram/trigram + 조사 뗀 어간을 쓴다."""
    t = unicodedata.normalize("NFKC", text or "").lower()
    feats = []
    for w in _TOKEN_RE.findall(t):
        feats.append(("w:" + w, weight))
        sw = _stem_token(w)
        if sw != w and len(sw) >= 2:
            feats.append(("w:" + sw, 0.9 * weight))
        n = len(w)
        if n >= 2:
            for i in range(n - 1):
                feats.append(("b:" + w[i : i + 2], 0.55 * weight))
        if n >= 3:
            for i in range(n - 2):
                feats.append(("t:" + w[i : i + 3], 0.30 * weight))
    return feats


def embed_text(text: str, idf: list[float] | None = None,
               extra_text: str | None = None, extra_weight: float = 0.45) -> list[float]:
    """결정론적 2000차원 해시 TF-IDF 벡터(L2 정규화). 프로세스가 달라도 같은 값."""
    counts: dict[str, float] = {}
    for key, wgt in _features(text):
        counts[key] = counts.get(key, 0.0) + wgt
    if extra_text:
        for key, wgt in _features(extra_text, weight=extra_weight):
            counts[key] = counts.get(key, 0.0) + wgt
    vec = [0.0] * EMBED_DIM
    for key, tf in counts.items():
        val = (1.0 + math.log(tf)) if tf > 1.0 else tf
        idx, sign = _bucket(key)
        vec[idx] += sign * val
    if idf is not None and len(idf) == EMBED_DIM:
        for i in range(EMBED_DIM):
            if vec[i] != 0.0:
                vec[i] *= idf[i]
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [v / norm for v in vec]
    return vec


def _expand_query(query: str) -> str:
    ql = (query or "").lower()
    extra: list[str] = []
    for k, vals in SYNONYMS.items():
        if k.lower() in ql:
            for v in vals:
                if v.lower() not in ql and v not in extra:
                    extra.append(v)
    return " ".join(extra)


def embed_query(query: str, idf: list[float] | None = None) -> list[float]:
    return embed_text(query, idf=idf, extra_text=_expand_query(query), extra_weight=0.45)


def _vec_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{v:.6f}" for v in vec) + "]"


# ───────────────────────── DB (hermes-postgres) ─────────────────────────
def _load_env() -> dict:
    out: dict[str, str] = {}
    try:
        for ln in ENV_PATH.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return out


def db_config() -> dict:
    env = _load_env()
    return {
        "host": env.get("DB_HOST") or os.environ.get("DB_HOST", "127.0.0.1"),
        "port": int(env.get("DB_PORT") or os.environ.get("DB_PORT", "5434")),
        "dbname": env.get("DB_NAME") or os.environ.get("DB_NAME", "hermes"),
        "user": env.get("DB_USER") or os.environ.get("DB_USER", "hermes"),
        "password": env.get("DB_PASSWORD") or os.environ.get("DB_PASSWORD", ""),
        "connect_timeout": 5,
    }


def db_connect():
    import psycopg2

    return psycopg2.connect(**db_config())


def ensure_schema(conn) -> None:
    """pgvector 확장과 doc_embeddings 테이블·인덱스를 보장한다."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM pg_extension WHERE extname = 'vector'")
        if cur.fetchone() is None:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS doc_embeddings (
                id           TEXT PRIMARY KEY,
                source       TEXT NOT NULL,
                ref_id       TEXT,
                title        TEXT,
                content      TEXT NOT NULL DEFAULT '',
                content_hash TEXT,
                embedding    vector(%s),
                meta         JSONB NOT NULL DEFAULT '{}'::jsonb,
                updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """,
            (EMBED_DIM,),
        )
        cur.execute("CREATE INDEX IF NOT EXISTS doc_embeddings_source_idx ON doc_embeddings(source)")
        # 2000차원은 HNSW 상한 이내. 행이 적을 땐 플래너가 순차 스캔을 고른다.
        cur.execute(
            "CREATE INDEX IF NOT EXISTS doc_embeddings_embedding_hnsw "
            "ON doc_embeddings USING hnsw (embedding vector_cosine_ops)"
        )
    conn.commit()


def load_idf(conn) -> list[float] | None:
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT meta FROM doc_embeddings WHERE id = %s", (IDF_ROW_ID,))
            row = cur.fetchone()
        if not row:
            return None
        meta = row[0] if isinstance(row[0], dict) else json.loads(row[0])
        idf = meta.get("idf") if isinstance(meta, dict) else None
        if isinstance(idf, list) and len(idf) == EMBED_DIM:
            return [float(x) for x in idf]
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    return None


def _write_idf(conn, idf: list[float], n_docs: int) -> None:
    meta = {"dim": EMBED_DIM, "n": n_docs, "idf": [round(x, 5) for x in idf]}
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO doc_embeddings
                (id, source, ref_id, title, content, content_hash, embedding, meta, updated_at)
            VALUES (%s, 'meta', %s, %s, '', NULL, NULL, %s::jsonb, now())
            ON CONFLICT (id) DO UPDATE SET meta = EXCLUDED.meta, updated_at = now()
            """,
            (IDF_ROW_ID, f"dim={EMBED_DIM}", f"idf dim={EMBED_DIM} n={n_docs}",
             json.dumps(meta, ensure_ascii=False)),
        )
    conn.commit()


def compute_idf(conn, extra_docs: list[dict] | None = None,
                replace_sources: tuple[str, ...] = ()) -> list[float]:
    """코퍼스 문서빈도로 해시 버킷별 IDF를 계산해 `__meta__:idf` 행에 저장한다."""
    rows: list[tuple[str, str]] = []
    with conn.cursor() as cur:
        if replace_sources:
            cur.execute(
                "SELECT title, content FROM doc_embeddings "
                "WHERE source <> 'meta' AND NOT (source = ANY(%s))",
                (list(replace_sources),),
            )
        else:
            cur.execute("SELECT title, content FROM doc_embeddings WHERE source <> 'meta'")
        rows = cur.fetchall()
    texts = [(t or "") + "\n" + (c or "") for t, c in rows]
    if extra_docs:
        texts.extend((d.get("title") or "") + "\n" + (d.get("content") or "") for d in extra_docs)
    n = len(texts)
    df = [0] * EMBED_DIM
    for txt in texts:
        buckets = {_bucket(k)[0] for k, _w in _features(txt)}
        for b in buckets:
            df[b] += 1
    idf = [math.log((n + 1.0) / (df[i] + 1.0)) + 1.0 for i in range(EMBED_DIM)]
    _write_idf(conn, idf, n)
    return idf


def upsert_document(conn, *, doc_id: str, source: str, ref_id: str | None = None,
                    title: str = "", content: str = "", meta: dict | None = None,
                    embed_text_override: str | None = None) -> str:
    """문서 1건을 doc_embeddings에 upsert한다. content_hash를 돌려준다."""
    content = content or ""
    idf = load_idf(conn)
    vector_src = embed_text_override if embed_text_override is not None else f"{title}\n{content}"
    vec = embed_text(vector_src, idf=idf)
    content_hash = hashlib.sha256(content.encode("utf-8", errors="ignore")).hexdigest()
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO doc_embeddings
                (id, source, ref_id, title, content, content_hash, embedding, meta, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s::vector, %s::jsonb, now())
            ON CONFLICT (id) DO UPDATE SET
                source = EXCLUDED.source,
                ref_id = EXCLUDED.ref_id,
                title = EXCLUDED.title,
                content = EXCLUDED.content,
                content_hash = EXCLUDED.content_hash,
                embedding = EXCLUDED.embedding,
                meta = EXCLUDED.meta,
                updated_at = now()
            """,
            (doc_id, source, ref_id, title, content[:CONTENT_MAX], content_hash,
             _vec_literal(vec), json.dumps(meta or {}, ensure_ascii=False)),
        )
    conn.commit()
    return content_hash


# ───────────────────────── 색인 소스 ─────────────────────────
def _join_core(core) -> str:
    if isinstance(core, list):
        return " / ".join(str(x) for x in core if str(x).strip())
    return str(core or "")


def _join_table(tbl) -> str:
    if not isinstance(tbl, list):
        return ""
    rows = []
    for row in tbl:
        if isinstance(row, list):
            rows.append(" | ".join(str(x) for x in row))
        elif str(row).strip():
            rows.append(str(row))
    return " ; ".join(rows)


def iter_invest_library(path: pathlib.Path | None = None):
    src = path or (INVEST_JSON if INVEST_JSON.exists() else INVEST_JSON_FALLBACK)
    data = json.loads(src.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("chapters") or data.get("items") or []
    for c in data:
        if not isinstance(c, dict):
            continue
        cid = str(c.get("id") or "").strip()
        if not cid:
            continue
        content = "\n".join(
            x for x in (
                c.get("title") or "",
                c.get("topic") or "",
                c.get("market") or "",
                c.get("analogy") or "",
                _join_core(c.get("core")),
                _join_table(c.get("table")),
                c.get("trap") or "",
                c.get("quiz_q") or "",
                c.get("quiz_a") or "",
                c.get("source") or "",
            ) if str(x).strip()
        )
        yield {
            "id": f"invlib:{cid}",
            "source": "invest_library",
            "ref_id": cid,
            "title": str(c.get("title") or cid),
            "content": content,
            "meta": {
                "topic": c.get("topic") or "",
                "market": c.get("market") or "",
                "source": c.get("source") or "",
                "json": src.name,
            },
        }


def iter_study_notes(path: pathlib.Path | None = None):
    src = path or JINRI_JSON
    if not src.exists():
        return
    d = json.loads(src.read_text(encoding="utf-8"))
    notes = d.get("notes") if isinstance(d, dict) else d
    if isinstance(notes, dict):
        items = list(notes.items())
    elif isinstance(notes, list):
        items = [(str(n.get("id") or i), n) for i, n in enumerate(notes) if isinstance(n, dict)]
    else:
        items = []
    for nid, n in items:
        if isinstance(n, str):
            try:
                n = json.loads(n)
            except Exception:
                n = {"note": n}
        if not isinstance(n, dict):
            continue
        note = str(n.get("note") or "").strip()
        if not note:
            continue
        subj = str(n.get("subject") or "").strip()
        real_id = str(n.get("id") or nid)
        content = f"[{subj}] {note}" if subj else note
        yield {
            "id": f"jinri:{real_id}",
            "source": "study_jinri_notes",
            "ref_id": real_id,
            "title": f"{subj} · {real_id}".strip(" ·"),
            "content": content,
            "meta": {"subject": subj, "ts": n.get("ts") or "", "model": n.get("model") or ""},
        }


def _index_docs(conn, docs: list[dict], replace_sources: tuple[str, ...], idf: list[float]) -> int:
    from psycopg2.extras import execute_values

    rows = []
    keep_ids = []
    for doc in docs:
        content = doc["content"] or ""
        vec = embed_text(f"{doc['title']}\n{content}", idf=idf)
        chash = hashlib.sha256(content.encode("utf-8", errors="ignore")).hexdigest()
        keep_ids.append(doc["id"])
        rows.append((
            doc["id"], doc["source"], doc.get("ref_id"), doc["title"],
            content[:CONTENT_MAX], chash, _vec_literal(vec),
            json.dumps(doc.get("meta") or {}, ensure_ascii=False),
        ))
    sql = """
        INSERT INTO doc_embeddings
            (id, source, ref_id, title, content, content_hash, embedding, meta, updated_at)
        VALUES %s
        ON CONFLICT (id) DO UPDATE SET
            source = EXCLUDED.source,
            ref_id = EXCLUDED.ref_id,
            title = EXCLUDED.title,
            content = EXCLUDED.content,
            content_hash = EXCLUDED.content_hash,
            embedding = EXCLUDED.embedding,
            meta = EXCLUDED.meta,
            updated_at = now()
    """
    tmpl = "(%s,%s,%s,%s,%s,%s,%s::vector,%s::jsonb,now())"
    with conn.cursor() as cur:
        if rows:
            execute_values(cur, sql, rows, template=tmpl, page_size=200)
        # 사라진 문서 정리 (해당 소스 안에서만)
        if replace_sources:
            cur.execute(
                "DELETE FROM doc_embeddings WHERE source = ANY(%s) AND NOT (id = ANY(%s))",
                (list(replace_sources), keep_ids),
            )
    conn.commit()
    return len(rows)


def reindex(conn, sources: tuple[str, ...] = ("invest_library", "study_jinri_notes")) -> dict:
    ensure_schema(conn)
    out: dict[str, int | float] = {}
    docs: list[dict] = []
    valid = tuple(s for s in sources if s in ("invest_library", "study_jinri_notes"))
    for src in valid:
        if src == "invest_library":
            docs.extend(iter_invest_library())
        elif src == "study_jinri_notes":
            docs.extend(iter_study_notes())
    t_idf = time.perf_counter()
    idf = compute_idf(conn, extra_docs=docs, replace_sources=valid)
    out["idf_ms"] = round((time.perf_counter() - t_idf) * 1000, 1)
    t_idx = time.perf_counter()
    n = _index_docs(conn, docs, valid, idf)
    out["index_ms"] = round((time.perf_counter() - t_idx) * 1000, 1)
    for src in valid:
        out[src] = sum(1 for d in docs if d["source"] == src)
    return out


# ───────────────────────── Meilisearch 키워드 ─────────────────────────
def _meili_headers() -> dict:
    hdr = {"Content-Type": "application/json"}
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from hermes_secrets import read as _hs_read

        tok = _hs_read(MEILI_SECRET_NAME)
        if tok:
            hdr["Authorization"] = "Bearer " + tok
    except Exception:
        pass
    return hdr


def meili_request(path: str, data=None, method: str = "GET", timeout: float = 5.0):
    body = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(MEILI_URL + path, data=body, headers=_meili_headers(), method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def meili_existing_indexes() -> set[str]:
    try:
        d = meili_request("/indexes?limit=100")
        return {str(x.get("uid")) for x in d.get("results", [])}
    except Exception:
        return set()


def _map_meili_hit(index_name: str, hit: dict) -> str | None:
    if index_name == "invest_library":
        cid = hit.get("id")
        return f"invlib:{cid}" if cid else None
    if index_name == "study_wife_core":
        nid = hit.get("key") or hit.get("id")
        return f"jinri:{nid}" if nid else None
    return hit.get("id")


def _query_stems(query: str) -> list[str]:
    """'응고와 변태' -> ['응고','변태'] 처럼 조사를 떼어낸 검색 어간."""
    stems: list[str] = []
    for tok in re.split(r"\s+", (query or "").strip()):
        tok = tok.strip(".,!?()[]\"'·:;")
        if not tok:
            continue
        stem = _stem_token(tok)
        if len(stem) >= 2 and stem.lower() not in [s.lower() for s in stems]:
            stems.append(stem)
    return stems


def _lexical_verify(conn, cand_ids: list[str], stems: list[str]) -> set[str]:
    """DB 본문에 질의 어간이 실제로 들어있는 문서만 통과시킨다(오타허용 노이즈 제거)."""
    if not conn or not stems or not cand_ids:
        return set(cand_ids)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, lower(content) FROM doc_embeddings WHERE id = ANY(%s)", (cand_ids,))
            rows = dict(cur.fetchall())
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return set(cand_ids)
    low_stems = [s.lower() for s in stems]
    return {
        did for did in cand_ids
        if rows.get(did) and any(s in rows[did] for s in low_stems)
    }


def keyword_search(query: str, limit: int = 30, conn=None) -> tuple[list[str], dict]:
    """Meilisearch 키워드 검색 + 본문 어간 검증.

    질의 전체와 조사 뗀 어간들을 각각 Meili에 보내고, (어간 × 인덱스) 목록별 순위를
    RRF로 합친다. 그래야 어간 하나만 강하게 맞는 문서가 전체질의 긴 목록에 묻히지 않는다.
    """
    q = (query or "").strip()
    if not q:
        return [], {}
    stems = _query_stems(q)
    sub_queries: list[str] = [q]
    for s in stems[:4]:
        if s.lower() != q.lower() and s.lower() not in [x.lower() for x in sub_queries]:
            sub_queries.append(s)

    # 1) (하위질의 × 인덱스) 목록마다 Meili 후보를 모은다
    lists: list[list[tuple[str, float, str, str, int]]] = []
    all_ids: list[str] = []
    seen_all: set[str] = set()
    # 순차 9회 Meili 요청(다단어 질의 250ms+)을 병렬로 묶어 150ms 안에 넣는다.
    # /indexes 목록 조회(34ms)를 건너뛰고 3개 대상에 바로 보낸다 — 없는 인덱스는 _fetch_one 이 무시한다.
    tasks = [(sub_q, idx) for sub_q in sub_queries for idx in MEILI_TARGETS]
    if not tasks:
        return [], {}

    def _fetch_one(task: tuple[str, str]):
        sub_q, idx = task
        try:
            return sub_q, idx, meili_request(
                f"/indexes/{idx}/search",
                {"q": sub_q, "limit": max(limit, 40), "showRankingScore": True, "matchingStrategy": "last"},
                method="POST",
            )
        except Exception:
            return sub_q, idx, None

    _meili_headers()  # 비밀 로더를 스레드 밖에서 한 번 예열
    with ThreadPoolExecutor(max_workers=min(16, len(tasks))) as pool:
        fetched = list(pool.map(_fetch_one, tasks))
    for sub_q, idx, res in fetched:
        if not res:
            continue
        per: list[tuple[str, float, str, str, int]] = []
        per_seen: set[str] = set()
        for pos, h in enumerate(res.get("hits", []), 1):
            did = _map_meili_hit(idx, h)
            if not did or did in per_seen:
                continue
            per_seen.add(did)
            per.append((did, float(h.get("_rankingScore") or 0.0), idx, sub_q, pos))
            if did not in seen_all:
                seen_all.add(did)
                all_ids.append(did)
        if per:
            lists.append(per)

    # 2) 본문에 어간이 실제로 있는 후보만 남긴다
    ok_ids = _lexical_verify(conn, all_ids, stems) if conn else set(seen_all)

    # 3) 목록별 RRF(k=10) 합산
    scores: dict[str, float] = {}
    meta: dict[str, dict] = {}
    for per in lists:
        for did, score, idx, sub_q, pos in per:
            if did not in ok_ids:
                continue
            scores[did] = scores.get(did, 0.0) + 1.0 / (10.0 + pos)
            old = meta.get(did)
            if old is None or score > old["kw_score"]:
                meta[did] = {"kw_score": score, "kw_index": idx, "kw_query": sub_q}

    ordered = sorted(scores, key=lambda d: (-scores[d], -meta[d]["kw_score"]))[:limit]
    merged: dict[str, dict] = {}
    for i, did in enumerate(ordered, 1):
        merged[did] = {
            "kw_rank": i,
            "kw_rrf": round(scores[did], 5),
            **meta[did],
        }
    return ordered, merged


# ───────────────────────── 검색 (벡터 + 키워드 RRF) ─────────────────────────
def _clean_snippet(s: str | None, limit: int = 300) -> str:
    t = re.sub(r"\s+", " ", str(s or "")).strip()
    return t[:limit] + ("…" if len(t) > limit else "")


def _vec_search(conn, qlit: str, limit: int) -> list[dict]:
    with conn.cursor() as cur:
        try:
            cur.execute("SET LOCAL hnsw.ef_search = 100")
        except Exception:
            conn.rollback()
        cur.execute(
            """
            SELECT id, source, ref_id, title, left(content, 320),
                   1 - (embedding <=> %s::vector) AS sim
            FROM doc_embeddings
            WHERE embedding IS NOT NULL
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (qlit, qlit, limit),
        )
        rows = cur.fetchall()
    return [
        {
            "id": r[0], "source": r[1], "ref_id": r[2],
            "title": r[3] or "", "snippet": _clean_snippet(r[4]), "vec_sim": float(r[5]),
        }
        for r in rows
    ]


def satisfies_schema(conn) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('public.doc_embeddings')")
        return cur.fetchone()[0] is not None


def search_hybrid(query: str, top_k: int = 3, conn=None) -> dict:
    """벡터(pgvector) + 키워드(Meilisearch) RRF 하이브리드 검색."""
    t0 = time.perf_counter()
    own = conn is None
    if own:
        conn = db_connect()
    try:
        if not satisfies_schema(conn):
            ensure_schema(conn)
        idf = load_idf(conn)
        qvec = embed_query(query, idf=idf)
        qlit = _vec_literal(qvec)
        vec_limit = max(40, top_k * 10)
        vec_rows = _vec_search(conn, qlit, vec_limit)
        vec_rank = {r["id"]: i + 1 for i, r in enumerate(vec_rows)}
        kw_order, kw_map = keyword_search(query, limit=max(30, top_k * 8), conn=conn)

        cand: dict[str, dict] = {r["id"]: dict(r) for r in vec_rows}
        missing = [d for d in kw_order if d not in cand]
        if missing:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, source, ref_id, title, left(content, 320),
                           1 - (embedding <=> %s::vector) AS sim
                    FROM doc_embeddings
                    WHERE id = ANY(%s)
                    """,
                    (qlit, missing),
                )
                for r in cur.fetchall():
                    cand[r[0]] = {
                        "id": r[0], "source": r[1], "ref_id": r[2],
                        "title": r[3] or "", "snippet": _clean_snippet(r[4]), "vec_sim": float(r[5]),
                    }

        scored = []
        for did, r in cand.items():
            vr = vec_rank.get(did)
            kw = kw_map.get(did)
            kr = kw["kw_rank"] if kw else None
            score = 0.0
            if vr:
                score += W_VEC / (RRF_K + vr)
            if kr:
                score += W_KW / (RRF_K + kr)
            item = dict(r)
            item.update(
                vec_rank=vr,
                kw_rank=kr,
                kw_score=(kw or {}).get("kw_score"),
                kw_index=(kw or {}).get("kw_index"),
                hybrid_score=round(score, 6),
            )
            scored.append(item)
        scored.sort(key=lambda x: (x["hybrid_score"], x["vec_sim"]), reverse=True)
        hits = scored[:top_k]
        for i, h in enumerate(hits, 1):
            h["rank"] = i
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM doc_embeddings WHERE source <> 'meta'")
            total_docs = int(cur.fetchone()[0])
        return {
            "query": query,
            "expanded": _expand_query(query),
            "top_k": top_k,
            "elapsed_ms": elapsed_ms,
            "indexed_docs": total_docs,
            "weights": {"vec": W_VEC, "keyword": W_KW, "rrf_k": RRF_K},
            "hits": hits,
        }
    finally:
        if own:
            conn.close()


# ───────────────────────── CLI ─────────────────────────
def cmd_index(args) -> int:
    conn = db_connect()
    try:
        t0 = time.perf_counter()
        sources = tuple(s.strip() for s in (args.sources or "invest_library,study_jinri_notes").split(",") if s.strip())
        res = reindex(conn, sources)
        with conn.cursor() as cur:
            cur.execute("SELECT source, count(*) FROM doc_embeddings WHERE source <> 'meta' GROUP BY source ORDER BY 2 DESC")
            counts = {r[0]: int(r[1]) for r in cur.fetchall()}
        out = {
            "ok": True,
            "indexed": {k: v for k, v in res.items() if not k.endswith("_ms")},
            "ms": {k[:-3]: v for k, v in res.items() if k.endswith("_ms")},
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
            "dim": EMBED_DIM,
            "source_counts": counts,
            "total_docs": sum(counts.values()),
        }
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            print(f"pgvector 색인 완료: {out['indexed']} / 총 {out['total_docs']}건 ({out['elapsed_ms']}ms, {EMBED_DIM}차원 IDF가중)")
        return 0
    finally:
        conn.close()


def _print_hits(out: dict) -> None:
    exp = f" (확장: {out['expanded']})" if out.get("expanded") else ""
    print(f"🔎 \"{out['query']}\"{exp} — {len(out['hits'])}건 / 색인 {out['indexed_docs']}건 / {out['elapsed_ms']}ms")
    for h in out["hits"]:
        vr = f"V{h['vec_rank']}" if h.get("vec_rank") else "V-"
        kr = f"K{h['kw_rank']}" if h.get("kw_rank") else "K-"
        print(f"  {h['rank']}. [{h['source']}] {h['title']}  ({vr}/{kr}, vec={h['vec_sim']:.3f}, hybrid={h['hybrid_score']:.4f})")
        if h.get("snippet"):
            print(f"     {h['snippet'][:160]}")


def cmd_search(args) -> int:
    out = search_hybrid(args.query, top_k=args.top)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        _print_hits(out)
    return 0


def cmd_stats(args) -> int:
    conn = db_connect()
    try:
        if not satisfies_schema(conn):
            ensure_schema(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT extname, extversion FROM pg_extension WHERE extname='vector'")
            ext = cur.fetchone()
            cur.execute(
                "SELECT source, count(*), pg_size_pretty(sum(pg_column_size(embedding))::bigint) "
                "FROM doc_embeddings WHERE source <> 'meta' GROUP BY source ORDER BY 2 DESC"
            )
            rows = cur.fetchall()
            cur.execute(
                "SELECT count(*), pg_size_pretty(pg_total_relation_size('doc_embeddings')) "
                "FROM doc_embeddings WHERE source <> 'meta'"
            )
            total, size = cur.fetchone()
            cur.execute("SELECT indexname FROM pg_indexes WHERE tablename='doc_embeddings' ORDER BY 1")
            idxs = [r[0] for r in cur.fetchall()]
            cur.execute("SELECT meta->>'n', meta->>'dim' FROM doc_embeddings WHERE id = %s", (IDF_ROW_ID,))
            idf_row = cur.fetchone()
        out = {
            "ok": True,
            "table": "doc_embeddings",
            "pgvector": f"{ext[0]} {ext[1]}" if ext else None,
            "embed_dim": EMBED_DIM,
            "idf_corpus_docs": int(idf_row[0]) if idf_row and idf_row[0] else None,
            "total_docs": int(total),
            "table_size": size,
            "sources": [{"source": r[0], "docs": int(r[1]), "embedding_bytes": r[2]} for r in rows],
            "indexes": idxs,
            "meili_indexes": sorted(meili_existing_indexes() & set(MEILI_TARGETS)),
        }
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            print(f"doc_embeddings: {out['total_docs']}건 ({out['table_size']}), pgvector {out['pgvector']}, {EMBED_DIM}차원 IDF가중")
            for s in out["sources"]:
                print(f"  - {s['source']}: {s['docs']}건")
            print(f"  indexes: {', '.join(out['indexes'])}")
            print(f"  meili: {', '.join(out['meili_indexes'])}")
        return 0
    finally:
        conn.close()


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # 축약: python3 pgvector_hybrid_search.py "무매 손절" --top 3
    if argv and argv[0] not in ("index", "search", "stats", "-h", "--help"):
        argv = ["search"] + argv
    p = argparse.ArgumentParser(description="pgvector + Meilisearch 하이브리드 검색")
    sub = p.add_subparsers(dest="cmd")

    pi = sub.add_parser("index", help="invest_library·study_jinri_notes 색인")
    pi.add_argument("--sources", default="invest_library,study_jinri_notes")
    pi.add_argument("--json", action="store_true")

    ps = sub.add_parser("search", help="하이브리드 검색")
    ps.add_argument("query")
    ps.add_argument("--top", type=int, default=3)
    ps.add_argument("--json", action="store_true")

    pt = sub.add_parser("stats", help="테이블·색인 현황")
    pt.add_argument("--json", action="store_true")

    args = p.parse_args(argv)
    if args.cmd == "index":
        return cmd_index(args)
    if args.cmd == "stats":
        return cmd_stats(args)
    if args.cmd == "search":
        return cmd_search(args)
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
