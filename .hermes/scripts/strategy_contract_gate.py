#!/usr/bin/env python3
"""Validate a strategy contract before strategy-dependent work."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

import os

# hermes_doctor was archived (legacy_unused); keep ROOT self-contained so
# news_consumer_v2 -> paper_trader -> this gate can import at runtime.
ROOT = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[1])).resolve()


def validate(path: Path) -> dict[str, Any]:
    findings: list[str] = []
    if not path.exists():
        return {"schema": "hermes.strategy-gate.v1", "ok": False, "contract": str(path), "findings": ["contract_missing"]}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception as exc:
        return {"schema": "hermes.strategy-gate.v1", "ok": False, "contract": str(path), "findings": [f"yaml_invalid:{exc}"]}

    for field in ("strategy_id", "version", "status", "canonical", "state_machine", "calculator"):
        if not data.get(field):
            findings.append(f"field_missing:{field}")
    for field in ("canonical", "state_machine", "calculator"):
        if data.get(field) and not (ROOT / data[field]).exists():
            findings.append(f"path_missing:{field}:{data[field]}")
    status = data.get("status")
    if status != "verified":
        findings.append(f"status_not_verified:{status or 'unknown'}")
    execution = data.get("execution_policy") or {}
    if execution.get("block_if_unresolved_affects_path") and data.get("unresolved"):
        # Unresolved items are allowed only when the contract explicitly says
        # they do not affect this strategy's execution path.
        findings.append(f"unresolved_items:{len(data['unresolved'])}")
    return {
        "schema": "hermes.strategy-gate.v1",
        "ok": not findings,
        "contract": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
        "strategy_id": data.get("strategy_id"),
        "version": data.get("version"),
        "status": status,
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate a Hermes strategy contract")
    parser.add_argument("contract", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    path = args.contract if args.contract.is_absolute() else ROOT / args.contract
    result = validate(path.resolve())
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"[strategy-gate] {'PASS' if result['ok'] else 'BLOCK'} {result['contract']}")
        for finding in result["findings"]:
            print(f"  - {finding}")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
