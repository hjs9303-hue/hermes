#!/usr/bin/env python3
"""Render every chart variant and report selected annotation collisions.

This is a verification utility: charts are drawn in memory, not delivered or
persisted.  It checks the exact rendered bounding boxes used by Matplotlib.
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import matplotlib.pyplot as plt

from scripts.investment import stock_technical_report_engine as engine


RENDERERS = (
    ("monthly", engine.render_monthly_chart),
    ("weekly", engine.render_weekly_chart),
    ("weekly_detail", engine.render_weekly_detail_chart),
    ("daily", engine.render_daily_chart),
    ("daily_detail", engine.render_daily_detail_chart),
    ("4h", engine.render_4h_chart),
    ("1h", engine.render_1h_chart),
)
CHECKED_GIDS = {"hermes-price-label", "hermes-trade-badge"}


def audit_ticker(ticker: str) -> dict:
    conflicts: list[dict[str, str]] = []
    original_savefig = plt.savefig

    def audited_savefig(path, *args, **kwargs):
        fig = plt.gcf()
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        for ax in fig.axes:
            texts = [text for text in ax.texts if text.get_gid() in CHECKED_GIDS]
            for first, second in itertools.combinations(texts, 2):
                if first.get_window_extent(renderer).overlaps(second.get_window_extent(renderer)):
                    conflicts.append({
                        "chart": Path(path).stem,
                        "first": first.get_text(),
                        "second": second.get_text(),
                    })
        # Rendering is the subject of this audit; skip expensive disk output.
        return None

    try:
        plt.savefig = audited_savefig
        dfs = engine.fetch_multi_tf_data(ticker)
        analysis = engine.run_multi_tf_analysis(dfs, ticker)
        for timeframe, render in RENDERERS:
            render(dfs[timeframe], analysis, f"{ticker}_{timeframe}.png")
        return {"ticker": ticker, "ok": not conflicts, "charts": len(RENDERERS), "conflicts": conflicts}
    except Exception as exc:
        return {"ticker": ticker, "ok": False, "charts": 0, "error": str(exc), "conflicts": conflicts}
    finally:
        plt.savefig = original_savefig
        plt.close("all")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("ticker")
    args = parser.parse_args()
    print(json.dumps(audit_ticker(args.ticker), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
