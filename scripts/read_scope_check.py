#!/usr/bin/env python3
"""읽기 범위 검사 — 입력이 큰 호출(문서를 통째로 읽은 흔적)의 비중을 잰다.

LLM 호출 없음(토큰 0). llm-usage.jsonl 만 읽는다.
결과: ~/.hermes/state/read_scope.json + 표준출력 한 줄.
"""
import json
import os
import sys
import datetime

LOG = os.path.expanduser("~/.hermes/logs/llm-usage.jsonl")
OUT = os.path.expanduser("~/.hermes/state/read_scope.json")
HOURS = 24
BIG = 2000          # 입력이 이 값을 넘으면 '통째 읽기' 후보
LIMIT_PCT = 12.0    # 이 비율을 넘으면 기준 위반으로 본다

KST = datetime.timezone(datetime.timedelta(hours=9))
now = datetime.datetime.now(KST)
cut = now - datetime.timedelta(hours=HOURS)

calls = big = big_in = total_in = cached = 0
by_hour = {}
top_big = []

if os.path.exists(LOG):
    with open(LOG, encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            try:
                t = datetime.datetime.fromisoformat(str(d.get("ts", "")))
            except Exception:
                continue
            if t.tzinfo is None:
                t = t.replace(tzinfo=KST)
            if t < cut:
                continue
            i = int(d.get("in") or 0)
            c = int(d.get("cached") or 0)
            calls += 1
            total_in += i
            cached += c
            h = t.strftime("%m-%d %H")
            slot = by_hour.setdefault(h, [0, 0])
            slot[0] += 1
            if i > BIG:
                big += 1
                big_in += i
                slot[1] += 1
                top_big.append((i, t.isoformat(timespec="seconds"), d.get("provider") or ""))

top_big.sort(reverse=True)
res = {
    "checked_at": now.isoformat(timespec="seconds"),
    "hours": HOURS,
    "big_threshold": BIG,
    "calls": calls,
    "in_total": total_in,
    "cached": cached,
    "cached_pct": round(100 * cached / total_in, 1) if total_in else 0.0,
    "big_calls": big,
    "big_pct": round(100 * big / calls, 1) if calls else 0.0,
    "big_in": big_in,
    "big_in_pct": round(100 * big_in / total_in, 1) if total_in else 0.0,
    "limit_pct": LIMIT_PCT,
    "over_limit": bool(calls and 100 * big / calls > LIMIT_PCT),
    "by_hour": by_hour,
    "biggest": [{"in": a, "ts": b, "provider": c} for a, b, c in top_big[:5]],
}

try:
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
except Exception as e:  # 쓰기 실패해도 점검 자체는 조용히 끝낸다
    print(f"읽기범위 점검: 상태 파일 쓰기 실패 {e}", file=sys.stderr)

print(
    f"읽기범위: 최근 {HOURS}시간 호출 {calls}회, 입력 {BIG:,}토큰 초과 {big}회({res['big_pct']}%), "
    f"그 호출이 입력의 {res['big_in_pct']}%, 캐시 {res['cached_pct']}%"
)
sys.exit(0)
