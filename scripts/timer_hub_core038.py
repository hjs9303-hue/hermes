#!/usr/bin/env python3
"""CORE-038 4-bucket timer hub (3m, 15m, 1h, daily).
TIMER_MERGE_CORE038_V1=0 disables hub (rollback: re-enable backed-up timers).
"""
import fcntl
import json
import os
import random
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# 261226 133탄 심화2탄(레버2): gzip·shutil 은 일부 훅에서만 써서 지연 import.
# HERMES_LAZY_IMPORT=0 → 예전처럼 상단 즉시 import 로 1초 롤백.
if os.environ.get("HERMES_LAZY_IMPORT", "1") == "0":
    import gzip
    import shutil


def timer_jitter_on() -> bool:
    """261226 133탄 심화2탄: 타이머 내부 대기 지터 스위치 (HERMES_TIMER_JITTER=0 → 1초 롤백)."""
    return os.environ.get("HERMES_TIMER_JITTER", "1") != "0"


# 261227 슬롯2: timer_hub 도 load_gate.check() 단일 AIMD(동시 레인 상한·백오프)를 따른다.
# 롤백: TIMER_HUB_AIMD_GATE_V1=0 → 예전처럼 매 틱 전부 실행(레인 토큰·백오프 없음).
def _hub_aimd_gate_on() -> bool:
    return os.environ.get("TIMER_HUB_AIMD_GATE_V1", "1").strip() != "0"


def _hub_load_gate():
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import load_gate as _lg
        return _lg
    except Exception:
        return None


def _hub_aimd_lane_acquire(group: str, dry_run: bool = False):
    """load_gate 단일 기준으로 이 버킷 레인 1개를 점유. (ok, why, backoff_s) 반환."""
    if dry_run or not _hub_aimd_gate_on():
        return True, "gate_off", 0.0
    lg = _hub_load_gate()
    if lg is None:
        return True, "load_gate_unavailable", 0.0
    try:
        # 261227 슬롯1: 0토큰 허브는 경량·Express 차선(light)으로 — heavy CPU 스로틀 우회.
        # 롤백: GATE_NO_STALL_V1=0 → resolve_lane 이 heavy 를 돌려줘 기존 동작 그대로.
        r = lg.lane_acquire(group, lane="light")
    except Exception as exc:
        return True, "lane_err:" + type(exc).__name__, 0.0
    if r.get("granted"):
        return True, str(r.get("why") or "ok"), 0.0
    return False, str(r.get("why") or "denied"), float(r.get("backoff_s") or 0.0)


def _hub_aimd_lane_release(group: str):
    if not _hub_aimd_gate_on():
        return
    lg = _hub_load_gate()
    if lg is None:
        return
    try:
        lg.lane_release(group)
    except Exception:
        pass


def _hub_aimd_item_backoff():
    """항목 시작 직전 재판정: 차단·백오프면 (True, 이유) — 남은 항목을 멈춘다."""
    if not _hub_aimd_gate_on():
        return False, ""
    lg = _hub_load_gate()
    if lg is None:
        return False, ""
    try:
        adm = lg.admission(lg.check(persist=False, lane="light"))
        if adm.get("blocked") or float(adm.get("backoff_s") or 0.0) > 0:
            return True, "%s(%ss)" % (adm.get("reason"), adm.get("backoff_s"))
    except Exception:
        pass
    return False, ""


def jittered_interval(base: float, jitter: float = 0.1) -> float:
    """base 간격에 0~jitter초 난수를 더해 같은 시각 깨어남(thundering herd)을 분산한다."""
    if not timer_jitter_on() or jitter <= 0:
        return base
    return base + random.uniform(0, jitter)

HOME = Path("/home/fred9303")
SCRIPTS = HOME / ".hermes/scripts"
STAMP_DIR = HOME / ".hermes/state"
RECEIPT_DIR = STAMP_DIR / "receipts"

# ══════════════════ 261227-361 (87): 시간 초과 스택 덤프 — faulthandler 1회성 타임아웃 ══════════════════
#   run_group 이 TIMER_HUB_FAULTHANDLER_SEC(기본 120초) 안에 안 끝나면 현재 스레드 스택을 로그로 1회 덤프한다
#   (프로세스는 계속). 정상 종료·조기 반환 때는 cancel 로 반드시 해제한다.
#   롤백: TIMER_HUB_FAULTHANDLER_V1=0 → 아무것도 무장하지 않는다(기존과 100% 동일).
#   L9: 부하(로드애버리지) 직독 없음 — 시간(timeout)만 기준으로 무장한다.
TIMER_HUB_FH_LOG = STAMP_DIR / "timer_hub_faulthandler.log"
TIMER_HUB_FH_TIMEOUT = int(os.environ.get("TIMER_HUB_FAULTHANDLER_SEC", "120") or 120)


# ── [SPLIT 261229 READY_DIFF] hub_common 19함수 → 1줄 re-export (원문은 split_drafts_261229/hub_common.py) ──
from split_drafts_261229.hub_common import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT hub_common] ──






# 261228 슬롯1: 오프사이트 화이트리스트 백업 실배선(미개척지 Wave1 #5 고립 2종) — 기존 오프사이트 창구 재사용
#   본 백업 → 상한검사(offsite_whitelist_size.py, 10GB) → 화이트리스트 백업(offsite_whitelist_backup.sh)
#   롤백(1초): OFFSITE_WHITELIST_WIRE_V1=0 → 예전 offsite_backup.sh 단독 · timeout 3600
OFFSITE_WHITELIST_WIRE_ENV = "OFFSITE_WHITELIST_WIRE_V1"
OFFSITE_WHITELIST_CHAIN = (
    "/home/fred9303/.hermes/scripts/offsite_backup.sh && "
    "/usr/bin/python3 /home/fred9303/.hermes/scripts/offsite_whitelist_size.py --json && "
    "/bin/bash /home/fred9303/.hermes/scripts/offsite_whitelist_backup.sh"
)




