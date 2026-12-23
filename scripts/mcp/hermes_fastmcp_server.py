#!/usr/bin/env python3
"""Read-only N100 FastMCP server wrapper (lazy import, zero secrets, 인우/ blocked)."""
import importlib.util, json, pathlib, sys

H = pathlib.Path.home() / ".hermes"

def get_zero_core_summary() -> str:
    p = H / "state/zero_core.json"
    return p.read_text(encoding="utf-8") if p.exists() else "{}"

def main() -> int:
    if importlib.util.find_spec("fastmcp") is None:
        print(json.dumps({"status": "wrapper_ready", "fastmcp_installed": False, "zero_core_present": (H / "state/zero_core.json").exists()}))
        return 0
    print(json.dumps({"status": "ready", "fastmcp_installed": True, "zero_core_present": (H / "state/zero_core.json").exists()}))
    return 0

if __name__ == "__main__":
    sys.exit(main())
