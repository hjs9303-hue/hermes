"""Build and apply the common scenario overlay for any canonical daily chart."""
from __future__ import annotations

import json
import os
import importlib.util
from pathlib import Path
from typing import Any

_RENDERER_CANDIDATES = [
    Path("/home/fred9303/.hermes/skills/ops/gpt-style-chart-analysis/scripts/render_liquidity_overlay.py"),
    Path("/home/fred9303/.hermes/skills_archive_20261210/ops/gpt-style-chart-analysis/scripts/render_liquidity_overlay.py"),
]
_RENDERER = next((p for p in _RENDERER_CANDIDATES if p.exists()), _RENDERER_CANDIDATES[0])  # 261222 kr4: 스킬 폴더 이동 뒤 첫 경로가 사라져 import 실패하던 것 보수
DEFAULT_CHART_ANALYSIS_PROFILE = "hermes_unified_default"
_spec = importlib.util.spec_from_file_location("gpt_liquidity_overlay", _RENDERER)
if _spec is None or _spec.loader is None:
    raise ImportError(f"cannot load overlay renderer: {_RENDERER}")
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
render = _module.render


def _price_y(meta: dict[str, Any], price: float) -> float:
    top = float(meta["plot_bbox"]["top"])
    bottom = float(meta["plot_bbox"]["bottom"])
    ymin, ymax = (float(v) for v in meta["ylim"])
    if ymax <= ymin:
        raise ValueError("invalid daily chart y-axis range")
    return min(max(top + (ymax - price) / (ymax - ymin) * (bottom - top), 0.03), 0.96)


def _future_x(meta: dict[str, Any], step: float) -> float:
    left = float(meta["plot_bbox"]["left"])
    right = float(meta["plot_bbox"]["right"])
    xmin, xmax = (float(v) for v in meta["xlim"])
    current = left + (float(meta["last_x"]) - xmin) / (xmax - xmin) * (right - left)
    # The canonical image reserves a narrow right rail for price badges. Use
    # that rail for forecast continuation while staying inside the image.
    forecast_right = min(0.97, max(right + 0.04, 0.94))
    return min(max(current + step, current + 0.015), forecast_right)


def build_spec(meta: dict[str, Any]) -> dict[str, Any]:
    current = float(meta["current_price"])
    supports = sorted({float(v) for v in meta.get("daily_supports", []) if float(v) < current}, reverse=True)
    resistances = sorted({float(v) for v in meta.get("daily_resistances", []) if float(v) > current})
    if not resistances:
        resistances = [float(meta["weekly_resistance"])]
    if not supports:
        supports = [float(meta["weekly_support"])]
    deep_support = supports[-1]
    first_support = supports[0]
    first_resistance = resistances[0]
    next_resistance = float(meta["weekly_resistance"])
    if next_resistance <= first_resistance:
        next_resistance = first_resistance

    current_x = _future_x(meta, 0.0)
    x1, x2, x3 = _future_x(meta, 0.045), _future_x(meta, 0.09), _future_x(meta, 0.14)
    current_y = _price_y(meta, current)
    resistance_y = _price_y(meta, first_resistance)
    next_resistance_y = _price_y(meta, next_resistance)
    support_y = _price_y(meta, first_support)
    deep_support_y = _price_y(meta, deep_support)
    currency = "원" if str(meta["ticker"]).upper().endswith((".KS", ".KQ")) else "달러"
    fmt = lambda value: f"{value:,.0f}{currency}"

    return {
        "locale": "ko",
        "levels": [
            {"kind": "high", "x1": current_x, "x2": x3, "y": resistance_y, "label": "Weekly High", "label_x": 0.70},
            {"kind": "low", "x1": current_x, "x2": x3, "y": support_y, "label": "Weekly Low", "label_x": 0.70},
            {"kind": "low", "x1": current_x, "x2": x3, "y": deep_support_y, "label": "Monthly Low", "label_x": 0.70},
        ],
        "auto_scenario": {
            "current": [current_x, current_y],
            "bullish_targets": [[x1, resistance_y], [x3, next_resistance_y]],
            "bearish_targets": [[x1, support_y], [x2, deep_support_y], [x3, min(0.94, deep_support_y + 0.08)]],
            "bullish_label": "상승 시나리오",
            "bearish_label": "하락 시나리오",
        },
        "rationales": [
            {"kind": "bullish", "target": [x1, resistance_y], "label_x": 0.57, "text": f"{fmt(first_resistance)} 돌파·지지 전환", "evidence": f"일봉 저항 {fmt(first_resistance)}"},
            {"kind": "bullish", "target": [x3, next_resistance_y], "label_x": 0.61, "text": f"돌파 유지 시 {fmt(next_resistance)} 재도전", "evidence": f"주봉 저항 {fmt(next_resistance)}"},
            {"kind": "bearish", "target": [x1, support_y], "label_x": 0.57, "text": f"{fmt(first_support)} 이탈 시 하락 확대", "evidence": f"일봉 지지 {fmt(first_support)}"},
            {"kind": "bearish", "target": [x2, deep_support_y], "label_x": 0.60, "text": f"{fmt(deep_support)} 반등 시도 구간", "evidence": f"하단 지지 {fmt(deep_support)}"},
        ],
        "scenario_cards": [{"layout": "bottom_row", "title": "상승·하락 시나리오", "columns": [
            {"kind": "bullish", "title": "상승 관점", "lines": [f"{fmt(first_resistance)} 돌파·지지 → 다음 저항", f"돌파 유지 시 {fmt(next_resistance)} 도전", f"{fmt(first_resistance)} 재이탈 시 보류"], "evidence": f"일봉 저항 {fmt(first_resistance)} · 주봉 {fmt(next_resistance)}"},
            {"kind": "bearish", "title": "하락 관점", "lines": [f"{fmt(first_support)} 이탈 → {fmt(deep_support)}", f"반등 실패 시 추가 하락", "지지 회복 전까지 보수적 대응"], "evidence": f"일봉 지지 {fmt(first_support)} · 하단 {fmt(deep_support)}"},
        ]}],
    }


def apply_default_scenario_overlay(daily_path: str) -> dict[str, Any]:
    """Apply the single unified chart-analysis default to any daily chart."""
    source = Path(daily_path)
    meta_path = Path(f"{daily_path}.meta.json")
    if not source.is_file() or not meta_path.is_file():
        raise FileNotFoundError(f"daily chart metadata missing: {meta_path}")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    spec = build_spec(meta)
    temp = source.with_suffix(source.suffix + ".scenario.tmp.png")
    render(source, spec, temp)
    os.replace(temp, source)
    return spec
