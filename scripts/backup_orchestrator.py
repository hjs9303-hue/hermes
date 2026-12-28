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
def _unit_active_state(unit):
    """유닛 현재 활성 상태(active/activating/reloading/inactive/failed...). 실패 시 'unknown'."""
    try:
        r = subprocess.run(["systemctl","--user","is-active",unit+".service"],
                           capture_output=True, text=True, timeout=30)
        return (r.stdout or "").strip() or "unknown"
    except Exception:
        return "unknown"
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

GUARD_MARKER = HERMES_ROOT / "state/hermes_weekly_backup_done.json"

def _guard_marker_ok_today(unit):
    """261228: backup_single_flight_guard 성공 마커(당일 rc=0·verified_restore=true) 확인.
    허브 daily 직접 실행은 systemd InactiveEnterTimestamp 가 비어 orchestrator 가 성공을 못 보고
    같은 날 다시 시작(SIGTERM 재시작 고리)하던 문제 차단. 롤백: BACKUP_GUARD_MARKER_OK_V1=0"""
    if os.environ.get("BACKUP_GUARD_MARKER_OK_V1", "1") == "0":
        return False
    if unit != WEEKLY:
        return False
    try:
        if not GUARD_MARKER.exists():
            return False
        m = json.loads(GUARD_MARKER.read_text(encoding="utf-8"))
        return (m.get("date_kst") == time.strftime("%Y-%m-%d")
                and m.get("verified_restore") is True and m.get("rc") == 0)
    except Exception:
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
    if _guard_marker_ok_today(unit):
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

# === IDEA-3 (261227): duf 원리 — 백업 전 기대 마운트·파일시스템 분리 확인 ===
# 롤백: BACKUP_MOUNT_CHECK_V1=0 (기존 동작으로 복귀)
UNIT_MOUNTS = {
    "hermes-4tb-backup": ["/mnt/nas_10tb", "/mnt/nas_4tb"],
    "hermes-dr-backup": ["/mnt/nas_backup"],
    "nvme-nas-backup": ["/mnt/nas_10tb"],
    "restic-backup-share": ["/mnt/nas_10tb"],
    "important-data-backup": ["/mnt/nas_10tb"],
    "study-nas-backup": ["/mnt/nas_10tb"],
    "invest-nas-backup": ["/mnt/nas_10tb"],
    "auth-backup-encrypted": ["/mnt/nas_10tb"],
    "hermes-weekly-backup": ["/mnt/nas_10tb"],
}
MOUNT_MIN_FREE_BYTES = 1024 ** 3   # 1GiB 미만이면 이상
MOUNT_MIN_FREE_INODES = 1000       # inode 보고값이 있을 때만 검사(cifs 는 0)
DRILL_STATE = HERMES_ROOT / "state/backup_restore_drill.json"

def _env_on(name):
    return os.environ.get(name, "1").strip().lower() not in ("0", "false", "off", "no")

def _unescape_mount(s):
    import re
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), s)

