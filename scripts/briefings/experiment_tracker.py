"""
experiment_tracker.py

브리핑/분석 실행을 실험으로 기록한다.
investment_decisions/ 아래에 experiment_id 기반 파일을 생성한다.
"""
from __future__ import annotations
import sys

import json
import os
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path("/home/fred9303/.hermes/investment_decisions")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _next_experiment_id() -> str:
    existing = sorted(BASE_DIR.glob("experiment_*.json"))
    if not existing:
        return "experiment_001"
    last = existing[-1]
    try:
        num = int(last.stem.split("_")[-1]) + 1
    except ValueError:
        num = len(existing) + 1
    return f"experiment_{num:03d}"


def start(
    experiment_type: str,
    parameters: dict,
    feature_catalog_version: str = "1.0.0",
) -> dict:
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    exp_id = _next_experiment_id()
    record = {
        "experiment_id": exp_id,
        "type": experiment_type,
        "status": "running",
        "started_at": _utc_now(),
        "finished_at": None,
        "parameters": parameters,
        "feature_catalog_version": feature_catalog_version,
        "result": None,
        "repro_command": None,
        "notes": None,
    }
    path = BASE_DIR / f"{exp_id}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def finish(experiment_id: str, result: dict, repro_command: str | None = None) -> dict:
    path = BASE_DIR / f"{experiment_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"실험 파일 없음: {path}")
    record = json.loads(path.read_text(encoding="utf-8"))
    record["status"] = "success"
    record["finished_at"] = _utc_now()
    record["result"] = result
    record["repro_command"] = repro_command
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


def fail(experiment_id: str, notes: str) -> dict:
    path = BASE_DIR / f"{experiment_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"실험 파일 없음: {path}")
    record = json.loads(path.read_text(encoding="utf-8"))
    record["status"] = "failed"
    record["finished_at"] = _utc_now()
    record["notes"] = notes
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return record


if __name__ == "__main__":
    rec = start("morning_briefing", {"symbol": "TQQQ", "window": "1d"})
    print(rec["experiment_id"])
