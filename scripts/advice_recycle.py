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
import sqlite3
import sys
import tempfile
import time

HERMES = pathlib.Path(os.environ.get("HERMES_HOME") or (pathlib.Path.home() / ".hermes"))
SCRIPTS = HERMES / "scripts"
STATE = HERMES / "state"
REPORTS = HERMES / "reports"
BOX_DIR = pathlib.Path(os.environ.get("ADVICE_BOX_DIR")
                        or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함")
SOURCE = "advice_121"
INDEX_STATE = STATE / "advice_recycle_state.json"
TOP10_PATH = REPORTS / "advice_recycle_top10.json"
META_LATEST_PATH = REPORTS / "closed_loop_meta_latest.json"
META_HISTORY_PATH = STATE / "closed_loop_meta_history.jsonl"
META_AUDIT_PATH = STATE / "closed_loop_cross_audit_latest.json"
CHUNK_CHARS = 1400
MIN_SIM = float(os.environ.get("ADVICE_MIN_SIM", "0.10"))  # 270102-C: 해시 IDF 임베딩 최고 sim 실측 0.168<0.18이라 자문검색이 전부 []로 끊겨 있었음. 롤백 ADVICE_MIN_SIM=0.18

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
            "source_path": f"/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함/ (REPLY {spec['tan']}탄)",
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
    if meta_loop10_enabled():
        _meta = evaluate_closed_loops()
        out["closed_loops_meta"] = {
            "schema": _meta.get("schema"),
            "generated_at": _meta.get("generated_at"),
            "summary": _meta.get("summary"),
            "weakness_count": len(_meta.get("weaknesses") or []),
            "top_weaknesses": [
                {"loop": w.get("loop_id"), "code": w.get("code"), "severity": w.get("severity"),
                 "detail": w.get("detail")}
                for w in (_meta.get("weaknesses") or [])[:5]
            ],
            "loops": [
                {
                    "id": lp.get("id"), "name": lp.get("name"), "ticket_id": lp.get("ticket_id"),
                    "ticket_status": lp.get("ticket_status"), "grade": lp.get("grade"),
                    "uptime_rate": lp.get("uptime_rate"), "feedback_rate": lp.get("feedback_rate"),
                    "recovery_rate": lp.get("recovery_rate"), "failure_rate": lp.get("failure_rate"),
                    "weakness_codes": [w.get("code") for w in (lp.get("weaknesses") or [])],
                }
                for lp in (_meta.get("loops") or [])
            ],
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


# ---------------------------------------------------------------- 270102-134 폐루프 10: 메타진화 통합 비교·약점 자동개선·독립 교차감수
META_WEAKNESS_PATTERNS = (
    {"code": "W01_UNWIRED_SCHEDULE", "severity": "P1", "label": "미연결/미스케줄",
     "desc": "핵심 폐루프 스크립트 또는 영수증 파일이 정기 실행·소비자에 연결되지 않음"},
    {"code": "W02_STALE_RECEIPT", "severity": "P1", "label": "영수증 노후",
     "desc": "실행 영수증 파일이 신선도 기준 시각을 초과함"},
    {"code": "W03_ZERO_FEEDBACK", "severity": "P1", "label": "환류 부재/저조",
     "desc": "탐지·매칭 대비 실제 환류·수리·적용률이 20% 미만이거나 0건"},
    {"code": "W04_HIGH_FAILURE", "severity": "P0", "label": "실패/미검증 과다",
     "desc": "실패율 또는 미검증 완료 비율이 25% 이상"},
    {"code": "W05_LOW_RECOVERY", "severity": "P1", "label": "복구/해소 저조",
     "desc": "복구율·해소율이 50% 미만이거나 사람개입·정체 항목 잔존"},
    {"code": "W06_FAKE_DONE_RISK", "severity": "P0", "label": "가짜완료 위험",
     "desc": "완료 주장 대비 규칙해시 불일치·미검증 완료·실물 영수증 부재"},
    {"code": "W07_CROSS_SOURCE_DRIFT", "severity": "P0", "label": "정본 간 모순",
     "desc": "두 운영 정본 간 일꾼 잠금·상태 판정이 서로 충돌"},
    {"code": "W08_LOW_CALLER_ADOPTION", "severity": "P2", "label": "공용부품 호출 부족",
     "desc": "공용 관제 부품의 실제 호출자가 1개 이하이거나 실사용 캐시 0건"},
)


def meta_loop10_enabled() -> bool:
    return enabled() and os.environ.get("META_LOOP10_V1", "1").strip() != "0"


def _pct(num: float | None, den: float | None) -> float | None:
    if num is None or den is None:
        return None
    d = float(den)
    if d <= 0:
        return None
    return round(100.0 * float(num) / d, 1)


def _avg_known(vals: list[float | None]) -> float | None:
    xs = [float(v) for v in vals if v is not None]
    return round(sum(xs) / len(xs), 1) if xs else None


def _atomic_write_json(path: pathlib.Path, obj: dict) -> tuple[bool, str | None]:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
        return True, None
    except OSError as exc:
        return False, str(exc)[:160]


def _read_json_meta(path: pathlib.Path, now_ts: float) -> tuple[dict | list | None, float | None, str | None]:
    if not path.exists():
        return None, None, "MISSING"
    try:
        age_min = round(max(0.0, now_ts - path.stat().st_mtime) / 60.0, 1)
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return data, age_min, None
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return None, None, f"{type(exc).__name__}:{str(exc)[:80]}"


def _read_jsonl_meta(path: pathlib.Path, now_ts: float, max_lines: int = 5000) -> tuple[list[dict], float | None, str | None]:
    if not path.exists():
        return [], None, "MISSING"
    try:
        age_min = round(max(0.0, now_ts - path.stat().st_mtime) / 60.0, 1)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return [], None, f"OSError:{str(exc)[:80]}"
    rows = []
    bad = 0
    for ln in lines[-max_lines:]:
        s = ln.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                rows.append(obj)
        except json.JSONDecodeError:
            bad += 1
    err = f"BAD_JSON_LINES:{bad}" if bad and not rows else None
    return rows, age_min, err


def _check_script_meta(script_path: pathlib.Path) -> dict:
    if not script_path.exists():
        return {"exists": False, "has_rollback_env": False, "bytes": 0}
    try:
        txt = script_path.read_text(encoding="utf-8", errors="ignore")
        has_env = bool(re.search(r"os\.environ\.get\([^)]*_V1|ENV=0|_V1=0", txt))
        return {"exists": True, "has_rollback_env": has_env, "bytes": len(txt.encode("utf-8"))}
    except OSError as exc:
        return {"exists": False, "has_rollback_env": False, "bytes": 0, "error": str(exc)[:80]}


def _count_py_callers(scripts_dir: pathlib.Path, tokens: tuple[str, ...], exclude: set[str]) -> list[str]:
    found = []
    if not scripts_dir.is_dir():
        return found
    for p in sorted(scripts_dir.glob("*.py")):
        if p.name in exclude:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if any(tok in txt for tok in tokens):
            found.append(p.name)
    return found


def _query_queue_ro(qdb_path: pathlib.Path, now_ts: float) -> dict:
    out = {"ok": False, "tickets_130_134": {}, "inprog_total": None, "inprog_stale_30m": None,
           "events_24h_done": None, "events_24h_reclaim": None, "events_24h_fail": None, "error": None}
    if not qdb_path.exists():
        out["error"] = "MISSING"
        return out
    con = None
    try:
        con = sqlite3.connect(f"file:{qdb_path}?mode=ro", uri=True, timeout=3)
        tids = ("270102-130", "270102-131", "270102-132", "270102-133", "270102-134")
        ph = ",".join("?" for _ in tids)
        for tid, st, cb, upd in con.execute(
            f"SELECT id, status, claimed_by, updated_at FROM tickets WHERE id IN ({ph})", tids
        ).fetchall():
            out["tickets_130_134"][tid] = {"status": st, "claimed_by": cb or "", "updated_at": upd}
        inprog = con.execute("SELECT updated_at FROM tickets WHERE status='진행중'").fetchall()
        out["inprog_total"] = len(inprog)
        out["inprog_stale_30m"] = sum(
            1 for (u,) in inprog if not isinstance(u, (int, float)) or (now_ts - float(u)) > 1800
        )
        e24 = con.execute("SELECT detail FROM events WHERE ts >= ?", (now_ts - 86400,)).fetchall()
        out["events_24h_done"] = sum(1 for (d,) in e24 if (d or "").startswith("완료"))
        out["events_24h_reclaim"] = sum(
            1 for (d,) in e24 if any(w in (d or "") for w in ("반납", "회수", "reclaim", "대기 대기/"))
        )
        out["events_24h_fail"] = sum(
            1 for (d,) in e24 if any(w in (d or "").lower() for w in ("fail", "실패", "차단", "block", "격리"))
        )
        out["ok"] = True
    except sqlite3.Error as exc:
        out["error"] = f"SQLite:{str(exc)[:100]}"
    finally:
        if con is not None:
            con.close()
    return out


def _query_kg_ro(kg_path: pathlib.Path) -> dict:
    out = {"ok": False, "lessons_total": None, "lessons_reused": None,
           "reuse_sum": None, "reuse_events": None, "entry_events": None, "error": None}
    if not kg_path.exists():
        out["error"] = "MISSING"
        return out
    con = None
    try:
        con = sqlite3.connect(f"file:{kg_path}?mode=ro", uri=True, timeout=3)
        row = con.execute(
            "SELECT COUNT(*), SUM(CASE WHEN COALESCE(reuse_count,0)>0 THEN 1 ELSE 0 END), "
            "COALESCE(SUM(reuse_count),0) FROM hive_lessons"
        ).fetchone()
        out["lessons_total"] = int(row[0] or 0)
        out["lessons_reused"] = int(row[1] or 0)
        out["reuse_sum"] = int(row[2] or 0)
        out["reuse_events"] = int(con.execute("SELECT COUNT(*) FROM lesson_reuse_events").fetchone()[0] or 0)
        cols = [r[1] for r in con.execute("PRAGMA table_info(lesson_reuse_events)").fetchall()]
        if "event_key" in cols:
            out["entry_events"] = int(
                con.execute("SELECT COUNT(*) FROM lesson_reuse_events WHERE event_key LIKE 'entry:%'").fetchone()[0] or 0
            )
        out["ok"] = True
    except sqlite3.Error as exc:
        out["error"] = f"SQLite:{str(exc)[:100]}"
    finally:
        if con is not None:
            con.close()
    return out


def _scan_work_core_runs_24h(wcr_dir: pathlib.Path, now_ts: float) -> dict:
    out = {"exists": wcr_dir.is_dir(), "total_24h": 0, "ok_24h": 0, "fail_24h": 0}
    if not wcr_dir.is_dir():
        return out
    for fp in wcr_dir.glob("*.json"):
        try:
            if (now_ts - fp.stat().st_mtime) > 86400:
                continue
            d = json.loads(fp.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            out["total_24h"] += 1
            out["fail_24h"] += 1
            continue
        out["total_24h"] += 1
        v_ok = (d.get("verify") or {}).get("ok") if isinstance(d.get("verify"), dict) else None
        if d.get("ok") is True or v_ok is True or d.get("rc") == 0 or d.get("status") in ("ok", "pass", "done"):
            out["ok_24h"] += 1
        else:
            out["fail_24h"] += 1
    return out


def _make_weakness(loop_id: str, code: str, detail: str, target_file: str,
                   action_type: str = "followup_ticket_candidate", fix_hint: str = "") -> dict:
    pat = next((p for p in META_WEAKNESS_PATTERNS if p["code"] == code), None)
    return {
        "loop_id": loop_id,
        "code": code,
        "severity": pat["severity"] if pat else "P1",
        "label": pat["label"] if pat else code,
        "detail": detail,
        "target_file": target_file,
        "action_type": action_type,
        "fix_hint": fix_hint,
    }


def _classify_loop_grade(loop: dict) -> str:
    codes = {w.get("code") for w in (loop.get("weaknesses") or [])}
    sevs = {w.get("severity") for w in (loop.get("weaknesses") or [])}
    if loop.get("uptime_rate") is None and loop.get("feedback_rate") is None:
        return "UNVERIFIED"
    if "P0" in sevs or (loop.get("failure_rate") is not None and loop["failure_rate"] >= 40.0):
        return "BROKEN"
    if "W01_UNWIRED_SCHEDULE" in codes and (loop.get("feedback_rate") is None or loop["feedback_rate"] < 20.0):
        return "UNWIRED"
    if codes:
        return "DEGRADED"
    return "HEALTHY"


def collect_closed_loops_1_9(base_hermes: pathlib.Path | None = None, now_ts: float | None = None) -> list[dict]:
    """1~9번 폐루프 실물 영수증·상태파일·읽기전용 DB만 읽어 4대 지표(가동률·환류율·복구율·실패율)와 약점을 실측한다."""
    h = pathlib.Path(base_hermes) if base_hermes is not None else HERMES
    now = time.time() if now_ts is None else float(now_ts)
    st_dir = h / "state"
    sc_dir = h / "scripts"
    data_dir = h / "data"

    qinfo = _query_queue_ro(st_dir / "queue.db", now)
    tmap = qinfo.get("tickets_130_134") or {}
    kginfo = _query_kg_ro(data_dir / "kg.db")

    uhq, uhq_age, uhq_err = _read_json_meta(st_dir / "unified_health_quota_latest.json", now)
    proposer, prop_age, prop_err = _read_json_meta(st_dir / "auto_gap_proposer_state.json", now)
    qledger, ql_age, _ = _read_json_meta(st_dir / "receipts" / "quota_ledger_latest.json", now)
    grep, gr_age, _ = _read_json_meta(st_dir / "gemini_quota_report.json", now)
    sysh, sh_age, _ = _read_json_meta(st_dir / "system_health.json", now)
    sr_rows, sr_age, sr_err = _read_jsonl_meta(st_dir / "skill_router_entry_receipts.jsonl", now)
    pl_rows, pl_age, _ = _read_jsonl_meta(st_dir / "parts_lookup_log.jsonl", now)
    pickup, pk_age, pk_err = _read_json_meta(st_dir / "auto_unified_pickup_seen.json", now)
    dmirror, dm_age, _ = _read_json_meta(st_dir / "docs_skills_mirror_v1.json", now)
    ring, rg_age, _ = _read_json_meta(st_dir / "hive_ring_state.json", now)
    hub3m, h3_age, _ = _read_json_meta(st_dir / "receipts" / "hub_core038_3m.json", now)
    ops_sum, _, _ = _read_json_meta(h / "services" / "runtime" / "dashboard" / "homev2_ops_summary.json", now)
    lrw, lrw_age, _ = _read_json_meta(st_dir / "lesson_reuse_wire_0tok.json", now)
    ui_cl, ucl_age, _ = _read_json_meta(st_dir / "ui_zero_audit" / "closed_loop_state.json", now)
    ui5, ui5_age, _ = _read_json_meta(st_dir / "ui_audit_5apps_0tok_latest.json", now)
    mlqa, mqa_age, _ = _read_json_meta(st_dir / "receipts" / "meta-loop-qa.json", now)
    dcap, dc_age, _ = _read_json_meta(st_dir / "receipts" / "dynamic_cap.json", now)
    lgate, lg_age, _ = _read_json_meta(st_dir / "load_gate.json", now)
    tcache, tc_age, _ = _read_json_meta(st_dir / "tier_orchestrator_cache.json", now)
    wcr24 = _scan_work_core_runs_24h(st_dir / "work_core_runs", now)

    def _tk_st(tid: str) -> str:
        return str((tmap.get(tid) or {}).get("status") or "미확인")

    loops: list[dict] = []

    # ---- L01: 구멍 탐지 -> 자동 수리 연동 (270102-131)
    l01_unk, l01_w = [], []
    uhq_ok_fresh = uhq is not None and uhq_age is not None and uhq_age <= 120.0
    prop_ok_fresh = proposer is not None and prop_age is not None and prop_age <= 1440.0
    l01_up = _pct((1 if uhq_ok_fresh else 0) + (1 if prop_ok_fresh else 0), 2)
    rep = ((uhq or {}).get("gap_repair_link") or {}).get("repair_result") if isinstance(uhq, dict) else None
    l01_fb = l01_rec = l01_fail = None
    if isinstance(rep, dict):
        cand = int(rep.get("candidate_count") or 0)
        skip_s = int(rep.get("skipped_sensitive_count") or 0)
        repaired = int(rep.get("repaired_count") or 0)
        non_sens = max(0, cand - skip_s)
        if non_sens > 0:
            l01_fb = _pct(repaired, non_sens)
            l01_rec = _pct(repaired, non_sens)
            l01_fail = _pct(max(0, non_sens - repaired), non_sens)
        else:
            l01_fb, l01_rec, l01_fail = 100.0, 100.0, 0.0
        if rep.get("dry_run") and non_sens > 0 and repaired == 0:
            l01_w.append(_make_weakness(
                "L01", "W03_ZERO_FEEDBACK",
                f"비민감 만료일 누락 후보 {non_sens}건 중 실제 수리 0건(dry_run=true)",
                str(sc_dir / "unified_health_quota_0tok.py"),
                fix_hint="비민감 후보 안전 수리 실행(--auto-repair --apply) 또는 정기 스케줄 연결",
            ))
    else:
        l01_unk.append("gap_repair_link 영수증 미확인")
    if prop_err == "MISSING":
        l01_unk.append("auto_gap_proposer_state.json 미생성(정기 실행 미연결)")
        l01_w.append(_make_weakness(
            "L01", "W01_UNWIRED_SCHEDULE",
            "auto_gap_proposer_state.json 부재 — auto_gap_ticket_proposer_0tok.py 정기 실행 미연결",
            str(sc_dir / "auto_gap_ticket_proposer_0tok.py"),
            fix_hint="기존 timer_hub 15m/1h 목록에 읽기·제안 1회 연결",
        ))
    elif not prop_ok_fresh:
        l01_w.append(_make_weakness(
            "L01", "W02_STALE_RECEIPT",
            f"auto_gap_proposer_state.json 노후({prop_age}분 경과)",
            str(sc_dir / "auto_gap_ticket_proposer_0tok.py"),
        ))
    if uhq_err or not uhq_ok_fresh:
        l01_w.append(_make_weakness(
            "L01", "W02_STALE_RECEIPT",
            f"unified_health_quota_latest.json 노후/부재(err={uhq_err}, age={uhq_age}분)",
            str(sc_dir / "unified_health_quota_0tok.py"),
        ))
    loops.append({
        "id": "L01", "name": "01 구멍탐지→자동수리 연동", "ticket_id": "270102-131",
        "ticket_status": _tk_st("270102-131"), "target_script": str(sc_dir / "unified_health_quota_0tok.py"),
        "script_check": _check_script_meta(sc_dir / "unified_health_quota_0tok.py"),
        "uptime_rate": l01_up, "feedback_rate": l01_fb, "recovery_rate": l01_rec, "failure_rate": l01_fail,
        "evidence": {"proposer_state_age_min": prop_age, "proposer_err": prop_err,
                     "unified_health_age_min": uhq_age, "repair_result": rep},
        "unknown_reasons": l01_unk, "weaknesses": l01_w,
    })

    # ---- L02: 잔여 한도 -> 배정기 연결 (270102-131)
    l02_unk, l02_w = [], []
    ql_ok = qledger is not None and ql_age is not None and ql_age <= 120.0
    gr_ok = grep is not None and gr_age is not None and gr_age <= 120.0
    l02_up = _pct((1 if ql_ok else 0) + (1 if gr_ok else 0) + (1 if uhq_ok_fresh else 0), 3)
    assign_rec = (uhq or {}).get("assignment_recommendation") if isinstance(uhq, dict) else None
    wlim = ((sysh or {}).get("sections") or {}).get("worker_limits") if isinstance(sysh, dict) else None
    locked_names = set((wlim or {}).get("names") or [])
    aa_callers_uhq = _count_py_callers(sc_dir, ("unified_health_quota",), {"unified_health_quota_0tok.py", "advice_recycle.py"})
    l02_fb = l02_rec = l02_fail = None
    drift_workers: list[str] = []
    if isinstance(assign_rec, dict):
        elig = assign_rec.get("eligible_workers") or []
        blk = assign_rec.get("blocked_workers") or []
        pref = assign_rec.get("preferred_worker")
        blk_names = {b.get("worker") for b in blk if isinstance(b, dict)}
        elig_names = [e.get("worker") for e in elig if isinstance(e, dict)]
        drift_workers = sorted(w for w in elig_names if w in locked_names)
        tot_w = len(elig) + len(blk)
        non_locked_elig = sum(1 for w in elig_names if w not in locked_names)
        l02_fb = _pct(non_locked_elig, tot_w) if tot_w > 0 else None
        all_problem = locked_names | blk_names
        caught = len(blk_names)
        l02_rec = _pct(caught, len(all_problem)) if all_problem else 100.0
        l02_fail = _pct(len(drift_workers) + len(blk), tot_w) if tot_w > 0 else None
        if pref and pref in locked_names:
            l02_w.append(_make_weakness(
                "L02", "W07_CROSS_SOURCE_DRIFT",
                f"추천 1순위 {pref}가 system_health.worker_limits에서 잠금 중(충돌 {len(drift_workers)}명: {', '.join(drift_workers)})",
                str(sc_dir / "unified_health_quota_0tok.py"),
                fix_hint="unified_health_quota_0tok.py가 system_health.json worker_limits.names를 quota_lock에 합산",
            ))
        elif drift_workers:
            l02_w.append(_make_weakness(
                "L02", "W07_CROSS_SOURCE_DRIFT",
                f"배정 가능 후보 중 한도잠금 일꾼 {len(drift_workers)}명 미차단({', '.join(drift_workers)})",
                str(sc_dir / "unified_health_quota_0tok.py"),
            ))
    else:
        l02_unk.append("assignment_recommendation 영수증 미확인")
    if "auto_assign.py" not in aa_callers_uhq:
        l02_w.append(_make_weakness(
            "L02", "W01_UNWIRED_SCHEDULE",
            f"auto_assign.py가 unified_health_quota_latest.json을 소비하지 않음(호출자={aa_callers_uhq or '없음'})",
            str(sc_dir / "auto_assign.py"),
            fix_hint="auto_assign.py 배정 후보 필터에 unified_health_quota 추천·차단 목록 연결",
        ))
    loops.append({
        "id": "L02", "name": "02 잔여한도→배정기 연결", "ticket_id": "270102-131",
        "ticket_status": _tk_st("270102-131"), "target_script": str(sc_dir / "unified_health_quota_0tok.py"),
        "script_check": _check_script_meta(sc_dir / "unified_health_quota_0tok.py"),
        "uptime_rate": l02_up, "feedback_rate": l02_fb, "recovery_rate": l02_rec, "failure_rate": l02_fail,
        "evidence": {"quota_ledger_age_min": ql_age, "gemini_report_age_min": gr_age,
                     "unified_health_age_min": uhq_age, "system_health_age_min": sh_age,
                     "preferred_worker": (assign_rec or {}).get("preferred_worker") if isinstance(assign_rec, dict) else None,
                     "system_health_locked": sorted(locked_names), "drift_workers": drift_workers,
                     "consumers_in_scripts": aa_callers_uhq},
        "unknown_reasons": l02_unk, "weaknesses": l02_w,
    })

    # ---- L03: 작업 입구 -> 기존 부품 강제검색 및 영수증 (270102-132)
    l03_unk, l03_w = [], []
    sr_ok = bool(sr_rows) and sr_age is not None and sr_age <= 120.0
    pl_ok = bool(pl_rows) and pl_age is not None and pl_age <= 120.0
    l03_up = _pct((1 if sr_ok else 0) + (1 if pl_ok else 0), 2)
    l03_fb = l03_rec = l03_fail = None
    p_hits = p_tot = pl24_tot = pl24_hit = 0
    if sr_rows:
        p_tot = len(sr_rows)
        p_hits = sum(1 for r in sr_rows if int(r.get("parts_hits") or 0) > 0)
        l03_fb = _pct(p_hits, p_tot)
        l03_fail = _pct(p_tot - p_hits, p_tot)
    else:
        l03_unk.append("skill_router_entry_receipts.jsonl 비어있거나 부재")
        l03_w.append(_make_weakness(
            "L03", "W01_UNWIRED_SCHEDULE",
            f"입구 부품 영수증 부재(err={sr_err})",
            str(sc_dir / "skill_router.py"),
        ))
    if pl_rows:
        r24 = [r for r in pl_rows if isinstance(r.get("ts"), (int, float)) and (now - float(r["ts"])) <= 86400]
        pl24_tot = len(r24)
        pl24_hit = sum(1 for r in r24 if int(r.get("hits") or 0) > 0)
    l03_unk.append("후보 부품 실제 열람·적용(사후 활용) 복구 영수증 미연결(입구 제시 영수증만 존재)")
    if l03_fail is not None and l03_fail >= 35.0:
        l03_w.append(_make_weakness(
            "L03", "W04_HIGH_FAILURE",
            f"입구 부품 검색 미적중률 {l03_fail}%({p_tot - p_hits}/{p_tot}) — 키워드 추출·색인 보강 필요",
            str(sc_dir / "skill_router.py"),
            fix_hint="작업 입구 키워드 정규화 및 미적중 상위 질의 동의어 추가",
        ))
    loops.append({
        "id": "L03", "name": "03 작업입구→부품강제검색·영수증", "ticket_id": "270102-132",
        "ticket_status": _tk_st("270102-132"), "target_script": str(sc_dir / "skill_router.py"),
        "script_check": _check_script_meta(sc_dir / "skill_router.py"),
        "uptime_rate": l03_up, "feedback_rate": l03_fb, "recovery_rate": l03_rec, "failure_rate": l03_fail,
        "evidence": {"entry_receipts_total": p_tot, "entry_parts_hits": p_hits, "entry_age_min": sr_age,
                     "parts_lookup_24h_total": pl24_tot, "parts_lookup_24h_hits": pl24_hit,
                     "parts_lookup_24h_hit_rate": _pct(pl24_hit, pl24_tot)},
        "unknown_reasons": l03_unk, "weaknesses": l03_w,
    })

    # ---- L04: 외부기술 흡수 -> 스킬화 -> 실사용 (270102-133)
    l04_unk, l04_w = [], []
    pk_ok = pickup is not None and pk_age is not None and pk_age <= 120.0
    dm_ok = dmirror is not None and dm_age is not None and dm_age <= 120.0
    l04_up = _pct((1 if pk_ok else 0) + (1 if dm_ok else 0), 2)
    pulled_ids = len((pickup or {}).get("ids") or {}) if isinstance(pickup, dict) else 0
    l04_fb = l04_rec = l04_fail = None
    abs_rows, abs_age, _ = _read_jsonl_meta(st_dir / "skill_absorption_receipts.jsonl", now)
    if abs_rows:
        abs_tot = len(abs_rows)
        abs_applied = sum(1 for r in abs_rows if r.get("skill_updated") or r.get("used"))
        abs_rec = sum(1 for r in abs_rows if r.get("verified"))
        abs_fail = sum(1 for r in abs_rows if r.get("failed"))
        l04_fb = _pct(abs_applied, abs_tot)
        l04_rec = _pct(abs_rec, abs_tot)
        l04_fail = _pct(abs_fail, abs_tot)
        if l04_fb is not None and l04_fb < 20.0:
            l04_w.append(_make_weakness(
                "L04", "W03_ZERO_FEEDBACK",
                f"외부기술 흡수 대비 스킬 반영·실사용률 {l04_fb}%({abs_applied}/{abs_tot})",
                str(sc_dir / "auto_unified_pickup_0tok.py"),
            ))
    else:
        l04_unk.extend([
            "수거 문서의 가치판단→스킬반영→실사용 환류 영수증 부재(270102-133 미완료)",
            "흡수 실패·재시도 복구/실패율 영수증 부재",
        ])
        l04_w.append(_make_weakness(
            "L04", "W03_ZERO_FEEDBACK",
            "외부기술 수거 이후 스킬 반영·실사용 환류 단계 영수증(skill_absorption_receipts.jsonl) 미연결",
            str(sc_dir / "auto_unified_pickup_0tok.py"),
            fix_hint="수거 건별 가치판단·스킬 반영 결과 JSONL 영수증 기록 추가",
        ))
    if not pk_ok:
        l04_w.append(_make_weakness(
            "L04", "W02_STALE_RECEIPT" if pickup is not None else "W01_UNWIRED_SCHEDULE",
            f"auto_unified_pickup_seen.json 노후/부재(age={pk_age}분, 수거 누적 {pulled_ids}건, err={pk_err})",
            str(sc_dir / "auto_unified_pickup_0tok.py"),
            fix_hint="270102-133 완료 시 수거→가치판단→스킬반영 영수증 출력 및 정기 실행 연결",
        ))
    loops.append({
        "id": "L04", "name": "04 외부기술흡수→스킬화→실사용", "ticket_id": "270102-133",
        "ticket_status": _tk_st("270102-133"), "target_script": str(sc_dir / "auto_unified_pickup_0tok.py"),
        "script_check": _check_script_meta(sc_dir / "auto_unified_pickup_0tok.py"),
        "uptime_rate": l04_up, "feedback_rate": l04_fb, "recovery_rate": l04_rec, "failure_rate": l04_fail,
        "evidence": {"pickup_age_min": pk_age, "pickup_seen_ids": pulled_ids,
                     "docs_skills_mirror_age_min": dm_age, "absorption_receipts": len(abs_rows),
                     "absorption_age_min": abs_age, "pickup_err": pk_err},
        "unknown_reasons": l04_unk, "weaknesses": l04_w,
    })

    # ---- L05: 일꾼 생존판정 · 선점만료 자동반납 (270102-130)
    l05_unk, l05_w = [], []
    h3_jobs = {r.get("name"): r.get("rc") for r in ((hub3m or {}).get("results") or []) if isinstance(r, dict)}
    pw_ok = h3_jobs.get("hive:peer-watchdog") == 0 and h3_age is not None and h3_age <= 15.0
    tw_ok = h3_jobs.get("ticket-wake") == 0 and h3_age is not None and h3_age <= 15.0
    rg_ok = ring is not None and rg_age is not None and rg_age <= 15.0
    l05_up = _pct((1 if pw_ok else 0) + (1 if tw_ok else 0) + (1 if rg_ok else 0), 3)
    l05_fb = l05_rec = l05_fail = None
    if isinstance(ring, dict) and int(ring.get("peer_count") or 0) > 0:
        pc = int(ring.get("peer_count") or 0)
        stalled = int(ring.get("stalled_count") or 0)
        l05_fb = _pct(max(0, pc - stalled), pc)
        l05_fail = _pct(stalled, pc)
    else:
        l05_unk.append("hive_ring_state.json 읽기 실패/부재")
    inprog_tot = qinfo.get("inprog_total")
    inprog_stale = qinfo.get("inprog_stale_30m")
    if inprog_tot is not None:
        l05_rec = 100.0 if inprog_tot == 0 else _pct(max(0, inprog_tot - (inprog_stale or 0)), inprog_tot)
    else:
        l05_unk.append("queue.db 진행중 임대 신선도 미확인")
    if _tk_st("270102-130") != "완료":
        l05_w.append(_make_weakness(
            "L05", "W01_UNWIRED_SCHEDULE",
            f"270102-130 티켓 상태={_tk_st('270102-130')} — auto_assign.py 신규 생존·자원관제 연결 미완료",
            str(sc_dir / "auto_assign.py"),
            fix_hint="270102-130 완료 시 auto_assign.py에 생존판정·동적상한 연결 및 경로 정본화",
        ))
    loops.append({
        "id": "L05", "name": "05 일꾼생존판정·선점만료 자동반납", "ticket_id": "270102-130",
        "ticket_status": _tk_st("270102-130"), "target_script": str(sc_dir / "auto_assign.py"),
        "script_check": _check_script_meta(sc_dir / "auto_assign.py"),
        "uptime_rate": l05_up, "feedback_rate": l05_fb, "recovery_rate": l05_rec, "failure_rate": l05_fail,
        "evidence": {"ring_age_min": rg_age, "peer_count": (ring or {}).get("peer_count") if isinstance(ring, dict) else None,
                     "stalled_count": (ring or {}).get("stalled_count") if isinstance(ring, dict) else None,
                     "inprog_total": inprog_tot, "inprog_stale_30m": inprog_stale,
                     "events_24h_reclaim": qinfo.get("events_24h_reclaim"),
                     "hub3m_peer_watchdog_rc": h3_jobs.get("hive:peer-watchdog"),
                     "hub3m_ticket_wake_rc": h3_jobs.get("ticket-wake")},
        "unknown_reasons": l05_unk, "weaknesses": l05_w,
    })

    # ---- L06: 종료훅 거짓 완료 차단 (270102-131)
    l06_unk, l06_w = [], []
    cg = (uhq or {}).get("close_gate") if isinstance(uhq, dict) else None
    rh = (cg or {}).get("rule_hashes") if isinstance(cg, dict) else None
    rh_all_ok = bool((rh or {}).get("all_ok")) if isinstance(rh, dict) else False
    l06_up = _pct((1 if wcr24["total_24h"] > 0 else 0) + (1 if uhq_ok_fresh else 0) + (1 if rh_all_ok else 0), 3)
    actual = (ops_sum or {}).get("actual") if isinstance(ops_sum, dict) else None
    l06_fb = l06_rec = l06_fail = None
    done_today = done_ver = done_unver = None
    if isinstance(actual, dict) and actual.get("done_today") is not None:
        done_today = int(actual.get("done_today") or 0)
        done_ver = int(actual.get("done_today_verified") or 0)
        done_unver = int(actual.get("done_today_unverified") or 0)
        l06_fb = _pct(done_ver, done_today)
        l06_fail = _pct(done_unver, done_today)
    else:
        l06_unk.append("homev2_ops_summary.json actual.done_today 미확인")
    l06_rec = _pct(wcr24["ok_24h"], wcr24["total_24h"])
    if l06_rec is None:
        l06_unk.append("work_core_runs 24시간 영수증 0건")
    qb_callers = _count_py_callers(sc_dir, ("run_close_gate", "check_unnecessary_reask"),
                                   {"unified_health_quota_0tok.py", "advice_recycle.py"})
    if not rh_all_ok:
        bad_rules = [k for k, v in ((rh or {}).get("files") or {}).items() if isinstance(v, dict) and not v.get("ok")]
        l06_w.append(_make_weakness(
            "L06", "W06_FAKE_DONE_RISK",
            f"종료훅 규칙 지문 불일치({(rh or {}).get('passed', '미확인')}) — 누락 파일: {', '.join(bad_rules) or '미확인'}",
            str(sc_dir / "unified_health_quota_0tok.py"),
            fix_hint="DECISIONS_LATEST.md 자동 생성기에 규칙 문구 유지 또는 PLAYBOOK 단일 검증 정렬",
        ))
    if l06_fail is not None and l06_fail >= 25.0:
        l06_w.append(_make_weakness(
            "L06", "W04_HIGH_FAILURE",
            f"오늘 미검증 완료 비율 {l06_fail}%({done_unver}/{done_today}건)",
            str(sc_dir / "queue_board.py"),
            fix_hint="실제 완료 경로(queue_board/work_core)에 run_close_gate 강제 차단 배선",
        ))
    if not qb_callers:
        l06_w.append(_make_weakness(
            "L06", "W01_UNWIRED_SCHEDULE",
            "run_close_gate 외부 호출자 0건(unified_health_quota_0tok.py 단독 CLI 상태)",
            str(sc_dir / "queue_board.py"),
        ))
    loops.append({
        "id": "L06", "name": "06 종료훅 거짓완료 차단", "ticket_id": "270102-131",
        "ticket_status": _tk_st("270102-131"), "target_script": str(sc_dir / "unified_health_quota_0tok.py"),
        "script_check": _check_script_meta(sc_dir / "unified_health_quota_0tok.py"),
        "uptime_rate": l06_up, "feedback_rate": l06_fb, "recovery_rate": l06_rec, "failure_rate": l06_fail,
        "evidence": {"rule_hashes_passed": (rh or {}).get("passed") if isinstance(rh, dict) else None,
                     "rule_hashes_all_ok": rh_all_ok, "work_core_runs_24h": wcr24,
                     "done_today": done_today, "done_today_verified": done_ver, "done_today_unverified": done_unver,
                     "external_callers": qb_callers},
        "unknown_reasons": l06_unk, "weaknesses": l06_w,
    })

    # ---- L07: kg.db 교훈 자동 조회 -> 실행 -> 결과 축적 (270102-132)
    l07_unk, l07_w = [], []
    lrw_ok = lrw is not None and lrw_age is not None and lrw_age <= 30.0
    l07_up = _pct((1 if lrw_ok else 0) + (1 if sr_ok else 0) + (1 if kginfo["ok"] else 0), 3)
    l07_fb = l07_rec = l07_fail = None
    lrw_tks = (lrw or {}).get("tickets") if isinstance(lrw, dict) else None
    w_tot = w_match = w_hint = w_app = 0
    if isinstance(lrw_tks, dict) and lrw_tks:
        w_tot = len(lrw_tks)
        w_match = sum(1 for v in lrw_tks.values() if isinstance(v, dict) and int(v.get("matched") or 0) > 0)
        w_hint = sum(1 for v in lrw_tks.values() if isinstance(v, dict) and v.get("hinted"))
        w_app = sum(1 for v in lrw_tks.values() if isinstance(v, dict) and v.get("applied"))
        l07_fb = _pct(w_app, w_match)
    else:
        l07_unk.append("lesson_reuse_wire_0tok.json 미확인")
    if sr_rows:
        l_hits = sum(1 for r in sr_rows if int(r.get("lessons_hits") or 0) > 0)
        r_cnt = sum(1 for r in sr_rows if len(r.get("reuse_counted") or []) > 0)
        l07_rec = _pct(r_cnt, l_hits)
        l07_fail = _pct(len(sr_rows) - l_hits, len(sr_rows))
    else:
        l_hits = r_cnt = 0
        l07_unk.append("skill_router_entry_receipts.jsonl 교훈 영수증 부재")
    if l07_fb is not None and l07_fb < 20.0:
        l07_w.append(_make_weakness(
            "L07", "W03_ZERO_FEEDBACK",
            f"교훈 매칭 {w_match}건 중 실제 적용(applied) {w_app}건({l07_fb}%) · 힌트 주입 {w_hint}건",
            str(sc_dir / "lesson_reuse_wire_0tok.py"),
            fix_hint="매칭된 교훈을 작업 착수 시 힌트 주입→완료 시 적용 확인 체크 연결",
        ))
    loops.append({
        "id": "L07", "name": "07 kg.db 교훈조회→실행→축적", "ticket_id": "270102-132",
        "ticket_status": _tk_st("270102-132"), "target_script": str(sc_dir / "skill_router.py"),
        "script_check": _check_script_meta(sc_dir / "skill_router.py"),
        "uptime_rate": l07_up, "feedback_rate": l07_fb, "recovery_rate": l07_rec, "failure_rate": l07_fail,
        "evidence": {"kg_lessons_total": kginfo.get("lessons_total"), "kg_lessons_reused": kginfo.get("lessons_reused"),
                     "kg_catalog_reuse_rate": _pct(kginfo.get("lessons_reused"), kginfo.get("lessons_total")),
                     "kg_entry_events": kginfo.get("entry_events"),
                     "wire_age_min": lrw_age, "wire_tickets": w_tot, "wire_matched": w_match,
                     "wire_hinted": w_hint, "wire_applied": w_app,
                     "entry_lessons_hits": l_hits, "entry_reuse_counted": r_cnt},
        "unknown_reasons": l07_unk, "weaknesses": l07_w,
    })

    # ---- L08: 실화면 측정 -> 설계 -> 수정 -> 재측정 순환 (270102-133)
    l08_unk, l08_w = [], []
    ucl_ok = ui_cl is not None and ucl_age is not None and ucl_age <= 1440.0
    ui5_ok = ui5 is not None and ui5_age is not None and ui5_age <= 1440.0
    mqa_ok = mlqa is not None and mqa_age is not None and mqa_age <= 120.0
    l08_up = _pct((1 if ucl_ok else 0) + (1 if ui5_ok else 0) + (1 if mqa_ok else 0), 3)
    l08_fb = l08_rec = l08_fail = None
    sig_counts = {}
    if isinstance(ui_cl, dict) and isinstance(ui_cl.get("sigs"), dict):
        sigs = ui_cl["sigs"]
        for v in sigs.values():
            s = str((v or {}).get("status") or "unknown")
            sig_counts[s] = sig_counts.get(s, 0) + 1
        n_pass = sig_counts.get("pass", 0)
        n_res = sig_counts.get("resolved", 0)
        n_new = sig_counts.get("new", 0)
        n_hum = sig_counts.get("needs_human", 0)
        l08_fb = _pct(n_pass + n_res, len(sigs))
        l08_rec = _pct(n_res, n_res + n_new + n_hum) if (n_res + n_new + n_hum) > 0 else 100.0
        if n_hum > 0 or (l08_rec is not None and l08_rec < 50.0):
            l08_w.append(_make_weakness(
                "L08", "W05_LOW_RECOVERY",
                f"UI 폐루프 이슈 해소율 {l08_rec}%(resolved={n_res}, new={n_new}, needs_human={n_hum})",
                str(sc_dir / "meta_loop_app_qa.py"),
                fix_hint="needs_human 1건(reg_shift_dark) 및 new 경고 3건 수정 후 재측정",
            ))
    else:
        l08_unk.append("ui_zero_audit/closed_loop_state.json 미확인")
    apps_list = (ui5 or {}).get("apps") if isinstance(ui5, dict) else None
    apps_fail = apps_tot = 0
    l08_fail_notes = []
    if isinstance(apps_list, list) and apps_list:
        apps_tot = len(apps_list)
        apps_fail = sum(1 for a in apps_list if isinstance(a, dict) and (a.get("summary") or {}).get("status") != "PASS")
        l08_fail = _pct(apps_fail, apps_tot)
        if l08_fail is not None and l08_fail >= 25.0:
            fail_names = [a.get("key") for a in apps_list if isinstance(a, dict) and (a.get("summary") or {}).get("status") != "PASS"]
            l08_fail_notes.append(f"5개 앱 실화면 감사 실패율 {l08_fail}%({apps_fail}/{apps_tot}: {', '.join(str(x) for x in fail_names)})")
    else:
        l08_unk.append("ui_audit_5apps_0tok_latest.json 미확인")
    if isinstance(mlqa, dict) and int(mlqa.get("rc") or 0) != 0:
        l08_fail_notes.append(f"meta-loop-qa rc={mlqa.get('rc')}({mlqa.get('summary')})")
    if l08_fail_notes:
        l08_w.append(_make_weakness(
            "L08", "W04_HIGH_FAILURE",
            " · ".join(l08_fail_notes),
            str(sc_dir / "meta_loop_app_qa.py"),
            fix_hint="실패 앱(다크모드·music 글자잘림 13건) 수정 및 meta-loop-qa 경고 해소 후 실화면 재측정",
        ))
    loops.append({
        "id": "L08", "name": "08 실화면측정→설계→수정→재측정", "ticket_id": "270102-133",
        "ticket_status": _tk_st("270102-133"), "target_script": str(sc_dir / "meta_loop_app_qa.py"),
        "script_check": _check_script_meta(sc_dir / "meta_loop_app_qa.py"),
        "uptime_rate": l08_up, "feedback_rate": l08_fb, "recovery_rate": l08_rec, "failure_rate": l08_fail,
        "evidence": {"closed_loop_age_min": ucl_age, "sig_counts": sig_counts,
                     "ui5_age_min": ui5_age, "ui5_apps_fail": apps_fail, "ui5_apps_total": apps_tot,
                     "meta_loop_qa_rc": (mlqa or {}).get("rc") if isinstance(mlqa, dict) else None,
                     "meta_loop_qa_age_min": mqa_age},
        "unknown_reasons": l08_unk, "weaknesses": l08_w,
    })

    # ---- L09: 동적 자원관제 local_concurrency_limit 호출자 확장 (270102-130)
    l09_unk, l09_w = [], []
    pto_path = sc_dir / "parallel_tier_orchestrator_0tok.py"
    pto_chk = _check_script_meta(pto_path)
    dc_ok = dcap is not None and dc_age is not None and dc_age <= 60.0
    lg_ok = lgate is not None and lg_age is not None and lg_age <= 60.0
    l09_up = _pct((1 if pto_chk["exists"] else 0) + (1 if dc_ok else 0) + (1 if lg_ok else 0), 3)
    target_callers = ("auto_gap_ticket_proposer_0tok.py", "auto_assign.py", "unified_health_quota_0tok.py")
    actual_callers = _count_py_callers(
        sc_dir, ("parallel_tier_orchestrator_0tok",), {"parallel_tier_orchestrator_0tok.py", "advice_recycle.py"}
    )
    adopted = [c for c in target_callers if c in actual_callers]
    l09_fb = _pct(len(adopted), len(target_callers))
    l09_fail = _pct(len(target_callers) - len(adopted), len(target_callers))
    reg = (dcap or {}).get("n100_regulator") if isinstance(dcap, dict) else None
    if isinstance(reg, dict) and reg.get("load1") is not None:
        l09_rec = 100.0 if (float(reg["load1"]) < 8.0 and not reg.get("heavy_yield")) else 50.0
    else:
        l09_rec = None
        l09_unk.append("dynamic_cap.json n100_regulator 실측 미확인")
    cache_entries = len(tcache) if isinstance(tcache, dict) else 0
    if len(actual_callers) <= 1 or cache_entries <= 1:
        l09_w.append(_make_weakness(
            "L09", "W08_LOW_CALLER_ADOPTION",
            f"parallel_tier_orchestrator_0tok 외부 호출자 {len(actual_callers)}개({actual_callers}) · 캐시 항목 {cache_entries}건(실사용 미확장)",
            str(sc_dir / "auto_assign.py"),
            fix_hint="auto_assign.py와 unified_health_quota_0tok.py가 parallel_tier_orchestrator_0tok.local_concurrency_limit() 공용 호출",
        ))
    loops.append({
        "id": "L09", "name": "09 동적자원관제 호출자 확장", "ticket_id": "270102-130",
        "ticket_status": _tk_st("270102-130"), "target_script": str(pto_path),
        "script_check": pto_chk,
        "uptime_rate": l09_up, "feedback_rate": l09_fb, "recovery_rate": l09_rec, "failure_rate": l09_fail,
        "evidence": {"dynamic_cap_age_min": dc_age, "load_gate_age_min": lg_age,
                     "regulator": reg, "actual_callers": actual_callers,
                     "target_callers": list(target_callers), "adopted_callers": adopted,
                     "tier_cache_entries": cache_entries, "tier_cache_age_min": tc_age},
        "unknown_reasons": l09_unk, "weaknesses": l09_w,
    })

    for lp in loops:
        lp["grade"] = _classify_loop_grade(lp)
    return loops


def detect_meta_weaknesses(loops: list[dict]) -> list[dict]:
    """1~9번 폐루프 평가 결과에서 약점을 수집해 심각도(P0>P1>P2) 순으로 정렬한다."""
    sev_order = {"P0": 0, "P1": 1, "P2": 2}
    all_w: list[dict] = []
    seen = set()
    for lp in loops:
        for w in (lp.get("weaknesses") or []):
            key = (w.get("loop_id"), w.get("code"), w.get("detail"))
            if key in seen:
                continue
            seen.add(key)
            all_w.append(dict(w))
    all_w.sort(key=lambda x: (sev_order.get(x.get("severity", "P2"), 9), x.get("loop_id", ""), x.get("code", "")))
    return all_w


def build_improvement_plan(weaknesses: list[dict]) -> list[dict]:
    """발견된 약점을 안전 자동개선(범위 내)과 후속 티켓 후보(타 파일)로 분류해 처방전을 만든다."""
    plan = []
    for i, w in enumerate(weaknesses, 1):
        plan.append({
            "rank": i,
            "loop_id": w.get("loop_id"),
            "severity": w.get("severity"),
            "pattern": w.get("code"),
            "action_type": w.get("action_type", "followup_ticket_candidate"),
            "target_file": w.get("target_file"),
            "diagnosis": w.get("detail"),
            "recommended_fix": w.get("fix_hint") or "원인 파일 영수증·스케줄 연결 후 재측정",
            "verify_cmd": f"python3 -m py_compile {w.get('target_file')}" if str(w.get("target_file", "")).endswith(".py") else "미확인",
        })
    return plan


def evaluate_closed_loops(base_hermes: pathlib.Path | None = None, now_ts: float | None = None) -> dict:
    """1~9번 폐루프 통합 비교 요약 + 약점 자동 발견 + 개선 처방전을 산출한다."""
    if not meta_loop10_enabled():
        return {"ok": False, "disabled": True, "reason": "META_LOOP10_V1=0"}
    now = time.time() if now_ts is None else float(now_ts)
    loops = collect_closed_loops_1_9(base_hermes=base_hermes, now_ts=now)
    weaknesses = detect_meta_weaknesses(loops)
    plan = build_improvement_plan(weaknesses)
    grade_counts: dict[str, int] = {}
    for lp in loops:
        g = str(lp.get("grade") or "UNVERIFIED")
        grade_counts[g] = grade_counts.get(g, 0) + 1
    summary = {
        "loops_total": len(loops),
        "avg_uptime_rate": _avg_known([lp.get("uptime_rate") for lp in loops]),
        "avg_feedback_rate": _avg_known([lp.get("feedback_rate") for lp in loops]),
        "avg_recovery_rate": _avg_known([lp.get("recovery_rate") for lp in loops]),
        "avg_failure_rate": _avg_known([lp.get("failure_rate") for lp in loops]),
        "unmeasured_kpis": sum(
            1 for lp in loops for k in ("uptime_rate", "feedback_rate", "recovery_rate", "failure_rate")
            if lp.get(k) is None
        ),
        "grade_counts": grade_counts,
        "weaknesses_total": len(weaknesses),
        "weaknesses_p0": sum(1 for w in weaknesses if w.get("severity") == "P0"),
        "weaknesses_p1": sum(1 for w in weaknesses if w.get("severity") == "P1"),
        "weaknesses_p2": sum(1 for w in weaknesses if w.get("severity") == "P2"),
        "pattern_catalog_count": len(META_WEAKNESS_PATTERNS),
    }
    return {
        "ok": True,
        "schema": "closed_loop_meta.v1",
        "ticket": "270102-134",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)),
        "generated_epoch": round(now, 1),
        "summary": summary,
        "loops": loops,
        "weaknesses": weaknesses,
        "improvement_plan": plan,
    }


def independent_cross_audit(eval_res: dict, base_hermes: pathlib.Path | None = None,
                            auditor: str = "gemini_auto_2", now_ts: float | None = None) -> dict:
    """실물 실행 영수증 기반 1~9번 독립 교차감수. L10(자기 작업)은 자체 검수 금지로 명시 제외한다."""
    if not meta_loop10_enabled():
        return {"ok": False, "disabled": True, "reason": "META_LOOP10_V1=0"}
    h = pathlib.Path(base_hermes) if base_hermes is not None else HERMES
    now = time.time() if now_ts is None else float(now_ts)
    ca_data, ca_age, _ = _read_json_meta(h / "state" / "hive_cross_audit_queue.json", now)
    peer_map: dict[str, dict] = {}
    if isinstance(ca_data, dict):
        for it in (ca_data.get("items") or []):
            if isinstance(it, dict) and it.get("ticket"):
                peer_map[str(it["ticket"])] = it

    items = []
    verdict_counts: dict[str, int] = {}
    for lp in (eval_res.get("loops") or []):
        lid = str(lp.get("id") or "")
        tid = str(lp.get("ticket_id") or "")
        codes = {w.get("code") for w in (lp.get("weaknesses") or [])}
        sc = lp.get("script_check") or {}
        receipt_exists = lp.get("uptime_rate") is not None and lp.get("uptime_rate", 0) > 0
        receipt_fresh = "W02_STALE_RECEIPT" not in codes and receipt_exists
        consistent = "W06_FAKE_DONE_RISK" not in codes and "W07_CROSS_SOURCE_DRIFT" not in codes
        rollback_ok = bool(sc.get("exists")) and bool(sc.get("has_rollback_env"))
        if not receipt_exists:
            verdict = "UNVERIFIED"
        elif not consistent:
            verdict = "FAIL"
        elif "W04_HIGH_FAILURE" in codes or "W01_UNWIRED_SCHEDULE" in codes or "W05_LOW_RECOVERY" in codes:
            verdict = "HOLD"
        elif codes:
            verdict = "CONDITIONAL_PASS"
        else:
            verdict = "PASS"
        verdict_counts[verdict] = verdict_counts.get(verdict, 0) + 1
        peer_rec = peer_map.get(tid)
        items.append({
            "loop_id": lid,
            "ticket_id": tid,
            "ticket_status": lp.get("ticket_status"),
            "verdict": verdict,
            "checks": {
                "receipt_exists": receipt_exists,
                "receipt_fresh": receipt_fresh,
                "metric_evidence_consistent": consistent,
                "script_and_rollback_verified": rollback_ok,
            },
            "weakness_codes": sorted(codes),
            "unknown_reasons": lp.get("unknown_reasons") or [],
            "hive_peer_audit": {
                "status": peer_rec.get("status"),
                "verdict": peer_rec.get("verdict"),
                "zero_token_fallback": bool(peer_rec.get("zero_token_fallback")),
                "basis": peer_rec.get("basis"),
            } if isinstance(peer_rec, dict) else None,
        })

    self_exclusion = {
        "loop_id": "L10",
        "ticket_id": "270102-134",
        "verdict": "NEEDS_PEER_AUDIT",
        "self_audit_excluded": True,
        "reason": "작성자 자체 검수 금지 원칙 — advice_recycle.py 변경분은 타 에이전트(codex/claude 등) 독립 교차감수 필요",
    }
    return {
        "ok": True,
        "schema": "closed_loop_cross_audit.v1",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)),
        "auditor": auditor,
        "hive_cross_audit_age_min": ca_age,
        "verdict_counts": verdict_counts,
        "items": items,
        "self_audit_exclusion": self_exclusion,
    }


