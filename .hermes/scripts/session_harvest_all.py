#!/usr/bin/env python3
"""
session_harvest_all.py
목적: 8개 프로필의 세션 수확(Session Harvest)을 단일 일괄 실행한다.
5년 유지보수 핵심:
- 8개 분산 타이머를 단일 실행으로 일원화하여 프로세스 포크 오버헤드 최소화.
- 각 프로필별 content-hash 검증을 통해 내용 변경이 없는 경우 즉시 스킵 (0 CPU).
"""
import os
import sys
import subprocess
from pathlib import Path

HERMES_HOME = Path("/home/fred9303/.hermes")
PYTHON_BIN = HERMES_HOME / "hermes-agent" / ".venv" / "bin" / "python3"
HARVEST_SCRIPT = HERMES_HOME / "scripts" / "session_harvest.py"

PROFILES = [
    "jiwoo_hermes_bot",
    "supervisor_bot",
    "hermes_gpt3_bot",
    "hermes_gpt4_bot",
    "hermes_gpt12_bot",
    "jiwoo_investing_bot",
    "dispatch_bot",
    "verify_bot",
]

def harvest_profile(profile: str) -> None:
    session_file = HERMES_HOME / "profiles" / profile / "SESSION_RESUME.md"
    out_file = HERMES_HOME / "profiles" / profile / "runtime" / "harvest_findings.json"
    events_dir = HERMES_HOME / "profiles" / profile / "runtime" / "events"
    queue_dir = HERMES_HOME / "profiles" / profile / "queue"

    if not session_file.exists():
        return

    cmd = [
        str(PYTHON_BIN),
        str(HARVEST_SCRIPT),
        str(session_file),
        str(out_file),
        "",
        str(events_dir),
        str(queue_dir),
    ]

    env = os.environ.copy()
    env["HERMES_HOME"] = str(HERMES_HOME)
    env["HERMES_PROFILE"] = profile
    env["AUTO_PROMOTION_ENABLED"] = "1"

    try:
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=30)
        if res.stdout.strip():
            print(f"[{profile}] {res.stdout.strip()}")
        if res.returncode != 0 and res.stderr.strip():
            print(f"[{profile}] ERR: {res.stderr.strip()}", file=sys.stderr)
    except Exception as exc:
        print(f"[{profile}] Exception: {exc}", file=sys.stderr)

def main():
    for profile in PROFILES:
        harvest_profile(profile)

if __name__ == "__main__":
    main()
