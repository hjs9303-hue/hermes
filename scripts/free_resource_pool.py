#!/usr/bin/env python3
"""free_resource_pool.py — 무료 공개 API·무료 인프라 티어 0원 조회 (261227 GITBAP W1).

색인 정본: ~/.hermes/shared/data/free_resource_pool.json
  출처: public-apis/public-apis · ripienaar/free-for-dev (README 발췌)
쓰임: 수집 폴백(경제지표·환율·시세·뉴스·검색)이나 무료 CI/호스팅 후보를 찾을 때
      새 수집기를 만들기 전에 ★0토큰 로컬 색인★에서 먼저 후보를 고른다. 외부 호출 0.

사용)
  python3 ~/.hermes/scripts/free_resource_pool.py --stats
  python3 ~/.hermes/scripts/free_resource_pool.py --need econ --limit 10
  python3 ~/.hermes/scripts/free_resource_pool.py --search "exchange rate"
  python3 ~/.hermes/scripts/free_resource_pool.py --need ci --no-auth --json
롤백: FREE_RESOURCE_POOL_V1=0 (즉시 OFF) · 파일 제거
"""
import argparse
import json
import os
import pathlib
import sys

POOL = pathlib.Path(os.path.expanduser("~/.hermes/shared/data/free_resource_pool.json"))
KEYLESS = {"no", "none", "-", ""}


def load():
    return json.loads(POOL.read_text(encoding="utf-8"))


def is_keyless(e):
    return str(e.get("auth", "")).strip().lower() in KEYLESS


def emit(args, rows, total, d):
    if args.json:
        print(json.dumps({"total": total, "returned": len(rows), "rows": rows}, ensure_ascii=False))
        return
    head = f"[무료자원풀] {d['count']}건 색인 · 조건 {total}건 · 표시 {len(rows)}건"
    print(head)
    for i, e in enumerate(rows, 1):
        auth = "키불필요" if is_keyless(e) else f"인증:{e.get('auth')}"
        print(f"{i}. [{e['src']}·{e['cat']}] {e['name']} ({auth})")
        print(f"   {e['desc']}")
        print(f"   {e['url']}")


def main():
    ap = argparse.ArgumentParser(description="무료 공개 API·무료 인프라 티어 0원 조회")
    ap.add_argument("--stats", action="store_true", help="색인 통계")
    ap.add_argument("--need", default="", help="econ,fx,market,news,search,ci,host,ai,data,weather,sec (쉼표 구분)")
    ap.add_argument("--search", default="", help="이름·설명·카테고리 부분문자열")
    ap.add_argument("--source", default="", help="public-apis | free-for-dev")
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--no-auth", action="store_true", help="키 없이 쓰는 API만")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if os.environ.get("FREE_RESOURCE_POOL_V1", "1") == "0":
        print("free_resource_pool OFF (FREE_RESOURCE_POOL_V1=0)")
        return 0
    if not POOL.is_file():
        print(f"색인 없음: {POOL}", file=sys.stderr)
        return 1
    d = load()
    entries = d.get("entries", [])

    if args.stats:
        out = {"built_at": d.get("built_at"), "count": d.get("count"), "by_need": d.get("by_need"),
               "sources": [s.get("repo") for s in d.get("sources", [])],
               "size_kb": round(POOL.stat().st_size / 1024, 1), "needs": d.get("needs")}
        print(json.dumps(out, ensure_ascii=False) if args.json else
              f"[무료자원풀] {out['count']}건 · {out['size_kb']}KB · {out['built_at']}\n"
              f"  출처: {' + '.join(out['sources'])}\n"
              f"  니즈별: " + " · ".join(f"{k}={v}" for k, v in (d.get('by_need') or {}).items()))
        return 0

    rows = entries
    if args.need:
        wants = [x.strip().lower() for x in args.need.split(",") if x.strip()]
        unknown = [w for w in wants if w not in (d.get("needs") or [])]
        if unknown:
            print(f"알 수 없는 need: {unknown} (가능: {', '.join(d.get('needs') or [])})", file=sys.stderr)
            return 2
        rows = [e for e in rows if any(w in e.get("needs", []) for w in wants)]
    if args.search:
        q = args.search.lower()
        rows = [e for e in rows if q in (e.get("name", "") + " " + e.get("desc", "") + " " + e.get("cat", "")).lower()]
    if args.source:
        rows = [e for e in rows if e.get("src") == args.source]
    if args.no_auth:
        rows = [e for e in rows if is_keyless(e)]
    rows = sorted(rows, key=lambda e: (0 if is_keyless(e) else 1, e.get("src", ""), e.get("name", "").lower()))
    total = len(rows)
    rows = rows[:max(0, args.limit)]
    emit(args, rows, total, d)
    return 0


if __name__ == "__main__":
    sys.exit(main())
