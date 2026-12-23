#!/usr/bin/env python3
# 261220 muse_4: 백업 실패·건너뜀을 매일 아침 사내연락망으로 알린다
import json, pathlib, subprocess, sys
home = pathlib.Path.home()
problems = []
# systemd 타이머 실패 확인
out = subprocess.run(["systemctl", "--user", "list-units", "--failed", "--no-legend"],
                     capture_output=True, text=True, timeout=60).stdout
for line in out.splitlines():
    if "backup" in line:
        problems.append("실패한 백업 유닛: " + line.split()[0])
# restic 건너뜀
log = home / ".hermes/logs/restic_backup_share.log"
if log.exists() and "SKIP" in log.read_text(errors="ignore")[-500:]:
    problems.append("restic 백업이 부하로 건너뛰어짐")
# 깃허브 백업 최근 기록
gh = home / ".hermes/logs/github_backup.log"
if not gh.exists() or "ABORT" in gh.read_text(errors="ignore")[-500:]:
    problems.append("깃허브 백업 기록 없음/중단")
# 작업판 미러 상태
st = home / ".hermes/state/local_queue_mirror.json"
try:
    if not json.loads(st.read_text()).get("ok"):
        problems.append("작업판 NAS 미러 실패 상태")
except Exception:
    problems.append("작업판 미러 상태 파일 없음")

# NAS 용량 85% 초과 알림
import shutil
try:
    u = shutil.disk_usage("/mnt/nas_10tb")
    if u.used / u.total > 0.85:
        problems.append(f"NAS 용량 {u.used/u.total:.0%} 사용 중")
except Exception:
    pass
if problems:
    msg = "[백업 점검] " + " / ".join(problems)
    subprocess.run([sys.executable, str(home / ".hermes/scripts/team_bus.py"),
                    "send", "#긴급비상", msg, "--from", "muse_4"], capture_output=True, timeout=60)
    print(msg)
else:
    print("backup health ok")
