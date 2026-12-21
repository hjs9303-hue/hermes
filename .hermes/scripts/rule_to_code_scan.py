from __future__ import annotations
from collections import Counter
import json, os, time
from pathlib import Path

EVENTS = Path.home() / ".hermes/state/events.jsonl"

def extract_rule_candidates(days: int = 7, min_hits: int = 2) -> list[dict]:
    if os.getenv("RULE_TO_CODE_ENABLED", "1") == "0" or not EVENTS.exists():
        return []
    cutoff = time.time() - days * 86400
    cnt: Counter[str] = Counter()
    for ln in EVENTS.read_text(encoding="utf-8", errors="ignore").splitlines()[-2000:]:
        try:
            ev = json.loads(ln)
            if ev.get("ts", 0) >= cutoff and ev.get("level") in ("warn", "error", "fail"):
                k = ev.get("symptom_key") or ev.get("type")
                if k:
                    cnt[k] += 1
        except Exception:
            continue
    return [{"symptom_key": k, "hits": v} for k, v in cnt.most_common(10) if v >= min_hits]
