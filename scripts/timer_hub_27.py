#!/usr/bin/env python3
"""Consolidated serial runner for #20 27 absorbed timers (reads timers_27_backup_2026-12-22.json)."""
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BAK_JSON = Path.home() / ".hermes/archive/timers_27_backup_2026-12-22.json"
RCPT_DIR = Path.home() / ".hermes/state/receipts"

# 261223-KR4P7: 대용량 일일 백업 3건은 실제 소요 시간(200~440초+)이 180초를 초과하므로 개별 상한을 부여한다.
PER_JOB_TIMEOUT = {
    "hermes-4tb-backup": 7200,  # 261227 슬롯1: 부하 높은 날 30분 초과 실측(12-26 95분) → 2시간
    "nvme-nas-backup": 900,
    "restic-backup-share": 3600,
    # 261225-DECISION-STALE2: 종목 1개 183초 실측(4종목 12분) → 60초로는 첫 종목 뒤 잘림
    "invest-decision-refresh": 1200,
    # 261225-P1-CHRONIC-5PACK-FIX: nas_index 증분 캐시(평소 <1초, 하루 첫 동기화 5~10초)
    "study-index-build": 120,
    # 261227-KR1: weekly_backup 3건이 기본 60초에 잘려 rc=124(timeout_60s).
    #   근거: pg_dump personalos 3.28GB(12-20 03:35->03:47 약 12분), study_music 135~171초,
    #   nas_mirror_weekly hermes_core 780MB x 2 복사.
    "pg-dump-personalos": 1800,
    "nas-mirror-weekly": 900,
    "study-music-weekly": 900,
}

GROUPS = {
    "daily_backup": [
        "invest-nas-backup", "study-nas-backup", "hermes-4tb-backup", "nvme-nas-backup",
        "restic-backup-share", "important-data-backup", "auth-backup-encrypted",
    ],
    "weekly_backup": [
        "pg-dump-personalos", "nas-mirror", "nas-mirror-weekly", "study-music-weekly",
    ],
    "watch": [
        "wire-check", "backflow-check", "collector-freshness-check",
    ],
    "invest_intraday": [
        "invest-1min-brief", "invest-decision-refresh", "inv-watchlist-sync",
    ],
    # 261225-DECISION-STALE2: 저녁·밤(15:50~08:30)에도 판단 파일이 새로워지게 시간대별 단독 실행
    "invest_decision_night": [
        "invest-decision-refresh",
    ],
    "invest_daily": [
        "invest-earnings-refresh", "inv-daily-guide", "inv-assetsx2-calendar",
    ],
    "index": [
        "knowledge-index-build", "done-index-refresh", "study-index-build", "study-library-index",
    ],
    "qa_score": [
        "daily-scorecard", "nightly-3line-score", "daily-attendance",
    ],
}


def parse_argv(exec_start: str) -> list[str]:
    m = re.search(r"argv\[\]=([^;]+);", exec_start)
    if not m:
        return []
    raw = m.group(1).strip()
    return [tok for tok in raw.split() if tok]


def load_cmds() -> dict[str, list[str]]:
    d = json.loads(BAK_JSON.read_text(encoding="utf-8"))
    out = {}
    for name, info in d.get("units", {}).items():
        es = info.get("service", {}).get("ExecStart", "")
        out[name] = parse_argv(es)
    return out


def run_group(group: str, dry_run: bool = False) -> int:
    if os.getenv("TIMER_HUB_27_V1", "1") == "0":
        return 0
    names = GROUPS.get(group, [])
    if not names:
        print(f"UNKNOWN_GROUP: {group}")
        return 1
    cmds = load_cmds()
    lock_p = Path(f"/tmp/timer_hub_27_{group}.lock")
    with open(lock_p, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"SKIP_LOCKED: {group}")
            return 0
        t0 = time.monotonic()
        results = []
        worst = 0
        for name in names:
            argv = cmds.get(name, [])
            if not argv:
                results.append({"name": name, "rc": -1, "err": "no_argv"})
                worst = 2
                continue
            if dry_run:
                results.append({"name": name, "rc": 0, "argv": argv[:3]})
                continue
            try:
                sys.path.insert(0, str(Path.home() / ".hermes/shared/lib"))
                from slim_gates import run_hub_job
                t_lim = PER_JOB_TIMEOUT.get(name, 90 if "p15m" in group else (180 if "daily" in group else 60))
                _bak = json.loads(BAK_JSON.read_text(encoding="utf-8"))
                job_cwd = (_bak.get("units",{}).get(name,{}).get("service",{}).get("WorkingDirectory") or "").lstrip("!") or str(Path.home()/".hermes")
                rc, tail = run_hub_job(name, argv, timeout_s=t_lim, cwd=job_cwd)
                results.append({"name": name, "rc": rc, "tail": tail})
                if rc not in (0, 2):
                    worst = 2
            except Exception as e:
                results.append({"name": name, "rc": 1, "err": type(e).__name__})
                worst = 2
        if not dry_run:
            RCPT_DIR.mkdir(parents=True, exist_ok=True)
            rcpt = {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "group": group, "rc": worst,
                "elapsed_ms": int((time.monotonic() - t0) * 1000),
                "results": results,
            }
            (RCPT_DIR / f"hub_{group}.json").write_text(json.dumps(rcpt, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"HUB_{group}: rc={worst} items={len(results)}")
        return worst


if __name__ == "__main__":
    if "--list" in sys.argv:
        cmds = load_cmds()
        all_names = [n for g in GROUPS.values() for n in g]
        missing = [n for n in all_names if not cmds.get(n)]
        print(f"PARSED: {len(all_names) - len(missing)}/{len(all_names)} MISSING: {missing}")
        raise SystemExit(0 if not missing else 1)
    grp = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--group=")), "")
    dry = "--dry-run" in sys.argv
    raise SystemExit(run_group(grp, dry_run=dry))
