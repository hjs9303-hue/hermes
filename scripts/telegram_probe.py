#!/usr/bin/env python3
"""Telegram probe SSOT: recent inbound/response evidence and outbound check."""
from __future__ import annotations

import argparse
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
from hermes_secrets import path as _hs_path  # 2026-12-13 피클4: 비밀 단일 입구
TOKEN_FILE = _hs_path("jiwoo_hermes_bot")


def recent_evidence(window_minutes: int = 10) -> dict[str, object]:
    cutoff = datetime.now().timestamp() - window_minutes * 60
    log_files = sorted((ROOT / "runtime").glob("*/logs/gateway.log"))
    recent_lines = []
    for log_file in log_files:
        lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines):
            try:
                fresh = datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S").timestamp() >= cutoff
            except ValueError:
                fresh = False
            if fresh and "inbound message:" in line:
                recent_lines.append((log_file, lines, i))
    if not recent_lines:
        return {"status": "FAIL", "inbound": False, "response": False, "detail": "inbound_not_found"}
    for _, lines, i in reversed(recent_lines):
        tail = "\n".join(lines[i + 1:])
        if "response ready:" in tail and "Sending response" in tail:
            return {"status": "PASS", "inbound": True, "response": True, "detail": "inbound_and_response"}
    return {"status": "IN_PROGRESS", "inbound": True, "response": False, "detail": "inbound_only_in_progress"}


def send_outbound(chat_id: str) -> dict[str, object]:
    if not TOKEN_FILE.exists():
        return {"status": "FAIL", "detail": "missing_token"}
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    nonce = f"HERMES_PROBE_{int(datetime.now().timestamp())}"
    body = urllib.parse.urlencode({"chat_id": chat_id, "text": f"{nonce} reply briefly OK"}).encode()
    request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=body, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode())
        return {"status": "PASS" if payload.get("ok") else "FAIL", "detail": "outbound_sent" if payload.get("ok") else "telegram_rejected", "message_id": payload.get("result", {}).get("message_id"), "nonce": nonce}
    except Exception as exc:
        return {"status": "FAIL", "detail": type(exc).__name__}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--send-outbound", "--send-test", dest="send_outbound", action="store_true")
    parser.add_argument("--chat-id", default=os.environ.get("TELEGRAM_PROBE_CHAT_ID", "5579592681"))
    args = parser.parse_args()
    result = send_outbound(args.chat_id) if args.send_outbound else recent_evidence()
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
