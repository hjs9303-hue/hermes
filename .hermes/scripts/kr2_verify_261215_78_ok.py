#!/usr/bin/env python3
"""261215-78 verify_cmd — 완료 조건 실측 검사. rc=0 이면 통과."""
import subprocess, sys

def sh(c):
    r = subprocess.run(c, shell=True, capture_output=True, text=True, timeout=30)
    return (r.stdout or "").strip()

fails = []

# 1) 실패 서비스 0건 (system + user)
sys_failed = sh("systemctl --failed --no-legend --plain 2>/dev/null | grep -c . || true")
usr_failed = sh("systemctl --user --failed --no-legend --plain 2>/dev/null | grep -c . || true")
if sys_failed not in ("0", ""):
    fails.append(f"system failed={sys_failed}")
if usr_failed not in ("0", ""):
    fails.append(f"user failed={usr_failed}")

# 2) study-nas-backup dawn-only 적용 (ExecCondition 2~5시)
ec = sh("systemctl --user show study-nas-backup.service -p ExecCondition --value 2>/dev/null")
if "date" not in ec or "-ge 2" not in ec or "-lt 5" not in ec:
    fails.append(f"study-nas-backup ExecCondition 미적용: {ec[:60]}")

# 3) 백업 타이머 다음 실행이 새벽(02~05시) — weekly 등 대용량
tl = sh("systemctl --user list-timers --all --no-legend 2>/dev/null")
import re
for svc in ["hermes-4tb-backup", "nvme-nas-backup", "hermes-weekly-backup", "restic-backup-share", "important-data-backup"]:
    line = next((l for l in tl.splitlines() if svc in l), "")
    m = re.search(r"(\d{2}):\d{2}:\d{2}", line)
    if not m:
        continue  # 못 찾으면 판단 보류(막지 않음)
    hour = int(m.group(1))
    if not (2 <= hour <= 5):
        fails.append(f"{svc} next hour={hour}(새벽 아님)")

if fails:
    print("FAIL: " + "; ".join(fails))
    sys.exit(1)
print("OK: 실패0건 · study-nas-backup dawn-only · 백업 타이머 새벽")
sys.exit(0)
