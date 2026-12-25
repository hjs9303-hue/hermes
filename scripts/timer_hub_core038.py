#!/usr/bin/env python3
"""CORE-038 4-bucket timer hub (3m, 15m, 1h, daily).
TIMER_MERGE_CORE038_V1=0 disables hub (rollback: re-enable backed-up timers).
"""
import fcntl
import gzip
import json
import os
import shutil
import signal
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
    "support-closed-loop": {
        "cmd": ["/usr/bin/env", "P2_V2_ENABLED=1", "/usr/bin/python3", str(SCRIPTS / "support_closed_loop.py")],
        "throttle": 900,
        "timeout": 120,
        "log_file": "support_closed_loop.log",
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
        "timeout": 300,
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
        "timeout": 420,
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
    # 261225-UNUSED-3CORE: 투자 신호 교차 근거 통합(매시간, 0토큰)
    "invest-signal-cross-inference": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "knowledge/signal_cross_inference.py"), "--latest", "--top", "3"],
        "throttle": 0,
        "timeout": 240,
        "log_file": "invest_signal_cross_inference.log",
    },
    # 261225-IMMUNITY: journalctl 오류 0토큰 요약(매시간)
    "immunity-journal-digest": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "immunity/journal_error_digest.py")],
        "throttle": 0,
        "timeout": 180,
        "log_file": "immunity_journal_digest.log",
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
    # 261225-IMMUNITY: ast-grep 검증 템플릿 5종 일일 스캔(0토큰)
    "immunity-ast-grep": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "immunity/ast_grep_verify.py"), "--all", "--ratchet"],
        "min_hour": 4,
        "timeout": 300,
        "log_file": "immunity_ast_grep.log",
    },
    # ══════════════ 261225-P1-TIMER-CRON-UNIFY: 흩어진 활성 타이머·크론 → core038 허브 흡수 (새 타이머 0개) ══════════════
    # 롤백: TIMER_CRON_UNIFY_V1=0 (신규 흡수분만 건너뜀) + ~/.hermes/backups/timers_261225/rollback.sh (원 타이머·크론 복구)
    "unified-zero-heal": {   # 기존 unified-zero-heal.timer 흡수 (3m)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "unified_zero_scan.py"), "--only", "ticket-bug-scan", "--apply", "--skip-ui"],
        "throttle": 180,
        "timeout": 180,
    },
    "queue-self-heal": {     # 261225-GHOST-LEASE: hermes-reconcile.timer 은퇴(TIMER-CRON-UNIFY)로 끊긴 auto_queue_self_heal --once 주기 복구(새 타이머 0 · 3m 버킷 300s throttle)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "auto_queue_self_heal.py"), "--once"],
        "throttle": 300,
        "timeout": 150,
        "log_file": "queue_self_heal.log",
    },
    "kuma-team-alert": {     # 기존 kuma-team-alert.timer 흡수 (3m 버킷, 240s throttle)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "kuma_team_alert.py")],
        "throttle": 240,
        "timeout": 60,
        "log_file": "kuma_team_alert.log",
    },
    "nginx-watchdog": {      # 기존 nginx-watchdog.timer 흡수 (3m)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "nginx_watchdog.py"), "--check"],
        "timeout": 30,
    },
    "duckdns-update": {      # 기존 cron */5 흡수 (3m 버킷, 280s throttle)
        "cmd": ["/bin/bash", str(SCRIPTS / "duckdns_update.sh")],
        "throttle": 280,
        "timeout": 30,
    },
    "bridge-raw-news": {     # 기존 bridge-raw-news.timer 흡수 (2m→3m 버킷, change_guard 유지, skip=rc0)
        "cmd": ["/bin/bash", "-c",
                "set -a; . /home/fred9303/.hermes/runtime/config/db5434.env; set +a; "
                "export WATCHER_SESSION_DIR=/opt/stacks/investment-os/session/anon-news; "
                "cd /opt/stacks/investment-os/watcher; "
                "/usr/bin/python3 /home/fred9303/.hermes/scripts/change_guard.py --job bridge-raw-news --mode pg "
                "--sql \"select count(*) from raw_news rn where rn.is_processed=false and not exists "
                "(select 1 from news_queue nq where nq.raw_news_id=rn.id)\" --max-skip-min 180; _cg=$?; if [ $_cg -eq 1 ]; then exit 0; fi; [ $_cg -eq 0 ] || exit 100; "
                "exec /usr/bin/python3 /opt/stacks/investment-os/bridge_raw_news_to_queue.py"],
        "throttle": 120,
        "timeout": 120,
        "ok_rcs": [0, 100],
    },
    "bridge-raw-messages": { # 기존 bridge-raw-messages.timer 흡수 (10m, change_guard 유지, skip=rc0)
        "cmd": ["/bin/bash", "-c",
                "set -a; . /home/fred9303/.hermes/runtime/config/db5434.env; set +a; "
                "export WATCHER_SESSION_DIR=/opt/stacks/investment-os/session/anon-messages; "
                "cd /opt/stacks/investment-os/watcher; "
                "/usr/bin/python3 /home/fred9303/.hermes/scripts/change_guard.py --job bridge-raw-messages --mode pg "
                "--sql \"select count(*) from raw_messages rm where rm.id > coalesce((select last_id from pipeline_cursors "
                "where pipeline_name='raw_messages_to_news'),0)\" --max-skip-min 180; _cg=$?; if [ $_cg -eq 1 ]; then exit 0; fi; [ $_cg -eq 0 ] || exit 100; "
                "exec /usr/bin/python3 /opt/stacks/investment-os/bridge_raw_messages_to_news.py"],
        "throttle": 540,
        "timeout": 120,
        "ok_rcs": [0, 100],
    },
    "signal-watch": {        # 기존 signal-watch.timer 흡수 (10m→15m)
        "cmd": [str(HOME / ".local/bin/signal_watch")],
        "timeout": 60,
    },
    "opportunity-radar": {   # 기존 cron */30 흡수 (15m 버킷 + 1800s throttle)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "opportunity_radar_zero.py"), "--check"],
        "throttle": 1800,
        "timeout": 120,
        "log_file": "opportunity_radar.log",
    },
    "hot-sync": {            # 기존 hot-sync.timer 흡수 (매시, change_guard 유지, skip=rc0)
        "cmd": ["/bin/bash", "-c",
                "mountpoint -q /mnt/nas_10tb || exit 100; "
                "/usr/bin/python3 /home/fred9303/.hermes/scripts/change_guard.py --job hot-sync --mode tree "
                "--roots \"/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료\" --max-skip-min 240; _cg=$?; if [ $_cg -eq 1 ]; then exit 0; fi; [ $_cg -eq 0 ] || exit 100; "
                "exec /home/fred9303/.local/bin/hot_sync"],
        "timeout": 300,
        "ok_rcs": [0, 100],
    },
    "policy-gate": {         # 기존 cron 매시 :15 흡수 (1h 버킷)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "policy_gate.py")],
        "timeout": 300,
        "log_file": "policy_gate.log",
    },
    "net-zero-timer-gate": { # 261225-P1-TIMER-CRON-UNIFY: 타이머·크론 net-zero 감시(observe_only WARN, state/timer_baseline.json)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "tools/net_zero_timer_gate.py"), "--check"],
        "min_hour": 0,
        "timeout": 60,
        "log_file": "net_zero_timer_gate.log",
        "ok_rcs": [0, 1],
    },
    # ── 기존 크론 상시 작업 → daily 버킷 흡수 ──
    "capacity-guard": {      # 기존 capacity-guard.timer (이미 꺼져 있던 용량 점검 — daily 로 회수)
        "cmd": ["/bin/bash", str(SCRIPTS / "capacity_guard.sh")],
        "min_hour": 3,
        "timeout": 120,
    },
    "nas-snapshot": {
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "NAS스냅샷", "--", "/bin/bash", "-c", "/home/fred9303/.hermes/scripts/nas_snapshot.sh"],
        "min_hour": 2,
        "timeout": 900,
        "log_file": "nas_snapshot.log",
    },
    "github-backup-daily": {
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "github백업", "--", "/bin/bash", "-c", "/home/fred9303/.hermes/scripts/github_backup_daily.sh"],
        "min_hour": 3,
        "timeout": 600,
        "log_file": "github_backup.log",
    },
    "nas-nightly-rsync": {   # 구 크론은 실행권한 없는 스크립트를 직접 불러 매일 Permission denied 였음 → bash 로 실행
        "cmd": ["/bin/bash", str(SCRIPTS / "nas_nightly_rsync.sh")],
        "min_hour": 3,
        "timeout": 1800,
        "log_file": "nas_rsync.log",
    },
    "backup-orchestrator-am": {
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "백업재시도", "--", "/bin/bash", "-c", "/usr/bin/python3 /home/fred9303/.hermes/scripts/backup_orchestrator.py"],
        "min_hour": 5,
        "timeout": 1200,
    },
    "backup-orchestrator-pm": {
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "백업재시도", "--", "/bin/bash", "-c", "/usr/bin/python3 /home/fred9303/.hermes/scripts/backup_orchestrator.py"],
        "min_hour": 7,
        "timeout": 1200,
    },
    "ui-zero-daily-audit": {
        "cmd": ["/usr/bin/flock", "-n", "/tmp/ui_zero_daily_audit.flock", "/usr/bin/python3", str(SCRIPTS / "ui_zero_daily_audit.py"), "--alert"],
        "min_hour": 5,
        "timeout": 1800,
        "log_file": "ui_zero_daily_audit.log",
    },
    "run-all-gates-daily": {
        "cmd": ["/usr/bin/flock", "-n", "/tmp/quality_gate.flock", "/usr/bin/python3", str(SCRIPTS / "run_all_gates.py")],
        "min_hour": 6,
        "timeout": 1800,
        "log_file": "quality_gate.log",
    },
    "yt-daily-0token": {
        "cmd": ["/bin/bash", "-c",
                "/usr/bin/python3 /home/fred9303/.hermes/scripts/yt_rss_watch.py && "
                "/usr/bin/python3 /home/fred9303/.hermes/scripts/yt_digest_daily.py ; "
                "/usr/bin/python3 /home/fred9303/.hermes/scripts/yt_newspaper_radio.py ; "
                "/usr/bin/python3 /home/fred9303/.hermes/scripts/build_ai_spoonfeed.py"],
        "min_hour": 7,
        "timeout": 900,
        "log_file": "yt_daily_0token.log",
    },
    "morning-pipeline": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "morning_pipeline.py"), "--send"],
        "min_hour": 9,
        "timeout": 300,
        "log_file": "morning_pipeline.log",
    },
    "morning-tts-brief": {  # 261225-P1-BRIEF-1MIN-TTS-AUDIO: 아침 브리핑 JSON → 1분 음성(0토큰)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "zr_modules/morning_tts_brief.py")],
        "min_hour": 8,
        "timeout": 120,
        "log_file": "morning_tts_brief.log",
    },
    "weekly-rpg-report": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "weekly_rpg_report.py"), "--send"],
        "weekday": [6],
        "min_hour": 19,
        "timeout": 300,
        "log_file": "weekly_rpg_report.log",
    },
    "weekly-diet": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "weekly_diet_0tok.py")],
        "weekday": [6],
        "min_hour": 4,
        "timeout": 1800,
        "log_file": "weekly_diet.log",
    },
    "offsite-backup": {
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "오프사이트백업", "--", "/bin/bash", "-c", "/home/fred9303/.hermes/scripts/offsite_backup.sh"],
        "weekday": [6],
        "min_hour": 4,
        "timeout": 3600,
    },
    "offsite-restore-test": {
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "오프사이트복원시험", "--", "/bin/bash", "-c", "/home/fred9303/.hermes/scripts/offsite_restore_test.sh"],
        "dom": 1,
        "min_hour": 6,
        "timeout": 1800,
    },
    "backup-restore-test": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "backup_restore_test.py")],
        "months": [1, 4, 7, 10],
        "dom": 1,
        "min_hour": 6,
        "timeout": 1800,
        "log_file": "backup_restore_test.log",
    },
    "hermes-weekly-backup": {
        "cmd": ["/bin/bash", str(SCRIPTS / "nas_backup_3day.sh")],
        "weekday": [0, 3, 6],
        "min_hour": 3,
        "timeout": 3600,
    },
    "hermes-weekly-restore-drill": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "weekly_restore_drill.py")],
        "weekday": [6],
        "min_hour": 4,
        "timeout": 1800,
    },
    "hermes-monthly-restore-drill": {
        "cmd": ["/bin/bash", str(SCRIPTS / "hermes-monthly-restore-drill.sh")],
        "dom": 1,
        "min_hour": 2,
        "timeout": 3600,
    },
}

