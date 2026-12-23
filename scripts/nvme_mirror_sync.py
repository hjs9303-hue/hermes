#!/usr/bin/env python3
"""261221-N100-NIGHT-NVME: EVENTS_LOG NVMe 정본 및 5분 미러 동기화."""
import os
import shutil
import time
from pathlib import Path

NVME_LOG = Path.home() / ".hermes/hot_cache/events.jsonl"
NAS_LOG = Path.home() / ".hermes/shared/bus/events.jsonl"
STATE = Path("/dev/shm/nvme_mirror_sync.json")

def sync_once() -> dict:
    if os.environ.get("NVME_MIRROR_V1", "1") == "0":
        return {"ok": True, "skipped": "NVME_MIRROR_V1=0"}
    NVME_LOG.parent.mkdir(parents=True, exist_ok=True)
    if not NVME_LOG.exists() and NAS_LOG.exists():
        shutil.copy2(NAS_LOG, NVME_LOG)
    if NVME_LOG.exists() and NAS_LOG.parent.exists():
        tmp = NAS_LOG.with_suffix(".jsonl.tmp")
        shutil.copy2(NVME_LOG, tmp)
        os.replace(tmp, NAS_LOG)
    return {"ok": True, "nvme_exists": NVME_LOG.exists(), "ts": int(time.time())}

if __name__ == "__main__":
    print(sync_once())