# 261228 슬롯4: queue-board-recheck 외부 타임아웃 경계 수리.
#   내부 queue_board recheck 1건당 verify_timeout 은 180s 인데 외부 상한도 180s 라
#   due 티켓 검증 1건만 걸려도 여유가 0 이다(외부가 먼저 죽어 rc=124·오탐).
#   외부 상한을 360s(내부 1건 예산의 2배)로 올린다.
#   1초 롤백: HUB38_RECHECK_TIMEOUT_V1=0 → 예전 180s. 값 조정: HUB38_RECHECK_TIMEOUT_SEC.
HUB38_RECHECK_TIMEOUT_V1 = "HUB38_RECHECK_TIMEOUT_V1"
HUB38_RECHECK_TIMEOUT_SEC = 360
HUB38_RECHECK_TIMEOUT_FLOOR = 180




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
        # 261228: 부하 17~20에서 236~300s대 실측 → 300s 타임아웃(rc=124)으로 1h 허브 rc=1 반복.
        #   600s 로 상향. 롤백: TIMER_HUB_ZERO_ROUTINES_TMO600_V1=0 → 예전 300s.
        "timeout": 300 if os.environ.get("TIMER_HUB_ZERO_ROUTINES_TMO600_V1", "1").strip() == "0" else 600,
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
    # 261226-233: 200개 레시피 실실행 엔진 주기 배선 (RECIPE_EXEC_WIRE_V1=0 1초 롤백)
    "recipe-exec-wire": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "support_recipes/recipe_exec_engine.py"), "--stage", "timer_hub"],
        "throttle": 0,
        "timeout": 60,
        "log_file": "recipe_exec_wire.log",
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
    # 261227 슬롯D 아카이브 복구: 무료 LLM 오늘 사용 요약 → dashboard/free_llm_summary.json (collab.html 배지, 0토큰)
    "free-llm-usage-summary": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "free_llm_usage_summary.py")],
        "throttle": 840,
        "timeout": 60,
        "log_file": "free_llm_usage_summary.log",
    },
    # 261227 ⚡ 홈 '0토큰 레시피 · 오늘 수집 맥박' 카드 경량 스냅샷 (0토큰 · dashboard/static/data/home_pulse.json · HOME_PULSE_V1=0 롤백)
    "home-pulse-snapshot": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "home_pulse_snapshot.py")],
        "throttle": 840,
        "timeout": 60,
        "log_file": "home_pulse_snapshot.log",
    },
    # 261223-SLIM-B3-SCHED: 10m/15m/30m cron items absorbed into 15m lane
    "error-sentinel": {
        "cmd": [str(HOME / ".hermes/hermes-agent/.venv/bin/python3"), str(SCRIPTS / "error_sentinel.py")],
        "throttle": 1700,
        "timeout": 180,
        "log_file": "sentinel.log",
        # 261228 슬롯3: error_sentinel 은 경보 발견·억제 모두 return 1 (설계) — 실패 아님. queue-bypass-guard 와 같은 ok_rcs 규약.
        "ok_rcs": [0, 1],
    },
    # 261226-77: 15m 그룹 등록됨(GROUPS['15m']) — 그룹에 없으면 조용히 안 도는 함정 주의
    "design-registry-sync": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "zr_modules/app_builder.py"), "--sync-design-registry"],
        "throttle": 840,
        "timeout": 120,
        "log_file": "design_registry_sync.log",
    },
    "gemini-box-sync": {
        "cmd": ["/bin/bash", str(SCRIPTS / "gemini_box_sync.sh")],
        "post_cmd": ["/usr/bin/python3", str(SCRIPTS / "zr_modules/app_builder.py"), "--sync-design-registry"],
        "throttle": 0,
        "timeout": 300,
    },
    "export-core-map-data": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "export_core_map_data.py")],
        "throttle": 0,
        "timeout": 240,  # 261226-G06-FIX: 게이트 90s + 여유 (롤백: 파일 .bak 복원)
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
    # 261229 슬롯1 결재 Top5(제안 989): dep_unlock 15분 버킷 편입 — 재개시각 지난 ready=false 자동 해제.
    "dep-unlock": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "dep_unlock.py")],
        "throttle": 840,
        "timeout": 120,
        "log_file": "dep_unlock_hub.log",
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
    # 261228 SLOT4 WORK_CORE_SOURCE_CLOSE: daily_scorecard 를 1h 로 편입 — 호출처 0곳이던 공백 해소.
    #   daily_scorecard 안에서 autonomous_immune_v1.run_cycle()(면역 루프·treasure_top3_0token 갱신)이 돈다.
    #   실패해도 300초 상한·기존 ok_rcs [0] 규약 그대로. 1초 롤백: HUB38_DAILY_SCORECARD_V1=0 → 항목 skip.
    "daily-scorecard": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "daily_scorecard.py")],
        "throttle": 0,
        "timeout": 300,
        "log_file": "daily_scorecard_hub.log",
    },
    # daily bucket (once per day after min_hour)
    # 261229 KR4: study_auto_quiz_0tok 를 daily 로 편입 — 호출처 0곳이던 0토큰 자동출제 부활.
    "study-auto-quiz": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "study_auto_quiz_0tok.py"), "--build", "--publish-adapter"],
        "min_hour": 5,
        "timeout": 300,
        "log_file": "study_auto_quiz_hub.log",
    },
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
        # 261228 슬롯4: 내부 verify_timeout(180s) 보다 넉넉한 외부 상한(기본 360s · HUB38_RECHECK_TIMEOUT_V1=0 롤백)
        "timeout": hub38_recheck_timeout(),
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
    "invest-yt100-guide": {  # 261227-137·138: 유튜브100선 05·06 투자앱 실전 카드 데이터(절세·거시) 일일 재생성 — 0토큰
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "investment/inv_yt100_tax_macro_guide.py")],
        "min_hour": 8,
        "timeout": 90,
        "log_file": "invest_yt100_guide.log",
    },
    "tool-depmap-refresh": {  # 261227 슬롯E: 의존도맵(depmap.json) 정본 재생성 — 아카이브된 tool_depmap.py 부활
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "tool_depmap.py"), "--write"],
        "min_hour": 7,
        "timeout": 240,
        "log_file": "tool_depmap_refresh.log",
    },
    "dashboard-static-refresh": {  # 261227 슬롯E: PWA 매니페스트 정본화 + skills_kr 스킬 한 줄 사전 재생성
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "dashboard_static_refresh.py")],
        "min_hour": 7,
        "timeout": 120,
        "log_file": "dashboard_static_refresh.log",
    },
    "structure-canon-daily": {  # 261230-15: 미등록 2종 → daily 편입(0토큰). 구조 정본 JSON 3종 재생성
        "cmd": ["/usr/bin/python3", str(HOME / ".hermes/tools/structure_canon.py"), "all", "--write"],
        "min_hour": 4,
        "timeout": 300,
        "log_file": "structure_canon.log",
    },
    "leveraged-etf-rsi-daily": {  # 261230-15: 미등록 2종 → daily 편입(0토큰). 레버리지 ETF RSI 스냅샷
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "investment/leveraged_etf_rsi_snapshot.py")],
        "min_hour": 7,
        "timeout": 300,
        "log_file": "leveraged_etf_rsi_snapshot.log",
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
    "queue-hygiene": {  # 261226: G09 잔여 회수 (queue_hygiene_daily.sh 하루 1회)
        "cmd": ["/bin/bash", str(SCRIPTS / "queue_hygiene_daily.sh")],
        "min_hour": 4,
        "timeout": 180,
        "log_file": "queue_hygiene_daily.log",
    },
    "paperless-sync": {  # 261227: 0토큰 paperless 청구서 동기화 이관
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "paperless_sync.py")],
        "log_file": "paperless_sync.log",
    },
    "support-daily": {  # 261224-META-R2: zero-token-ops.timer 퇴역 뒤 고아가 된 hermes_support_daily(TOP3·제안함TOP5)를 기존 daily 허브로 회수
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "hermes_support_daily.py")],
        "timeout": 180,
        "log_file": "support_daily.log",
    },
    "self-improve-daily": {  # 261227: 야간 0토큰 자가진단·자동 티켓 + 실패 Top1 면역 루프
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "self_improve_daily.py")],
        "group": "daily",
        "min_hour": 5,
        "log_file": "self_improve_daily.log",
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
    # 261227-479: syncthing .sync-conflict 개수 + TLS 만료 D-Day 0토큰 점검 (롤백: TIMER_SYNCTHING_SCAN=0 · TIMER_TLS_AUDIT=0)
    "syncthing-tls-scan": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "syncthing_tls_scan.py")],
        "min_hour": 7,
        "timeout": 120,
        "log_file": "syncthing_tls_scan.log",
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
        "soft_rcs": [1],      # 2026-12-29 keyring_2: 감사 위반은 소프트 경고(2)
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
        "timeout": 3600,
        "log_file": "nas_rsync.log",
    },
    "backup-orchestrator-am": {
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "백업재시도", "--", "/bin/bash", "-c", "/usr/bin/python3 /home/fred9303/.hermes/scripts/backup_orchestrator.py"],
        "min_hour": 5,
        "timeout": 7200,  # 261228: 백업이 타임아웃(2400s)에 잘려도 rc=1+Result=success 거짓 성공 → 2시간으로 확대
    },
    "backup-orchestrator-pm": {
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "백업재시도", "--", "/bin/bash", "-c", "/usr/bin/python3 /home/fred9303/.hermes/scripts/backup_orchestrator.py"],
        "min_hour": 7,
        "timeout": 7200,  # 261228: 2400 → 7200 (2시간)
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
    # 261227 슬롯D 아카이브 복구: 12-25 TIMER-CRON-UNIFY 뒤 08시 창 호출자가 사라진 invest_brief.py 복귀.
    # 08:45 daily 패스(시각 창 08:00~08:59)에서 아침 자산 브리핑 + 일일 스냅샷(invest_journal --snapshot-only)을 기록한다.
    "invest-brief": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "invest_brief.py")],
        "min_hour": 8,
        "timeout": 300,
        "log_file": "invest_brief.log",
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
        # 261228 슬롯1: 화이트리스트 백업 실배선(본백업 60분+α → timeout 9000). 롤백 OFFSITE_WHITELIST_WIRE_V1=0
        "cmd": ["/bin/bash", str(SCRIPTS / "run_with_alert.sh"), "오프사이트백업", "--", "/bin/bash", "-c",
                OFFSITE_WHITELIST_CHAIN if _offsite_whitelist_wire_v1() else "/home/fred9303/.hermes/scripts/offsite_backup.sh"],
        "weekday": [6],
        "min_hour": 4,
        "timeout": 9000 if _offsite_whitelist_wire_v1() else 3600,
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
        "timeout": 7200,  # 261228: nas 풀백업 실측 1~1.5시간 → 타임아웃 3600 → 7200 (2시간)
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
    # 261226-UX-HOME-CARDS-AND-REVIVE5: 잠든 알짜 부품 Top 5 중 안전·0토큰 3종 배선
    "worker-trust-score": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "worker_trust_score.py")],
        "min_hour": 5,
        "timeout": 60,
        "log_file": "worker_trust_score.log",
    },
    "trivy-weekly-scan": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "security/trivy_weekly_scan.py"), "--scope", "all", "--workers", "2"],
        "weekday": [6],
        "min_hour": 4,
        "timeout": 300,
        "log_file": "trivy_weekly_scan.log",
    },
    "design-registry-verify": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "zr_modules/app_builder_design_registry.py"), "verify"],
        "min_hour": 5,
        "timeout": 60,
        "log_file": "design_registry_verify.log",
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
        "design-registry-sync",
        "support-closed-loop",          "state-heal", "hermes-signal-generator", "hermes-news-repair",
        "support-lane", "zero-token-hub-15m",
        "muse2-hot-index", "task-failure-watch", "hold-drain", "folder-view-ready-watch", "core-mesh-check",
        "sync-ocr-cache", "queue-doc-journal", "model-health-watch", "idea-collect",
        "hermes-zero-token-runner", "workpack-attach", "app-health-api", "skill-usage-recorder",
        "free-llm-usage-summary", "home-pulse-snapshot",
        "error-sentinel",  "export-core-map-data", "queue-priority-norm", "build-hub-board", 
        "duckdb-polars-hub", "redis-duckdb-sync",
        "external-ingest-15m", "apprise-alert-pipe", "recipe-exec-wire",
        "dep-unlock",
        # 261225 TIMER-CRON-UNIFY 흡수
        "signal-watch", "opportunity-radar",
    ],
    "1h": [
        "paperless-sync",
        "zero-routines", "hq-checks",
        "hermes-compound-learning", "zero-token-hub-1h", "music-auto-meta-zero",
        "google-news-collector", "rss-knowledge-harvester", "gemini-design-to-tickets",
        "metrics-hourly", "news-summary-daily-hourly",
        "docker-bridge-sync", "docker-ops-bridge",
        "gemini-reply-triage",
        "immunity-journal-digest",
        "daily-scorecard",
        "invest-signal-cross-inference",
        # 261225 TIMER-CRON-UNIFY 흡수
        "hot-sync", "policy-gate",
    ],
    "daily": [
        "hermes-dr-backup", "nas-indexer", "autorun-zombie-cleanup", "cron-and-config-linter",
        "log-rotate-zero", "research-usage-rollup", "night-digest", "gitbap-zero-fetch", "shift-morning-brief",
        "nightly-6app-qa", "nightly-full-qa", "commute-audio-brief", "queue-board-recheck", "staging-pipeline",
        "inv-vr-band-alert", "inv-ipo-catalyst-calendar", "backup-protection-map",
        "invest-price-daily-refresh", "invest-yt100-guide", "news-quality-check", "github-daily-watch",
        "backup-health-check", "backup-daily-report", "automation-failure-digest",
        "backup-visibility-qa", "evidence-sample-audit", "boot-ack-followup",
        "daily-attendance-sessions", "evid-gate-selftest",
        "support-daily", "queue-hygiene",
        "invest-shadow-log", "shift-3day-snapshot", "review-pack-pipeline", "restic-auto-drill",
        "immunity-ast-grep",
        "study-auto-quiz",
        # 261225 TIMER-CRON-UNIFY 흡수
        "net-zero-timer-gate", "capacity-guard", "nas-snapshot", "github-backup-daily", "nas-nightly-rsync",
        "backup-orchestrator-am", "backup-orchestrator-pm", "ui-zero-daily-audit", "run-all-gates-daily",
        "yt-daily-0token", "morning-pipeline", "invest-brief", "morning-tts-brief", "weekly-rpg-report", "weekly-diet",
        "offsite-backup", "offsite-restore-test", "backup-restore-test",
        "hermes-weekly-backup", "hermes-weekly-restore-drill", "hermes-monthly-restore-drill",
        "worker-trust-score", "trivy-weekly-scan", "design-registry-verify",
        # 261227 슬롯E: 정체 대시보드 JSON 정본 재생성 2종
        "tool-depmap-refresh", "dashboard-static-refresh", "syncthing-tls-scan",
        # 261230-15: 미등록 2종 daily 편입
        "structure-canon-daily", "leveraged-etf-rsi-daily",
    ],
}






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

