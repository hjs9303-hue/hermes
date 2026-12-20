#!/usr/bin/env python3
# 261221 muse_4 무토큰: 백업 상태 일일 보고 (정상이어도 요약 1줄)
import pathlib, shutil, subprocess, sys, time
home = pathlib.Path.home()
def age_h(p):
    try: return (time.time() - p.stat().st_mtime) / 3600
    except OSError: return None
def main():
    parts = []
    for name, rel in [("GitHub", ".hermes/logs/github_backup.log"),
                      ("오프사이트", ".hermes/logs/offsite_backup.log"),
                      ("NAS스냅샷", ".hermes/logs/nas_snapshot.log"),
                      ("제미나이동기화", ".hermes/logs/gemini_box_sync.log")]:
        a = age_h(home / rel)
        parts.append(f"{name} {'기록없음' if a is None else f'{a:.0f}시간전'}")
    try:
        u = shutil.disk_usage("/mnt/nas_10tb"); parts.append(f"NAS {u.used/u.total:.0%}")
    except Exception: parts.append("NAS 확인불가")
    msg = "[백업 일일보고] " + " · ".join(parts)
    subprocess.run([sys.executable, str(home/".hermes/scripts/team_bus.py"),
                    "send", "#총괄", msg, "--from", "muse_4"], capture_output=True, timeout=60)
    print(msg)
if __name__ == "__main__": main()
