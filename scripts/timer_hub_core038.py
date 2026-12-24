#!/usr/bin/env python3
"""CORE-038 4-bucket timer hub (3m, 15m, 1h, daily).
TIMER_MERGE_CORE038_V1=0 disables hub (rollback: re-enable backed-up timers).
"""
import fcntl
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HOME = Path("/home/fred9303")
SCRIPTS = HOME / ".hermes/scripts"
STAMP_DIR = HOME / ".hermes/state"
RECEIPT_DIR = STAMP_DIR / "receipts"

ITEMS = {
    # 3m bucket
    "ticket-wake": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "ticket_wake.py"), "--scan"],
        "throttle": 0,
        "timeout": 180,
    },
    "newspipe-tick": {
        "cmd": [str(HOME / "news-pipe/tick.sh")],
        "throttle": 540,
        "timeout": 180,
    },
    "inbox-watcher": {
        "cmd": [str(HOME / ".local/bin/inbox_watcher")],
        "throttle": 540,
        "timeout": 180,
    },
    # 261223-SLIM-B3-SCHED: 5m-cadence cron items absorbed into 3m lane with 240s throttle
    "modular-zero-auto": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "modular_zero_auto.py")],
        "throttle": 240,
        "timeout": 180,
        "log_file": "modular_zero_auto_cron.log",
        "ok_rcs": [0, 1],
    },
    "wait-cap-guard": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "wait_cap_guard.py")],
        "throttle": 240,
        "timeout": 120,
        "log_file": "wait_cap_guard.log",
    },
    "queue-bypass-guard": {
        "cmd": ["/usr/bin/flock", "-n", "/tmp/queue_bypass_guard.lock", "/usr/bin/python3", str(SCRIPTS / "queue_db.py"), "guard"],
        "throttle": 240,
        "timeout": 120,
        "log_file": "queue_bypass_guard.log",
        "ok_rcs": [0, 1],
    },
    "funnel-watchdog": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "funnel_watchdog.py")],
        "throttle": 0,
        "timeout": 60,
        "log_file": "funnel_watchdog_cron.log",
    },
    # 15m bucket
    "zero-routines": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "zero_routines.py"), "--apply"],
        "throttle": 0,
        "timeout": 300,
    },
    "state-heal": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "state_heal.py"), "--apply"],
        "throttle": 0,
        "timeout": 300,
    },
    "hermes-signal-generator": {
        "cmd": [
            str(HOME / ".hermes/hermes-agent/.venv/bin/python"),
            str(HOME / ".hermes/libs/core/signal_generator.py"),
        ],
        "throttle": 0,
        "timeout": 300,
    },
    "hermes-news-repair": {
        "cmd": [
            "/usr/bin/python3",
            str(SCRIPTS / "knowledge_base/repair_news_queue.py"),
            "--limit",
            "10",
        ],
        "throttle": 0,
        "timeout": 300,
    },
    "support-lane": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "lane_runner.py")],
        "throttle": 1100,
        "timeout": 300,
    },
    "zero-token-hub-15m": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "zero_token_hub_sync.py"), "--mode=15m"],
        "throttle": 0,
        "timeout": 180,
    },
    "muse2-hot-index": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "muse2/hot_index.py")],
        "throttle": 0,
        "timeout": 180,
    },
    "task-failure-watch": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "task_failure_watch.py")],
        "throttle": 0,
        "timeout": 180,
    },
    "hold-drain": {  # 2026-12-24 구조개선1: 보류 재유입 자동 배수+검수
        "cmd": ["/bin/bash", "-c", "/usr/bin/python3 " + str(SCRIPTS / "hold_to_two_state.py") + " --apply; /usr/bin/python3 " + str(SCRIPTS / "zero_hold_reentry_check.py")],
        "throttle": 0,
        "timeout": 180,
        "log_file": "hold_drain.log",
        "ok_rcs": [0, 1],
    },
    "folder-view-ready-watch": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "folder_view_ready_watch.py")],
        "throttle": 0,
        "timeout": 180,
    },
    "core-mesh-check": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "core_mesh_check.py")],
        "throttle": 0,
        "timeout": 180,
    },
    "sync-ocr-cache": {
        "cmd": ["/bin/bash", str(SCRIPTS / "sync_ocr_cache.sh")],
        "throttle": 1700,
        "timeout": 300,
    },
    "queue-doc-journal": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "queue_doc_journal.py"), "--quiet"],
        "throttle": 1700,
        "timeout": 180,
    },
    "model-health-watch": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "model_health_watch.py")],
        "throttle": 1700,
        "timeout": 180,
    },
    "idea-collect": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "idea_collect.py")],
        "throttle": 1700,
        "timeout": 180,
    },
    "hermes-zero-token-runner": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "hermes_zero_token_runner.py")],
        "throttle": 1700,
        "timeout": 300,
    },
    "workpack-attach": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "workpack_attach.py")],
        "throttle": 1700,
        "timeout": 180,
    },
    "app-health-api": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "app_health_api.py")],
        "throttle": 1700,
        "timeout": 180,
    },
    "skill-usage-recorder": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "skill_usage_recorder_cron.py")],
        "throttle": 1700,
        "timeout": 180,
    },
    # 261223-SLIM-B3-SCHED: 10m/15m/30m cron items absorbed into 15m lane
    "error-sentinel": {
        "cmd": [str(HOME / ".hermes/hermes-agent/.venv/bin/python3"), str(SCRIPTS / "error_sentinel.py")],
        "throttle": 1700,
        "timeout": 180,
        "log_file": "sentinel.log",
    },
    "gemini-box-sync": {
        "cmd": ["/bin/bash", str(SCRIPTS / "gemini_box_sync.sh")],
        "throttle": 0,
        "timeout": 180,
    },
    "export-core-map-data": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "export_core_map_data.py")],
        "throttle": 0,
        "timeout": 120,
    },
    "queue-priority-norm": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "queue_priority_norm.py")],
        "throttle": 0,
        "timeout": 120,
    },
    "build-hub-board": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "build_hub_board.py")],
        "throttle": 0,
        "timeout": 180,
    },
    # 261224-HUBREG: 당일 구축 0토큰 파이프라인 상시 자동화 (DuckDB 허브 → Redis 1ms 요약)
    "duckdb-polars-hub": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "duckdb_polars_hub.py")],
        "throttle": 0,
        "timeout": 180,
        "log_file": "duckdb_polars_hub.log",
    },
    "redis-duckdb-sync": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "redis_duckdb_sync.py")],
        "throttle": 0,
        "timeout": 60,
        "log_file": "redis_duckdb_sync.log",
    },
    # 261225 외부 파이프라인: 외부 유입(텔레그램/카페·스레드/메일) 3줄 요약 → pgvector·Meili 색인
    "external-ingest-15m": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "external_ingest_pipeline.py"), "--mode=ingest"],
        "throttle": 0,
        "timeout": 180,
        "log_file": "external_ingest_15m.log",
        "ok_rcs": [0, 1],
    },
    # 261225 외부 파이프라인: Apprise 긴급 푸시(부교공 운전직·도커 Down·관심종목 급변/RSI)
    "apprise-alert-pipe": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "apprise_alert_pipe.py")],
        "throttle": 0,
        "timeout": 120,
        "log_file": "apprise_alert_pipe.log",
    },
    # 261225 외부 파이프라인: 제미나이_함 REPLY_* 회신 → 지원팀 핵심3선·티켓 초안(gemini_reply_triage.json)
    "gemini-reply-triage": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "external_ingest_pipeline.py"), "--mode=gemini"],
        "throttle": 3000,
        "timeout": 240,
        "log_file": "gemini_reply_triage.log",
        "ok_rcs": [0, 1],
    },
    # 1h bucket
    "hermes-compound-learning": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "investment/compound_learning_loop.py"), "run", "--limit", "500"],
        "post_cmd": ["/usr/bin/python3", str(SCRIPTS / "investment/relationship_learning.py")],
        "throttle": 0,
        "timeout": 600,
    },
    "zero-token-hub-1h": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "zero_token_hub_sync.py"), "--mode=1h"],
        "throttle": 0,
        "timeout": 180,
    },
    "music-auto-meta-zero": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "music_auto_meta_zero.py"), "--apply"],
        "throttle": 0,
        "timeout": 300,
    },
    "google-news-collector": {
        "cmd": [str(HOME / ".hermes/hermes-agent/.venv/bin/python3"), str(SCRIPTS / "google_news_collector.py")],
        "throttle": 0,
        "timeout": 300,
    },
    "rss-knowledge-harvester": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "rss_knowledge_harvester.py"), "--limit", "10"],
        "throttle": 0,
        "timeout": 300,
    },
    "gemini-design-to-tickets": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "gemini_design_to_tickets.py")],
        "throttle": 0,
        "timeout": 180,
    },
    "metrics-hourly": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "metrics_hourly.py")],
        "throttle": 0,
        "timeout": 300,
    },
    "news-summary-daily-hourly": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "news_summary_daily.py"), "--today", "--force"],
        "throttle": 0,
        "timeout": 300,
    },
    # 261224-HUBREG: 도커 브리지 실측(매시간) · 도커 관제(스크립트 존재 시 실행)
    "docker-bridge-sync": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "docker_bridge_sync.py")],
        "throttle": 0,
        "timeout": 300,
        "log_file": "docker_bridge_sync.log",
    },
    "docker-ops-bridge": {
        "cmd": ["/bin/bash", "-c", "f=" + str(SCRIPTS / "docker_ops_bridge.py") + "; [ -f \"$f\" ] || exit 0; exec /usr/bin/python3 \"$f\""],
        "throttle": 0,
        "timeout": 300,
        "log_file": "docker_ops_bridge.log",
    },
    # daily bucket (once per day after min_hour)
    "hermes-dr-backup": {
        "cmd": ["/bin/bash", str(SCRIPTS / "backup_operating_pg.sh")],
        "min_hour": 2,
        "timeout": 1800,
    },
    "nas-indexer": {
        "cmd": [str(HOME / ".local/bin/nas_indexer")],
        "min_hour": 2,
        "timeout": 600,
    },
    "shift-morning-brief": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "shift_morning_brief.py")],
        "min_hour": 5,
        "timeout": 300,
    },
    "inv-vr-band-alert": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "inv_vr_band_alert.py"), "--notify"],
        "min_hour": 7,
        "timeout": 300,
    },
    # 261223-QA-NIGHTLY1: 매일 03시대 6대 앱 무인 회귀 (0토큰, Playwright 390px)
    "nightly-6app-qa": {
        "cmd": ["/home/fred9303/.hermes/venvs/ui-check/bin/python", str(SCRIPTS / "nightly_6app_qa.py")],
        "min_hour": 3,
        "timeout": 300,
    },
    "inv-ipo-catalyst-calendar": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "inv_ipo_catalyst_calendar.py"), "--days", "120", "--notify"],
        "min_hour": 7,
        "timeout": 300,
    },
    # 261223-SLIM-B3-SCHED: daily management/report crons absorbed into daily lane
    "autorun-zombie-cleanup": {
        "cmd": ["/bin/bash", str(SCRIPTS / "autorun_zombie_cleanup.sh")],
        "min_hour": 3,
        "timeout": 300,
        "log_file": "zombie_cleanup.log",
    },
    "cron-and-config-linter": {
        "cmd": [str(HOME / ".hermes/hermes-agent/.venv/bin/python3"), str(SCRIPTS / "validation/cron_and_config_linter.py")],
        "min_hour": 4,
        "timeout": 180,
        "log_file": "linter.log",
        "ok_rcs": [0, 1],
    },
    "log-rotate-zero": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "tools/log_rotate_zero.py")],
        "min_hour": 4,
        "timeout": 180,
    },
    "research-usage-rollup": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "research_usage_rollup.py"), "--apply"],
        "min_hour": 4,
        "timeout": 300,
        "log_file": "research_usage_rollup.log",
    },
    "night-digest": {
        "cmd": [str(HOME / ".hermes/hermes-agent/.venv/bin/python3"), str(SCRIPTS / "night_digest.py")],
        "min_hour": 5,
        "timeout": 300,
        "log_file": "night_digest_cron.log",
    },
    "gitbap-zero-fetch": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "tools/gitbap_zero_fetch.py")],
        "min_hour": 5,
        "timeout": 300,
        "log_file": "gitbap_zero_fetch.log",
    },
    "commute-audio-brief": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "commute_audio_brief.py"), "--limit", "5"],
        "min_hour": 6,
        "timeout": 300,
    },
    "evid-gate-selftest": {  # 2026-12-24 구조개선3: 완료 게이트 합성시험 일일 회귀
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "evid_gate_selftest.py")],
        "min_hour": 6,
        "timeout": 180,
        "log_file": "evid_gate_selftest.log",
    },
    "queue-board-recheck": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "queue_board.py"), "recheck", "--limit", "20"],
        "min_hour": 6,
        "timeout": 180,
        "log_file": "queue_recheck.log",
    },
    "staging-pipeline": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "staging_pipeline.py")],
        "min_hour": 6,
        "timeout": 300,
        "log_file": "staging_pipeline.log",
        "ok_rcs": [0, 1],
    },
    "backup-protection-map": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "backup_protection_map.py")],
        "min_hour": 7,
        "timeout": 180,
        "log_file": "backup_protection_map.log",
    },
    "invest-price-daily-refresh": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "invest_price_daily_refresh.py")],
        "min_hour": 7,
        "timeout": 300,
    },
    "news-quality-check": {
        "cmd": ["/usr/bin/python3", str(HOME / ".hermes/services/runtime/dashboard/scripts/news_quality_check.py")],
        "min_hour": 7,
        "timeout": 180,
        "log_file": "news_quality.log",
        "ok_rcs": [0, 1],
    },
    "github-daily-watch": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "github_daily_watch.py")],
        "min_hour": 8,
        "timeout": 180,
        "log_file": "github_daily_watch.log",
    },
    "backup-health-check": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "backup_health_check.py")],
        "min_hour": 8,
        "timeout": 180,
        "log_file": "backup_health.log",
    },
    "backup-daily-report": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "backup_daily_report.py"), "--no-send"],
        "min_hour": 8,
        "timeout": 180,
        "log_file": "backup_daily_report.log",
    },
    "automation-failure-digest": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "automation_failure_digest.py")],
        "min_hour": 8,
        "timeout": 180,
        "log_file": "automation_failure_digest_cron.log",
    },
    "backup-visibility-qa": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "backup_visibility_qa.py")],
        "min_hour": 8,
        "timeout": 180,
        "log_file": "backup_visibility_qa_cron.log",
        "ok_rcs": [0, 1],
    },
    "evidence-sample-audit": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "evidence_sample_audit.py"), "--no-send"],
        "min_hour": 9,
        "timeout": 180,
        "log_file": "evidence_sample.log",
    },
    "boot-ack-followup": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "boot_ack_followup.py")],
        "min_hour": 9,
        "timeout": 180,
        "log_file": "boot_ack_followup_cron.log",
    },
    "daily-attendance-sessions": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "daily_attendance.py"), "--check-sessions"],
        "min_hour": 9,
        "timeout": 180,
        "log_file": "session_precheck.log",
    },
    # 261224-MERGE-CORE009: Absorbed from retired timer_hub_core009.py
    "bridge-watchdog": {
        "cmd": [str(HOME / ".local/bin/bridge_watchdog")],
        "timeout": 120,
    },
    "service_watchdog": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "service_watchdog.py")],
        "timeout": 120,
    },
    "hq-checks": {
        "cmd": ["/usr/bin/flock", "-n", "-E", "0", "/tmp/hermes_heavy_cpu.flock", "/usr/bin/python3", str(SCRIPTS / "hq_check_all.py")],
        "throttle": 900,
        "timeout": 600,
    },
    "nightly-full-qa": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "nightly_full_qa.py"), "--label", "nightly"],
        "timeout": 600,
    },
    "support-daily": {  # 261224-META-R2: zero-token-ops.timer 퇴역 뒤 고아가 된 hermes_support_daily(TOP3·제안함TOP5)를 기존 daily 허브로 회수
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "hermes_support_daily.py")],
        "timeout": 180,
        "log_file": "support_daily.log",
    },
    # 261224-HUBREG: 당일 신규 daily 파이프라인 4종
    "invest-shadow-log": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "investment/invest_shadow_log.py")],
        "min_hour": 7,
        "timeout": 180,
        "log_file": "invest_shadow_log.log",
    },
    "shift-3day-snapshot": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "shift_3day_snapshot.py")],
        "min_hour": 5,
        "timeout": 120,
        "log_file": "shift_3day_snapshot.log",
    },
    "review-pack-pipeline": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "review_pack_pipeline.py")],
        "min_hour": 19,
        "timeout": 600,
        "log_file": "review_pack_pipeline.log",
    },
    "restic-auto-drill": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "restic_auto_drill.py")],
        "min_hour": 4,
        "timeout": 600,
        "log_file": "restic_auto_drill.log",
    },
}

