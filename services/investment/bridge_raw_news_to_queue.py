"""Compatibility wrapper for the canonical raw-news queue bridge.

Production owner: /opt/stacks/investment-os/bridge_raw_news_to_queue.py.
This path remains import-compatible without maintaining a second implementation.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

CANONICAL = Path("/opt/stacks/investment-os/bridge_raw_news_to_queue.py")
_spec = importlib.util.spec_from_file_location("canonical_bridge_raw_news_to_queue", CANONICAL)
if _spec is None or _spec.loader is None:
    raise ImportError(f"canonical bridge unavailable: {CANONICAL}")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

bridge_once = _module.bridge_once
main = _module.main
engine = _module.engine

if __name__ == "__main__":
    main()
