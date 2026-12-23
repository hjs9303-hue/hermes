#!/usr/bin/env python3
"""0-token key document hard-cap size checker (SYS2)."""
import json, pathlib, sys

H = pathlib.Path.home() / ".hermes"
LIMITS = {
    "docs/ONBOARDING_10SEC.md": 8192,
    "docs/6APPS_GUIDEBOOK.md": 8192,
    "docs/DR_MASTER_MANUAL.md": 16384,
    "docs/WEEKLY_HEAL_AND_ROLLBACK.md": 8192,
    "docs/CRITICAL_ALERT_POLICY.md": 8192,
}
report, over = {}, []
for rel, cap in LIMITS.items():
    p = H / rel
    sz = p.stat().st_size if p.exists() else -1
    report[rel] = {"bytes": sz, "cap": cap, "ok": (0 < sz <= cap)}
    if sz > cap:
        over.append(rel)
print(json.dumps({"over_cap": over, "docs": report}))
sys.exit(1 if over else 0)
