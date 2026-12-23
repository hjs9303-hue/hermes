#!/usr/bin/env python3
"""폴더 보기 전환 조건(guard settled_before==0 연속30) 달성 시 1회 공지+증거."""
import json, subprocess, sys
from pathlib import Path
H=Path.home()/".hermes/state/queue_bypass_history.jsonl"
DONE=Path.home()/".hermes/state/folder_view_ready_announced"
if DONE.exists(): sys.exit(0)
lines=H.read_text(encoding="utf-8").splitlines()[-5:]
for line in reversed(lines):
    d=json.loads(line)
    if d.get("folder_view_ready"):
        msg=f"[270후속] 폴더 보기 전환 조건 달성: guard settled_before==0 연속 {d.get('zero_streak')}회 ({d.get('ts')}). 정상 전이 transient 제외, guard 개입 없이 거울 수렴 1시간 유지. 전환 판정 가능."
        subprocess.run([sys.executable,str(Path.home()/".hermes/scripts/team_bus.py"),"send","#총괄",msg,"--from","muse_4","--kind","wake"],check=False,timeout=60)
        ev=Path.home()/".hermes/local_queue/백로그_큐/증거/261219-270_폴더보기전환조건달성_20261222.md"
        ev.write_text("# 폴더 보기 전환 조건 달성\n\n- "+msg+"\n- 감시자: hermes-queue-mirror-watch.service (inotify 즉시 대조)\n- 관문: queue_transition.move_and_mirror/mirror_path 경유 패치\n",encoding="utf-8")
        DONE.write_text(d.get("ts",""),encoding="utf-8")
        print("ANNOUNCED",d.get("zero_streak"))
        break
else:
    print("not ready")
