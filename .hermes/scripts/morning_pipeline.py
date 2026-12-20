#!/usr/bin/env python3
# 261221 muse_4: 아침 무토큰 파이프라인 결과를 하나의 요약으로 총괄팀에 연결
import json, pathlib, subprocess, sys, datetime
HOME = pathlib.Path.home()
STAGES = [
    ("08:40 백업 보고", "backup_daily_report.log"),
    ("09:00 증거 지표", "evidence_metrics.log"),
    ("09:02 결정·설계 지표", "decision_design.log"),
    ("09:05 검수 표본", "evidence_sample.log"),
    ("09:10 대기 점검", "wait_audit.log"),
    ("09:15 자동조율", "auto_coord.log"),
    ("09:20 중복 병합", "dup_merge.log"),
    ("09:25 오래된 보고", "stale_report.log"),
]
def last_line(p):
    try:
        lines = [l.strip() for l in p.read_text(errors="ignore").splitlines() if l.strip()]
        return lines[-1][:160] if lines else "(기록 없음)"
    except OSError:
        return "(로그 없음)"
def main():
    today = datetime.date.today().isoformat()
    parts = [f"[아침 요약 {today}] 무토큰 파이프라인"]
    for name, log in STAGES:
        p = HOME / ".hermes/logs" / log
        fresh = ""
        try:
            m = datetime.datetime.fromtimestamp(p.stat().st_mtime).date().isoformat()
            fresh = "" if m == today else f" (마지막 {m})"
        except OSError:
            pass
        parts.append(f"- {name}{fresh}: {last_line(p)}")
    for label, path in [("구조 지표", HOME/".hermes/state/structure_metrics.jsonl"),
                        ("조율 지표", HOME/".hermes/state/coord_metrics.jsonl")]:
        parts.append(f"- {label}: {last_line(path)[:200]}")
    msg = "\n".join(parts)
    print(msg)
    if "--send" in sys.argv:
        subprocess.run([sys.executable, str(HOME/".hermes/scripts/team_bus.py"),
                        "send", "#총괄", msg, "--from", "muse_4"],
                       timeout=60, check=False)
if __name__ == "__main__":
    main()