GROUPS = {
    "3m": ["ticket-wake", "newspipe-tick", "inbox-watcher", "modular-zero-auto", "wait-cap-guard", "queue-bypass-guard", "funnel-watchdog", "bridge-watchdog", "service_watchdog"],
    "15m": [
        "zero-routines", "state-heal", "hermes-signal-generator", "hermes-news-repair",
        "support-lane", "zero-token-hub-15m",
        "muse2-hot-index", "task-failure-watch", "hold-drain", "folder-view-ready-watch", "core-mesh-check",
        "sync-ocr-cache", "queue-doc-journal", "model-health-watch", "idea-collect",
        "hermes-zero-token-runner", "workpack-attach", "app-health-api", "skill-usage-recorder",
        "error-sentinel", "gemini-box-sync", "export-core-map-data", "queue-priority-norm", "build-hub-board", "hq-checks",
        "duckdb-polars-hub", "redis-duckdb-sync",
        "external-ingest-15m", "apprise-alert-pipe",
    ],
    "1h": [
        "hermes-compound-learning", "zero-token-hub-1h", "music-auto-meta-zero",
        "google-news-collector", "rss-knowledge-harvester", "gemini-design-to-tickets",
        "metrics-hourly", "news-summary-daily-hourly",
        "docker-bridge-sync", "docker-ops-bridge",
        "gemini-reply-triage",
    ],
    "daily": [
        "hermes-dr-backup", "nas-indexer", "autorun-zombie-cleanup", "cron-and-config-linter",
        "log-rotate-zero", "research-usage-rollup", "night-digest", "gitbap-zero-fetch", "shift-morning-brief",
        "nightly-6app-qa", "nightly-full-qa", "commute-audio-brief", "queue-board-recheck", "staging-pipeline",
        "inv-vr-band-alert", "inv-ipo-catalyst-calendar", "backup-protection-map",
        "invest-price-daily-refresh", "news-quality-check", "github-daily-watch",
        "backup-health-check", "backup-daily-report", "automation-failure-digest",
        "backup-visibility-qa", "evidence-sample-audit", "boot-ack-followup",
        "daily-attendance-sessions", "evid-gate-selftest",
        "support-daily",
        "invest-shadow-log", "shift-3day-snapshot", "review-pack-pipeline", "restic-auto-drill",
    ],
}


