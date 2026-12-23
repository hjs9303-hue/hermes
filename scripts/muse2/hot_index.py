#!/usr/bin/env python3
"""Hot index: RAM copy only. Final truth stays in the work board (NAS queue)."""
import json, os, subprocess, time
Q = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
DATA = os.path.expanduser("~/.hermes/services/runtime/dashboard/data")
def count(p):
    try: return len(os.listdir(p))
    except Exception: return -1
summary = {
  "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
  "truth": "work_board_only_ram_is_copy",
  "queue_entries": {d: count(os.path.join(Q, d)) for d in ["대기","진행중","완료","보류","제안함"]},
  "hot_files": {},
}
for name in ["home_snapshot.json","latest.json","study_audio_list_cache.json"]:
    p = os.path.join(DATA, name)
    try:
        st = os.stat(p); summary["hot_files"][name] = {"bytes": st.st_size, "mtime": int(st.st_mtime)}
    except Exception:
        summary["hot_files"][name] = None
payload = json.dumps(summary, ensure_ascii=False)
with open("/dev/shm/muse2_hot_summary.json","w",encoding="utf-8") as f: f.write(payload)
subprocess.run(["redis-cli","SET","muse2:hot:summary",payload,"EX","600"], check=False, capture_output=True, timeout=60)
print(payload)