# 261227 슬롯1: 지우님 결정 격리 타이머(hermes-worker.timer)는 자가치유가 다시 enable/start 하지 않는다.
# 마커: ~/.hermes/state/worker_timer_isolation.json  · 롤백: 마커 삭제 또는 WORKER_TIMER_ISOLATION_V1=0
WORKER_TIMER_ISOLATION_FILE = HOME / ".hermes" / "state" / "worker_timer_isolation.json"



CHROME_WHITELIST = ("full_app_qa", "ui_zero_daily_audit", "typst", "pdf_render", "--user-data-dir=/tmp/pw_active_")
CHROME_MIN_AGE_SEC = 300
CHROME_MIN_RSS_MB = 500
LOG_COMPRESS_BYTES = 50 * 1024 * 1024
TMP_PLAYWRIGHT_AGE_SEC = 24 * 3600
# 261228 슬롯4: app_health.jsonl TTL 정합(1800 → 5400).
#   생산자 app-health-api 는 15m 레인에서 throttle 1700s → 설계 주기 2사이클(≈30m).
#   실측(12-26 22:47~12-28 11:54, 59회) 간격 중앙 31.7m · 최대 46m · 30m 초과 46회 →
#   TTL 1800(주기와 1:1, 여유 0)은 생산자가 정상일 때도 stale 오탐(selfheal:ttl:app_health.jsonl).
#   다른 TTL 대상처럼 여유 배수를 둬 3배(5400s=90m)로 보정. 롤백(1초): HUB_TTL_APPHEALTH_V1=0 → 1800.
APP_HEALTH_TTL_SEC = (1800 if os.getenv("HUB_TTL_APPHEALTH_V1", "1").strip().lower() in {"0", "false", "off", "no"}
                      else 5400)
TTL_TARGETS = (
    ("state/hive_situation_brief.md", 1800),
    ("state/receipts/hub_core038_3m.json", 2700),
    ("state/receipts/hub_core038_15m.json", 5400),
    ("state/receipts/hub_core038_1h.json", 14400),
    ("state/receipts/hub_core038_daily.json", 108000),
    ("state/queue.db", 7200),
    ("state/app_health.jsonl", APP_HEALTH_TTL_SEC),
    ("state/agent_state.json", 7200),
    ("logs/llm-usage.jsonl", 21600),
    ("state/restic_drill_last.json", 40 * 86400),
)
_ALERT_MEM = {}












# 261225-ADVICE55: 자가수리 하루 상한 — 같은 대상은 하루 최대 3회까지만 자동 시도.
# 넘으면 서킷 오픈(오늘 중단) + 로그 1줄 + 알림 1회. 무제한으로 되돌리기: HUB_SELFHEAL_DAILY_CAP=0.
SELFHEAL_DAILY_CAP = int(os.getenv("HUB_SELFHEAL_DAILY_CAP", "3") or 3)










# ── 1) 핵심 워커 타이머 자가치유 (3m) ─────────────────────────






def _hook_worker_timers(now: float | None = None) -> list:
    if not _selfheal_on("WORKER_TIMER_HEAL"):
        return []
    # 261225-P1-WIRE-URGENT-5PACK: disable 된 타이머는 start 만으론 UnitFileState 가 disabled 로 남아
    # 부팅·재기동 후 다시 꺼진다 → is-enabled 까지 보고 enable 복구. 1초 롤백: WIRE_URGENT_V1=0(기존 start 경로만).
    wire_v1 = os.getenv("WIRE_URGENT_V1", "1").strip().lower() not in {"0", "false", "off", "no"}
    out = []
    for unit in WORKER_TIMERS:
        if _worker_timer_isolated(unit):
            _sh_log(f"WORKER_TIMER_ISOLATED_SKIP {unit} — 지우님 결정 격리 유지(자가치유 재활성화 차단)")
            out.append({"name": f"selfheal:worker-timer:{unit}", "rc": 0, "tail": "isolated_skip"})
            continue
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
        try:  # 261228-479 CHANGE_ATTR: 타이머 기동도 주체·사유를 같은 장부에 남긴다(강제, 롤백 CHANGE_ATTR_V1=0)
            if os.environ.get("CHANGE_ATTR_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
                import importlib.util as _ilu
                _ca_p = os.path.join(str(SCRIPTS), "change_attribution.py")
                _sp = _ilu.spec_from_file_location("change_attribution", _ca_p)
                _ca = _ilu.module_from_spec(_sp); _sp.loader.exec_module(_ca)
                _ca.record_event("timer_start", unit, who="timer_hub_core038",
                                 why="WORKER_TIMER_HEAL " + " ".join(steps), ticket="")
        except Exception:
            pass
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
    checks["hermes-worker.timer"] = "active" if _unit_active("hermes-worker.timer") else ("isolated" if _worker_timer_isolated("hermes-worker.timer") else "inactive")
    checks["factory-supervisor.timer"] = "active" if _unit_active("factory-supervisor.timer") else "inactive"
    try:
        import shutil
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
    if checks["hermes-worker.timer"] not in ("active", "isolated"):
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
# ── [SPLIT 261229 2차] hub_maint 18함수 → 1줄 re-export (원문은 split_drafts_261229/hub_maint.py) ──
from split_drafts_261229.hub_maint import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT hub_maint] ──














# ── 7) 50MB 초과 로그 압축 + 24h 지난 /tmp/playwright* 격리 (1h) ─────────────────────────


# ── 9) 30일 이상 로그 gzip 회전 (daily · 파일 삭제 0 · TIMER_LOG_COMPRESS_30D=0 롤백) ──────────
#   261227-477: ~/.hermes/logs 의 *.log 중 mtime 30일 이상 지난 것만 .gz 로 압축한다.
#   무손실(해제 바이트 수 == 원본 크기) 확인 뒤에만 copytruncate — 원본 파일은 남기고 0바이트(삭제 0).
#   이미 .gz 가 있거나 빈 파일·최근 수정(활성) 파일은 건너뛴다. 새 타이머 0(기존 daily 그룹에 연결).
LOG_COMPRESS_30D_AGE = int(os.getenv("TIMER_LOG_COMPRESS_30D_AGE", "30") or 30)




# ── 8) 주간 자가진단 5대 지표 (daily, 6일 경과 시 1회) ─────────────────────────




# ── 9) restic 월 1회 모의 복구 (daily) ─────────────────────────














def _prebrief_slot_from_dt(now_dt: datetime) -> str | None:
    """KST 정시 5분 전 사전 조립 슬롯 판정(아침·국장장전·미장장전)."""
    hhmm = now_dt.hour * 60 + now_dt.minute
    if 7 * 60 + 55 <= hhmm <= 8 * 60 + 29:
        return "morning"
    if 8 * 60 + 55 <= hhmm <= 9 * 60 + 5:
        return "krx_pre"
    if (22 * 60 + 25 <= hhmm <= 22 * 60 + 35) or (23 * 60 + 25 <= hhmm <= 23 * 60 + 35):
        return "us_pre"
    return None


