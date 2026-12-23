#!/usr/bin/env python3
"""Validate the freshness and result of the scheduled news E2E smoke."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
REPORT = HERMES_HOME / "runtime" / "state" / "news_e2e_latest.json"
DEFAULT_MAX_AGE_SECONDS = 8 * 60 * 60


def max_age_seconds() -> int:
    # 261220-1805B: 환경값 변환을 도움말 뒤로 미루고 잘못된 값은 설정 오류로 알린다
    raw = os.environ.get("NEWS_E2E_MAX_AGE_SECONDS", str(DEFAULT_MAX_AGE_SECONDS))
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"NEWS_E2E_MAX_AGE_SECONDS 값이 숫자가 아니에요: {raw!r}")
    if value <= 0:
        raise ValueError("NEWS_E2E_MAX_AGE_SECONDS 값은 0보다 커야 해요")
    return value


def main(argv=None, report_path=None, now=None) -> int:
    argparse.ArgumentParser(description="뉴스 E2E 보고 신선도 검문 (인자 없음)").parse_args(argv)
    try:
        max_age = max_age_seconds()
    except ValueError as exc:
        print(f"news_e2e_gate: FAIL config: {exc}", file=sys.stderr)
        return 2
    report_file = Path(report_path) if report_path else REPORT
    if not report_file.exists():
        print("news_e2e_gate: FAIL missing report")
        return 1
    try:
        report = json.loads(report_file.read_text(encoding="utf-8"))
        finished = datetime.fromisoformat(report["finished_at"])
        age = ((now or datetime.now(timezone.utc)) - finished).total_seconds()
    except Exception as exc:
        print(f"news_e2e_gate: FAIL invalid report: {exc}")
        return 1

    status = report.get("status") if isinstance(report, dict) else None
    exit_code = report.get("exit_code") if isinstance(report, dict) else None
    # 261220-1805B: 미래 완료시각과 bool 종료코드는 성공으로 통과시키지 않는다
    code_ok = isinstance(exit_code, int) and not isinstance(exit_code, bool) and exit_code == 0
    if status != "PASS" or not code_ok or age < 0 or age > max_age:
        print(
            f"news_e2e_gate: FAIL status={status} exit_code={exit_code} "
            f"age_seconds={int(age)} max_age_seconds={max_age}"
        )
        return 1
    print(f"news_e2e_gate: PASS age_seconds={int(age)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
