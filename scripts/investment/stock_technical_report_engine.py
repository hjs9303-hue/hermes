#!/usr/bin/env python3
"""stock_technical_report_engine.py — 다중 타임프레임 기술분석 리포트 엔진 (모듈 파사드)

실제 구현은 scripts/investment/engine/ 아래 역할별 모듈로 분리되어 있으며,
기존 모든 진입점·함수·상수 호환을 위해 여기서 재노출한다.
"""
from __future__ import annotations
import sys
from pathlib import Path

_HERMES_ROOT = Path("/home/fred9303/.hermes")
if str(_HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(_HERMES_ROOT))

from scripts.investment.engine.common import *  # noqa: F401,F403
from scripts.investment.engine.data_analysis import *  # noqa: F401,F403
from scripts.investment.engine.chart_renderer import *  # noqa: F401,F403
from scripts.investment.engine.pdf_renderer import *  # noqa: F401,F403
from scripts.investment.engine.report_runner import *  # noqa: F401,F403

from scripts.investment.engine import common as _common, data_analysis as _da, chart_renderer as _cr, pdf_renderer as _pr, report_runner as _rr
for _mod in (_common, _da, _cr, _pr, _rr):
    for _name in dir(_mod):
        if not _name.startswith("__") and _name not in globals():
            globals()[_name] = getattr(_mod, _name)

if __name__ == "__main__":
    sys.exit(main())