def _prebrief_clean_tts(text: str) -> str:
    import re
    s = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+", "", str(text or ""))
    s = s.replace("|", ", ").replace("**", "")
    s = re.sub(r"\(([A-Za-z0-9 ._]{2,10})\)", "", s)
    s = re.sub(r"\s*\(([^()]+)\)", r", \1", s)
    s = re.sub(r"\+\s*(\d+(?:\.\d+)?)\s*%", r"\1퍼센트 상승", s)
    s = re.sub(r"-\s*(\d+(?:\.\d+)?)\s*%", r"\1퍼센트 하락", s)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"\1퍼센트", s)
    for src, dst in (("RSI", "알에스아이"), ("BTC", "비트코인"), ("NVDA", "엔비디아"), ("TSLA", "테슬라"), ("GOOGL", "구글"), ("TQQQ", "티큐큐큐")):
        s = s.replace(src, dst)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" ,.")


def _collect_prebrief_payload(slot: str, now_dt: datetime) -> dict:
    """0토큰 로컬 파일·DB 기반 시세·RSI·신규글·활력 사전 조립."""
    slot_labels = {"morning": "아침", "krx_pre": "국장 장전", "us_pre": "미장 장전"}
    radar_path = HOME / ".hermes/runtime/state/chabun_radar_last.json"
    hub_path = HOME / ".hermes/state/fast_hub_summary.json"
    social_path = HOME / ".hermes/data/zero_reports/social_compound/00_신규글_교과서_합의충돌_요약.md"
    yt_path = HOME / "news-pipe/yt_index.json"
    life_path = HOME / ".hermes/data/zero_reports/00_아침_생활합본_최신.md"
    shift_path = HOME / ".hermes/services/runtime/dashboard/data/shift_morning.json"

    radar_raw = _read_json(radar_path, {})
    prices_rsi = []
    for r in (radar_raw.get("results") or []):
        if not isinstance(r, dict) or not r.get("sym"):
            continue
        prices_rsi.append({
            "sym": r.get("sym"),
            "name": r.get("name") or r.get("sym"),
            "price": r.get("price"),
            "rsi": r.get("rsi"),
            "weekly_trend": r.get("weekly_trend"),
            "signals": list(r.get("signals") or [])[:3],
        })
    if not prices_rsi:
        hub_raw = _read_json(hub_path, {})
        for r in (hub_raw.get("highlights", {}).get("prices") or []):
            if isinstance(r, dict) and r.get("symbol"):
                prices_rsi.append({
                    "sym": r.get("symbol"),
                    "name": r.get("symbol"),
                    "price": r.get("last_close"),
                    "rsi": None,
                    "weekly_trend": None,
                    "signals": [],
                })

    posts = []
    if social_path.is_file():
        try:
            for ln in social_path.read_text(encoding="utf-8", errors="replace").splitlines():
                s = ln.strip()
                if s.startswith("|") and not s.startswith("| 키워드") and not set(s.replace("|", "").strip()) <= set("-: "):
                    cols = [c.strip() for c in s.strip("|").split("|")]
                    if len(cols) >= 6:
                        posts.append({"keyword": cols[0], "count": cols[2].split("·")[0].strip(), "verdict": cols[5]})
        except Exception:
            pass
    yt_raw = _read_json(yt_path, {})
    yt_live = [i for i in (yt_raw.get("items") or []) if isinstance(i, dict) and not i.get("archived")]

    import load_gate as _lg_th3
    load1 = round(float(_lg_th3.check(persist=False).get("load1") or 0.0), 2)  # 261227 load_gate 정본
    shift_raw = _read_json(shift_path, {})
    gw = ((shift_raw.get("offices") or {}).get("gwangan") or {}).get("today") or {}
    life_lines = []
    if life_path.is_file():
        try:
            for ln in life_path.read_text(encoding="utf-8", errors="replace").splitlines():
                s = ln.strip()
                if s.startswith("- "):
                    life_lines.append(s[2:].replace("**", ""))
        except Exception:
            pass

    return {
        "ok": True,
        "schema": "prebrief_tts.v1",
        "slot": slot,
        "slot_label": slot_labels.get(slot, slot),
        "date": now_dt.strftime("%Y-%m-%d"),
        "generated_at": now_dt.isoformat(timespec="seconds"),
        "radar_ts": radar_raw.get("ts") or "미확인",
        "prices_rsi": prices_rsi,
        "posts": {
            "social_keywords": posts[:5],
            "youtube_live_count": len(yt_live),
            "youtube_latest": [str(i.get("title") or "")[:45] for i in yt_live[:2]],
        },
        "vitality": {
            "load1": load1,
            "shift_gwangan": gw.get("text") or "미확인",
            "life_lines": life_lines[:3],
        },
    }


def _build_prebrief_script(payload: dict, now_dt: datetime) -> str:
    import re
    weekday = "월화수목금토일"[now_dt.weekday()]
    intro = f"{now_dt.month}월 {now_dt.day}일 {weekday}요일 {payload.get('slot_label', '장전')} 1분 브리핑입니다."
    outro = "오늘도 차분하게 대응하세요."

    # 1) 시세·RSI
    market_parts = []
    sig_parts = []
    for item in (payload.get("prices_rsi") or [])[:4]:
        nm = _prebrief_clean_tts(item.get("name") or item.get("sym"))
        pr = item.get("price")
        rsi = item.get("rsi")
        if pr is not None:
            pr_txt = f"{int(round(pr)):,}원" if str(item.get("sym", "")).endswith(".KS") else f"{pr:g}달러"
            rsi_txt = f" 알에스아이 {rsi}" if rsi is not None else ""
            market_parts.append(f"{nm} {pr_txt}{rsi_txt}")
        for sg in item.get("signals") or []:
            sig_parts.append(f"{nm} {_prebrief_clean_tts(sg)}")
    market_s = ("시세와 알에스아이입니다. " + ", ".join(market_parts) + ".") if market_parts else ""
    if sig_parts:
        market_s += " 특이신호 " + _prebrief_clean_tts(sig_parts[0]) + "."

    # 2) 신규글
    posts = payload.get("posts") or {}
    kws = posts.get("social_keywords") or []
    yt_cnt = posts.get("youtube_live_count") or 0
    post_s = ""
    if kws:
        top_kw = ", ".join(_prebrief_clean_tts(k.get("keyword")) for k in kws[:2] if k.get("keyword"))
        post_s = f"신규글 핵심은 {top_kw}이며 유튜브 {yt_cnt}건이 집계됐습니다."
    elif yt_cnt:
        post_s = f"신규글 유튜브 요약 {yt_cnt}건이 준비됐습니다."

    # 3) 활력
    vit = payload.get("vitality") or {}
    load1 = vit.get("load1")
    shift_txt = _prebrief_clean_tts(vit.get("shift_gwangan") or "")
    vit_s = f"활력 지표는 서버 부하 {load1}" + (f", {shift_txt[:42]}" if shift_txt and shift_txt != "미확인" else "") + "입니다."

    budget = 340 - len(intro) - len(outro) - 2
    chosen = []
    for seg in (market_s, post_s, vit_s):
        seg = seg.strip()
        if not seg:
            continue
        if len(seg) + 1 <= budget:
            chosen.append(seg)
            budget -= len(seg) + 1
        elif budget > 25:
            chosen.append(seg[: budget - 1].rstrip(" ,.") + ".")
            budget = 0
    return re.sub(r"\s+", " ", " ".join([intro] + chosen + [outro])).strip()


