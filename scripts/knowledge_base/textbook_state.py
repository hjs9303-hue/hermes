#!/usr/bin/env python3
"""
textbook_state.py — 상태 저장

단일 책임: 교재 생성 상태의 로드/저장/실패 기록만 담당한다.
"""

from __future__ import annotations

import json
import os
import fcntl
from pathlib import Path
from typing import Any, Dict


_HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
_STATE_PATH = _HERMES_HOME / "knowledge" / "textbooks" / ".textbook_state.json"


def load_state() -> Dict[str, Any]:
    if _STATE_PATH.exists():
        try:
            return json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"records": {}}


def save_state(state: Dict[str, Any]) -> None:
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _STATE_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(_STATE_PATH)


def update_record(video_id: str, values: Dict[str, Any]) -> Dict[str, Any]:
    """읽기-수정-저장을 하나의 잠금 구간으로 처리한다."""
    _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_path = _STATE_PATH.with_suffix(".lock")
    with lock_path.open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            state = load_state()
            record = state.setdefault("records", {}).get(video_id, {})
            record.update(values)
            state["records"][video_id] = record
            save_state(state)
            return record
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def stage_failed(video_id: str, failed_stage: str, error: str, path: str = "") -> Dict[str, Any]:
    rec = update_record(video_id, {
        "stage": "failed",
        "error": f"{failed_stage}: {error}",
        "path": path,
    })
    return {
        "video_id": video_id,
        "stage": "failed",
        "error": f"{failed_stage}: {error}",
        "path": path,
    }
