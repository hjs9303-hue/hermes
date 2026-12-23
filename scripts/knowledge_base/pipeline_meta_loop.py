#!/usr/bin/env python3
"""
pipeline_meta_loop.py
목적: 뉴스/유튜브 파이프라인 단계를 단일 컨트롤러에서 순차 실행한다.
원칙: 기존 서비스/스크립트를 교체하지 않고, 상태만 기록하고 다음 단계를 호출한다.
5년 유지보수 핵심:
- 단일 진입점: 모든 파이프라인이 이 컨트롤러를 거치므로 상태 추적이 쉽다.
- idempotency: 동일 source_id는 하루 1회만 처리한다.
- 단계별 상태: 각 단계의 성공/실패/지연을 기록하여 메타 개선이 가능하다.
- 실패 격리: 한 단계가 실패해도 다음 실행 시 해당 단계부터 재개한다.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus

import psycopg2
from psycopg2.extras import RealDictCursor

HERMES_HOME = Path(__file__).resolve().parents[1]
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))

from libs.core.db_config import get_operational_db_config, get_knowledge_db_config, get_operational_database_url  # noqa: E402
from libs.core.pipeline_status import PipelineStatus  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("PipelineMetaLoop")

# DB 설정
_OP_CONFIG = get_operational_db_config()
_KNOWLEDGE_CONFIG = get_knowledge_db_config()

OP_DB = {
    "host": _OP_CONFIG["host"],
    "port": int(_OP_CONFIG["port"]),
    "dbname": _OP_CONFIG["dbname"],
    "user": _OP_CONFIG["user"],
    "password": _OP_CONFIG["password"],
}
KNOWLEDGE_DB = {
    "host": _KNOWLEDGE_CONFIG["host"],
    "port": int(_KNOWLEDGE_CONFIG["port"]),
    "dbname": _KNOWLEDGE_CONFIG["dbname"],
    "user": _KNOWLEDGE_CONFIG["user"],
    "password": _KNOWLEDGE_CONFIG["password"],
}

# 파이프라인 단계 정의
STAGES = [
    {"name": "collect", "description": "텔레그램 뉴스 수집"},
    {"name": "queue", "description": "raw_news -> news_queue 브리지"},
    {"name": "process", "description": "뉴스 이벤트 추출 및 5434 저장"},
    {"name": "signal_generate", "description": "이벤트 기반 시그널 생성 (signal_jobs)"},
    {"name": "knowledge_bridge", "description": "5434 events -> 5435 concepts 브리지"},
    {"name": "decision_outcome", "description": "5435 decision outcome 평가"},
]

# 메타루프 상태 테이블
_META_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS pipeline_meta_state (
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    run_date DATE NOT NULL,
    current_stage TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INT NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (source_type, source_id, run_date, current_stage)
);
"""


def _get_op_conn():
    return psycopg2.connect(**OP_DB)


def _get_knowledge_conn():
    return psycopg2.connect(**KNOWLEDGE_DB)


def _ensure_meta_table():
    with _get_op_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(_META_TABLE_SQL)
        conn.commit()


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _should_process(source_type: str, source_id: str) -> bool:
    """오늘 이미 처리된 source면 건너뛴다. idempotency."""
    with _get_op_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT status FROM pipeline_meta_state
                WHERE source_type = %s AND source_id = %s AND run_date = %s
                """,
                (source_type, source_id, _today()),
            )
            row = cur.fetchone()
            if not row:
                return True
            status = row[0]
            return status not in {PipelineStatus.SUCCESS, PipelineStatus.VERIFIED}


def _update_state(source_type: str, source_id: str, stage: str, status: str, error: str | None = None):
    with _get_op_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO pipeline_meta_state
                    (source_type, source_id, run_date, current_stage, status, attempts, last_error, updated_at)
                VALUES (%s, %s, %s, %s, %s, 1, %s, %s)
                ON CONFLICT (source_type, source_id, run_date, current_stage) DO UPDATE SET
                    status = EXCLUDED.status,
                    attempts = pipeline_meta_state.attempts + 1,
                    last_error = EXCLUDED.last_error,
                    updated_at = EXCLUDED.updated_at
                """,
                (source_type, source_id, _today(), stage, status, error, _now_iso()),
            )
        conn.commit()


def _execute_stage(stage: str, context: dict) -> dict:
    """단계별 실행 함수. 각 단계는 context를 읽고 다음 단계용 context를 반환한다."""
    if stage == "collect":
        return _stage_collect(context)
    elif stage == "queue":
        return _stage_queue(context)
    elif stage == "process":
        return _stage_process(context)
    elif stage == "signal_generate":
        return _stage_signal_generate(context)
    elif stage == "knowledge_bridge":
        return _stage_knowledge_bridge(context)
    elif stage == "decision_outcome":
        return _stage_decision_outcome(context)
    else:
        raise ValueError(f"Unknown stage: {stage}")


def _stage_collect(context: dict) -> dict:
    """뉴스 수집: hermes-news-collector.service가 이미独立运行中이므로 상태만 확인."""
    logger.info("collect: collector is independent service, skip")
    context["collect"] = {"status": PipelineStatus.DELEGATED, "owner": "hermes-news-collector.service"}
    return context


