#!/usr/bin/env python3
# 261220 muse_4: 새벽 백업 중 건너뛰어지거나 실패한 유닛을 부하 낮을 때 차례로 재실행
import os, subprocess, sys, time, pathlib
UNITS = ["hermes-4tb-backup", "hermes-dr-backup", "nvme-nas-backup",
         "restic-backup-share", "important-data-backup", "study-nas-backup"]
LOG = pathlib.Path.home() / ".hermes/logs/backup_orchestrator.log"
def log(m):
    with open(LOG, "a") as f: f.write(f"{time.strftime('%F %T')} {m}\n")
def load1():
    return os.getloadavg()[0]
def last_result(unit):
    out = subprocess.run(["systemctl", "--user", "show", unit + ".service",
                          "-p", "Result", "-p", "ExecMainStatus", "-p", "InactiveEnterTimestamp"],
                         capture_output=True, text=True).stdout
    return out.replace("\n", " ")
for unit in UNITS:
    info = last_result(unit)
    today = time.strftime("%a %Y-%m-%d")
    if "Result=success" in info and today in info:
        log(f"ok {unit}"); continue
    # 부하가 높으면 최대 20분 대기
    waited = 0
    while load1() > 6 and waited < 1200:
        time.sleep(60); waited += 60
    log(f"retry {unit} load={load1():.2f} prev[{info}]")
    r = subprocess.run(["systemctl", "--user", "start", unit + ".service"],
                       capture_output=True, text=True, timeout=3600)
    log(f"done {unit} rc={r.returncode} {last_result(unit)}")
print("orchestrator done")