def _load_last_meta_snapshot(history_path: pathlib.Path) -> dict | None:
    if not history_path.exists():
        return None
    try:
        lines = [ln.strip() for ln in history_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        if not lines:
            return None
        obj = json.loads(lines[-1])
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _compute_remeasure_delta(prev_snap: dict | None, curr_eval: dict) -> dict:
    cs = curr_eval.get("summary") or {}
    if not isinstance(prev_snap, dict) or not isinstance(prev_snap.get("summary"), dict):
        return {
            "status": "BASELINE_CREATED",
            "prev_ts": None,
            "curr_ts": curr_eval.get("generated_at"),
            "weaknesses_before": None,
            "weaknesses_after": cs.get("weaknesses_total"),
            "delta_weaknesses": None,
            "delta_uptime_pp": None,
            "delta_feedback_pp": None,
            "delta_recovery_pp": None,
            "delta_failure_pp": None,
        }
    ps = prev_snap["summary"]

    def _diff(curr_k: str, prev_k: str | None = None) -> float | None:
        a = cs.get(curr_k)
        b = ps.get(prev_k or curr_k)
        if a is None or b is None:
            return None
        return round(float(a) - float(b), 1)

    dw = _diff("weaknesses_total")
    du = _diff("avg_uptime_rate")
    df = _diff("avg_feedback_rate")
    dr = _diff("avg_recovery_rate")
    dfl = _diff("avg_failure_rate")
    if (dw is not None and dw < 0) or (du is not None and du > 0) or (df is not None and df > 0) or (dfl is not None and dfl < 0):
        st = "IMPROVED"
    elif (dw is not None and dw > 0) or (dfl is not None and dfl > 0):
        st = "REGRESSED"
    else:
        st = "UNCHANGED"
    return {
        "status": st,
        "prev_ts": prev_snap.get("generated_at"),
        "curr_ts": curr_eval.get("generated_at"),
        "weaknesses_before": ps.get("weaknesses_total"),
        "weaknesses_after": cs.get("weaknesses_total"),
        "delta_weaknesses": dw,
        "delta_uptime_pp": du,
        "delta_feedback_pp": df,
        "delta_recovery_pp": dr,
        "delta_failure_pp": dfl,
    }


def format_hq_summary(eval_res: dict, audit_res: dict, delta: dict) -> str:
    s = eval_res.get("summary") or {}
    vc = audit_res.get("verdict_counts") or {}
    return (
        f"[폐루프10 메타진화·교차감수] 1~9번 평균 가동 {s.get('avg_uptime_rate', '미확인')}% · "
        f"환류 {s.get('avg_feedback_rate', '미확인')}% · 복구 {s.get('avg_recovery_rate', '미확인')}% · "
        f"실패 {s.get('avg_failure_rate', '미확인')}% | 약점 {s.get('weaknesses_total', 0)}건"
        f"(P0 {s.get('weaknesses_p0', 0)}) | 감수 PASS {vc.get('PASS', 0)}/COND {vc.get('CONDITIONAL_PASS', 0)}"
        f"/HOLD {vc.get('HOLD', 0)}/FAIL {vc.get('FAIL', 0)}/UNV {vc.get('UNVERIFIED', 0)} | "
        f"재측정 {delta.get('status')} (L10 자체검수 제외)"
    )


def render_meta_markdown(payload: dict) -> str:
    ev = payload.get("evaluation") or {}
    au = payload.get("cross_audit") or {}
    dl = payload.get("remeasure_delta") or {}
    s = ev.get("summary") or {}
    lines = [
        "1~9번 폐루프 통합 비교 · 약점 자동개선 · 독립 교차감수 결과",
        "",
        f"- 생성 시각: {ev.get('generated_at')}",
        f"- 평균 지표: 가동률 {s.get('avg_uptime_rate', '미확인')}% / 환류율 {s.get('avg_feedback_rate', '미확인')}% / 복구율 {s.get('avg_recovery_rate', '미확인')}% / 실패율 {s.get('avg_failure_rate', '미확인')}%",
        f"- 발견 약점: 총 {s.get('weaknesses_total', 0)}건 (P0 {s.get('weaknesses_p0', 0)}, P1 {s.get('weaknesses_p1', 0)}, P2 {s.get('weaknesses_p2', 0)}) · 미측정 KPI {s.get('unmeasured_kpis', 0)}칸",
        f"- 재측정 상태: {dl.get('status')} (이전 약점 {dl.get('weaknesses_before')} -> 현재 {dl.get('weaknesses_after')})",
        "",
        "1. 1~9번 폐루프별 실측 지표",
        "",
    ]
    for lp in (ev.get("loops") or []):
        def _fmt(v):
            return "미확인" if v is None else f"{v}%"
        lines.append(
            f"- {lp.get('id')} {lp.get('name')} ({lp.get('ticket_id')} · {lp.get('ticket_status')} · {lp.get('grade')}): "
            f"가동 {_fmt(lp.get('uptime_rate'))}, 환류 {_fmt(lp.get('feedback_rate'))}, "
            f"복구 {_fmt(lp.get('recovery_rate'))}, 실패 {_fmt(lp.get('failure_rate'))}"
        )
        if lp.get("unknown_reasons"):
            lines.append(f"  미확인 사유: {' / '.join(lp['unknown_reasons'])}")
    lines.extend(["", "2. 자동 발견 약점 및 개선 처방", ""])
    for p in (ev.get("improvement_plan") or []):
        lines.append(f"- [{p.get('severity')}] {p.get('loop_id')} {p.get('pattern')}: {p.get('diagnosis')}")
        lines.append(f"  권장 조치({p.get('action_type')}): {p.get('recommended_fix')}")
    lines.extend(["", "3. 실제 영수증 기반 독립 교차감수 결과", ""])
    for it in (au.get("items") or []):
        lines.append(
            f"- {it.get('loop_id')} ({it.get('ticket_id')}): {it.get('verdict')} "
            f"(영수증={it['checks']['receipt_exists']}, 신선={it['checks']['receipt_fresh']}, "
            f"정합={it['checks']['metric_evidence_consistent']}, 롤백={it['checks']['script_and_rollback_verified']})"
        )
    ex = au.get("self_audit_exclusion") or {}
    lines.append(f"- {ex.get('loop_id', 'L10')} ({ex.get('ticket_id', '270102-134')}): {ex.get('verdict')} — {ex.get('reason')}")
    return "\n".join(lines) + "\n"


def run_meta_improve_cycle(base_hermes: pathlib.Path | None = None, apply_safe: bool = False,
                           write: bool = False, report_hq: bool = False, dry_run: bool = False,
                           auditor: str = "gemini_auto_2", md_out: str | None = None,
                           now_ts: float | None = None) -> dict:
    """폐루프 10 전체 순환: 1) 통합 실측·약점 발견 -> 2) 범위 내 안전 갱신 -> 3) 전/후 재측정 -> 4) 독립 교차감수·#총괄 보고."""
    if not meta_loop10_enabled():
        return {"ok": False, "disabled": True, "reason": "META_LOOP10_V1=0"}
    h = pathlib.Path(base_hermes) if base_hermes is not None else HERMES
    now = time.time() if now_ts is None else float(now_ts)
    rep_dir = h / "reports"
    st_dir = h / "state"
    latest_path = rep_dir / "closed_loop_meta_latest.json"
    hist_path = st_dir / "closed_loop_meta_history.jsonl"
    audit_path = st_dir / "closed_loop_cross_audit_latest.json"

    prev_snap = _load_last_meta_snapshot(hist_path)
    before_eval = evaluate_closed_loops(base_hermes=h, now_ts=now)
    safe_actions: list[dict] = []

    if apply_safe and not dry_run and base_hermes is None:
        t10_res = top10(write=True)
        safe_actions.append({
            "action": "refresh_advice_recycle_top10",
            "ok": bool(t10_res.get("written")),
            "path": t10_res.get("written"),
        })

    after_eval = evaluate_closed_loops(base_hermes=h, now_ts=now) if safe_actions else before_eval
    cross_audit = independent_cross_audit(after_eval, base_hermes=h, auditor=auditor, now_ts=now)
    remeasure = _compute_remeasure_delta(prev_snap, after_eval)
    hq_line = format_hq_summary(after_eval, cross_audit, remeasure)

    hq_dispatch = {"attempted": False, "dry_run": bool(dry_run), "summary": hq_line}
    if report_hq:
        hq_dispatch["attempted"] = True
        try:
            if str(SCRIPTS) not in sys.path:
                sys.path.insert(0, str(SCRIPTS))
            import team_bus as _tb
            r = _tb.send("#총괄", hq_line, source=auditor, kind="info", ticket="270102-134", dry_run=bool(dry_run))
            hq_dispatch["result"] = r
            hq_dispatch["ok"] = bool(isinstance(r, dict) and r.get("ok"))
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            hq_dispatch["ok"] = False
            hq_dispatch["error"] = str(exc)[:140]

    payload = {
        "ok": True,
        "schema": "closed_loop_meta_cycle.v1",
        "ticket": "270102-134",
        "generated_at": after_eval.get("generated_at"),
        "dry_run": bool(dry_run),
        "evaluation": after_eval,
        "safe_actions_applied": safe_actions,
        "remeasure_delta": remeasure,
        "cross_audit": cross_audit,
        "hq_report": hq_dispatch,
        "written": {},
    }

    if write and not dry_run:
        ok1, err1 = _atomic_write_json(latest_path, payload)
        ok2, err2 = _atomic_write_json(audit_path, cross_audit)
        payload["written"]["meta_latest"] = str(latest_path) if ok1 else f"ERR:{err1}"
        payload["written"]["cross_audit"] = str(audit_path) if ok2 else f"ERR:{err2}"
        try:
            hist_path.parent.mkdir(parents=True, exist_ok=True)
            snap = {
                "generated_at": after_eval.get("generated_at"),
                "generated_epoch": after_eval.get("generated_epoch"),
                "summary": after_eval.get("summary"),
                "verdict_counts": cross_audit.get("verdict_counts"),
            }
            with hist_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(snap, ensure_ascii=False) + "\n")
            payload["written"]["history"] = str(hist_path)
        except OSError as exc:
            payload["written"]["history"] = f"ERR:{str(exc)[:120]}"

    if md_out and not dry_run:
        try:
            mp = pathlib.Path(md_out)
            mp.parent.mkdir(parents=True, exist_ok=True)
            mp.write_text(render_meta_markdown(payload), encoding="utf-8")
            payload["written"]["markdown"] = str(mp)
        except OSError as exc:
            payload["written"]["markdown"] = f"ERR:{str(exc)[:120]}"

    return payload


