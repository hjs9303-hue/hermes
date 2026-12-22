#!/usr/bin/env python3
"""lane_metrics.py — 차선(긴급·구조개선 prio 0/1 vs 일반 prio>=2)별 대기·완료 지표 (261221-51).

총괄팀 조건부 찬성(2026-12-22 13:15) 범위: 상시 전용 작업자 예약 없이
'긴급·구조개선은 다음 빈자리 최우선 배정' + '차선별 대기·완료 지표 기록' 까지만.
이 모듈은 지표만 센다. 파일 이동·배정은 하지 않는다(읽기 전용, state 파일 하나만 쓴다).

쓰는 법:
  python3 lane_metrics.py            # 세고 state 파일에 기록, 요약 한 줄 출력
  python3 lane_metrics.py --print    # 기록 없이 JSON 출력
  python3 lane_metrics.py --root DIR # 다른 큐 루트(시험용)
"""
import argparse
import json
import os
import re
import tempfile
import time

ROOT_DEFAULT = "/home/fred9303/.hermes/local_queue/백로그_큐"
STATE_DEFAULT = os.path.expanduser("~/.hermes/state/lane_metrics.json")
URGENT_MAX = 1  # prio 0/1 = 긴급·구조개선 차선


def _head(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(4000)
    except OSError:
        return ""


def _prio(text):
    m = re.search(r"(?m)^prio:\s*\"?(\d+)", text or "")
    return int(m.group(1)) if m else 2


def _completed_ts(text, path):
    m = re.search(r"(?m)^completed_at:\s*\"?([0-9T:+\-]+)", text or "")
    if m:
        try:
            return time.mktime(time.strptime(m.group(1)[:19], "%Y-%m-%dT%H:%M:%S"))
        except Exception:
            pass
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def lane_of(prio):
    return "urgent" if int(prio) <= URGENT_MAX else "normal"


def collect(root, now=None):
    now = time.time() if now is None else float(now)
    lanes = {"urgent": {"wait": 0, "done_24h": 0}, "normal": {"wait": 0, "done_24h": 0}}
    wait_dir = os.path.join(root, "대기")
    if os.path.isdir(wait_dir):
        for name in os.listdir(wait_dir):
            if not name.endswith(".md") or ".bak" in name:
                continue
            p = os.path.join(wait_dir, name)
            lanes[lane_of(_prio(_head(p)))]["wait"] += 1
    done_dir = os.path.join(root, "완료")
    if os.path.isdir(done_dir):
        for sub in os.listdir(done_dir):
            sd = os.path.join(done_dir, sub)
            if not os.path.isdir(sd):
                continue
            for name in os.listdir(sd):
                if not name.endswith(".md") or ".bak" in name:
                    continue
                p = os.path.join(sd, name)
                try:
                    if os.path.getmtime(p) < now - 48 * 3600:
                        continue
                except OSError:
                    continue
                t = _completed_ts(_head(p), p)
                if t is not None and t >= now - 24 * 3600:
                    lanes[lane_of(_prio(_head(p)))]["done_24h"] += 1
    return {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "root": root,
        "urgent_max_prio": URGENT_MAX,
        "lanes": lanes,
        "wait_total": lanes["urgent"]["wait"] + lanes["normal"]["wait"],
        "done_24h_total": lanes["urgent"]["done_24h"] + lanes["normal"]["done_24h"],
    }


def write_state(d, path=STATE_DEFAULT):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".lane_metrics.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.environ.get("LANE_METRICS_ROOT", ROOT_DEFAULT))
    ap.add_argument("--state", default=os.environ.get("LANE_METRICS_STATE", STATE_DEFAULT))
    ap.add_argument("--print", dest="print_only", action="store_true")
    a = ap.parse_args(argv)
    d = collect(a.root)
    if not a.print_only:
        write_state(d, a.state)
        print("차선 지표 — 긴급·구조개선(prio<=%d) 대기 %d/완료24h %d · 일반 대기 %d/완료24h %d → %s" % (
            URGENT_MAX,
            d["lanes"]["urgent"]["wait"], d["lanes"]["urgent"]["done_24h"],
            d["lanes"]["normal"]["wait"], d["lanes"]["normal"]["done_24h"], a.state))
    else:
        print(json.dumps(d, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
