#!/usr/bin/env python3
"""Zero-token daytime/nightly(02:00-05:00 KST) heavy-job routing guard (261217-9916)."""
import argparse, datetime, json

NIGHT_START_HOUR = 2
NIGHT_END_HOUR = 5
HEAVY_KINDS = frozenset({"ocr", "db_reindex", "full_index", "bulk_lyrics", "nas_dedupe", "backup"})


def is_nightly_window(hour=None):
    if hour is None:
        hour = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).hour
    return NIGHT_START_HOUR <= int(hour) < NIGHT_END_HOUR


def recommend_lane(kind, hour=None):
    k = str(kind or "").strip().lower()
    if k in HEAVY_KINDS:
        return "run_now" if is_nightly_window(hour) else "defer_to_nightly_02_05"
    return "run_now_light"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", default="light")
    ap.add_argument("--hour", type=int, default=None)
    a = ap.parse_args()
    h = a.hour if a.hour is not None else datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).hour
    print(json.dumps({
        "hour_kst": h,
        "nightly_window": is_nightly_window(h),
        "kind": a.kind,
        "decision": recommend_lane(a.kind, h),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
