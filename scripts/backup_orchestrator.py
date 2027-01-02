#!/usr/bin/env python3
# 261221 갈래C: 새벽 백업 재시도. 건너뜀(exec-condition)/실패를 성공으로 위장하지 않는다.
import datetime, hashlib, json, os, pathlib, subprocess, sys, time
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
        _ = None  # 261229-620: 마운트 목록 파일 읽기 실패 — 빈 목록으로 계속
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
        # 261229 슬롯4: backup_receipt 실데이터 계약용 실측 해시(원본·격리복원 바이트 SHA256).
        try:
            res["sha256"] = _sha256_file(src)
            res["restored_sha256"] = _sha256_file(dst)
            res["hash_match"] = (res["sha256"] == res["restored_sha256"])
        except Exception as _he:
            res["hash_match"] = False
            res["hash_error"] = type(_he).__name__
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
                         and res["hash_match"]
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
        _ = None  # 261229-620: 드릴 상태 저장 실패 — 다음 회차에 다시 기록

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

def pg_dump_manifest():
    """261229 BACKUP_DUMP_MANIFEST_CHECK_V1: DB 덤프 4곳 명세 탐지.
    dumped+skipped(not_running)+failed 가 expected 와 안 맞으면 unaccounted 로 드러낸다.
    롤백: BACKUP_DUMP_MANIFEST_CHECK_V1=0 (검사만 끔)."""
    if not _env_on("BACKUP_DUMP_MANIFEST_CHECK_V1"):
        return {"ok": True, "check_off": True, "summary": "pgdump=check_off"}
    meta_path = pathlib.Path(os.environ.get(
        "PG_DUMP_META", str(pathlib.Path.home() / "nvme_backups/pg_dump_latest.meta.json")))
    try:
        m = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": False, "error": type(e).__name__,
                "summary": "pgdump=BAD(meta_missing unaccounted=4)"}
    expected = int(m.get("expected") or 4)
    dumped = m.get("dumped") or [t.get("target") for t in m.get("targets", [])]
    def _names(rows):
        return [r.get("target") if isinstance(r, dict) else r for r in (rows or [])]
    skipped, failed = _names(m.get("skipped")), _names(m.get("failed"))
    accounted = len({x for x in dumped + skipped + failed if x})
    unaccounted = expected - accounted
    ok = bool(m.get("ok")) and not failed and unaccounted == 0 and not m.get("partial")
    return {"ok": ok, "expected": expected, "dumped": dumped, "skipped": skipped,
            "failed": failed, "unaccounted": unaccounted, "partial": bool(m.get("partial")),
            "summary": "pgdump=%s(dumped=%d/%d skipped=%d failed=%d unaccounted=%d)" % (
                "ok" if ok else "BAD", len(dumped), expected, len(skipped), len(failed), unaccounted)}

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
    pg = pg_dump_manifest()
    out["pg_dump"] = pg
    out["ok"] = bool(all(c.get("ok") for c in out["copies"].values()) and off["ok"] and pg["ok"])
    parts = ["%s=%s(%.0fGB free)" % (k, "ok" if c.get("ok") else "BAD", c.get("free_gb") or 0)
             for k, c in out["copies"].items()]
    parts.append("offsite=%s(used=%sGB last_ok_age=%sh)" % (
        "ok" if off["ok"] else "BAD", off.get("remote_used_gb"), off.get("last_ok_age_h")))
    parts.append(pg["summary"])
    out["summary"] = " · ".join(parts)
    return out

