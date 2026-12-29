#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""work_core_3stage.py — 작업코어 3단계 훅 얇은 진입점(0토큰, 로직 0 — zr_modules.work_core_3stage_v1 호출만).

  python3 ~/.hermes/scripts/work_core_3stage.py table
  python3 ~/.hermes/scripts/work_core_3stage.py intake  --ticket <ID> --worker <W> [--paths <F> ...] [--json]
  python3 ~/.hermes/scripts/work_core_3stage.py pre-edit --target <F> [--ticket ID] [--worker W] [--json]
  python3 ~/.hermes/scripts/work_core_3stage.py verify  --ticket <ID> --target <F> [--artifact <증거.md>] [--json]
  python3 ~/.hermes/scripts/work_core_3stage.py selftest
롤백(1초): WORK_CORE_3STAGE_V1=0
"""
import os
import sys

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

from zr_modules import work_core_3stage_v1 as _wc3  # noqa: E402


def main():
    return _wc3.cli(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main() or 0)
