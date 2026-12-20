#!/usr/bin/env python3
"""fast_search.py — Fast Meilisearch(:7700) search for tickets & docs."""
import json, sys, urllib.request
def search(q: str, limit: int = 8):
    req = urllib.request.Request(
        "http://127.0.0.1:7700/indexes/hermes/search",
        data=json.dumps({"q": q, "limit": limit}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=2.0) as r:
        return json.loads(r.read()).get("hits", [])
if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "구조"
    try:
        hits = search(q)
        print(f"MEILI_OK hits={len(hits)}")
        for h in hits[:5]: print(" -", h.get("title") or h.get("path") or h.get("id"))
    except Exception as e:
        print("MEILI_ERR:", e)