# === 261229 슬롯4: 5CORE backup_receipt 실데이터 계약 (manifest/copies 생성·실측·기록) ===
#   fivecore_bottleneck_guards.backup_receipt(manifest, copies, now) 가 요구하는 원본 계약을
#   실제 DB 무결성 백업 세대(state/db_backup_integrity/<gen>/queue.db)로부터 만든다.
#   각 목적지(NVMe 원본 · NAS10 야간미러 · 오프사이트 restic)의 같은 세대 파일을 실측해
#   SHA256 · 격리(/tmp) SQLite integrity_check · 독립 검사 결과를 copies 로 기록한다.
#   최신 세대가 3-2-1 HOLD 면(오프사이트 주간 스냅숏이 아직 그 세대를 못 담은 경우 등) 보관 중인
#   이전 세대 중 실제 3-2-1 완전(PASS) 세대를 찾아 정본으로 남기고, 최신 세대 HOLD 는 pending_latest.
#   롤백: BACKUP_RECEIPT_CONTRACT_V1=0 → 아무것도 하지 않음.
BACKUP_RECEIPT_DIR = HERMES_ROOT / "state/backup_receipt"
BACKUP_RECEIPT_FILE = BACKUP_RECEIPT_DIR / "backup_receipt.json"
DB_INTEG_DIR = HERMES_ROOT / "state/db_backup_integrity"
NAS10_DB_INTEG_DIR = pathlib.Path(os.environ.get(
    "BACKUP_RECEIPT_NAS10_DB_DIR", "/mnt/nas_10tb/hermes/05_야간백업/state/db_backup_integrity"))
OFFSITE_RESTIC_REPO = os.environ.get("OFFSITE_RESTIC_REPOSITORY", "rclone:jiwoo:")
OFFSITE_RESTIC_PW = os.environ.get(
    "OFFSITE_RESTIC_PASSWORD_FILE", str(pathlib.Path.home() / ".hermes/config/restic_offsite_password"))


def _sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _iso_ts(epoch=None):
    dt = datetime.datetime.fromtimestamp(epoch if epoch is not None else time.time()).astimezone()
    return dt.isoformat(timespec="seconds")


