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
    # 261228 슬롯4: qa_score 그룹(22:55)은 'daily'가 아니라 기본 60초가 적용됐는데,
    #   daily-attendance 는 12곳을 Playwright 로 순차 순회하는 작업(12-22 기록 50s · 12-28 실측 148s)
    #   이라 2026-12-27 22:56 rc=124(timeout_60s) 로 잘렸다. 여유 있게 300초로 올린다.
    #   롤백: HUB27_ATT_TIMEOUT_V1=0 → 예전 60초.
    "daily-attendance": 300,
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
# 261230 price-slot2: 밤 시간대(15:50~08:30)에는 invest_decision_night만 돌아 inv-watchlist-sync가
#   밤새 멈춰 watchlist_snapshot 이 STALE(자료 신선도 계약 max_age 9000s) 됐다 — 원래 systemd
#   timer(60min)가 24시간 돌던 생산자를 밤 그룹에도 넣어 신선도 복구. 롤백(1초): PRICE_NIGHT_SYNC_V1=0
if os.getenv("PRICE_NIGHT_SYNC_V1", "1").strip() != "0":
    if "inv-watchlist-sync" not in GROUPS["invest_decision_night"]:
        GROUPS["invest_decision_night"].append("inv-watchlist-sync")

# 261228 TIMER_HUB27_WATCH_CLEAN: watch 그룹의 은퇴 항목(wire-check·backflow-check)이 매 회차
#   없는 스크립트를 불러 실패하던 것을 건너뛴다. timer_config.yaml 에서 state=retired 로 선언된
#   타이머는 자동 제외하고(삭제 0), 설정을 못 읽어도 아래 정적 목록으로 폴백한다.
#   롤백(1초): TIMER_HUB27_WATCH_CLEAN_V1=0 → 예전처럼 watch 항목을 그대로 호출.
RETIRED_WATCH_FALLBACK = ("wire-check", "backflow-check")


def _watch_clean_on() -> bool:
    return os.getenv("TIMER_HUB27_WATCH_CLEAN_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _retired_timer_names() -> set[str]:
    """timer_config.yaml(items[].state == retired) → 확장자 뗀 timer 이름 집합."""
    try:
        cfg = json.loads((Path.home() / ".hermes/timer_config.yaml").read_text(encoding="utf-8"))
        out = set()
        for it in cfg.get("items", []):
            if isinstance(it, dict) and str(it.get("state", "")).strip().lower() == "retired":
                tid = str(it.get("timer") or it.get("id") or "").strip()
                if tid.endswith(".timer"):
                    tid = tid[:-6]
                if tid:
                    out.add(tid)
        return out
    except Exception:
        return set()


def _clean_watch_names(names: list[str]) -> list[str]:
    retired = _retired_timer_names() | set(RETIRED_WATCH_FALLBACK)
    return [n for n in names if n not in retired]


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
    retired_skipped: list[str] = []
    if group == "watch" and _watch_clean_on():
        _raw_names = list(names)
        names = _clean_watch_names(_raw_names)
        retired_skipped = [n for n in _raw_names if n not in names]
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
                _default_lim = 90 if "p15m" in group else (180 if "daily" in group else 60)
                t_lim = PER_JOB_TIMEOUT.get(name, _default_lim)
                if name == "daily-attendance" and os.getenv("HUB27_ATT_TIMEOUT_V1", "1").strip() == "0":
                    t_lim = _default_lim  # 롤백: 예전 60초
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
            if retired_skipped:
                rcpt["retired_skipped"] = retired_skipped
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
