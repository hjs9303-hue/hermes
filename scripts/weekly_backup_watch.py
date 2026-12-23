#!/usr/bin/env python3
"""주간 풀백업(2026-12-21 회차) NAS 전송 완료 감시: 종료 시 실측 후 총괄팀 공지."""
import os, subprocess, time
LOG = os.path.expanduser("~/.hermes/logs/weekly_backup_watch.log")
NAS_FILE = "/mnt/nas_10tb/hermes/99_시스템_운영_백업/3일_풀백업/full/hermes_full_20261221_082043.tar.gz"
LOCAL_LOG = os.path.expanduser("~/.hermes/logs/nas_backup_3day_local.log")
def log(m):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%F %T')} {m}\n")
def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120)
deadline = time.time() + 6 * 3600
state = "unknown"
while time.time() < deadline:
    r = run(["systemctl", "--user", "is-active", "hermes-weekly-backup.service"])
    state = (r.stdout or "").strip()
    if state not in ("activating", "active", "reloading"):
        break
    time.sleep(60)
else:
    state = "watch_timeout"
result = run(["systemctl", "--user", "show", "hermes-weekly-backup.service",
              "-p", "Result", "-p", "ExecMainStatus", "-p", "ExecMainExitTimestamp"]).stdout.replace("\n", " ")
nas_size = os.path.getsize(NAS_FILE) if os.path.exists(NAS_FILE) else -1
hash_ok = False
try:
    with open(LOCAL_LOG, encoding="utf-8", errors="ignore") as f:
        tail = f.read()[-20000:]
    hash_ok = "NAS 검증 + 해시 OK" in tail and "20261221_082043" in tail
except OSError:
    pass
ok = state == "inactive" and "Result=success" in result and nas_size > 0 and hash_ok
msg = (f"[주간 풀백업 전송 {'완료 확인' if ok else '미완/실패 확인'} muse_4] "
       f"service={state} {result.strip()} NAS파일={nas_size}바이트 해시로그={'OK' if hash_ok else '없음'} "
       f"(hermes_full_20261221_082043.tar.gz)")
log(msg)
run(["python3", os.path.expanduser("~/.hermes/scripts/team_bus.py"), "send", "#총괄", msg,
     "--from", "muse_4", "--kind", "info"])
print(msg)
