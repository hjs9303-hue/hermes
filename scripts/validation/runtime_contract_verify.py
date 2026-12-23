#!/usr/bin/env python3
"""SSOT forwarding shim -> scripts/validation/runtime_contract_verify.py (2026-12-23, original backed up)."""
import pathlib, runpy
_CANON = pathlib.Path.home() / ".hermes" / "scripts/validation/runtime_contract_verify.py"
if __name__ == "__main__":
    runpy.run_path(str(_CANON), run_name="__main__")