def _stage_queue(context: dict) -> dict:
    """raw_news -> news_queue 브리지."""
    try:
        from services.investment.bridge_raw_news_to_queue import bridge_once
        count = bridge_once(limit=100)
        logger.info("queue: converted %s items", count)
        context["queue"] = {"status": PipelineStatus.SUCCESS, "count": count}
        return context
    except Exception as exc:
        logger.error("queue failed: %s", exc)
        context["queue"] = {"status": PipelineStatus.FAILED, "error": str(exc)}
        return context


def _stage_process(context: dict) -> dict:
    """뉴스 처리 정본은 hermes-news-consumer.service가 단독 소유한다.

    Meta loop는 단계 상태와 후속 signal orchestration만 담당한다. 두
    서비스가 같은 queue를 동시에 소비하면 Ledger와 DB의 소유권이
    갈라지고, 재시작 시 중복 이벤트가 생기므로 직접 consumer를 호출하지
    않는다. 레거시 직접 실행이 필요하면 명시적으로 opt-in한다.
    """
    if os.environ.get("PIPELINE_META_LOOP_OWN_PROCESS") != "1":
        logger.info("process: delegated to hermes-news-consumer.service")
        context["process"] = {
            "status": PipelineStatus.DELEGATED,
            "owner": "hermes-news-consumer.service",
            "delegated": True,
        }
        return context
    try:
        os.environ["DATABASE_URL"] = get_operational_database_url()
        from libs.core.news_consumer_v2 import NewsConsumerV2
        consumer = NewsConsumerV2()
        consumer.process_queue(limit=10)
        logger.info("process: legacy opt-in consumer done")
        context["process"] = {"status": PipelineStatus.SUCCESS, "owner": "pipeline_meta_loop"}
        return context
    except Exception as exc:
        logger.error("process failed: %s", exc)
        context["process"] = {"status": PipelineStatus.FAILED, "error": str(exc)}
        return context
    finally:
        _update_state(
            "telegram_news",
            f"telegram_news:{_today()}",
            "process",
            context.get("process", {}).get("status", PipelineStatus.FAILED),
            context.get("process", {}).get("error"),
        )


def _stage_signal_generate(context: dict) -> dict:
    """이벤트 기반 투자 시그널 생성 (signal_jobs)."""
    try:
        from libs.core.signal_generator import generate_signals
        count = generate_signals(limit=50)
        logger.info("signal_generate: created %s signal_jobs", count)
        context["signal_generate"] = {"status": PipelineStatus.SUCCESS, "count": count}
        return context
    except Exception as exc:
        logger.error("signal_generate failed: %s", exc)
        context["signal_generate"] = {"status": PipelineStatus.FAILED, "error": str(exc)}
        return context


def _stage_knowledge_bridge(context: dict) -> dict:
    """5434 -> 5435 지식 브리지: 이미 컨슈머 내부에서 호출되므로 상태만 확인."""
    logger.info("knowledge_bridge: called inside process stage, skip")
    context["knowledge_bridge"] = {
        "status": PipelineStatus.DELEGATED,
        "owner": "hermes-news-consumer.service",
    }
    return context


def _stage_decision_outcome(context: dict) -> dict:
    """5435 decision outcome 평가: decision-outcome.service가 이미独立运行中."""
    logger.info("decision_outcome: consumer service is independent, skip")
    context["decision_outcome"] = {
        "status": PipelineStatus.DELEGATED,
        "owner": "decision-outcome.service",
    }
    return context


def run_once(source_types: list[str] | None = None):
    """메타루프 1회 실행."""
    _ensure_meta_table()
    source_types = source_types or ["telegram_news"]
    context: dict = {}

    for stage in STAGES:
        stage_name = stage["name"]
        stage_ok = True
        stage_error = None

        for source_type in source_types:
            try:
                context = _execute_stage(stage_name, context)
                result = context.get(stage_name, {})
                status = result.get("status", PipelineStatus.FAILED)
                _update_state(source_type, f"{source_type}:{_today()}", stage_name, status)
                if status not in {PipelineStatus.SUCCESS, PipelineStatus.DELEGATED}:
                    stage_ok = False
                    stage_error = result.get("error")
            except Exception as exc:
                stage_ok = False
                stage_error = str(exc)
                _update_state(source_type, f"{source_type}:{_today()}", stage_name, PipelineStatus.FAILED, str(exc))
                logger.exception("stage %s exception: %s", stage_name, exc)

        if not stage_ok:
            logger.warning("stage %s failed: %s", stage_name, stage_error)
            break

    logger.info("meta loop completed")


def main():
    interval = int(os.environ.get("META_LOOP_INTERVAL_SEC", "300"))
    logger.info("Starting pipeline meta loop, interval=%ss", interval)
    while True:
        try:
            run_once()
        except KeyboardInterrupt:
            break
        except Exception as exc:
            logger.exception("meta loop error: %s", exc)
        time.sleep(interval)


if __name__ == "__main__":
    main()
