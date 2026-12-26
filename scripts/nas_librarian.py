#!/usr/bin/env python3
"""NAS 개인 사서 하이브리드 검색 · 원문 passage 추출 · 티켓 자산 링크 검사기 (261217-91, 261217-83).

기존 Meilisearch(:7700) + SQLite(nas_index.db)를 재사용해:
1. 키워드 + 한국어 의미/동의어 확장 + 2-gram 유사도 하이브리드 검색과 passage 재순위
2. 원문 passage(줄 번호·소제목·발췌) 및 읽기 전용 뷰어(/api/nas-passage) 링크 생성
3. 티켓의 관련 파일·앱 화면·증거 자리 링크 추출 및 끊긴 링크 낡음 표시

원칙:
- NAS 원본은 읽기 전용으로만 조회하며 밖으로 내보내지 않는다.
- 비밀 파일(.env, auth.json, *.key, *.secret, secrets/)과 /mnt/nas_10tb/인우/ 는 절대 접근하지 않는다.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import sqlite3
import sys
import urllib.parse
import urllib.request
from contextlib import closing
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

HERMES_ROOT = Path("/home/fred9303/.hermes")
NAS_ROOT = Path("/mnt/nas_10tb/hermes")
BACKLOG_ROOT = NAS_ROOT / "04_에이전트_협업" / "공유" / "백로그_큐"
INV_LOCAL_ROOT = HERMES_ROOT / "governance" / "investigation"
INV_SHARED_ROOT = NAS_ROOT / "04_에이전트_협업" / "공유" / "조사지도"
DASHBOARD_ROOT = HERMES_ROOT / "services" / "runtime" / "dashboard"
SCRIPTS_ROOT = HERMES_ROOT / "scripts"
NAS_INDEX_DB = Path("/home/fred9303/hot_cache/nas_index.db")
MEILI_URL = "http://127.0.0.1:7700"
MEILI_SECRET_FILE = HERMES_ROOT / "registry" / "secrets" / "shared_a7a71514.secret"

ALLOWED_READ_ROOTS = (
    NAS_ROOT,
    INV_LOCAL_ROOT,
    SCRIPTS_ROOT,
    DASHBOARD_ROOT,
)
BLOCKED_PATH_PARTS = ("/mnt/nas_10tb/인우", "/secrets/", "/registry/secrets/")
BLOCKED_EXTENSIONS = (".env", ".key", ".pem", ".secret")
BLOCKED_FILENAMES = ("auth.json", "secrets.json", "credentials.json")
ALLOWED_TEXT_EXTS = {
    ".md", ".txt", ".json", ".csv", ".py", ".html", ".js", ".css", ".sh", ".yaml", ".yml",
}

# 한국어 도메인 의미·동의어 확장 그룹 (로컬 LLM 없이 의미 검색 보강)
SYNONYM_GROUPS = [
    {"검색", "사서", "찾기", "조회", "색인", "인덱스", "출처", "근거", "passage", "발췌", "하이브리드"},
    {"티켓", "투두", "일감", "할일", "백로그", "큐", "대기", "진행중", "완료", "보류", "선점"},
    {"링크", "연결", "자산", "파일", "화면", "증거", "낡음", "끊김", "경로"},
    {"운전직", "기관사", "전철", "열차", "도시철도", "부산교통공사", "신호", "제동", "ATS", "ATO", "운전규정"},
    {"제동", "브레이크", "정지", "비상제동", "공기제동", "회생제동", "멈춤"},
    {"투자", "주식", "종목", "매수", "매도", "비중", "리밸런싱", "배당", "수익률", "차트"},
    {"무한매수", "무매", "VR", "밸류리밸런싱", "라오어", "SOXL", "TQQQ", "ETF"},
    {"거래량", "매물대", "돌파", "지지", "저항", "추세", "이동평균", "이평선"},
    {"공부", "학습", "암기", "퀴즈", "오답", "노트", "시험", "단위", "공식", "역학"},
    {"대시보드", "협업관제", "모바일", "화면", "설치", "PWA", "버튼", "알약", "모달"},
    {"안정화", "장애", "오류", "복구", "재시도", "타임아웃", "건강", "헬스", "감시"},
    {"백업", "보안", "비밀", "토큰", "권한", "잠금", "격리"},
    {"브리핑", "뉴스", "요약", "아침", "리서치", "보고서"},
]

_SYN_MAP: dict[str, set[str]] = {}
for _grp in SYNONYM_GROUPS:
    for _w in _grp:
        _SYN_MAP.setdefault(_w.lower(), set()).update(x for x in _grp if x.lower() != _w.lower())

STOP_WORDS = {
    "그리고", "그래서", "또한", "위해", "통해", "대한", "있다", "없다", "하는", "한다",
    "에서", "으로", "무엇", "어떻게", "어디", "관련", "자료", "문서", "내용", "확인",
    "찾아", "보여", "알려", "주세요", "해줘", "있는", "되는", "것", "수",
}

KNOWN_APP_SCREENS = {
    "collab.html": ("협업관제", "/collab.html"),
    "study.html": ("공부방", "/study.html"),
    "invest.html": ("투자 대시보드", "/invest.html"),
    "aptech.html": ("앱테크", "/aptech.html"),
    "bottleneck.html": ("병목 관제", "/bottleneck.html"),
    "music.html": ("뮤직", "/music.html"),
    "work-app": ("업무앱", "/work-app/"),
}


def resolve_safe_read_path(raw_path: str) -> Path | None:
    """허용된 읽기 전용 루트 내 안전한 텍스트/코드 파일 경로만 반환한다."""
    raw = urllib.parse.unquote(str(raw_path or "").strip())
    if not raw:
        return None
    if any(b in raw for b in BLOCKED_PATH_PARTS):
        return None
    cand = Path(raw) if raw.startswith("/") else (NAS_ROOT / raw)
    try:
        fp = cand.resolve()
    except OSError:
        return None
    s_fp = str(fp)
    if any(b in s_fp for b in BLOCKED_PATH_PARTS):
        return None
    if fp.name.lower() in BLOCKED_FILENAMES or fp.suffix.lower() in BLOCKED_EXTENSIONS:
        return None
    if fp.suffix.lower() not in ALLOWED_TEXT_EXTS:
        return None
    if not fp.is_file():
        return None
    for root in ALLOWED_READ_ROOTS:
        try:
            fp.relative_to(root.resolve())
            return fp
        except (ValueError, OSError):
            continue
    return None


def _meili_headers() -> dict[str, str]:
    hdr = {"Content-Type": "application/json"}
    try:
        if MEILI_SECRET_FILE.is_file():
            tok = MEILI_SECRET_FILE.read_text(encoding="utf-8").strip()
            if tok:
                hdr["Authorization"] = "Bearer " + tok
                return hdr
    except OSError:
        pass
    try:
        if str(SCRIPTS_ROOT) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_ROOT))
        from hermes_secrets import read as _hs_read
        tok = _hs_read("shared_a7a71514")
        if tok:
            hdr["Authorization"] = "Bearer " + tok
    except Exception:
        pass
    return hdr


def _meili_search(index: str, q: str, limit: int = 8) -> list[dict]:
    if not q:
        return []
    data = json.dumps({"q": q, "limit": limit}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{MEILI_URL}/indexes/{index}/search",
        data=data,
        headers=_meili_headers(),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=2.5) as r:
            return json.loads(r.read().decode("utf-8")).get("hits") or []
    except Exception:
        return []


def _meili_search_batch(queries: list[tuple[str, str, int]]) -> list[list[dict]]:
    if os.getenv("HERMES_NAS_SEARCH_MULTI", "1") != "0":
        body = {"queries": [
            {"indexUid": index, "q": query, "limit": limit}
            for index, query, limit in queries
        ]}
        request = urllib.request.Request(
            f"{MEILI_URL}/multi-search",
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers=_meili_headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=1.0) as response:
                results = json.load(response)["results"]
            if len(results) == len(queries) and all(
                result.get("indexUid") == index and isinstance(result.get("hits"), list)
                for result, (index, _, _) in zip(results, queries)
            ):
                return [result["hits"] for result in results]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
    return [_meili_search(index, query, limit) for index, query, limit in queries]


def tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[가-힣]{2,}|[A-Za-z0-9][A-Za-z0-9_\-]{1,}", text or "")
    out: list[str] = []
    seen: set[str] = set()
    for t in tokens:
        lt = t.lower()
        if lt in STOP_WORDS or lt in seen:
            continue
        seen.add(lt)
        out.append(lt)
    return out


def expand_query(query: str) -> tuple[list[str], list[str]]:
    """원본 토큰과 의미/동의어 확장 토큰을 분리해 반환한다."""
    base = tokenize(query)
    expanded: list[str] = []
    seen = set(base)
    for tok in base:
        for syn in _SYN_MAP.get(tok, ()):
            ls = syn.lower()
            if ls not in seen:
                seen.add(ls)
                expanded.append(ls)
        # 한국어 2글자 이상 부분어 매칭 보강 (예: '제동장치' -> '제동', '장치')
        if re.match(r"^[가-힣]{4,}$", tok):
            for part in (tok[:2], tok[2:]):
                if len(part) >= 2 and part not in seen and part not in STOP_WORDS:
                    seen.add(part)
                    expanded.append(part)
    return base, expanded[:12]


def _bigrams(text: str) -> set[str]:
    clean = re.sub(r"\s+", "", (text or "").lower())
    if len(clean) < 2:
        return {clean} if clean else set()
    return {clean[i : i + 2] for i in range(len(clean) - 1)}



def resolve_ticket_ref(hit: dict) -> dict | None:
    """Resolve only indexed ticket metadata against local canonical queue mirror.
    Does not grant generic file-reading permission or read ticket contents.
    """
    import os, sqlite3, datetime
    if os.getenv("NAS_LIB_TICKET_REF_V1", "0") != "1":
        return None
    tid=str(hit.get("id") or "").strip()
    raw=str(hit.get("path") or "").strip()
    rel=Path(raw)
    lanes={"대기","진행중","완료","보류"}
    if not tid or len(tid)>128 or not raw or rel.is_absolute() or ".." in rel.parts or "\\" in raw or rel.suffix.lower()!=".md" or not rel.parts or rel.parts[0] not in lanes:
        return None
    root=HERMES_ROOT/"local_queue/백로그_큐"
    db=HERMES_ROOT/"state/queue.db"
    try:
        con=sqlite3.connect(db.as_uri()+"?mode=ro",uri=True,timeout=0.05)
        try:
            con.execute("PRAGMA query_only=ON")
            row=con.execute("SELECT filename,folder,status,updated_at FROM tickets WHERE id=? LIMIT 1",(tid,)).fetchone()
        finally:con.close()
        if not row or row[0]!=rel.as_posix() or row[1]!=rel.parts[0] or row[2] not in lanes or row[2]!=row[1]:
            return None
        cand=root/rel
        fp=cand.resolve()
        fp.relative_to(root.resolve())
        if cand.is_symlink() or not fp.is_file():return None
        at=datetime.datetime.fromtimestamp(fp.stat().st_mtime,datetime.timezone.utc).isoformat()
        return {"id":tid,"path":str(rel),"status":row[2],"source":"state/queue.db + local canonical file metadata",
                "mtime":at,"passage_available":False,"verified_completion":False}
    except (OSError,ValueError,sqlite3.Error):
        return None

def _resolve_hit_path(index: str, hit: dict) -> Path | None:
    raw = str(hit.get("path") or "").strip()
    if not raw:
        return None
    if index == "nas_docs":
        cand = NAS_ROOT / raw
    elif index == "investigation":
        area = str(hit.get("area") or "")
        base = INV_SHARED_ROOT if "공유" in area else INV_LOCAL_ROOT
        cand = base / raw
    elif index == "tickets":
        cand = BACKLOG_ROOT / raw
    else:
        cand = Path(raw) if raw.startswith("/") else (NAS_ROOT / raw)
    return resolve_safe_read_path(str(cand))


def _sqlite_candidates(tokens: list[str], limit: int = 8) -> list[tuple[str, Path]]:
    if not tokens or not NAS_INDEX_DB.is_file():
        return []
    out: list[tuple[str, Path]] = []
    try:
        with closing(sqlite3.connect(f"file:{NAS_INDEX_DB}?mode=ro", uri=True, timeout=2.0)) as con:
            clauses = " OR ".join(["name LIKE ?"] * min(len(tokens), 4))
            where = f"({clauses}) AND (name LIKE '%.md' OR name LIKE '%.txt')"
            params = [f"%{t}%" for t in tokens[:4]] + [limit * 2]
            if os.getenv("HERMES_NAS_SEARCH_BOUNDED_LOOKUP", "1") == "0":
                rows = con.execute(
                    f"SELECT path, name FROM files WHERE {where} ORDER BY mtime DESC LIMIT ?", params
                ).fetchall()
            else:
                # Keep both reads on one snapshot while the indexer is updating the database.
                con.execute("BEGIN")
                rows = con.execute(
                    "SELECT path, name FROM files WHERE mtime >= "
                    "(SELECT mtime FROM files ORDER BY mtime DESC LIMIT 1 OFFSET 4095) "
                    f"AND {where} ORDER BY mtime DESC, rowid DESC LIMIT ?",
                    params,
                ).fetchall()
                if len(rows) < limit * 2:
                    # For sparse matches, a sequential scan avoids random reads across the mtime index.
                    rows = con.execute(
                        f"SELECT path, name FROM files NOT INDEXED WHERE {where} "
                        "ORDER BY mtime DESC, rowid DESC LIMIT ?",
                        params,
                    ).fetchall()
        for p_str, _ in rows:
            fp = resolve_safe_read_path(p_str)
            if fp:
                out.append(("nas_files", fp))
    except Exception:
        pass
    return out[:limit]


def _split_passages(text: str, max_chars: int = 520) -> list[dict]:
    """문서를 소제목·문단 단위의 passage(줄 번호 포함)로 분할한다."""
    lines = text.splitlines()
    passages: list[dict] = []
    cur_heading = ""
    buf: list[str] = []
    start_ln = 1

    def _flush(end_ln: int) -> None:
        nonlocal buf, start_ln
        body = "\n".join(buf).strip()
        if len(body) >= 20:
            passages.append({
                "heading": cur_heading,
                "start_line": start_ln,
                "end_line": end_ln,
                "text": body[:max_chars],
            })
        buf = []
        start_ln = end_ln + 1

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        m_h = re.match(r"^#{1,4}\s+(.+)$", stripped)
        if m_h:
            if buf:
                _flush(idx - 1)
            cur_heading = m_h.group(1).strip()
            start_ln = idx
            buf = [stripped]
            continue
        if not stripped and sum(len(x) for x in buf) >= 180:
            _flush(idx - 1)
            continue
        buf.append(line)
        if sum(len(x) for x in buf) >= max_chars:
            _flush(idx)
    if buf:
        _flush(len(lines))
    return passages


def _score_passage(
    query: str,
    base_tokens: list[str],
    exp_tokens: list[str],
    q_bigrams: set[str],
    title: str,
    passage: dict,
) -> float:
    body = passage["text"]
    heading = passage.get("heading") or ""
    low_body = body.lower()
    low_head = (heading + " " + title + " " + title.replace("_", " ")).lower()
    score = 0.0

    # 1. 정확 구문 매칭
    q_low = query.strip().lower()
    if len(q_low) >= 2 and q_low in low_body:
        score += 6.0
    if len(q_low) >= 2 and q_low in low_head:
        score += 4.0

    # 2. 기본 키워드 커버리지 + BM25 스타일 빈도 가중
    matched_base = 0
    for tok in base_tokens:
        cnt = low_body.count(tok)
        h_cnt = low_head.count(tok)
        if cnt > 0 or h_cnt > 0:
            matched_base += 1
            score += 2.2 * (1.0 + min(cnt, 4) * 0.35) + (1.8 if h_cnt > 0 else 0.0)
    if base_tokens:
        score += 3.0 * (matched_base / len(base_tokens))

    # 3. 의미/동의어 확장 매칭
    for tok in exp_tokens:
        if tok in low_body:
            score += 1.1
        if tok in low_head:
            score += 0.9

    # 4. 2-gram 유사도 (한국어 복합어·조사 변형 흡수)
    if q_bigrams:
        p_bi = _bigrams(heading + " " + body[:300])
        if p_bi:
            overlap = len(q_bigrams & p_bi) / max(len(q_bigrams), 1)
            score += 2.5 * overlap

    # 메타/빈 껍데기 감점
    if len(body) < 40:
        score *= 0.5
    return round(score, 3)


def hybrid_search(query: str, limit: int = 8, include_tickets: bool = True) -> dict:
    """키워드 + 의미 확장 + 원문 passage 재순위를 수행하고 출처 링크를 붙인다."""
    q = (query or "").strip()
    if not q:
        return {"ok": True, "query": q, "count": 0, "results": []}

    base_tokens, exp_tokens = expand_query(q)
    q_bigrams = _bigrams(q)
    sem_q = " ".join((base_tokens + exp_tokens)[:8])

    indexes = ["nas_docs", "investigation"]
    if include_tickets:
        indexes.append("tickets")

    candidates: dict[str, tuple[str, Path, str]] = {}
    ticket_refs = {}

    variants = [(q, 6)]
    if sem_q and sem_q != q:
        variants.append((sem_q, 5))
    queries = [(idx, term, size) for idx in indexes for term, size in variants]
    batch_hits = _meili_search_batch(queries)
    for idx, offset in zip(indexes, range(0, len(queries), len(variants))):
        hits = batch_hits[offset:offset + len(variants)]
        for h in (hit for group in hits for hit in group):
            if idx == "tickets" and os.getenv("NAS_LIB_TICKET_REF_V1", "0") == "1":
                ref=resolve_ticket_ref(h)
                if ref and len(ticket_refs)<limit:ticket_refs[ref["id"]]=ref
                continue
            fp = _resolve_hit_path(idx, h)
            if not fp:
                continue
            key = str(fp)
            if key not in candidates:
                title = str(h.get("title") or fp.stem).strip()
                candidates[key] = (idx, fp, title)

    for idx, fp in _sqlite_candidates(base_tokens + exp_tokens[:4], limit=6):
        key = str(fp)
        if key not in candidates:
            candidates[key] = (idx, fp, fp.stem)

    scored_passages: list[dict] = []
    for src, fp, title in list(candidates.values())[:20]:
        try:
            raw_text = fp.read_text(encoding="utf-8", errors="ignore")[:80000]
        except OSError:
            continue
        passages = _split_passages(raw_text)
        if not passages:
            continue
        best_for_file: list[tuple[float, dict]] = []
        for ps in passages[:60]:
            sc = _score_passage(q, base_tokens, exp_tokens, q_bigrams, title, ps)
            if sc > 0.8:
                best_for_file.append((sc, ps))
        best_for_file.sort(key=lambda x: x[0], reverse=True)
        for sc, ps in best_for_file[:2]:
            rel_path = str(fp)
            for root in (NAS_ROOT, INV_LOCAL_ROOT, HERMES_ROOT):
                try:
                    rel_path = str(fp.relative_to(root))
                    break
                except ValueError:
                    continue
            scored_passages.append({
                "source": src,
                "title": title,
                "path": str(fp),
                "rel_path": rel_path,
                "heading": ps["heading"] or title,
                "start_line": ps["start_line"],
                "end_line": ps["end_line"],
                "passage": ps["text"],
                "score": sc,
                "passage_url": (
                    f"/api/nas-passage?path={urllib.parse.quote(str(fp))}"
                    f"&line={ps['start_line']}&end={ps['end_line']}"
                ),
            })

    scored_passages.sort(key=lambda x: x["score"], reverse=True)
    # 같은 파일 중복이 너무 많지 않게 상위 limit개 선택
    final_results: list[dict] = []
    per_file_cnt: dict[str, int] = {}
    for item in scored_passages:
        p = item["path"]
        if per_file_cnt.get(p, 0) >= 2:
            continue
        per_file_cnt[p] = per_file_cnt.get(p, 0) + 1
        final_results.append(item)
        if len(final_results) >= limit:
            break

    return {
        "ok": True,
        "query": q,
        "expanded_terms": exp_tokens[:8],
        "count": len(final_results),
        "results": final_results,
        **({"ticket_refs":list(ticket_refs.values())} if os.getenv("NAS_LIB_TICKET_REF_V1", "0")=="1" else {}),
    }


def read_passage(raw_path: str, line: int = 1, end_line: int | None = None, context: int = 8) -> dict:
    """원문 파일에서 지정 줄 범위의 passage를 읽기 전용으로 안전하게 반환한다."""
    fp = resolve_safe_read_path(raw_path)
    if fp is None:
        return {"ok": False, "error": "허용되지 않은 경로이거나 파일이 없습니다."}
    try:
        lines = fp.read_text(encoding="utf-8", errors="replace")[:300000].splitlines()
        st = fp.stat()
    except OSError as exc:
        return {"ok": False, "error": str(exc)[:160]}

    total = len(lines)
    s_ln = max(1, min(int(line or 1), max(1, total)))
    e_ln = max(s_ln, min(int(end_line or (s_ln + 15)), max(1, total)))
    ctx_start = max(1, s_ln - context)
    ctx_end = min(total, e_ln + context)

    # 가장 가까운 상위 마크다운 소제목 탐색
    heading = ""
    for i in range(s_ln - 1, -1, -1):
        m = re.match(r"^#{1,4}\s+(.+)$", lines[i].strip())
        if m:
            heading = m.group(1).strip()
            break

    passage_text = "\n".join(lines[s_ln - 1 : e_ln])
    context_lines = [
        {"line": ln_no, "text": lines[ln_no - 1], "highlight": (s_ln <= ln_no <= e_ln)}
        for ln_no in range(ctx_start, ctx_end + 1)
    ]
    return {
        "ok": True,
        "path": str(fp),
        "name": fp.name,
        "heading": heading or fp.stem,
        "line": s_ln,
        "end_line": e_ln,
        "total_lines": total,
        "passage": passage_text,
        "context_lines": context_lines,
        "size": st.st_size,
        "mtime": datetime.fromtimestamp(st.st_mtime, ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M"),
    }


def extract_ticket_asset_links(text: str, meta: dict | None = None) -> list[dict]:
    """티켓에서 관련 파일·앱 화면·증거 자리 링크를 추출하고 끊김(낡음) 여부를 검사한다."""
    meta = meta or {}
    links: list[dict] = []
    seen: set[str] = set()

    def _add_file(raw_p: str, category: str) -> None:
        raw_p = str(raw_p or "").strip().strip("`'\".,;)>]")
        if not raw_p or raw_p in seen:
            return
        if any(b in raw_p for b in BLOCKED_PATH_PARTS):
            return
        seen.add(raw_p)
        fp = resolve_safe_read_path(raw_p)
        # 상대 파일명(예: collab.html, server.py)이면 dashboard/scripts에서 찾아본다
        if fp is None and not raw_p.startswith("/"):
            for base in (DASHBOARD_ROOT, DASHBOARD_ROOT / "routes", DASHBOARD_ROOT / "static" / "js", SCRIPTS_ROOT, BACKLOG_ROOT):
                cand = resolve_safe_read_path(str(base / raw_p))
                if cand:
                    fp = cand
                    break
        ok = fp is not None
        item = {
            "kind": category,
            "label": Path(raw_p).name or raw_p,
            "path": str(fp) if fp else raw_p,
            "ok": ok,
            "stale": not ok,
            "status_label": "열림" if ok else "낡음 · 끊긴 링크",
        }
        if ok:
            item["url"] = f"/api/nas-passage?path={urllib.parse.quote(str(fp))}&line=1&end=60"
        links.append(item)

    # 1. frontmatter target_file / output / files
    for key, cat in (("target_file", "관련 파일"), ("output", "증거 자리"), ("files", "관련 파일")):
        val = str(meta.get(key) or "").strip()
        if val:
            for part in re.split(r"[,;\s]+", val):
                if part and "." in part:
                    _add_file(part, cat)

    # 2. 본문 내 절대 경로 (/mnt/nas_10tb/..., /home/fred9303/.hermes/...)
    for m in re.finditer(r"(/(?:mnt/nas_10tb/hermes|home/fred9303/\.hermes)/[^\s`'\"<>()\]\[]+\.(?:md|txt|csv|json|py|html|js|sh|yaml))", text or ""):
        p = m.group(1).rstrip(".,;")
        cat = "증거 자리" if ("/증거/" in p or "증거" in p or "report" in p or "보고" in p) else "관련 파일"
        _add_file(p, cat)

    # 3. 앱 화면 링크 (/collab.html, /study.html 등)
    combined = (str(meta.get("target_file") or "") + "\n" + (text or ""))
    for fname, (label, url) in KNOWN_APP_SCREENS.items():
        if fname in combined and url not in seen:
            seen.add(url)
            links.append({
                "kind": "앱 화면",
                "label": f"{label} ({url})",
                "path": url,
                "url": url,
                "ok": True,
                "stale": False,
                "status_label": "화면 열기",
            })

    return links[:16]


def main() -> None:
    ap = argparse.ArgumentParser(description="NAS 개인 사서 하이브리드 검색")
    sub = ap.add_subparsers(dest="cmd")

    sp_s = sub.add_parser("search", help="질의 하이브리드 검색")
    sp_s.add_argument("query", nargs="+")
    sp_s.add_argument("--limit", type=int, default=5)
    sp_s.add_argument("--json", action="store_true")

    sp_p = sub.add_parser("passage", help="원문 passage 읽기")
    sp_p.add_argument("path")
    sp_p.add_argument("--line", type=int, default=1)
    sp_p.add_argument("--end", type=int, default=None)

    args = ap.parse_args()
    if args.cmd == "passage":
        res = read_passage(args.path, line=args.line, end_line=args.end)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    q = " ".join(getattr(args, "query", []) or []).strip()
    if not q:
        ap.print_help()
        return
    res = hybrid_search(q, limit=getattr(args, "limit", 5))
    if getattr(args, "json", False):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"질의: {q} ({res['count']}건)")
        for i, it in enumerate(res["results"], 1):
            print(f"{i}. [{it['source']}] {it['title']} ({it['heading']}) L{it['start_line']}-{it['end_line']} · score={it['score']}")
            print(f"   링크: {it['passage_url']}")
            print(f"   발췌: {it['passage'].replace(chr(10), ' ')[:120]}")


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
