"""Dormant, data-only building blocks for future chart enhancements.

This module intentionally has no bot handler, scheduler, network call, or
Telegram dependency.  It can prepare alerts and personalised chart data, but
cannot send anything until a future explicit integration enables a feature.
"""
from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


HERMES_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = HERMES_ROOT / "config" / "chart_feature_flags.json"
DATA_DIR = HERMES_ROOT / "data" / "investment" / "chart_features"

FEATURES = (
    "price_alerts",
    "action_card",
    "support_resistance_overlay",
    "personal_portfolio",
    "candidate_scanner",
)
DEFAULT_FLAGS = {name: False for name in FEATURES}


def load_feature_flags(path: Path = CONFIG_PATH) -> dict[str, bool]:
    """Read flags defensively; a missing or malformed value remains disabled."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        configured = raw.get("features", {})
    except (OSError, ValueError, TypeError):
        configured = {}
    return {name: configured.get(name) is True for name in FEATURES}


def feature_enabled(name: str, path: Path = CONFIG_PATH) -> bool:
    if name not in DEFAULT_FLAGS:
        raise ValueError(f"unknown chart feature: {name}")
    return load_feature_flags(path)[name]


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return deepcopy(default)


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _ticker(ticker: str) -> str:
    value = ticker.strip().upper()
    if not value:
        raise ValueError("ticker is required")
    return value


def register_price_alert(
    ticker: str, *, entry: float | None = None, stop: float | None = None,
    target: float | None = None, reference_price: float | None = None,
    path: Path = DATA_DIR / "price_alerts.json",
) -> dict[str, Any]:
    """Persist a draft alert. Registration does not schedule or send alerts."""
    levels = {"entry": entry, "stop": stop, "target": target}
    if not any(value is not None for value in levels.values()):
        raise ValueError("at least one alert level is required")
    if any(value is not None and value <= 0 for value in levels.values()):
        raise ValueError("alert levels must be positive")
    alerts = _read_json(path, {})
    symbol = _ticker(ticker)
    entry_direction = "above_or_equal"
    if entry is not None and reference_price is not None and entry < reference_price:
        entry_direction = "below_or_equal"
    draft = {"ticker": symbol, "levels": levels, "entry_direction": entry_direction,
             "status": "draft", "created_at": _now()}
    alerts[symbol] = draft
    _write_json(path, alerts)
    return draft


def evaluate_price_alerts(
    prices: dict[str, float], path: Path = DATA_DIR / "price_alerts.json",
) -> list[dict[str, Any]]:
    """Return candidate events only; never changes alert state or sends a message."""
    events: list[dict[str, Any]] = []
    for symbol, alert in _read_json(path, {}).items():
        price = prices.get(symbol)
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        for kind, level in alert.get("levels", {}).items():
            if level is None:
                continue
            entry_hit = (price <= level if alert.get("entry_direction") == "below_or_equal" else price >= level)
            hit = (kind == "stop" and price <= level) or (kind == "entry" and entry_hit) or (kind == "target" and price >= level)
            if hit:
                events.append({"ticker": symbol, "kind": kind, "price": price, "level": level, "status": "candidate"})
    return events


def build_action_card(strategy: dict[str, Any]) -> dict[str, Any]:
    """Adapt the existing trading-strategy contract into a chart annotation payload."""
    required = ("ticker", "last_price", "entry1", "entry2", "stop_loss", "target1", "target2", "rr_ratio")
    missing = [key for key in required if strategy.get(key) is None]
    if missing:
        raise ValueError(f"strategy missing: {', '.join(missing)}")
    return {
        "ticker": _ticker(str(strategy["ticker"])),
        "status": strategy.get("stance", "관망"),
        "current_price": strategy["last_price"],
        "entries": [strategy["entry1"], strategy["entry2"]],
        "stop": strategy["stop_loss"],
        "targets": [strategy["target1"], strategy["target2"]],
        "risk_reward": strategy["rr_ratio"],
        "render": "disabled",
    }


def build_support_resistance_overlay(strategy: dict[str, Any]) -> dict[str, Any]:
    """Produce renderer-neutral levels; chart rendering remains intentionally off."""
    card = build_action_card(strategy)
    return {
        "ticker": card["ticker"],
        "supports": sorted(card["entries"] + [card["stop"]], reverse=True),
        "resistances": sorted(card["targets"]),
        "render": "disabled",
    }


def save_position(
    ticker: str, average_price: float, quantity: float,
    path: Path = DATA_DIR / "portfolio.json",
) -> dict[str, Any]:
    """Save a private draft position for later personalisation; it is never displayed."""
    if average_price <= 0 or quantity <= 0:
        raise ValueError("average_price and quantity must be positive")
    positions = _read_json(path, {})
    symbol = _ticker(ticker)
    position = {"ticker": symbol, "average_price": average_price, "quantity": quantity, "updated_at": _now()}
    positions[symbol] = position
    _write_json(path, positions)
    return position


def build_personal_position(ticker: str, current_price: float, strategy: dict[str, Any],
                            path: Path = DATA_DIR / "portfolio.json") -> dict[str, Any] | None:
    """Calculate a private chart payload from a saved position and existing strategy."""
    position = _read_json(path, {}).get(_ticker(ticker))
    if not position or current_price <= 0:
        return None
    card = build_action_card(strategy)
    average = position["average_price"]
    return {
        "ticker": card["ticker"], "average_price": average, "quantity": position["quantity"],
        "return_pct": round((current_price / average - 1) * 100, 2),
        "risk_line": card["stop"], "target_lines": card["targets"], "render": "disabled",
    }


@dataclass(frozen=True)
class Candidate:
    ticker: str
    score: float
    reasons: tuple[str, ...]


def rank_candidates(snapshots: Iterable[dict[str, Any]]) -> list[Candidate]:
    """Rank supplied analysis snapshots. Fetching data and delivery are outside this module."""
    candidates: list[Candidate] = []
    for snapshot in snapshots:
        score = float(snapshot.get("composite_score", 0))
        reasons = tuple(str(item) for item in snapshot.get("signals", []) if item)
        if score >= 60 and reasons:
            candidates.append(Candidate(_ticker(str(snapshot["ticker"])), score, reasons))
    return sorted(candidates, key=lambda item: (-item.score, item.ticker))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
