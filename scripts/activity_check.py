#!/usr/bin/env python3
"""진행중 티켓 실활동 점검기 (0원).
시간만으로 회수하지 않기 위해, 티켓 파일 수정 시각과 본문 진행 기록의
최근 시각을 보고 '실활동 있음 / 조용함'으로 나눈다. 회수 실행은 하지 않는다.
사용: activity_check.py [조용함기준분=30]
"""
import os, re, sys, glob, time
from datetime import datetime

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
TS = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})")


def last_activity(path):
    text = open(path, encoding="utf-8", errors="ignore").read()
    # 진행 기록 아래 시각만 본다. 미래 날짜(재개일 등)와 머리말 시각은 제외.
    section = text.split("진행 기록", 1)[-1] if "진행 기록" in text else ""
    now = time.time()
    times = []
    for d, t in TS.findall(section):
        try:
            ts = datetime.fromisoformat(f"{d}T{t}").timestamp()
        except Exception:
            continue
        if ts <= now + 300:
            times.append(ts)
    return max(times) if times else 0


def main():
    limit_min = int(sys.argv[1]) if len(sys.argv) > 1 else 30
    now = time.time()
    active, quiet = [], []
    for path in glob.glob(os.path.join(QUEUE, "진행중", "*", "*.md")):
        owner = os.path.basename(os.path.dirname(path))
        idle_min = int((now - last_activity(path)) / 60)
        row = (idle_min, owner, os.path.basename(path)[:60])
        (quiet if idle_min >= limit_min else active).append(row)
    print(f"진행중 {len(active)+len(quiet)}건 · 실활동 있음 {len(active)}건 · {limit_min}분 넘게 조용함 {len(quiet)}건")
    for idle, owner, name in sorted(quiet, reverse=True):
        label = "진행 기록 없음" if idle > 100000 else f"조용함 {idle}분"
        print(f"{label} · {owner} · {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