def _proc_mounts(mounts_file="/proc/mounts"):
    rows = []
    try:
        with open(mounts_file, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 3:
                    rows.append({"dev": _unescape_mount(parts[0]), "mp": _unescape_mount(parts[1]),
                                 "fstype": parts[2]})
    except OSError:
        pass
    return rows

def _statvfs_guard(path, timeout=15):
    import signal
    def _to(signum, frame):
        raise TimeoutError("statvfs timeout")
    old = None
    try:
        old = signal.signal(signal.SIGALRM, _to)
        signal.alarm(timeout)
    except Exception:
        old = None
    try:
        return os.statvfs(path)
    finally:
        try:
            signal.alarm(0)
            if old is not None:
                signal.signal(signal.SIGALRM, old)
        except Exception:
            pass

def mount_check(path, mounts_file="/proc/mounts"):
    """duf 원리: 경로가 실제 별도 파일시스템 마운트인지 + 여유(bytes/inode) 확인."""
    info = {"path": path, "mounted": False, "ok": False, "reason": ""}
    try:
        p = os.path.realpath(path)
        if not os.path.exists(p):
            info["reason"] = "missing_path"
            return info
        is_m = bool(os.path.ismount(p) or os.path.ismount(path))
        info["ismount"] = is_m
        rows = _proc_mounts(mounts_file)
        hit = next((r for r in rows if os.path.realpath(r["mp"]) == p), None)
        if not hit:
            info["reason"] = "not_in_proc_mounts"
            return info
        info["dev"] = hit["dev"]
        info["fstype"] = hit["fstype"]
        root_dev = next((r["dev"] for r in rows if r["mp"] == "/"), None)
        info["root_dev"] = root_dev
        try:
            same_fs = (os.stat(p).st_dev == os.stat("/").st_dev)
        except OSError:
            same_fs = True
        info["same_fs_as_root"] = bool(same_fs)
        if not is_m or same_fs or (root_dev is not None and hit["dev"] == root_dev):
            info["reason"] = "not_separate_filesystem"
            return info
        if hit["fstype"] in ("", "auto", "overlay", "rootfs", "tmpfs"):
            info["reason"] = "bad_fstype:" + str(hit["fstype"])
            return info
        try:
            v = _statvfs_guard(p)
            free_bytes = v.f_bavail * v.f_frsize
            free_inodes = v.f_ffree if v.f_files > 0 else None
            info["free_bytes"] = free_bytes
            info["free_gb"] = round(free_bytes / 1024 ** 3, 1)
            info["free_inodes"] = free_inodes
            if free_bytes < MOUNT_MIN_FREE_BYTES:
                info["reason"] = "low_free_bytes"
                return info
            if free_inodes is not None and free_inodes < MOUNT_MIN_FREE_INODES:
                info["reason"] = "low_free_inodes"
                return info
        except Exception as e:
            info["reason"] = "statvfs_error:" + type(e).__name__
            return info
        info["mounted"] = True
        info["ok"] = True
        return info
    except Exception as e:
        info["reason"] = "error:" + type(e).__name__
        return info

def check_unit_mounts(units, unit_mounts=None, mounts_file="/proc/mounts"):
    """유닛별 기대 마운트 점검 → (blocked{unit:[path:reason]}, checks{path:info}, gate_on)."""
    um = UNIT_MOUNTS if unit_mounts is None else unit_mounts
    checks, blocked = {}, {}
    for u in units:
        for path in (um.get(u) or []):
            if path not in checks:
                checks[path] = mount_check(path, mounts_file=mounts_file)
            if not checks[path].get("ok"):
                blocked.setdefault(u, []).append(f"{path}:{checks[path].get('reason') or 'not_mounted'}")
    gate_on = _env_on("BACKUP_MOUNT_CHECK_V1")
    if not gate_on:
        return {}, checks, False
    return blocked, checks, True

# === IDEA-3 (261227): pgBackRest 원리 — 최신 정상 DB 스냅샷 /tmp 격리 복원 리허설 ===
# 롤백: BACKUP_RESTORE_DRILL_V1=0 (하루 1회, 성공 시 그날은 생략)
def _latest_db_snapshot():
    base = HERMES_ROOT / "state/db_backup_integrity"
    cands = []
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if not d.is_dir():
                continue
            for name in ("queue.db", "state.db"):
                p = d / name
                try:
                    if p.is_file() and p.stat().st_size > 0:
                        cands.append((d.name, p))
                        break
                except OSError:
                    pass
    if cands:
        cands.sort(key=lambda x: x[0])
        return cands[-1][1]
    fb = HERMES_ROOT / "state/queue_snapshot.db"
    try:
        if fb.is_file() and fb.stat().st_size > 0:
            return fb
    except OSError:
        pass
    return None

def restore_drill(snapshot=None, keep=False, tmp_root="/tmp"):
    """최신 DB 스냅샷을 /tmp 격리 경로에 실제 복원 → integrity_check + 스키마/행 수 + 권한(모드) 확인.
    운영 파일은 읽지도 쓰지도 않고, 임시 폴더는 검사 후 /tmp 안에서만 정리한다."""
    import shutil, sqlite3, stat, tempfile
    t0 = time.time()
    src = pathlib.Path(snapshot) if snapshot else _latest_db_snapshot()
    res = {"ok": False, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "snapshot": str(src) if src else None}
    if not src or not src.is_file():
        res["reason"] = "snapshot_not_found"
        return res
    staging = pathlib.Path(tempfile.mkdtemp(prefix="backup_restore_drill_", dir=tmp_root))
    res["staging"] = str(staging)
    try:
        dst = staging / src.name
        shutil.copy2(src, dst)
        st_src, st_dst = src.stat(), dst.stat()
        res["restored_bytes"] = st_dst.st_size
        res["size_match"] = (st_dst.st_size == st_src.st_size)
        res["mode"] = oct(stat.S_IMODE(st_dst.st_mode))
        res["mode_match"] = (stat.S_IMODE(st_dst.st_mode) == stat.S_IMODE(st_src.st_mode))
        res["readable"] = os.access(dst, os.R_OK)
        con = sqlite3.connect(f"file:{dst}?mode=ro", uri=True, timeout=20)
        try:
            rows = con.execute("PRAGMA integrity_check").fetchall()
            ic = "; ".join(str(r[0]) for r in rows[:3]) if rows else "no rows"
            res["integrity"] = ic
            tables = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()]
            res["tables"] = len(tables)
            res["schema_ok"] = len(tables) > 0
            counts = {}
            for t in tables[:40]:
                try:
                    q = 'SELECT COUNT(*) FROM "%s"' % str(t).replace('"', '""')
                    counts[t] = con.execute(q).fetchone()[0]
                except Exception:
                    counts[t] = None
            res["row_counts"] = counts
            res["rows_total"] = sum(v for v in counts.values() if isinstance(v, int))
            res["nonempty_tables"] = sum(1 for v in counts.values() if isinstance(v, int) and v > 0)
        finally:
            con.close()
        res["ok"] = bool(res["size_match"] and res["mode_match"] and res["readable"]
                         and res["integrity"] == "ok" and res["schema_ok"]
                         and res["nonempty_tables"] > 0)
        if not res["ok"]:
            res["reason"] = "drill_check_failed"
        return res
    except Exception as e:
        res["reason"] = "exception:%s:%s" % (type(e).__name__, str(e)[:120])
        return res
    finally:
        if not keep:
            shutil.rmtree(staging, ignore_errors=True)
            res["staging_removed"] = True
        res["elapsed_sec"] = round(time.time() - t0, 2)

