"""Append-only, restart-safe model outcome ledger for the LLM proxy."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any


ROOT = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
OUTCOMES = ROOT / "runtime" / "reports" / "llm_reliability" / "model_outcomes.jsonl"


def record_model_outcome(*, provider: str, model: str, task: str | None,
                         status_code: int, latency_seconds: float | None = None,
                         outcome: str, reason: str = "", fallback: bool = False) -> None:
    """Best-effort telemetry; it must never affect a customer request."""
    event: dict[str, Any] = {
        "timestamp": time.time(), "provider": provider, "model": model,
        "task": task or "general", "status_code": int(status_code),
        "outcome": outcome, "reason": reason[:160], "fallback": bool(fallback),
    }
    if latency_seconds is not None:
        event["latency_seconds"] = round(float(latency_seconds), 4)
    try:
        OUTCOMES.parent.mkdir(parents=True, exist_ok=True)
        with OUTCOMES.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
    except OSError as _e:  # 270102 kr5: 조용한 실패 제거 — 기록 append 실패를 stderr 1줄로
        import sys as _sys
        _sys.stderr.write("[llm_model_outcomes] append failed: %s: %s\n" % (type(_e).__name__, _e))