def _synth_prebrief_mp3(script: str, out_mp3: Path) -> dict:
    """0토큰 edge-tts(CLI/venv) -> gTTS 폴백으로 60초 이하 MP3 생성."""
    import shutil
    edge_cli = shutil.which("edge-tts") or str(HOME / ".local/bin/edge-tts")
    venv_py = str(HOME / ".hermes/hermes-agent/.venv/bin/python3")
    errs = []

    def _probe_dur(p: Path) -> float:
        try:
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                capture_output=True, text=True, timeout=15,
            )
            return float((r.stdout or "0").strip() or 0)
        except Exception:
            return 0.0

    for rate_pct in (12, 20):
        tmp = out_mp3.with_name(out_mp3.name + ".tmp")
        try:
            if tmp.exists():
                tmp.unlink()
            if Path(venv_py).is_file():
                code = (
                    "import asyncio,sys,edge_tts;"
                    "asyncio.run(edge_tts.Communicate(sys.argv[1],'ko-KR-SunHiNeural',rate=sys.argv[2]).save(sys.argv[3]))"
                )
                subprocess.run([venv_py, "-c", code, script, f"{rate_pct:+d}%", str(tmp)],
                               capture_output=True, text=True, timeout=30, check=True)
            elif Path(edge_cli).is_file():
                subprocess.run(
                    [edge_cli, "--voice", "ko-KR-SunHiNeural", f"--rate={rate_pct:+d}%",
                     "--text", script, "--write-media", str(tmp)],
                    capture_output=True, text=True, timeout=30, check=True,
                )
            else:
                raise FileNotFoundError("edge-tts missing")
            size = tmp.stat().st_size if tmp.exists() else 0
            dur = _probe_dur(tmp) if size else 0.0
            if size >= 10240 and 0 < dur <= 60.0:
                os.replace(tmp, out_mp3)
                return {"engine": "edge-tts", "voice": "ko-KR-SunHiNeural", "rate": f"{rate_pct:+d}%",
                        "bytes": size, "seconds": round(dur, 2)}
            errs.append(f"edge rate={rate_pct} size={size} dur={dur}")
        except Exception as exc:
            errs.append(f"edge:{type(exc).__name__}:{str(exc)[:60]}")
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
            break
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass

    tmp = out_mp3.with_name(out_mp3.name + ".tmp")
    try:
        if tmp.exists():
            tmp.unlink()
        if Path(venv_py).is_file():
            gcode = "import sys; from gtts import gTTS; gTTS(text=sys.argv[1], lang='ko').save(sys.argv[2])"
            subprocess.run([venv_py, "-c", gcode, script, str(tmp)],
                           capture_output=True, text=True, timeout=30, check=True)
        else:
            from gtts import gTTS
            gTTS(text=script, lang="ko").save(str(tmp))
        size = tmp.stat().st_size if tmp.exists() else 0
        dur = _probe_dur(tmp) if size else 0.0
        if dur > 60.0 and shutil.which("ffmpeg"):
            fast_tmp = out_mp3.with_name(out_mp3.name + ".fast.mp3")
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(tmp), "-filter:a", "atempo=1.18", str(fast_tmp)],
                capture_output=True, text=True, timeout=30, check=True,
            )
            os.replace(fast_tmp, tmp)
            size = tmp.stat().st_size if tmp.exists() else 0
            dur = _probe_dur(tmp) if size else 0.0
        if size >= 10240 and 0 < dur <= 60.0:
            os.replace(tmp, out_mp3)
            return {"engine": "gtts", "voice": "ko", "rate": "", "bytes": size, "seconds": round(dur, 2)}
        errs.append(f"gtts size={size} dur={dur}")
    except Exception as exc:
        errs.append(f"gtts:{type(exc).__name__}:{str(exc)[:60]}")
    try:
        if tmp.exists():
            tmp.unlink()
    except OSError:
        pass
    raise RuntimeError("TTS 실패: " + " | ".join(errs)[:240])


def _hook_prebrief_tts(now: float | None = None, force_slot: str | None = None, force: bool = False) -> list:
    """261226-78: 정시 5분 전 국장·미장 장전 및 아침 브리핑 JSON + 1분 edge-tts MP3 0토큰 사전 조립."""
    if os.getenv("PREMARKET_BRIEF_TTS_V1", "1") == "0":
        return []
    from datetime import timedelta, timezone
    tz_kst = timezone(timedelta(hours=9))
    now_dt = datetime.fromtimestamp(now, tz=tz_kst) if now is not None else datetime.now(tz_kst)
    slot = force_slot or _prebrief_slot_from_dt(now_dt)
    if not slot:
        return []

    ymd = now_dt.strftime("%Y%m%d")
    stamp = STAMP_DIR / f"prebrief_tts_{ymd}_{slot}.stamp"
    if not force and stamp.is_file():
        return []

    try:
        payload = _collect_prebrief_payload(slot, now_dt)
        script = _build_prebrief_script(payload, now_dt)

        out_dir = HOME / ".hermes/runtime/briefing_audio"
        dash_dir = HOME / ".hermes/services/runtime/dashboard/static"
        out_dir.mkdir(parents=True, exist_ok=True)
        (dash_dir / "audio").mkdir(parents=True, exist_ok=True)
        (dash_dir / "data").mkdir(parents=True, exist_ok=True)

        mp3_name = f"brief_{slot}_{ymd}.mp3"
        out_mp3 = out_dir / mp3_name
        tts_info = _synth_prebrief_mp3(script, out_mp3)

        audio_meta = {
            "ok": True,
            "slot": slot,
            "slot_label": payload["slot_label"],
            "date": payload["date"],
            "title": f"{now_dt.month}월 {now_dt.day}일 {payload['slot_label']} 1분 브리핑",
            "generated_at": payload["generated_at"],
            "url": f"/static/audio/{mp3_name}",
            "mp3": str(out_mp3),
            "bytes": tts_info["bytes"],
            "seconds": tts_info["seconds"],
            "chars": len(script),
            "engine": tts_info["engine"],
            "voice": tts_info["voice"],
            "rate": tts_info["rate"],
            "script": script,
        }
        payload["audio"] = audio_meta

        def _atomic(p: Path, raw_bytes: bytes) -> None:
            t = p.with_name(p.name + ".tmp")
            t.write_bytes(raw_bytes)
            os.replace(t, p)

        json_bytes = json.dumps(payload, ensure_ascii=False, indent=1).encode("utf-8")
        audio_bytes = json.dumps(audio_meta, ensure_ascii=False, indent=1).encode("utf-8")
        _atomic(out_dir / f"brief_{slot}_{ymd}.json", json_bytes)
        _atomic(out_dir / "preassembled_latest.json", json_bytes)
        _atomic(dash_dir / "audio" / mp3_name, out_mp3.read_bytes())
        _atomic(dash_dir / "data" / "brief_preassembled.json", json_bytes)
        _atomic(dash_dir / "data" / "brief_audio.json", audio_bytes)

        STAMP_DIR.mkdir(parents=True, exist_ok=True)
        stamp.write_text(payload["generated_at"], encoding="utf-8")
        _sh_log(f"PREBRIEF_TTS_OK slot={slot} bytes={tts_info['bytes']} sec={tts_info['seconds']}")
        return [{"name": f"prebrief:tts-{slot}", "rc": 0,
                 "tail": f"slot={slot} bytes={tts_info['bytes']} sec={tts_info['seconds']} engine={tts_info['engine']}"}]
    except Exception as exc:  # noqa: BLE001
        _sh_log(f"PREBRIEF_TTS_ERR slot={slot} {type(exc).__name__}: {exc}")
        return [{"name": f"prebrief:tts-{slot}", "rc": 1, "tail": f"{type(exc).__name__}:{str(exc)[:160]}"}]


ZERO_GUARDS_STATE = STAMP_DIR / "zero_guards_hook_last.json"
ZERO_GUARDS_THROTTLE_SEC = 6 * 3600

EXTERNAL_WATCH_4_STATE = STAMP_DIR / "external_watch_4_state.json"
EXTERNAL_WATCH_4_ALERTS = STAMP_DIR / "external_watch_4_alerts.json"


# ── [SPLIT 261229 2차] hub_notify 7함수 → 1줄 re-export (원문은 split_drafts_261229/hub_notify.py) ──
from split_drafts_261229.hub_notify import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT hub_notify] ──








# ── [SPLIT 261229 READY_DIFF] hub_selftests 5함수 → 1줄 re-export (원문은 split_drafts_261229/hub_selftests.py) ──
from split_drafts_261229.hub_selftests import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT hub_selftests] ──






# ══════════════════ 261227-ABSORB-TIMER-HUB-OPS: 5대 운영 점검 (15m 버킷 · 0토큰 · 읽기 전용) ══════════════════
#   NVMe SMART·온도·TBW/디스크 여유 · GCP(2027-01-19)/Codex(2027-01-26)/OAuth(2027-04-01) 만료 D-Day
#   · 자료 색인 최신성(age>14h) · '진행중'↔실제 임대(PID+lease_token 세대) 1:1 대조 · 주간 3줄 성적표
#   + 30일 이상 로그 gzip 대상 건수(dry-run, delete=0).
#   구현: scripts/timer_hub_ops_checks.py (순수 stdlib, 파일 쓰기 0). 상태 저장·알림은 이 훅만 한다.
#   롤백: TIMER_HUB_OPS_V1=0 → 훅 전체 즉시 건너뜀(기존과 100% 동일).
#   알림 쿨다운: TIMER_HUB_OPS_ALERT_COOLDOWN 초(기본 21600=6h).






def _run_selfheal_hooks(group: str) -> list:
    if not _selfheal_on("MASTER"):
        return []
    out = []
    if group == "3m":
        out += _hook_worker_timers()
        out += _hook_boot_check()
        out += _hook_hive_watchdog()
        out += _hook_prebrief_tts()
    elif group == "15m":
        out += _hook_anomaly_15m()
        out += _hook_zero_guards_15m()
        out += _hook_external_watch_4_15m()
        out += _hook_ttl_watch()
        out += _hook_auth_401()
        out += _hook_high_load_probe()
        out += _hook_metrics_push_15m()
        out += _hook_timer_hub_ops()
        out += _hook_truth_identity_15m()
        killed = _chrome_orphan_kill()
        if killed:
            out.append({"name": "selfheal:chrome-kill", "rc": 0,
                        "tail": f"killed={len(killed)} pids={[k['pid'] for k in killed][:5]}"})
    elif group == "1h":
        out += _hook_log_tmp_gc()
        out += _hook_periodic_audit()
    elif group == "daily":
        out += _hook_log_compress_30d()
        out += _hook_weekly_audit()
        out += _hook_state_db_rotate()
        out += _hook_restic_monthly()
    return out