def _drill_due_today():
    try:
        st = json.loads(DRILL_STATE.read_text(encoding="utf-8"))
        return str(st.get("date")) != time.strftime("%Y-%m-%d")
    except Exception:
        return True

def save_drill_state(res):
    try:
        DRILL_STATE.parent.mkdir(parents=True, exist_ok=True)
        try:
            out = json.loads(DRILL_STATE.read_text(encoding="utf-8"))
        except Exception:
            out = {}
        out["last"] = dict(res)
        if res.get("ok"):
            out["date"] = time.strftime("%Y-%m-%d")
        tmp = str(DRILL_STATE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        os.replace(tmp, DRILL_STATE)
    except Exception:
        pass

# === IDEA-3 (261227): 3-2-1 오프사이트 암호화 백업 상태 점검(읽기 전용) ===
# 롤백: BACKUP_321_CHECK_V1=0
def _bin_path(name):
    """systemd/cron PATH 에 없어도 ~/.local/bin 의 rclone·restic 을 찾는다."""
    import shutil
    p = shutil.which(name)
    if p:
        return p
    for cand in (str(pathlib.Path.home() / ".local/bin" / name),
                 "/usr/local/bin/" + name, "/usr/bin/" + name):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return name

def check_321():
    """3사본(local NVMe·NAS 4TB·NAS 10TB) · 2매체(NVMe·NAS HDD) · 1오프사이트(restic→rclone:jiwoo: 암호화)."""
    out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ok": False, "copies": {}, "offsite": {}}
    for label, p, need_mount in (("local_nvme", str(pathlib.Path.home() / "nvme_backups"), False),
                                 ("nas_4tb", "/mnt/nas_4tb", True),
                                 ("nas_10tb", "/mnt/nas_10tb", True)):
        c = {"path": p, "ok": False}
        try:
            c["exists"] = os.path.isdir(p)
            if need_mount:
                c["mounted"] = bool(os.path.ismount(p))
            v = _statvfs_guard(p)
            c["free_gb"] = round(v.f_bavail * v.f_frsize / 1024 ** 3, 1)
            c["ok"] = bool(c["exists"] and c.get("mounted", True) and c["free_gb"] > 1.0)
        except Exception as e:
            c["error"] = type(e).__name__
        out["copies"][label] = c
    off = {"remote": "jiwoo:", "transport": "restic -> rclone", "encrypted": True}
    rclone_bin = _bin_path("rclone")
    try:
        r = subprocess.run([rclone_bin, "listremotes"], capture_output=True, text=True, timeout=20)
        remotes = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
        off["rclone_remote_listed"] = "jiwoo:" in remotes
    except Exception as e:
        off["rclone_remote_listed"] = False
        off["listremotes_error"] = type(e).__name__
    try:
        r = subprocess.run([rclone_bin, "about", "jiwoo:", "--json"], capture_output=True, text=True, timeout=25)
        if r.returncode == 0:
            ab = json.loads(r.stdout or "{}")
            off["rclone_about_ok"] = True
            off["remote_total_gb"] = round(float(ab.get("total", 0)) / 1024 ** 3, 1)
            off["remote_used_gb"] = round(float(ab.get("used", 0)) / 1024 ** 3, 1)
            off["remote_free_gb"] = round(float(ab.get("free", 0)) / 1024 ** 3, 1)
        else:
            off["rclone_about_ok"] = False
            off["rclone_about_rc"] = r.returncode
    except Exception as e:
        off["rclone_about_ok"] = False
        off["rclone_about_error"] = type(e).__name__
    logp = HERMES_ROOT / "logs/offsite_backup.log"
    last_ok = None
    # 261228 BACKUP_321_ROTATE_V1: 현재 로그가 비었거나(회전 직후) 최근 ok 줄이 없으면
    # .1 → .2.gz → .3.gz … 최신 회전본까지 역순으로 읽어 마지막 "offsite ok" 를 찾는다.
    # (롤백: BACKUP_321_ROTATE_V1=0 → 종전처럼 현재 로그만 읽음)
    if _env_on("BACKUP_321_ROTATE_V1"):
        import gzip
        log_cands = []
        if logp.exists():
            log_cands.append((logp, False))
        rot1 = HERMES_ROOT / "logs/offsite_backup.log.1"
        if rot1.exists():
            log_cands.append((rot1, False))
        def _rot_idx(p):
            mid = p.name[len("offsite_backup.log."):].split(".")[0]
            return int(mid) if mid.isdigit() else 10 ** 6
        for gz in sorted((HERMES_ROOT / "logs").glob("offsite_backup.log.*.gz"), key=_rot_idx):
            log_cands.append((gz, True))
    else:
        log_cands = [(logp, False)] if logp.exists() else []
    for cand, is_gz in log_cands:
        try:
            if is_gz:
                with gzip.open(cand, "rt", encoding="utf-8", errors="ignore") as f:
                    tail = f.read().splitlines()
            else:
                with open(cand, "rb") as f:
                    size = cand.stat().st_size
                    if size > 65536:
                        f.seek(-65536, os.SEEK_END)
                    tail = f.read().decode("utf-8", errors="ignore").splitlines()
            for line in reversed(tail):
                if "offsite ok" in line:
                    last_ok = line.strip().split(" offsite ok")[0].strip()
                    break
            if last_ok:
                break
        except Exception:
            continue
    off["last_ok_ts"] = last_ok
    off["last_ok_age_h"] = None
    off["recent_ok"] = False
    if last_ok:
        try:
            dt = datetime.datetime.strptime(last_ok, "%Y-%m-%dT%H:%M:%S%z")
            age_h = (datetime.datetime.now(dt.tzinfo) - dt).total_seconds() / 3600.0
            off["last_ok_age_h"] = round(age_h, 1)
            off["recent_ok"] = age_h <= 8 * 24
        except Exception:
            off["recent_ok"] = False
    off["ok"] = bool(off.get("rclone_remote_listed") and off.get("rclone_about_ok") and off.get("recent_ok"))
    out["offsite"] = off
    out["ok"] = bool(all(c.get("ok") for c in out["copies"].values()) and off["ok"])
    parts = ["%s=%s(%.0fGB free)" % (k, "ok" if c.get("ok") else "BAD", c.get("free_gb") or 0)
             for k, c in out["copies"].items()]
    parts.append("offsite=%s(used=%sGB last_ok_age=%sh)" % (
        "ok" if off["ok"] else "BAD", off.get("remote_used_gb"), off.get("last_ok_age_h")))
    out["summary"] = " · ".join(parts)
    return out

def main():
    argv = sys.argv[1:]
    if "--mount-check" in argv:
        checks = {p: mount_check(p) for p in sorted({x for ps in UNIT_MOUNTS.values() for x in ps})}
        ok = all(c.get("ok") for c in checks.values())
        print(json.dumps({"ok": ok, "gate": _env_on("BACKUP_MOUNT_CHECK_V1"), "mounts": checks},
                         ensure_ascii=False))
        return 0 if ok else 1
    if "--restore-drill" in argv:
        dres = restore_drill()
        print(json.dumps(dres, ensure_ascii=False))
        return 0 if dres.get("ok") else 1
    if "--321-check" in argv:
        r321 = check_321()
        print(json.dumps(r321, ensure_ascii=False))
        return 0 if r321.get("ok") else 1
    dry_run = "--dry-run" in argv
    _bk_lf = None if dry_run else _acquire_backup_flock()
    wait_cap = int(os.environ.get("BACKUP_ORCH_WAIT_SEC", "180") or "180")
    if wait_cap <= 0:
        wait_cap = 1200
    units = list(UNITS)
    if datetime.date.today().weekday() in (0,3,6):  # Mon Thu Sun
        units.append(WEEKLY)
    blocked_mounts, mount_checks, mount_gate_on = check_unit_mounts(units)
    if blocked_mounts:
        m = "BACKUP_MOUNT_MISMATCH summary blocked=%s" % json.dumps(blocked_mounts, ensure_ascii=False)
        if dry_run:
            print(m + " (dry-run)")
        else:
            log(m)
    failed = []
    for unit in units:
        if ok_today(unit, dry_run=dry_run):
            msg = f"ok {unit}" + (" (dry-run)" if dry_run else "")
            if dry_run:
                print(msg)
            else:
                log(msg)
            continue
        if mount_gate_on and unit in blocked_mounts:
            m = (f"BACKUP_MOUNT_MISMATCH {unit} " + "; ".join(blocked_mounts[unit])
                 + " — 기대 마운트 아님(로컬 루트 가짜 백업 차단)")
            if dry_run:
                print(m + " (dry-run)")
            else:
                log(m)
                failed.append(unit)
            continue
        if dry_run:
            print(f"retry_needed {unit} (dry-run)")
            continue
        # 261228 P0: 이미 active/activating/reloading 인 유닛에 start 를 다시 걸면
        # 26GB 풀백업이 SIGTERM 후 재시작되는 고리 → 실행 중이면 안전 스킵.
        # 롤백: BACKUP_ORCH_SKIP_ACTIVE_V1=0
        if _env_on("BACKUP_ORCH_SKIP_ACTIVE_V1"):
            _ast = _unit_active_state(unit)
            if _ast in ("active", "activating", "reloading"):
                log(f"skip_active {unit} state={_ast} (이미 실행 중 — 중복 시작 차단)")
                continue
        waited = 0
        import load_gate as _lg_bo
        while float(_lg_bo.check(persist=False).get("load1") or 0.0) > 15 and waited < wait_cap:  # 261227 load_gate 정본
            time.sleep(60); waited += 60
        _l5 = float(_lg_bo.check(persist=False).get("load1") or 0.0)
        log(f"retry {unit} load5={_l5:.2f} prev={show(unit)}")
        r = subprocess.run(["systemctl","--user","start",unit+".service"],
                           capture_output=True, text=True, timeout=7500)
        d = show(unit)
        _done_ok = (d.get("Result") == "success")
        if _env_on("BACKUP_DONE_STRICT_V1"):
            # 261228: systemctl start rc!=0 이거나 ExecMainStatus!=0 이면 옛 Result=success 를 읽고도
            # 성공 스탬프를 찍던 거짓 성공 차단. (롤백: BACKUP_DONE_STRICT_V1=0)
            _done_ok = _done_ok and (r.returncode == 0) and (str(d.get("ExecMainStatus", "")) == "0")
        if _done_ok:
            mark_done_today(unit)
            log(f"done {unit} rc={r.returncode} Result=success ExecMainStatus={d.get('ExecMainStatus')}")
        elif str(d.get("ExecMainStatus", "")) == "75" and os.environ.get("BACKUP_MOD9_V1", "1") != "0":
            log(f"skip_lock(75) {unit} rc={r.returncode} Result={d.get('Result')} (잠금 대기 초과 — 오탐 경보 제외)")
        else:
            # exec-condition(건너뜀) 포함 전부 실패로 기록
            log(f"FAIL {unit} rc={r.returncode} Result={d.get('Result')} "
                f"ExecMainStatus={d.get('ExecMainStatus')} (건너뜀/실패는 성공 아님)")
            failed.append(unit)
    if not dry_run:
        # (b) pgBackRest 원리: 하루 1회 DB 격리 복원 리허설
        if _env_on("BACKUP_RESTORE_DRILL_V1") and _drill_due_today():
            dres = restore_drill()
            save_drill_state(dres)
            if dres.get("ok"):
                log("RESTORE_DRILL ok snapshot=%s integrity=%s tables=%s rows=%s %ss" % (
                    pathlib.Path(str(dres.get("snapshot"))).name, dres.get("integrity"),
                    dres.get("tables"), dres.get("rows_total"), dres.get("elapsed_sec")))
            else:
                log("RESTORE_DRILL FAIL reason=%s snapshot=%s" % (dres.get("reason"), dres.get("snapshot")))
                failed.append("restore-drill")
        # (c) 3-2-1 오프사이트 암호화 백업 상태 점검(읽기 전용)
        if _env_on("BACKUP_321_CHECK_V1"):
            try:
                r321 = check_321()
                log("321_CHECK ok=%s %s" % (r321.get("ok"), r321.get("summary")))
                if not r321.get("ok"):
                    failed.append("3-2-1")
            except Exception as e:
                log("321_CHECK FAIL %s: %s" % (type(e).__name__, str(e)[:80]))
                failed.append("3-2-1")
    elif dry_run:
        if _env_on("BACKUP_RESTORE_DRILL_V1") and _drill_due_today():
            print("restore_drill_due (dry-run)")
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
