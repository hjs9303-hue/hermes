#!/usr/bin/env python3
"""FORWARDING_SHIM -> canonical telegram_sender.py (2026-12-23 SSOT dedup)."""
import importlib.util as _iu, pathlib as _pl, runpy as _rp, sys as _sys

_TARGET = _pl.Path(__file__).resolve().parent.parent / "telegram_sender.py"
if __name__ == "__main__":
    _rp.run_path(str(_TARGET), run_name="__main__")
else:
    _spec = _iu.spec_from_file_location(__name__, str(_TARGET))
    _mod = _iu.module_from_spec(_spec)
    _sys.modules[__name__] = _mod
    _spec.loader.exec_module(_mod)