def _daily_3line_collect(now, *, clock=None):
    import re, math, urllib.request, urllib.error
    def obj(path):
        try:
            x=json.loads(path.read_text(encoding="utf-8"))
            return x if isinstance(x,dict) else {}
        except Exception: return {}
    def cnt(v): return v if type(v) is int and v>=0 else None
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**kw): return None
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    keys=("study","invest","music","shift","health","growth","core_map")
    apps=obj(HOME/".hermes/services/runtime/dashboard/app_core.json").get("apps")
    routes={}
    if isinstance(apps,dict) and set(apps)==set(keys):
        routes={k:apps[k].get("path") if isinstance(apps[k],dict) else None for k in keys}
    valid=len(routes)==7 and all(isinstance(x,str) and re.fullmatch(r"/[A-Za-z0-9_-]+\.html",x) for x in routes.values()) and len(set(routes.values()))==7
    observed={"app_paths":routes if valid else None}
    for k in keys:
        v=None
        if valid:
            try:
                with op.open("http://127.0.0.1:8082"+routes[k],timeout=3) as r: v=int(r.status)
            except urllib.error.HTTPError as e: v=int(e.code)
            except (urllib.error.URLError,TimeoutError,OSError): v=0
        observed["app:"+k]=v
    backup=obj(HOME/".hermes/data/backup_protection_map.json")
    rows=backup.get("rows")
    matches=[r for r in rows if isinstance(r,dict) and r.get("unit")=="restic-backup-share"] if isinstance(rows,list) else []
    try:
        ts=datetime.fromisoformat(backup["generated_at"])
        fresh=ts.tzinfo is not None and ts.astimezone(now.tzinfo).date()==now.date() and ts<=now
    except Exception: fresh=False
    restic=matches[0] if fresh and len(matches)==1 else {}
    observed["backup_ok"]=restic.get("last_ok") if type(restic.get("last_ok")) is bool else None
    try:
        ls=datetime.fromisoformat(restic["last_success"])
        observed["backup_last_success"]=ls.isoformat(timespec="seconds") if ls.tzinfo is not None and ls<=now else None
    except Exception: observed["backup_last_success"]=None
    try:
        sys.path.insert(0,str(SCRIPTS)) if str(SCRIPTS) not in sys.path else None
        load=__import__("load_gate").raw_loads()[1]; load=load if type(load) in (int,float) and math.isfinite(load) and load>=0 else None
    except Exception: load=None
    observed["load5"]=load
    observed["sustained_high"]=False if load is not None and load<15 else None
    if load is not None and load>=15:
        try:
            with (STAMP_DIR/"high_load_probes.jsonl").open("rb") as f:
                end=f.seek(0,2); start=max(0,end-65536);f.seek(start);raw=f.read(65536)
            rows=raw.splitlines()
            if start: rows=rows[1:]
            for line in reversed(rows):
                try:
                    rec=json.loads(line);stamp=rec["ts_epoch"];prior=rec["load5"];threshold=rec["threshold"]
                    if all(type(v) in (int,float) and math.isfinite(v) for v in (stamp,prior,threshold)) and 600<=now.timestamp()-stamp<=1800 and prior>=15 and threshold==15:
                        observed["sustained_high"]=True;break
                except Exception:continue
        except Exception:pass
    def run_json(script,*flags,rcs):
        try:
            p=subprocess.run([sys.executable,str(SCRIPTS/script),*flags],capture_output=True,text=True,timeout=15,env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"})
            x=json.loads(p.stdout)
            return x if type(p.returncode) is int and p.returncode in rcs and isinstance(x,dict) and not x.get("error") and not x.get("skipped") else {}
        except Exception:return {}
    reg=run_json("safe_archive.py","--check-registry",rcs=(0,2))
    stale=run_json("safe_archive.py","--check-stale",rcs=(0,1))
    a=cnt(reg.get("missing_count")); b=cnt(stale.get("missing_script_count"))
    observed["missing_registry"]=a if cnt(reg.get("enabled")) not in (None,0) and isinstance(reg.get("missing"),list) and len(reg["missing"])==a else None
    observed["missing_stale"]=b if cnt(stale.get("rules_count")) not in (None,0) and isinstance(stale.get("missing_scripts"),list) and len(stale["missing_scripts"])==b else None
    q=run_json("queue_board.py","counts","--json",rcs=(0,)).get("queue_counts")
    q=q if isinstance(q,dict) else {}
    for k in ("대기","진행중","보류","제안함"): observed["queue:"+k]=cnt(q.get(k))
    statdoc=obj(STAMP_DIR/"support_recipe_stats.json"); stats=statdoc.get("recipes")
    try:
        stats_read_at=clock() if clock is not None else datetime.now().astimezone(now.tzinfo)
        updated=datetime.fromisoformat(statdoc["updated_at"]);created=datetime.fromisoformat(statdoc["created_at"])
        stats_fresh=(updated.tzinfo is not None and created.tzinfo is not None and stats_read_at.tzinfo is not None and now<=stats_read_at and created<=updated<=stats_read_at and (stats_read_at-updated).total_seconds()<=86400 and statdoc.get("version")=="SUPPORT_RECIPE_STATS_V1")
    except Exception:stats_fresh=False
    observed["stats_epoch"]={"version":statdoc.get("version"),"created_at":statdoc.get("created_at"),"updated_at":statdoc.get("updated_at")} if stats_fresh else None
    for rid in ("R005","E001"):
        r=stats.get(rid,{}) if isinstance(stats,dict) else {}; r=r if isinstance(r,dict) else {}
        calls=cnt(r.get("calls")); ok=cnt(r.get("ok"))
        details={k:cnt(r.get(k)) for k in ("fail","need_human","unmatched","precheck") if k in r}
        observed[rid]={"calls":calls,"ok":ok,**details} if stats_fresh and calls is not None and calls>0 and ok is not None and ok<=calls and all(v is not None and v<=calls for v in details.values()) else None
    return observed


def _daily_3line_render(cur,prev):
    def fmt(v): return "미확인" if v is None else str(v)
    keys=("study","invest","music","shift","health","growth","core_map")
    states=[cur.get("app:"+k) for k in keys]
    bad=[k+" "+("접속실패" if cur.get("app:"+k)==0 else fmt(cur.get("app:"+k))) for k in keys if cur.get("app:"+k)!=200]
    line1="앱 "+str(sum(v==200 for v in states))+"/7 HTTP 200"+(" · "+", ".join(bad) if bad else "")
    back=cur.get("backup_ok")
    line2="restic 보호지도 "+("last_ok 통과" if back is True else "last_ok 미통과" if back is False else "미확인")+" · 성공시각 "+fmt(cur.get("backup_last_success"))+" · 로컬 load5 "+(f"{cur['load5']:.2f}" if type(cur.get("load5")) in (int,float) else "미확인")
    if cur.get("load5") is not None and cur["load5"]>=15:line2+=(" (연속 관측)" if cur.get("sustained_high") is True else " (지속 미확인)")
    def ratio(r):
        return 100*r["ok"]/r["calls"] if isinstance(r,dict) and type(r.get("ok")) is int and type(r.get("calls")) is int and 0<=r["ok"]<=r["calls"] and r["calls"]>0 else None
    ratios=[]
    for rid in ("R005","E001"):
        ca,pa=cur.get(rid),prev.get(rid)
        a,b=ratio(ca),ratio(pa)
        ce,pe=cur.get("stats_epoch"),prev.get("stats_epoch")
        compatible=False
        if a is not None and b is not None and isinstance(ce,dict) and isinstance(pe,dict):
            try:
                compatible=(ce["version"]==pe["version"] and ce["created_at"]==pe["created_at"] and datetime.fromisoformat(ce["updated_at"])>=datetime.fromisoformat(pe["updated_at"]) and ca["calls"]>=pa["calls"] and ca["ok"]>=pa["ok"] and ca["calls"]-ca["ok"]>=pa["calls"]-pa["ok"] and all(type(ca.get(k)) is int and ca[k]>=v for k,v in pa.items() if k not in ("calls","ok")))
            except Exception:pass
        ratios.append(rid+" "+(f"{a:.1f}%" if a is not None else "?")+" Δ"+(f"{a-b:+.1f}%p" if compatible else "?"))
    line3="누락 관측 registry "+fmt(cur.get("missing_registry"))+" / stale "+fmt(cur.get("missing_stale"))+" · 큐 "+"/".join(fmt(cur.get("queue:"+k)) for k in ("대기","진행중","보류","제안함"))+"(대기/진행/보류/제안) · 기록 성공률 "+", ".join(ratios)+" (사전점검 성공 제외·실소비 별도)"
    return [line1,line2,line3]


def _daily_3line_events(cur,prev):
    events=[]
    names={"backup_ok":"restic 지도","missing_registry":"registry 누락","missing_stale":"stale 누락","sustained_high":"load5 연속 과부하 관측"}
    for key,v in cur.items():
        old=prev.get(key)
        if key in ("app:study","app:invest","app:music","app:shift","app:health","app:growth","app:core_map"):
            if isinstance(cur.get("app_paths"),dict) and cur.get("app_paths")==prev.get("app_paths") and type(old) is int and old==200 and type(v) is int and (v==0 or 100<=v<=599) and v!=200:
                events.append(key[4:]+" 200→"+("접속실패" if v==0 else str(v)))
        elif key=="backup_ok" and old is True and v is False:events.append(names[key]+" 통과→미통과")
        elif key in ("missing_registry","missing_stale") and type(old) is int and type(v) is int and 0<=old<v:events.append(names[key]+" "+str(old)+"→"+str(v))
        elif key=="sustained_high" and old is False and v is True:events.append(names[key]+" 없음→발생")
    return events


def _hook_daily_3line_health(now=None,state_path=None,collect=None,notify=None):
    if os.getenv("DAILY_3LINE_HEALTH_V1","1")=="0":return []
    now=datetime.now().astimezone() if now is None else now
    if now.hour<7:return []
    p=STAMP_DIR/"daily_3line_health.json" if state_path is None else state_path
    result=lambda rc,tail:[{"name":"daily:3line-health","rc":rc,"tail":tail}]
    try:
        old=json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(old,dict) or old.get("schema")!=1 or not isinstance(old.get("observed"),dict):raise ValueError("invalid baseline")
        for key in ("study","invest","music","shift","health","growth","core_map"):
            if "app:"+key not in old["observed"]:raise ValueError("baseline app scope")
            v=old["observed"]["app:"+key]
            if v is not None and not (type(v) is int and (v==0 or 100<=v<=599)):raise ValueError("baseline app status")
        oldday=datetime.fromisoformat(old["day"]).date()
        if oldday>now.date():raise ValueError("future baseline")
    except FileNotFoundError:old={};oldday=None
    except Exception:return result(2,"BASELINE_INVALID; owner review")
    same_day=oldday==now.date()
    tries=0
    if same_day:
        # 261228 묶음B: 입력 누락(partial)으로 커밋된 날만 유한 재확인 — 60분 간격·하루 최대 3회(기본 ON, 롤백 DAILY_3LINE_PARTIAL_RECHECK_V1=0)
        if os.getenv("DAILY_3LINE_PARTIAL_RECHECK_V1","1")=="0" or old.get("partial") is not True:return []
        try:
            _at=datetime.fromisoformat(str(old.get("generated_at") or ""))
            tries=int(old.get("recheck_count") or 0)
        except Exception:return []
        # 261229 슬롯1: CODEX2_20261228_DAILY_HEALTH_RECHECK_V2_WAIT 코드팩 흡수 — 같은 날 partial 재확인 판정을 daily_health_contract_v2.decide 로 한다(롤백 DAILY_HEALTH_CONTRACT_V2_V1=0).
        _dhc_dec=None
        if os.getenv("DAILY_HEALTH_CONTRACT_V2_V1","1")!="0":
            try:
                if str(SCRIPTS) not in sys.path:sys.path.insert(0,str(SCRIPTS))
                from zr_modules import daily_health_contract_v2 as _dhc
                _dhc_dec=_dhc.decide(now.isoformat(timespec="seconds"),{"day":old.get("day"),"generated_at":old.get("generated_at"),"partial":True,"attempt_count":tries+1,"notification":(old.get("alert_attempt") or "NONE")},None,max_attempts=3,min_retry_seconds=3600)
            except Exception:
                _dhc_dec=None
        if _dhc_dec is not None:
            if _dhc_dec.get("action")!="RECHECK":return []
        elif _at.tzinfo is None or (now-_at).total_seconds()<3600 or tries>=3:return []
        prev=old.get("prev_observed") if isinstance(old.get("prev_observed"),dict) else {}
    else:
        prev=old.get("observed",{}) if oldday and (now.date()-oldday).days==1 else {}
    try:
        cur=(collect or _daily_3line_collect)(now)
        lines=_daily_3line_render(cur,prev)
        events=[] if same_day else _daily_3line_events(cur,prev)
    except Exception:return result(2,"COLLECTION_UNKNOWN")
    if len(lines)!=3 or any(type(x) is not str or not x or "\n" in x or "\r" in x for x in lines):return result(2,"REPORT_INVALID")
    critical=("backup_ok","load5","missing_registry","missing_stale","queue:대기","queue:진행중","queue:보류","queue:제안함","R005","E001")
    partial=any(cur.get(k) is None for k in critical) or (cur.get("backup_ok") is True and cur.get("backup_last_success") is None) or any(cur.get("app:"+k) is None for k in ("study","invest","music","shift","health","growth","core_map")) or (cur.get("load5") is not None and cur["load5"]>=15 and cur.get("sustained_high") is None)
    packet={"schema":1,"day":now.date().isoformat(),"generated_at":now.isoformat(timespec="seconds"),"lines":lines,"observed":cur,"alerts":events,"alert_attempt":"INTENT_RECORDED" if events else "NONE","partial":partial,"prev_observed":prev,"recheck_count":(tries+1 if same_day else 0)}
    def commit(d):
        tmp=p.with_name(p.name+".tmp."+str(os.getpid()))
        with tmp.open("x",encoding="utf-8") as f:
            json.dump(d,f,ensure_ascii=False,indent=1,allow_nan=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,p)
    try:commit(packet)
    except Exception:return result(2,"STATE_WRITE_FAILED")
    if events:
        body="N100 일일 상태 악화 "+str(len(events))+"건\n"+" · ".join(events)
        try:
            if notify is None:
                r=subprocess.run([str(HOME/".hermes/bin/n100-notify"),"N100 일일 상태 악화",body],capture_output=True,text=True,timeout=10)
                sent=type(r.returncode) is int and r.returncode==0 and __import__("re").fullmatch(r"SENT 2[0-9]{2}",r.stdout.strip()) is not None
            else:sent=notify("N100 일일 상태 악화",body) is True
        except Exception:sent=False
        packet["alert_attempt"]="ACCEPTED" if sent else "UNKNOWN_NO_RETRY"
        try:commit(packet)
        except Exception:return result(2,"ALERT_RESULT_UNKNOWN")
    return result(2 if partial or packet["alert_attempt"]=="UNKNOWN_NO_RETRY" else 0,"3 lines committed; alert="+packet["alert_attempt"]+("; PARTIAL" if partial else ""))


# 261228 슬롯4: NAS(CIFS) 지연 같은 외부 I/O 대기로 허브 항목이 타임아웃(rc=124)되면 그 항목을 hard 실패(1)로
#   몰아 유닛 전체를 failed(status=1/FAILURE)로 만들던 문제 근본수리. 외부 저장소·원격 I/O 에 기대는 항목의
#   타임아웃은 소프트 경고(rc=2, unit SuccessExitStatus=0 2)로 강등하고 영수증에 soft_timeout=True 로 남긴다.
#   롤백(1초): HUB_SOFT_TIMEOUT_V1=0 → 예전처럼 타임아웃=hard 실패.
HUB_SOFT_TIMEOUT_ENV = "HUB_SOFT_TIMEOUT_V1"
HUB_SOFT_TIMEOUT_ITEMS = frozenset({
    # NAS(/mnt/nas_10tb) 를 읽고/쓰는 15m 항목 (2026-12-28 실측 grep)
    "design-registry-sync", "support-closed-loop", "muse2-hot-index", "sync-ocr-cache",
    "queue-doc-journal", "idea-collect", "workpack-attach", "external-ingest-15m", "recipe-exec-wire",
    # 원격 HTTP/도커를 기다리는 15m 항목
    "model-health-watch", "app-health-api", "apprise-alert-pipe", "opportunity-radar",
})


def _hub_soft_timeout_on() -> bool:
    return os.getenv(HUB_SOFT_TIMEOUT_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _hub_norm_rc(name: str, rc: int, cfg: dict) -> int:
    """항목 rc → 허브 규약 정규화(0 성공 · 2 소프트 경고 · 1 hard 실패).
    타임아웃(rc=124)이라도 HUB_SOFT_TIMEOUT_ITEMS 의 외부 I/O 항목은 소프트 경고(2)로 강등."""
    ok_rcs = set(cfg.get("ok_rcs", [0]))
    if rc in ok_rcs:
        return 0
    if rc == 2:
        return 2
    if rc == 124 and _hub_soft_timeout_on() and name in HUB_SOFT_TIMEOUT_ITEMS:
        return 2
    # 2026-12-29 keyring_2: 감사형 항목(cfg soft_rcs)의 위반 rc 는 소프트 경고(2)로 — 허브 유닛이 매시간
    #   '실패'로 기록돼 sentinel·r65 가 우는 고리를 끊는다. 롤백: POLICY_HUB_SOFT_V1=0
    if os.environ.get("POLICY_HUB_SOFT_V1", "1").strip() != "0" and rc in set(cfg.get("soft_rcs") or []):
        return 2
    return 1


def _hub_unit_exit_code(worst: int) -> int:
    """HUB_WARN_NOT_FAIL_V1: 경고(rc=2)는 영수증엔 남기되 유닛 종료코드는 0(성공)으로 반환.
    롤백: HUB_WARN_NOT_FAIL_V1=0 — 기존 worst(rc=2 포함) 그대로 반환."""
    if os.environ.get("HUB_WARN_NOT_FAIL_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
        return 0 if worst == 2 else worst
    return worst


def _run_capture(cmd, timeout, env):
    """261226-T4: 자식+손자까지 프로세스 그룹 하나로 묶어 타임아웃 때 통째로 SIGKILL.
    subprocess.run(timeout) 은 직계 자식만 죽여 queue_board.py add 같은 손자가 보드락을 쥔 채 남았다."""
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         env=env, start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, (out or "") + (err or "")
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except Exception:
            pass
        try:
            p.wait(timeout=5)
        except Exception:
            pass
        raise


def _run_item_commands(name, cfg, env, started):
    """One wall-clock budget for Gemini ingest + optional registry sync."""
    # 261228 슬롯4: queue-board-recheck 만 외부 상한을 동적으로 읽는다(HUB38_RECHECK_TIMEOUT_V1=0 → 180s).
    budget = hub38_recheck_timeout() if name == "queue-board-recheck" else cfg.get("timeout", 300)
    rc, combined = _run_capture(cfg["cmd"], budget, env)
    if rc != 0 or "post_cmd" not in cfg:
        return rc, combined
    if name == "gemini-box-sync":
        if os.environ.get("HUB_ITEM_WALL_BUDGET_V1", "1") == "0":
            return 2, combined + "\npost deferred: safe rollback"
        remaining = budget - (time.monotonic() - started)
        if remaining <= 0:
            return 124, combined + "\npost deferred: item budget exhausted"
        rc, post = _run_capture(cfg["post_cmd"], remaining, env)
    else:
        rc, post = _run_capture(cfg["post_cmd"], budget, env)
    return rc, combined + post


def run_group(group: str, dry_run: bool = False) -> int:
    if os.getenv("TIMER_MERGE_CORE038_V1", "1") == "0":
        print("TIMER_MERGE_CORE038_V1=0 hub disabled")
        return 0

    # 261227-361 (87): 1회성 타임아웃 스택 덤프 무장 — dry_run 은 실제 실행이 아니라 무장 안 함.
    _fh_file = None
    if not dry_run:
        _fh_armed, _fh_file = _timer_hub_faulthandler_arm(group)

    STAMP_DIR.mkdir(parents=True, exist_ok=True)
    RECEIPT_DIR.mkdir(parents=True, exist_ok=True)

    lock_path = f"/tmp/timer_hub_core038_{group}.lock"
    lock_fh = open(lock_path, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print(f"SKIP_LOCKED:{group}")
        _timer_hub_faulthandler_disarm(_fh_file)
        return 0

    # 261229-275 HEAVY_GATE_JITTER_V1: 정각(:00) 크론 몰림 완화 — 1h 버킷을 이름 해시 고정 오프셋만큼 늦춰 깨운다.
    #   롤백: HEAVY_GATE_JITTER_V1=0 → 지터 0 (예전처럼 정각 즉시 시작).
    if group == "1h" and not dry_run:
        try:
            if str(SCRIPTS) not in sys.path:
                sys.path.insert(0, str(SCRIPTS))
            import heavy_gate as _hg
            _joff = _hg.jitter_seconds("timer_hub_core038:%s:%s" % (group, time.strftime("%Y%m%d%H")), max_s=45)
            if _joff > 0:
                print("JITTER_OFFSET:%s:%.1fs" % (group, _joff))
                time.sleep(_joff)
        except Exception as _jexc:
            print("jitter_skip:%s" % type(_jexc).__name__)

    # 261227 슬롯2: load_gate 단일 AIMD — 동시 레인 상한·백오프를 지킨다.
    _lane_ok, _lane_why, _lane_backoff = _hub_aimd_lane_acquire(group, dry_run=dry_run)
    if not _lane_ok and _lane_backoff > 0 and not dry_run:
        time.sleep(min(12.0, _lane_backoff))  # 백오프: 짧게 기다렸다 한 번만 다시 본다
        _lane_ok, _lane_why, _lane_backoff = _hub_aimd_lane_acquire(group, dry_run=dry_run)
    if not _lane_ok:
        msg = f"AIMD_SKIP:{group}:{_lane_why}"
        print(msg)
        try:
            (RECEIPT_DIR / f"hub_core038_{group}.json").write_text(
                json.dumps({"ts": datetime.now().isoformat(timespec="seconds"), "group": group,
                            "rc": 0, "skipped": "aimd", "reason": _lane_why,
                            "elapsed_ms": 0, "results": [{"name": "aimd_lane_skip", "rc": 0, "tail": _lane_why}]},
                           ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        _timer_hub_faulthandler_disarm(_fh_file)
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
    # 261228 HUB_DEDUP_1228: paperless-sync 는 hub37 daily_night(원래 하루 1회 타이머)가 정본.
    #   core038 1h 에도 겹쳐 등록돼 매시간 약 150초씩 2중 실행되던 것을 건너뛴다.
    #   롤백: CORE038_DEDUP_1228=0 → 예전처럼 1h 마다 실행.
    _dedup_drop = set() if os.getenv("CORE038_DEDUP_1228", "1").strip() == "0" else {"paperless-sync"}
    for name in GROUPS[group]:
        if group == "1h" and name in _dedup_drop:
            print(f"{name}: skipped (HUB_DEDUP_1228: hub37 daily_night 정본)")
            continue
        if name == "daily-scorecard" and os.getenv("HUB38_DAILY_SCORECARD_V1", "1").strip() == "0":
            print(f"{name}: skipped (HUB38_DAILY_SCORECARD_V1=0)")
            continue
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

        # 261227 슬롯2: 항목 시작 전 load_gate 단일 AIMD 재판정 — 차단·백오프면 남은 항목 정지.
        _bo_hit, _bo_why = _hub_aimd_item_backoff()
        if _bo_hit:
            print(f"{name}: aimd_backoff_skip ({_bo_why})")
            results.append({"name": name, "rc": 0, "tail": "aimd_backoff_skip:" + _bo_why})
            break

        # 261229-275 HEAVY_GATE_JITTER_V1: 무거운 작업 동시성 문지기(야간 1개·백업 회피·SURGE 차단).
        _hg_held = False
        try:
            if str(SCRIPTS) not in sys.path:
                sys.path.insert(0, str(SCRIPTS))
            import heavy_gate as _hg
            if _hg.is_heavy(name):
                _hg_ok, _hg_why = _hg.acquire(name)
                if not _hg_ok:
                    print(f"{name}: heavy_gate_skip ({_hg_why})")
                    results.append({"name": name, "rc": 0, "tail": "heavy_gate_skip:" + _hg_why})
                    continue
                _hg_held = True
        except Exception as _hgexc:
            print(f"heavy_gate_err:{name}:{type(_hgexc).__name__}")

        if group == "daily":
            _mark_daily(name)
        else:
            (STAMP_DIR / f"hub_core038_{name}.ts").write_text(str(time.time()), encoding="utf-8")

        child_env = {**os.environ, "HOME": str(HOME), "HERMES_HOME": str(HOME / ".hermes")}
        _t_item = time.monotonic()  # 261226-T4: 항목별 소요(ms) 실측
        try:
            rc, combined = _run_item_commands(name, cfg, child_env, _t_item)
            tail = combined[-300:]
            if "log_file" in cfg and combined:
                log_p = HOME / ".hermes/logs" / cfg["log_file"]
                log_p.parent.mkdir(parents=True, exist_ok=True)
                with open(log_p, "a", encoding="utf-8") as lf:
                    lf.write(combined)
        except subprocess.TimeoutExpired:
            rc = 124
            tail = "TimeoutExpired"
        except Exception as e:
            rc = 1
            tail = type(e).__name__
        _ms = int((time.monotonic() - _t_item) * 1000)

        ok_rcs = set(cfg.get("ok_rcs", [0]))
        norm = _hub_norm_rc(name, rc, cfg)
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
        item_result = {"name": name, "rc": rc, "tail": tail, "ms": _ms}
        if rc == 124 and norm == 2:
            item_result["soft_timeout"] = True
        results.append(item_result)
        print(f"{name}: rc={rc} {_ms}ms")
        if _hg_held:
            try:
                _hg.release(name)
            except Exception:
                pass

    if group == "daily" and not dry_run:
        health_result = _hook_daily_3line_health()
        results += health_result
        if worst == 0 and any(r.get("rc") != 0 for r in health_result):
            worst = 2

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
    # 261226-80: 앱 콘텐츠 0토큰 통합 검색 색인 — daily 1회만(30분 스로틀)
    if group == "daily" and not dry_run:
        try:
            if str(SCRIPTS) not in sys.path:
                sys.path.insert(0, str(SCRIPTS))
            from zr_modules import app_content_meili as _acm
            _acm.sync_all(with_nas=True)
            print("app_content_meili: synced")
        except Exception as _e:  # noqa: BLE001
            print("app_content_meili skipped:", type(_e).__name__)
    _hub_aimd_lane_release(group)
    _timer_hub_faulthandler_disarm(_fh_file)
    return _hub_unit_exit_code(worst)







if __name__ == "__main__":
    if "--list" in sys.argv:
        print(json.dumps(GROUPS, ensure_ascii=False))
        raise SystemExit(0)
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    if "--selftest-faulthandler" in sys.argv:
        raise SystemExit(selftest_faulthandler())
    if "--selftest-zeroguards" in sys.argv:
        raise SystemExit(selftest_zero_guards())
    if "--selftest-extwatch4" in sys.argv:
        raise SystemExit(selftest_external_watch_4())
    if "--selftest-timerhubops" in sys.argv:
        raise SystemExit(selftest_timer_hub_ops())
    if "--prebrief-tts" in sys.argv:
        slot_arg = [a.split("=", 1)[1] for a in sys.argv if a.startswith("--slot=")]
        slot_val = slot_arg[0] if slot_arg else "krx_pre"
        res = _hook_prebrief_tts(force_slot=slot_val, force="--force" in sys.argv)
        print(json.dumps(res, ensure_ascii=False))
        raise SystemExit(0 if (res and res[0].get("rc") == 0) else 1)
    dry = "--dry-run" in sys.argv
    grp = [a.split("=", 1)[1] for a in sys.argv if a.startswith("--group=")]
    if grp and grp[0] == "5m":
        grp[0] = "3m"
    if not grp or grp[0] not in GROUPS:
        print("usage: --group=3m|15m|1h|daily [--dry-run] [--list]")
        raise SystemExit(1)
    raise SystemExit(run_group(grp[0], dry_run=dry))

