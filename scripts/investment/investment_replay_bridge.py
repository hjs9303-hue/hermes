#!/usr/bin/env python3
"""
investment_replay_bridge.py — Convert decision_log + signal_outcome into a 5435 replay concept.
Does not analyze chart images. Uses price-evaluation outcome as replay input.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg2

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_knowledge_db_config

HERMES_HOME = Path(__file__).resolve().parents[2]
# Decision queue, outcome, and replay concept are all owned by the 5435
# knowledge database.  Do not reconstruct this from generic DB_* variables:
# an operational service environment legitimately supplies 5434 values.
DB_CONFIG = get_knowledge_db_config()
logger = logging.getLogger("investment_replay_bridge")


def _direction_text(signal_direction: int | None) -> str:
    if signal_direction == 1:
        return "롱"
    if signal_direction == -1:
        return "숏"
    if signal_direction == 0:
        return "관망"
    return "알수없음"


def save_decision_replay(
    decision_id: int,
    outcome_id: int,
    *,
    verdict: str = "평가완료",
    reason: str = "",
) -> str | None:
    # 저장 모듈 미리 로드 (concept_id 생성에 사용)
    spec = __import__('importlib.util').util.spec_from_file_location(
        'save_to_5435',
        str(HERMES_HOME / 'scripts/knowledge_base/save_to_5435.py'),
    )
    save_mod = __import__('importlib.util').util.module_from_spec(spec)
    spec.loader.exec_module(save_mod)

    with psycopg2.connect(**DB_CONFIG) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT dl.id, dl.trace_id, dl.ticker, dl.proposal, dl.confidence,
                       dl.target_price, dl.created_at, dl.reasoning,
                       dl.trading_method, dl.chart_pattern, dl.market_condition, dl.source_documents,
                       so.signal_direction, so.signal_score, so.entry_price, so.price_1d, so.pnl_1d_pct, so.updated_at
                FROM decision_log dl
                JOIN signal_outcome so ON so.source_key = 'decision_log:' || dl.id::text
                WHERE dl.id = %s AND so.id = %s
                """,
                (decision_id, outcome_id),
            )
            row = cur.fetchone()
            if not row:
                logger.warning("decision/outcome pair not found: %s / %s", decision_id, outcome_id)
                return None
            (dl_id, trace_id, ticker, proposal, confidence, target_price, decision_ts,
             reasoning,
             trading_method, chart_pattern, market_condition, source_documents,
             signal_direction, signal_score, entry_price, price_1d, pnl_1d_pct, outcome_ts) = row

        concept_name = f"[투자 복기] {ticker} {proposal} {decision_ts.strftime('%Y-%m-%d') if decision_ts else ''}"
        concept_id = save_mod.concept_id_from(concept_name, domain="investment", concept_type="judgment_element")
        replay_def = (
            f"투자 판단 복기 (decision_log → signal_outcome)\n"
            f"판단 ID: {dl_id}\n"
            f"식별자: {trace_id}\n"
            f"종목: {ticker}\n"
            f"판단: {proposal}\n"
            f"신뢰도: {confidence}\n"
            f"목표가: {target_price}\n"
            f"판단 시각: {decision_ts}\n"
            f"방향: {_direction_text(signal_direction)}\n"
            f"진입가(평가시가): {entry_price}\n"
            f"1일 후 가격: {price_1d}\n"
            f"1일 수익률: {pnl_1d_pct}\n"
            f"평가 시각: {outcome_ts}\n"
            f"판정: {verdict}\n"
            f"비고: {reason or '가상 가격 평가 기반 복기'}"
        )
        chunk = {
            'document_id': concept_id,
            'chunk_id': concept_id,
            'source_type': 'investment_decision_replay',
            'source_id': trace_id or str(dl_id),
            'text': replay_def,
            'created_at': datetime.now(timezone.utc).isoformat(),
        }
        concept = {
            'concept_id': concept_id,
            'name': concept_name,
            'definition': replay_def,
            'domain': 'investment',
            'type': 'judgment_element',
            'aliases': [trace_id or str(dl_id), str(dl_id)],
            'tags': ['investment', 'replay', 'decision_log', verdict],
            'source_chunks': [chunk],
            'evidence': [{
                'source_document': concept_id,
                'source_type': 'investment_decision_replay',
                'claim_id': f"{concept_id}-evidence",
                'text': replay_def[:200],
                'confidence': float(signal_score) if signal_score is not None else 0.5,
                'created_at': datetime.now(timezone.utc).isoformat(),
            }],
            'relations': [],
            'quality': {
                'confidence': float(signal_score) if signal_score is not None else 0.5,
                # ``quality.source`` is the database-level provenance class,
                # deliberately narrower than source_type.  The replay remains
                # identifiable by source_type while using the canonical class
                # accepted by the 5435 trigger.
                'source': 'manual',
                'status': verdict,
            },
            'source_type': 'investment_decision_replay',
            'current_status': '운영',
            'created_at': datetime.now(timezone.utc).isoformat(),
            'updated_at': datetime.now(timezone.utc).isoformat(),
        }

        if trading_method or chart_pattern or market_condition:
            concept['evidence'][0]['analysis_conditions'] = {
                'trading_method': trading_method,
                'chart_pattern': chart_pattern,
                'market_condition': market_condition,
                'source_documents': source_documents or [],
                'reasoning': reasoning,
            }

        final_concept_id = save_mod.save_concept(concept)
        conn.commit()
    return final_concept_id


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    decision_id = int(os.environ.get("DECISION_ID", "0"))
    outcome_id = int(os.environ.get("OUTCOME_ID", "0"))
    if decision_id and outcome_id:
        cid = save_decision_replay(decision_id, outcome_id)
        print(json.dumps({"concept_id": cid}, ensure_ascii=False))
    else:
        raise SystemExit("DECISION_ID and OUTCOME_ID env vars are required")
