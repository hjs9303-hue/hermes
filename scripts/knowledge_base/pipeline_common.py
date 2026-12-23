#!/usr/bin/env python3
"""
pipeline_common.py — 투자 지식 파이프라인 공통 모듈
- source_type, source_document, method, source_path 자동 주입
- concepts_schema.json 참조
- 사용법: from pipeline_common import inject_common_metadata
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

HERMES_HOME = Path(os.environ.get('HERMES_HOME', '/home/fred9303/.hermes'))
SCRIPT_DIR = Path(__file__).resolve().parent
SCHEMA_PATH = SCRIPT_DIR.parent.parent / 'governance' / 'schema' / 'concepts_schema.json'
if not SCHEMA_PATH.exists():
    SCHEMA_PATH = HERMES_HOME / 'governance' / 'schema' / 'concepts_schema.json'

# 스키마 정본 로드
with open(SCHEMA_PATH, 'r', encoding='utf-8') as f:
    SCHEMA = json.load(f)

ALLOWED_SOURCE_TYPES = set(SCHEMA['allowed_source_types'])


def inject_common_metadata(
    evidence: dict | list,
    source_type: str | None = None,
    source_document: str | None = None,
    method: str | None = None,
    source_path: str | None = None,
    read_only: bool = True,
) -> dict | list:
    """
    evidence에 공통 metadata를 주입한다.
    read_only=True: 원본 evidence는 불변; 새 딕셔너리를 반환한다.
    """
    if source_type and source_type not in ALLOWED_SOURCE_TYPES:
        raise ValueError(f'허용되지 않은 source_type: {source_type}')

    if isinstance(evidence, list):
        result = []
        for item in evidence:
            if isinstance(item, dict):
                new_item = dict(item)
                if source_type:
                    new_item.setdefault('source_type', source_type)
                if source_document:
                    new_item.setdefault('source_document', source_document)
                if method:
                    new_item.setdefault('method', method)
                if source_path:
                    new_item.setdefault('source_path', source_path)
                result.append(new_item)
            else:
                result.append(item)
        return result

    if isinstance(evidence, dict):
        result = dict(evidence)
        if source_type:
            result.setdefault('source_type', source_type)
        if source_document:
            result.setdefault('source_document', source_document)
        if method:
            result.setdefault('method', method)
        if source_path:
            result.setdefault('source_path', source_path)
        return result

    return evidence


def validate_evidence(evidence: dict | list, pipeline_name: str) -> list[str]:
    """
    evidence가 최소 필드를 만족하는지 검증.
    누락 필드 목록을 반환한다. (빈 리스트면 통과)
    """
    required = SCHEMA['required_fields_by_pipeline'].get(pipeline_name, [])
    missing = []

    if isinstance(evidence, list):
        for item in evidence:
            if isinstance(item, dict):
                for field in required:
                    if field not in item or item[field] is None or item[field] == '':
                        missing.append(field)
    elif isinstance(evidence, dict):
        for field in required:
            if field not in evidence or evidence[field] is None or evidence[field] == '':
                missing.append(field)

    return missing
