#!/usr/bin/env python3
# Sync backlog queue index atomically into /dev/shm RAM cache with low CPU priority.
import json
import os
import time

BASE = "/home/fred9303/.hermes/local_queue/백로그_큐"
CACHE_DIR = "/dev/shm/n100_cache"
OUT_PATH = os.path.join(CACHE_DIR, "queue_index.json")
MAP_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도"

def main():
    t0 = time.monotonic()
    try:
        os.nice(15)
    except OSError:
        pass
    idx = {
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "updated_epoch": round(time.time(), 3),
        "schema_version": 2,
        "counts": {},
        "wait_files": [],
        "hold_files": [],
        "inprog": {},
        "proposal_count": 0,
    }
    for sub, key in [("대기", "wait_files"), ("보류", "hold_files")]:
        p = os.path.join(BASE, sub)
        fs = sorted(f for f in os.listdir(p) if f.endswith(".md")) if os.path.isdir(p) else []
        idx[key] = fs
        idx["counts"][sub] = len(fs)
    for sub in ("완료", "제안함", "보관"):
        p = os.path.join(BASE, sub)
        cnt = len([f for f in os.listdir(p) if f.endswith(".md")]) if os.path.isdir(p) else 0
        idx["counts"][sub] = cnt
    idx["proposal_count"] = idx["counts"].get("제안함", 0)
    in_p = os.path.join(BASE, "진행중")
    in_total = 0
    if os.path.isdir(in_p):
        for name in sorted(os.listdir(in_p)):
            dp = os.path.join(in_p, name)
            if os.path.isdir(dp):
                fs = sorted(f for f in os.listdir(dp) if f.endswith(".md"))
                if fs:
                    idx["inprog"][name] = fs
                    in_total += len(fs)
            elif name.endswith(".md"):
                idx["inprog"].setdefault("_root", []).append(name)
                in_total += 1
    idx["counts"]["진행중"] = in_total
    idx["research_maps"] = sorted(os.listdir(MAP_DIR)) if os.path.isdir(MAP_DIR) else []
    idx["build_ms"] = round((time.monotonic() - t0) * 1000, 2)
    os.makedirs(CACHE_DIR, exist_ok=True)
    tmp = OUT_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False)
    os.replace(tmp, OUT_PATH)

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import sys as _sys
    _args = _sys.argv[1:]
    _usage = "사용법: shm_index_sync.py  (무인자만 큐 색인 동기화 실행)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=_sys.stderr); raise SystemExit(2)
    main()
