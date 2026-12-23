#!/usr/bin/env python3
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT))


def _install_stubs():
    for key in list(sys.modules):
        if key == "chart_image" or key.startswith("chart_image."):
            del sys.modules[key]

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


def test_generate_chart_imports():
    _install_stubs()
    chart_image = importlib.import_module("chart_image")
    assert hasattr(chart_image, "generate_chart")


def test_generate_chart_returns_none_on_missing_data():
    _install_stubs()
    chart_image = importlib.import_module("chart_image")
    from realtime import hub as realtime_hub

    realtime_hub.get_realtime.return_value = {"data": None, "df": None}
    assert chart_image.generate_chart(symbol="AAPL", timeframe="1d", days=30) is None


def test_generate_chart_returns_path_on_valid_data():
    _install_stubs()
    import pandas as pd
    chart_image = importlib.import_module("chart_image")
    from realtime import hub as realtime_hub

    rows = 30
    df = pd.DataFrame(
        {
            "open": range(rows),
            "high": range(1, rows + 1),
            "low": range(-1, rows - 1),
            "close": [r + 0.5 for r in range(rows)],
            "volume": [r * 100 for r in range(rows)],
        },
        index=pd.date_range("2026-01-01", periods=rows, freq="B"),
    )
    realtime_hub.get_realtime.return_value = {"data": {}, "df": df}

    out = ROOT / "chart_cache" / "AAPL_daily_test.png"
    result = chart_image.generate_chart(symbol="AAPL", timeframe="1d", days=30, save_path=str(out))
    assert result == str(out), result
    assert Path(result).exists(), result
    Path(result).unlink(missing_ok=True)


def main():
    failures = 0
    for fn in (
        test_generate_chart_imports,
        test_generate_chart_returns_none_on_missing_data,
        test_generate_chart_returns_path_on_valid_data,
    ):
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except BaseException as exc:
            failures += 1
            print(f"FAIL {fn.__name__}: {exc}")
    print(f"TOTAL {3 - failures}/3")
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
