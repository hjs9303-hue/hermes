#!/usr/bin/env python3
"""0-token notification dedupe & quiet-hour gate (CORE-072 + REPLY #55탄).
6-hour event_id cooldown + 23:00-07:00 KST quiet window for non-critical alerts."""
import datetime, json, pathlib, sys, time

STATE = pathlib.Path.home() / ".hermes/state/notify_dedupe_cache.json"
TTL_S = 6 * 3600

def should_send(event_id: str, critical: bool = False, now_ts: float = None) -> dict:
    now_ts = now_ts or time.time()
    kst_hour = datetime.datetime.fromtimestamp(now_ts, datetime.timezone(datetime.timedelta(hours=9))).hour
    if not critical and (kst_hour >= 23 or kst_hour < 7):
        return {"send": False, "reason": "quiet_hours_23_07"}
    cache = {}
    if STATE.exists():
        try:
            cache = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}
    cache = {k: v for k, v in cache.items() if now_ts - float(v) < TTL_S}
    if event_id in cache:
        return {"send": False, "reason": "dedupe_6h_active"}
    cache[event_id] = now_ts
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(cache), encoding="utf-8")
    return {"send": True, "reason": "ok"}

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: notify_dedupe.py <event_id> [--critical]", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(should_send(sys.argv[1], critical="--critical" in sys.argv)))
