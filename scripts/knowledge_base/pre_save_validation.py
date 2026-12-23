#!/usr/bin/env python3
"""
pre_save_validation.py — concepts 저장 전 품질 검증 게이트
- 필수 필드 누락 시 저장 거부
- source_type 허용값 검증
- 중복 저장 방지
"""
from __future__ import annotations

import json
from typing import Any

from pipeline_common import validate_evidence, ALLOWED_SOURCE_TYPES


class ValidationError(Exception):
    """저장 전 검증 실패"""
    pass


def pre_save_check(
    evidence: dict | list,
    pipeline_name: str,
    source_type: str | None = None,
) -> dict:
    """
    저장 전 검증을 수행한다.
    통과하면 metadata 주입된 evidence 반환.
    실패하면 ValidationError 발생.
    """
    # 1. source_type 허용값 검증
    if source_type and source_type not in ALLOWED_SOURCE_TYPES:
        raise ValidationError(f'허용되지 않은 source_type: {source_type}')

    # 2. 파이프라인별 필수 필드 검증
    missing = validate_evidence(evidence, pipeline_name)
    if missing:
        raise ValidationError(
            f'{pipeline_name}: 필수 필드 누락 {missing}'
        )

    # 3. metadata 주입
    from pipeline_common import inject_common_metadata
    enriched = inject_common_metadata(
        evidence,
        source_type=source_type,
        method=pipeline_name,
    )

    return enriched


def check_duplicate(conn, concept_id: str, evidence_hash: str) -> bool:
    """
    동일 evidence_hash가 이미 존재하는지 확인.
    True면 중복.
    """
    import psycopg2
    cur = conn.cursor()
    cur.execute("""
        SELECT COUNT(*) 
        FROM concepts 
        WHERE concept_id != %s
            AND md5(evidence::text) = %s
    """, (concept_id, evidence_hash))
    count = cur.fetchone()[0]
    return count > 0
