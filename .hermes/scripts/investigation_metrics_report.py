#!/usr/bin/env python3
"""Summarize investigation-map usage metrics and emit low-usage warnings."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path


HOME = Path(__file__).resolve().parents[1]
METRICS = HOME / "runtime/metrics/investigation_lookup.jsonl"
REPORT = HOME / "runtime/metrics/investigation_lookup_summary.json"


def _read_rows() -> list[dict]:
    if not METRICS.exists():
        return []
    rows = []
    for line in METRICS.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
            if isinstance(row, dict):
                rows.append(row)
        except json.JSONDecodeError:
            continue
    return rows


def summarize(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    rows = _read_rows()
    cutoff = now - timedelta(days=7)
    recent = []
    for row in rows:
        try:
            ts = datetime.fromisoformat(str(row.get("ts", "")))
        except ValueError:
            continue
        if ts >= cutoff:
            recent.append(row)
    modes = Counter(str(row.get("mode", "unknown")) for row in recent)
    agents = Counter(str(row.get("agent", "unknown")) for row in recent)
    active = len(recent) - modes.get("skipped", 0)
    hits = modes.get("hit", 0)
    selected = sum(int(row.get("selected_count", 0) or 0) for row in recent)
    bytes_read = sum(int(row.get("document_bytes", 0) or 0) for row in recent)
    lookup_rate = (hits / active) if active else None
    warning = bool(active >= 10 and (lookup_rate is None or lookup_rate < 0.5))
    return {
        "generated_at": now.isoformat(),
        "window_days": 7,
        "rows": len(recent),
        "agents": dict(agents),
        "modes": dict(modes),
        "active_requests": active,
        "hit_requests": hits,
        "lookup_hit_rate": lookup_rate,
        "selected_documents": selected,
        "document_bytes": bytes_read,
        "low_usage_warning": warning,
    }


def main() -> int:
    result = summarize()
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