def _build_meta_fixture(root: pathlib.Path, now_ts: float, healthy: bool) -> None:
    """격리 시험용 가상 .hermes 트리 생성(정상 예시 vs 나쁜 예시)."""
    for sub in ("state/receipts", "state/ui_zero_audit", "state/work_core_runs",
                "scripts", "data", "reports", "services/runtime/dashboard"):
        (root / sub).mkdir(parents=True, exist_ok=True)

    # 필수 스크립트 모의 생성
    for nm, body in (
        ("unified_health_quota_0tok.py", "# ENFORCE_NO_REASK_V1=0\n"),
        ("auto_gap_ticket_proposer_0tok.py", "# AUTO_GAP_PROPOSER_V1=0\nimport parallel_tier_orchestrator_0tok\n"),
        ("skill_router.py", "# SKILL_ROUTER_ENTRY_FEEDBACK_V1=0\n"),
        ("auto_unified_pickup_0tok.py", "# AUTO_UNIFIED_PICKUP_V1=0\n"),
        ("meta_loop_app_qa.py", "# META_LOOP_QA_V1=0\n"),
        ("parallel_tier_orchestrator_0tok.py", "# LOAD_GATE_V1=0\n"),
        ("auto_assign.py", "# AUTO_ASSIGN_V1=0\n" + ("import parallel_tier_orchestrator_0tok\n# unified_health_quota\n" if healthy else "")),
        ("queue_board.py", "# QB_V1=0\n" + ("# run_close_gate\n" if healthy else "")),
    ):
        (root / "scripts" / nm).write_text(body, encoding="utf-8")
    if healthy:
        p = root / "scripts" / "unified_health_quota_0tok.py"
        p.write_text(p.read_text(encoding="utf-8") + "import parallel_tier_orchestrator_0tok\n", encoding="utf-8")

    # 가상 queue.db
    qdb = root / "state" / "queue.db"
    if qdb.exists():
        qdb.unlink()
    con = sqlite3.connect(str(qdb))
    con.execute("CREATE TABLE tickets(id TEXT, status TEXT, claimed_by TEXT, updated_at REAL)")
    con.execute("CREATE TABLE events(ts REAL, detail TEXT)")
    st_val = "완료" if healthy else "진행중"
    for tid in ("270102-130", "270102-131", "270102-132", "270102-133"):
        con.execute("INSERT INTO tickets VALUES (?,?,?,?)", (tid, st_val, "w1", now_ts - 60))
    con.execute("INSERT INTO events VALUES (?,?)", (now_ts - 60, "완료 완료/a.md"))
    con.commit()
    con.close()

    # 가상 kg.db
    kg = root / "data" / "kg.db"
    if kg.exists():
        kg.unlink()
    kc = sqlite3.connect(str(kg))
    kc.execute("CREATE TABLE hive_lessons(id INTEGER PRIMARY KEY, reuse_count INTEGER)")
    kc.execute("CREATE TABLE lesson_reuse_events(id INTEGER PRIMARY KEY, event_key TEXT)")
    kc.executemany("INSERT INTO hive_lessons VALUES (?,?)", [(1, 3), (2, 1 if healthy else 0)])
    kc.execute("INSERT INTO lesson_reuse_events VALUES (1, 'entry:abc:1')")
    kc.commit()
    kc.close()

    def _w(rel: str, obj, age_sec: float = 60.0):
        fp = root / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        ts = now_ts - age_sec
        os.utime(fp, (ts, ts))

    if healthy:
        _w("state/auto_gap_proposer_state.json", {"last_run": "2027-01-02", "issued": 1})
    _w("state/unified_health_quota_latest.json", {
        "gap_repair_link": {"repair_result": {
            "dry_run": not healthy, "candidate_count": 3, "skipped_sensitive_count": 1,
            "repaired_count": 2 if healthy else 0,
        }},
        "assignment_recommendation": {
            "preferred_worker": "w_ok" if healthy else "codex_locked",
            "eligible_workers": [{"worker": "w_ok" if healthy else "codex_locked"}],
            "blocked_workers": [{"worker": "w_bad"}],
        },
        "close_gate": {"rule_hashes": {
            "passed": "4/4" if healthy else "3/4", "all_ok": healthy,
            "files": {"DECISIONS_LATEST.md": {"ok": healthy}},
        }},
    }, age_sec=60.0 if healthy else 10000.0)
    _w("state/receipts/quota_ledger_latest.json", {"accounts": {"w_ok": {}}})
    _w("state/gemini_quota_report.json", {"workers": {"w_ok": {}}})
    _w("state/system_health.json", {"sections": {"worker_limits": {"names": [] if healthy else ["codex_locked"]}}})

    sr_path = root / "state" / "skill_router_entry_receipts.jsonl"
    sr_lines = [
        json.dumps({"parts_hits": 2 if healthy else 0, "lessons_hits": 2 if healthy else 0,
                    "reuse_counted": [1] if healthy else []})
        for _ in range(4)
    ]
    sr_path.write_text("\n".join(sr_lines) + "\n", encoding="utf-8")
    _w("state/parts_lookup_log.jsonl", {"ts": now_ts - 30, "hits": 1 if healthy else 0})
    _w("state/auto_unified_pickup_seen.json", {"ids": {"a": {}}}, age_sec=60.0 if healthy else 20000.0)
    if healthy:
        (root / "state" / "skill_absorption_receipts.jsonl").write_text(
            json.dumps({"skill_updated": True, "verified": True, "used": True, "failed": False}) + "\n",
            encoding="utf-8",
        )
    elif (root / "state" / "skill_absorption_receipts.jsonl").exists():
        (root / "state" / "skill_absorption_receipts.jsonl").unlink()
    _w("state/docs_skills_mirror_v1.json", {"sha8": {}})
    _w("state/hive_ring_state.json", {"peer_count": 10, "stalled_count": 0 if healthy else 4})
    _w("state/receipts/hub_core038_3m.json", {"results": [
        {"name": "hive:peer-watchdog", "rc": 0}, {"name": "ticket-wake", "rc": 0},
    ]})
    _w("services/runtime/dashboard/homev2_ops_summary.json", {
        "actual": {"done_today": 10, "done_today_verified": 10 if healthy else 5, "done_today_unverified": 0 if healthy else 5}
    })
    _w("state/work_core_runs/run_1.json", {"ok": healthy, "verify": {"ok": healthy}})
    _w("state/lesson_reuse_wire_0tok.json", {
        "tickets": {"T1": {"matched": 2, "hinted": healthy, "applied": healthy}}
    })
    _w("state/ui_zero_audit/closed_loop_state.json", {
        "sigs": {"s1": {"status": "pass"}, "s2": {"status": "resolved" if healthy else "needs_human"}}
    })
    _w("state/ui_audit_5apps_0tok_latest.json", {
        "apps": [{"key": "home", "summary": {"status": "PASS" if healthy else "FAIL"}}]
    })
    _w("state/receipts/meta-loop-qa.json", {"rc": 0 if healthy else 2, "summary": "ok" if healthy else "warn"})
    _w("state/receipts/dynamic_cap.json", {"n100_regulator": {"enabled": True, "load1": 2.5, "heavy_yield": False}})
    _w("state/load_gate.json", {"load1": 2.5})
    _w("state/tier_orchestrator_cache.json", {"k1": {}, "k2": {}} if healthy else {"k1": {}})