# 261225-P1-TIMER-CRON-UNIFY: TIMER_CRON_UNIFY_V1=0 이면 아래 신규 흡수분만 건너뜀(롤백 1단계).
TIMER_CRON_UNIFY_ITEMS = {
    "unified-zero-heal", "kuma-team-alert", "nginx-watchdog", "duckdns-update",
    "bridge-raw-news", "bridge-raw-messages", "signal-watch", "opportunity-radar",
    "hot-sync", "policy-gate", "net-zero-timer-gate",
    "nas-snapshot", "github-backup-daily", "nas-nightly-rsync",
    "backup-orchestrator-am", "backup-orchestrator-pm",
    "ui-zero-daily-audit", "run-all-gates-daily", "yt-daily-0token", "morning-pipeline",
    "weekly-rpg-report", "weekly-diet", "offsite-backup", "offsite-restore-test",
    "backup-restore-test", "hermes-weekly-backup", "hermes-weekly-restore-drill",
    "hermes-monthly-restore-drill", "capacity-guard", "queue-self-heal",
}

GROUPS = {
    "3m": ["ticket-wake", "newspipe-tick", "inbox-watcher", "modular-zero-auto", "wait-cap-guard", "queue-bypass-guard", "funnel-watchdog", "bridge-watchdog", "service_watchdog",
           # 261225 TIMER-CRON-UNIFY 흡수
           "unified-zero-heal", "kuma-team-alert", "nginx-watchdog", "duckdns-update", "bridge-raw-news", "bridge-raw-messages", "queue-self-heal"],
    "15m": [
        "support-closed-loop",         "zero-routines", "state-heal", "hermes-signal-generator", "hermes-news-repair",
        "support-lane", "zero-token-hub-15m",
        "muse2-hot-index", "task-failure-watch", "hold-drain", "folder-view-ready-watch", "core-mesh-check",
        "sync-ocr-cache", "queue-doc-journal", "model-health-watch", "idea-collect",
        "hermes-zero-token-runner", "workpack-attach", "app-health-api", "skill-usage-recorder",
        "error-sentinel", "gemini-box-sync", "export-core-map-data", "queue-priority-norm", "build-hub-board", "hq-checks",
        "duckdb-polars-hub", "redis-duckdb-sync",
        "external-ingest-15m", "apprise-alert-pipe",
        # 261225 TIMER-CRON-UNIFY 흡수
        "signal-watch", "opportunity-radar",
    ],
    "1h": [
        "hermes-compound-learning", "zero-token-hub-1h", "music-auto-meta-zero",
        "google-news-collector", "rss-knowledge-harvester", "gemini-design-to-tickets",
        "metrics-hourly", "news-summary-daily-hourly",
        "docker-bridge-sync", "docker-ops-bridge",
        "gemini-reply-triage",
        "immunity-journal-digest",
        "invest-signal-cross-inference",
        # 261225 TIMER-CRON-UNIFY 흡수
        "hot-sync", "policy-gate",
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
        "immunity-ast-grep",
        # 261225 TIMER-CRON-UNIFY 흡수
        "net-zero-timer-gate", "capacity-guard", "nas-snapshot", "github-backup-daily", "nas-nightly-rsync",
        "backup-orchestrator-am", "backup-orchestrator-pm", "ui-zero-daily-audit", "run-all-gates-daily",
        "yt-daily-0token", "morning-pipeline", "morning-tts-brief", "weekly-rpg-report", "weekly-diet",
        "offsite-backup", "offsite-restore-test", "backup-restore-test",
        "hermes-weekly-backup", "hermes-weekly-restore-drill", "hermes-monthly-restore-drill",
    ],
}


