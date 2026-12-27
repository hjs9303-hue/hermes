#!/usr/bin/env python3
"""Telegram probe SSOT: recent inbound/response evidence and outbound check."""
from __future__ import annotations

import argparse
import json
import os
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
    """텔레그램 발송 확인은 공용 코어(telegram_sender)로만 한다."""
    if not TOKEN_FILE.exists():
        return {"status": "FAIL", "detail": "missing_token"}
    nonce = f"HERMES_PROBE_{int(datetime.now().timestamp())}"
    text = f"{nonce} reply briefly OK"
    import sys as _sys
    _hermes = str(ROOT)
    if _hermes not in _sys.path:
        _sys.path.insert(0, _hermes)
    try:
        # 교번 무음 창이면 telegram_sender 가 조용히 건너뛴다(예외 없음) → 거짓 PASS 금지
        import shift_rhythm_guard as _srg
        if _srg.should_suppress(text):
            return {"status": "SKIP", "detail": "quiet_window_suppressed", "nonce": nonce}
    except Exception:
        pass
    try:
        from scripts.telegram_sender import send_message
        send_message(text, chat_id=chat_id)
    except Exception as exc:
        return {"status": "FAIL", "detail": type(exc).__name__}
    return {"status": "PASS", "detail": "outbound_sent", "message_id": None, "nonce": nonce}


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
