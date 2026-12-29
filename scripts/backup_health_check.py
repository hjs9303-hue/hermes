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
# 261229 알짜 코드팩 배선: restic_tri_state_parser (RESTIC_TRI_V1=0 롤백·fail-open)
try:
    _rt_dir = str(home / ".hermes/scripts/zr_modules")
    if _rt_dir not in sys.path:
        sys.path.insert(0, _rt_dir)
    import codepack_extra_bridge_v1 as _rt_bridge
    _rt_log = home / ".hermes/logs/restic_backup_share.log"
    _rt_txt = _rt_log.read_text(errors="ignore")[-20000:] if _rt_log.exists() else ""
    _rt_attempt = _rt_ok = None
    for _ln in _rt_txt.splitlines():
        if " START " in _ln:
            _rt_attempt = _ln.split(" START ", 1)[0].strip()
        elif "BACKUP OK" in _ln:
            _rt_ok = _ln.split(" BACKUP OK", 1)[0].strip()
    _rt_restore = None
    _rt_drill = home / ".hermes/state/restic_drill_last.json"
    if _rt_drill.exists():
        try:
            _rd = json.loads(_rt_drill.read_text(encoding="utf-8"))
            if _rd.get("ok"):
                _rt_restore = str(_rd.get("ts") or "").strip() or None
        except Exception:
            pass
    _rt = _rt_bridge.restic_tri_state({"last_ok_ts": _rt_ok, "last_attempt_ts": _rt_attempt, "last_restore_ok_ts": _rt_restore})
    if isinstance(_rt, dict) and not _rt.get("skipped"):
        if _rt.get("attempt_newer_than_ok"):
            problems.append("restic 마지막 시도가 성공보다 최신(백업 미확인)")
        elif not _rt.get("restore_verified"):
            problems.append("restic 복원 검증 기록 없음")
except Exception:
    pass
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
