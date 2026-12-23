#!/usr/bin/env python3
# 261221 갈래C: 단계별 오늘 기록에서 실패를 찾아 표시, team_bus rc 확인/재시도
import datetime, pathlib, re, subprocess, sys
HOME = pathlib.Path.home()
STAGES = [
    ("06:35 전 앱 검수", "full_app_qa.log"),
    ("08:40 백업 보고", "backup_daily_report.log"),
    ("08:50 실패 집계", "automation_failure_digest.log"),
    ("08:55 백업 검수", "backup_visibility_qa.log"),
    ("09:05 증거 지표(통합러너)", "evidence_metrics.log"),
    ("09:05 결정·설계 지표(통합러너)", "decision_design.log"),
    ("09:05 검수 표본", "evidence_sample.log"),
    ("09:07 자동조율", "auto_coord.log"),
    ("09:10 대기 점검", "wait_audit.log"),
    ("09:20 중복 병합", "dup_merge.log"),
    ("09:25 오래된 보고", "stale_report.log"),
]
FAIL_RE = re.compile(r"\bFAIL\w*\b|Traceback|rc=[1-9]|exit [1-9]|ABORT|Fatal|❌|⚠|미회복 [1-9]|실패 [1-9]|용량경고|확인불가", re.I)  # 261222 muse_4: 경고·미회복도 실패로 표시  # 제목의 실패 단어 오탐 제외
def stage_line(name, log, today):
    p = HOME / ".hermes/logs" / log
    try:
        mtime = datetime.datetime.fromtimestamp(p.stat().st_mtime)
        lines = [l.strip() for l in p.read_text(errors="ignore").splitlines() if l.strip()]
    except OSError:
        return f"- {name}: ⚠ 로그 없음"
    if not lines:
        return f"- {name}: ⚠ 오늘 기록 없음 (빈 로그)"  # 261222 muse_4: 빈 로그를 ✅로 위장 금지
    if mtime.date().isoformat() != today:
        return f"- {name}: ⚠ 오늘 기록 없음 (마지막 {mtime.date()})"
    # 오늘 날짜가 찍힌 줄 중 실패 표시를 찾는다 (마지막 줄만 보던 문제 수리)
    todays = [l for l in lines if today in l] or lines[-20:]
    fails = [l for l in todays if FAIL_RE.search(l)]
    last = lines[-1][:320] if lines else "(기록 없음)"  # 단순화B: 개별 보고 통합분 본문 보존
    if fails:
        return f"- {name}: ❌ 실패 {len(fails)}건 예) {fails[-1][:320]}"
    return f"- {name}: ✅ {last}"
def main():
    today = datetime.date.today().isoformat()
    parts = [f"[아침 요약 {today}] 무토큰 파이프라인 (개별 아침 보고 통합본)"]
    parts += [stage_line(n, l, today) for n, l in STAGES]
    msg = "\n".join(parts)
    print(msg)
    if "--send" in sys.argv:
        for i in range(3):
            r = subprocess.run([sys.executable, str(HOME/".hermes/scripts/team_bus.py"),
                                "send", "#총괄", msg, "--from", "muse_4"],
                               capture_output=True, text=True, timeout=60)
            if r.returncode == 0:
                print("team_bus sent ok"); return 0
            print(f"team_bus send FAIL rc={r.returncode} try={i} {r.stderr[:200]}")
        return 1
    return 0
if __name__ == "__main__":
    sys.exit(main())
