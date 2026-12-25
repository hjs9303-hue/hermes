#!/usr/bin/env python3
"""Consolidated serial runner for #20 2nd-wave 37 absorbed timers (62 -> 25)."""
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BAK_JSON = Path.home() / ".hermes/archive/timers_37_backup_2026-12-22.json"
RCPT_DIR = Path.home() / ".hermes/state/receipts"

GROUPS = {"p15m_queue": ["hermes-queue-auto-verify", "hermes-reconcile", "hermes-ticket-dedup", "ticket-state-sync", "hermes-zero-status-chain", "hermes-session-harvest"], "p15m_apps": ["hermes-news-repair", "chabun-radar", "hermes-investment-watchdog", "hermes-verify-bundle", "state-wake"], "hourly": ["hermes-compound-learning", "meta-loop-qa", "meili-sync", "nas-writeback", "nas-check", "invest-ocr-tg", "hermes-nous-auth-sync", "hermes-telegram-bridge", "hermes-pipeline-audit"], "daily_night": ["aptech-nightly", "hermes-book-pipeline", "hermes-investigation-maintenance", "hermes-news-e2e-smoke", "hermes-registry-sync", "paperless-sync", "prewarm", "qlog-promote", "secret-scan-daily", "tg-accuracy-ext"], "daily_day_week": ["aptech-schedule-check", "broadcast-watch", "humetro-watch", "muse4-worker", "music-chart-daily"]}


def parse_argv(exec_start: str, name: str = "") -> list[str]:
    if name == "prewarm":
        # Safe bash -c passthrough preserving full shell command
        m = re.search(r"argv\[\]=/bin/bash -c (.*?)\s*;\s*ignore_errors=", exec_start)
        if m:
            return ["/bin/bash", "-c", m.group(1).strip()]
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
        out[name] = parse_argv(es, name=name)
    return out


def run_group(group: str, dry_run: bool = False) -> int:
    if os.getenv("TIMER_HUB_37_V1", "1") == "0":
        return 0
    names = GROUPS.get(group, [])
    # 84탄-B P0-1: state-wake 는 90초 허브 타임아웃에 걸려 서킷이 플래핑(rc=124)했으므로
    #   hub37 상시 실행에서 빼고, 설계 원래대로 30분 safety 안전망 타이머(state-wake.timer)에 맡긴다.
    #   HUB37_DROP_STATEWAKE=0 으로 1초 롤백.
    if os.getenv("HUB37_DROP_STATEWAKE", "1") != "0":
        names = [n for n in names if n != "state-wake"]
    if not names:
        return 1
    cmds = load_cmds()
    lock_p = Path(f"/tmp/timer_hub_37_{group}.lock")
    with open(lock_p, "w") as lf:
        try:
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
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
                t_lim = 240 if name == "meta-loop-qa" else (90 if "p15m" in group else (180 if "daily" in group else 120))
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
            (RCPT_DIR / f"hub37_{group}.json").write_text(json.dumps(rcpt, ensure_ascii=False, indent=1), encoding="utf-8")
        return worst


if __name__ == "__main__":
    if "--list" in sys.argv:
        cmds = load_cmds()
        all_names = [n for g in GROUPS.values() for n in g]
        missing = [n for n in all_names if not cmds.get(n)]
        print(f"PARSED_37: {len(all_names) - len(missing)}/{len(all_names)} MISSING: {missing}")
        raise SystemExit(0 if not missing else 1)
    grp = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--group=")), "")
    raise SystemExit(run_group(grp, dry_run=("--dry-run" in sys.argv)))
