#!/usr/bin/env python3
"""Generate an NVDA 4h chart with minimal runtime stubs."""
from __future__ import annotations

import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT))


def _install_stubs():
    def make_mod(name):
        mod = ModuleType(name)
        sys.modules[name] = mod
        return mod

    realtime = make_mod("realtime")
    realtime_hub = make_mod("realtime.hub")
    realtime_db = make_mod("realtime.db")
    realtime_freshness = make_mod("realtime.freshness")
    realtime_market_data = make_mod("realtime.market_data")
    realtime_cli = make_mod("realtime.cli")

    realtime.hub = realtime_hub
    realtime.db = realtime_db
    realtime.freshness = realtime_freshness
    realtime.market_data = realtime_market_data
    realtime.cli = realtime_cli

    realtime_hub.get_realtime = MagicMock()
    realtime_db.save_market_data = MagicMock()
    realtime_db.ensure_table = MagicMock()

    analysis = make_mod("analysis")
    analysis_technical = make_mod("analysis.technical")
    analysis_sr = make_mod("analysis.technical.support_resistance")
    analysis.technical = analysis_technical
    analysis_technical.support_resistance = analysis_sr
    analysis_sr.compute_support_resistance = MagicMock(return_value={"support": [], "resistance": []})


def _make_fake_df(interval):
    import pandas as pd
    import numpy as np

    rows = 180 if interval == "4h" else 60
    idx = pd.date_range("2026-01-01", periods=rows, freq="4h")
    close = np.linspace(400, 500, rows) + np.random.default_rng(0).normal(0, 5, rows).cumsum()
    high = close + np.abs(np.random.default_rng(1).normal(0, 3, rows))
    low = close - np.abs(np.random.default_rng(2).normal(0, 3, rows))
    open_ = close + np.random.default_rng(3).normal(0, 2, rows)
    volume = np.random.default_rng(4).integers(1000, 5000, rows)
    return {
        "data": {},
        "df": pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx),
    }


def main():
    _install_stubs()
    from chart_image import generate_chart
    from realtime import hub as realtime_hub

    out = ROOT / "chart_cache" / "NVDA_4h.png"
    realtime_hub.get_realtime.side_effect = lambda symbol, period=None, interval=None, refresh=False: (
        _make_fake_df(interval)
    )
    result = generate_chart(symbol="NVDA", timeframe="4h", days=60, save_path=str(out), dark=False)
    print("result:", result)
    print("exists:", Path(result or "").exists())
    if result and Path(result).exists():
        print("size:", Path(result).stat().st_size)


if __name__ == "__main__":
    main()