def _should_run_daily(name: str, min_hour: int) -> bool:
    now = datetime.now()
    if now.hour < min_hour:
        return False
    stamp = STAMP_DIR / f"hub_core038_daily_{name}.date"
    today = now.strftime("%Y-%m-%d")
    try:
        if stamp.read_text(encoding="utf-8").strip() == today:
            return False
    except OSError:
        pass
    return True


def _mark_daily(name: str) -> None:
    stamp = STAMP_DIR / f"hub_core038_daily_{name}.date"
    stamp.write_text(datetime.now().strftime("%Y-%m-%d"), encoding="utf-8")


def run_group(group: str, dry_run: bool = False) -> int:
    if os.getenv("TIMER_MERGE_CORE038_V1", "1") == "0":
        print("TIMER_MERGE_CORE038_V1=0 hub disabled")
        return 0

    STAMP_DIR.mkdir(parents=True, exist_ok=True)
    RECEIPT_DIR.mkdir(parents=True, exist_ok=True)

    lock_path = f"/tmp/timer_hub_core038_{group}.lock"
    lock_fh = open(lock_path, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"SKIP_LOCKED:{group}")
        return 0

    results = []
    worst = 0
    t0 = time.monotonic()

    for name in GROUPS[group]:
        cfg = ITEMS[name]
        if group == "daily":
            if not _should_run_daily(name, cfg.get("min_hour", 0)):
                print(f"{name}: skipped (already ran today or before min_hour)")
                continue
        else:
            throttle = cfg.get("throttle", 0)
            if throttle > 0:
                ts_file = STAMP_DIR / f"hub_core038_{name}.ts"
                try:
                    last = float(ts_file.read_text(encoding="utf-8"))
                except Exception:
                    last = 0.0
                if time.time() - last < throttle:
                    print(f"{name}: throttled")
                    continue

        if dry_run:
            print(f"[DRY-RUN] {name}: {' '.join(cfg['cmd'])}")
            results.append({"name": name, "rc": 0, "tail": "dry-run"})
            continue

        if group == "daily":
            _mark_daily(name)
        else:
            (STAMP_DIR / f"hub_core038_{name}.ts").write_text(str(time.time()), encoding="utf-8")

        child_env = {**os.environ, "HOME": str(HOME), "HERMES_HOME": str(HOME / ".hermes")}
        try:
            r = subprocess.run(cfg["cmd"], capture_output=True, text=True, timeout=cfg.get("timeout", 300), env=child_env)
            rc = r.returncode
            combined = r.stdout + r.stderr
            tail = combined[-300:]
            if rc == 0 and "post_cmd" in cfg:
                r2 = subprocess.run(cfg["post_cmd"], capture_output=True, text=True, timeout=cfg.get("timeout", 300), env=child_env)
                rc = r2.returncode
                combined += r2.stdout + r2.stderr
                tail = (r2.stdout + r2.stderr)[-300:]
            if "log_file" in cfg and combined:
                log_p = HOME / ".hermes/logs" / cfg["log_file"]
                log_p.parent.mkdir(parents=True, exist_ok=True)
                with open(log_p, "a", encoding="utf-8") as lf:
                    lf.write(combined)
        except Exception as e:
            rc = 1
            tail = type(e).__name__

        ok_rcs = set(cfg.get("ok_rcs", [0]))
        norm = 0 if rc in ok_rcs else (2 if rc == 2 else 1)
        if norm == 1:
            worst = 1
        elif norm == 2 and worst == 0:
            worst = 2
        results.append({"name": name, "rc": rc, "tail": tail})
        print(f"{name}: rc={rc}")

    receipt = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "group": group,
        "rc": worst,
        "elapsed_ms": int((time.monotonic() - t0) * 1000),
        "results": results,
    }
    (RECEIPT_DIR / f"hub_core038_{group}.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return worst


if __name__ == "__main__":
    if "--list" in sys.argv:
        print(json.dumps(GROUPS, ensure_ascii=False))
        raise SystemExit(0)
    dry = "--dry-run" in sys.argv
    grp = [a.split("=", 1)[1] for a in sys.argv if a.startswith("--group=")]
    if grp and grp[0] == "5m":
        grp[0] = "3m"
    if not grp or grp[0] not in GROUPS:
        print("usage: --group=3m|15m|1h|daily [--dry-run] [--list]")
        raise SystemExit(1)
    raise SystemExit(run_group(grp[0], dry_run=dry))
