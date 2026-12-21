#!/usr/bin/env python3
"""261221-STUDY-JINRI-OVL1 검증 껍데기 (인라인 -c 금지 대응)."""
import collections
import json
import pathlib

p = pathlib.Path.home() / ".hermes/services/runtime/dashboard/data/study_jinri_overlay.json"
d = json.loads(p.read_text(encoding="utf-8"))
assert len(d) > 1000, len(d)
act = [v for v in d.values() if v.get("active") is True]
jinri = [v for v in act if v.get("source_kind") == "기계의진리"]
assert len(jinri) >= 800, len(jinri)
tiers = collections.Counter(v.get("tier") for v in act)
assert set(tiers) == {1, 2, 3}, tiers
assert all(v.get("q_display") for v in act)
print(f"VERDICT OK overlay={len(d)} active={len(act)} jinri_active={len(jinri)} tiers={dict(tiers)}")
