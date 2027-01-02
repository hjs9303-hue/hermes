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
    "unified-health-quota": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "unified_health_quota_0tok.py"), "--auto-repair", "--apply"],
        "throttle": 0,
        "timeout": 120,
        "ok_rcs": [0, 2],
    },
    "auto-gap-proposer": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "auto_gap_ticket_proposer_0tok.py")],
        "throttle": 0,
        "timeout": 120,
        "ok_rcs": [0, 1],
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
    # 270102-INV-NEWS-04: 투자서재 '오늘 뉴스 관련 단원 사례' 데이터 재생성(0토큰, 매시간)
    "invest-library-news-cases": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "investment/invest_library_news_cases.py"), "--write"],
        "throttle": 0,
        "timeout": 90,
        "log_file": "invest_library_news_cases.log",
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
    # 261230 슬롯1: disk_retention_guard(슬롯3 구축·dry-run 전용·삭제 0) 1h 편입 — .hermes 5년 누적 비대화 예방.
    #   --apply/--confirm-staging 없이 기본 dry-run 만 실행(리포트 state/disk_retention_report.json 갱신, 대상 파일 삭제 0).
    #   1초 롤백: DISK_RETENTION_HUB_V1=0 → 항목 skip.
    "disk-retention-guard": {
        "cmd": ["/usr/bin/nice", "-n", "19", "/usr/bin/ionice", "-c3",
                "/usr/bin/python3", str(SCRIPTS / "disk_retention_guard.py")],
        "throttle": 0,
        "timeout": 180,
        "log_file": "disk_retention_guard_hub.log",
    },
    # 261231-310: zero_token_patrol --write 를 daily(새벽 1회) 편입 — 0토큰 순찰 이상을 제안함에 하루 최대 3건 적재.
    #   이상 0건이면 제안함 무변경(스크립트 자체 처리). 롤백(1초): ZERO_TOKEN_PATROL_HUB_V1=0 → 항목 skip.
    "zero-token-patrol": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "zero_token_patrol.py"), "--write"],
        "min_hour": 1,
        "timeout": 120,
        "log_file": "zero_token_patrol_hub.log",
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
        "kind": "PURE",
        "policy_approved": True,
        "effect_free": True,
        "periodic_required": False,
        "complete_inputs": True,
        "policy_revision": "261230-140-v1",
        "input_scope": "evid_gate_selftest+queue_board+verify+completion_five",
        "max_age_s": 86400,
        "source_paths": [str(SCRIPTS / "evid_gate_selftest.py")],
        "input_paths": [
            str(SCRIPTS / "queue_board.py"),
            str(SCRIPTS / "queue_board_verify.py"),
            str(SCRIPTS / "completion_five.py"),
            str(SCRIPTS / "queue_board_notify.py"),
            str(SCRIPTS / "zr_modules/qb_split_base.py"),
            str(SCRIPTS / "zr_modules/qb_split_claim.py"),
        ],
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
        # 261219-Z0816: rc=1은 크래시가 아니라 경보 발견 신호(지문 변동 시 1회, 억제 시 rc0)라
        # modular-zero-auto·error-sentinel과 같은 ok_rcs 규약. 경보 자체는 scan_meta_alerts·자동티켓으로 전달되고,
        # rc=2 이상 진짜 실행 실패는 그대로 허브 실패로 남는다.
        "ok_rcs": [0, 1],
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
    "radar112-payload": {    # 261231-678: /invest-v2/ 역매공파 112 레이더 payload (15m 버킷 + 1800s throttle · 읽기 전용)
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "neon_live_c/radar112/radar112_payload.py")],
        "throttle": 1800,
        "timeout": 120,
        "log_file": "radar112_payload.log",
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
    "auto-discovery": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "auto_discovery_loop.py")],
        "throttle": 7000,
        "timeout": 120,
        "log_file": "auto_discovery_loop.log",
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
        # 261230 슬롯4: CIFS 공유(5,517파일·link-dest) 스냅샷이 900s 예산을 매번 넘겨 rc=124 → daily 유닛 failed.
        #   실측: 12-27~30 스냅샷 디렉터리에 .complete 가 없다(미완성). 예산을 1시간으로 올리고,
        #   그래도 넘기면 소프트 경고(2)로 내려 유닛을 죽이지 않는다(HUB_SOFT_TIMEOUT_ITEMS 등록).
        #   1초 롤백: HUB38_NAS_SNAPSHOT_TIMEOUT_V1=0 → 예전 900s (값 조정: HUB38_NAS_SNAPSHOT_TIMEOUT_SEC).
        "timeout": (900 if os.environ.get("HUB38_NAS_SNAPSHOT_TIMEOUT_V1", "1").strip() == "0"
                    else int(os.environ.get("HUB38_NAS_SNAPSHOT_TIMEOUT_SEC", "3600") or 3600)),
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
        # 261230 슬롯4: 품질 게이트는 '감사 보고' 항목 — 위반 1건에 허브 유닛 전체가 failed(×)로 찍혔다
        #   (실측 12-30 06:58 run_all_gates rc=1 → daily 유닛 status=1/FAILURE, 원인은 타 슬롯 진행중 파일).
        #   위반 내용은 quality_gate.log·영수증 rc=1·tail 에 그대로 남기고, 유닛 종료코드만 소프트 경고(2)로.
        #   1초 롤백: POLICY_HUB_SOFT_V1=0 → 기존대로 하드 실패.
        "soft_rcs": [1],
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
        # 270101 지우님 07:12 승인(C+A): 주 1회(일 04:20) → 매일 1회(19:13 창, 세대 생성 09:00~11:30 이후 커버).
        #   ASTRA 엄격 영수증(pending_latest HOLD=실패) ↔ 매일 세대 정합. 롤백: weekday [6] + min_hour 4 복원.
        "min_hour": 19,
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
        "kind": "PURE",
        "policy_approved": True,
        "effect_free": True,
        "periodic_required": False,
        "complete_inputs": True,
        "policy_revision": "261230-140-v1",
        "input_scope": "design_registry+design_packs",
        "max_age_s": 86400,
        "source_paths": [str(SCRIPTS / "zr_modules/app_builder_design_registry.py")],
        "input_paths": [
            str(HOME / ".hermes/services/runtime/dashboard/shared/modules/design_registry.json"),
            str(HOME / ".hermes/services/runtime/dashboard/shared/modules/design_packs"),
        ],
    },
    # 261231 지우 님 승인 [#82159]: session_start_verify 1시간 자동 실행(신규 타이머·유닛 0개).
    #   exit 0=PASS · 1=FAIL findings(현재 기존 FAIL 2건) · 2=WARN(broken symlink/NAS 경고).
    #   1·2 는 policy-gate 와 같은 soft_rcs 규약으로 소프트 경고(2) — 실패 알람 폭주 없음. rc·tail 은 영수증에 그대로 남는다.
    #   롤백 1초: GROUPS["1h"] 에서 "session-symlink-verify" 한 줄 제거(또는 백업 복원).
    "session-symlink-verify": {
        "cmd": ["/usr/bin/python3", str(SCRIPTS / "session_start_verify.py")],
        "throttle": 0,
        "timeout": 180,
        "log_file": "session_start_verify_hub.log",
        "soft_rcs": [1],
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
        "radar112-payload",
    ],
    "1h": [
        "auto-discovery",
        "paperless-sync",
        "zero-routines", "hq-checks",
        "hermes-compound-learning", "zero-token-hub-1h", "music-auto-meta-zero",
        "google-news-collector", "rss-knowledge-harvester", "gemini-design-to-tickets",
        "metrics-hourly", "news-summary-daily-hourly",
        "invest-library-news-cases",
        "docker-bridge-sync", "docker-ops-bridge",
        "gemini-reply-triage",
        "immunity-journal-digest",
        "daily-scorecard",
        "invest-signal-cross-inference",
        "disk-retention-guard",
        # 261231 지우 님 승인 [#82159]: session_start_verify 1시간 자동 실행
        "session-symlink-verify",
        # 261225 TIMER-CRON-UNIFY 흡수
        "hot-sync", "policy-gate",
        "unified-health-quota", "auto-gap-proposer",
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
        # 261231-310: 0토큰 순찰 zero_token_patrol --write (새벽 1회 · min_hour=1)
        "zero-token-patrol",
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












# 261225-ADVICE55: 자가수리 하루 상한 — 같은 대상은 하루 최대 N회까지만 자동 시도.
# 270101 지우님 07:04 승인: 기본 무제한(0). 상한을 걸려면 HUB_SELFHEAL_DAILY_CAP=3 (롤백=env 3). CB_ALERT_COOLDOWN_SEC·서킷 로직 보존.
SELFHEAL_DAILY_CAP = int(os.getenv("HUB_SELFHEAL_DAILY_CAP", "0") or 0)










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






# ── 상시 컨테이너 3종 자동 복구 가드 (270101-476) ─────────────────────────────
# 2027-01-01 19:52 uptime-kuma·dockge·hermes-n8n 이 명시적 stop 뒤 자동 재시작되지 않아
# (RestartPolicy unless-stopped) kuma_team_alert 가 연속 실패했다. 3분 버킷 훅에서 세 컨테이너의
# State.Status 를 보고 running 이 아니면 docker start(unpause) 로 되살린다. 신규 타이머·데몬 0.
# 롤백: HUB_CONTAINER_RECOVER_V1=0 (또는 ENABLE_HUB_CONTAINER_RECOVER=0) → 이 점검만 즉시 꺼짐.
# 정비 중 잠시 멈추려면 ~/.hermes/state/container_recover_hold.txt 에 컨테이너 이름(또는 all) 한 줄.
CONTAINER_RECOVER_NAMES = ("uptime-kuma", "dockge", "hermes-n8n")
CONTAINER_RECOVER_ENV = "HUB_CONTAINER_RECOVER_V1"
CONTAINER_RECOVER_BACKOFF_SEC = 600
CONTAINER_RECOVER_STATE = STAMP_DIR / "container_recover_state.json"
CONTAINER_RECOVER_HOLD = STAMP_DIR / "container_recover_hold.txt"
CONTAINER_RECOVER_DOCKER = "/usr/bin/docker"


def _container_recover_on() -> bool:
    if os.getenv(CONTAINER_RECOVER_ENV, "1").strip().lower() in ("0", "false", "off", "no"):
        return False
    return _selfheal_on("CONTAINER_RECOVER")


def _container_recover_hold() -> set:
    try:
        raw = CONTAINER_RECOVER_HOLD.read_text(encoding="utf-8")
    except Exception:
        return set()
    return {x.strip() for x in raw.replace(",", "\n").splitlines() if x.strip()}


def _docker_container_states(names) -> dict:
    states = {n: "missing" for n in names}
    exe = CONTAINER_RECOVER_DOCKER if os.path.exists(CONTAINER_RECOVER_DOCKER) else "docker"
    try:
        r = subprocess.run([exe, "inspect", "-f", "{{.Name}} {{.State.Status}}"] + list(names),
                           capture_output=True, text=True, timeout=15)
        for line in (r.stdout or "").splitlines():
            parts = line.strip().split()
            if len(parts) >= 2:
                nm = parts[0].lstrip("/")
                if nm in states:
                    states[nm] = parts[1]
    except Exception as exc:
        states = {n: "error:" + type(exc).__name__ for n in names}
    return states


def _docker_container_revive(name: str, state: str):
    exe = CONTAINER_RECOVER_DOCKER if os.path.exists(CONTAINER_RECOVER_DOCKER) else "docker"
    verb = "unpause" if state == "paused" else "start"
    try:
        r = subprocess.run([exe, verb, name], capture_output=True, text=True, timeout=30)
        ok = r.returncode == 0
        tail = ((r.stdout or "") + " " + (r.stderr or "")).strip().replace("\n", " ")[:120]
        return ok, tail
    except Exception as exc:
        return False, type(exc).__name__


def _hook_container_recover(now: float | None = None) -> list:
    if not _container_recover_on():
        return []
    now = time.time() if now is None else now
    names = list(CONTAINER_RECOVER_NAMES)
    hold = _container_recover_hold()
    states = _docker_container_states(names)
    state = _read_json(CONTAINER_RECOVER_STATE, {})
    attempts = state.get("attempts") if isinstance(state.get("attempts"), dict) else {}
    started, failed, skipped = [], [], []
    for name in names:
        st = states.get(name, "unknown")
        if st == "running":
            continue
        if name in hold or "all" in hold:
            skipped.append(name + ":hold")
            continue
        if st == "missing":
            failed.append(name + ":missing")
            continue
        prev = attempts.get(name) if isinstance(attempts.get(name), dict) else {}
        if prev and not prev.get("ok") and (now - float(prev.get("ts", 0) or 0)) < CONTAINER_RECOVER_BACKOFF_SEC:
            skipped.append(name + ":backoff")
            continue
        ok, tail = _docker_container_revive(name, st)
        attempts[name] = {"ts": now, "ok": ok, "from": st, "tail": tail[:120]}
        if ok:
            started.append(name)
        else:
            failed.append(name + ":" + tail[:60])
    if not started and not failed and not skipped:
        return []
    _sh_log(f"CONTAINER_RECOVER started={started} failed={failed} skipped={skipped} states={states}")
    if started:
        _alert_once("container_recover", "상시 컨테이너 자동 복구",
                    "꺼져 있던 컨테이너를 다시 켰습니다: " + ", ".join(started), now=now)
    if failed:
        _alert_once("container_recover_fail", "상시 컨테이너 복구 실패",
                    "; ".join(failed), now=now)
    state["attempts"] = attempts
    state["last_run"] = now
    state["last_states"] = states
    _write_json(CONTAINER_RECOVER_STATE, state)
    return [{"name": "selfheal:container-recover", "rc": 0 if not failed else 1,
             "tail": json.dumps({"states": states, "started": started, "failed": failed},
                                ensure_ascii=False)[:200]}]


def _run_selfheal_hooks(group: str) -> list:
    if not _selfheal_on("MASTER"):
        return []
    out = []
    if group == "3m":
        out += _hook_worker_timers()
        out += _hook_boot_check()
        out += _hook_hive_watchdog()
        out += _hook_prebrief_tts()
        out += _hook_container_recover()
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
    # 261230 슬롯4: CIFS 공유 스냅샷(5,517파일) — 외부 NAS I/O 지연으로 900s 를 넘겨 rc=124 였다.
    #   타임아웃은 소프트 경고(2)로(영수증 soft_timeout=True). 1초 롤백: HUB_SOFT_TIMEOUT_V1=0.
    "nas-snapshot",
})


