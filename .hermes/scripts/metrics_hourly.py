#!/usr/bin/env python3
"""시간당 지표 통합 러너 (단순화B, 2026-12-21 무토큰).

기존 시간당 5중 cron + 아침 지표 알림 2건을 하나로 합쳤다. 실행 순서와
각 스크립트의 로그 파일·상태 파일은 기존 그대로 보존한다(기능 손실 없음):
  evidence_metrics -> decision_design_metrics -> gemini_classification_refresh
  -> artifact_registry(앞의 설계·분류 결과를 읽음) -> metrics_canon check --alert
09시 실행분은 evidence/decision에 --alert를 붙이고(기존 09:00/09:02 알림 대체)
아침 요약이 읽는 evidence_metrics.log/decision_design.log에도 기록한다.
사용: metrics_hourly.py [--alert] [--dry-run]
"""
import argparse, fcntl, os, pathlib, subprocess, sys, time
HOME = pathlib.Path.home()
SCRIPTS = HOME / ".hermes/scripts"
LOGS = HOME / ".hermes/logs"
# (이름, 인자, 로그파일, 아침로그파일 또는 None, 경고rc허용)
JOBS = [
    ("evidence_metrics", [], "evidence_metrics_hourly.log", "evidence_metrics.log", False),
    ("decision_design_metrics", [], "decision_design_hourly.log", "decision_design.log", False),
    ("gemini_classification_refresh", [], "gemini_classification_refresh.log", None, False),
    ("artifact_registry", [], "artifact_registry.log", None, False),
    ("metrics_canon", ["check", "--alert"], "metrics_canon.log", None, True),
]

def main():
    ap = argparse.ArgumentParser(description="시간당 지표 통합 러너 (무인자=cron 본작업)")
    ap.add_argument("--alert", action="store_true", help="증거·결정 지표 알림 강제(기본: 09시에 자동)")
    ap.add_argument("--dry-run", action="store_true", help="실행 목록만 출력")
    args = ap.parse_args()
    alert = args.alert or time.localtime().tm_hour == 9
    if args.dry_run:
        for name, extra, log, mlog, _ in JOBS:
            a = extra + (["--alert"] if alert and name in ("evidence_metrics", "decision_design_metrics") else [])
            print(f"준비됨 {name} {' '.join(a)} -> logs/{log}" + (f" + logs/{mlog}" if alert and mlog else ""))
        return 0
    lock = open("/tmp/metrics_hourly.flock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"{time.strftime('%F %T')} metrics_hourly 이미 실행 중이라 건너뜀")
        return 0
    env = dict(os.environ, HERMES_HOME=str(HOME / ".hermes"))
    LOGS.mkdir(parents=True, exist_ok=True)
    results, failed, warned = [], 0, 0
    for name, extra, log, mlog, warn_ok in JOBS:
        argv = [sys.executable, str(SCRIPTS / f"{name}.py")] + extra
        if alert and name in ("evidence_metrics", "decision_design_metrics"):
            argv.append("--alert")
        t0 = time.time()
        try:
            r = subprocess.run(argv, capture_output=True, text=True, timeout=180, env=env)
            rc, out = r.returncode, (r.stdout or "") + (r.stderr or "")
        except Exception as e:
            rc, out = -1, f"실행 오류 {type(e).__name__}: {e}\n"
        head = f"[metrics_hourly {time.strftime('%F %T')}] {name} rc={rc}\n"
        for target in [log] + ([mlog] if alert and mlog else []):
            with open(LOGS / target, "a", encoding="utf-8") as f:
                f.write(head + out)
        ok = rc == 0 or (warn_ok and rc == 1)  # metrics_canon rc1=경고 있음(알림은 스크립트 담당)
        if warn_ok and rc == 1:
            warned += 1  # 261222 muse_4: 경고를 전부정상으로 표기 금지
        if not ok:
            failed += 1
        results.append(f"{name}:rc{rc}({time.time()-t0:.1f}s)")
    print(f"{time.strftime('%F %T')} metrics_hourly alert={alert} " + " ".join(results)
          + (f" 실패{failed}건" if failed else (f" 경고{warned}건" if warned else " 전부정상")))
    return 1 if failed else 0

if __name__ == "__main__":
    sys.exit(main())
