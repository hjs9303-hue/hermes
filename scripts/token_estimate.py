#!/usr/bin/env python3
"""에이전트별 토큰 사용량 — 오늘/어제. (2026-12-14 피클4, 지우님 지시)

1순위는 프록시가 남긴 실측(`~/.hermes/logs/llm-usage.jsonl`)이다. 그 파일에 오늘 줄이
없으면 추정으로 넘어간다: 오늘 프록시 호출 수 × 호출당 평균(state.db 실적)을 활동량
비중(이벤트 수 + 완료 티켓×3)으로 나눈 값. 어느 쪽인지는 출력에 `method:` 로 밝힌다.

중요: 실측이든 추정이든 **총량**은 근거가 있고, 에이전트별 배분은 활동량 비중으로
나눈 값이다(프록시 기록에는 누가 보냈는지가 없다). 그래서 --json 에 `allocation` 을 남긴다.

쓰는 법
  python3 ~/.hermes/scripts/token_estimate.py
  python3 ~/.hermes/scripts/token_estimate.py --json
  python3 ~/.hermes/scripts/token_estimate.py --day 2026-12-13
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sqlite3
import sys
from datetime import date, datetime, timedelta

HERMES_HOME = pathlib.Path(os.environ.get("HERMES_HOME") or (pathlib.Path.home() / ".hermes"))
USAGE_LOG = HERMES_HOME / "logs" / "llm-usage.jsonl"
EVENT_LOG = HERMES_HOME / "runtime" / "events" / "event_log.jsonl"
STATE_DB = HERMES_HOME / "state.db"
SHARE = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업")
TEAM_EVENTS = SHARE / "events.jsonl"
QUEUE = SHARE / "공유" / "백로그_큐"
REGISTRY = SHARE / "공유" / "team_registry.json"
DONE_DIR = QUEUE / "완료"

# 클라우드 다섯 — 이 다섯만 센다.
AGENTS = ["keyring_3", "keyring_2", "keyring_5", "pickle_3", "pickle_2"]
FALLBACK_NAMES = {"keyring_3": "키링3", "keyring_2": "키링2", "keyring_4": "키링4", "keyring_5": "키링5",
                  "pickle_3": "피클3", "pickle_2": "피클4"}


def names() -> dict:
    try:
        d = json.loads(REGISTRY.read_text(encoding="utf-8"))
        got = d.get("names_kr") or {}
        if isinstance(got, dict):
            return {a: str(got.get(a) or FALLBACK_NAMES.get(a, a)) for a in AGENTS}
    except Exception:  # noqa: BLE001
        pass
    return dict(FALLBACK_NAMES)


def _count(value, floor=0) -> int:
    return value if type(value) is int and value >= floor else 0


def front_value(head: str, key: str) -> str:
    """티켓 앞머리의 `key: 값` 한 줄에서 값만 꺼낸다(따옴표 제거)."""
    idx = head.find(key)
    if idx == -1:
        return ""
    line = head[idx:].split("\n", 1)[0]
    if ":" not in line:
        return ""
    return line.split(":", 1)[1].strip().strip('"\'')


def usage_by_day() -> dict:
    """llm-usage.jsonl → {date: {"in": n, "out": n, "lines": n}}"""
    out: dict = {}
    if not USAGE_LOG.exists():
        return out
    try:
        with USAGE_LOG.open(encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                    ts = datetime.fromisoformat(str(row.get("ts")))
                except Exception:  # noqa: BLE001
                    continue
                day = ts.date().isoformat()
                item = out.setdefault(day, {"in": 0, "out": 0, "lines": 0})
                item["in"] += _count(row.get("in"))
                item["out"] += _count(row.get("out"))
                item["lines"] += 1
    except Exception:  # noqa: BLE001
        return out
    return out


def avg_tokens_per_call() -> float:
    """state.db 실적: 전체 토큰 ÷ api 호출 수. 못 읽으면 1131(2026-12-14 실측값)."""
    try:
        con = sqlite3.connect(f"file:{STATE_DB}?mode=ro", uri=True, timeout=5)
        try:
            row = con.execute(
                "select sum(api_call_count), sum(input_tokens), sum(output_tokens) from session_model_usage"
            ).fetchone()
        finally:
            con.close()
        calls, tokens_in, tokens_out = _count(row[0]), _count(row[1]), _count(row[2])
        if calls > 0 and (tokens_in + tokens_out) > 0:
            return (tokens_in + tokens_out) / calls
    except Exception:  # noqa: BLE001
        pass
    return 1131.0


def proxy_calls_today(day: str) -> int:
    """프록시가 오늘 받은 호출 수 — 원장(llm.request.admitted) 우선, 없으면 실측 기록 줄 수."""
    n = 0
    try:
        if EVENT_LOG.exists():
            with EVENT_LOG.open(encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if day not in line:
                        continue
                    try:
                        ev = json.loads(line)
                    except Exception:  # noqa: BLE001
                        continue
                    if ev.get("event_type") != "llm.request.admitted":
                        continue
                    try:
                        when = datetime.fromisoformat(str(ev.get("occurred_at")).replace("Z", "+00:00"))
                    except Exception:  # noqa: BLE001
                        continue
                    if when.astimezone().date().isoformat() == day:
                        n += 1
    except Exception:  # noqa: BLE001
        n = 0
    return n


# 261220-904: 완료 티켓 스캔은 프로세스당 한 번만. 날짜별 estimate() 호출이 같은
# 폴더(1,200+ .md, CIFS)를 날마다 다시 읽어 zero_routines r26 이 4.6초를 쓰던 것을 막는다.
_DONE_SCAN_CACHE = None


def _done_scan():
    """(owner, done_day) 목록. 프로세스 안에서 한 번만 만든다."""
    global _DONE_SCAN_CACHE
    if _DONE_SCAN_CACHE is not None:
        return _DONE_SCAN_CACHE
    out = []
    try:
        if DONE_DIR.is_dir():
            for path in DONE_DIR.glob("*.md"):
                try:
                    head = path.read_text(encoding="utf-8", errors="ignore")[:1600]
                except Exception:  # noqa: BLE001
                    continue
                done_day = (front_value(head, "completed_at:") or
                            front_value(head, "verified_at:"))[:10]
                if not done_day:
                    try:
                        done_day = datetime.fromtimestamp(path.stat().st_mtime).date().isoformat()
                    except OSError:
                        continue
                owner = front_value(head, "claimed_by:") or front_value(head, "owner:")
                if owner:
                    out.append((owner, done_day))
    except Exception:  # noqa: BLE001
        pass
    _DONE_SCAN_CACHE = out
    return out


def activity_weights(day: str) -> dict:
    """활동량 비중 = 오늘 이벤트 수 + 완료 티켓×3."""
    per = {a: {"events": 0, "tickets": 0} for a in AGENTS}
    try:
        if TEAM_EVENTS.exists():
            with TEAM_EVENTS.open(encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if day not in line:
                        continue
                    try:
                        ev = json.loads(line)
                    except Exception:  # noqa: BLE001
                        continue
                    source = str(ev.get("source") or "")
                    if source in per:
                        per[source]["events"] += 1
    except Exception:  # noqa: BLE001
        pass
    try:
        for owner, done_day in _done_scan():
            if done_day[:10] != day:
                continue
            if owner in per:
                per[owner]["tickets"] += 1
    except Exception:  # noqa: BLE001
        pass
    return per


def kr_amount(tokens: int) -> str:
    """23만 / 1.3만 처럼 읽기 쉽게."""
    man = tokens / 10000
    if man >= 10:
        return f"{round(man)}만"
    if man >= 0.05:
        return f"{man:.1f}만"
    return "0"


def estimate(day: str | None = None) -> dict:
    today = date.fromisoformat(day) if day else datetime.now().astimezone().date()
    yesterday = today - timedelta(days=1)
    today_s, yday_s = today.isoformat(), yesterday.isoformat()

    usage = usage_by_day()
    today_usage = usage.get(today_s, {"in": 0, "out": 0, "lines": 0})
    avg = avg_tokens_per_call()
    calls = proxy_calls_today(today_s)
    measured_total = today_usage["in"] + today_usage["out"]

    # 실측으로 부를 수 있는 조건: 기록이 오늘 하루를 덮고 있어야 한다.
    # (기록 시작일이 오늘보다 앞서고, 오늘 호출 대비 기록 줄이 80% 이상)
    first_day = min(usage) if usage else ""
    coverage = (today_usage["lines"] / calls) if calls else 1.0
    measured = bool(first_day and first_day < today_s and today_usage["lines"] > 0 and coverage >= 0.8)

    if measured:
        method = "실측"
        total = measured_total
    else:
        method = "추정"
        total = int(round(calls * avg))

    y_usage = usage.get(yday_s, {"in": 0, "out": 0, "lines": 0})
    y_total = y_usage["in"] + y_usage["out"] if y_usage["lines"] else 0
    delta = None
    if y_total > 0:
        delta = round((total - y_total) * 100.0 / y_total)

    weights = activity_weights(today_s)
    raw = {a: weights[a]["events"] + weights[a]["tickets"] * 3 for a in AGENTS}
    wsum = sum(raw.values())
    if wsum <= 0:
        raw = {a: 1 for a in AGENTS}
        wsum = len(AGENTS)
        note = "오늘 활동 기록이 없어 같은 비중으로 나눔"
    else:
        note = ""
    display = names()
    rows = []
    allocated = 0
    for a in AGENTS:
        share = raw[a] / wsum
        tokens = int(round(total * share))
        allocated += tokens
        rows.append({"agent": a, "name": display.get(a, a), "tokens": tokens,
                     "share": round(share, 4), "events": weights[a]["events"],
                     "tickets": weights[a]["tickets"], "weight": raw[a]})
    # 반올림 오차는 가장 큰 쪽에 붙여 합계를 총량과 맞춘다.
    if rows:
        gap = total - allocated
        if gap:
            biggest = max(rows, key=lambda r: r["tokens"])
            biggest["tokens"] += gap
    rows.sort(key=lambda r: -r["tokens"])

    line = f"{method} · " + " · ".join(f"{r['name']} {kr_amount(r['tokens'])}" for r in rows) + " 토큰"
    if delta is not None:
        line += f"(어제 대비 {delta:+d}%)"

    return {
        "schema": "hermes.token-estimate.v1",
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "day": today_s,
        "method": method,
        "allocation": "activity_weight" if not note else "equal",
        "total_tokens": total,
        "measured_subtotal": measured_total,
        "measured_coverage": round(coverage, 3),
        "usage_in": today_usage["in"],
        "usage_out": today_usage["out"],
        "usage_lines": today_usage["lines"],
        "usage_log_first_day": first_day,
        "proxy_calls_today": calls,
        "avg_tokens_per_call": round(avg, 1),
        "yesterday_tokens": y_total,
        "delta_percent": delta,
        "agents": rows,
        "note": note,
        "line": line,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="구조화 출력")
    parser.add_argument("--day", default="", help="기준 날짜(YYYY-MM-DD), 기본은 오늘")
    args = parser.parse_args()
    try:
        result = estimate(args.day or None)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print(result["line"])
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
