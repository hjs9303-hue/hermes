#!/usr/bin/env python3
"""월간 성과 종합 리포트 — 매월 1일 자동 생성, PDF로 발송."""

import json
import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, "/home/fred9303/.hermes/scripts")

PERF_DB = "/home/fred9303/.hermes/data/investment/performance.db"
MONTHLY_FILE = "/home/fred9303/.hermes/data/investment/monthly_report.json"
MONTHLY_LOG = "/home/fred9303/.hermes/data/investment/monthly_reports.log"


def load_db() -> list[dict]:
    if os.path.exists(PERF_DB):
        with open(PERF_DB) as f:
            return json.load(f)
    return []


def compute_monthly(records: list[dict], year: int, month: int) -> dict:
    filtered = [
        r for r in records
        if datetime.fromisoformat(r["date"]).year == year
        and datetime.fromisoformat(r["date"]).month == month
    ]
    total = len(filtered)
    wins = sum(1 for r in filtered if r.get("result") == "win")
    losses = sum(1 for r in filtered if r.get("result") == "loss")
    win_rate = round(wins / total * 100, 1) if total else 0
    total_pnl = sum(r.get("pnl", 0) for r in filtered)
    return {
        "year": year,
        "month": month,
        "total_signals": total,
        "wins": wins,
        "losses": losses,
        "win_rate": win_rate,
        "total_pnl": round(total_pnl, 2),
    }


def log_report(msg: str):
    os.makedirs(os.path.dirname(MONTHLY_LOG), exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(MONTHLY_LOG, "a") as f:
        f.write(f"[{ts}] {msg}\n")


def generate_monthly() -> dict:
    records = load_db()
    now = datetime.now()
    report = compute_monthly(records, now.year, now.month)

    os.makedirs(os.path.dirname(MONTHLY_FILE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="monthly_report.", dir=os.path.dirname(MONTHLY_FILE))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, MONTHLY_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

    log_report(f"월간 리포트 생성: {now.year}-{now.month:02d} | 승률 {report['win_rate']}% | PnL {report['total_pnl']}")
    return report


def main():
    report = generate_monthly()
    print(f"📊 월간 성과 리포트 | {report['year']}-{report['month']:02d}")
    print(f"  시그널: {report['total_signals']}건 | 승률: {report['win_rate']}%")
    print(f"  수익: {report['total_pnl']}원")


if __name__ == "__main__":
    main()