def _hub_soft_timeout_on() -> bool:
    return os.getenv(HUB_SOFT_TIMEOUT_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


# 261230 슬롯1: 단발 일시 오류 완화 — duckdns-update(rc=22 curl HTTP)·ticket-wake(rc=124 timeout)·
#   gemini-reply-triage(rc=124 timeout)의 '첫 1회' 일시 오류는 그룹 전체 유닛 hard fail(1)로 승격하지 않고
#   소프트 경고(2)로 기록한다. 단, 연속 실패 2회 이상이거나 일시 코드(124/22) 외의 진짜 비정상 종료는
#   그대로 hard 실패(1) — 숨기지 않는다. 항목별 연속 실패 횟수는 state/hub_soft_rc/<이름>.json 에 남기고
#   성공하면 0으로 초기화한다. 롤백(1초): HUB_SOFT_RC_V1=0 → 예전처럼 모두 hard 실패(상태 파일도 안 씀).
HUB_SOFT_RC_ENV = "HUB_SOFT_RC_V1"
HUB_SOFT_RC_ITEMS = frozenset({"duckdns-update", "ticket-wake", "gemini-reply-triage"})
HUB_SOFT_RC_CODES = frozenset({124, 22})  # 124=timeout, 22=curl HTTP 오류(-f)
HUB_SOFT_RC_MAX_CONSECUTIVE = 2  # 이 횟수 이상 연속 실패면 hard 실패 유지


def _hub_soft_rc_on() -> bool:
    return os.getenv(HUB_SOFT_RC_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _hub_disk_retention_on() -> bool:
    """261230 슬롯1: disk-retention-guard 1h 편입 롤백 스위치(기본 ON · DISK_RETENTION_HUB_V1=0 → skip)."""
    return os.getenv("DISK_RETENTION_HUB_V1", "1").strip() != "0"


def _hub_zero_token_patrol_on() -> bool:
    """261231-310: zero-token-patrol daily 편입 롤백 스위치(기본 ON · ZERO_TOKEN_PATROL_HUB_V1=0 → skip)."""
    return os.getenv("ZERO_TOKEN_PATROL_HUB_V1", "1").strip() != "0"


# ══════════════════════ 270101 NI19: external_ingest_pipeline.py 호출 저우선순위(nice -n 19 ionice -c 3) ══════════════════════
#   실측(2027-01-01 07:37): external_ingest_pipeline.py NI=10 · 71.0% CPU · IO full avg10=11.60.
#   nice -n 19 (+ ionice -c 3) 접두로 낮춰 앞단 앱 체감 지연을 없앤다. nice/ionice 가 없으면 접두 없이 그대로 실행(무크래시).
#   1초 롤백: TIMER_HUB_INGEST_LOWPRIO_V1=0 → 예전처럼 원래 cmd 그대로.
def _hub_ingest_lowprio_on() -> bool:
    """270101 NI19: external_ingest_pipeline.py 저우선순위 스위치(기본 ON · TIMER_HUB_INGEST_LOWPRIO_V1=0 → 1초 롤백)."""
    return os.getenv("TIMER_HUB_INGEST_LOWPRIO_V1", "1").strip().lower() not in ("0", "false", "off", "no", "")


def _hub_ingest_lowprio_cmd(cmd):
    """270101 NI19: external_ingest_pipeline.py 호출이면 nice -n 19 (+ 있으면 ionice -c 3) 접두를 붙인다."""
    cmd = list(cmd or [])
    if not cmd or not _hub_ingest_lowprio_on():
        return cmd
    if not any("external_ingest_pipeline.py" in str(a) for a in cmd):
        return cmd
    try:
        import shutil
        nice_bin = shutil.which("nice")
        ionice_bin = shutil.which("ionice")
    except Exception:
        nice_bin, ionice_bin = None, None
    prefix = []
    if nice_bin:
        prefix += [nice_bin, "-n", "19"]
    if ionice_bin:
        prefix += [ionice_bin, "-c", "3"]
    return prefix + cmd


# ══════════════════════ 270101-P0-CPU-DIET-TOP3: cpu_psi_brake → 무거운 항목 PSI 양보 + 15m 내부 시차 분산 ══════════════════════
#   실측(2027-01-01 16:54 / 2027-01-02): external_ingest·build-hub-board 등 무거운 15m 배치와 30분 주기(throttle>=1700)
#   11개 항목의 같은 틱 동시 폭주(:28/:58 ~135s+)를 완화한다.
#   ① PSI 양보: avg300≥45(cpu_psi_brake) 또는 급성 avg10≥65%(HUB_PSI_YIELD_AVG10)면 무거운 12종을 다음 틱으로 양보.
#   ② 15m 시차 분산: 30분 주기 11개 항목을 짝/홀 위상(Phase A/B)으로 반반 분리 + 2초↑ 항목 뒤 짧은 숨고르기(최대 12초).
#   kill 0·기아 방지(40분+ 미실행 시 즉시 허용 · Phase A/B 스로틀 지터 여유 1500초). 1초 롤백: HUB_PSI_YIELD_V1=0 / HUB_15M_STAGGER_V1=0.
HUB_PSI_YIELD_ITEMS = frozenset({
    "external-ingest-15m",
    "gemini-reply-triage",
    "build-hub-board",
    "export-core-map-data",
    "zero-token-hub-15m",
    "sync-ocr-cache",
    "hermes-zero-token-runner",
    "workpack-attach",
    "idea-collect",
    "duckdb-polars-hub",
    "opportunity-radar",
    "radar112-payload",
})
HUB_15M_PHASE_A = frozenset({
    "model-health-watch", "workpack-attach", "app-health-api",
    "skill-usage-recorder", "opportunity-radar",
})
HUB_15M_PHASE_B = frozenset({
    "sync-ocr-cache", "queue-doc-journal", "idea-collect",
    "hermes-zero-token-runner", "error-sentinel", "radar112-payload",
})
HUB_15M_OVERDUE_SEC = 2400.0
HUB_15M_STAGGER_THROTTLE_CAP = 1500


def _hub_psi_yield_on() -> bool:
    return os.getenv("HUB_PSI_YIELD_V1", "1").strip().lower() not in ("0", "false", "off", "no", "")


def _hub_read_cpu_psi_avg10(psi_path: str = "/proc/pressure/cpu"):
    try:
        for line in Path(psi_path).read_text(encoding="utf-8").splitlines():
            if line.startswith("some "):
                for tok in line.split():
                    if tok.startswith("avg10="):
                        return float(tok.split("=", 1)[1])
    except Exception:
        return None
    return None


def _hub_psi_yield_check(name: str, *, psi_path: str = "/proc/pressure/cpu"):
    """(defer, why). 실패는 양보 없음(원래대로 실행) — fail-open."""
    if not _hub_psi_yield_on() or name not in HUB_PSI_YIELD_ITEMS:
        return False, ""
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import cpu_psi_brake as _cpb
        _prev = os.environ.get("CPU_PSI_BRAKE_V1")
        if _prev is None:
            os.environ["CPU_PSI_BRAKE_V1"] = "1"
        try:
            defer, why = _cpb.should_defer(heavy=True)
        finally:
            if _prev is None:
                os.environ.pop("CPU_PSI_BRAKE_V1", None)
        if defer:
            return True, str(why)[:180]
    except Exception:
        pass
    try:
        avg10_thr = float(os.getenv("HUB_PSI_YIELD_AVG10", "65.0") or 0.0)
        if avg10_thr > 0:
            avg10 = _hub_read_cpu_psi_avg10(psi_path)
            if avg10 is not None and avg10 >= avg10_thr:
                return True, f"cpu_psi_avg10={avg10:.1f}>={avg10_thr:.1f}"
    except Exception:
        return False, ""
    return False, ""


def _hub_15m_stagger_on() -> bool:
    return os.getenv("HUB_15M_STAGGER_V1", "1").strip().lower() not in ("0", "false", "off", "no", "")


def _hub_15m_phase_slot(ts: float) -> int:
    """15분 경계(:05/:20/:35/:50 기준)로 :13/:43→0(Phase A), :28/:58→1(Phase B) 위상 반환."""
    return int((float(ts) - 300.0) // 900.0) % 2


def _hub_15m_effective_throttle(name: str, group: str, throttle: int) -> int:
    """15m Phase A/B 30분 주기 항목은 타이머 지터(45초)+틱 단축으로 자기 위상을 놓치지 않게 스로틀 상한을 1500초로 완화."""
    if group == "15m" and _hub_15m_stagger_on() and throttle >= 1700 and (name in HUB_15M_PHASE_A or name in HUB_15M_PHASE_B):
        return min(int(throttle), HUB_15M_STAGGER_THROTTLE_CAP)
    return int(throttle)


def _hub_15m_phase_defer(name: str, group: str, group_ts: float, last_ts: float, now_ts: float):
    """(defer, why). 15m 30분 주기 11개 항목을 Phase A/B로 분산. 40분+ 미실행 시 기아 방지 즉시 허용."""
    if group != "15m" or not _hub_15m_stagger_on():
        return False, ""
    if name in HUB_15M_PHASE_A:
        want = 0
    elif name in HUB_15M_PHASE_B:
        want = 1
    else:
        return False, ""
    cur = _hub_15m_phase_slot(group_ts)
    if cur == want:
        return False, ""
    if last_ts > 0 and (now_ts - last_ts) >= HUB_15M_OVERDUE_SEC:
        return False, ""
    return True, f"slot={cur}!=want={want}"


def _hub_15m_breath_sec(item_ms: int, budget_left: float, *, psi_path: str = "/proc/pressure/cpu") -> float:
    """15m 무거운 항목(>=2000ms) 뒤 짧은 숨고르기(초). 기본 1.5s(PSI avg10>=30이면 2.5s), 총 예산 상한 준수."""
    if not _hub_15m_stagger_on() or item_ms < 2000 or budget_left <= 0:
        return 0.0
    try:
        base = max(0.0, float(os.getenv("HUB_15M_BREATH_SEC", "1.5") or 0.0))
    except (TypeError, ValueError):
        base = 1.5
    if base <= 0:
        return 0.0
    avg10 = _hub_read_cpu_psi_avg10(psi_path)
    sec = (base + 1.0) if (avg10 is not None and avg10 >= 30.0) else base
    return round(min(sec, float(budget_left)), 2)


# ══════════════════════ 270101-P1-POLL-SVC-NETVALUE: 3m 중복 헬스체크 단일 측정 공유 + 무변화 폴링 완화 ══════════════════════
#   실측(2027-01-02): 3m 버킷(실간격 141~225s, 2틱 341~398s)에서 funnel-watchdog(442ms)이 127.0.0.1:8082/health=200
#   정상 확인 직후 service_watchdog(6,969ms)·nginx-watchdog(356ms)이 매 3분(일 480회) 반복 실행된다.
#   ① service_watchdog: 같은 틱 funnel-watchdog 실측이 local_code=200·action=ok·failures=0이면 300s(2틱 1회·~6m, 50% 절감).
#      이상(local_code!=200·rc!=0·실패누적)이면 스로틀 0으로 즉시 기상(이벤트 기상).
#   ② nginx-watchdog: 최근 15분 이내 nginx_watchdog.json이 action=ok·active·listening_8443 모두 정상이면 300s(~6m, 50% 절감).
#      미확인/오래됨/비정상이면 fail-open 스로틀 0으로 즉시 실행.
#   1초 롤백: HUB38_POLL_DEDUP_NETVALUE_V1=0 → 기존 throttle=0(매 3분) 동작과 100% 동일.
HUB38_POLL_DEDUP_ENV = "HUB38_POLL_DEDUP_NETVALUE_V1"
HUB38_POLL_DEDUP_THROTTLE_ENV = "HUB38_POLL_DEDUP_THROTTLE_SEC"
HUB38_POLL_DEDUP_DEFAULT_SEC = 300
HUB38_POLL_DEDUP_MAX_AGE_SEC = 900
HUB38_POLL_DEDUP_ITEMS = frozenset({"service_watchdog", "nginx-watchdog"})


def _hub_3m_poll_dedup_on() -> bool:
    return os.getenv(HUB38_POLL_DEDUP_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _hub_3m_poll_dedup_sec() -> int:
    try:
        val = int(float(os.getenv(HUB38_POLL_DEDUP_THROTTLE_ENV, str(HUB38_POLL_DEDUP_DEFAULT_SEC)) or HUB38_POLL_DEDUP_DEFAULT_SEC))
    except (TypeError, ValueError):
        val = HUB38_POLL_DEDUP_DEFAULT_SEC
    return max(0, min(val, 600))


def _hub_3m_funnel_probe_ok(
    tick_obs: dict | None = None,
    *,
    state_path: Path | None = None,
    now_ts: float | None = None,
) -> bool:
    """funnel-watchdog 단일 측정 결과로 로컬 대시보드(:8082/health) 정상 여부를 판정(fail-open=False)."""
    if tick_obs is not None:
        if int(tick_obs.get("rc", 1)) != 0:
            return False
        raw = str(tick_obs.get("out") or "")
        doc = None
        for ln in reversed(raw.splitlines()):
            s = ln.strip()
            if s.startswith("{") and s.endswith("}"):
                try:
                    doc = json.loads(s)
                    break
                except (ValueError, TypeError):
                    doc = None
        if not isinstance(doc, dict):
            return False
        if doc.get("action") != "ok" or doc.get("local_code") != 200:
            return False
        st = doc.get("state")
        if isinstance(st, dict) and int(st.get("consecutive_failures") or 0) > 0:
            return False
        return True
    p = state_path or (STAMP_DIR / "funnel_watchdog_state.json")
    now = time.time() if now_ts is None else float(now_ts)
    try:
        st_info = p.stat()
        if (now - st_info.st_mtime) > HUB38_POLL_DEDUP_MAX_AGE_SEC or (now - st_info.st_mtime) < -60:
            return False
        doc = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            return False
        return doc.get("last_status") == "ok" and int(doc.get("consecutive_failures") or 0) == 0
    except (OSError, ValueError, TypeError, KeyError):
        return False


def _hub_3m_nginx_unchanged_ok(
    *,
    state_path: Path | None = None,
    now_ts: float | None = None,
) -> bool:
    """nginx_watchdog.json 최신 상태가 정상(active+8443+ok)이고 신선하면 True(아니면 fail-open=False)."""
    p = state_path or (STAMP_DIR / "nginx_watchdog.json")
    now = time.time() if now_ts is None else float(now_ts)
    try:
        st_info = p.stat()
        if (now - st_info.st_mtime) > HUB38_POLL_DEDUP_MAX_AGE_SEC or (now - st_info.st_mtime) < -60:
            return False
        doc = json.loads(p.read_text(encoding="utf-8"))
        last = doc.get("last") if isinstance(doc, dict) else None
        probe = last.get("probe") if isinstance(last, dict) else None
        if not isinstance(last, dict) or not isinstance(probe, dict):
            return False
        return (
            last.get("action") == "ok"
            and probe.get("active") is True
            and probe.get("listening_8443") is True
        )
    except (OSError, ValueError, TypeError, KeyError):
        return False


def _hub_3m_effective_throttle(
    name: str,
    group: str,
    throttle: int,
    *,
    funnel_obs: dict | None = None,
    funnel_state_path: Path | None = None,
    nginx_state_path: Path | None = None,
    now_ts: float | None = None,
) -> int:
    """3m 무변화 워치독(service_watchdog·nginx-watchdog) 스로틀 조정. 이상 시 즉시 0 복귀."""
    base = int(throttle)
    if group != "3m" or not _hub_3m_poll_dedup_on() or name not in HUB38_POLL_DEDUP_ITEMS:
        return base
    dedup_sec = _hub_3m_poll_dedup_sec()
    if dedup_sec <= base:
        return base
    if name == "service_watchdog":
        if _hub_3m_funnel_probe_ok(funnel_obs, state_path=funnel_state_path, now_ts=now_ts):
            return dedup_sec
        return base
    if name == "nginx-watchdog":
        if _hub_3m_nginx_unchanged_ok(state_path=nginx_state_path, now_ts=now_ts):
            return dedup_sec
        return base
    return base


def _hub_soft_rc_update(name: str, failed: bool, rc: int) -> int:
    """항목별 연속 실패 횟수를 갱신하고 새 값을 돌려준다(성공이면 0)."""
    p = STAMP_DIR / "hub_soft_rc" / f"{name}.json"
    rec = _read_json(p, {})
    if not isinstance(rec, dict):
        rec = {}
    prev = int(rec.get("consecutive_failures", 0) or 0)
    streak = (prev + 1) if failed else 0
    rec.update({"name": name, "consecutive_failures": streak, "last_rc": rc,
                "updated_at": datetime.now().isoformat(timespec="seconds")})
    _write_json(p, rec)
    return streak


def _hub_norm_rc(name: str, rc: int, cfg: dict) -> int:
    """항목 rc → 허브 규약 정규화(0 성공 · 2 소프트 경고 · 1 hard 실패).
    타임아웃(rc=124)이라도 HUB_SOFT_TIMEOUT_ITEMS 의 외부 I/O 항목은 소프트 경고(2)로 강등."""
    ok_rcs = set(cfg.get("ok_rcs", [0]))
    if rc in ok_rcs:
        if _hub_soft_rc_on() and name in HUB_SOFT_RC_ITEMS:
            _hub_soft_rc_update(name, False, rc)
        return 0
    if rc == 2:
        return 2
    if rc == 124 and _hub_soft_timeout_on() and name in HUB_SOFT_TIMEOUT_ITEMS:
        return 2
    # 2026-12-29 keyring_2: 감사형 항목(cfg soft_rcs)의 위반 rc 는 소프트 경고(2)로 — 허브 유닛이 매시간
    #   '실패'로 기록돼 sentinel·r65 가 우는 고리를 끊는다. 롤백: POLICY_HUB_SOFT_V1=0
    if os.environ.get("POLICY_HUB_SOFT_V1", "1").strip() != "0" and rc in set(cfg.get("soft_rcs") or []):
        return 2
    # 261230 슬롯1: 단발 일시 오류(124/22)만 소프트 경고(2) — 연속 2회 이상·진짜 비정상 종료는 hard 실패(1) 유지.
    if _hub_soft_rc_on() and name in HUB_SOFT_RC_ITEMS:
        streak = _hub_soft_rc_update(name, True, rc)
        if rc in HUB_SOFT_RC_CODES and streak < HUB_SOFT_RC_MAX_CONSECUTIVE:
            return 2
        return 1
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
    rc, combined = _run_capture(_hub_ingest_lowprio_cmd(cfg["cmd"]), budget, env)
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


# ══════════════════════ 261231 지우님 승인[#82314] FAIL_STREAK_ALERT_V1: 3연속 실패 1회 경보(1h 전용 · 0토큰) ══════════════════════
#   이번 1h 실행에서 '실제로 돌아 hard 실패(norm=1)' 한 항목만 연속 횟수를 +1. 성공·소프트 경고(norm=0/2)는 0으로 초기화.
#   스킵(throttle·차단기·heavy_gate 등)은 관측에서 빠져 연속 횟수를 건드리지 않는다.
#   연속 3회 이상이면 team_bus #총괄 로 1통 경보. 중복 억제: 실패 항목 집합이 같으면 하루 1회, 집합이 바뀌면 그날에도 1회.
#   상태: state/fail_streak_alert.json · 롤백(1초): FAIL_STREAK_ALERT_V1=0 → 아무것도 안 한다.
FAIL_STREAK_ALERT_ENV = "FAIL_STREAK_ALERT_V1"
FAIL_STREAK_ALERT_N = 3
FAIL_STREAK_ALERT_STATE_NAME = "fail_streak_alert.json"


def _fsa_on() -> bool:
    return os.getenv(FAIL_STREAK_ALERT_ENV, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _fsa_state_path() -> Path:
    return STAMP_DIR / FAIL_STREAK_ALERT_STATE_NAME


def _fsa_message(failing, items) -> str:
    parts = []
    for n in failing:
        r = items.get(n) or {}
        parts.append("%s(%d연속 rc=%s)" % (n, int(r.get("streak", 0) or 0), r.get("last_rc", "?")))
    return ("🚨 반복 실패 경보: " + "·".join(parts) + " — 1h 허브 3회 연속 실패")[:240]


def _fsa_send_bus(msg: str) -> bool:
    try:
        tb = SCRIPTS / "team_bus.py"
        if not tb.exists():
            return False
        r = subprocess.run(
            ["/usr/bin/python3", str(tb), "send", "#총괄", msg, "--from", "pickle", "--kind", "alert"],
            capture_output=True, text=True, timeout=30,
        )
        return r.returncode == 0
    except Exception:
        return False


def _fail_streak_alert_tick(group: str, obs, *, state_path=None, now=None, send_bus=None, enabled=None):
    """1h 항목 3연속 hard 실패 → #총괄 1통 경보(중복 억제). obs=[(name, rc, norm)]. 부작용: 상태 파일 1개·경보 1통."""
    if enabled is None:
        enabled = _fsa_on()
    if not enabled:
        return {"enabled": False}
    if group != "1h":
        return {"enabled": True, "skipped": "group:" + str(group)}
    now_dt = now or datetime.now()
    today = now_dt.date().isoformat()
    now_iso = now_dt.isoformat(timespec="seconds")
    sp = Path(state_path) if state_path else _fsa_state_path()
    state = _read_json(sp, {})
    if not isinstance(state, dict):
        state = {}
    items = state.get("items") if isinstance(state.get("items"), dict) else {}
    for name, rc, norm in obs or []:
        rec = items.get(name) if isinstance(items.get(name), dict) else {}
        if int(norm) == 1:
            prev = int(rec.get("streak", 0) or 0)
            if prev <= 0:
                rec["first_fail_at"] = now_iso
            rec.update({"streak": prev + 1, "last_rc": rc, "last_fail_at": now_iso})
        else:
            rec = {"streak": 0, "last_rc": rc, "last_ok_at": now_iso}
        items[name] = rec
    failing = sorted(n for n, r in items.items()
                     if isinstance(r, dict) and int(r.get("streak", 0) or 0) >= FAIL_STREAK_ALERT_N)
    fp = ",".join(failing)
    alerted = False
    sent_ok = None
    if failing:
        same_set = (fp == str(state.get("last_alert_fp") or ""))
        same_day = (today == str(state.get("last_alert_date") or ""))
        if not (same_set and same_day):
            msg = _fsa_message(failing, items)
            sent_ok = bool((send_bus or _fsa_send_bus)(msg))
            if sent_ok:
                alerted = True
                state["last_alert_fp"] = fp
                state["last_alert_date"] = today
                state["last_alert_at"] = now_iso
                state["alert_count"] = int(state.get("alert_count", 0) or 0) + 1
                for n in failing:
                    items[n]["alerted_at"] = now_iso
                print("FAIL_STREAK_ALERT: sent " + fp)
    else:
        state["last_alert_fp"] = ""
    state.update({"version": 1, "updated_at": now_iso, "group": "1h", "items": items})
    _write_json(sp, state)
    return {"enabled": True, "failing": failing, "alerted": alerted, "sent_ok": sent_ok,
            "fp": fp, "today": today, "state_path": str(sp)}


def _link_order(names):
    mode = os.getenv("CORE_LINK_STATS_HUB_V1", "observe_only")
    target = "task-failure-watch"
    if mode not in ("observe_only", "1") or target not in names:
        return names
    try:
        path = Path(os.getenv("STATS_CORE_SNAPSHOT") or STAMP_DIR / "stats_core_snapshot.json")
        doc = json.loads(path.read_text(encoding="utf-8"))
        ts = doc["generated_ts"]
        ttl = float(os.getenv("STATS_CORE_CACHE_TTL") or 600)
        if (doc["schema"] != "stats_core_snapshot_v1" or doc["ok"] is not True
                or type(ts) not in (float, int) or not 0 <= time.time() - ts < ttl < float("inf")):
            return names
        cat = doc["categories"]["failures"]
        notes = cat["notes"]
        fail, total = notes["receipts_fail"], notes["receipts_total"]
        if (cat["key"] != "failures" or type(fail) is not int or type(total) is not int
                or not 0 <= fail <= total):
            return names
        if mode == "observe_only":
            print(f"stats_hub observe_only ts={ts} failures={fail} promote={bool(fail)}")
        elif fail:
            return sorted(names, key=lambda n: n != target)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        pass
    return names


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
            if dry_run and os.getenv("HUB_DRY_RUN_NO_RECEIPT_V1", "1").strip() != "0":
                raise RuntimeError("dry_run_receipt_skip")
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
    _group_wall0 = time.time()
    try:
        _breath_budget = max(0.0, float(os.getenv("HUB_15M_BREATH_CAP_SEC", "12.0") or 12.0)) if group == "15m" else 0.0
    except (TypeError, ValueError):
        _breath_budget = 12.0 if group == "15m" else 0.0
    _fsa_obs = []  # 261231 FAIL_STREAK_ALERT_V1: 이번에 실제 실행한 (name, rc, norm)

    _tc_unify = os.getenv("TIMER_CRON_UNIFY_V1", "1").strip().lower() not in {"0", "false", "off", "no"}
    # 261228 HUB_DEDUP_1228: paperless-sync 는 hub37 daily_night(원래 하루 1회 타이머)가 정본.
    #   core038 1h 에도 겹쳐 등록돼 매시간 약 150초씩 2중 실행되던 것을 건너뛴다.
    #   롤백: CORE038_DEDUP_1228=0 → 예전처럼 1h 마다 실행.
    _dedup_drop = set() if os.getenv("CORE038_DEDUP_1228", "1").strip() == "0" else {"paperless-sync"}
    _funnel_tick_obs = None  # 270101-P1-POLL-SVC-NETVALUE: 3m 같은 틱 funnel-watchdog 단일 측정 공유
    for name in _link_order(GROUPS[group]):
        if name == "auto-discovery" and (
            os.getenv("ENV") == "0"
            or os.getenv("HUB038_DISCOVERY_V1", "1") == "0"
            or os.getenv("SELF_EVOLVE_ENABLE", "0") != "1"
        ):
            continue
        if group == "1h" and name in _dedup_drop:
            print(f"{name}: skipped (HUB_DEDUP_1228: hub37 daily_night 정본)")
            continue
        if name == "daily-scorecard" and os.getenv("HUB38_DAILY_SCORECARD_V1", "1").strip() == "0":
            print(f"{name}: skipped (HUB38_DAILY_SCORECARD_V1=0)")
            continue
        if name == "disk-retention-guard" and not _hub_disk_retention_on():
            print(f"{name}: skipped (DISK_RETENTION_HUB_V1=0)")
            continue
        if name == "zero-token-patrol" and not _hub_zero_token_patrol_on():
            print(f"{name}: skipped (ZERO_TOKEN_PATROL_HUB_V1=0)")
            continue
        if not _tc_unify and name in TIMER_CRON_UNIFY_ITEMS:
            print(f"{name}: skipped (TIMER_CRON_UNIFY_V1=0)")
            continue
        cfg = ITEMS[name]
        _item_last_ts = 0.0
        if group == "daily":
            if not _should_run_daily(name, cfg.get("min_hour", 0), cfg):
                print(f"{name}: skipped (already ran today or before min_hour)")
                continue
        else:
            throttle = _hub_15m_effective_throttle(name, group, cfg.get("throttle", 0))
            throttle = _hub_3m_effective_throttle(name, group, throttle, funnel_obs=_funnel_tick_obs)
            if throttle > 0:
                ts_file = STAMP_DIR / f"hub_core038_{name}.ts"
                try:
                    _item_last_ts = float(ts_file.read_text(encoding="utf-8"))
                except Exception:
                    _item_last_ts = 0.0
                if time.time() - _item_last_ts < throttle:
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
            print(f"[DRY-RUN] {name}: {' '.join(_hub_ingest_lowprio_cmd(cfg['cmd']))}")
            results.append({"name": name, "rc": 0, "tail": "dry-run"})
            continue

        # 270101-P0-CPU-DIET-TOP3: 15m 30분 주기 11개 항목 짝/홀 위상 분산(동시 폭주 완화).
        _st_defer, _st_why = _hub_15m_phase_defer(name, group, _group_wall0, _item_last_ts, now_ts)
        if _st_defer:
            print(f"{name}: stagger_phase_skip ({_st_why})")
            results.append({"name": name, "rc": 0, "tail": "stagger_phase_skip:" + _st_why})
            continue

        # 270101-P0-CPU-DIET-TOP3: CPU PSI 높으면 무거운 항목은 이번 틱 양보(다음 틱 실행).
        _psi_defer, _psi_why = _hub_psi_yield_check(name)
        if _psi_defer:
            print(f"{name}: psi_yield_skip ({_psi_why})")
            results.append({"name": name, "rc": 0, "tail": "psi_yield_skip:" + _psi_why})
            continue

        _opt_on = timer_hub_opt_enabled()
        _tho_item = None
        _tho_dec = None
        if _opt_on:
            try:
                _tho_prior = _tho_load_native_receipt(name)
                _tho_item = _tho_build_item_meta(name, cfg, _tho_prior, now=now_ts)
                _tho_dec = timer_hub_reuse_decision(_tho_item, _tho_prior, now=now_ts)
                if (_tho_dec.get("action") == "SKIP_UNCHANGED_CANDIDATE"
                        and _tho_outputs_valid(cfg)):
                    _tho_recheck = timer_hub_reuse_decision(_tho_item, _tho_prior, now=time.time())
                    if _tho_recheck.get("action") == "SKIP_UNCHANGED_CANDIDATE" and _tho_outputs_valid(cfg):
                        results.append({
                            "name": name,
                            "id": name,
                            "rc": 0,
                            "tail": "SKIP_UNCHANGED",
                            "ms": 0,
                            "action": "SKIP_UNCHANGED_CANDIDATE",
                            "reason": _tho_recheck.get("reason"),
                            "native_receipt_id": _tho_recheck.get("native_receipt_id"),
                            "native_at": _tho_recheck.get("native_at"),
                            "valid_before": _tho_recheck.get("valid_before"),
                            "refresh_native_at": False,
                            "reuse_rechecked": True,
                            "opt_reuse": _tho_recheck,
                        })
                        print(f"{name}: SKIP_UNCHANGED (native_receipt={_tho_recheck.get('native_receipt_id')})")
                        continue
            except Exception:
                _tho_dec = None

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
        if group == "3m" and name == "funnel-watchdog" and not dry_run:
            _funnel_tick_obs = {"rc": rc, "out": combined}

        ok_rcs = set(cfg.get("ok_rcs", [0]))
        norm = _hub_norm_rc(name, rc, cfg)
        _fsa_obs.append((name, rc, norm))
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
        if _opt_on:
            try:
                if cfg.get("kind") == "PURE" and cfg.get("policy_approved") is True and _tho_item is not None:
                    _native_rec = _tho_make_native_receipt(name, _tho_item, rc=rc, norm=norm, now=now_ts)
                    _tho_save_native_receipt(name, _native_rec)
                    item_result["native"] = True
                    item_result["outcome"] = _native_rec["outcome"]
                    item_result["receipt_id"] = _native_rec["receipt_id"]
                if _tho_dec is not None:
                    item_result["opt_reuse"] = _tho_dec
                else:
                    item_result["opt_reuse"] = timer_hub_reuse_decision(
                        _tho_item or {"id": name, **cfg}, {}, now=now_ts)
            except Exception:
                pass
        if rc == 124 and norm == 2:
            item_result["soft_timeout"] = True
        # 261230 슬롯1: 단발 일시 rc(124/22) 소프트 경고 기록 표시(연속 2회+·비정상 종료는 여기 안 옴 = hard).
        if (norm == 2 and rc in HUB_SOFT_RC_CODES and name in HUB_SOFT_RC_ITEMS and _hub_soft_rc_on()
                and not (rc == 124 and name in HUB_SOFT_TIMEOUT_ITEMS)):
            item_result["soft_rc"] = True
        results.append(item_result)
        print(f"{name}: rc={rc} {_ms}ms")
        if _hg_held:
            try:
                _hg.release(name)
            except Exception:
                pass
        if group == "15m" and not dry_run and _breath_budget > 0:
            _bsec = _hub_15m_breath_sec(_ms, _breath_budget)
            if _bsec > 0:
                time.sleep(_bsec)
                _breath_budget = max(0.0, _breath_budget - _bsec)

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
    # 270101-DRYRUN-RECEIPT: --dry-run 은 실제 실행이 아니므로 살아 있는 영수증(hub_core038_<group>.json)을
    #   덮어쓰지 않는다(수동 dry-run 한 번에 실제 그룹 영수증이 dry-run 결과로 바뀌던 버그).
    #   롤백(1초): HUB_DRY_RUN_NO_RECEIPT_V1=0 → 예전처럼 dry-run 도 영수증을 쓴다.
    if (not dry_run) or os.getenv("HUB_DRY_RUN_NO_RECEIPT_V1", "1").strip() == "0":
        (RECEIPT_DIR / f"hub_core038_{group}.json").write_text(
            json.dumps(receipt, ensure_ascii=False, indent=1), encoding="utf-8"
        )
    else:
        print(f"DRY_RUN: receipt not written ({group})")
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
    if not dry_run:  # 261231 FAIL_STREAK_ALERT_V1: 1h 3연속 실패 1회 경보(0토큰·예외 격리)
        try:
            _fail_streak_alert_tick(group, _fsa_obs)
        except Exception:
            pass
    _timer_hub_faulthandler_disarm(_fh_file)
    return _hub_unit_exit_code(worst)







# ───────── 261230 MK13 TIMER_HUB_OPT_V1(기본 OFF="0") 순수 점검 SKIP_UNCHANGED 계약 ─────────
# 출처 milkit: cp_codex_mk13_15.txt > timer_reuse_contract.py (sha256 a6e37104…, 14/14 PASS)
# · 켜기: TIMER_HUB_OPT_V1=1 · 기본 "0"=legacy(기존 runner 동작 그대로).
# · 계약: 입력이 고정된 PURE 작업만 이전 native 실행 영수증(rc=0, VERIFIED_OK)과
#   동일 id/policy/scope/source_sha/inputs_sha + 승인된 next_due/max_age 가 모두 같고
#   now < min(native_at+max_age, next_due) 이면 'SKIP_UNCHANGED_CANDIDATE' 후보만 돌려준다.
#   실제 실행 건너뛰기·exit rc 재작성·신선도 연장은 하지 않는다(동적/health/미승인/미검증 = RUN).
# · bucket_report: 의미 결과와 transport/native rc 를 분리 보고, exit_rc 는 기존 값 그대로.
# · notification_policy: 동일 noncritical active 실패 지문 반복만 알림 중복 억제(기록은 항상).
import hashlib as _tho_hashlib
import math as _tho_math
import re as _tho_re

THO_FLAG = "TIMER_HUB_OPT_V1"
THO_HEX = _tho_re.compile(r"[0-9a-f]{64}\Z")

# 261230-140: ITEMS 137종 성격 분류 (PURE 2종 외 135종은 폴링/시각/복구/백업/동기화/감사 → 항상 RUN)
NON_PURE_ITEM_KINDS = {
    # 3m / 15m / 1h polling & watchers & external I/O
    "ticket-wake": "POLLING", "newspipe-tick": "POLLING", "inbox-watcher": "POLLING",
    "modular-zero-auto": "REPAIR", "wait-cap-guard": "POLLING", "queue-bypass-guard": "POLLING",
    "funnel-watchdog": "POLLING", "bridge-watchdog": "POLLING", "service_watchdog": "POLLING",
    "unified-zero-heal": "REPAIR", "kuma-team-alert": "POLLING", "nginx-watchdog": "POLLING",
    "duckdns-update": "SYNC", "bridge-raw-news": "POLLING", "bridge-raw-messages": "POLLING",
    "queue-self-heal": "REPAIR", "zero-routines": "REPAIR", "state-heal": "REPAIR",
    "hermes-signal-generator": "CLOCK", "hermes-news-repair": "REPAIR",
    "support-closed-loop": "REPAIR", "support-lane": "REPAIR", "zero-token-hub-15m": "SYNC",
    "muse2-hot-index": "SYNC", "task-failure-watch": "POLLING", "hold-drain": "REPAIR",
    "folder-view-ready-watch": "POLLING", "core-mesh-check": "POLLING",
    "sync-ocr-cache": "SYNC", "queue-doc-journal": "SYNC", "model-health-watch": "POLLING",
    "idea-collect": "POLLING", "hermes-zero-token-runner": "REPAIR", "recipe-exec-wire": "REPAIR",
    "workpack-attach": "SYNC", "app-health-api": "POLLING", "skill-usage-recorder": "SYNC",
    "free-llm-usage-summary": "CLOCK", "home-pulse-snapshot": "CLOCK", "error-sentinel": "POLLING",
    "design-registry-sync": "SYNC", "gemini-box-sync": "SYNC", "export-core-map-data": "SYNC",
    "queue-priority-norm": "REPAIR", "build-hub-board": "SYNC", "duckdb-polars-hub": "SYNC",
    "redis-duckdb-sync": "SYNC", "external-ingest-15m": "POLLING", "apprise-alert-pipe": "POLLING",
    "gemini-reply-triage": "POLLING", "dep-unlock": "REPAIR", "signal-watch": "POLLING",
    "opportunity-radar": "POLLING", "hermes-compound-learning": "SYNC", "zero-token-hub-1h": "SYNC",
    "music-auto-meta-zero": "SYNC", "google-news-collector": "POLLING",
    "rss-knowledge-harvester": "POLLING", "gemini-design-to-tickets": "POLLING",
    "metrics-hourly": "CLOCK", "news-summary-daily-hourly": "CLOCK",
    "docker-bridge-sync": "POLLING", "docker-ops-bridge": "POLLING",
    "invest-signal-cross-inference": "CLOCK", "immunity-journal-digest": "POLLING",
    "daily-scorecard": "CLOCK", "hot-sync": "SYNC", "policy-gate": "AUDIT",
    # daily / weekly / monthly clock, backup, restore, audit, live-state jobs
    "study-auto-quiz": "CLOCK", "hermes-dr-backup": "BACKUP", "nas-indexer": "SYNC",
    "shift-morning-brief": "CLOCK", "inv-vr-band-alert": "POLLING", "nightly-6app-qa": "AUDIT",
    "inv-ipo-catalyst-calendar": "CLOCK", "autorun-zombie-cleanup": "REPAIR",
    "cron-and-config-linter": "AUDIT", "log-rotate-zero": "REPAIR",
    "research-usage-rollup": "CLOCK", "night-digest": "CLOCK", "gitbap-zero-fetch": "POLLING",
    "commute-audio-brief": "CLOCK", "queue-board-recheck": "REPAIR", "staging-pipeline": "SYNC",
    "backup-protection-map": "BACKUP", "invest-price-daily-refresh": "POLLING",
    "invest-yt100-guide": "CLOCK", "tool-depmap-refresh": "SYNC",
    "dashboard-static-refresh": "SYNC", "structure-canon-daily": "SYNC",
    "leveraged-etf-rsi-daily": "POLLING", "news-quality-check": "AUDIT",
    "github-daily-watch": "POLLING", "backup-health-check": "BACKUP",
    "backup-daily-report": "BACKUP", "automation-failure-digest": "CLOCK",
    "backup-visibility-qa": "BACKUP", "evidence-sample-audit": "AUDIT",
    "boot-ack-followup": "REPAIR", "daily-attendance-sessions": "CLOCK",
    "hq-checks": "AUDIT", "nightly-full-qa": "AUDIT", "queue-hygiene": "REPAIR",
    "paperless-sync": "SYNC", "support-daily": "CLOCK", "self-improve-daily": "REPAIR",
    "invest-shadow-log": "CLOCK", "shift-3day-snapshot": "CLOCK",
    "review-pack-pipeline": "CLOCK", "restic-auto-drill": "BACKUP",
    "syncthing-tls-scan": "POLLING", "immunity-ast-grep": "AUDIT",
    "net-zero-timer-gate": "POLLING", "capacity-guard": "POLLING",
    "nas-snapshot": "BACKUP", "github-backup-daily": "BACKUP", "nas-nightly-rsync": "BACKUP",
    "backup-orchestrator-am": "BACKUP", "backup-orchestrator-pm": "BACKUP",
    "ui-zero-daily-audit": "AUDIT", "run-all-gates-daily": "AUDIT",
    "yt-daily-0token": "POLLING", "morning-pipeline": "CLOCK", "invest-brief": "CLOCK",
    "morning-tts-brief": "CLOCK", "weekly-rpg-report": "CLOCK", "weekly-diet": "CLOCK",
    "offsite-backup": "BACKUP", "offsite-restore-test": "BACKUP",
    "backup-restore-test": "BACKUP", "hermes-weekly-backup": "BACKUP",
    "hermes-weekly-restore-drill": "BACKUP", "hermes-monthly-restore-drill": "BACKUP",
    "worker-trust-score": "CLOCK", "trivy-weekly-scan": "POLLING",
}


def _tho_receipt_path(name: str) -> Path:
    return RECEIPT_DIR / f"hub_core038_native_{name}.json"


def _tho_load_native_receipt(name: str) -> dict:
    p = _tho_receipt_path(name)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _tho_save_native_receipt(name: str, receipt: dict) -> None:
    p = _tho_receipt_path(name)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(receipt, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _tho_hash_paths(paths, *, extra_parts=()):
    """선언된 파일/디렉터리 목록과 부가 문자열의 결정적 SHA-256을 계산한다. 누락·깨진 심링크면 None."""
    if not paths and not extra_parts:
        return None
    h = _tho_hashlib.sha256()
    for part in extra_parts:
        h.update(b"E:")
        h.update(str(part).encode("utf-8"))
        h.update(b"\0")
    for raw in (paths or []):
        p = Path(raw)
        if not p.exists():
            return None
        if p.is_file():
            h.update(b"F:")
            h.update(str(p).encode("utf-8"))
            h.update(b"\0")
            h.update(p.read_bytes())
        elif p.is_dir():
            for root, dirs, files in os.walk(p, followlinks=True):
                dirs[:] = sorted(d for d in dirs if d != "__pycache__")
                for fn in sorted(files):
                    if fn.endswith(".pyc") or ".bak" in fn:
                        continue
                    fp = Path(root) / fn
                    if not fp.exists():
                        return None
                    rel = fp.relative_to(p)
                    h.update(b"D:")
                    h.update(str(rel).encode("utf-8"))
                    h.update(b"\0")
                    h.update(fp.read_bytes())
        else:
            return None
    return h.hexdigest()


def _tho_outputs_valid(cfg: dict) -> bool:
    outs = cfg.get("output_paths") or []
    for raw in outs:
        p = Path(raw)
        try:
            if not p.is_file() or p.stat().st_size <= 0:
                return False
        except OSError:
            return False
    return True


def _tho_build_item_meta(name: str, cfg: dict, prior_receipt: dict, *, now: float) -> dict:
    kind = cfg.get("kind") or NON_PURE_ITEM_KINDS.get(name, "DYNAMIC")
    approved = cfg.get("policy_approved") is True
    base = {
        "id": name,
        "kind": kind,
        "policy_approved": approved,
        "effect_free": cfg.get("effect_free") is True,
        "periodic_required": cfg.get("periodic_required"),
        "complete_inputs": cfg.get("complete_inputs") is True,
        "policy_revision": cfg.get("policy_revision"),
        "input_scope": cfg.get("input_scope"),
        "max_age_s": cfg.get("max_age_s"),
    }
    if kind != "PURE" or not approved:
        return base
    source_sha = _tho_hash_paths(
        cfg.get("source_paths") or [],
        extra_parts=[json.dumps(cfg.get("cmd") or [], ensure_ascii=False), str(cfg.get("policy_revision") or "")],
    )
    inputs_sha = _tho_hash_paths(cfg.get("input_paths") or [])
    max_age_s = cfg.get("max_age_s")
    prior_next_due = prior_receipt.get("next_due") if isinstance(prior_receipt, dict) else None
    next_due = prior_next_due if _tho_now(prior_next_due) else (now + max_age_s if _tho_now(max_age_s) else None)
    return {
        **base,
        "source_sha": source_sha,
        "inputs_sha": inputs_sha,
        "next_due": next_due,
    }


def _tho_make_native_receipt(name: str, item: dict, *, rc: int, norm: int, now: float) -> dict:
    max_age_s = item.get("max_age_s")
    next_due = now + max_age_s if _tho_now(max_age_s) else None
    verified_ok = (rc == 0 and norm == 0)
    return {
        "id": name,
        "policy_revision": item.get("policy_revision"),
        "input_scope": item.get("input_scope"),
        "source_sha": item.get("source_sha"),
        "inputs_sha": item.get("inputs_sha"),
        "native": True,
        "scope_verified": bool(_tho_sha(item.get("source_sha")) and _tho_sha(item.get("inputs_sha"))),
        "complete_inputs": bool(item.get("complete_inputs") is True and _tho_sha(item.get("inputs_sha"))),
        "rc": rc,
        "outcome": "VERIFIED_OK" if verified_ok else "FAIL",
        "receipt_id": f"native:{name}:{int(now * 1000)}",
        "native_at": now,
        "max_age_s": max_age_s,
        "next_due": next_due,
    }


def timer_hub_opt_enabled():
    """기본 OFF("0"). TIMER_HUB_OPT_V1=="1" 일 때만 ON — 1초 롤백: 미설정/=0."""
    return os.environ.get(THO_FLAG, "0") == "1"


def _tho_now(x):
    return type(x) in (int, float) and 0 <= x <= 10**13 and _tho_math.isfinite(x)


def _tho_text(x):
    return isinstance(x, str) and bool(x.strip()) and len(x) <= 256


def _tho_sha(x):
    return isinstance(x, str) and bool(THO_HEX.fullmatch(x))


def timer_hub_reuse_decision(item, receipt, *, now, enabled=None):
    """재사용 후보만 판정 — runner의 실제 권한을 우회하지 않는다.

    item: 승인된 작업 선언 + 새로 계산한 완전 입력 지문.
    receipt: 마지막 *native 실행* 결과(재사용 영수증 아님).
    모든 시각은 같은 권위 시계. 호출자가 동시 상태를 원자적으로 재확인해야 한다.
    """
    on = timer_hub_opt_enabled() if enabled is None else enabled is True
    if not on:
        return {"action": "LEGACY", "reason": "OFF"}
    if not _tho_now(now) or not isinstance(item, dict) or not isinstance(receipt, dict):
        return {"action": "RUN", "reason": "UNKNOWN_INPUT"}
    if item.get("policy_approved") is not True or item.get("kind") != "PURE":
        return {"action": "RUN", "reason": "DYNAMIC_OR_UNAPPROVED"}
    if (item.get("effect_free") is not True or item.get("periodic_required") is not False
            or item.get("complete_inputs") is not True):
        return {"action": "RUN", "reason": "SIDE_EFFECT_OR_UNDECLARED_INPUT"}
    for key in ("id", "policy_revision", "input_scope"):
        if not _tho_text(item.get(key)) or item[key] != receipt.get(key):
            return {"action": "RUN", "reason": "IDENTITY_MISMATCH"}
    for key in ("source_sha", "inputs_sha"):
        if not _tho_sha(item.get(key)) or item[key] != receipt.get(key):
            return {"action": "RUN", "reason": "FINGERPRINT_CHANGED_OR_UNKNOWN"}
    if (not _tho_text(receipt.get("receipt_id")) or receipt.get("native") is not True
            or receipt.get("scope_verified") is not True
            or receipt.get("complete_inputs") is not True
            or type(receipt.get("rc")) is not int or receipt["rc"] != 0
            or receipt.get("outcome") != "VERIFIED_OK"):
        return {"action": "RUN", "reason": "NO_NATIVE_SUCCESS"}
    native_at = receipt.get("native_at")
    max_age = item.get("max_age_s")
    next_due = item.get("next_due")
    # 소스 변경 없음이 만료시각을 늘지 못한다; max_age는 명시 승인된 값이어야 한다.
    if (not all(_tho_now(v) for v in (native_at, max_age, next_due))
            or receipt.get("max_age_s") != max_age or receipt.get("next_due") != next_due
            or max_age <= 0 or native_at > now or next_due <= native_at):
        return {"action": "RUN", "reason": "CLOCK_OR_POLICY_UNKNOWN"}
    expiry = min(native_at + max_age, next_due)
    if not _tho_math.isfinite(expiry) or not now < expiry:
        return {"action": "RUN", "reason": "DUE_OR_STALE"}
    return {"action": "SKIP_UNCHANGED_CANDIDATE", "reason": "NATIVE_EVIDENCE_REUSE",
            "native_receipt_id": receipt["receipt_id"], "native_at": native_at,
            "valid_before": expiry, "refresh_native_at": False}


def timer_hub_bucket_report(results, *, expected_ids, existing_exit_rc, transport_ok,
                            enabled=None):
    """의미 결과를 transport/native rc와 분리 보고; rc 재작성 없음.

    호출자가 실제 expected id와 건드리지 않은 기존 runner rc를 넘긴다.
    재사용 후보는 새로 실행한 결과와 구분된다.
    """
    on = timer_hub_opt_enabled() if enabled is None else enabled is True
    out = {"exit_rc": existing_exit_rc, "exit_rc_changed": False}
    if not on:
        return {**out, "status": "LEGACY"}
    valid_expected = (isinstance(expected_ids, (list, tuple))
                      and len(expected_ids) > 0
                      and all(_tho_text(s) for s in expected_ids)
                      and len(set(expected_ids)) == len(expected_ids))
    if (not valid_expected or not isinstance(results, (list, tuple))
            or type(existing_exit_rc) is not int):
        return {**out, "status": "UNKNOWN", "native_rcs": {}}
    rows = {}
    for r in results:
        if not isinstance(r, dict) or not _tho_text(r.get("id")) or r["id"] in rows:
            return {**out, "status": "UNKNOWN", "native_rcs": {}}
        rows[r["id"]] = r
    if set(rows) != set(expected_ids):
        return {**out, "status": "UNKNOWN", "native_rcs": {}}
    native_rcs = {}
    reused = []
    unknown = []
    failed = []
    for ident, row in rows.items():
        rc = row.get("rc")
        native_rcs[ident] = rc if type(rc) is int else None
        if type(rc) is int and rc != 0 or row.get("outcome") == "FAIL":
            failed.append(ident)
        elif (rc == 0 and type(rc) is int and row.get("native") is True
              and row.get("outcome") == "VERIFIED_OK" and _tho_text(row.get("receipt_id"))):
            pass
        elif (row.get("action") == "SKIP_UNCHANGED_CANDIDATE"
              and row.get("reuse_rechecked") is True
              and _tho_text(row.get("native_receipt_id"))
              and row.get("refresh_native_at") is False):
            reused.append(ident)
        else:
            unknown.append(ident)
    status = ("TRANSPORT_UNKNOWN" if transport_ok is not True else
              "PARTIAL_FAIL" if failed else
              "RUNNER_FAIL" if existing_exit_rc != 0 else
              "UNKNOWN" if unknown else
              "VERIFIED_WITH_REUSE" if reused else "VERIFIED_NATIVE")
    return {**out, "status": status, "native_rcs": native_rcs,
            "failed": failed, "unknown": unknown, "reused": reused}


def timer_hub_notification_policy(current, prior, *, now, repeat_interval_s):
    """동일 반복 경고 알림만 중복 억제 — 실패 기록은 절대 지우지 않는다."""
    out = {"record_failure": True, "notify": True}
    if not timer_hub_opt_enabled():
        return out
    if not isinstance(current, dict) or not isinstance(prior, dict):
        return out
    if (not all(_tho_now(v) for v in (now, repeat_interval_s, prior.get("alerted_at")))
            or repeat_interval_s <= 0 or prior["alerted_at"] > now):
        return out
    if (current.get("active") is True and prior.get("active") is True
            and current.get("critical") is False and prior.get("critical") is False
            and _tho_sha(current.get("failure_sha"))
            and current["failure_sha"] == prior.get("failure_sha")
            and now - prior["alerted_at"] < repeat_interval_s):
        return {"record_failure": True, "notify": False}
    return out


def selftest_timer_hub_opt():
    """MK13 계약 격리 자체시험(14족). OFF=LEGACY · ON 정상/반례 포함."""
    import unittest as _tho_ut
    from unittest.mock import patch as _tho_patch

    class _Tests(_tho_ut.TestCase):
        def setUp(self):
            self.item = dict(id="task", policy_revision="r1", input_scope="scope",
                             source_sha="a" * 64, inputs_sha="b" * 64, kind="PURE",
                             policy_approved=True, effect_free=True, periodic_required=False,
                             complete_inputs=True, max_age_s=60, next_due=160)
            self.receipt = dict(id="task", policy_revision="r1", input_scope="scope",
                                source_sha="a" * 64, inputs_sha="b" * 64, native=True,
                                scope_verified=True, complete_inputs=True, rc=0,
                                outcome="VERIFIED_OK", receipt_id="native", native_at=100,
                                max_age_s=60, next_due=160)

        def decide(self, **kw):
            return timer_hub_reuse_decision(self.item, self.receipt,
                                           now=kw.pop("now", 120),
                                           enabled=kw.pop("enabled", True), **kw)

        def test_off(self):
            self.assertEqual(self.decide(enabled=False)["action"], "LEGACY")

        def test_default_env_off(self):
            with _tho_patch.dict(os.environ, {}, clear=False):
                os.environ.pop(THO_FLAG, None)
                self.assertEqual(timer_hub_reuse_decision(self.item, self.receipt, now=120)["action"], "LEGACY")
            with _tho_patch.dict(os.environ, {THO_FLAG: "0"}):
                self.assertEqual(timer_hub_reuse_decision(self.item, self.receipt, now=120)["action"], "LEGACY")
            with _tho_patch.dict(os.environ, {THO_FLAG: "1"}):
                self.assertEqual(timer_hub_reuse_decision(self.item, self.receipt, now=120)["action"],
                                 "SKIP_UNCHANGED_CANDIDATE")

        def test_exact_reuse(self):
            out = self.decide()
            self.assertEqual(out["action"], "SKIP_UNCHANGED_CANDIDATE")
            self.assertFalse(out["refresh_native_at"])
            self.assertEqual(out["native_at"], 100)

        def test_dynamic(self):
            self.item["kind"] = "HEALTH"
            self.assertEqual(self.decide()["action"], "RUN")

        def test_input_changes(self):
            self.item["inputs_sha"] = "c" * 64
            self.assertEqual(self.decide()["action"], "RUN")

        def test_unapproved_or_incomplete(self):
            self.item["complete_inputs"] = False
            self.assertEqual(self.decide()["action"], "RUN")

        def test_receipt_reuse_not_native(self):
            self.receipt["native"] = False
            self.assertEqual(self.decide()["action"], "RUN")

        def test_native_failure(self):
            self.receipt["rc"] = 1
            self.assertEqual(self.decide()["action"], "RUN")

        def test_due(self):
            self.assertEqual(self.decide(now=160)["action"], "RUN")
            self.assertEqual(self.decide(now=99)["action"], "RUN")

        def test_partial_rc_unchanged(self):
            out = timer_hub_bucket_report(
                [dict(id="a", rc=0, outcome="VERIFIED_OK", native=True, receipt_id="a1"),
                 dict(id="b", rc=7, outcome="FAIL")],
                expected_ids=["a", "b"], existing_exit_rc=1, transport_ok=True, enabled=True)
            self.assertEqual((out["status"], out["exit_rc"], out["failed"]),
                             ("PARTIAL_FAIL", 1, ["b"]))

        def test_transport_and_missing_rows(self):
            self.assertEqual(timer_hub_bucket_report([], expected_ids=["a"], existing_exit_rc=0,
                                                     transport_ok=True, enabled=True)["status"], "UNKNOWN")
            self.assertEqual(timer_hub_bucket_report([dict(id="a", rc=1)], expected_ids=["a"],
                                                     existing_exit_rc=1, transport_ok=False,
                                                     enabled=True)["status"], "TRANSPORT_UNKNOWN")

        def test_reuse_only_rechecked(self):
            row = dict(id="a", action="SKIP_UNCHANGED_CANDIDATE", native_receipt_id="x",
                       refresh_native_at=False, reuse_rechecked=True)
            out = timer_hub_bucket_report([row], expected_ids=["a"], existing_exit_rc=0,
                                          transport_ok=True, enabled=True)
            self.assertEqual(out["status"], "VERIFIED_WITH_REUSE")
            row["reuse_rechecked"] = False
            self.assertEqual(timer_hub_bucket_report([row], expected_ids=["a"], existing_exit_rc=0,
                                                     transport_ok=True, enabled=True)["status"], "UNKNOWN")

        def test_policy_expiry_cannot_extend(self):
            self.item["next_due"] = 999
            self.assertEqual(self.decide()["action"], "RUN")

        def test_existing_runner_failure_not_success(self):
            out = timer_hub_bucket_report([dict(id="a", rc=0, native=True, outcome="VERIFIED_OK",
                                                receipt_id="a1")], expected_ids=["a"],
                                          existing_exit_rc=1, transport_ok=True, enabled=True)
            self.assertEqual((out["status"], out["exit_rc"]), ("RUNNER_FAIL", 1))

        def test_alert_only(self):
            a = dict(active=True, critical=False, failure_sha="c" * 64)
            b = dict(a, alerted_at=100)
            with _tho_patch.dict(os.environ, {THO_FLAG: "1"}):
                self.assertEqual(timer_hub_notification_policy(a, b, now=120, repeat_interval_s=60),
                                 {"record_failure": True, "notify": False})
                a["critical"] = True
                self.assertTrue(timer_hub_notification_policy(a, b, now=120, repeat_interval_s=60)["notify"])
            with _tho_patch.dict(os.environ, {THO_FLAG: "0"}):
                a["critical"] = False
                self.assertEqual(timer_hub_notification_policy(a, b, now=120, repeat_interval_s=60),
                                 {"record_failure": True, "notify": True})

        def test_items_pure_and_non_pure_classification(self):
            for pure_name in ("design-registry-verify", "evid-gate-selftest"):
                cfg = ITEMS[pure_name]
                self.assertEqual(cfg.get("kind"), "PURE")
                self.assertTrue(cfg.get("policy_approved"))
                self.assertTrue(cfg.get("effect_free"))
                self.assertIs(cfg.get("periodic_required"), False)
                self.assertTrue(cfg.get("complete_inputs"))
            for dyn_name in ("ticket-wake", "state-heal", "nas-snapshot", "daily-scorecard"):
                item = _tho_build_item_meta(dyn_name, ITEMS[dyn_name], {}, now=120)
                dec = timer_hub_reuse_decision(item, {}, now=120, enabled=True)
                self.assertEqual(dec["action"], "RUN")
                self.assertEqual(dec["reason"], "DYNAMIC_OR_UNAPPROVED")

        def test_same_code_different_data_runs(self):
            import tempfile as _tho_tf
            with _tho_tf.TemporaryDirectory() as td:
                td_p = Path(td)
                src = td_p / "checker.py"
                dat = td_p / "data.json"
                src.write_text("print('ok')\n", encoding="utf-8")
                dat.write_text('{"v": 1}\n', encoding="utf-8")
                cfg = {
                    "cmd": ["/usr/bin/python3", str(src)],
                    "kind": "PURE", "policy_approved": True, "effect_free": True,
                    "periodic_required": False, "complete_inputs": True,
                    "policy_revision": "r1", "input_scope": "tmp_data",
                    "max_age_s": 60, "source_paths": [str(src)], "input_paths": [str(dat)],
                }
                item1 = _tho_build_item_meta("tmp-pure", cfg, {}, now=100)
                rec = _tho_make_native_receipt("tmp-pure", item1, rc=0, norm=0, now=100)
                item2 = _tho_build_item_meta("tmp-pure", cfg, rec, now=120)
                self.assertEqual(
                    timer_hub_reuse_decision(item2, rec, now=120, enabled=True)["action"],
                    "SKIP_UNCHANGED_CANDIDATE",
                )
                # 같은 코드(src 그대로), 데이터(dat)만 변경 → 반드시 RUN
                dat.write_text('{"v": 2}\n', encoding="utf-8")
                item3 = _tho_build_item_meta("tmp-pure", cfg, rec, now=130)
                dec3 = timer_hub_reuse_decision(item3, rec, now=130, enabled=True)
                self.assertEqual(dec3["action"], "RUN")
                self.assertEqual(dec3["reason"], "FINGERPRINT_CHANGED_OR_UNKNOWN")

        def test_failed_native_receipt_never_skips(self):
            import tempfile as _tho_tf
            with _tho_tf.TemporaryDirectory() as td:
                td_p = Path(td)
                src = td_p / "checker.py"
                dat = td_p / "data.json"
                src.write_text("print('fail')\n", encoding="utf-8")
                dat.write_text('{"v": 1}\n', encoding="utf-8")
                cfg = {
                    "cmd": ["/usr/bin/python3", str(src)],
                    "kind": "PURE", "policy_approved": True, "effect_free": True,
                    "periodic_required": False, "complete_inputs": True,
                    "policy_revision": "r1", "input_scope": "tmp_data",
                    "max_age_s": 60, "source_paths": [str(src)], "input_paths": [str(dat)],
                }
                item1 = _tho_build_item_meta("tmp-fail", cfg, {}, now=100)
                rec = _tho_make_native_receipt("tmp-fail", item1, rc=1, norm=1, now=100)
                self.assertEqual(rec["outcome"], "FAIL")
                item2 = _tho_build_item_meta("tmp-fail", cfg, rec, now=120)
                self.assertEqual(
                    timer_hub_reuse_decision(item2, rec, now=120, enabled=True)["action"],
                    "RUN",
                )

    import unittest as _u
    suite = _u.defaultTestLoader.loadTestsFromTestCase(_Tests)
    import io as _io
    res = _u.TextTestRunner(stream=_io.StringIO(), verbosity=0).run(suite)
    ok = res.wasSuccessful() and res.testsRun == 18
    print("TIMER_HUB_OPT_SELFTEST:", "PASS" if ok else "FAIL",
          "ran=%d failures=%d errors=%d" % (res.testsRun, len(res.failures), len(res.errors)))
    return 0 if ok else 1


def selftest_hub_soft_rc() -> int:
    """261230 슬롯1: 단발 일시 오류 완화(124/22 · 연속2회 hard · 비정상 종료 hard · 롤백) + disk-retention-guard 편입 계약."""
    import tempfile
    global STAMP_DIR
    checks = []

    def _ck(label, cond, detail=""):
        checks.append((label, bool(cond), detail))

    # 1) ITEMS/GROUPS 배치 계약 — 1h 버킷, timeout 180, dry-run 전용(--apply 금지)
    cfg = ITEMS.get("disk-retention-guard") or {}
    cmd = [str(x) for x in cfg.get("cmd", [])]
    _ck("ITEMS[disk-retention-guard] 존재", bool(cfg))
    _ck("GROUPS['1h'] 에 등록", "disk-retention-guard" in GROUPS.get("1h", []))
    _ck("timeout == 180", cfg.get("timeout") == 180, cfg.get("timeout"))
    _ck("cmd 에 disk_retention_guard.py", any(c.endswith("disk_retention_guard.py") for c in cmd), cmd)
    _ck("dry-run 전용(--apply/--confirm-staging 없음)",
        not any(("--apply" in c or "--confirm-staging" in c) for c in cmd), cmd)

    # 1-b) 261231-310 zero-token-patrol 배치 계약 — daily(새벽 1회), --write, timeout 120, 롤백 스위치
    zcfg = ITEMS.get("zero-token-patrol") or {}
    zcmd = [str(x) for x in zcfg.get("cmd", [])]
    _ck("ITEMS[zero-token-patrol] 존재", bool(zcfg))
    _ck("GROUPS['daily'] 에 등록", "zero-token-patrol" in GROUPS.get("daily", []))
    _ck("min_hour == 1", zcfg.get("min_hour") == 1, zcfg.get("min_hour"))
    _ck("timeout == 120", zcfg.get("timeout") == 120, zcfg.get("timeout"))
    _ck("cmd 에 zero_token_patrol.py --write",
        any(c.endswith("zero_token_patrol.py") for c in zcmd) and "--write" in zcmd, zcmd)

    # 2) _hub_norm_rc 상태 전이(임시 STAMP_DIR — 실 state 무변경)
    orig_stamp = STAMP_DIR
    orig_env = {k: os.environ.get(k) for k in ("HUB_SOFT_RC_V1", "DISK_RETENTION_HUB_V1", "ZERO_TOKEN_PATROL_HUB_V1")}
    with tempfile.TemporaryDirectory() as td:
        STAMP_DIR = Path(td) / "state"
        try:
            os.environ.pop("HUB_SOFT_RC_V1", None)
            tw = ITEMS["ticket-wake"]
            dd = ITEMS["duckdns-update"]
            gr = ITEMS["gemini-reply-triage"]
            # 첫 단발 타임아웃 = 소프트 경고(2)
            _ck("ticket-wake rc=124 첫 1회 → 2", _hub_norm_rc("ticket-wake", 124, tw) == 2)
            # 같은 항목 연속 2회 = hard 실패(1)
            _ck("ticket-wake rc=124 연속 2회 → 1", _hub_norm_rc("ticket-wake", 124, tw) == 1)
            _ck("ticket-wake rc=124 연속 3회도 1", _hub_norm_rc("ticket-wake", 124, tw) == 1)
            # 성공하면 연속 카운터 초기화 → 다시 단발은 소프트(2)
            _ck("ticket-wake rc=0 성공 → 0", _hub_norm_rc("ticket-wake", 0, tw) == 0)
            _ck("성공 뒤 rc=124 다시 단발 → 2", _hub_norm_rc("ticket-wake", 124, tw) == 2)
            # duckdns HTTP 오류 rc=22: 단발 2 → 연속 1
            _ck("duckdns rc=22 첫 회 → 2", _hub_norm_rc("duckdns-update", 22, dd) == 2)
            _ck("duckdns rc=22 연속 2회 → 1", _hub_norm_rc("duckdns-update", 22, dd) == 1)
            _ck("duckdns rc=0 성공 → 0", _hub_norm_rc("duckdns-update", 0, dd) == 0)
            # gemini-reply-triage: rc=1 은 ok_rcs [0,1] 그대로 0, rc=124 단발 2 → 연속 1
            _ck("gemini-reply-triage rc=1(ok_rcs) → 0", _hub_norm_rc("gemini-reply-triage", 1, gr) == 0)
            _ck("gemini-reply-triage rc=124 첫 회 → 2", _hub_norm_rc("gemini-reply-triage", 124, gr) == 2)
            _ck("gemini-reply-triage rc=124 연속 2회 → 1", _hub_norm_rc("gemini-reply-triage", 124, gr) == 1)
            _ck("gemini-reply-triage rc=0 성공 → 0", _hub_norm_rc("gemini-reply-triage", 0, gr) == 0)
            # 진짜 비정상 종료(rc=1/127/137)는 단발이라도 hard 실패(1)
            _ck("ticket-wake rc=1 비정상 → 1", _hub_norm_rc("ticket-wake", 1, tw) == 1)
            _ck("duckdns rc=127 비정상 → 1", _hub_norm_rc("duckdns-update", 127, dd) == 1)
            _ck("gemini-reply-triage rc=137 비정상 → 1", _hub_norm_rc("gemini-reply-triage", 137, gr) == 1)
            # 비정상 종료 뒤 단발 일시 오류는 '연속 2회째 실패' → hard 실패(1)
            _hub_norm_rc("ticket-wake", 0, tw)  # 초기화
            _hub_norm_rc("ticket-wake", 1, tw)  # 비정상 실패(연속1)
            _ck("비정상 실패 뒤 rc=124 → 연속2회로 hard 1", _hub_norm_rc("ticket-wake", 124, tw) == 1)
            # 대상 외 항목은 종전 그대로 hard 실패(1)
            _ck("대상 외 항목 rc=124 → 1", _hub_norm_rc("zero-token-hub-1h", 124, ITEMS["zero-token-hub-1h"]) == 1)
            # 롤백 HUB_SOFT_RC_V1=0 → 단발도 hard 1
            os.environ["HUB_SOFT_RC_V1"] = "0"
            _ck("롤백 HUB_SOFT_RC_V1=0: rc=124 → 1", _hub_norm_rc("ticket-wake", 124, tw) == 1)
            os.environ.pop("HUB_SOFT_RC_V1", None)
            # disk-retention-guard 롤백 스위치
            _ck("disk-retention-guard 기본 ON", _hub_disk_retention_on() is True)
            os.environ["DISK_RETENTION_HUB_V1"] = "0"
            _ck("롤백 DISK_RETENTION_HUB_V1=0 → OFF", _hub_disk_retention_on() is False)
            os.environ.pop("DISK_RETENTION_HUB_V1", None)
            # zero-token-patrol 롤백 스위치
            _ck("zero-token-patrol 기본 ON", _hub_zero_token_patrol_on() is True)
            os.environ["ZERO_TOKEN_PATROL_HUB_V1"] = "0"
            _ck("롤백 ZERO_TOKEN_PATROL_HUB_V1=0 → OFF", _hub_zero_token_patrol_on() is False)
            os.environ.pop("ZERO_TOKEN_PATROL_HUB_V1", None)
        finally:
            STAMP_DIR = orig_stamp
            for k, v in orig_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
    passed = sum(1 for _, ok, _ in checks if ok)
    for label, ok, detail in checks:
        if not ok:
            print("FAIL:", label, detail)
    ok_all = passed == len(checks)
    print("TIMER_HUB_SOFT_RC_SELFTEST:", "PASS" if ok_all else "FAIL",
          "%d/%d" % (passed, len(checks)))
    return 0 if ok_all else 1


def selftest_fail_streak_alert() -> int:
    """261231 FAIL_STREAK_ALERT_V1 자체시험 — 합성 3연속 실패·중복 억제·성공/소프트 리셋·롤백(임시 상태, 실제 버스 무발송)."""
    import tempfile
    from datetime import datetime as _dt, timedelta as _td
    checks = []

    def _ck(label, cond, detail=""):
        checks.append((label, bool(cond), detail))

    sent = []

    def _stub_ok(msg):
        sent.append(msg)
        return True

    def _stub_fail(msg):
        sent.append(msg)
        return False

    t0 = _dt(2026, 12, 31, 7, 0, 0)
    orig_env = os.environ.get("FAIL_STREAK_ALERT_V1")
    try:
        with tempfile.TemporaryDirectory() as td:
            sp = Path(td) / "fail_streak_alert.json"
            # 0) 롤백 스위치 OFF → 아무것도 안 함, 상태 파일도 안 씀
            os.environ["FAIL_STREAK_ALERT_V1"] = "0"
            r0 = _fail_streak_alert_tick("1h", [("sx", 1, 1)], state_path=sp, now=t0, send_bus=_stub_ok)
            _ck("롤백 FAIL_STREAK_ALERT_V1=0 → enabled False", r0.get("enabled") is False, r0)
            _ck("롤백 시 상태 파일 미생성", not sp.exists(), sp)
            os.environ.pop("FAIL_STREAK_ALERT_V1", None)
            _ck("기본 ON (_fsa_on True)", _fsa_on() is True)
            # 1) 1h 외 그룹은 건드리지 않음
            r1 = _fail_streak_alert_tick("3m", [("sx", 1, 1)], state_path=sp, now=t0, send_bus=_stub_ok)
            _ck("3m 그룹 → skipped(group)", r1.get("skipped") == "group:3m" and not sp.exists(), r1)
            # 2) 합성 3연속 hard 실패: 1·2회차 무경보, 3회차 경보 1통
            ra = _fail_streak_alert_tick("1h", [("sx", 1, 1)], state_path=sp, now=t0, send_bus=_stub_ok)
            rb = _fail_streak_alert_tick("1h", [("sx", 1, 1)], state_path=sp, now=t0 + _td(hours=1), send_bus=_stub_ok)
            _ck("1회차 streak=1 무경보", (not ra["alerted"]) and len(sent) == 0, ra)
            _ck("2회차 streak=2 무경보", (not rb["alerted"]) and len(sent) == 0, rb)
            rc3 = _fail_streak_alert_tick("1h", [("sx", 1, 1)], state_path=sp, now=t0 + _td(hours=2), send_bus=_stub_ok)
            _ck("3회차 streak=3 경보 1통", rc3["alerted"] and len(sent) == 1 and rc3["failing"] == ["sx"], rc3)
            _ck("경보문구 🚨 반복 실패 경보 + 항목명 + 3연속", ("🚨 반복 실패 경보" in sent[0]) and ("sx" in sent[0]) and ("3연속" in sent[0]) and len(sent[0]) <= 240, sent[0])
            st = json.loads(sp.read_text(encoding="utf-8"))
            _ck("상태 파일 streak=3·alert_count=1", st["items"]["sx"]["streak"] == 3 and st.get("alert_count") == 1, st.get("alert_count"))
            # 3) 같은 날 같은 집합 4회차 → 중복 억제(무경보)
            rd4 = _fail_streak_alert_tick("1h", [("sx", 1, 1)], state_path=sp, now=t0 + _td(hours=3), send_bus=_stub_ok)
            _ck("같은 날 4회차 중복 억제(무경보)", (not rd4["alerted"]) and len(sent) == 1, rd4)
            # 4) 같은 날 새 항목이 3연속에 도달 → 집합 변경 → 1통 더
            for i in range(3):
                re_ = _fail_streak_alert_tick("1h", [("sy", 1, 1)], state_path=sp,
                                              now=t0 + _td(hours=4 + i), send_bus=_stub_ok)
            _ck("집합 변경(새 항목 sy) → 그날에도 1통 더", re_["alerted"] and len(sent) == 2 and re_["failing"] == ["sx", "sy"], re_)
            # 5) 다음 날 같은 집합 → 하루 1회 리마인드 재발송
            rn = _fail_streak_alert_tick("1h", [("sx", 1, 1), ("sy", 1, 1)], state_path=sp,
                                         now=t0 + _td(days=1), send_bus=_stub_ok)
            _ck("다음 날 같은 집합 → 1통 재발송", rn["alerted"] and len(sent) == 3, rn)
            # 6) 성공(norm=0) → streak 0 리셋, 소프트 경고(norm=2)도 연속 끊음
            ro = _fail_streak_alert_tick("1h", [("sx", 0, 0), ("sy", 2, 2)], state_path=sp,
                                         now=t0 + _td(days=1, hours=1), send_bus=_stub_ok)
            st2 = json.loads(sp.read_text(encoding="utf-8"))
            _ck("성공·소프트(norm 0/2) → streak 0", st2["items"]["sx"]["streak"] == 0 and st2["items"]["sy"]["streak"] == 0 and not ro["alerted"], ro)
            # 7) 소프트 경고는 연속 횟수를 늘리지 않음: hard·hard·soft·hard·hard → 경보 없음
            sent_n = len(sent)
            seq = [1, 1, 2, 1, 1]
            last = None
            for i, nm in enumerate(seq):
                last = _fail_streak_alert_tick("1h", [("sz", 1 if nm == 1 else 2, nm)], state_path=sp,
                                               now=t0 + _td(days=2, hours=i), send_bus=_stub_ok)
            _ck("hard·hard·soft·hard·hard → 경보 0(소프트 정상 제외)", len(sent) == sent_n and not last["alerted"], last)
            # 8) 전송 실패 → alerted False·last_alert_date 미갱신 → 다음에 재시도 성공
            sp3 = Path(td) / "fsa_send_fail.json"
            for i in range(3):
                rf = _fail_streak_alert_tick("1h", [("sw", 1, 1)], state_path=sp3, now=t0 + _td(hours=i), send_bus=_stub_fail)
            stf = json.loads(sp3.read_text(encoding="utf-8"))
            _ck("전송 실패 시 alerted False·날짜 미기록", (not rf["alerted"]) and stf.get("last_alert_date") is None, stf)
            rretry = _fail_streak_alert_tick("1h", [("sw", 1, 1)], state_path=sp3, now=t0 + _td(hours=4), send_bus=_stub_ok)
            _ck("전송 실패 다음 회차 재시도 성공", rretry["alerted"] is True, rretry)
            # 9) 상수·문구 폭 계약
            _ck("임계 3 고정", FAIL_STREAK_ALERT_N == 3, FAIL_STREAK_ALERT_N)
            _ck("롤백 환경변수 이름", FAIL_STREAK_ALERT_ENV == "FAIL_STREAK_ALERT_V1", FAIL_STREAK_ALERT_ENV)
    finally:
        if orig_env is None:
            os.environ.pop("FAIL_STREAK_ALERT_V1", None)
        else:
            os.environ["FAIL_STREAK_ALERT_V1"] = orig_env
    passed = sum(1 for _, ok, _ in checks if ok)
    for label, ok, detail in checks:
        if not ok:
            print("FAIL:", label, detail)
    ok_all = passed == len(checks)
    print("TIMER_HUB_FAIL_STREAK_ALERT_SELFTEST:", "PASS" if ok_all else "FAIL", "%d/%d" % (passed, len(checks)))
    return 0 if ok_all else 1


def selftest_poll_dedup_netvalue() -> int:
    """270101-P1-POLL-SVC-NETVALUE: 3m 단일 측정 공유·무변화 폴링 완화·즉시 기상·1초 롤백 합성 검증."""
    import tempfile
    checks = []
    def _ck(label, cond, detail=""):
        checks.append((label, bool(cond), detail))

    orig_flag = os.environ.get(HUB38_POLL_DEDUP_ENV)
    orig_sec = os.environ.get(HUB38_POLL_DEDUP_THROTTLE_ENV)
    try:
        os.environ[HUB38_POLL_DEDUP_ENV] = "1"
        os.environ.pop(HUB38_POLL_DEDUP_THROTTLE_ENV, None)
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            now = time.time()
            # 1) funnel-watchdog 정상 실측 공유 → service_watchdog 300s(~6m, 50% 절감)
            ok_obs = {"rc": 0, "out": json.dumps({
                "action": "ok", "local_code": 200, "ext_code": 200,
                "state": {"consecutive_failures": 0, "last_status": "ok"},
            })}
            t1 = _hub_3m_effective_throttle("service_watchdog", "3m", 0, funnel_obs=ok_obs, now_ts=now)
            _ck("합성1: funnel 정상공유 → service_watchdog 300s", t1 == 300, t1)

            # 2) funnel-watchdog 이상(local_code=500 / rc=1 / failures=1) → 즉시 기상(0s)
            bad_code = {"rc": 0, "out": json.dumps({"action": "fail", "local_code": 500, "state": {"consecutive_failures": 1}})}
            bad_rc = {"rc": 1, "out": ""}
            t2a = _hub_3m_effective_throttle("service_watchdog", "3m", 0, funnel_obs=bad_code, now_ts=now)
            t2b = _hub_3m_effective_throttle("service_watchdog", "3m", 0, funnel_obs=bad_rc, now_ts=now)
            _ck("합성2: funnel 이상감지 → service_watchdog 즉시 기상(0s)", t2a == 0 and t2b == 0, (t2a, t2b))

            # 3) nginx-watchdog 무변화 정상 vs 비정상·노후(fail-open)
            ng_ok = td_p / "nginx_ok.json"
            ng_ok.write_text(json.dumps({
                "restarts": [],
                "last": {"action": "ok", "probe": {"active": True, "listening_8443": True}},
            }), encoding="utf-8")
            t3_ok = _hub_3m_effective_throttle("nginx-watchdog", "3m", 0, nginx_state_path=ng_ok, now_ts=now)

            ng_bad = td_p / "nginx_bad.json"
            ng_bad.write_text(json.dumps({
                "restarts": [now - 60],
                "last": {"action": "restart", "probe": {"active": False, "listening_8443": False}},
            }), encoding="utf-8")
            t3_bad = _hub_3m_effective_throttle("nginx-watchdog", "3m", 0, nginx_state_path=ng_bad, now_ts=now)

            ng_stale = td_p / "nginx_stale.json"
            ng_stale.write_text(ng_ok.read_text(encoding="utf-8"), encoding="utf-8")
            os.utime(ng_stale, (now - 1200, now - 1200))
            t3_stale = _hub_3m_effective_throttle("nginx-watchdog", "3m", 0, nginx_state_path=ng_stale, now_ts=now)
            _ck("합성3: nginx 정상=300s · 비정상/노후=0s", t3_ok == 300 and t3_bad == 0 and t3_stale == 0, (t3_ok, t3_bad, t3_stale))

            # 4) 1초 롤백(HUB38_POLL_DEDUP_NETVALUE_V1=0) → 기존 0s 복원
            os.environ[HUB38_POLL_DEDUP_ENV] = "0"
            t4_svc = _hub_3m_effective_throttle("service_watchdog", "3m", 0, funnel_obs=ok_obs, now_ts=now)
            t4_ng = _hub_3m_effective_throttle("nginx-watchdog", "3m", 0, nginx_state_path=ng_ok, now_ts=now)
            _ck("롤백: HUB38_POLL_DEDUP_NETVALUE_V1=0 → 0s 원복", t4_svc == 0 and t4_ng == 0, (t4_svc, t4_ng))

            # 5) 비대상 항목·타 버킷 보존
            os.environ[HUB38_POLL_DEDUP_ENV] = "1"
            t5_br = _hub_3m_effective_throttle("bridge-watchdog", "3m", 0, funnel_obs=ok_obs, now_ts=now)
            t5_15 = _hub_3m_effective_throttle("service_watchdog", "15m", 0, funnel_obs=ok_obs, now_ts=now)
            _ck("비대상 보존: bridge-watchdog·타 버킷 0s 유지", t5_br == 0 and t5_15 == 0, (t5_br, t5_15))
    finally:
        if orig_flag is None:
            os.environ.pop(HUB38_POLL_DEDUP_ENV, None)
        else:
            os.environ[HUB38_POLL_DEDUP_ENV] = orig_flag
        if orig_sec is None:
            os.environ.pop(HUB38_POLL_DEDUP_THROTTLE_ENV, None)
        else:
            os.environ[HUB38_POLL_DEDUP_THROTTLE_ENV] = orig_sec

    passed = sum(1 for _, ok, _ in checks if ok)
    for label, ok, detail in checks:
        if not ok:
            print("FAIL:", label, detail)
    ok_all = passed == len(checks)
    print("TIMER_HUB_POLL_DEDUP_SELFTEST:", "PASS" if ok_all else "FAIL", "%d/%d" % (passed, len(checks)))
    return 0 if ok_all else 1


if __name__ == "__main__":
    if "--list" in sys.argv:
        print(json.dumps(GROUPS, ensure_ascii=False))
        raise SystemExit(0)
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    if "--selftest-polldedup" in sys.argv:
        raise SystemExit(selftest_poll_dedup_netvalue())
    if "--selftest-timerhubopt" in sys.argv:
        raise SystemExit(selftest_timer_hub_opt())
    if "--selftest-softrc" in sys.argv:
        raise SystemExit(selftest_hub_soft_rc())
    if "--selftest-failstreak" in sys.argv:
        raise SystemExit(selftest_fail_streak_alert())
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

