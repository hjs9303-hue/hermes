#!/usr/bin/env python3
"""advice_recycle.py — 1~121탄 제미나이 자문 자산 순환 색인 (261225-P1-ADVICE-121-RECYCLE).

하는 일 (새 데몬·타이머·컨테이너 0개):
  1) 색인  : NAS `제미나이_함/`의 회신(REPLY) 문서를 헤더 정리·중복 제거 후 청킹해
             hermes-postgres `doc_embeddings` (source='advice_121')에 IDF 해시 임베딩으로 적재.
  2) 검색  : search_advice(query, top_k=3) — 유사 장애·과거 자문 처방 회수(장애 시 조용한 [] 폴백).
  3) 연결  : zr_modules/core_kit.py `--find` / `find_advice()` / workers_rail 입구 처방이 이 모듈을 조회.
  4) 리포트: top10 — 104~121탄 회신 알짜 vs 현재 N100 실측을 대조해 `reports/advice_recycle_top10.json`.

롤백: ADVICE_RECYCLE_V1=0 → 색인·검색 모두 no-op(빈 결과).
경계: 이 모듈은 core_kit 을 import 하지 않는다(단방향). pgvector_hybrid_search 의 함수·스키마를 그대로 재사용.

CLI:
  python3 advice_recycle.py index [--limit N] [--dry-run]
  python3 advice_recycle.py search "질문" [--top 3] [--json]
  python3 advice_recycle.py stats [--json]
  python3 advice_recycle.py top10 [--write]
  python3 advice_recycle.py selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
import time

HERMES = pathlib.Path(os.environ.get("HERMES_HOME") or (pathlib.Path.home() / ".hermes"))
SCRIPTS = HERMES / "scripts"
STATE = HERMES / "state"
REPORTS = HERMES / "reports"
BOX_DIR = pathlib.Path(os.environ.get("ADVICE_BOX_DIR")
                        or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함")
SOURCE = "advice_121"
INDEX_STATE = STATE / "advice_recycle_state.json"
TOP10_PATH = REPORTS / "advice_recycle_top10.json"
CHUNK_CHARS = 1400
MIN_SIM = 0.18

_SKIP_DIR_HINTS = ("_복제아카이브", "__pycache__", ".git")
_BOILER = (
    "정본 참조", "정본/선행", "선행 회신", "원문 ASK", "원문 참조", "최신 스냅샷", "원본 ASK",
    "작성자", "작성일시", "작성 역할", "작성 시각", "기준 스냅샷", "기준 시각", "절대 원칙",
    "절대 불변", "도메인 절대", "역할:", "발신:", "문서 메타데이터", "참조 정본",
)


def enabled() -> bool:
    return os.environ.get("ADVICE_RECYCLE_V1", "1") != "0"


def _sha1(s: str) -> str:
    return hashlib.sha1(s.encode("utf-8", errors="ignore")).hexdigest()


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def _clean_inline(s: str) -> str:
    s = str(s or "")
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = s.replace("\\_", "_").replace("\\*", "*").replace("**", "").replace("`", "")
    s = s.replace("\\+", "+").replace("\\-", "-").replace("\\~", "~").replace("\\#", "#")
    s = re.sub(r"https?://\S+", "", s)
    return s


def parse_tan(name: str):
    """파일명에서 탄 번호 추출: '104탄' · '104번' · '_42_' · '_45_'."""
    base = os.path.basename(name)
    m = re.search(r"(\d{1,3})\s*(?:탄|번)", base)
    if m:
        return int(m.group(1))
    m = re.search(r"(?:^|[_\-\s])(\d{2,3})(?:[_\-\s.]|$)", re.sub(r"20\d{2}[-_]?\d{2}[-_]?\d{2}", "", base))
    if m:
        n = int(m.group(1))
        if 2 <= n <= 121:
            return n
    return None


def clean_title(path: pathlib.Path) -> str:
    f = path.name
    for ext in (".md.md", ".md.txt", ".md", ".txt"):
        if f.endswith(ext):
            f = f[: -len(ext)]
            break
    f = re.sub(r"^REPLY_(ASK_)?", "", f)
    f = re.sub(r"^ASK_", "", f)
    f = re.sub(r"^(20\d{2}-\d{2}-\d{2}|\d{8})[_ ]?", "", f)
    f = f.replace("_", " ").strip()
    return f[:120] or path.stem


def clean_body(raw: str) -> str:
    """회신 본문에서 반복 메타데이터·링크를 덜어내고 검색에 유용한 본문만 남긴다."""
    out = []
    for ln in (raw or "").splitlines():
        s = ln.strip().replace("\ufeff", "")
        if not s:
            out.append("")
            continue
        if "docs.google.com" in s or "drive.google.com" in s:
            continue
        s = _clean_inline(s)
        s = re.sub(r"^#+\s*", "", s).strip()
        s = re.sub(r"^[*•·]\s*", "", s).strip()
        if not s:
            continue
        if s.startswith(("REPLY_", "ASK_")):
            continue
        if any(b in s[:36] for b in _BOILER):
            continue
        out.append(s)
    return "\n".join(out)


def _iter_reply_files():
    if not BOX_DIR.is_dir():
        return
    for dp, dn, fn in os.walk(BOX_DIR):
        if any(h in dp for h in _SKIP_DIR_HINTS):
            dn[:] = []
            continue
        for f in sorted(fn):
            if not f.lower().endswith((".md", ".txt")):
                continue
            if ".failed" in f:
                continue
            base = f.upper()
            if not (base.startswith("REPLY") or "회신" in f or "답변" in f):
                continue
            p = pathlib.Path(dp) / f
            try:
                if p.stat().st_size < 300:
                    continue
            except OSError:
                continue
            yield p


def collect_docs():
    """회신 문서 수집 — 내용 해시 중복 제거 + 탄 번호별 최적본 1개."""
    by_hash = {}
    for p in _iter_reply_files():
        try:
            raw = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        h = _sha1(_norm_ws(raw))
        if h in by_hash:
            continue
        rel = str(p.relative_to(BOX_DIR))
        by_hash[h] = {"path": p, "rel": rel, "raw": raw, "tan": parse_tan(p.name),
                      "title": clean_title(p), "size": len(raw)}
    picked = {}
    for d in by_hash.values():
        t = d["tan"]
        if t is not None:
            key = f"t{t:03d}"
            cur = picked.get(key)
            score = (d["path"].suffix == ".md", d["size"])
            if cur is None or score > (cur["path"].suffix == ".md", cur["size"]):
                picked[key] = d
        else:
            slug = re.sub(r"[^0-9A-Za-z가-힣]+", "-", d["title"]).strip("-").lower()[:48] or _sha1(d["title"])[:8]
            key = "x" + slug
            cur = picked.get(key)
            if cur is None or d["size"] > cur["size"]:
                picked[key] = d
    docs = []
    for key, d in sorted(picked.items()):
        body = clean_body(d["raw"])
        if len(body) < 120:
            continue
        docs.append({"key": key, "tan": d["tan"], "title": d["title"], "rel": d["rel"],
                     "body": body, "bytes": len(body)})
    return docs


def chunk_text(body: str, max_chars: int = CHUNK_CHARS):
    """문단·문장 단위로 max_chars 이하 청크 목록. (heading, text) 반환."""
    paras = [p.strip() for p in re.split(r"\n{2,}", body or "") if p.strip()]
    if not paras:
        paras = [body.strip()] if body.strip() else []
    chunks = []
    cur = []
    cur_len = 0

    def flush():
        nonlocal cur, cur_len
        if cur:
            chunks.append("\n".join(cur).strip())
            cur = []
            cur_len = 0

    for p in paras:
        if len(p) > max_chars:
            flush()
            sents = re.split(r"(?<=[.!?。！？])\s+|\n", p)
            buf = ""
            for s in sents:
                s = s.strip()
                if not s:
                    continue
                if len(buf) + len(s) + 1 > max_chars and buf:
                    chunks.append(buf.strip())
                    buf = ""
                buf = (buf + " " + s).strip() if buf else s
            if buf:
                chunks.append(buf.strip())
            continue
        if cur_len + len(p) + 1 > max_chars and cur:
            flush()
        cur.append(p)
        cur_len += len(p) + 1
    flush()
    return [c for c in chunks if len(c) >= 40]


def build_chunks(docs):
    out = []
    for d in docs:
        pieces = chunk_text(d["body"])
        for i, piece in enumerate(pieces):
            if len(piece) < 300 and piece.startswith(("회신 시각", "원본 요청", "원본 ASK")):
                continue
            plines = [x.strip() for x in piece.splitlines() if x.strip()]
            head = plines[0] if plines else ""
            if head.startswith("REPLY_") or head.startswith("ASK_"):
                head = plines[1] if len(plines) > 1 else head
            if len(head) > 70:
                head = head[:70]
            base = d["title"]
            if d["tan"] is None:
                title = base
            elif base.startswith(f"{d['tan']}탄") or base.startswith(f"{d['tan']}번"):
                title = base
            else:
                title = f"{d['tan']}탄 {base}"
            out.append({
                "id": f"advice121:{d['key']}:{i:03d}",
                "source": SOURCE,
                "ref_id": f"{d['tan']}탄" if d["tan"] is not None else d["key"],
                "title": f"{title} · {head}"[:160],
                "content": piece[:2000],
                "meta": {"tan": d["tan"], "key": d["key"], "doc": d["rel"], "chunk": i},
            })
    return out


# ---------------------------------------------------------------- pgvector (기존 부품 재사용)
def _pg():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import pgvector_hybrid_search as pg
    return pg


def index(limit: int | None = None, dry_run: bool = False) -> dict:
    t0 = time.perf_counter()
    if not enabled():
        return {"ok": False, "disabled": True, "advice": "ADVICE_RECYCLE_V1=0"}
    docs = collect_docs()
    if limit:
        docs = docs[: int(limit)]
    chunks = build_chunks(docs)
    out = {"ok": True, "docs": len(docs), "chunks": len(chunks),
           "bytes": sum(d["bytes"] for d in docs), "box": str(BOX_DIR)}
    if dry_run:
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        return out
    pg = _pg()
    conn = pg.db_connect()
    try:
        pg.ensure_schema(conn)
        idf = pg.load_idf(conn)
        if idf is None:
            idf = pg.compute_idf(conn, extra_docs=chunks, replace_sources=(SOURCE,))
        from psycopg2.extras import execute_values
        rows = []
        keep_ids = []
        for c in chunks:
            vec = pg.embed_text(f"{c['title']}\n{c['content']}", idf=idf)
            chash = hashlib.sha256(c["content"].encode("utf-8", errors="ignore")).hexdigest()
            keep_ids.append(c["id"])
            rows.append((c["id"], SOURCE, c["ref_id"], c["title"], c["content"][:20000], chash,
                         pg._vec_literal(vec), json.dumps(c["meta"], ensure_ascii=False)))
        sql = """
            INSERT INTO doc_embeddings
                (id, source, ref_id, title, content, content_hash, embedding, meta, updated_at)
            VALUES %s
            ON CONFLICT (id) DO UPDATE SET
                source = EXCLUDED.source, ref_id = EXCLUDED.ref_id, title = EXCLUDED.title,
                content = EXCLUDED.content, content_hash = EXCLUDED.content_hash,
                embedding = EXCLUDED.embedding, meta = EXCLUDED.meta, updated_at = now()
        """
        tmpl = "(%s,%s,%s,%s,%s,%s,%s::vector,%s::jsonb,now())"
        with conn.cursor() as cur:
            for i in range(0, len(rows), 150):
                execute_values(cur, sql, rows[i:i + 150], template=tmpl, page_size=150)
                conn.commit()
            # 사라진 조각 정리(이 소스 안에서만)
            if keep_ids:
                cur.execute("DELETE FROM doc_embeddings WHERE source = %s AND NOT (id = ANY(%s))",
                            (SOURCE, keep_ids))
            conn.commit()
            cur.execute("SELECT count(*) FROM doc_embeddings WHERE source = %s", (SOURCE,))
            total_in_db = int(cur.fetchone()[0])
        out.update({"indexed_in_db": total_in_db,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1)})
        try:
            STATE.mkdir(parents=True, exist_ok=True)
            st = {"indexed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "docs": len(docs),
                  "chunks": len(chunks), "in_db": total_in_db, "source": SOURCE,
                  "box": str(BOX_DIR), "elapsed_ms": out["elapsed_ms"]}
            tmp = INDEX_STATE.with_name(INDEX_STATE.name + ".tmp")
            tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, INDEX_STATE)
        except OSError:
            pass
        return out
    finally:
        conn.close()


def search_advice(query: str, top_k: int = 3) -> list[dict]:
    """유사 장애·과거 자문 검색. 어떤 실패에도 조용히 []를 돌려준다(폴백)."""
    if not enabled():
        return []
    q = str(query or "").strip()
    if not q:
        return []
    try:
        pg = _pg()
        cfg = pg.db_config()
        cfg["connect_timeout"] = 3
        import psycopg2
        conn = psycopg2.connect(**cfg)
        try:
            idf = pg.load_idf(conn)
            qvec = pg.embed_query(q, idf=idf)
            qlit = pg._vec_literal(qvec)
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, ref_id, title, left(content, 320), meta->>'doc',
                           1 - (embedding <=> %s::vector) AS sim
                    FROM doc_embeddings
                    WHERE source = %s AND embedding IS NOT NULL
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (qlit, SOURCE, qlit, max(1, int(top_k)) * 2),
                )
                rows = cur.fetchall()
            hits = []
            for r in rows:
                sim = float(r[5])
                if sim < MIN_SIM:
                    continue
                hits.append({"id": r[0], "ref_id": r[1], "title": r[2] or "",
                             "snippet": re.sub(r"\s+", " ", str(r[3] or ""))[:220],
                             "doc": r[4] or "", "sim": round(sim, 4), "source": SOURCE})
                if len(hits) >= top_k:
                    break
            return hits
        finally:
            conn.close()
    except Exception:
        return []


def stats() -> dict:
    out = {"ok": True, "source": SOURCE, "box": str(BOX_DIR), "box_exists": BOX_DIR.is_dir()}
    try:
        pg = _pg()
        conn = pg.db_connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*), count(DISTINCT ref_id) FROM doc_embeddings WHERE source = %s", (SOURCE,))
                n, nref = cur.fetchone()
                cur.execute("SELECT ref_id, count(*) FROM doc_embeddings WHERE source = %s GROUP BY 1 ORDER BY 1 LIMIT 5", (SOURCE,))
                sample = cur.fetchall()
            out.update({"chunks_in_db": int(n), "refs": int(nref), "sample": [list(x) for x in sample]})
        finally:
            conn.close()
    except Exception as exc:
        out.update({"ok": False, "error": str(exc)[:160], "chunks_in_db": 0})
    try:
        out["state"] = json.loads(INDEX_STATE.read_text(encoding="utf-8"))
    except Exception:
        out["state"] = None
    return out


def format_hits(hits: list[dict]) -> str:
    if not hits:
        return ""
    lines = [f"[과거 자문 {len(hits)}건] 1~121탄 회신 색인에서 유사 처방:"]
    for i, h in enumerate(hits, 1):
        lines.append(f"  {i}. {h.get('ref_id') or ''} {h.get('title', '')[:90]} (sim={h.get('sim')})")
        if h.get("snippet"):
            lines.append(f"     {h['snippet'][:150]}")
    return "\n".join(lines)


# ---------------------------------------------------------------- top10 미적용 알짜 리포트
def _run_argv(argv, timeout: int = 8) -> dict:
    """261227-127: 고정 argv 실행(shell=False). 실패·권한오류·타임아웃을 0/빈문자열로 뭉개지 않는다."""
    import subprocess
    try:
        r = subprocess.run(list(argv), capture_output=True, text=True, timeout=timeout, shell=False)
    except FileNotFoundError:
        return {"ok": False, "status": "UNKNOWN_BINARY_MISSING", "rc": None, "stdout": ""}
    except PermissionError:
        return {"ok": False, "status": "PERMISSION_UNKNOWN", "rc": None, "stdout": ""}
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": "TIMEOUT_UNKNOWN", "rc": 124, "stdout": ""}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": "UNKNOWN_" + type(exc).__name__, "rc": None, "stdout": ""}
    _out = (r.stdout or "").strip()
    _err = r.stderr or ""
    _low = _err.lower()
    if r.returncode != 0 and ("permission" in _low or "access denied" in _low or "not permitted" in _low or "권한" in _err):
        return {"ok": False, "status": "PERMISSION_UNKNOWN", "rc": int(r.returncode), "stdout": _out}
    return {"ok": r.returncode == 0, "status": "OK" if r.returncode == 0 else "RC_%d" % int(r.returncode),
            "rc": int(r.returncode), "stdout": _out}


def _fresh_json(path: pathlib.Path, max_age_h: float = 2.0):
    """신선한 기존 정본 JSON(system_health 등)을 우선 참조한다. 오래됐거나 깨졌으면 None."""
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        ts = d.get("ts_epoch")
        if ts is None:
            ts = pathlib.Path(path).stat().st_mtime
        if time.time() - float(ts) <= float(max_age_h) * 3600:
            return d
    except Exception:  # noqa: BLE001
        return None
    return None


def _http_status(url: str, timeout: float = 4.0) -> dict:
    """고정 URL GET(shell 없음) — 상태코드만 돌려준다."""
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return {"ok": True, "status": "OK", "code": int(getattr(r, "status", 0) or 0)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": "UNKNOWN_" + type(exc).__name__, "code": None}


def _grep_py_any(dirs, tokens, exclude_name: str = "advice_recycle.py") -> list:
    """shell grep 대체 — 지정 폴더의 *.py 에서 토큰 포함 파일을 찾는다(순수 파이썬)."""
    hits = []
    for d in dirs:
        d = pathlib.Path(d)
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.py")):
            if p.name == exclude_name:
                continue
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if any(t in txt for t in tokens):
                hits.append(str(p))
                break
    return hits


def _probe_state() -> dict:
    """현재 N100 실측 — top10 이 '아직 미적용'인지 대조하는 근거.

    261227-127: shell 실행 7개 조회 제거(고정 argv/Path) · 실패를 0/False 로 뭉개지 않고
    unknown_diagnostics 에 항목별 status(PERMISSION_UNKNOWN 등)로 분리 · 신선한 정본 JSON 우선 참조.
    """
    st: dict = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "unknown_diagnostics": [], "known_ranked": {}, "probe_source": {}}
    diag = st["unknown_diagnostics"]
    known = st["known_ranked"]

    def _unk(item, status, detail=""):
        diag.append({"item": item, "status": str(status), "detail": str(detail)[:120]})

    try:
        import load_gate as _lg_probe
        _pg = _lg_probe.check(persist=False)
        _pl = float(_pg.get("load1") or 0.0)
        st["loadavg"] = f"{_pl:.2f}"
        st["load1"] = _pl
        known["load1"] = _pl
    except Exception as _le:
        _unk("load1", "UNKNOWN_LOAD_GATE", _le)

    _tm = _run_argv(["systemctl", "--user", "list-timers", "--no-pager"])
    if _tm["ok"]:
        st["timers_active"] = sum(1 for ln in _tm["stdout"].splitlines() if ".timer" in ln)
        known["timers_active"] = st["timers_active"]
        st["probe_source"]["timers_active"] = "systemctl-list-timers"
    else:
        st["timers_active"] = None
        _unk("timers_active", _tm["status"], "systemctl --user list-timers")

    _cr = _run_argv(["crontab", "-l"])
    if _cr["ok"]:
        _cl = [ln for ln in _cr["stdout"].splitlines()
               if ln.strip() and not ln.lstrip().startswith("#") and "XDG_RUNTIME" not in ln]
        st["cron_lines"] = len(_cl)
        known["cron_lines"] = st["cron_lines"]
        st["probe_source"]["cron_lines"] = "crontab-l"
    else:
        st["cron_lines"] = None
        _unk("cron_lines", _cr["status"], "crontab -l")

    qroot = HERMES / "local_queue" / "백로그_큐"
    qc = {}
    for d in ("대기", "진행중", "보류", "제안함"):
        p = qroot / d
        qc[d] = sum(1 for _ in p.rglob("*.md")) if p.is_dir() else 0
    st["queue"] = qc
    known["queue"] = qc
    _shj = _fresh_json(STATE / "system_health.json", 2.0)
    if isinstance(_shj, dict) and isinstance((_shj.get("sections") or {}).get("queue"), dict):
        _q = _shj["sections"]["queue"]
        st["probe_source"]["queue"] = "system_health.json"
        if isinstance(_q.get("wait"), int):
            qc["대기"] = int(_q["wait"])
        if isinstance(_q.get("doing"), int):
            qc["진행중"] = int(_q["doing"])
        if isinstance(_q.get("held"), int):
            qc["보류"] = int(_q["held"])

    _dk = _run_argv(["docker", "ps", "-q"])
    if _dk["ok"]:
        st["docker_running"] = sum(1 for ln in _dk["stdout"].splitlines() if ln.strip())
        known["docker_running"] = st["docker_running"]
        st["probe_source"]["docker_running"] = "docker-ps"
    else:
        st["docker_running"] = None
        _unk("docker_running", _dk["status"], "docker ps -q")

    st["scripts_top"] = len(list((SCRIPTS).glob("*.py"))) + len(list((SCRIPTS).glob("*.sh")))
    known["scripts_top"] = st["scripts_top"]
    st["data_engines_py"] = (SCRIPTS / "zr_modules" / "data_engines.py").exists() or (SCRIPTS / "data_engines.py").exists()
    known["data_engines_py"] = st["data_engines_py"]

    _scan_dirs = [SCRIPTS, SCRIPTS / "zr_modules"]
    st["freeze_flag_in_code"] = bool(_grep_py_any(_scan_dirs, ("FREEZE_NEW_FEATURES",)))
    known["freeze_flag_in_code"] = st["freeze_flag_in_code"]
    st["complexity_cap_in_code"] = bool(_grep_py_any(_scan_dirs, ("complexity_cap", "COMPLEXITY_CAP")))
    known["complexity_cap_in_code"] = st["complexity_cap_in_code"]

    _hs = _http_status("http://127.0.0.1:8082/api/home-snapshot")
    if _hs["ok"]:
        st["home_snapshot_http"] = str(_hs["code"])
        known["home_snapshot_http"] = st["home_snapshot_http"]
    else:
        st["home_snapshot_http"] = None
        _unk("home_snapshot_http", _hs["status"], "GET /api/home-snapshot")

    st["bible_doc"] = (HERMES / "docs" / "N100_BIBLE.md").exists()
    known["bible_doc"] = st["bible_doc"]
    try:
        _docs = [p.name for p in (HERMES / "docs").iterdir()] if (HERMES / "docs").is_dir() else []
        st["handover_doc"] = any(("handover" in n.lower() or "인수인계" in n) for n in _docs)
    except OSError as _de:
        st["handover_doc"] = None
        _unk("handover_doc", "UNKNOWN_DOCS_DIR", _de)
    if st.get("handover_doc") is not None:
        known["handover_doc"] = st["handover_doc"]

    st["advice_chunks"] = stats().get("chunks_in_db", 0)
    known["advice_chunks"] = st["advice_chunks"]
    return st


TOP10_SPEC = [
    {
        "id": "ADV-01", "tan": 121, "title": "기능 동결 스위치 FREEZE_NEW_FEATURES=1 + Complexity Cap(타이머≤12·크론≤12·대기≤30)",
        "quote": "오늘부터 신규 기능·신규 타이머·신규 자문을 동결(FREEZE_NEW_FEATURES=1)하고 … Complexity Cap(타이머<=12·크론<=12·대기큐<=30·새 데몬 0개)을 자동 관제 게이트로 세워 초과 시 신규 기능·스크립트 생성을 자동 동결",
        "gaps": "freeze_flag_in_code",
        "why": "121탄 총평(첫 삽)과 121탄 #27·#28. 코드에 FREEZE_NEW_FEATURES/complexity_cap 플래그가 아직 없고 대기 큐·타이머·크론이 상한을 넘는다.",
        "value": "새 자동화 증식으로 다시 load1이 치솟는 것을 구조적으로 차단(단순성 점수 269→70 목표의 첫 관문).",
        "effort": "S (환경변수 1개 + policy_gate 판정 1줄)", "rollback": "FREEZE_NEW_FEATURES=0",
    },
    {
        "id": "ADV-02", "tan": 102, "title": "타이머·크론 정각 스태거 통합(27→8~10) + 백업 이중 크론 정리",
        "quote": "5분 생존·복구 1개 / 15분·1시간 상태·스냅샷 1개 / 일간 백업·동기화(02:40~04:30 분산) 2개 / 아침 브리핑·시장 동기화 2개 / 미장 1개 / 주간 1개 / 월간 1개",
        "gaps": "timers_high",
        "why": "121탄 Top20 #2·#3·#5, 102탄. 활성 타이머가 아직 12개를 넘고 load1이 8을 넘는 상태가 이어진다.",
        "value": "load1 12.88→4~6 목표. 같은 시각 기동이 겹치지 않게 분산하면 브리지 429·30초 타임아웃이 줄어든다.",
        "effort": "M (unit 파일 백업 후 스태거)", "rollback": "이전 unit/crontab 백업 복원",
    },
    {
        "id": "ADV-03", "tan": 114, "title": "4대 데이터 엔진 단일 진입점 zr_modules/data_engines.py (PG·Meili·DuckDB·Polars)",
        "quote": "이미 있는 PostgreSQL · Meilisearch · DuckDB · Polars를 zr_modules/data_engines.py 1곳으로 묶고 중복 컨테이너부터 줄이는 것입니다. 장애 시 SQLite FTS5/LIKE로 우아하게 폴백",
        "gaps": "data_engines_py",
        "why": "114탄 핵심 결론 1. data_engines.py 가 아직 없다(스크립트마다 제각각 접속).",
        "value": "장애 시 조용한 폴백이 한 곳에서 보장되고, 새 컨테이너 없이 검색·집계를 재사용한다.",
        "effort": "M (~200줄, 기존 접속 코드 흡수)", "rollback": "DATA_ENGINES_V1=0",
    },
    {
        "id": "ADV-04", "tan": 110, "title": "홈 1초 가속 정적 스냅샷 /api/home-snapshot + SWR",
        "quote": "timer-hub-core038-3m이 사전 생성하는 단일 정적 스냅샷 /api/home-snapshot(JSON 1개) + nginx 정적 서빙/압축 + SVG 인라인 로고 + SWR 프론트 패턴",
        "gaps": "home_snapshot_http",
        "why": "110탄 핵심 결론 1. /api/home-snapshot 이 아직 404다(현재 홈은 매번 재탐색).",
        "value": "폰에서 홈 여는 시간 30초→1초. 지우님이 매일 아침 느끼는 첫 체감 개선.",
        "effort": "M (timer-hub 3m 훅 1개 + 라우트 1개)", "rollback": "HOME_SNAPSHOT_V1=0",
    },
    {
        "id": "ADV-05", "tan": 94, "title": "도커 39개 → 핵심 10~12개 생존·나머지 compose 분리(삭제 0)",
        "quote": "컨테이너별 RAM/CPU 실측 후 코어 DB·역프록시/터널·핵심 앱 API·모니터링 10~12개만 유지, 나머지 docker stop+별도 compose 격리(삭제 0)",
        "gaps": "docker_high",
        "why": "121탄 Top20 #8, 94탄. 도커가 아직 39개 떠 있어 RAM·CPU를 상시 점유한다.",
        "value": "메모리 여유 회복 → load1 급등·429 완화. 롤백은 compose 재기동 1줄.",
        "effort": "L (개별 점유율 실측 후 배치)", "rollback": "docker compose up -d",
    },
    {
        "id": "ADV-06", "tan": 107, "title": "스크립트 554개 → 250개 이하 감축(_archive/ 14일 격리, delete=0) + 300줄 상한·1-in-1-out",
        "quote": "6개 도메인 클러스터(core/invest/study/yt/backup/watch) 통합 + _archive/ 14일 격리(delete=0) + PEP 562(__getattr__) 지연 compat_shim 만료제",
        "gaps": "scripts_high",
        "why": "107탄 핵심 결론. 상위 스크립트가 아직 554개고 '참조 0건' 정리가 남아 있다.",
        "value": "동시 쓰기·유물 참조 사고 표면이 줄고, 도감(core_kit) 검색 품질이 올라간다.",
        "effort": "L (2~4주 분할)", "rollback": "archive/ 원위치 복사(delete=0)",
    },
    {
        "id": "ADV-07", "tan": 121, "title": "대기열 171건 → 30건 이하 대청소(완료 중복·취소·만료→archive_queue, delete=0)",
        "quote": "완료 중복/취소/만료/구버전 티켓을 archive_queue/로 이동(delete=0), 실사용·승인 건만 남김. C1_DRIFT도 기준선 재계산으로 동시 해소",
        "gaps": "queue_high",
        "why": "121탄 Top20 #6·#8. 대기 171건이 그대로 남아 있어 입구 처방·우선순위가 흐려진다.",
        "value": "일꾼이 진짜 일감만 보고 선점한다. 대기열이 짧아지면 완료 속도가 바로 올라간다.",
        "effort": "M (일회성 스크립트)", "rollback": "archive_queue → 원위치 이동",
    },
    {
        "id": "ADV-08", "tan": 121, "title": "월 1회 정기 건강검진 자문(1장)으로 전환 + 자문서 생산 관성 동결",
        "quote": "오늘(121탄) 이후 대규모 설계 자문은 종료하고, 매월 1일 단순성 점수 + 건강 성적표 + 3줄 이상징후 1장 자문만 수행",
        "gaps": "always",
        "why": "121탄 #18·#32. 104~121탄까지 하루에 18편 자문서가 쏟아져 부하·토큰·인지 부담을 키웠다.",
        "value": "자문 파이프라인 부하를 줄이고, 남은 자문을 '정본 1권(BIBLE) + 월간 1장'으로 압축한다.",
        "effort": "S (운영 규칙·스케줄 조정)", "rollback": "기존 자문 요청 재개",
    },
    {
        "id": "ADV-09", "tan": 121, "title": "최종 인수인계서 1부(관리 3포인트·10초 복구·연 1~2회 점검표)",
        "quote": "최종 인수인계서 목차: 1) 한눈에 보는 3대 관리 포인트 2) 일상 사용법 3) 장애 시 10초 복구(ENV=0) 4) 연 1~2회 점검표 5) 절대 원칙과 금기 경로",
        "gaps": "handover_doc",
        "why": "121탄 #29·#19. docs 에 인수인계서가 아직 없다(N100_BIBLE.md 로 설계 원칙은 이번에 정본화).",
        "value": "5년 무인 유지의 출구 문서. 급할 때 사람이 10초 만에 복구 절차를 찾는다.",
        "effort": "S (BIBLE 링크 포함 1장)", "rollback": "없음(문서)",
    },
    {
        "id": "ADV-10", "tan": 109, "title": "공부방: 30초 3문제 FSRS 빠른 복습 + 굿노트 A4 오답 PDF + Workbox 오프라인 100%",
        "quote": "웜아이보리 종이카드 단일 디자인 + Workbox 오프라인 100% 풀이 + 굿노트 A4 여백 Typst 오답 PDF + 30초 3문제 FSRS 빠른 복습만 날카롭게 다듬습니다",
        "gaps": "always",
        "why": "109탄 핵심 결론 3. 공부방 기능 동결 원칙 안에서 남은 체감 개선 3종은 아직 수동 확인 필요.",
        "value": "아내분이 매일 30초로 복습을 시작하고, 오답을 굿노트로 바로 인쇄해 아이패드에 붙인다.",
        "effort": "M (study_src 수정→build)", "rollback": "기존 study.html 백업 복원",
    },
]


def _gap_status(spec: dict, st: dict) -> tuple[bool, str]:
    """반환 (still_open, 근거 문자열)."""
    g = spec.get("gaps")
    if g == "freeze_flag_in_code":
        open_ = not st.get("freeze_flag_in_code")
        return open_, f"FREEZE_NEW_FEATURES 코드 존재={st.get('freeze_flag_in_code')}, complexity_cap 코드 존재={st.get('complexity_cap_in_code')}"
    if g == "timers_high":
        t = st.get("timers_active") or 0
        return t > 12, f"활성 타이머 {t}개(목표 ≤12), load1={st.get('load1')}"
    if g == "data_engines_py":
        return not st.get("data_engines_py"), f"zr_modules/data_engines.py 존재={st.get('data_engines_py')}"
    if g == "home_snapshot_http":
        return st.get("home_snapshot_http") != "200", f"/api/home-snapshot HTTP {st.get('home_snapshot_http')}"
    if g == "docker_high":
        d = st.get("docker_running") or 0
        return d > 12, f"도커 실행 {d}개(목표 10~12)"
    if g == "scripts_high":
        s = st.get("scripts_top") or 0
        return s > 250, f"상위 스크립트 {s}개(목표 ≤250)"
    if g == "queue_high":
        q = (st.get("queue") or {}).get("대기", 0)
        return q > 30, f"대기 {q}건(목표 ≤30)"
    if g == "handover_doc":
        return not st.get("handover_doc"), f"인수인계서 docs 존재={st.get('handover_doc')}"
    return True, "수동 확인 항목"


def top10(write: bool = False) -> dict:
    st = _probe_state()
    _unk_items = {d.get("item"): d for d in (st.get("unknown_diagnostics") or [])}
    _gap_keys = {"freeze_flag_in_code": ("freeze_flag_in_code", "complexity_cap_in_code"),
                 "timers_high": ("timers_active",), "docker_high": ("docker_running",),
                 "home_snapshot_http": ("home_snapshot_http",), "handover_doc": ("handover_doc",)}
    items = []
    for spec in TOP10_SPEC:
        open_, ev = _gap_status(spec, st)
        _uk = [k for k in _gap_keys.get(str(spec.get("gaps")), ()) if k in _unk_items]
        if _uk:
            _u0 = _unk_items[_uk[0]]
            open_ = True  # 진단 실패를 0/False(적용됨)로 뭉개지 않는다
            ev = "UNKNOWN(%s) — 진단 실패: %s" % (_u0.get("status"), _u0.get("detail", ""))
        items.append({
            "id": spec["id"], "tan": spec["tan"], "title": spec["title"],
            "quote": spec["quote"], "why_unapplied": spec["why"],
            "state_probe": ev, "still_open": bool(open_),
            "expected_value": spec["value"], "effort": spec["effort"],
            "rollback": spec["rollback"],
            "source_path": f"/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함/ (REPLY {spec['tan']}탄)",
            "ticket_status": "미등록(제안)",
        })
    open_items = [x for x in items if x["still_open"]]
    # 미적용이 먼저 오도록 정렬
    items.sort(key=lambda x: (not x["still_open"], x["id"]))
    out = {
        "schema": "advice_recycle_top10.v1",
        "generated_at": st.get("at"),
        "ticket": "261225-P1-ADVICE-121-RECYCLE",
        "source_range": "제미나이 자문 회신 104~121탄 (NAS 공유/제미나이_함)",
        "selection_rule": "기존 구조보다 나은가 + 기회비용(부하·복잡도) 대비 가치가 있는가 — delete=0·ENV=0 롤백 가능·새 데몬 0개를 만족하는 상위 구조 알짜만",
        "n_items": len(items), "n_still_open": len(open_items),
        "state_snapshot": st,
        "unknown_diagnostics": st.get("unknown_diagnostics") or [],
        "known_ranked": st.get("known_ranked") or {},
        "items": items[:10],
    }
    if write:
        try:
            REPORTS.mkdir(parents=True, exist_ok=True)
            tmp = TOP10_PATH.with_name(TOP10_PATH.name + ".tmp")
            tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, TOP10_PATH)
            out["written"] = str(TOP10_PATH)
        except OSError as exc:
            out["written"] = None
            out["write_error"] = str(exc)[:120]
    return out


def _selftest() -> bool:
    assert enabled() is True
    docs = collect_docs()
    assert docs, "회신 문서 0건"
    chunks = build_chunks(docs[:2])
    assert chunks and all(c["source"] == SOURCE for c in chunks)
    # 검색은 장애여도 예외를 던지지 않아야 한다
    r = search_advice("queue_board 동시 쓰기 덮어쓰기", top_k=2)
    assert isinstance(r, list)
    print(f"ADVICE_RECYCLE_CANARY_PASS docs={len(docs)} sample_chunks={len(chunks)} hits={len(r)}")
    return True


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in ("index", "search", "stats", "top10", "selftest", "-h", "--help"):
        argv = ["search"] + argv
    p = argparse.ArgumentParser(description="1~121탄 자문 자산 pgvector 색인·검색·top10")
    sub = p.add_subparsers(dest="cmd")
    pi = sub.add_parser("index")
    pi.add_argument("--limit", type=int, default=None)
    pi.add_argument("--dry-run", action="store_true")
    pi.add_argument("--json", action="store_true")
    ps = sub.add_parser("search")
    ps.add_argument("query")
    ps.add_argument("--top", type=int, default=3)
    ps.add_argument("--json", action="store_true")
    pt = sub.add_parser("stats")
    pt.add_argument("--json", action="store_true")
    p10 = sub.add_parser("top10")
    p10.add_argument("--write", action="store_true")
    sub.add_parser("selftest")
    a = p.parse_args(argv)
    if a.cmd == "index":
        r = index(limit=a.limit, dry_run=a.dry_run)
        print(json.dumps(r, ensure_ascii=False, indent=1) if a.json or True else r)
        return 0 if r.get("ok") else 1
    if a.cmd == "search":
        hits = search_advice(a.query, top_k=a.top)
        if a.json:
            print(json.dumps(hits, ensure_ascii=False, indent=1))
        else:
            print(format_hits(hits) or "[과거 자문] 히트 없음")
        return 0
    if a.cmd == "stats":
        print(json.dumps(stats(), ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "top10":
        r = top10(write=a.write)
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0
    if a.cmd == "selftest":
        return 0 if _selftest() else 1
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
