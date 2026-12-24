#!/usr/bin/env python3
"""Aggregate today free LLM usage by provider and model into dashboard/free_llm_summary.json (0-token)."""
import json, collections, os
from datetime import datetime

log_path = "/home/fred9303/.hermes/logs/llm-usage.jsonl"
out_path = "/home/fred9303/.hermes/services/runtime/dashboard/free_llm_summary.json"
today = datetime.now().strftime("%Y-%m-%d")
p_cnt, p_ok = collections.Counter(), collections.Counter()
m_cnt, m_ok = collections.Counter(), collections.Counter()

if os.path.exists(log_path):
    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if today not in line:
                continue
            try:
                d = json.loads(line)
                prov = d.get("provider") or d.get("route") or "unknown"
                model = d.get("model") or "unknown"
                mkey = f"{prov}/{model}"
                ok = bool(d.get("ok", True) and not d.get("error"))
                p_cnt[prov] += 1; m_cnt[mkey] += 1
                if ok:
                    p_ok[prov] += 1; m_ok[mkey] += 1
            except Exception:
                pass

summary = {
    "date": today,
    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "total_calls": sum(p_cnt.values()),
    "providers": {
        k: {"calls": p_cnt[k], "ok": p_ok[k], "ok_pct": round(100 * p_ok[k] / p_cnt[k], 1) if p_cnt[k] else 0}
        for k, _ in p_cnt.most_common(12)
    },
    "models": {
        k: {"calls": m_cnt[k], "ok": m_ok[k], "ok_pct": round(100 * m_ok[k] / m_cnt[k], 1) if m_cnt[k] else 0}
        for k, _ in m_cnt.most_common(20)
    }
}
os.makedirs(os.path.dirname(out_path), exist_ok=True)
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(summary, f, ensure_ascii=False, indent=2)
print(json.dumps(summary, ensure_ascii=False))
