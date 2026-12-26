#!/usr/bin/env python3
# 261221 갈래C: 새벽 백업 재시도. 건너뜀(exec-condition)/실패를 성공으로 위장하지 않는다.
import datetime, json, os, pathlib, subprocess, sys, time
UNITS = ["hermes-4tb-backup", "hermes-dr-backup", "nvme-nas-backup",
         "restic-backup-share", "important-data-backup", "study-nas-backup",
         "invest-nas-backup", "auth-backup-encrypted"]  # BACKUP_MOD9_V1 (8 daily + 1 weekly = 9)
WEEKLY = "hermes-weekly-backup"  # Mon,Thu,Sun 03:30
HERMES_ROOT = pathlib.Path(os.environ.get("HERMES_HOME", str(pathlib.Path(__file__).resolve().parent.parent)))
LOG = HERMES_ROOT / "logs/backup_orchestrator.log"
HUB_RECEIPT = HERMES_ROOT / "state/receipts/hub_daily_backup.json"
def log(m):
    with open(LOG, "a") as f: f.write(f"{time.strftime('%F %T')} {m}\n")
    print(m)
def show(unit):
    out = subprocess.run(["systemctl","--user","show",unit+".service",
        "-p","Result","-p","ExecMainStatus","-p","InactiveEnterTimestamp"],
        capture_output=True, text=True, timeout=60).stdout
    d = dict(l.split("=",1) for l in out.splitlines() if "=" in l)
    return d
STAMP_DIR = HERMES_ROOT / "state/backup_orchestrator_done"

def _stamp_path(unit):
    return STAMP_DIR / (unit + ".date")

def _receipt_ok_today(unit):
    """새벽 정본 영수증(hub_daily_backup.json)에서 오늘 날짜 rc=0 성공 여부 확인 (BACKUP_ORCH_RECEIPT_V1=0 시 비활성)."""
    if os.environ.get("BACKUP_ORCH_RECEIPT_V1", "1") == "0":
        return False
    try:
        if not HUB_RECEIPT.exists():
            return False
        data = json.loads(HUB_RECEIPT.read_text(encoding="utf-8"))
        today_iso = datetime.date.today().isoformat()
        if not str(data.get("ts", "")).startswith(today_iso):
            return False
        for item in data.get("results", []):
            if item.get("name") == unit and item.get("rc") == 0:
                return True
    except Exception:
        pass
    return False

def ok_today(unit, dry_run=False):
    # 261225 keyring1: 이 유닛들은 InactiveEnterTimestamp 가 빈 문자열이라
    # systemd 시각으로는 "오늘 성공"을 영영 못 알아봤다 → 같은 날 8개 유닛을
    # 재실행(05:30·07:00 cron)해 51GB 적체. 성공하면 날짜 스탬프를 남기고,
    # 스탬프가 오늘이면 이미 끝난 것으로 본다.
    today = time.strftime("%a %Y-%m-%d")
    sp = _stamp_path(unit)
    try:
        if sp.exists() and sp.read_text(encoding="utf-8").strip() == today:
            return True
    except Exception:
        pass
    if _receipt_ok_today(unit):
        if not dry_run:
            mark_done_today(unit)
        return True
    d = show(unit)
    if d.get("Result") == "success" and today in d.get("InactiveEnterTimestamp",""):
        return True
    return False

def mark_done_today(unit):
    try:
        STAMP_DIR.mkdir(parents=True, exist_ok=True)
        _stamp_path(unit).write_text(time.strftime("%a %Y-%m-%d"), encoding="utf-8")
    except Exception:
        pass
def main():
    dry_run = "--dry-run" in sys.argv[1:]
    _bk_lf = None if dry_run else _acquire_backup_flock()
    wait_cap = int(os.environ.get("BACKUP_ORCH_WAIT_SEC", "180") or "180")
    if wait_cap <= 0:
        wait_cap = 1200
    units = list(UNITS)
    if datetime.date.today().weekday() in (0,3,6):  # Mon Thu Sun
        units.append(WEEKLY)
    failed = []
    for unit in units:
        if ok_today(unit, dry_run=dry_run):
            msg = f"ok {unit}" + (" (dry-run)" if dry_run else "")
            if dry_run:
                print(msg)
            else:
                log(msg)
            continue
        if dry_run:
            print(f"retry_needed {unit} (dry-run)")
            continue
        waited = 0
        while os.getloadavg()[1] > 15 and waited < wait_cap:  # 261224 GATEFIX: load5
            time.sleep(60); waited += 60
        log(f"retry {unit} load5={os.getloadavg()[1]:.2f} prev={show(unit)}")
        r = subprocess.run(["systemctl","--user","start",unit+".service"],
                           capture_output=True, text=True, timeout=7500)
        d = show(unit)
        if d.get("Result") == "success":
            mark_done_today(unit)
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
