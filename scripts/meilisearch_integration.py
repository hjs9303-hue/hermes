#!/usr/bin/env python3
"""Meilisearch 통합 검색 라우터 (티켓 261217-ORG01, keyring1-1)

색인 37,431건(티켓 1,375 · nas_docs 428 · investigation 214 · media 36 · archive 443 + NAS 파일 목록 39,870건 SQLite)을
기본 검색 길로 승격한다. 대규모 폴더 스캔(find/grep -r)은 사유를 적은 경우에만, 아니면 검색으로 우회한다.

사용:
  meilisearch_integration.py find "교번앱" [--scope all|tickets|docs|media|files] [--limit 5] [--json]
  meilisearch_integration.py path <경로>          # 원본 확인: 존재·크기·수정시각(버전)·인덱스 최신성
  meilisearch_integration.py guard <디렉터리> [찾을말]   # 스캔 전 확인 — 파일 수가 많으면 검색으로 우회 권고
  meilisearch_integration.py stats

원칙
  · 새 서비스 없음. meili_search.py(:7700) 와 hot_cache/nas_index.db(SQLite) 재사용.
  · 결과마다 원본 위치(path)·버전(updated·mtime)·원본 확인 규칙 한 줄을 붙인다.
  · 원본 확인은 `path` 로 한다(인덱스는 사본, 원본이 진실).
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import meili_search as _m  # noqa: E402

NAS_INDEX_DB = os.path.expanduser("~/hot_cache/nas_index.db")
MEILI_URL = "http://127.0.0.1:7700"
SCOPES = {
    "tickets": ("tickets",),
    "docs": ("nas_docs", "investigation"),
    "media": ("media",),
    "archive": ("archive",),
    "all": ("tickets", "nas_docs", "investigation", "media"),
}
GUARD_LIMIT = 200   # 이보다 많은 파일이 있는 폴더를 스캔하려 하면 검색으로 우회 권고


def _meili_stats() -> dict:
    h = _m._headers()
    req = urllib.request.Request(MEILI_URL + "/stats", headers=h)
    return json.loads(urllib.request.urlopen(req, timeout=5).read().decode())


def _sqlite_count(root: str) -> int:
    if not os.path.exists(NAS_INDEX_DB):
        return -1
    try:
        con = sqlite3.connect(f"file:{NAS_INDEX_DB}?mode=ro", uri=True, timeout=3)
        cur = con.execute("SELECT count(*) FROM files WHERE path LIKE ?", (root.rstrip("/") + "/%",))
        n = cur.fetchone()[0]
        con.close()
        return n
    except Exception:
        return -1


def _sqlite_search(q: str, limit: int) -> list[dict]:
    if not os.path.exists(NAS_INDEX_DB):
        return []
    try:
        con = sqlite3.connect(f"file:{NAS_INDEX_DB}?mode=ro", uri=True, timeout=3)
        cur = con.execute(
            "SELECT path, name, size, mtime FROM files WHERE name LIKE ? ORDER BY mtime DESC LIMIT ?",
            (f"%{q}%", limit),
        )
        out = [{"path": r[0], "title": r[1], "size": r[2], "mtime": r[3]} for r in cur.fetchall()]
        con.close()
        return out
    except Exception:
        return []


def _hit_line(idx: str, h: dict) -> str:
    title = h.get("title") or h.get("name") or h.get("key") or "?"
    path = h.get("path") or ""
    state = h.get("state") or h.get("folder") or ""
    upd = h.get("updated") or ""
    extra = ", ".join(x for x in [state, upd] if x)
    snip = (h.get("snippet") or h.get("summary") or "").replace("\n", " ")[:90]
    return f"[{idx}] {title} · {path}" + (f" · {extra}" if extra else "") + (f"\n    {snip}" if snip else "")


def cmd_find(a):
    t0 = time.time()
    q = a.query
    scopes = SCOPES.get(a.scope) or (a.scope,)
    results = {}
    for sc in scopes:
        try:
            results[sc] = _m.search(q, limit=a.limit, index=sc)
        except Exception as exc:
            results[sc] = {"error": str(exc), "hits": []}
    ms = round((time.time() - t0) * 1000, 1)
    file_hits = _sqlite_search(q, a.limit) if a.scope in ("files", "all") else []
    if a.json:
        print(json.dumps({"query": q, "ms": ms, "indexes": results, "files": file_hits}, ensure_ascii=False))
        return 0
    this_ms = round((time.time() - t0) * 1000, 1)
    print(f"질의: {q} · {this_ms}ms (Meili {ms}ms)")
    for sc, r in results.items():
        hits = r.get("hits") or []
        print(f"— {sc}: {r.get('estimatedTotalHits', len(hits))}건 중 {len(hits)}건")
        for h in hits:
            print("  " + _hit_line(sc, h))
    if file_hits:
        print(f"— files(SQLite): {len(file_hits)}건")
        for f in file_hits:
            print(f"  [files] {f['path']} · {f['size']}B · mtime {time.strftime('%Y-%m-%d %H:%M', time.localtime(f['mtime'] or 0))}")
    print("원본 확인: `meilisearch_integration.py path <경로>` 로 존재·크기·수정시각을 확인한 뒤 그 파일을 연다. 인덱스는 사본이다.")
    return 0


def cmd_path(a):
    p = a.path
    ex = os.path.exists(p)
    print(f"원본: {p}")
    print("존재:", "예" if ex else "아니오")
    if ex:
        st = os.stat(p)
        print(f"크기: {st.st_size}B · 수정: {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(st.st_mtime))} (버전 표시)")
    # 인덱스 쪽 최신성 — 파일명으로 티켓 인덱스 한 번 찾아본다
    base = os.path.basename(p).rsplit(".", 1)[0]
    key = base.split("_")[0]
    try:
        r = _m.search(key, limit=3, index="tickets")
        hit = next((h for h in (r.get("hits") or []) if h.get("path") == p or base[:20] in (h.get("path") or "")), None)
        if hit:
            print(f"인덱스: tickets · state={hit.get('state')} · updated={hit.get('updated')}")
        else:
            print("인덱스: tickets 에서 이 경로를 찾지 못함(미확인)")
    except Exception as exc:
        print("인덱스: 확인 실패 —", exc)
    print("규칙: 인덱스 값이 원본과 다르면 원본이 진실. 인덱스 갱신 전이면 원본 파일을 연다.")
    return 0


def cmd_guard(a):
    d = os.path.abspath(a.dir)
    if not os.path.isdir(d):
        print("폴더가 아닙니다:", d)
        return 2
    n = _sqlite_count(d)
    if n < 0:
        print("NAS 파일 인덱스(SQLite)가 없어 셀 수 없음 — 스캔은 피하고 검색을 쓴다.")
        return 0
    if n > GUARD_LIMIT:
        print(f"GUARD: {d} 아래 {n:,}개 파일 — 그대로 스캔하지 말고 Meili 검색을 쓴다.")
        print(f"  대신: python3 {os.path.basename(__file__)} find \"{a.term or '<찾을말>'}\"")
        print(f"  사유를 적고 그래도 스캔하려면: GUARD_OVERRIDE=1 (사유를 진행 기록에 남긴다)")
        return 1 if os.environ.get("GUARD_OVERRIDE") != "1" else 0
    print(f"OK: {d} 아래 {n:,}개 파일 — 작으니 스캔해도 된다.")
    return 0


def cmd_stats(a):
    st = _meili_stats()
    tot = 0
    for name, ix in (st.get("indexes") or {}).items():
        c = ix.get("numberOfDocuments", 0)
        tot += c
        print(f"- {name}: {c:,}건")
    print(f"Meili 색인 합계: {tot:,}건 · DB {st.get('databaseSize', 0)/1e6:.0f}MB · 마지막 갱신 {st.get('lastUpdate','')}")
    n = _sqlite_count("/mnt/nas_10tb/hermes")
    print(f"- NAS 파일 목록(SQLite): hermes 아래 {n:,}건")
    return 0


def cmd_librarian(a):
    import nas_librarian as _nl
    res = _nl.hybrid_search(a.query, limit=a.limit)
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
        return 0
    print(f"개인 사서 질의: {a.query} · {res['count']}건")
    for i, it in enumerate(res.get("results") or [], 1):
        print(f"{i}. [{it['source']}] {it['title']} ({it['heading']}) L{it['start_line']}-{it['end_line']} · score={it['score']}")
        print(f"   출처: {it['passage_url']}")
        print(f"   발췌: {it['passage'].replace(chr(10), ' ')[:120]}")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Meilisearch 통합 검색 라우터")
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("find")
    f.add_argument("query")
    f.add_argument("--scope", default="all")
    f.add_argument("--limit", type=int, default=5)
    f.add_argument("--json", action="store_true")
    f.set_defaults(fn=cmd_find)
    lb = sub.add_parser("librarian")
    lb.add_argument("query")
    lb.add_argument("--limit", type=int, default=5)
    lb.add_argument("--json", action="store_true")
    lb.set_defaults(fn=cmd_librarian)
    p = sub.add_parser("path")
    p.add_argument("path")
    p.set_defaults(fn=cmd_path)
    g = sub.add_parser("guard")
    g.add_argument("dir")
    g.add_argument("term", nargs="?", default="")
    g.set_defaults(fn=cmd_guard)
    s = sub.add_parser("stats")
    s.set_defaults(fn=cmd_stats)
    args = ap.parse_args()
    return args.fn(args) or 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