def _should_run_daily(name: str, min_hour: int, cfg: dict | None = None) -> bool:
    now = datetime.now()
    if now.hour < min_hour:
        return False
    cfg = cfg or {}
    # 261225-P1-TIMER-CRON-UNIFY: 주간(weekday)·월간(dom)·분기(months) 크론·타이머 흡수용 날짜 필터
    wd = cfg.get("weekday")
    if wd is not None and now.weekday() not in ([wd] if isinstance(wd, int) else list(wd)):
        return False
    dom = cfg.get("dom")
    if dom is not None and now.day not in ([dom] if isinstance(dom, int) else list(dom)):
        return False
    months = cfg.get("months")
    if months is not None and now.month not in list(months):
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


# ══════════════════════ 84탄-B 자가치유 (ENABLE_HUB_SELFHEAL=0 → 1초 롤백) ══════════════════════
# 기존 3m/15m/1h/daily 버킷 안에서만 돈다(신규 파일·타이머·데몬 0개).
#  3m  : 핵심 워커 타이머 자가치유(hermes-worker/factory-supervisor) + 부팅 1분 점검
#  15m : hub_cb Half-Open(15분마다 1회 silent probe) + 침묵 고장 TTL(주말·휴장·심야 양보) +
#        401 키/쿠키 만료 우회 + 고아 크롬 킬(화이트리스트 제외)
#  1h  : 50MB 초과 로그 압축 + 24h 지난 /tmp/playwright* 무삭제 격리
#  daily: 주간 자가진단 5대 지표(weekly_self_audit.json) + restic 월 1회 모의 복구
HUB_CB_DIR = STAMP_DIR / "hub_cb"
SELFHEAL_LOG = HOME / ".hermes/logs/hub_core038_selfheal.log"
SELFHEAL_STATE = STAMP_DIR / "hub_core038_selfheal.json"
WEEKLY_AUDIT = STAMP_DIR / "weekly_self_audit.json"
ALERT_STATE = STAMP_DIR / "hub_core038_alerts.json"
BOOT_STATE = STAMP_DIR / "boot_check_last.json"
PROC = Path("/proc")

CB_FAIL_THRESHOLD = 3          # 연속 3회 실패 → 차단기 OPEN
CB_ALERT_AFTER = 2             # 연속 2회 실패부터 Apprise 1건
CB_PROBE_INTERVAL_SEC = 900    # OPEN 중 15분마다 1회 silent probe
CB_ALERT_COOLDOWN_SEC = 3600   # 알림 60분 쿨다운
WORKER_TIMERS = ("hermes-worker.timer", "factory-supervisor.timer")
CHROME_WHITELIST = ("full_app_qa", "ui_zero_daily_audit", "typst", "pdf_render", "--user-data-dir=/tmp/pw_active_")
CHROME_MIN_AGE_SEC = 300
CHROME_MIN_RSS_MB = 500
LOG_COMPRESS_BYTES = 50 * 1024 * 1024
TMP_PLAYWRIGHT_AGE_SEC = 24 * 3600
TTL_TARGETS = (
    ("state/hive_situation_brief.md", 1800),
    ("state/receipts/hub_core038_3m.json", 2700),
    ("state/receipts/hub_core038_15m.json", 5400),
    ("state/receipts/hub_core038_1h.json", 14400),
    ("state/receipts/hub_core038_daily.json", 108000),
    ("state/queue.db", 7200),
    ("state/app_health.jsonl", 1800),
    ("state/agent_state.json", 7200),
    ("logs/llm-usage.jsonl", 21600),
    ("state/restic_drill_last.json", 40 * 86400),
)
_ALERT_MEM = {}


def _selfheal_on(sub: str = "MASTER") -> bool:
    """ENABLE_HUB_SELFHEAL=0 이면 모든 자가치유 비활성(레거시 경로 100% 동일)."""
    if os.getenv("ENABLE_HUB_SELFHEAL", "1") == "0":
        return False
    if sub == "MASTER":
        return True
    return os.getenv(f"ENABLE_HUB_{sub}", "1") != "0"


def _read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {} if default is None else default


def _write_json(path: Path, data) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        pass


def _sh_log(msg: str) -> None:
    try:
        SELFHEAL_LOG.parent.mkdir(parents=True, exist_ok=True)
        with SELFHEAL_LOG.open("a", encoding="utf-8") as f:
            f.write(f"{datetime.now().isoformat(timespec='seconds')} {msg}\n")
    except Exception:
        pass




# 261225-ADVICE55: 자가수리 하루 상한 — 같은 대상은 하루 최대 3회까지만 자동 시도.
# 넘으면 서킷 오픈(오늘 중단) + 로그 1줄 + 알림 1회. 무제한으로 되돌리기: HUB_SELFHEAL_DAILY_CAP=0.
SELFHEAL_DAILY_CAP = int(os.getenv("HUB_SELFHEAL_DAILY_CAP", "3") or 3)


def _daily_cap_allow(target: str, cap: int | None = None, now: float | None = None) -> bool:
    """대상별 하루 자가수리 시도 횟수 확인·증가. 상한이면 False(서킷 오픈)."""
    _cap = SELFHEAL_DAILY_CAP if cap is None else int(cap)
    if _cap <= 0:
        return True
    now = time.time() if now is None else now
    day = datetime.fromtimestamp(now).strftime("%Y-%m-%d")
    st = _read_json(SELFHEAL_STATE, {})
    daily = st.get("daily_attempts") if isinstance(st.get("daily_attempts"), dict) else {}
    today = daily.get(day) if isinstance(daily.get(day), dict) else {}
    n = int(today.get(target, 0) or 0)
    if n >= _cap:
        _flag = f"{day}:{target}"
        if st.get("daily_circuit_open") != _flag:
            st["daily_circuit_open"] = _flag
            st["daily_attempts"] = {day: today}
            _write_json(SELFHEAL_STATE, st)
            _sh_log(f"CIRCUIT_OPEN selfheal:{target} 일일 상한 {_cap}회 도달 — 오늘 자동 재시도 중단")
            _alert_once(f"selfheal_daily_cap:{target}", "자가수리 일일 상한 도달",
                        f"{target} 자가수리 {_cap}회/일 상한 — 오늘 자동 재시도 중단(수동 확인 필요)",
                        now=now)
        return False
    today[target] = n + 1
    st["daily_attempts"] = {day: today}
    _write_json(SELFHEAL_STATE, st)
    return True


