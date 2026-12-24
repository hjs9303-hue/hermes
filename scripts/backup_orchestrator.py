#!/usr/bin/env python3
# 261221 갈래C: 새벽 백업 재시도. 건너뜀(exec-condition)/실패를 성공으로 위장하지 않는다.
import datetime, os, pathlib, subprocess, sys, time
UNITS = ["hermes-4tb-backup", "hermes-dr-backup", "nvme-nas-backup",
         "restic-backup-share", "important-data-backup", "study-nas-backup",
         "invest-nas-backup", "auth-backup-encrypted"]  # BACKUP_MOD9_V1 (8 daily + 1 weekly = 9)
WEEKLY = "hermes-weekly-backup"  # Mon,Thu,Sun 03:30
LOG = pathlib.Path.home() / ".hermes/logs/backup_orchestrator.log"
def log(m):
    with open(LOG, "a") as f: f.write(f"{time.strftime('%F %T')} {m}\n")
    print(m)
def show(unit):
    out = subprocess.run(["systemctl","--user","show",unit+".service",
        "-p","Result","-p","ExecMainStatus","-p","InactiveEnterTimestamp"],
        capture_output=True, text=True, timeout=60).stdout
    d = dict(l.split("=",1) for l in out.splitlines() if "=" in l)
    return d
def ok_today(unit):
    d = show(unit)
    today = time.strftime("%a %Y-%m-%d")
    return d.get("Result") == "success" and today in d.get("InactiveEnterTimestamp","")
def main():
    _bk_lf = _acquire_backup_flock()
    units = list(UNITS)
    if datetime.date.today().weekday() in (0,3,6):  # Mon Thu Sun
        units.append(WEEKLY)
    failed = []
    for unit in units:
        if ok_today(unit):
            log(f"ok {unit}"); continue
        waited = 0
        while os.getloadavg()[1] > 15 and waited < 1200:  # 261224 GATEFIX: load5
            time.sleep(60); waited += 60
        log(f"retry {unit} load5={os.getloadavg()[1]:.2f} prev={show(unit)}")
        r = subprocess.run(["systemctl","--user","start",unit+".service"],
                           capture_output=True, text=True, timeout=7500)
        d = show(unit)
        if d.get("Result") == "success":
            log(f"done {unit} rc={r.returncode} Result=success")
        elif str(d.get("ExecMainStatus", "")) == "75" and os.environ.get("BACKUP_MOD9_V1", "1") != "0":
            log(f"skip_lock(75) {unit} rc={r.returncode} Result={d.get('Result')} (잠금 대기 초과 — 오탐 경보 제외)")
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

# === BACKUP_FLOCK_V1 (롤백: BACKUP_FLOCK_V1=0) ===
def _acquire_backup_flock():
    import fcntl, os, pathlib
    if os.environ.get('BACKUP_FLOCK_V1', '1') == '0':
        return None
    lp = pathlib.Path.home() / '.hermes/state/backup_orchestrator.lock'
    lp.parent.mkdir(parents=True, exist_ok=True)
    f = open(lp, 'a+')
    try:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return f
    except BlockingIOError:
        f.close()
        print('[flock] another backup_orchestrator is already running; exit 75')
        raise SystemExit(75)

if __name__ == "__main__":
    sys.exit(main())
