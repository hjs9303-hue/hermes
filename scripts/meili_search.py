#!/usr/bin/env python3
"""Meilisearch(:7700) 초고속 검색 헬퍼 (261216-224).

사용 예:
  python3 ~/.hermes/scripts/meili_search.py "교번앱"
  python3 ~/.hermes/scripts/meili_search.py "무한매수" --index all --limit 5
  python3 ~/.hermes/scripts/meili_search.py "안정화" --index investigation
"""
import argparse
import json
import sys
import urllib.request

MEILI_URL = "http://127.0.0.1:7700"
ALL_INDEXES = ("tickets", "nas_docs", "investigation", "invest_library", "app_content")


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
    args = ap.parse_args()
    q = " ".join(args.query).strip() or "티켓"
    res = search(q, limit=args.limit, index=args.index)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