def _apprise_send(title: str, body: str) -> bool:
    url = os.getenv("HUB_APPRISE_URL", "ntfy://127.0.0.1:8093/jiwoo-alert")
    try:
        import apprise  # type: ignore
        ap = apprise.Apprise()
        ap.add(url)
        if ap.notify(title=title, body=body):
            return True
    except Exception:
        pass
    try:
        r = subprocess.run(["n100-notify", title, body], capture_output=True, text=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def _alert_once(key: str, title: str, body: str, now: float | None = None,
                cooldown: float = CB_ALERT_COOLDOWN_SEC) -> bool:
    """같은 key 알림은 cooldown 안에 Apprise 1건만(상태 파일로 프로세스 간 유지)."""
    now = time.time() if now is None else now
    st = _read_json(ALERT_STATE, {})
    last = max(float(st.get(key, 0) or 0), float(_ALERT_MEM.get(key, 0) or 0))
    if last and now - last < cooldown:
        return False
    _ALERT_MEM[key] = now
    st[key] = now
    _write_json(ALERT_STATE, st)
    _sh_log(f"ALERT {key}: {title} — {str(body)[:200]}")
    return _apprise_send(title, body)


# ── 1) 핵심 워커 타이머 자가치유 (3m) ─────────────────────────
def _unit_active(unit: str) -> bool:
    try:
        r = subprocess.run(["systemctl", "--user", "is-active", unit], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() == "active"
    except Exception:
        return False


def _systemctl_user(action: str, unit: str) -> int:
    try:
        r = subprocess.run(["systemctl", "--user", action, unit], capture_output=True, text=True, timeout=15)
        return r.returncode
    except Exception:
        return 1


def _unit_enabled(unit: str) -> str:
    try:
        r = subprocess.run(["systemctl", "--user", "is-enabled", unit], capture_output=True, text=True, timeout=10)
        return (r.stdout or "").strip()
    except Exception:
        return ""


def _hook_worker_timers(now: float | None = None) -> list:
    if not _selfheal_on("WORKER_TIMER_HEAL"):
        return []
    # 261225-P1-WIRE-URGENT-5PACK: disable 된 타이머는 start 만으론 UnitFileState 가 disabled 로 남아
    # 부팅·재기동 후 다시 꺼진다 → is-enabled 까지 보고 enable 복구. 1초 롤백: WIRE_URGENT_V1=0(기존 start 경로만).
    wire_v1 = os.getenv("WIRE_URGENT_V1", "1").strip().lower() not in {"0", "false", "off", "no"}
    out = []
    for unit in WORKER_TIMERS:
        active = _unit_active(unit)
        enabled = _unit_enabled(unit) if wire_v1 else ""
        need_enable = wire_v1 and enabled not in ("enabled", "enabled-runtime", "static", "")
        if active and not need_enable:
            continue
        if not _daily_cap_allow(f"worker_timer:{unit}", now=now):
            out.append({"name": f"selfheal:worker-timer:{unit}", "rc": 1,
                        "tail": f"daily_cap_reached({SELFHEAL_DAILY_CAP}/day)"})
            continue
        steps = []
        rc_en = 0
        if need_enable:
            rc_en = _systemctl_user("enable", unit)
            steps.append(f"enable rc={rc_en}")
        rc_st = 0
        if not active:
            rc_st = _systemctl_user("start", unit)
            steps.append(f"start rc={rc_st}")
        rc = 0 if (rc_en == 0 and rc_st == 0) else 1
        _sh_log(f"WORKER_TIMER_HEAL {unit} active={active} enabled={enabled or '?'} → {' '.join(steps)}")
        out.append({"name": f"selfheal:worker-timer:{unit}", "rc": rc,
                    "tail": f"active={active} enabled={enabled or '?'} → {' '.join(steps)}"})
        if rc != 0:
            _alert_once(f"worker_timer:{unit}", "워커 타이머 자가치유 실패",
                        f"{unit} 자가치유 실패: {' '.join(steps)}", now=now)
    return out


# ── 5) 부팅 1분 점검 훅 (3m, OnBootSec=1min) ─────────────────────────
def _boot_id() -> str:
    try:
        return (PROC / "sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def _uptime_sec() -> float:
    try:
        return float((PROC / "uptime").read_text(encoding="utf-8").split()[0])
    except Exception:
        return 1e9


def _http_status(url: str, timeout: int = 5) -> int:
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return int(getattr(r, "status", 200))
    except Exception as exc:
        return int(getattr(exc, "code", 0) or 0)


def _hook_boot_check(now: float | None = None) -> list:
    if not _selfheal_on("BOOT_CHECK"):
        return []
    bid = _boot_id()
    if not bid:
        return []
    prev = _read_json(BOOT_STATE, {})
    if prev.get("boot_id") == bid:
        return []
    up = _uptime_sec()
    rec = {"boot_id": bid, "ts": datetime.now().isoformat(timespec="seconds"), "uptime_sec": round(up, 1)}
    if up > 900:
        rec["skipped"] = "late_after_900s"
        _write_json(BOOT_STATE, rec)
        return [{"name": "selfheal:boot-check", "rc": 0, "tail": f"skipped late uptime={int(up)}s"}]
    checks = {"dashboard_8082": _http_status("http://127.0.0.1:8082/health")}
    checks["hermes-worker.timer"] = "active" if _unit_active("hermes-worker.timer") else "inactive"
    checks["factory-supervisor.timer"] = "active" if _unit_active("factory-supervisor.timer") else "inactive"
    try:
        checks["root_free_gb"] = round(shutil.disk_usage(str(HOME)).free / 1e9, 1)
    except Exception:
        checks["root_free_gb"] = None
    try:
        checks["nas_mounted"] = os.path.ismount("/mnt/nas_10tb")
    except Exception:
        checks["nas_mounted"] = False
    bad = []
    if checks["dashboard_8082"] != 200:
        bad.append(f"dashboard={checks['dashboard_8082']}")
    if checks["hermes-worker.timer"] != "active":
        bad.append("hermes-worker.timer inactive")
    if checks["factory-supervisor.timer"] != "active":
        bad.append("factory-supervisor.timer inactive")
    if checks["root_free_gb"] is not None and checks["root_free_gb"] < 2.0:
        bad.append("root_free<2GB")
    rec.update(checks=checks, ok=not bad, problems=bad)
    _write_json(BOOT_STATE, rec)
    _sh_log(f"BOOT_CHECK ok={not bad} {checks} problems={bad}")
    if bad:
        _alert_once("boot_check", "부팅 1분 점검 이상", "; ".join(bad), now=now)
    return [{"name": "selfheal:boot-check", "rc": 0 if not bad else 1,
             "tail": json.dumps(checks, ensure_ascii=False)[:200]}]


# ── 2) hub_cb Half-Open (15분마다 1회 silent probe, 60분 알림 쿨다운) ─────────────────────────
def _cb_path(name: str) -> Path:
    return HUB_CB_DIR / f"{name}.json"


def _cb_load(name: str) -> dict:
    d = _read_json(_cb_path(name), {})
    return d if isinstance(d, dict) else {}


def _cb_save(name: str, rec: dict) -> None:
    _write_json(_cb_path(name), rec)


def _cb_check(name: str, now: float):
    """(skip, probe, rec): OPEN이고 다음 probe 시각 전이면 skip, 시각이 지났으면 probe 1회 허용."""
    if not _selfheal_on("CB"):
        return False, False, {}
    rec = _cb_load(name)
    if not rec:
        return False, False, {}
    state = rec.get("state", "closed")
    nxt = float(rec.get("next_probe_at", rec.get("open_until", 0)) or 0)
    if state == "open":
        if now < nxt:
            return True, False, rec
        rec["state"] = "half_open"
        rec["updated_at"] = now
        _cb_save(name, rec)
        return False, True, rec
    if state == "half_open":
        return False, True, rec
    return False, False, rec


def _cb_record(name: str, ok: bool, rc: int, tail: str, now: float, probe: bool = False) -> None:
    if not _selfheal_on("CB"):
        return
    rec = _cb_load(name) or {"consecutive_failures": 0, "consecutive_successes": 0, "state": "closed",
                             "next_probe_at": 0.0, "open_until": 0.0, "trip_count": 0}
    if ok:
        rec["consecutive_failures"] = 0
        rec["consecutive_successes"] = int(rec.get("consecutive_successes", 0)) + 1
        rec["state"] = "closed"
        rec["open_until"] = 0.0
        rec["next_probe_at"] = 0.0
        rec["fails"] = 0
        rec["last_rc"] = rc
        rec["last_tail"] = (tail or "")[-200:]
        if probe:
            rec["recovered_at"] = now
    else:
        fails = int(rec.get("consecutive_failures", 0)) + 1
        rec["consecutive_failures"] = fails
        rec["consecutive_successes"] = 0
        rec["last_rc"] = rc
        rec["last_tail"] = (tail or "")[-200:]
        if fails >= CB_FAIL_THRESHOLD or probe:
            rec["state"] = "open"
            rec["next_probe_at"] = now + CB_PROBE_INTERVAL_SEC
            rec["open_until"] = rec["next_probe_at"]
            rec["trip_count"] = int(rec.get("trip_count", 0)) + 1
            rec.setdefault("opened_at", now)
        rec["fails"] = fails
        if fails >= CB_ALERT_AFTER:
            _alert_once(f"hub_cb:{name}", "허브 작업 연속 실패",
                        f"{name} 연속 {fails}회 실패(rc={rc}) — 15분마다 1회 자동 재시도. "
                        f"최근: {(tail or '').strip()[-120:]}", now=now, cooldown=CB_ALERT_COOLDOWN_SEC)
    rec["updated_at"] = now
    _cb_save(name, rec)


# ── 3) 침묵 고장 TTL (주말·휴장일 PAUSE, 심야 00~05:59 4배 양보) ─────────────────────────
def _market_holiday_today(now_dt: datetime) -> bool:
    for p in (HOME / ".hermes/config/market_holidays.json", STAMP_DIR / "market_holidays.json"):
        if p.exists():
            d = _read_json(p, {})
            if isinstance(d, dict):
                days = d.get("KRX") or d.get("NYSE") or d.get("days") or []
            elif isinstance(d, list):
                days = d
            else:
                days = []
            if now_dt.strftime("%Y-%m-%d") in [str(x)[:10] for x in days]:
                return True
    return False


def _ttl_window(now_dt: datetime):
    """(mode, scale): 주말·휴장일 → pause(오탐 0%), 심야(00~05:59) → night(임계 4배), 그 외 active."""
    if os.getenv("HUB_TTL_FORCE", "0") == "1":
        return "active", 1.0
    if now_dt.weekday() >= 5:
        return "pause", 0.0
    if _market_holiday_today(now_dt):
        return "pause", 0.0
    if now_dt.hour < 6:
        return "night", 4.0
    return "active", 1.0


def _hook_ttl_watch(now: float | None = None) -> list:
    if not _selfheal_on("TTL_WATCH"):
        return []
    now = time.time() if now is None else now
    now_dt = datetime.fromtimestamp(now)
    mode, scale = _ttl_window(now_dt)
    if mode == "pause":
        reason = "weekend" if now_dt.weekday() >= 5 else "holiday"
        return [{"name": "selfheal:ttl-watch", "rc": 0, "tail": f"paused:{reason}"}]
    stale = []
    for rel, max_age in TTL_TARGETS:
        p = HOME / ".hermes" / rel
        try:
            age = now - p.stat().st_mtime
        except OSError:
            continue  # 아직 없는 파일은 오탐 방지 위해 건너뜀
        limit = max_age * scale
        if age > limit:
            stale.append((rel, int(age), int(limit)))
    if not stale:
        return [{"name": "selfheal:ttl-watch", "rc": 0, "tail": f"ok mode={mode}"}]
    out = []
    for rel, age, limit in stale:
        _alert_once(f"ttl:{rel}", "침묵 고장 TTL 초과",
                    f"{rel} 마지막 갱신 {age // 60}분 전 (기준 {limit // 60}분, mode={mode})", now=now)
        out.append({"name": f"selfheal:ttl:{Path(rel).name}", "rc": 1,
                    "tail": f"stale {age // 60}m > {limit // 60}m"})
    return out


# ── 4) 401 키/쿠키 만료 우회 (15m) ─────────────────────────
def _auth_401_check() -> dict:
    d = _read_json(STAMP_DIR / "auth_health.json", {})
    problems = []
    ns = str(d.get("naver_status") or "")
    if ns and ns != "OK_NO_RECENT_401" and any(k in ns.upper() for k in ("401", "EXPIRED", "FAIL")):
        problems.append(f"naver={ns}")
    for it in ((d.get("oauth") or {}).get("failed") or []):
        if isinstance(it, dict) and it.get("why") not in ("no_refresh_endpoint",):
            problems.append(f"oauth:{it.get('account')}")
    return {"problems": problems, "naver_status": ns}


def _auth_bypass_active(now: float | None = None) -> bool:
    now = time.time() if now is None else now
    st = _read_json(SELFHEAL_STATE, {})
    return float(st.get("auth_401_bypass_until", 0) or 0) > now


def _hook_auth_401(now: float | None = None) -> list:
    if not _selfheal_on("AUTH_401"):
        return []
    now = time.time() if now is None else now
    r = _auth_401_check()
    if not r["problems"]:
        return []
    st = _read_json(SELFHEAL_STATE, {})
    st["auth_401_bypass_until"] = now + 1800
    st["auth_401_seen"] = r["problems"][:5]
    st["auth_401_ts"] = now
    _write_json(SELFHEAL_STATE, st)
    _sh_log(f"AUTH_401_BYPASS {r['problems'][:5]}")
    _alert_once("auth_401", "키/쿠키 401 만료 — 우회 모드",
                "401 감지: " + ", ".join(r["problems"][:5]) + " (30분 차단기 우회 · 알림 6시간 1회)",
                now=now, cooldown=21600)
    return [{"name": "selfheal:auth-401", "rc": 0, "tail": "bypass:" + ",".join(r["problems"][:3])[:120]}]


# ── 6) 고아 크롬 킬 (15m) — 화이트리스트 절대 제외 ─────────────────────────
def _proc_info(pid: int):
    try:
        stat = (PROC / str(pid) / "stat").read_text(encoding="utf-8", errors="ignore")
        rp = stat.rfind(")")
        fields = stat[rp + 2:].split()
        comm = stat[stat.find("(") + 1:rp]
        cmd = (PROC / str(pid) / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "ignore")
        statm = (PROC / str(pid) / "statm").read_text(encoding="utf-8").split()
        return {"pid": pid, "comm": comm, "cmdline": cmd.strip(),
                "start_ticks": float(fields[19]), "rss_pages": int(statm[1])}
    except Exception:
        return None


def _clk_tck() -> float:
    try:
        return float(os.sysconf("SC_CLK_TCK"))
    except Exception:
        return 100.0


def _flock_pids() -> set:
    out = set()
    try:
        for ln in (PROC / "locks").read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = ln.split()
            if len(parts) >= 6 and parts[1] == "FLOCK":
                try:
                    out.add(int(parts[4]))
                except ValueError:
                    pass
    except Exception:
        pass
    return out


def _proc_ancestors(pid: int) -> set:
    out = set()
    cur = pid
    for _ in range(10):
        out.add(cur)
        try:
            stat = (PROC / str(cur) / "stat").read_text(encoding="utf-8", errors="ignore")
            ppid = int(stat[stat.rfind(")") + 2:].split()[1])
        except Exception:
            break
        if ppid <= 1 or ppid in out:
            break
        cur = ppid
    return out


def _chrome_whitelisted(cmd: str) -> bool:
    return any(w in cmd for w in CHROME_WHITELIST)


def _kill_pid(pid: int) -> None:
    try:
        os.kill(pid, signal.SIGTERM)
    except Exception:
        return
    deadline = time.time() + 3
    while time.time() < deadline:
        if not (PROC / str(pid)).exists():
            break
        time.sleep(0.2)
    if (PROC / str(pid)).exists():
        try:
            os.kill(pid, signal.SIGKILL)
        except Exception:
            pass


def _chrome_orphan_kill(now: float | None = None, dry_run: bool = False) -> list:
    if not _selfheal_on("CHROME_KILL"):
        return []
    now = time.time() if now is None else now
    bt = 0.0
    try:
        for ln in (PROC / "stat").read_text(encoding="utf-8", errors="ignore").splitlines():
            if ln.startswith("btime "):
                bt = float(ln.split()[1])
                break
    except Exception:
        bt = 0.0
    tck = _clk_tck()
    try:
        page_mb = os.sysconf("SC_PAGE_SIZE") / 1048576.0
    except Exception:
        page_mb = 4096 / 1048576.0
    holders = _flock_pids()
    killed = []
    try:
        pids = [int(d.name) for d in PROC.iterdir() if d.name.isdigit()]
    except Exception:
        pids = []
    for pid in pids:
        info = _proc_info(pid)
        if not info:
            continue
        low = (info["comm"] + " " + info["cmdline"]).lower()
        if "chrome" not in low and "chromium" not in low:
            continue
        if _chrome_whitelisted(info["cmdline"]):
            continue  # QA·typst·pdf_render·pw_active 화이트리스트 절대 제외
        rss_mb = info["rss_pages"] * page_mb
        age = now - (bt + info["start_ticks"] / tck)
        if age < CHROME_MIN_AGE_SEC or rss_mb <= CHROME_MIN_RSS_MB:
            continue
        if holders and (holders & _proc_ancestors(pid)):
            continue  # 활성 flock 보유 PID(+조상) 절대 제외
        rec = {"pid": pid, "age_sec": int(age), "rss_mb": int(rss_mb), "cmd": info["cmdline"][:120]}
        killed.append(rec)
        _sh_log(f"CHROME_KILL{' (dry)' if dry_run else ''} {rec}")
        if not dry_run:
            _kill_pid(pid)
    return killed


# ── 7) 50MB 초과 로그 압축 + 24h 지난 /tmp/playwright* 격리 (1h) ─────────────────────────
def _hook_log_tmp_gc(now: float | None = None) -> list:
    if not _selfheal_on("LOG_GC"):
        return []
    now = time.time() if now is None else now
    compressed, moved, errors = [], [], 0
    logs_dir = HOME / ".hermes/logs"
    for p in list(logs_dir.glob("*.log")) + list(STAMP_DIR.glob("*.log")):
        try:
            st = p.stat()
            if st.st_size <= LOG_COMPRESS_BYTES:
                continue
            gz = p.with_suffix(p.suffix + ".gz")
            with open(p, "rb") as src, gzip.open(gz, "wb") as dst:
                shutil.copyfileobj(src, dst, length=1024 * 1024)
            with open(p, "r+b") as fh2:
                fh2.truncate(0)  # copytruncate: 기록 중인 append 핸들 유지
            compressed.append({"path": str(p), "bytes": st.st_size})
            _sh_log(f"LOG_COMPRESS {p} {st.st_size}")
        except Exception as exc:
            errors += 1
            _sh_log(f"LOG_COMPRESS_ERR {p} {type(exc).__name__}")
    tmp_root = Path(os.getenv("HUB_TMP_DIR", "/tmp"))
    arc = HOME / ".hermes/archive/tmp_playwright_gc" / time.strftime("%Y%m%d", time.localtime(now))
    try:
        cands = list(tmp_root.glob("playwright*"))
    except Exception:
        cands = []
    for p in cands:
        try:
            if now - p.stat().st_mtime < TMP_PLAYWRIGHT_AGE_SEC:
                continue
            arc.mkdir(parents=True, exist_ok=True)
            dst = arc / p.name
            if dst.exists():
                dst = arc / f"{p.name}.{int(now)}"
            shutil.move(str(p), str(dst))
            moved.append(str(p))
        except Exception:
            errors += 1
    if compressed or moved or errors:
        _sh_log(f"LOG_TMP_GC compressed={len(compressed)} moved={len(moved)} errors={errors}")
        return [{"name": "selfheal:log-tmp-gc", "rc": 0 if errors == 0 else 1,
                 "tail": f"compressed={len(compressed)} moved={len(moved)} errors={errors}"}]
    return []


# ── 8) 주간 자가진단 5대 지표 (daily, 6일 경과 시 1회) ─────────────────────────
def _dir_count(p: Path) -> int:
    try:
        if p.is_dir():
            return sum(1 for _ in p.iterdir())
    except Exception:
        pass
    return 0


def _hook_weekly_audit(now: float | None = None) -> list:
    if not _selfheal_on("WEEKLY_AUDIT"):
        return []
    now = time.time() if now is None else now
    prev = _read_json(WEEKLY_AUDIT, {})
    last = float(prev.get("ts_epoch", 0) or 0)
    if last and now - last < 6 * 86400:
        return []
    metrics = {}
    try:
        la = os.getloadavg()
        metrics["load"] = {"load1": round(la[0], 2), "load5": round(la[1], 2), "load15": round(la[2], 2)}
    except Exception:
        metrics["load"] = {}
    try:
        for ln in (PROC / "meminfo").read_text(encoding="utf-8").splitlines():
            if ln.startswith("MemAvailable:"):
                metrics["mem_available_mb"] = round(int(ln.split()[1]) / 1024.0, 1)
                break
    except Exception:
        metrics["mem_available_mb"] = None
    q = HOME / ".hermes/local_queue/백로그_큐"
    doing = 0
    try:
        if (q / "진행중").is_dir():
            doing = sum(_dir_count(d) for d in (q / "진행중").iterdir() if d.is_dir())
    except Exception:
        pass
    metrics["queue"] = {"wait": _dir_count(q / "대기"), "hold": _dir_count(q / "보류"),
                        "propose": _dir_count(q / "제안함"), "doing": doing}
    hub = {}
    for g in ("3m", "15m", "1h", "daily"):
        rp = RECEIPT_DIR / f"hub_core038_{g}.json"
        try:
            hub[g] = round((now - rp.stat().st_mtime) / 60.0, 1)
        except OSError:
            hub[g] = None
    open_cb = []
    try:
        if HUB_CB_DIR.is_dir():
            for p in HUB_CB_DIR.glob("*.json"):
                if p.name == "_hysteresis.json":
                    continue
                d = _read_json(p, {})
                if float(d.get("open_until", 0) or 0) > now:
                    open_cb.append(p.stem)
    except Exception:
        pass
    metrics["hub"] = {"receipt_age_min": hub, "cb_open": open_cb}
    try:
        du = shutil.disk_usage(str(HOME))
        metrics["disk"] = {"root_free_gb": round(du.free / 1e9, 1),
                           "root_used_pct": round(du.used * 100.0 / du.total, 1)}
    except Exception:
        metrics["disk"] = {}
    rd = _read_json(STAMP_DIR / "restic_drill_last.json", {})
    metrics["backup"] = {"restic_drill_ok": bool(rd.get("ok")), "restic_ts": rd.get("ts")}
    warn = []
    if metrics["load"].get("load1", 0) >= 15:
        warn.append("load1>=15")
    if metrics.get("mem_available_mb") is not None and metrics["mem_available_mb"] < 400:
        warn.append("mem<400MB")
    if open_cb:
        warn.append("cb_open:" + ",".join(open_cb[:3]))
    if metrics["disk"].get("root_used_pct", 0) >= 90:
        warn.append("disk>=90%")
    if not metrics["backup"]["restic_drill_ok"]:
        warn.append("restic_drill_not_ok")
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "ts_epoch": now,
           "week": datetime.fromtimestamp(now).strftime("%G-W%V"),
           "metrics": metrics, "warnings": warn, "status": "warn" if warn else "ok"}
    _write_json(WEEKLY_AUDIT, rec)
    _sh_log(f"WEEKLY_AUDIT status={rec['status']} warnings={warn}")
    return [{"name": "selfheal:weekly-audit", "rc": 0,
             "tail": rec["status"] + (":" + ",".join(warn[:3]) if warn else "")}]


# ── 9) restic 월 1회 모의 복구 (daily) ─────────────────────────
def _hook_restic_monthly(now: float | None = None) -> list:
    if not _selfheal_on("RESTIC_MONTHLY"):
        return []
    now = time.time() if now is None else now
    rd = _read_json(STAMP_DIR / "restic_drill_last.json", {})
    last_epoch = 0.0
    try:
        if rd.get("ts_epoch"):
            last_epoch = float(rd["ts_epoch"])
        elif rd.get("ts"):
            last_epoch = datetime.fromisoformat(str(rd["ts"])).timestamp()
    except Exception:
        last_epoch = 0.0
    if rd.get("ok") and last_epoch and now - last_epoch < 30 * 86400:
        return []
    script = SCRIPTS / "restic_auto_drill.py"
    if not script.exists():
        return []
    try:
        r = subprocess.run(["/usr/bin/python3", str(script)], capture_output=True, text=True, timeout=300)
        rc = r.returncode
    except Exception:
        rc = 1
    _sh_log(f"RESTIC_MONTHLY_DRILL rc={rc}")
    if rc != 0:
        _alert_once("restic_monthly", "restic 월 1회 모의 복구 실패", f"restic_auto_drill.py rc={rc}",
                    now=now, cooldown=21600)
    return [{"name": "selfheal:restic-monthly", "rc": 0 if rc == 0 else 1, "tail": f"restic_auto_drill rc={rc}"}]


def _hook_hive_watchdog(now: float | None = None) -> list:
    """261225-P1-HIVE-PEER-WATCHDOG: 2홉 이중 링 · 이종 교차감사 · 큐 전이 직결 (3m 버킷, 새 데몬 0)."""
    if os.getenv("HIVE_RING_V1", "1") == "0":
        return []
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from zr_modules import hive_peer_watchdog as _hpw
        res = _hpw.tick(now=now)
        tail = str(res.get("brief_line") or res.get("skipped") or "")[:240]
        return [{"name": "hive:peer-watchdog", "rc": 0 if res.get("ok") else 1, "tail": tail}]
    except Exception as exc:  # noqa: BLE001
        _sh_log(f"HIVE_WATCHDOG_ERR {type(exc).__name__}: {exc}")
        return [{"name": "hive:peer-watchdog", "rc": 1, "tail": f"{type(exc).__name__}: {str(exc)[:160]}"}]


def _hook_periodic_audit(now: float | None = None) -> list:
    """261225-P1-PERIODIC-AUDIT-LOOP: 6h 0토큰 주기 감사+자가복구 (1h 버킷에서 6h 마다 1회)."""
    if os.getenv("PERIODIC_AUDIT_V1", "1") == "0" or os.getenv("AUDIT_LOOP_V1", "1") == "0":
        return []
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from zr_modules import periodic_audit as _pa
        res = _pa.tick(now=now)
        if res.get("skipped"):
            return []
        tail = str(res.get("brief_line") or res.get("skipped") or "")[:240]
        return [{"name": "audit:periodic", "rc": 0, "tail": tail}]
    except Exception as exc:  # noqa: BLE001
        _sh_log(f"PERIODIC_AUDIT_ERR {type(exc).__name__}: {exc}")
        return [{"name": "audit:periodic", "rc": 1, "tail": f"{type(exc).__name__}: {str(exc)[:160]}"}]


def _hook_anomaly_15m(now: float | None = None) -> list:
    """261225-P1-ANOMALY15M-NOATIME: Anomaly AI 감독관 15분 직결 (15m 버킷, 새 타이머 0).

    900초 스로틀은 anomaly_supervisor 자체(anomaly_last.json)가 쥔다. 15분 타이머는 지터가 있어
    now-last 가 900초에 몇 초 못 미치면 not_due 로 건너뛰므로, 여기서는 600초 가드만 보고
    force=True 로 1회 기록한다. periodic_audit(1h 훅)도 tick() 을 부르지만 그쪽은 비-force 라
    15분 훅이 남긴 ts_epoch(<=900초)에 걸려 중복 실행되지 않는다(15분 훅이 꺼져 있으면 1h 경로가 그대로 동작).
    롤백: ANOMALY15M_V1=0 → 이 훅만 건너뜀."""
    if os.getenv("ANOMALY15M_V1", "1") == "0":
        return []
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from zr_modules import anomaly_supervisor as _asup
        now = time.time() if now is None else float(now)
        last_path = STAMP_DIR / "anomaly_last.json"
        last = _read_json(last_path, {})
        if now - float(last.get("ts_epoch") or 0) < 600:
            return []
        # 선점(claim): tick 은 상태를 끝에서야 쓰므로, 그 사이 1h periodic_audit 경로(비-force)나
        # 재기동된 1h 허브가 같은 900초 창을 통과해 중복 실행되는 경합을 막는다(anomaly_last 는 스로틀 전용).
        _write_json(last_path, {"ts_epoch": now,
                                "ts": datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"),
                                "severity": "RUNNING", "claim": "anomaly15m"})
        res = _asup.tick(now=now, force=True)
        if res.get("skipped"):
            return []
        tail = str(res.get("brief_line") or "")[:240]
        return [{"name": "anomaly:supervisor-15m", "rc": 0 if res.get("ok") else 1, "tail": tail}]
    except Exception as exc:  # noqa: BLE001
        _sh_log(f"ANOMALY15M_ERR {type(exc).__name__}: {exc}")
        return [{"name": "anomaly:supervisor-15m", "rc": 1, "tail": f"{type(exc).__name__}: {str(exc)[:160]}"}]


def _hook_high_load_probe(now: float | None = None) -> list:
    """261225-P1-LOAD-DISTRIBUTE-0TOK: load5>=15 이면 CPU 상위 5개·고아 폭주를 0토큰 기록
    (zr_modules/load_probe.py · state/high_load_probes.jsonl). 정상이면 즉시 패스. 롤백: LOAD_PROBE_V1=0."""
    if os.getenv("LOAD_PROBE_V1", "1") == "0":
        return []
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from zr_modules import load_probe as _lp
        res = _lp.probe(now=now)
        if res.get("skipped"):
            return []
        tail = (f"load5={res.get('load5')} top5={len(res.get('top') or [])} "
                f"killed={len(res.get('killed') or [])} "
                f"hints={','.join(res.get('hints') or [])[:80]}")
        if res.get("alert"):
            _alert_once("high_load_probe", "N100 과부하 원인 프로브",
                        f"load5={res.get('load5')} · {str(res.get('top_line') or '')[:300]}",
                        now=now, cooldown=3600)
        return [{"name": "load:probe", "rc": 0 if res.get("ok") else 1, "tail": tail[:240]}]
    except Exception as exc:  # noqa: BLE001
        _sh_log(f"LOAD_PROBE_ERR {type(exc).__name__}: {exc}")
        return [{"name": "load:probe", "rc": 1, "tail": f"{type(exc).__name__}: {str(exc)[:160]}"}]


def _hook_state_db_rotate(now: float | None = None) -> list:
    """261225-P1-STORAGE: 봇 state.db 7일 회전(주간, 0토큰). STATE_DB_ROTATE_V1=0 롤백."""
    if os.getenv("STATE_DB_ROTATE_V1", "1") == "0":
        return []
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from zr_modules import state_db_rotate as _sdr
        res = _sdr.tick(now=now)
        tail = str(res.get("brief_line") or res.get("skipped") or "")[:200]
        return [{"name": "selfheal:state-db-rotate", "rc": 0 if res.get("ok") else 1, "tail": tail}]
    except Exception as exc:  # noqa: BLE001
        _sh_log(f"STATE_DB_ROTATE_ERR {type(exc).__name__}: {exc}")
        return [{"name": "selfheal:state-db-rotate", "rc": 1, "tail": f"{type(exc).__name__}: {str(exc)[:160]}"}]


def _run_selfheal_hooks(group: str) -> list:
    if not _selfheal_on("MASTER"):
        return []
    out = []
    if group == "3m":
        out += _hook_worker_timers()
        out += _hook_boot_check()
        out += _hook_hive_watchdog()
    elif group == "15m":
        out += _hook_anomaly_15m()
        out += _hook_ttl_watch()
        out += _hook_auth_401()
        out += _hook_high_load_probe()
        killed = _chrome_orphan_kill()
        if killed:
            out.append({"name": "selfheal:chrome-kill", "rc": 0,
                        "tail": f"killed={len(killed)} pids={[k['pid'] for k in killed][:5]}"})
    elif group == "1h":
        out += _hook_log_tmp_gc()
        out += _hook_periodic_audit()
    elif group == "daily":
        out += _hook_weekly_audit()
        out += _hook_state_db_rotate()
        out += _hook_restic_monthly()
    return out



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

    hook_results = []
    if not dry_run:
        try:
            hook_results = _run_selfheal_hooks(group)
        except Exception as exc:  # 자가치유 훅이 허브 본체를 막지 않는다
            hook_results = [{"name": "selfheal:hooks", "rc": 1, "tail": type(exc).__name__}]
    results = []
    worst = 0
    t0 = time.monotonic()

    _tc_unify = os.getenv("TIMER_CRON_UNIFY_V1", "1").strip().lower() not in {"0", "false", "off", "no"}
    for name in GROUPS[group]:
        if not _tc_unify and name in TIMER_CRON_UNIFY_ITEMS:
            print(f"{name}: skipped (TIMER_CRON_UNIFY_V1=0)")
            continue
        cfg = ITEMS[name]
        if group == "daily":
            if not _should_run_daily(name, cfg.get("min_hour", 0), cfg):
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

        now_ts = time.time()
        cb_probe = False
        if not dry_run:
            cb_skip, cb_probe, cb_rec = _cb_check(name, now_ts)
            if cb_skip:
                remain = int(float(cb_rec.get("next_probe_at", cb_rec.get("open_until", 0)) or 0) - now_ts)
                print(f"{name}: circuit_open_skip (next_probe {remain}s)")
                results.append({"name": name, "rc": 0, "tail": "circuit_open_skip"})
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
        if not dry_run:
            # rc=2 는 기존 허브 규약의 '소프트 경고'(부분 실패) — 차단기는 hard 실패(norm==1)만 연다.
            cb_ok = norm in (0, 2)
            if not cb_ok and _selfheal_on("AUTH_401") and "401" in (tail or "") and _auth_bypass_active(now_ts):
                cb_ok = True  # 401 키/쿠키 만료는 차단기를 열지 않고 우회
                _sh_log(f"AUTH_401_BYPASS_ITEM {name} rc={rc}")
            _cb_record(name, cb_ok, rc, tail, now_ts, probe=cb_probe)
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
        "results": hook_results + results,
    }
    (RECEIPT_DIR / f"hub_core038_{group}.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    return worst


def selftest() -> int:
    """261225-P1-ANOMALY15M-NOATIME: 15m 직결 훅 합성 검증(실제 state 미변경)."""
    import tempfile

    src = Path(__file__).read_text(encoding="utf-8", errors="ignore")
    assert "_hook_anomaly_15m" in src and 'elif group == "15m":' in src, "15분 훅 라우팅 누락"

    global STAMP_DIR
    orig_stamp = STAMP_DIR
    with tempfile.TemporaryDirectory() as td:
        h = Path(td) / "hermes"
        (h / "state").mkdir(parents=True, exist_ok=True)
        STAMP_DIR = h / "state"
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from zr_modules import anomaly_supervisor as _asup
        orig_hermes = _asup.DEFAULT_HERMES
        try:
            _asup.DEFAULT_HERMES = h
            now = time.time()

            os.environ["ANOMALY15M_V1"] = "0"
            assert _hook_anomaly_15m(now=now) == [], "ANOMALY15M_V1=0 롤백 실패"
            os.environ.pop("ANOMALY15M_V1", None)

            out = _hook_anomaly_15m(now=now)
            assert len(out) == 1 and out[0]["name"] == "anomaly:supervisor-15m" and out[0]["rc"] == 0, out
            diag = json.loads((h / "state" / "stall_diagnosis.json").read_text(encoding="utf-8"))
            assert {"ts", "severity", "anomaly_metrics", "suspected_root", "recommended_action"} <= set(diag), diag
            last = json.loads((h / "state" / "anomaly_last.json").read_text(encoding="utf-8"))
            assert abs(float(last["ts_epoch"]) - now) < 2 and last.get("claim") is None, last
            assert last.get("severity") in ("OK", "WARN", "STALL"), last

            # 선점 확인: tick 실행 전에 anomaly_last 에 RUNNING claim 이 먼저 기록돼 1h 경로가 not_due 로 막힌다
            orig_tick = _asup.tick
            seen = {}

            def _probe_tick(*a, **kw):
                seen["last"] = json.loads((h / "state" / "anomaly_last.json").read_text(encoding="utf-8"))
                return orig_tick(*a, **kw)

            _asup.tick = _probe_tick
            try:
                out_claim = _hook_anomaly_15m(now=now + 610)
            finally:
                _asup.tick = orig_tick
            assert seen.get("last", {}).get("claim") == "anomaly15m", seen
            assert seen.get("last", {}).get("severity") == "RUNNING", seen
            assert len(out_claim) == 1 and out_claim[0]["name"] == "anomaly:supervisor-15m", out_claim
            # claim 이 기록된 순간 1h periodic_audit 경로(비-force)는 not_due → 중복 실행 0
            assert _asup.tick(now=now + 611).get("skipped") == "not_due"
            res_claim = json.loads((h / "state" / "anomaly_last.json").read_text(encoding="utf-8"))
            assert res_claim.get("claim") is None and abs(float(res_claim["ts_epoch"]) - (now + 610)) < 2, res_claim

            # 600초 가드: 15분 타이머 지터/동시 호출로 중복 기록하지 않는다
            assert _hook_anomaly_15m(now=now + 650) == [], "600초 가드 실패"

            # 15분 뒤(=900초)에는 다시 실행된다
            out2 = _hook_anomaly_15m(now=now + 1520)
            assert len(out2) == 1 and out2[0]["name"] == "anomaly:supervisor-15m", out2
        finally:
            _asup.DEFAULT_HERMES = orig_hermes
            STAMP_DIR = orig_stamp

    print("TIMER_HUB_CORE038_SELFTEST PASS: anomaly15m 라우팅·롤백(ANOMALY15M_V1=0)·600s가드·선점(claim)으로 1h 중복0·900s재실행")
    return 0


if __name__ == "__main__":
    if "--list" in sys.argv:
        print(json.dumps(GROUPS, ensure_ascii=False))
        raise SystemExit(0)
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    dry = "--dry-run" in sys.argv
    grp = [a.split("=", 1)[1] for a in sys.argv if a.startswith("--group=")]
    if grp and grp[0] == "5m":
        grp[0] = "3m"
    if not grp or grp[0] not in GROUPS:
        print("usage: --group=3m|15m|1h|daily [--dry-run] [--list]")
        raise SystemExit(1)
    raise SystemExit(run_group(grp[0], dry_run=dry))