def _selftest_meta() -> bool:
    """작업팩 04 반례 시험(나쁜 예시 전부 검출 / 정상 예시 오탐 0) + 발견→개선→재측정 순환 + 자체검수 제외 + 1초 롤백 검증."""
    now = 1798891000.0
    with tempfile.TemporaryDirectory(prefix="meta_loop10_test_") as td:
        tdp = pathlib.Path(td)
        bad_dir = tdp / "bad"
        good_dir = tdp / "good"
        _build_meta_fixture(bad_dir, now, healthy=False)
        _build_meta_fixture(good_dir, now, healthy=True)

        # 1) 나쁜 예시: 8개 핵심 약점 패턴 전부 검출
        bad_res = run_meta_improve_cycle(base_hermes=bad_dir, write=True, dry_run=False, now_ts=now)
        bad_codes = {w["code"] for w in bad_res["evaluation"]["weaknesses"]}
        expected_all = {p["code"] for p in META_WEAKNESS_PATTERNS}
        missing = expected_all - bad_codes
        assert not missing, f"나쁜 예시 미검출 패턴: {missing} (detected={bad_codes})"
        bad_verdicts = {it["loop_id"]: it["verdict"] for it in bad_res["cross_audit"]["items"]}
        assert bad_verdicts["L02"] == "FAIL" and bad_verdicts["L06"] == "FAIL", f"교차감수 FAIL 기대: {bad_verdicts}"

        # 2) 정상 예시: 9개 폐루프 전체 오탐 0건
        good_res = run_meta_improve_cycle(base_hermes=good_dir, write=True, dry_run=False, now_ts=now)
        good_weak = list(good_res["evaluation"]["weaknesses"])
        assert not good_weak, f"정상 예시 오탐 발생: {good_weak}"
        good_verdicts = {it["loop_id"]: it["verdict"] for it in good_res["cross_audit"]["items"]}
        for lid in ("L01", "L02", "L03", "L04", "L05", "L06", "L07", "L08", "L09"):
            assert good_verdicts[lid] == "PASS", f"정상 예시 {lid} 오탐: {good_verdicts[lid]}"

        # 3) 발견 -> 개선 -> 재측정 루프 실증 (bad_dir 상태를 healthy로 개선 후 같은 히스토리에서 재측정)
        _build_meta_fixture(bad_dir, now + 120.0, healthy=True)
        after_res = run_meta_improve_cycle(base_hermes=bad_dir, write=True, dry_run=False, now_ts=now + 120.0)
        delta = after_res["remeasure_delta"]
        assert delta["status"] == "IMPROVED", f"재측정 개선 판정 실패: {delta}"
        assert delta["delta_weaknesses"] is not None and delta["delta_weaknesses"] < 0, f"약점 감소 미확인: {delta}"

        # 4) 자기 일 자체 검수 금지 원칙 확인
        ex = after_res["cross_audit"]["self_audit_exclusion"]
        assert ex["self_audit_excluded"] is True and ex["verdict"] == "NEEDS_PEER_AUDIT", f"자체검수 제외 누락: {ex}"

        # 5) 1초 롤백(META_LOOP10_V1=0) 검증
        prev_env = os.environ.get("META_LOOP10_V1")
        os.environ["META_LOOP10_V1"] = "0"
        try:
            off_ev = evaluate_closed_loops(base_hermes=good_dir, now_ts=now)
            assert off_ev.get("disabled") is True, f"롤백 실패: {off_ev}"
            off_t10 = top10(write=False)
            assert "closed_loops_meta" not in off_t10, "META_LOOP10_V1=0 에서 closed_loops_meta 잔존"
        finally:
            if prev_env is None:
                os.environ.pop("META_LOOP10_V1", None)
            else:
                os.environ["META_LOOP10_V1"] = prev_env

    print(json.dumps({
        "ok": True,
        "status": "META_LOOP10_SELFTEST_PASS",
        "patterns_before": 0,
        "patterns_after": len(META_WEAKNESS_PATTERNS),
        "bad_patterns_detected": f"{len(bad_codes)}/{len(expected_all)}",
        "good_false_positives": len(good_weak),
        "remeasure_before_weaknesses": delta["weaknesses_before"],
        "remeasure_after_weaknesses": delta["weaknesses_after"],
        "remeasure_status": delta["status"],
        "self_audit_excluded": True,
        "rollback_v1_0_pass": True,
    }, ensure_ascii=False))
    return True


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
    known_cmds = (
        "index", "search", "stats", "top10", "selftest",
        "meta-eval", "meta-loop", "cross-audit", "selftest-meta",
        "-h", "--help",
    )
    if argv and argv[0] not in known_cmds:
        argv = ["search"] + argv
    p = argparse.ArgumentParser(description="1~121탄 자문 자산 pgvector 색인·검색·top10 및 10번 메타진화 폐루프")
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

    pme = sub.add_parser("meta-eval")
    pme.add_argument("--write", action="store_true")
    pme.add_argument("--md-out", default=None)
    pme.add_argument("--json", action="store_true")

    pml = sub.add_parser("meta-loop")
    pml.add_argument("--apply-safe", action="store_true")
    pml.add_argument("--write", action="store_true")
    pml.add_argument("--report-hq", action="store_true")
    pml.add_argument("--dry-run", action="store_true")
    pml.add_argument("--auditor", default="gemini_auto_2")
    pml.add_argument("--md-out", default=None)
    pml.add_argument("--json", action="store_true")

    pca = sub.add_parser("cross-audit")
    pca.add_argument("--auditor", default="gemini_auto_2")
    pca.add_argument("--write", action="store_true")
    pca.add_argument("--json", action="store_true")

    sub.add_parser("selftest-meta")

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
    if a.cmd == "meta-eval":
        r = run_meta_improve_cycle(apply_safe=False, write=a.write, report_hq=False, dry_run=False, md_out=a.md_out)
        print(json.dumps(r["evaluation"] if r.get("ok") else r, ensure_ascii=False, indent=1))
        return 0 if r.get("ok") else 1
    if a.cmd == "meta-loop":
        r = run_meta_improve_cycle(
            apply_safe=a.apply_safe, write=a.write, report_hq=a.report_hq,
            dry_run=a.dry_run, auditor=a.auditor, md_out=a.md_out,
        )
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0 if r.get("ok") else 1
    if a.cmd == "cross-audit":
        ev = evaluate_closed_loops()
        if not ev.get("ok"):
            print(json.dumps(ev, ensure_ascii=False, indent=1))
            return 1
        au = independent_cross_audit(ev, auditor=a.auditor)
        if a.write:
            ok_w, err_w = _atomic_write_json(META_AUDIT_PATH, au)
            au["written"] = str(META_AUDIT_PATH) if ok_w else f"ERR:{err_w}"
        print(json.dumps(au, ensure_ascii=False, indent=1))
        return 0 if au.get("ok") else 1
    if a.cmd == "selftest-meta":
        return 0 if _selftest_meta() else 1
    p.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
