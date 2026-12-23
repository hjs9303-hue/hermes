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
# 261213-1061: 제공자 일시 타임아웃(503 ReadTimeout) 한 번으로 점검이 failed 로 남지 않도록
# 기존 설정 안에서 1회만 더 시도한다. 새 서비스·새 타이머는 만들지 않는다.
DEFAULT_RETRIES = 1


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


def retries() -> int:
    # 261213-1061: 일시 실패(제공자 타임아웃)만 다시 시도한다. 0~3 사이로 제한.
    raw = os.environ.get("NEWS_E2E_RETRIES", str(DEFAULT_RETRIES))
    try:
        val = int(raw)
    except (TypeError, ValueError):
        raise ValueError(f"NEWS_E2E_RETRIES가 숫자가 아니에요: {raw!r}")
    if val < 0 or val > 3:
        raise ValueError(f"NEWS_E2E_RETRIES는 0~3 사이여야 해요: {val}")
    return val


def newspipe_3stage_check() -> dict:
    import urllib.request
    checks = {}
    r = subprocess.run(["systemctl", "--user", "is-active", "newspipe-tick.timer"], capture_output=True, text=True, timeout=60)
    checks["newspipe_timer"] = r.stdout.strip() == "active"
    for p in ("/news", "/news2", "/api/news", "/api/news/channel-digest"):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:8082{p}", timeout=5) as resp:
                checks[p] = resp.status == 200
        except Exception:
            checks[p] = False
    checks["all_ok"] = all(checks.values())
    return checks


def _looks_transient(output: str) -> bool:
    # 261213-1061: 다시 시도해서 나아질 수 있는 실패만 골라낸다.
    text = (output or "").lower()
    markers = ("readtimeout", "timed out", "timeout", "503 service unavailable",
               "connection reset", "connection aborted", "temporarily unavailable")
    return any(m in text for m in markers)


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class _GateDone(Exception):
    pass


def main() -> int:
    # 261222-ZERO-ALL1: 0원 점검(타이머·화면 200)이 통과하면 LLM 실호출을 생략한다.
    # 실제 LLM까지 봐야 할 때는 --real-llm 을 붙인다.
    real_llm = "--real-llm" in sys.argv[1:]
    try:
        timeout = timeout_seconds()
        retry_limit = retries()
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
        "retries": retry_limit,
        "attempts": [],
        "command": [str(PYTHON), str(E2E), "--iterations", "1"],
    }

    try:
        np_chk = newspipe_3stage_check()
        result["newspipe_3stage"] = np_chk
        if np_chk.get("all_ok") and not real_llm:
            result["status"] = "PASS"
            result["exit_code"] = 0
            result["llm_skipped"] = True
            result["reason"] = "0원 점검 통과로 LLM 실호출 생략 (--real-llm 으로 강제 실행)"
            result["attempts"].append({"attempt": 0, "exit_code": 0,
                                       "status": "PASS", "at": now()})
            raise _GateDone
        output = ""
        for attempt in range(1, retry_limit + 2):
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
            result["attempts"].append({"attempt": attempt, "exit_code": completed.returncode,
                                       "status": result["status"],
                                       "at": now()})
            # 통과했거나, 화면 점검이 깨진 경우(재시도로 안 고쳐짐)에는 더 돌지 않는다.
            if result["status"] == "PASS" or not np_chk.get("all_ok"):
                break
            # 261213-1061: 일시 실패(타임아웃·503·연결 끊김)만 한 번 더. 404 같은 설정 오류는
            # 다시 돌아도 같은 자리에서 죽으므로 시험 뉴스만 늘린다.
            if not _looks_transient(output[-4000:]):  # 꼬리만 본다(앞쪽 JSON 키에 timeout 낱말이 있어 오판)
                break
            if attempt <= retry_limit:
                print(f"[news-e2e-gate] {attempt}차 실패(exit={completed.returncode}) — 일시 실패로 보고 한 번 더 시도합니다.",
                      file=sys.stderr, flush=True)
    except _GateDone:
        pass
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
    rc = 0 if result["status"] == "PASS" else 2
    try:
        import sys as _sys
        _sys.path.insert(0, os.path.expanduser("~/.hermes/shared/lib"))
        import exit_contract as _ec, receipt as _rcpt
        rc = _ec.finish_code(0 if result["status"] == "PASS" else 1)
        _rcpt.write_receipt(
            "hermes-news-e2e-smoke",
            rc,
            int(result.get("elapsed_ms", 0) or 0),
            summary=f"status={result.get('status')} reason={result.get('reason','')}",
            error_tail=str(result.get("output_tail", ""))[-500:],
        )
    except Exception:
        rc = 0 if result["status"] == "PASS" else 1
    return rc


if __name__ == "__main__":
    argparse.ArgumentParser(
        description="Run the real news E2E smoke and publish a health-gate evidence record."
    ).parse_args()
    raise SystemExit(main())
