#!/usr/bin/env python3
"""261217-127 재측정 도구: llm-usage.jsonl 프롬프트 캐시 적중률.

적중률 = sum(cached) / sum(in)  (cached = usage.prompt_tokens_details.cached_tokens)

사용:
  python3 ~/.hermes/scripts/cache_hit_report.py                      # 오늘 날짜별·모델별·에이전트별
  python3 ~/.hermes/scripts/cache_hit_report.py --since 2026-12-17T16:02:40 --until 2026-12-17T18:00:00
  python3 ~/.hermes/scripts/cache_hit_report.py --by day --days 5
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

USAGE = Path("/home/fred9303/.hermes/logs/llm-usage.jsonl")


def load() -> list[dict]:
    rows = []
    with USAGE.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def pct(cached: int, tokens: int) -> float:
    return round(100.0 * cached / tokens, 1) if tokens else 0.0


def table(rows: list[dict], key) -> None:
    agg = defaultdict(lambda: [0, 0, 0])
    for row in rows:
        bucket = agg[key(row)]
        bucket[0] += 1
        bucket[1] += row.get("in") or 0
        bucket[2] += row.get("cached") or 0
    print(f"{'구분':44s} {'호출':>5s} {'in':>9s} {'cached':>9s} {'적중률':>7s}")
    for name, (calls, tokens, cached) in sorted(agg.items(), key=lambda kv: -kv[1][1]):
        print(f"{str(name)[:44]:44s} {calls:5d} {tokens:9d} {cached:9d} {pct(cached, tokens):6.1f}%")
    total = [sum(v[i] for v in agg.values()) for i in range(3)] if agg else [0, 0, 0]
    print(f"{'합계':44s} {total[0]:5d} {total[1]:9d} {total[2]:9d} {pct(total[2], total[1]):6.1f}%")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="ISO 시각 (이 시각 이후)")
    ap.add_argument("--until", help="ISO 시각 (이 시각 이전)")
    ap.add_argument("--days", type=int, default=4, help="--by day 일 때 며칠치")
    ap.add_argument("--by", choices=["model", "agent", "day"], default="model")
    args = ap.parse_args()

    rows = load()
    if args.since:
        rows = [r for r in rows if (r.get("ts") or "") >= args.since]
    if args.until:
        rows = [r for r in rows if (r.get("ts") or "") < args.until]
    if not args.since and not args.until:
        today = datetime.now().strftime("%Y-%m-%d")
        rows = [r for r in rows if (r.get("ts") or "").startswith(today)]
        print(f"# 오늘({today}) 전체")
    else:
        print(f"# 구간 {args.since or '-'} ~ {args.until or '-'} ({len(rows)}건)")
    key = {"model": lambda r: r.get("model", "?"),
           "agent": lambda r: (r.get("agent") or "(blank)")[:40],
           "day": lambda r: (r.get("ts") or "")[:10]}[args.by]
    table(rows, key)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
