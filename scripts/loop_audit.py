#!/usr/bin/env python3
"""
Loop Audit — detects inefficient loops in cron/session patterns.

Usage:
    python loop_audit.py [--dry-run] [--hours 24] [--threshold 5] [--apply]
"""

import argparse
import json
import os
import re
from datetime import datetime, timedelta
from collections import defaultdict


def parse_cron_log(path, hours):
    """Parse cron log for repeated job executions."""
    entries = []
    cutoff = datetime.now() - timedelta(hours=hours)
    if not os.path.exists(path):
        return entries
    with open(path, "r", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            m = re.search(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})", line)
            if m:
                try:
                    ts = datetime.fromisoformat(m.group(1).replace(" ", "T"))
                    if ts >= cutoff:
                        entries.append({"ts": ts, "line": line})
                except ValueError:
                    pass
    return entries


def parse_session_changes(path, hours):
    """Parse session_changes.json for repeated keywords."""
    entries = []
    cutoff = datetime.now() - timedelta(hours=hours)
    if not os.path.exists(path):
        return entries
    try:
        with open(path, "r", errors="ignore") as f:
            data = json.load(f)
        # Handle list or dict
        if isinstance(data, dict):
            data = data.get("changes", [])
        for item in data:
            if not isinstance(item, dict):
                continue
            ts_str = item.get("ts") or item.get("timestamp")
            if not ts_str:
                continue
            try:
                ts = datetime.fromisoformat(ts_str.replace(" ", "T"))
                if ts >= cutoff:
                    entries.append({"ts": ts, "keyword": item.get("keyword", "")})
            except ValueError:
                pass
    except (json.JSONDecodeError, OSError):
        pass
    return entries


def detect_loops(cron_entries, session_entries, threshold):
    """Detect loops based on repetition patterns."""
    loops = []

    # Cron loop detection
    cron_counts = defaultdict(int)
    for entry in cron_entries:
        m = re.search(r"job[:\s]+([A-Za-z0-9_-]+)", entry["line"], re.IGNORECASE)
        if m:
            job = m.group(1)
            cron_counts[job] += 1
    for job, count in cron_counts.items():
        if count >= threshold:
            loops.append({"type": "cron", "target": job, "count": count, "severity": "high"})

    # Session keyword loop detection
    kw_counts = defaultdict(int)
    for entry in session_entries:
        kw = entry.get("keyword", "").strip().lower()
        if kw:
            kw_counts[kw] += 1
    for kw, count in kw_counts.items():
        if count >= threshold:
            loops.append({"type": "keyword", "target": kw, "count": count, "severity": "medium"})

    return loops


def main():
    parser = argparse.ArgumentParser(description="Detect inefficient loops")
    parser.add_argument("--dry-run", action="store_true", default=True, help="Report only, no changes")
    parser.add_argument("--hours", type=int, default=24, help="Lookback window")
    parser.add_argument("--threshold", type=int, default=5, help="Repetition threshold")
    parser.add_argument("--apply", action="store_true", help="Apply automatic fixes")
    args = parser.parse_args()

    base = os.path.expanduser("~/.hermes/profiles/jiwoo_hermes_bot")
    cron_log = os.path.join(base, "logs", "cron.log")
    session_changes = os.path.join(base, "runtime", "current", "session_changes.json")

    cron_entries = parse_cron_log(cron_log, args.hours)
    session_entries = parse_session_changes(session_changes, args.hours)
    loops = detect_loops(cron_entries, session_entries, args.threshold)

    if not loops:
        print("루프 의심 패턴 없음.")
        return

    print(f"--- {len(loops)}개 루프 의심 패턴 발견 ---\n")
    for loop in loops:
        print(f"[{loop['severity'].upper()}] {loop['type']}: {loop['target']} ({loop['count']}회)")

    if args.apply:
        print("\n자동 수정은 현재 지원되지 않음. 수동 확인 필요.")
    else:
        print("\n--apply 를 추가하면 자동 수정을 시도합니다.")


if __name__ == "__main__":
    main()
