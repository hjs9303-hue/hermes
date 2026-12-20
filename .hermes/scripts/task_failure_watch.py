#!/usr/bin/env python3
"""task_failure_watch.py - 작업(task)별 반복 실패 실시간 감시.

왜 만들었나 (2026-12-13):
  investment_text 가 24시간 374번 호출에 성공 0번인데 아무도 몰랐다.
  model_outcomes.jsonl 에 실패가 다 적히는데, 그걸 읽어서 판단하는 주체가 없었다.

하는 일:
  1) 최근 WINDOW_MIN(기본 15분) 실패/성공을 task 별로 센다.
  2) 아래 중 하나면 알린다:
     - 실패 >= MIN_FAIL(기본 5) 이고 성공률 < 30%   → '완전 실패'
     - 실패 >= MIN_FAIL 이고 실패율 >= 50%          → '반복 실패'
     - 최근 60분 동안 성공 0, 실패 >= 10            → '전멸'
  3) 같은 task 는 COOLDOWN_MIN(기본 60분) 안에 다시 알리지 않는다.
  4) 결과를 runtime/reports/task_failure_watch_latest.json 에 남긴다.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
OUTCOMES = HOME / "runtime" / "reports" / "llm_reliability" / "model_outcomes.jsonl"
STATE = HOME / "runtime" / "state" / "task_failure_watch_state.json"
REPORT = HOME / "runtime" / "reports" / "task_failure_watch_latest.json"
ALERT = HOME / "scripts" / "send_telegram_alert.py"

WINDOW_MIN = 15
MIN_FAIL = 5
COOLDOWN_MIN = 60
HOUR_MIN_FAIL = 10


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(s: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def alert(msg: str) -> None:
    try:
        subprocess.run(["/usr/bin/python3", str(ALERT), msg], capture_output=True, timeout=40)
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    now = time.time()
    cut = now - WINDOW_MIN * 60
    hour_cut = now - 3600
    win_ok = defaultdict(int)
    win_bad = defaultdict(int)
    hour_ok = defaultdict(int)
    hour_bad = defaultdict(int)
    reasons = defaultdict(set)
    try:
        with open(OUTCOMES, errors="replace") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                ts = float(e.get("timestamp") or 0)
                if ts < hour_cut:
                    continue
                task = e.get("task") or "general"
                ok = e.get("outcome") == "success"
                if ok:
                    hour_ok[task] += 1
                else:
                    hour_bad[task] += 1
                    if e.get("reason"):
                        reasons[task].add(str(e.get("reason"))[:24])
                if ts >= cut:
                    if ok:
                        win_ok[task] += 1
                    else:
                        win_bad[task] += 1
    except FileNotFoundError:
        print("no outcomes file")
        return 0

    state = load_state()
    alerts = []
    summary = {}
    for task in sorted(set(win_ok) | set(win_bad) | set(hour_ok) | set(hour_bad)):
        o, b = win_ok[task], win_bad[task]
        ho, hb = hour_ok[task], hour_bad[task]
        total = o + b
        rate = (b / total) if total else 0.0
        verdict = None
        if ho == 0 and hb >= HOUR_MIN_FAIL:
            verdict = "전멸(1시간 성공 0)"
        elif b >= MIN_FAIL and o == 0:
            verdict = "완전 실패"
        elif b >= MIN_FAIL and rate >= 0.5:
            verdict = "반복 실패"
        summary[task] = {"win_ok": o, "win_fail": b, "hour_ok": ho, "hour_fail": hb,
                         "fail_rate": round(rate, 2), "verdict": verdict}
        if not verdict:
            continue
        last = float(state.get(task, 0) or 0)
        if now - last < COOLDOWN_MIN * 60:
            continue
        state[task] = now
        why = ", ".join(sorted(reasons[task])[:2]) or "원인 미기록"
        alerts.append(f"· {task}: {verdict} — 최근 {WINDOW_MIN}분 실패 {b}건/성공 {o}건, "
                      f"1시간 실패 {hb}건 (원인: {why})")

    if alerts:
        alert("[헤르메스 작업 실패 감시]\n" + "\n".join(alerts) + "\n\n같은 작업은 1시간에 한 번만 알립니다.")

    save_state(state)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({"checked_at": now, "window_min": WINDOW_MIN,
                                  "tasks": summary}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    for t, v in sorted(summary.items(), key=lambda x: -x[1]["hour_fail"]):
        if v["hour_fail"] or v["hour_ok"]:
            print(f"{t:20s} win {v['win_ok']}/{v['win_fail']}  hour {v['hour_ok']}/{v['hour_fail']}  {v['verdict'] or ''}")
    return 0


if __name__ == "__main__":
    # 261220-368: 도움말/오타 인자에도 실패 집계·알림이 돌지 않게 (호출처는 무인자)
    _args = sys.argv[1:]
    _usage = "사용법: task_failure_watch.py  (무인자만 작업 실패 감시 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    sys.exit(main())
