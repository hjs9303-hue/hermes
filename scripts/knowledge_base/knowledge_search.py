#!/usr/bin/env python3
"""
5435 personalos 공통 자연어 지식검색 모듈.
책임: 저장과 분리된 검색 only.
- 개념 검색
- 자료 검색
- 근거 회수
- 출처별 통합 컨텍스트 생성
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

BRIDGE_DIR = Path(__file__).resolve().parent
HERMES_HOME = Path(os.environ.get("HERMES_HOME", BRIDGE_DIR.parent.parent))

import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_knowledge_db_config  # noqa: E402
from libs.core.pipeline_status import PipelineStatus
from knowledge_base.save_to_5435 import _CANONICAL_NEW_TYPES  # noqa: E402
_KNOWLEDGE_DB_CONFIG = get_knowledge_db_config()
DB_CONFIG = {
    "host": _KNOWLEDGE_DB_CONFIG["host"],
    "port": int(_KNOWLEDGE_DB_CONFIG["port"]),
    "dbname": _KNOWLEDGE_DB_CONFIG["dbname"],
    "user": _KNOWLEDGE_DB_CONFIG["user"],
    "password": _KNOWLEDGE_DB_CONFIG["password"],
}


def get_connection():
    import psycopg2
    return psycopg2.connect(**DB_CONFIG)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def extract_keywords(query: str) -> list[str]:
    """
    규칙 기반 키워드 추출.
    - 2글자 이상 한국어/영어 토큰 위주
    - 의존명사/조사 단독 토큰은 제외
    - LLM 호출 없음
    """
    text = _normalize(query)
    tokens = re.findall(r"[A-Za-z0-9]+|[가-힣]{2,}", text)
    stop = {
        "에서", "이라고", "입니다", "습니다", "해줘", "보여줘", "찾아줘",
        "알려줘", "관련", "최근", "과거", "모든", "전부",
    }
    seen = []
    for t in tokens:
        if t not in stop and t not in seen:
            seen.append(t)
    return seen


def _ilike_conditions(keywords: list[str]) -> tuple[str, list[str]]:
    """
    concepts.name ILIKE 조건을 OR 체인으로 생성.
    전체 질문 일치 + 개별 키워드 포함.
    """
    patterns: list[str] = []
    params: list[str] = []

    normalized_query = " ".join(keywords)
    patterns.append("name ILIKE %s")
    params.append(f"%{normalized_query}%")

    for kw in keywords:
        if len(kw) >= 2:
            patterns.append("name ILIKE %s")
            params.append(f"%{kw}%")

    return " OR ".join(patterns), params


def search_5435(query: str, limit: int = 30) -> dict[str, Any]:
    """
    5435 concepts/knowledge_objects/relations/source_chunks/evidence를 통합 검색.
    자동 병합/관계 생성/유사도 통합은 하지 않음.
    """
    keywords = extract_keywords(query)
    if not keywords:
        keywords = [_normalize(query)]

    name_condition, name_params = _ilike_conditions(keywords)

    concept_sql = (
        "SELECT concept_id, name, definition, type, source_type, "
        "source_chunks, evidence, created_at, updated_at "
        "FROM concepts WHERE (" + name_condition + ") AND type IN %s ORDER BY created_at DESC LIMIT %s"
    )
    concept_params = name_params + [tuple(_CANONICAL_NEW_TYPES), limit]

    object_sql = """
        SELECT
            ko.object_id, ko.concept_id, ko.name, ko.definition, ko.type,
            ko.source_chunks, ko.evidence, ko.created_at,
            c.name AS concept_name, c.type AS concept_type
        FROM knowledge_objects ko
        JOIN concepts c ON c.concept_id = ko.concept_id
        WHERE (ko.name ILIKE %s OR ko.definition ILIKE %s)
          AND c.type IN %s
        ORDER BY ko.created_at DESC
        LIMIT %s
    """
    object_params = [f"%{'%'.join(keywords)}%", f"%{'%'.join(keywords)}%", tuple(_CANONICAL_NEW_TYPES), limit]

    relation_sql = """
        SELECT
            r.relation_id, r.source_id, r.target_id, r.relation_type,
            r.confidence, r.evidence, r.source, r.status, r.reasons, r.created_at,
            c1.name AS source_name, c2.name AS target_name
        FROM relations r
        LEFT JOIN concepts c1 ON c1.concept_id = r.source_id
        LEFT JOIN concepts c2 ON c2.concept_id = r.target_id
        WHERE r.source_id IN (
            SELECT concept_id FROM concepts WHERE (""" + name_condition + """) AND type IN %s
        )
           OR r.target_id IN (
            SELECT concept_id FROM concepts WHERE (""" + name_condition + """) AND type IN %s
        )
        ORDER BY r.created_at DESC
        LIMIT %s
    """
    relation_params = name_params + [tuple(_CANONICAL_NEW_TYPES)] + name_params + [tuple(_CANONICAL_NEW_TYPES), limit]

    concepts: list[dict[str, Any]] = []
    knowledge_objects: list[dict[str, Any]] = []
    relations: list[dict[str, Any]] = []
    source_chunks: list[dict[str, Any]] = []
    evidence: list[dict[str, Any]] = []

    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(concept_sql, concept_params)
                rows = cur.fetchall()
                cols = [d.name for d in cur.description]
                for row in rows:
                    item = dict(zip(cols, row))
                    concepts.append(item)

                    raw_chunks = item.get("source_chunks")
                    if raw_chunks:
                        try:
                            chunks = raw_chunks if isinstance(raw_chunks, list) else json.loads(raw_chunks)
                            if isinstance(chunks, list):
                                source_chunks.append({
                                    "concept_id": item["concept_id"],
                                    "concept_name": item.get("name"),
                                    "chunks": chunks,
                                })
                        except (json.JSONDecodeError, TypeError):
                            pass

                    raw_evidence = item.get("evidence")
                    if raw_evidence:
                        try:
                            ev = raw_evidence if isinstance(raw_evidence, list) else json.loads(raw_evidence)
                            if isinstance(ev, list):
                                evidence.append({
                                    "concept_id": item["concept_id"],
                                    "concept_name": item.get("name"),
                                    "evidence": ev,
                                })
                        except (json.JSONDecodeError, TypeError):
                            pass

            with conn.cursor() as cur:
                cur.execute(object_sql, object_params)
                rows = cur.fetchall()
                cols = [d.name for d in cur.description]
                for row in rows:
                    knowledge_objects.append(dict(zip(cols, row)))

            with conn.cursor() as cur:
                cur.execute(relation_sql, relation_params)
                rows = cur.fetchall()
                cols = [d.name for d in cur.description]
                for row in rows:
                    relations.append(dict(zip(cols, row)))
    except Exception as exc:
        return {
            "query": query,
            "keywords": keywords,
            "concepts": [],
            "knowledge_objects": [],
            "relations": [],
            "source_chunks": [],
            "evidence": [],
            "error": str(exc),
        }

    return {
        "query": query,
        "keywords": keywords,
        "concepts": concepts,
        "knowledge_objects": knowledge_objects,
        "relations": relations,
        "source_chunks": source_chunks,
        "evidence": evidence,
    }


def build_search_context(result: dict[str, Any]) -> str:
    """
    search_5435() 결과를 LLM 입력용 컨텍스트 문자열로 변환.
    출처/유형을 보존하고 근거를 포함한다.
    """
    if result.get("error"):
        return f"지식 검색 오류: {result['error']}"

    parts: list[str] = []
    parts.append(f"질문: {result.get('query', '')}")
    parts.append(f"검색어: {', '.join(result.get('keywords', []))}")
    parts.append("")

    concepts = result.get("concepts", [])
    if concepts:
        parts.append(f"[concepts] 총 {len(concepts)}개")
        for item in concepts[:20]:
            parts.append(
                f"- {item.get('name')} "
                f"({item.get('type')}, {item.get('source_type') or 'unknown_source'}) "
                f"[{item.get('concept_id')}]"
            )
        parts.append("")

    knowledge_objects = result.get("knowledge_objects", [])
    if knowledge_objects:
        parts.append(f"[knowledge_objects] 총 {len(knowledge_objects)}개")
        for item in knowledge_objects[:20]:
            content_preview = _normalize(str(item.get("definition", "")))[:180]
            parts.append(
                f"- [{item.get('type')}] {item.get('concept_name')} / {content_preview}"
            )
        parts.append("")

    relations = result.get("relations", [])
    if relations:
        parts.append(f"[relations] 총 {len(relations)}개")
        for item in relations[:20]:
            parts.append(
                f"- {item.get('source_name')} -> {item.get('target_name')} "
                f"({item.get('relation_type')})"
            )
        parts.append("")

    source_chunks = result.get("source_chunks", [])
    if source_chunks:
        parts.append(f"[source_chunks] {len(source_chunks)}개 concept에서 원문 일부 회수")
        for item in source_chunks[:10]:
            chunks = item.get("chunks") or []
            parts.append(
                f"- {item.get('concept_name')}: "
                + _normalize(
                    " ".join(
                        (
                            c.get("text", c.get("definition", ""))
                            if isinstance(c, dict)
                            else str(c)
                        )
                        for c in chunks[:2]
                    )
                )[:300]
            )
        parts.append("")

    evidence = result.get("evidence", [])
    if evidence:
        parts.append(f"[evidence] {len(evidence)}개 concept에서 근거 회수")
        for item in evidence[:10]:
            ev = item.get("evidence") or []
            parts.append(
                f"- {item.get('concept_name')}: "
                + _normalize(
                    " ".join(
                        (
                            e.get("text", e.get("claim", ""))
                            if isinstance(e, dict)
                            else str(e)
                        )
                        for e in ev[:2]
                    )
                )[:300]
            )
        parts.append("")

    if not any([concepts, knowledge_objects, relations, source_chunks, evidence]):
        parts.append("5435에서 관련 지식을 찾지 못했습니다.")

    return "\n".join(parts)


if __name__ == "__main__":
    import json
    import sys as _sys

    _q = _sys.argv[1] if len(_sys.argv) > 1 else ""
    try:
        _res = search_5435(_q)
        print(json.dumps(_res, ensure_ascii=False, default=str))
    except Exception as _exc:
        print(json.dumps({"query": _q, "error": str(_exc)}, ensure_ascii=False))
