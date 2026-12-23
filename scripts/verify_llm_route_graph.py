#!/usr/bin/env python3
"""Shadow-mode verifier for the direct-chat / proxy-batch route boundary."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "hermes-agent"))
from hermes_cli.config import read_user_config_raw
from hermes_cli.llm_route_plan import audit_route_graph


def main() -> int:
    profiles = {
        path.parent.name: read_user_config_raw(path)
        for path in sorted((ROOT / "profiles").glob("*/config.yaml"))
    }
    import sys as _s_uc; _s_uc.path.insert(0, str(ROOT / "scripts/tools")); from unified_config import get_config_path as _ucp; catalog = yaml.safe_load((_ucp("providers") or (ROOT / "config" / "providers.yaml")).read_text()) or {}
    preference = yaml.safe_load((ROOT / "config" / "routing_preference.yaml").read_text()) or {}
    issues = audit_route_graph(profiles, catalog.get("providers") or {}, catalog.get("routing") or {}, preference)
    print(json.dumps({"mode": "shadow", "issues": [issue.__dict__ for issue in issues]}, ensure_ascii=False))
    return 1 if "--strict" in sys.argv and any(issue.severity == "error" for issue in issues) else 0


if __name__ == "__main__":
    raise SystemExit(main())
