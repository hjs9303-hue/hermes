#!/usr/bin/env python3
"""Run the real news E2E smoke and publish a health-gate evidence record."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
PYTHON = HERMES_HOME / "hermes-agent" / ".venv" / "bin" / "python3"
E2E = HERMES_HOME / "scripts" / "meta_loop_e2e_verify.py"
REPORT = HERMES_HOME / "runtime" / "state" / "news_e2e_latest.json"
TIMEOUT_SECONDS = 300


def timeout_seconds() -> int:
    # 261220-1758B: 환경값 변환을 도움말 뒤로 미루고 잘못된 값은 설정 오류로 알린다
    raw = os.environ.get("NEWS_E2E_TIMEOUT_SECONDS", "300")
    try:
        val = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"NEWS_E2E_TIMEOUT_SECONDS가 숫자가 아니에요: {raw!r}")
    if val <= 0:
        raise ValueError(f"NEWS_E2E_TIMEOUT_SECONDS는 양수여야 해요: {val}")
    return val


def newspipe_3stage_check() -> dict:
    import urllib.request
    checks = {}
    r = subprocess.run(["systemctl", "--user", "is-active", "newspipe-tick.timer"], capture_output=True, text=True)
    checks["newspipe_timer"] = r.stdout.strip() == "active"
    for p in ("/news", "/news2", "/api/news", "/api/news/channel-digest"):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:8082{p}", timeout=5) as resp:
                checks[p] = resp.status == 200
        except Exception:
            checks[p] = False
    checks["all_ok"] = all(checks.values())
    return checks


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def main() -> int:
    try:
        timeout = timeout_seconds()
    except ValueError as exc:
        print(json.dumps({"status": "FAIL", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    started_at = now()
    result: dict = {
        "status": "FAIL",
        "started_at": started_at,
        "finished_at": None,
        "exit_code": None,
        "timeout_seconds": timeout,
        "command": [str(PYTHON), str(E2E), "--iterations", "1"],
    }

    try:
        completed = subprocess.run(
            result["command"],
            cwd=str(HERMES_HOME),
            env=os.environ.copy(),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        result["exit_code"] = completed.returncode
        np_chk = newspipe_3stage_check()
        result["newspipe_3stage"] = np_chk
        result["status"] = "PASS" if (completed.returncode == 0 and np_chk.get("all_ok")) else "FAIL"
        output = (completed.stdout + "\n" + completed.stderr).strip()
        result["output_tail"] = output[-12000:]
    except subprocess.TimeoutExpired as exc:
        result["status"] = "FAIL"
        result["reason"] = f"timeout after {timeout}s"
        result["output_tail"] = ((exc.stdout or "") + "\n" + (exc.stderr or ""))[-12000:]
    except Exception as exc:
        result["status"] = "FAIL"
        result["reason"] = f"{type(exc).__name__}: {exc}"
    finally:
        result["finished_at"] = now()

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="news_e2e_latest.", suffix=".tmp", dir=REPORT.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_name, REPORT)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    argparse.ArgumentParser(
        description="Run the real news E2E smoke and publish a health-gate evidence record."
    ).parse_args()
    raise SystemExit(main())
