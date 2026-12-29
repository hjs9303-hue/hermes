#!/usr/bin/env python3
"""Meilisearch(:7700) 초고속 검색 헬퍼 (261216-224).

사용 예:
  python3 ~/.hermes/scripts/meili_search.py "교번앱"
  python3 ~/.hermes/scripts/meili_search.py "무한매수" --index all --limit 5
  python3 ~/.hermes/scripts/meili_search.py "안정화" --index investigation
  python3 ~/.hermes/scripts/meili_search.py "부산교통공사 채용" --web   # SearXNG 0토큰 웹검색 (261228-SEARXNG-WIRE)

261228-SEARXNG-WIRE: 로컬 Meili 인덱스에 없는 바깥 세상은 searxng(:18142) 0토큰 검색으로 본다.
  웹검색만 끄기(1초 롤백): MEILI_WEB_SEARCH_V1=0 · 실패/타임아웃이면 빈 hits 폴백.

261229-DAY3A-BIG3: 이미 색인된 10개 인덱스 전부를 기본 검색 대상으로 연다(5 → 10, 나머지 5개 약 5,900문서).
  롤백(1초): MEILI_ALL_INDEXES_V2=0 → 예전 5개 인덱스만.
"""
import argparse
import json
import os
import pathlib
import sys
import urllib.request

MEILI_URL = "http://127.0.0.1:7700"
ALL_INDEXES_CORE = ("tickets", "nas_docs", "investigation", "invest_library", "app_content")
# 261229-DAY3A-BIG3: 이미 색인돼 있던 나머지 5개 인덱스(5,900여 문서) — 새 색인 0.
ALL_INDEXES_EXTRA = ("study_wife_core", "auto_digest", "music_catalog", "archive", "media")
if os.environ.get("MEILI_ALL_INDEXES_V2", "1").strip().lower() in {"0", "false", "off", "no"}:
    ALL_INDEXES = ALL_INDEXES_CORE
else:
    ALL_INDEXES = ALL_INDEXES_CORE + ALL_INDEXES_EXTRA
SEARX_CLI = pathlib.Path(os.environ.get("HERMES_HOME", str(pathlib.Path.home() / ".hermes"))) / "services" / "searxng" / "search.py"
_SEARX_MOD = None


def _searx_client():
    """SearXNG 로컬 검색 헬퍼(~/.hermes/services/searxng/search.py) 지연 로드."""
    global _SEARX_MOD
    if _SEARX_MOD is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("meili_searx_client", SEARX_CLI)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _SEARX_MOD = mod
    return _SEARX_MOD


def web_search(query: str, limit: int = 5) -> dict:
    """SearXNG(:18142) 0토큰 웹검색 → {"hits":[...], "source":"searxng", "ok":bool} (실패 시 빈 hits)."""
    q = (query or "").strip()
    if not q or os.getenv("MEILI_WEB_SEARCH_V1", "1").strip().lower() in {"0", "false", "off", "no"}:
        return {"hits": [], "query": q, "source": "searxng", "ok": False, "reason": "disabled_or_empty"}
    if not SEARX_CLI.exists():
        return {"hits": [], "query": q, "source": "searxng", "ok": False, "reason": "searx_helper_missing"}
    try:
        mod = _searx_client()
        rows = mod.search_safe(q, limit=max(1, int(limit)))
    except Exception as exc:  # noqa: BLE001
        return {"hits": [], "query": q, "source": "searxng", "ok": False, "error": str(exc)[:120]}
    hits = [{"title": str(r.get("title") or ""), "url": str(r.get("url") or ""),
             "snippet": str(r.get("content") or "")[:200], "engine": str(r.get("engine") or ""),
             "source": "searxng"} for r in (rows or []) if isinstance(r, dict) and r.get("url")]
    return {"hits": hits[:max(1, int(limit))], "query": q, "source": "searxng", "ok": bool(hits)}


def _headers() -> dict:
    hdr = {"Content-Type": "application/json"}
    try:
        from hermes_secrets import read as _hs_read
        tok = _hs_read("shared_a7a71514")
        if tok:
            hdr["Authorization"] = "Bearer " + tok
    except Exception:
        pass
    return hdr


def _kiwi_tokens(q: str) -> str:
    """Kiwi 형태소 분석으로 검색어를 어절 단위 키워드로 넓힌다.
    261225-P1-TOOLS-ENGINE-WIRE: 호출마다 Kiwi() 새로 만들지 않고 zr_modules.tools_engine 싱글턴(lazy)을 쓴다.
    """
    try:
        import pathlib
        _s = str(pathlib.Path(__file__).resolve().parent)
        if _s not in sys.path:
            sys.path.insert(0, _s)
        from zr_modules import tools_engine
        return tools_engine.kiwi_expand_query(q) or q
    except Exception:
        return q


def search(query: str, limit: int = 10, index: str = "tickets") -> dict:
    hdr = _headers()
    if index == "all":
        merged = {}
        for idx in ALL_INDEXES:
            try:
                merged[idx] = search(query, limit=limit, index=idx)
            except Exception as exc:
                merged[idx] = {"error": str(exc), "hits": []}
        return merged

    data = json.dumps({"q": query, "limit": limit}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        f"{MEILI_URL}/indexes/{index}/search",
        data=data,
        headers=hdr,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as r:
        res = json.loads(r.read().decode("utf-8"))
    if not res.get("hits"):
        expanded = _kiwi_tokens(query)
        if expanded != query:
            data2 = json.dumps({"q": expanded, "limit": limit}, ensure_ascii=False).encode("utf-8")
            req2 = urllib.request.Request(
                f"{MEILI_URL}/indexes/{index}/search", data=data2, headers=hdr, method="POST"
            )
            with urllib.request.urlopen(req2, timeout=5) as r2:
                res2 = json.loads(r2.read().decode("utf-8"))
            res2["kiwi_expanded"] = expanded
            return res2
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description="Meilisearch(:7700) 즉시 검색")
    ap.add_argument("query", nargs="*", help="검색어")
    ap.add_argument("--index", default="tickets", choices=(*ALL_INDEXES, "all"))
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--web", action="store_true", help="로컬 Meili 대신 SearXNG 0토큰 웹검색(MEILI_WEB_SEARCH_V1=0 롤백)")
    args = ap.parse_args()
    q = " ".join(args.query).strip() or "티켓"
    res = web_search(q, limit=args.limit) if args.web else search(q, limit=args.limit, index=args.index)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
