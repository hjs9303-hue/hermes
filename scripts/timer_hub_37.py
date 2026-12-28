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

# 261228 HUB_DEDUP_1228: timer_hub_core038 과 같은 작업이 양쪽에 등록돼 매 주기 2번 돌던 중복 2건을
#   허브37 실행에서 건너뛴다. 정본은 core038(15m/1h, systemd 타이머로 매 주기 확정 실행).
#   - hermes-news-repair      : core038 15m 정본 (같은 명령 --limit 10, timeout 300)
#   - hermes-compound-learning: core038 1h 정본 (compound_learning_loop + post relationship_learning)
#   GROUPS 는 그대로 둔다(pipeline_audit._hub_group 의 흡수 판정이 이 목록을 읽는다).
#   롤백: HUB37_DEDUP_1228=0 → 예전처럼 둘 다 실행.
HUB37_DEDUP_1228_DROP = {"hermes-news-repair", "hermes-compound-learning"}


def hub37_dedup_1228_on() -> bool:
    return os.getenv("HUB37_DEDUP_1228", "1").strip() != "0"


# 261228 TIMER_HUB37_GHOST_CLEAN: 은퇴해 스크립트가 없는 항목을 매 회차 호출해 실패하던 것을 건너뛴다(삭제 0).
#   - qlog-promote : timer_config.yaml state=retired(qlog_promote_daily.sh 없음) → 자동 제외
#   - muse4-worker : muse4_backlog_worker.py 가 archive/core_cleanup_2026-12-24 로 이동 → 파일 없음
#   - meili-sync   : timer_config 선언은 retired(유닛 .bak_align_20261218)지만 현행 실행자는
#                    zr_hygiene.r06_meili_sync·hub37 hourly 이므로 제외하지 않는다(HUB37_KEEP_EVEN_IF_RETIRED).
#   롤백(1초): TIMER_HUB37_GHOST_CLEAN_V1=0 → 예전처럼 그대로 호출.
HUB37_RETIRED_FALLBACK = {"qlog-promote", "muse4-worker"}
HUB37_KEEP_EVEN_IF_RETIRED = {"meili-sync"}

# 261228 슬롯4: hermes-queue-auto-verify 는 내부에서 queue_board.cmd_recheck(verify_timeout=180) 를
#   함께 부르는데, p15m_queue 기본 상한 90초 < 내부 180초라 하루 1회 due 재검증이 걸린 회차에
#   90초에 잘려 rc=124(timeout_90s)가 났다(2026-12-28 09:26:34 실측 · ticket AUTO-SCAN-RATCHET-SCRIPTS_PY_INCREASED).
#   이 작업만 300초로 올린다. 롤백: HUB37_QAV_TIMEOUT_V1=0 → 예전 p15m 기본 90초.
HUB37_QAV_TIMEOUT_V1 = "HUB37_QAV_TIMEOUT_V1"
HUB37_QAV_TIMEOUT_SEC = 300


def hub37_qav_timeout() -> int:
    if os.getenv(HUB37_QAV_TIMEOUT_V1, "1").strip() == "0":
        return 90
    return HUB37_QAV_TIMEOUT_SEC


# 261228 HUBTOP3-SLOT1: meili-sync 외부 타임아웃 예산 정합 — meili_sync.py 내부 MEILI_SYNC_BUDGET_SEC(기본 45s)가
#   끝나면 rc=2(이어하기)로 먼저 돌아오지만, 외부 상한이 그 예산보다 작으면 예산 전에 잘린다.
#   외부 상한 = max(120, 예산 + 75s). 롤백(1초): HUB37_MEILI_TIMEOUT_V1=0 → 예전 120s.
HUB37_MEILI_TIMEOUT_V1 = "HUB37_MEILI_TIMEOUT_V1"


def hub37_meili_timeout() -> int:
    _base = 120
    if os.getenv(HUB37_MEILI_TIMEOUT_V1, "1").strip() == "0":
        return _base
    try:
        _budget = float(os.getenv("MEILI_SYNC_BUDGET_SEC", "45") or 45)
    except ValueError:
        _budget = 45.0
    return max(_base, int(_budget + 75))


def hub37_ghost_clean_on() -> bool:
    return os.getenv("TIMER_HUB37_GHOST_CLEAN_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _hub37_retired_names() -> set[str]:
    """timer_config.yaml(items[].state == retired) → 확장자 뗀 timer 이름 집합(실패 시 빈 집합)."""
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


def _hub37_clean_names(names: list[str]) -> list[str]:
    retired = _hub37_retired_names() | HUB37_RETIRED_FALLBACK
    return [n for n in names if n not in retired or n in HUB37_KEEP_EVEN_IF_RETIRED]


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
    # 261228 HUB_DEDUP_1228: core038 정본과 겹치는 작업은 여기서 건너뛴다(롤백 HUB37_DEDUP_1228=0).
    if hub37_dedup_1228_on():
        names = [n for n in names if n not in HUB37_DEDUP_1228_DROP]
    retired_skipped: list[str] = []
    if hub37_ghost_clean_on():
        _raw_names = list(names)
        names = _hub37_clean_names(_raw_names)
        retired_skipped = [n for n in _raw_names if n not in names]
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
                _default_lim = 90 if "p15m" in group else (180 if "daily" in group else 120)
                t_lim = 240 if name == "meta-loop-qa" else (
                    hub37_meili_timeout() if name == "meili-sync" else (
                        hub37_qav_timeout() if name == "hermes-queue-auto-verify" else _default_lim))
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
