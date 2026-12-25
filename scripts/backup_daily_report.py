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
        except OSError:
            pass
    if not lines: return "기록없음"
    for l in reversed(lines):
        for pat, label in patterns:
            if re.search(pat, l):
                return f"{label} ({l.strip()[:60]})"
    return "결과줄 없음"
def main():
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