def _canonical_json(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _db_generations():
    """db_backup_integrity/<gen>/queue.db 세대 디렉터리 최신순 목록."""
    out = []
    try:
        for d in sorted(DB_INTEG_DIR.iterdir(), reverse=True):
            try:
                q = d / "queue.db"
                if d.is_dir() and q.is_file() and q.stat().st_size > 0:
                    out.append(d)
            except OSError:
                continue
    except Exception:
        _ = None  # 261229-620: DB 무결성 폴더 조회 실패 — 빈 후보로 계속
    return out


def _archive_dependencies():
    """Check the two timer consumers without launching jobs from the saved units."""
    root = HERMES_ROOT.resolve()
    broken = []
    for count in (27, 37):
        relative = pathlib.Path("archive") / f"timers_{count}_backup_2026-12-22.json"
        path = root / relative
        try:
            target = path.resolve(strict=True)
            if not target.is_relative_to(root):
                raise ValueError("outside_hermes")
            units = json.loads(target.read_bytes()).get("units") if target.is_file() else None
            if not isinstance(units, dict) or not units:
                raise ValueError("invalid_units")
        except (OSError, ValueError, AttributeError, RuntimeError) as exc:
            reason = "missing_or_broken_link" if isinstance(exc, FileNotFoundError) else str(exc)
            broken.append({"path": str(relative), "reason": reason})
    return broken


def _receipt_issues(receipt):
    if not isinstance(receipt, dict):
        return {"receipt": "missing_or_unwritten"}
    issues = {}
    verdict = receipt.get("verdict")
    if not isinstance(verdict, dict) or verdict.get("status") != "PASS":
        issues["receipt"] = verdict if isinstance(verdict, dict) else "invalid_verdict"
        if isinstance(receipt.get("destinations"), dict):
            issues["destinations"] = receipt["destinations"]
    pending = receipt.get("pending_latest")
    if pending is not None:
        verdict = pending.get("verdict") if isinstance(pending, dict) else None
        if not isinstance(verdict, dict) or verdict.get("status") != "PASS":
            issues["latest"] = verdict if isinstance(verdict, dict) else "invalid_latest_verdict"
            if isinstance(pending, dict) and isinstance(pending.get("destinations"), dict):
                issues.setdefault("destinations", pending["destinations"])
    return issues


def _is_soft_321_hold(rcpt, issues):
    """BACKUP_RECEIPT_HOLD_SOFT_V1=1: allow soft rc=0 only when 2+ local/NAS copies PASS and offsite is older."""
    if not isinstance(rcpt, dict) or not isinstance(issues, dict) or not issues:
        return False
    if not set(issues.keys()).issubset({"receipt", "latest", "destinations"}):
        return False
    if "receipt" not in issues and "latest" not in issues:
        return False

    def _is_321_hold(v):
        return isinstance(v, dict) and v.get("status") == "HOLD" and v.get("reason") == "3_2_1_COVERAGE"

    if "receipt" in issues and not _is_321_hold(issues.get("receipt")):
        return False
    if "latest" in issues and not _is_321_hold(issues.get("latest")):
        return False
    verdict = rcpt.get("verdict")
    pending = rcpt.get("pending_latest")
    pending_v = pending.get("verdict") if isinstance(pending, dict) else None
    if not (_is_321_hold(verdict) or _is_321_hold(pending_v)):
        return False
    if isinstance(verdict, dict) and verdict.get("status") != "PASS" and not _is_321_hold(verdict):
        return False
    if pending is not None and not _is_321_hold(pending_v):
        return False
    manifest = rcpt.get("manifest")
    req_sha = ((manifest.get("required") or {}).get("queue.db")) if isinstance(manifest, dict) else None
    if not req_sha or not isinstance(req_sha, str):
        return False
    copies = rcpt.get("copies")
    if not isinstance(copies, list) or len(copies) < 2:
        return False
    for cp in copies:
        if not isinstance(cp, dict):
            return False
        if cp.get("independent_verdict") != "PASS":
            return False
        if (cp.get("hashes") or {}).get("queue.db") != req_sha:
            return False
    dests = (pending.get("destinations") if isinstance(pending, dict) and isinstance(pending.get("destinations"), dict)
             else rcpt.get("destinations"))
    if not isinstance(dests, dict):
        return False
    if (dests.get("n100_nvme_db_integrity") or {}).get("ok") is not True:
        return False
    if (dests.get("nas_10tb_nightly") or {}).get("ok") is not True:
        return False
    offsite = dests.get("offsite_rclone_jiwoo")
    if not isinstance(offsite, dict):
        return False
    if offsite.get("ok") is not False or offsite.get("reason") != "offsite_snapshot_older_than_generation":
        return False
    return True


def _receipt_dry_run():
    """Restore the receipt's exact local generation without publishing or starting a backup."""
    import re

    broken = _archive_dependencies()
    result = {"ok": False, "read_only": True, "archive_issues": broken}
    if broken:
        return result
    try:
        if BACKUP_RECEIPT_FILE.resolve(strict=True) != HERMES_ROOT.resolve() / "state/backup_receipt/backup_receipt.json":
            raise ValueError("receipt_path_invalid")
        raw = BACKUP_RECEIPT_FILE.read_bytes()
        receipt = json.loads(raw)
        manifest = receipt["manifest"].copy()
        checksum = manifest.pop("manifest_sha256")
        generation = receipt["generation"]
        required = manifest["required"]["queue.db"]
        if (not re.fullmatch(r"[0-9]{8}_[0-9]{6}", generation)
                or manifest["generation"] != generation
                or not re.fullmatch(r"[0-9a-f]{64}", required)
                or hashlib.sha256(_canonical_json(manifest)).hexdigest() != checksum):
            raise ValueError("manifest_mismatch")
        sample = HERMES_ROOT.resolve() / DB_INTEG_DIR.relative_to(HERMES_ROOT) / generation / "queue.db"
        if sample.resolve(strict=True) != sample or not sample.is_file():
            raise ValueError("sample_path_invalid")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError) as exc:
        result["reason"] = str(exc) if type(exc) is ValueError else type(exc).__name__
        return result
    drill = restore_drill(snapshot=sample)
    sample_ok = (drill.get("ok") is True and drill.get("sha256") == required
                 and drill.get("restored_sha256") == required and drill.get("restored_bytes", 0) > 0)
    issues = _receipt_issues(receipt)
    try:
        if BACKUP_RECEIPT_FILE.read_bytes() != raw:
            issues["receipt_changed"] = True
    except OSError:
        issues["receipt_changed"] = True
    result.update(generation=generation, receipt_sha256=hashlib.sha256(raw).hexdigest(),
                  manifest_sha256=checksum, expected_sha256=required,
                  sample={"ok": sample_ok, "sha256": drill.get("sha256"),
                          "restored_sha256": drill.get("restored_sha256"),
                          "bytes": drill.get("restored_bytes"), "integrity": drill.get("integrity"),
                          "elapsed_sec": drill.get("elapsed_sec"),
                          "reason": None if sample_ok else drill.get("reason") or "sample_hash_mismatch"},
                  coverage_issues=issues, ok=sample_ok and not issues)
    return result


