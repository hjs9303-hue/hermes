#!/usr/bin/env python3
# 261221 갈래C: 새벽 백업 재시도. 건너뜀(exec-condition)/실패를 성공으로 위장하지 않는다.
import datetime, os, pathlib, subprocess, sys, time
UNITS = ["hermes-4tb-backup", "hermes-dr-backup", "nvme-nas-backup",
         "restic-backup-share", "important-data-backup", "study-nas-backup"]
WEEKLY = "hermes-weekly-backup"  # Mon,Thu,Sun 03:30
LOG = pathlib.Path.home() / ".hermes/logs/backup_orchestrator.log"
def log(m):
    with open(LOG, "a") as f: f.write(f"{time.strftime('%F %T')} {m}\n")
    print(m)
def show(unit):
    out = subprocess.run(["systemctl","--user","show",unit+".service",
        "-p","Result","-p","ExecMainStatus","-p","InactiveEnterTimestamp"],
        capture_output=True, text=True).stdout
    d = dict(l.split("=",1) for l in out.splitlines() if "=" in l)
    return d
def ok_today(unit):
    d = show(unit)
    today = time.strftime("%a %Y-%m-%d")
    return d.get("Result") == "success" and today in d.get("InactiveEnterTimestamp","")
def main():
    units = list(UNITS)
    if datetime.date.today().weekday() in (0,3,6):  # Mon Thu Sun
        units.append(WEEKLY)
    failed = []
    for unit in units:
        if ok_today(unit):
            log(f"ok {unit}"); continue
        waited = 0
        while os.getloadavg()[0] > 12 and waited < 1200:
            time.sleep(60); waited += 60
        log(f"retry {unit} load={os.getloadavg()[0]:.2f} prev={show(unit)}")
        r = subprocess.run(["systemctl","--user","start",unit+".service"],
                           capture_output=True, text=True, timeout=3600)
        d = show(unit)
        if d.get("Result") == "success":
            log(f"done {unit} rc={r.returncode} Result=success")
        else:
            # exec-condition(건너뜀) 포함 전부 실패로 기록
            log(f"FAIL {unit} rc={r.returncode} Result={d.get('Result')} "
                f"ExecMainStatus={d.get('ExecMainStatus')} (건너뜀/실패는 성공 아님)")
            failed.append(unit)
    if failed:
        msg = "[백업 재시도 실패] " + ", ".join(failed) + " — 오늘 백업 미완료, 총괄 확인 필요"
        r = subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/team_bus.py"),
                            "send","#총괄",msg,"--from","muse_4","--kind","wake"],
                           capture_output=True, text=True, timeout=60)
        log(f"alert sent rc={r.returncode} failed={failed}")
        return 1
    log("orchestrator done all ok")
    return 0
if __name__ == "__main__":
    sys.exit(main())
