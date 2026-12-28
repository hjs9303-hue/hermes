#!/usr/bin/env python3
"""
mealkit_board_auto_delta.py - Computes concise delta summary (+ready / +done / +quarantined) for MEALKIT_BOARD.md.

PATCH_TARGET: [미확인] MEALKIT_BOARD.md updater (e.g. mealkit_board_sync.py)
PATCH_LINE: [미확인] after regenerating board snapshot before writing summary header
ROLLBACK_ENV: MEALKIT_DELTA_V1=0
VERIFY_CMD: python3 mealkit_board_auto_delta.py --selftest
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from typing import Dict, Set


def _enabled() -> bool:
    return os.environ.get("MEALKIT_DELTA_V1", "1") != "0"


VALID_STATES = ("ready", "done", "quarantined")


@dataclass(frozen=True)
class BoardDelta:
    added: Dict[str, Set[str]]
    removed: Dict[str, Set[str]]

    def format_one_line(self) -> str:
        if not _enabled():
            return "DELTA_DISABLED"
        parts = []
        for st in VALID_STATES:
            a = len(self.added.get(st, set()))
            r = len(self.removed.get(st, set()))
            if r:
                parts.append(f"+{a}/-{r} {st}")
            else:
                parts.append(f"+{a} {st}")
        return " | ".join(parts)


def compute_board_delta(
    prev_state: Dict[str, Set[str]],
    curr_state: Dict[str, Set[str]],
) -> BoardDelta:
    added: Dict[str, Set[str]] = {}
    removed: Dict[str, Set[str]] = {}
    for st in VALID_STATES:
        p = set(prev_state.get(st, set()))
        c = set(curr_state.get(st, set()))
        added[st] = c - p
        removed[st] = p - c
    return BoardDelta(added=added, removed=removed)


def _selftest() -> int:
    passed = 0
    prev = {
        "ready": {"MK-01", "MK-02"},
        "done": {"MK-00"},
        "quarantined": set(),
    }
    curr = {
        "ready": {"MK-02", "MK-03", "MK-04"},
        "done": {"MK-00", "MK-01"},
        "quarantined": {"MK-BAD"},
    }

    # Positive 1: Accurate delta across all three states
    delta = compute_board_delta(prev, curr)
    assert delta.added["ready"] == {"MK-03", "MK-04"}
    assert delta.removed["ready"] == {"MK-01"}
    assert delta.added["done"] == {"MK-01"}
    assert delta.added["quarantined"] == {"MK-BAD"}
    line = delta.format_one_line()
    assert line == "+2/-1 ready | +1 done | +1 quarantined", line
    passed += 1

    # Positive 2: No-change snapshot yields zero deltas
    zero = compute_board_delta(curr, curr)
    assert zero.format_one_line() == "+0 ready | +0 done | +0 quarantined"
    passed += 1

    # Negative 1: Unknown keys are safely ignored without crashing
    noisy = compute_board_delta({"unknown_col": {"X"}}, {"ready": {"Y"}})
    assert noisy.format_one_line() == "+1 ready | +0 done | +0 quarantined"
    passed += 1

    # Positive 3: Rollback env disables delta formatting
    old = os.environ.get("MEALKIT_DELTA_V1")
    os.environ["MEALKIT_DELTA_V1"] = "0"
    try:
        assert delta.format_one_line() == "DELTA_DISABLED"
        passed += 1
    finally:
        if old is None:
            os.environ.pop("MEALKIT_DELTA_V1", None)
        else:
            os.environ["MEALKIT_DELTA_V1"] = old

    print(f"mealkit_board_auto_delta.py selftest: PASS ({passed}/4)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MEALKIT_BOARD.md delta summarizer")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self tests")
    args = parser.parse_args(argv)
    if args.selftest:
        return _selftest()
    print("Use --selftest or import compute_board_delta.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