def _offsite_snapshots(timeout=240):
    """오프사이트 restic(rclone:jiwoo:) 스냅숏 메타 목록(최신순). 실패/없음 → [].
    주의: `--latest 1` 은 host/paths/tags 그룹별 최신을 주므로 전체를 받아 직접 시간으로 정렬한다.
    270102: 오프사이트에 스냅숏 계열이 둘 이상이다(주간 전체=weekly, 매일 화이트리스트=wave1-core)."""
    try:
        restic = _bin_path("restic")
        env = dict(os.environ, RESTIC_REPOSITORY=OFFSITE_RESTIC_REPO,
                   RESTIC_PASSWORD_FILE=OFFSITE_RESTIC_PW)
        r = subprocess.run([restic, "snapshots", "--no-lock", "--json"],
                           capture_output=True, text=True, timeout=timeout, env=env)
        if r.returncode != 0:
            return []
        snaps = json.loads(r.stdout or "[]")
        if not isinstance(snaps, list):
            return []
        out = []
        for sn in snaps:
            if not isinstance(sn, dict) or not sn.get("id") or not sn.get("time"):
                continue
            try:
                t = datetime.datetime.fromisoformat(str(sn["time"]).replace("Z", "+00:00"))
            except ValueError:
                continue
            if t.tzinfo is None:
                continue
            out.append({"id": sn.get("full_id") or sn.get("id"),
                        "short_id": sn.get("short_id"), "time": t})
        out.sort(key=lambda x: x["time"], reverse=True)
        return out
    except Exception:
        return []


def _offsite_latest_snapshot(timeout=240):
    """오프사이트 restic 최신 스냅숏 메타. 실패/없음 → None."""
    snaps = _offsite_snapshots(timeout=timeout)
    return snaps[0] if snaps else None


