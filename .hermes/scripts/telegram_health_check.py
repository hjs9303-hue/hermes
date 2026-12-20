#!/usr/bin/env python3
"""Telegram health check for Hermes.

# 5435 인증 경로: 반드시 TCP localhost 사용
# -h localhost 없이 unix socket 호출 시 peer auth 실패

Result only: PASS / FAIL / UNVERIFIED.
No auto-restart, no token change, no config mutation.
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from scripts.telegram_probe import recent_evidence

try:
    from scripts.gateway_topology import (
        ALL_BOT_PROFILES,
        ALL_BOT_UNITS,
        DIRECT_BOT_PROFILES,
        MULTIPLEX_PROFILES,
    )
except ModuleNotFoundError:
    from gateway_topology import (
        ALL_BOT_PROFILES,
        ALL_BOT_UNITS,
        DIRECT_BOT_PROFILES,
        MULTIPLEX_PROFILES,
    )

TELEGRAM_HOST = "149.154.166.110"
TELEGRAM_PORT = 443
HERMES_HOME = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
UNITS = ALL_BOT_UNITS
from hermes_secrets import path as _hs_path  # 2026-12-13 피클4: 비밀 단일 입구
SECRET_DIR = _hs_path("jiwoo_hermes_bot").parent
STATE_FILE = HERMES_HOME / "profiles/supervisor_bot/telegram_health_status.json"
DISPATCH_TOKEN_FILE = SECRET_DIR / "dispatch_hermes_bot.secret"
ALARM_CHAT_ID = os.getenv("ALARM_CHAT_ID", "5579592681")
BOT_PROFILES = list(ALL_BOT_PROFILES)
TOKEN_FILE_OVERRIDES = {
    "dispatch_bot": DISPATCH_TOKEN_FILE,
}


def run(cmd: list[str]) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except Exception as e:
        return 1, "", str(e)


def check_socket() -> tuple[str, str]:
    code, out, err = run(["ss", "-tnp"])
    if code != 0:
        return "UNVERIFIED", f"ss failed: {err}"
    hits = [
        line for line in out.splitlines()
        if "ESTAB" in line and TELEGRAM_HOST in line and "hermes" in line
    ]
    if hits:
        return "PASS", f"ESTAB sockets={len(hits)}"
    return "FAIL", "No Telegram ESTAB socket found"


def check_unit() -> tuple[str, str]:
    states = {}
    for unit in UNITS:
        code, out, err = run(["systemctl", "--user", "is-active", unit])
        states[unit] = out or err or f"exit={code}"
    missing = [unit for unit, state in states.items() if "not found" in state.lower()]
    if missing:
        return "UNVERIFIED", f"missing canonical bot units: {missing}"
    inactive = [unit for unit, state in states.items() if state != "active"]
    if inactive:
        return "FAIL", f"inactive named gateway units: {inactive}"
    return "PASS", f"canonical bot units active={len(UNITS)}"


def _env_token(profile: str) -> str | None:
    env_file = HERMES_HOME / "profiles" / profile / ".env"
    if not env_file.exists():
        return None
    for raw_line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() == "TELEGRAM_BOT_TOKEN":
            return value.strip().strip('"').strip("'") or None
    return None


def _bot_token(profile: str) -> str | None:
    if profile in DIRECT_BOT_PROFILES:
        return _env_token(profile)
    token_file = TOKEN_FILE_OVERRIDES.get(profile, SECRET_DIR / f"{profile}.secret")
    if not token_file.exists():
        return None
    return token_file.read_text().strip()


def check_gateway_processes() -> tuple[str, str]:
    code, out, err = run(["pgrep", "-af", "gateway run"])
    if code != 0:
        return "FAIL", f"gateway process not found: {err or out}"
    expected = set(MULTIPLEX_PROFILES)
    found = set()
    for line in out.splitlines():
        if "--profile" in line and "gateway run" in line:
            for profile in expected:
                if f"--profile {profile}" in line and "gateway run" in line:
                    found.add(profile)
    missing = expected - found
    if missing:
        return "FAIL", f"missing gateway profiles: {sorted(missing)}"
    return "PASS", f"gateway profiles={len(expected)}"


def check_bot_apis() -> tuple[tuple[str, str], dict[str, str]]:
    summary: dict[str, str] = {}
    worst: tuple[str, str] = ("PASS", "all getMe OK")
    order = ["PASS", "UNVERIFIED", "FAIL"]

    def update_worst(status: str, detail: str) -> None:
        nonlocal worst
        if order.index(status) > order.index(worst[0]):
            worst = (status, detail)

    for profile in BOT_PROFILES:
        token = _bot_token(profile)
        if not token:
            detail = f"missing token for profile: {profile}"
            summary[profile] = detail
            update_worst("UNVERIFIED", detail)
            continue
        url = f"https://api.telegram.org/bot{token}/getMe"
        code, out, err = run(["curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}", url])
        if code == 0 and out == "200":
            summary[profile] = "getMe 200"
        else:
            detail = f"getMe {code}: {err or out}"
            summary[profile] = detail
            update_worst("FAIL", detail)
    return worst, summary


def check_message_evidence() -> tuple[str, str]:
    """Require recent real gateway inbound and response evidence.

    This is deliberately a local log check; it never sends a test message
    and never relies on an LLM or Telegram getMe fallback.
    """
    payload = recent_evidence()
    if payload.get("status") == "PASS":
        return "PASS", "recent inbound + response evidence"
    return "FAIL", str(payload.get("detail") or "missing recent message evidence")


def send_dispatch_alert(results: dict) -> None:
    try:
        token = DISPATCH_TOKEN_FILE.read_text().strip()
        if not token:
            return
        failed = [k for k, v in results["checks"].items() if v["status"] == "FAIL"]
        if not failed:
            return
        lines = [
            "🚨 텔레그램 건강체크 실패",
            f"시간: {results['ts']}",
            "",
        ]
        for key in failed:
            item = results["checks"][key]
            detail = item.get("detail") or item.get("summary") or ""
            lines.append(f"- {key}: {detail}")
        if "bot_apis" in results["checks"] and results["checks"]["bot_apis"].get("summary"):
            lines.append("")
            lines.append("봇별 결과:")
            for profile, detail in results["checks"]["bot_apis"]["summary"].items():
                marker = "❌" if detail.endswith("200") is False else "✅"
                lines.append(f"- {marker} {profile}: {detail}")
        lines += [
            "",
            "즉시 확인 필요.",
        ]
        payload = json.dumps({
            "chat_id": ALARM_CHAT_ID,
            "text": "\n".join(lines),
        }, ensure_ascii=False)
        subprocess.run(
            ["curl", "-sS", "-X", "POST",
             f"https://api.telegram.org/bot{token}/sendMessage",
             "-H", "Content-Type: application/json",
             "-d", payload],
            timeout=20,
        )
    except Exception:
        pass


def main() -> int:
    results = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "checks": {},
    }
    overall = "PASS"

    unit_status, unit_detail = check_unit()
    results["checks"]["unit"] = {"status": unit_status, "detail": unit_detail}
    if unit_status == "FAIL":
        overall = "FAIL"
    elif unit_status == "UNVERIFIED" and overall == "PASS":
        overall = "UNVERIFIED"

    proc_status, proc_detail = check_gateway_processes()
    results["checks"]["gateway_processes"] = {"status": proc_status, "detail": proc_detail}
    if proc_status == "FAIL":
        overall = "FAIL"
    elif proc_status == "UNVERIFIED" and overall == "PASS":
        overall = "UNVERIFIED"

    socket_status, socket_detail = check_socket()
    results["checks"]["socket"] = {"status": socket_status, "detail": socket_detail}
    if socket_status == "FAIL":
        overall = "FAIL"
    elif socket_status == "UNVERIFIED" and overall == "PASS":
        overall = "UNVERIFIED"

    api_status, api_summary = check_bot_apis()
    results["checks"]["bot_apis"] = {"status": api_status[0], "detail": api_status[1], "summary": api_summary}
    if api_status[0] == "FAIL":
        overall = "FAIL"
    elif api_status[0] == "UNVERIFIED" and overall == "PASS":
        overall = "UNVERIFIED"

    evidence_status, evidence_detail = check_message_evidence()
    results["checks"]["message_evidence"] = {"status": evidence_status, "detail": evidence_detail}
    if evidence_status == "FAIL":
        overall = "FAIL"
    elif evidence_status == "UNVERIFIED" and overall == "PASS":
        overall = "UNVERIFIED"

    results["overall"] = overall
    STATE_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    if overall == "FAIL":
        print(json.dumps(results, ensure_ascii=False))
        send_dispatch_alert(results)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
