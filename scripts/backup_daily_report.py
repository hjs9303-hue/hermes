#!/usr/bin/env python3
# 261221 갈래C: 백업 실제 결과(성공/실패/건너뜀)를 읽어 보고, 용량 경고 포함, rc 확인
import datetime, gzip, pathlib, re, shutil, subprocess, sys
HOME = pathlib.Path.home()
def last_match(log, patterns):
    p = HOME / ".hermes/logs" / log
    lines = []
    # 261222 muse_4: 일일 회전으로 주간 잡 결과가 사라지지 않게
    # 261225: .1.gz 로 압축된 회전본도 읽는다(offsite 주간 로그가 gz 로만 남아 '기록없음'이었다)
    cands = sorted((HOME / ".hermes/logs").glob(p.name + ".*"),
                   key=lambda x: x.name, reverse=True)  # 오래된 회전본(.2.gz) → .1 순
    cands.append(p)  # 현재 로그가 가장 마지막
    for cand in cands:
        try:
            if str(cand).endswith(".gz"):
                with gzip.open(cand, "rt", errors="ignore") as fh:
                    lines += fh.read().splitlines()
            else:
                lines += cand.read_text(errors="ignore").splitlines()
        except OSError as _e:
            print(f"[silent-io] backup_daily_report read failed ({cand}): {_e}", file=sys.stderr)
    if not lines: return "기록없음"
    for l in reversed(lines):
        for pat, label in patterns:
            if re.search(pat, l):
                return f"{label} ({l.strip()[:60]})"
    return "결과줄 없음"
def write_status_latest():
    """261229 Day4-C: 흩어진 백업 상태 흔적 → 최신 성공 여부 4키 1장(backup_status_latest.json).
    원천: restic_drill_last.json(ok) · backup_restore_drill.json(last.ok) · hermes_4tb_backup.last(rc=0).
    롤백(1초): BACKUP_STATUS_LATEST_V1=0 → 아무 것도 쓰지 않음."""
    import json as _json, os as _os
    if _os.environ.get("BACKUP_STATUS_LATEST_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return None
    st = HOME / ".hermes" / "state"

    def _text(name):
        try:
            return (st / name).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return ""

    def _json_ok(name, *keys):
        try:
            v = _json.loads(_text(name))
            for k in keys:
                v = v.get(k) if isinstance(v, dict) else None
            return bool(v)
        except Exception:
            return False

    rc4 = None
    for line in _text("hermes_4tb_backup.last").splitlines():
        if line.strip().startswith("rc="):
            try:
                rc4 = int(line.split("=", 1)[1].strip())
            except ValueError:
                rc4 = None
    scattered = 0
    try:
        for e in st.iterdir():
            n = e.name.lower()
            if ("backup" in n
                    and e.name != "backup_status_latest.json"
                    and not e.name.startswith(".backup_status_latest")):
                scattered += 1
    except OSError:
        pass
    out = {"last_restic_ok": _json_ok("restic_drill_last.json", "ok"),
           "last_dr_pass": _json_ok("backup_restore_drill.json", "last", "ok"),
           "last_4tb_ok": rc4 == 0,
           "scattered_count": scattered}
    try:
        tmp = st / ".backup_status_latest.json.tmp"
        tmp.write_text(_json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        _os.replace(str(tmp), str(st / "backup_status_latest.json"))
    except Exception:
        pass
    return out

def main():
    try:
        write_status_latest()
    except Exception:
        pass
    parts = []
    parts.append("GitHub " + last_match("github_backup.log",
        [(r"pushed", "✅"), (r"skip unchanged", "✅변경없음"), (r"ABORT|FAIL", "❌")]))
    parts.append("오프사이트 " + last_match("offsite_backup.log",
        [(r"offsite ok", "✅"), (r"FAIL|Fatal", "❌")]))
    parts.append("NAS스냅샷 " + last_match("nas_snapshot.log",
        [(r"snapshot .* rc=0", "✅"), (r"rc=[1-9]|SKIP|FAIL", "❌")]))
    parts.append("restic공유 " + last_match("restic_backup_share.log",
        [(r"BACKUP OK", "✅"), (r"BACKUP FAIL|SKIP", "❌건너뜀/실패")]))
    parts.append("재시도 " + last_match("backup_orchestrator.log",
        [(r"all ok", "✅"), (r"FAIL", "❌")]))
    for name, path, limit in [("NAS10TB", "/mnt/nas_10tb", 0.80), ("NAS4TB", "/mnt/nas_4tb", 0.75)]:
        try:
            u = shutil.disk_usage(path); pct = u.used / u.total
            parts.append(f"{name} {pct:.0%}" + (" ⚠용량경고" if pct >= limit else ""))
        except Exception:
            parts.append(f"{name} 확인불가")
    msg = "[백업 일일보고] " + " · ".join(parts)
    print(msg)
    if "--no-send" in sys.argv:  # 단순화B: 아침 요약(morning_pipeline)에 통합
        return 0
    r = subprocess.run([sys.executable, str(HOME/".hermes/scripts/team_bus.py"),
                        "send", "#총괄", msg, "--from", "muse_4"],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        print(f"team_bus FAIL rc={r.returncode}"); return 1
    return 0
if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
