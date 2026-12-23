#!/usr/bin/env python3
"""SSOT forwarding shim -> scripts/validation/import_graph_check.py (2026-12-23, original backed up)."""
import pathlib, runpy
_CANON = pathlib.Path.home() / ".hermes" / "scripts/validation/import_graph_check.py"
if __name__ == "__main__":
    runpy.run_path(str(_CANON), run_name="__main__")