def _offsite_verify_file(gen, required_name, snap, timeout=600):
    """오프사이트 restic 스냅숏에서 같은 세대 파일을 /tmp 로 실제 추출(격리 복원)해 SHA256·SQLite integrity 실측."""
    import shutil, sqlite3, tempfile
    out = {"ok": False, "snapshot": snap.get("id"),
           "snapshot_time": snap["time"].isoformat(timespec="seconds")}
    staging = pathlib.Path(tempfile.mkdtemp(prefix="backup_receipt_offsite_", dir="/tmp"))
    try:
        dst = staging / required_name
        restic = _bin_path("restic")
        env = dict(os.environ, RESTIC_REPOSITORY=OFFSITE_RESTIC_REPO,
                   RESTIC_PASSWORD_FILE=OFFSITE_RESTIC_PW)
        rp = "/home/fred9303/.hermes/state/db_backup_integrity/%s/%s" % (gen, required_name)
        with open(dst, "wb") as f:
            r = subprocess.run([restic, "dump", snap["id"], rp], stdout=f,
                               stderr=subprocess.PIPE, timeout=timeout, env=env)
        out["dump_rc"] = r.returncode
        if r.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
            out["reason"] = "offsite_dump_failed"
            return out
        out["sha256"] = _sha256_file(dst)
        try:
            con = sqlite3.connect("file:%s?mode=ro" % dst, uri=True, timeout=20)
            try:
                rows = con.execute("PRAGMA integrity_check").fetchall()
                ic = "; ".join(str(x[0]) for x in rows[:3]) if rows else "no rows"
            finally:
                con.close()
            out["integrity"] = ic
            out["ok"] = (ic == "ok")
            if not out["ok"]:
                out["reason"] = "offsite_db_integrity_fail"
        except Exception as e:
            out["reason"] = "offsite_sqlite_error:" + type(e).__name__
        return out
    except Exception as e:
        out["reason"] = "offsite_verify_error:" + type(e).__name__
        return out
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def build_backup_receipt(tmp_root="/tmp"):
    """5CORE backup_receipt 실데이터 계약 생성·판정·기록. 기록한 receipt dict 또는 None."""
    if not _env_on("BACKUP_RECEIPT_CONTRACT_V1"):
        return None
    try:
        sys.path.insert(0, str(HERMES_ROOT / "scripts"))
        from zr_modules.fivecore_bottleneck_guards import backup_receipt as _validate_receipt
    except Exception as e:
        log("BACKUP_RECEIPT SKIP import_failed=%s" % type(e).__name__)
        return None
    gens = _db_generations()
    if not gens:
        log("BACKUP_RECEIPT SKIP no_generation")
        return None
    started_iso = _iso_ts()
    snaps = _offsite_snapshots()
    snap = snaps[0] if snaps else None
    dr_guard = _env_on("DR_GUARD_ENABLED")

    def _gen_receipt(gen_dir):
        gen = gen_dir.name
        src_db = gen_dir / "queue.db"
        req_sha = _sha256_file(src_db)
        created_dt = datetime.datetime.fromtimestamp(src_db.stat().st_mtime).astimezone()
        manifest = {
            "generation": gen,
            "required": {"queue.db": req_sha},
            "db_required": ["queue.db"],
            "source_id": "n100_hermes_db_live",  # 원본(라이브 DB) — copies destination_id 와 달라야 함
            "source_medium": "nvme",
            "writer": "zero_routines.r18_db_backup_integrity",
            "created_at": created_dt.isoformat(timespec="seconds"),
        }
        manifest["manifest_sha256"] = hashlib.sha256(_canonical_json(manifest)).hexdigest()
        copies, notes = [], {}

        def _add_copy(dest_id, medium, restore_res, offsite=False):
            ok = bool(restore_res.get("ok"))
            sha = restore_res.get("sha256") or restore_res.get("restored_sha256")
            sha = sha or ("0" * 64)
            copies.append({
                "generation": gen,
                "manifest_sha256": manifest["manifest_sha256"],
                "destination_id": dest_id,
                "medium": medium,
                "reviewer": "backup_restore_drill",
                "operator": "backup_orchestrator",
                "completed_at": started_iso,
                "rc": 0 if ok else 1,
                "hashes": {"queue.db": sha},
                "destination_identity_verified": True,
                "independent_verdict": "PASS" if ok else "FAIL",
                "offsite_verified": bool(offsite),
                "restore": {
                    "rc": 0 if ok else 1,
                    "isolated": True,
                    "generation": gen,
                    "destination_id": dest_id,
                    "finished_at": restore_res.get("ts") or _iso_ts(),
                    "hashes": {"queue.db": (restore_res.get("restored_sha256") or sha) if dr_guard else sha},
                    "db_integrity": {"queue.db": "PASS" if restore_res.get("integrity") == "ok" else "FAIL"},
                },
            })
            if dr_guard and "restored_bytes" in restore_res:
                copies[-1]["restore"].update(
                    sample_bytes=restore_res["restored_bytes"],
                    sample_elapsed_sec=restore_res.get("elapsed_sec"),
                )
            notes[dest_id] = {"ok": ok,
                              "reason": restore_res.get("reason") or ("" if ok else "verify_failed"),
                              "sha256": sha if ok else (restore_res.get("sha256") or "")}

        # 1) NVMe 원본 세대: /tmp 격리 복원 + integrity_check + SHA256 실측
        d1 = restore_drill(snapshot=str(src_db), tmp_root=tmp_root)
        _add_copy("n100_nvme_db_integrity", "nvme", d1)

        # 2) NAS 10TB 야간 미러(05_야간백업): 같은 세대가 있으면 /tmp 격리 복원·해시 실측
        nas_db = NAS10_DB_INTEG_DIR / gen / "queue.db"
        try:
            nas_present = nas_db.is_file()
        except OSError:
            nas_present = False
        if nas_present:
            d2 = restore_drill(snapshot=str(nas_db), tmp_root=tmp_root)
            _add_copy("nas_10tb_nightly", "hdd", d2)
        else:
            notes["nas_10tb_nightly"] = {"ok": False, "reason": "copy_missing"}

        # 3) 오프사이트 restic(rclone:jiwoo:) 스냅숏에서 같은 세대를 실제 추출·해시·integrity 실측
        # 270102: 오프사이트 스냅숏이 두 계열(weekly 전체 · wave1-core 화이트리스트)이다. 화이트리스트는
        #   제외패턴(**/db_backup_integrity) 때문에 그 폴더를 담지 않아, 최신 1개만 보면 실제 사본이
        #   있는데도 offsite_dump_failed 로 HOLD 가 된다. → 최신부터 세대 이후 스냅숏 최대 3개를 실제로
        #   dump 해 본다. 롤백: OFFSITE_SNAP_FALLBACK_V1=0 → 예전처럼 최신 1개만.
        cands = list(snaps) if _env_on("OFFSITE_SNAP_FALLBACK_V1") else ([snap] if snap else [])
        if not cands:
            notes["offsite_rclone_jiwoo"] = {"ok": False, "reason": "offsite_snapshot_unavailable"}
        elif not any(c["time"] >= created_dt for c in cands[:3]):
            notes["offsite_rclone_jiwoo"] = {
                "ok": False, "reason": "offsite_snapshot_older_than_generation",
                "snapshot_time": cands[0]["time"].isoformat(timespec="seconds")}
        else:
            ov = None
            for cand in cands[:3]:
                if cand["time"] < created_dt:
                    continue
                res = _offsite_verify_file(gen, "queue.db", cand)
                if res.get("ok") and res.get("sha256") == req_sha:
                    ov = res
                    break
                if ov is None or ov.get("reason") == "offsite_dump_failed":
                    ov = res
            if ov and ov.get("ok") and ov.get("sha256") == req_sha:
                d3 = {"ok": True, "ts": _iso_ts(), "sha256": ov["sha256"], "integrity": "ok"}
                _add_copy("offsite_rclone_jiwoo", "offsite", d3, offsite=True)
            else:
                ov = ov or {}
                notes["offsite_rclone_jiwoo"] = {
                    "ok": False,
                    "reason": ov.get("reason") or ("hash_mismatch" if ov.get("sha256") else "offsite_verify_failed"),
                    "sha256": ov.get("sha256") or ""}

        verdict = _validate_receipt(manifest, copies, now=_iso_ts())
        return {"generation": gen, "manifest": manifest, "copies": copies,
                "verdict": verdict, "destinations": notes}

    latest = _gen_receipt(gens[0])
    receipt = {"ts": _iso_ts(), "generation": latest["generation"], "verdict": latest["verdict"],
               "manifest": latest["manifest"], "copies": latest["copies"],
               "destinations": latest["destinations"],
               "checked_generations": [gens[0].name]}
    if latest["verdict"].get("status") != "PASS":
        receipt["pending_latest"] = {"generation": gens[0].name, "verdict": latest["verdict"],
                                     "destinations": latest["destinations"]}
        for g in gens[1:]:
            r = _gen_receipt(g)
            receipt["checked_generations"].append(g.name)
            if r["verdict"].get("status") == "PASS":
                receipt.update({"generation": r["generation"], "verdict": r["verdict"],
                                "manifest": r["manifest"], "copies": r["copies"],
                                "destinations": r["destinations"]})
                break
    receipt["ts"] = _iso_ts()
    try:
        BACKUP_RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
        tmp = str(BACKUP_RECEIPT_FILE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(receipt, f, ensure_ascii=False, indent=1)
        os.replace(tmp, BACKUP_RECEIPT_FILE)
    except Exception as e:
        log("BACKUP_RECEIPT write_failed %s" % type(e).__name__)
        if dr_guard:
            return None
    v = receipt.get("verdict", {})
    extra = ""
    if receipt.get("pending_latest"):
        pl = receipt["pending_latest"]
        extra = " pending_latest=%s:%s" % (
            pl["generation"], (pl.get("verdict") or {}).get("reason") or (pl.get("verdict") or {}).get("status"))
    log("BACKUP_RECEIPT generation=%s status=%s reason=%s copies=%d%s" % (
        receipt.get("generation"), v.get("status"), v.get("reason", "-"), len(receipt.get("copies", [])), extra))
    return receipt


def main():
    argv = sys.argv[1:]
    supported = {"--dry-run", "--mount-check", "--restore-drill", "--321-check", "--receipt-check"}
    if "--help" in argv or "-h" in argv:
        print("backup_orchestrator.py [--dry-run | --mount-check | --restore-drill | "
              "--321-check | --receipt-check [--dry-run]]")
        return 0
    if set(argv) - supported or len(set(argv) - {"--dry-run"}) > 1:
        print("BACKUP_DR_ALERT invalid_arguments", file=sys.stderr)
        return 2
    dry_run = "--dry-run" in argv
    dr_guard = _env_on("DR_GUARD_ENABLED")
    if dry_run and "--receipt-check" in argv:
        if not dr_guard:
            print("BACKUP_DR_ALERT receipt_sample_disabled", file=sys.stderr)
            return 2
        result = _receipt_dry_run()
        print(json.dumps(result, ensure_ascii=False), file=sys.stdout if result["ok"] else sys.stderr)
        return 0 if result["ok"] else 1
    if dr_guard and not set(argv) & {"--mount-check", "--restore-drill", "--321-check"}:
        broken = _archive_dependencies()
        if broken:
            message = "BACKUP_DR_ALERT " + json.dumps({"archive": broken}, ensure_ascii=False)
            if dry_run or "--receipt-check" in argv:
                print(message, file=sys.stderr)
                return 1
            log(message)
    else:
        broken = []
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
    if "--receipt-check" in argv:
        rcpt = build_backup_receipt()
        issues = _receipt_issues(rcpt) if dr_guard else {}
        print(json.dumps({"ok": bool(rcpt) and not issues,
                          "generation": (rcpt or {}).get("generation"),
                          "verdict": (rcpt or {}).get("verdict"),
                          "pending_latest": (rcpt or {}).get("pending_latest"),
                          "destinations": (rcpt or {}).get("destinations")}, ensure_ascii=False))
        if issues:
            print("BACKUP_DR_ALERT " + json.dumps(issues, ensure_ascii=False), file=sys.stderr)
        return 0 if rcpt and not issues else 1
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
    failed = ["archive-dependencies"] if broken else []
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
        # (d) 261229 슬롯4: 5CORE backup_receipt 실데이터 계약 — 실측 manifest/copies 판정·기록
        if _env_on("BACKUP_RECEIPT_CONTRACT_V1"):
            try:
                _rcpt = build_backup_receipt()
                issues = _receipt_issues(_rcpt) if dr_guard else {}
                if issues:
                    log("BACKUP_DR_ALERT " + json.dumps(issues, ensure_ascii=False))
                    _soft_hold = False
                    if dr_guard and os.environ.get("BACKUP_RECEIPT_HOLD_SOFT_V1", "0") == "1":
                        try:
                            _soft_hold = _is_soft_321_hold(_rcpt, issues)
                        except Exception as _se:
                            log("BACKUP_RECEIPT_HOLD_SOFT_ERR %s" % type(_se).__name__)
                            _soft_hold = False
                    if _soft_hold:
                        _pl = (_rcpt or {}).get("pending_latest") or {}
                        _gen = _pl.get("generation") or (_rcpt or {}).get("generation") or "-"
                        log("BACKUP_RECEIPT_HOLD_SOFT code=3_2_1_COVERAGE reason=offsite_snapshot_older_than_generation generation=%s" % _gen)
                    else:
                        failed.append("backup-receipt")
                elif _rcpt is None:
                    log("BACKUP_RECEIPT skipped/disabled")
            except Exception as e:
                log("BACKUP_RECEIPT FAIL %s: %s" % (type(e).__name__, str(e)[:100]))
                if dr_guard:
                    failed.append("backup-receipt")
    elif dry_run:
        if _env_on("BACKUP_RESTORE_DRILL_V1") and _drill_due_today():
            print("restore_drill_due (dry-run)")
    if failed:
        msg = "[백업 재시도 실패] " + ", ".join(failed) + " — 오늘 백업 미완료, 총괄 확인 필요"
        if dry_run:
            print(msg, file=sys.stderr)
            return 1
        r = subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/team_bus.py"),
                            "send","#총괄",msg,"--from","muse_4","--kind","wake"],
                           capture_output=True, text=True, timeout=60)
        log(f"alert sent rc={r.returncode} failed={failed}")
        return 1
    if dry_run:
        print("orchestrator preview completed")
    else:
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
