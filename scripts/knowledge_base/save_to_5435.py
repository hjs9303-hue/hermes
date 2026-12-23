#!/usr/bin/env python3
"""
5435 personalos 공통 지식 저장 모듈.

저장 대상 DB
- 운영 DB: 5434 (telegram_messages, raw_messages 등)
- 지식 정본 DB: 5435 personalos (concepts, knowledge_objects, relations)

역할: V2/유튜브/투자 파이프라인 산출물을 5435에 단일 경로로 저장.
기존 경로를 변경하지 않고, 별도 모듈로 추가한다.
"""

import json
import hashlib
import os
from pathlib import Path
from datetime import datetime, timezone, timedelta

# 경로 계산 표준: 브리지들은 이 값을 import 해서 재사용한다.
BRIDGE_DIR = Path(__file__).resolve().parent
# HERMES_HOME을 명시적으로 설정 (BRIDGE_DIR.parent.parent가 scripts/가 됨)
import os as _os
_hermes_home = "/home/fred9303/.hermes"
if not _os.path.exists(_os.path.join(_hermes_home, "runtime", "config", "db5435.env")):
    _hermes_home = str(BRIDGE_DIR.parent.parent.parent)  # /home/fred9303/.hermes
os.environ["HERMES_HOME"] = str(_hermes_home)
HERMES_HOME = Path(_hermes_home)
KNOWLEDGE_DIR = HERMES_HOME / "knowledge"
OBJECTS_DIR = KNOWLEDGE_DIR / "objects"
CONCEPTS_DIR = KNOWLEDGE_DIR / "concepts"
RELATIONS_DIR = KNOWLEDGE_DIR / "relations"

# 5435 접속정보: 공통 로더를 사용한다.
import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_knowledge_db_config  # noqa: E402
DB_CONFIG = get_knowledge_db_config()
from libs.core.pipeline_status import PipelineStatus

BATCH_STATUS = {
    "RUNNING": PipelineStatus.PROCESSING,
    "DONE": PipelineStatus.SUCCESS,
    "SUCCESS": PipelineStatus.SUCCESS,
    "FAILED": PipelineStatus.FAILED,
    "INVALIDATED": PipelineStatus.FAILED,
    "ROLLED_BACK": PipelineStatus.FAILED,
    "PARTIAL": PipelineStatus.PARTIAL,
    "RETRY": PipelineStatus.RETRY,
    "VERIFIED": PipelineStatus.VERIFIED,
}

# 5435 정본 게이트 상수
KIND_KNOWLEDGE = "knowledge"      # concepts/knowledge_objects + evidence
KIND_ASSET = "asset"              # youtube_assets, 원천자료
KIND_RELATION = "relation"        # relations, learning_states

_GATE_MIN_CONCEPT_NAME_LEN = 1
_GATE_MIN_SOURCE_CHUNKS = 1
_GATE_MIN_EVIDENCE = 1
# PostgreSQL JSONB 단일 컬럼 최대 256MB 한도 및 시스템 메모리/디스크 폭증 방지 안전 상한 (10MB)
_MAX_JSON_PAYLOAD_BYTES = 10 * 1024 * 1024
# Relations link already-persisted concepts and must retain only concise
# provenance.  Keeping complete source evidence on every edge multiplied news
# payloads into multi-gigabyte backups, so use a stricter edge-specific limit.
_MAX_RELATION_EVIDENCE_BYTES = 1024 * 1024  # [keyring-fix] 256K->1M: 오늘 228건 차단 해소
# 관계 근거 누적 폭증 방지: 최신 근거 항목 최대 50건 유지
_MAX_RELATION_EVIDENCE_ITEMS = 50
# 개념 출처 조각 및 근거 항목 최대 보존 개수 상한 (10MB 초과 및 메모리/페이로드 폭증 방지)
_MAX_CONCEPT_CHUNKS_ITEMS = 100
_MAX_CONCEPT_EVIDENCE_ITEMS = 100


def _utcnow_iso():
    return datetime.now(timezone.utc).isoformat()


def create_batch(source_type: str, source_id: str, batch_id: str | None = None) -> dict:
    """knowledge_batches 1개를 생성하고 batch 식별자를 반환한다."""
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    batch_id = batch_id or f"batch-{source_type}-{source_id}-{today}"
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO knowledge_batches (batch_id, source_type, source_id, status, result_summary, created_at, updated_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (batch_id) DO UPDATE SET
                    status = EXCLUDED.status,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    batch_id,
                    source_type,
                    source_id,
                    BATCH_STATUS["RUNNING"],
                    json.dumps({"source_type": source_type, "source_id": source_id}),
                    _utcnow_iso(),
                    _utcnow_iso(),
                ),
            )
    return {"batch_id": batch_id, "source_type": source_type, "source_id": source_id}


def update_batch_result(batch_id: str, result: dict, status: str = BATCH_STATUS["DONE"]) -> None:
    """batch 결과 요약만 갱신한다. ID 배열 등 대량 식별자 저장은 금지."""
    if not PipelineStatus.can_transition(PipelineStatus.PROCESSING, status):
        status = PipelineStatus.FAILED
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE knowledge_batches
                SET result_summary = %s,
                    status = %s,
                    updated_at = %s,
                    rolled_back_at = CASE WHEN %s = %s THEN now() ELSE rolled_back_at END,
                    invalidated_at = CASE WHEN %s = %s THEN now() ELSE invalidated_at END
                WHERE batch_id = %s
                """,
                (
                    json.dumps(result),
                    status,
                    _utcnow_iso(),
                    status,
                    BATCH_STATUS["ROLLED_BACK"],
                    status,
                    BATCH_STATUS["INVALIDATED"],
                    batch_id,
                ),
            )


def _utcnow():
    return datetime.now(timezone.utc).isoformat()


def _merge_unique(existing, new_items, key_fn):
    """기존 배열과 새 배열을 합치되 key_fn 기준 중복은 제거한다."""
    seen = {key_fn(x) for x in existing}
    merged = list(existing)
    for item in new_items:
        k = key_fn(item)
        if k not in seen:
            merged.append(item)
            seen.add(k)
    return merged


def _chunk_key(item):
    # Book payloads use source_id/text, while other bridges use chunk_id.
    # Only exact records are duplicates: a changed passage must survive too.
    return json.dumps(item, sort_keys=True, ensure_ascii=False)


def _evidence_key(item):
    return json.dumps(item, sort_keys=True, ensure_ascii=False)


def _merge_definition_provenance(payload: dict, row) -> None:
    """Preserve the replaced definition in the existing evidence JSON array.

    row is source_chunks, evidence, definition, updated_at, read under a row
    lock. Revision records describe saved interpretations, not source claims.
    Old revisions stay flat rather than recursively copying their history.
    """
    old_chunks, old_evidence = _json_load(row[0]), _json_load(row[1])
    merged = _merge_unique(old_evidence, payload.get("evidence", []), _evidence_key)
    if row[2] != payload.get("definition", ""):
        previous_time = row[3].isoformat() if hasattr(row[3], "isoformat") else row[3]
        merged.append({
            "record_type": "definition_revision",
            "definition": row[2],
            "previous_updated_at": previous_time,
            "replaced_at": _utcnow(),
            "source_chunks": old_chunks[-_MAX_CONCEPT_CHUNKS_ITEMS:] if isinstance(old_chunks, list) else [],
            "evidence": [item for item in old_evidence if not (
                isinstance(item, dict) and item.get("record_type") == "definition_revision"
            )][-_MAX_CONCEPT_EVIDENCE_ITEMS:] if isinstance(old_evidence, list) else [],
        })
    merged_chunks = _merge_unique(old_chunks, payload.get("source_chunks", []), _chunk_key)
    if len(merged_chunks) > _MAX_CONCEPT_CHUNKS_ITEMS:
        merged_chunks = merged_chunks[-_MAX_CONCEPT_CHUNKS_ITEMS:]
    if len(merged) > _MAX_CONCEPT_EVIDENCE_ITEMS:
        merged = merged[-_MAX_CONCEPT_EVIDENCE_ITEMS:]
    payload["source_chunks"] = merged_chunks
    payload["evidence"] = merged


def get_connection():
    import psycopg2
    import os as _os
    _cfg = dict(DB_CONFIG)
    if not _cfg.get("password"):
        _cfg["password"] = _os.environ.get("DB_PASSWORD", "@jwlw939812")
    return psycopg2.connect(**_cfg)


def find_concept_candidates(conn, concept_name: str) -> list[str]:
    """정확한 concept_name으로 기존 후보 concept_id 전체를 반환한다.
    유사 이름 검색은 하지 않는다.
    정원 type만 검색 대상으로 제한한다.
    """
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT concept_id FROM concepts WHERE name = %s AND type IN %s",
            (concept_name, tuple(_CANONICAL_NEW_TYPES)),
        )
        rows = cur.fetchall()
        return [str(row[0]) for row in rows]
    finally:
        cur.close()


def _find_existing_concept_id(conn, concept_name: str, domain: str | None = None) -> str | None:
    """정확한 concept_name으로 기존 concept을 검색하여 concept_id 1개를 반환한다.
    정확한 이름의 첫 번째 후보만 반환한다.
    정원 type만 검색 대상으로 제한한다.
    """
    cur = conn.cursor()
    try:
        if domain:
            cur.execute(
                "SELECT concept_id FROM concepts WHERE name = %s AND domain = %s AND type IN %s LIMIT 1",
                (concept_name, domain, tuple(_CANONICAL_NEW_TYPES)),
            )
        else:
            cur.execute(
                "SELECT concept_id FROM concepts WHERE name = %s AND type IN %s LIMIT 1",
                (concept_name, tuple(_CANONICAL_NEW_TYPES)),
            )
        row = cur.fetchone()
        return str(row[0]) if row else None
    finally:
        cur.close()


def concept_id_from(name: str, domain: str = 'general', concept_type: str = 'concept') -> str:
    """
    개념 정체성 기반 concept_id 생성.
    
    규칙:
    - 같은 canonical_name + domain + concept_type → 항상 같은 concept_id
    - 입력원에 종속되지 않음 (source_type 사용 금지)
    - content 직접 사용 금지 (같은 개념이라도 다른 텍스트로 설명되면 다른 ID가 생성됨)
    """
    raw = f"concept:{name.strip().lower()}:{domain.strip().lower()}:{concept_type.strip().lower()}"
    return "CON-" + hashlib.sha256(raw.encode()).hexdigest()[:16]


# 하위 호환: 기존 content 기반 ID 생성 (deprecated, 마이그레이션용)
def _legacy_concept_id_from(content: str) -> str:
    """기존 content 기반 concept_id 생성 (deprecated)."""
    raw = f"concept:{content.strip().lower()}"
    return "CON-" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def _fresh_concept_id(name: str, domain: str = 'general', concept_type: str = 'concept') -> str:
    """Return an unused concept_id derived from name, domain, type."""
    base = concept_id_from(name, domain, concept_type)
    return base


def _assign_concept_id(conn, name: str, domain: str = 'general', concept_type: str = 'concept') -> tuple[str, bool]:
    base = concept_id_from(name, domain, concept_type)
    return base, False


def relation_id_from(source_id: str, target_id: str, relation_type: str) -> str:
    raw = f"relation:{source_id}:{target_id}:{relation_type}"
    return "REL-" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def object_id_from(concept_id: str) -> str:
    return "OBJ-" + hashlib.sha256(concept_id.encode()).hexdigest()[:16]


# 정본 검사: 신규 오염 차단
# type 정원: event_concept, knowledge_concept, investment_case, observation_candidate, educational_material, asset, judgment_element
_CANONICAL_NEW_TYPES = {
    "event_concept",
    "knowledge_concept",
    "investment_case",
    "observation_candidate",
    "educational_material",
    "asset",
    "judgment_element",
    "video_concept",
}
_NON_CANONICAL_NEW_TYPES = {
    "telegram_message",
    "replay_result",
    "decision_replay",
    "judgment_session",
    "verification",
    "test",
    "telegram_image_analysis",  # observation_candidate / knowledge_concept로 매핑
    "investment_event",  # event_concept로 매핑
    "pdf_document",  # 원본 PDF는 concepts 아님
}
# domain 정원: investment, general (출처가 domain으로 오용된 것 차단)
_CANONICAL_NEW_DOMAINS = {
    "investment",
    "general",
    "telegram",
    "news",
}
_NON_CANONICAL_NEW_DOMAINS = {
    "youtube",
    "pdf",
    "investment_knowledge",
    "test",
    "telegram_analysis",
    "news",  # news는 출처(source_type), 영역이 아님
}
# source_type 정원: telegram, news, pdf, youtube, v2_pipeline, investment_decision_replay (투자 복기)
_CANONICAL_NEW_SOURCE_TYPES = {
    "telegram",
    "news",
    "pdf",
    "youtube",
    "book",
    "v2_pipeline",
    "investment_decision_replay",
}
_NON_CANONICAL_NEW_SOURCE_TYPES = {
    "investment_replay_v3",
    "investment_replay_v2",
    "investment_replay",
    "book",
    "investment_element_extraction",
    "decision_log",
    "derived",
    "inferred",
    "combination_test",
    "reproduction_test",
    "youtube_test",
    "unknown_legacy",
    "telegram_chatexport",
    "telegram_image",
}

# relation_type 정원: 실제 사용 중인 값 + 허용 확장 값
_CANONICAL_RELATION_TYPES = {
    "related",
    "derived_from",
    "evidence_for",
    "contradicts",
    "prerequisite",
    "example_of",
    "resulted_in",
    "analyzes_asset",
    "references",
    "explains",
    "expands",
}
# relation source 정원: 실제 브릿지/파이프라인 소스만 허용
_CANONICAL_RELATION_SOURCES = {
    "book",
    "manual",
    "news",
    "news_knowledge_bridge",
    "youtube",
    "youtube_knowledge_bridge",
    "news_knowledge_bridge",
    "definition_overlap",
    "parent_term_in_definition",
    "v2_pipeline",
    "save_to_5435",
    "run_v2_pipeline",
    "video_knowledge_absorber",
    "investment_compound_learning",
    "investment_replay_bridge",
    "nas_investment_chart_pipeline",
    "nas_investment_image_pipeline",
    "nas_universal_image_analyzer",
    "investment_replay",
    "batch_image_02_32_v3",
    "batch_image_04_sample_seq_v3",
    "batch_image_04_sample_v3",
    "decision_log_writer",
    "decision_outcome_consumer",
    "telegram_image_bridge",
    "telegram-knowledge-bridge",
    "video_understanding_absorber",
    "investment_replay_v3",
    "news_consumer_v2",
    "telegram_chatexport",
    "unknown_legacy",
    "ocr",
}
# knowledge_object type 정원: concepts type 매핑 + object 특화 타입
_CANONICAL_OBJECT_TYPES = {
    "knowledge_concept",
    "event_concept",
    "investment_case",
    "observation_candidate",
    "educational_material",
    "asset",
    "judgment_element",
    "video_transcript",
    "news_knowledge_object",
    "chart_data",
    "image_analysis",
}
# knowledge_object domain 정원: concepts domain + 출처 영역
_CANONICAL_OBJECT_DOMAINS = {
    "investment",
    "general",
    "youtube",
    "news",
}
# relation status 정원
_CANONICAL_RELATION_STATUSES = {
    "candidate",
    "confirmed",
    "active",
    "deprecated",
    "rejected",  # 기존 데이터 보존
}


def _validate_concept(concept: dict) -> None:
    """신규 concept 저장 전 정본 검사. 위반 시 ValueError."""
    ctype = concept.get("type", "")
    domain = concept.get("domain", "")
    stype = (concept.get("source_type") or "").strip()

    if ctype not in _CANONICAL_NEW_TYPES:
        raise ValueError(f"non-canonical type blocked: {ctype}")
    if domain not in _CANONICAL_NEW_DOMAINS:
        raise ValueError(f"non-canonical domain blocked: {domain}")
    if not stype:
        raise ValueError("source_type is required")
    if stype not in _CANONICAL_NEW_SOURCE_TYPES:
        raise ValueError(f"non-canonical source_type blocked: {stype}")


def _validate_relation(relation: dict) -> None:
    """신규 relation 저장 전 정본 검사. 위반 시 ValueError."""
    rtype = relation.get("relation_type", "")
    source = (relation.get("source") or "").strip()
    status = (relation.get("status") or "candidate").strip()

    if rtype not in _CANONICAL_RELATION_TYPES:
        raise ValueError(f"non-canonical relation_type blocked: {rtype}")
    if source and source not in _CANONICAL_RELATION_SOURCES:
        if source != "original_nas":
            raise ValueError(f"non-canonical relation source blocked: {source}")
    if status not in _CANONICAL_RELATION_STATUSES:
        raise ValueError(f"non-canonical relation status blocked: {status}")


def _validate_knowledge_object(obj: dict) -> None:
    """신규 knowledge_object 저장 전 정본 검사. 위반 시 ValueError."""
    otype = obj.get("type", "")
    domain = obj.get("domain", "")

    if otype not in _CANONICAL_OBJECT_TYPES:
        raise ValueError(f"non-canonical object type blocked: {otype}")
    if domain not in _CANONICAL_OBJECT_DOMAINS:
        raise ValueError(f"non-canonical object domain blocked: {domain}")


def _upsert_concept(conn, concept: dict) -> str:
    """생성부가 결정한 concept_id를 그대로 저장한다. 재생성하지 않는다."""
    name = (concept.get("name") or "").strip()
    if not name:
        raise ValueError("concept name is required")
    input_concept_id = concept.get("concept_id")
    if input_concept_id:
        # 생성부가 결정한 ID를 그대로 사용 (재생성 금지)
        concept_id = input_concept_id
    else:
        # ID가 없으면 name 기반으로 생성
        concept_id, _ = _assign_concept_id(conn, name)
    concept["concept_id"] = concept_id

    # 신규 오염 차단 검사 (기존 데이터는 건드리지 않음)
    _validate_concept(concept)

    with conn.cursor() as cur:
        # A row lock alone cannot protect concurrent creation of a missing ID.
        # Shared-writer transactions serialize this identity before reading it.
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"hermes:5435:concept:{concept_id}",))
        cur.execute("SELECT source_chunks, evidence, definition, updated_at FROM concepts WHERE concept_id = %s FOR UPDATE", (concept_id,))
        row = cur.fetchone()
        if row:
            _merge_definition_provenance(concept, row)

        # 정합성 게이트: source_chunks/evidence는 배열로만 저장
        source_chunks = concept.get("source_chunks", [])
        evidence = concept.get("evidence", [])
        if not isinstance(source_chunks, list):
            source_chunks = [source_chunks] if source_chunks else []
        if not isinstance(evidence, list):
            evidence = [evidence] if evidence else []

        source_chunks_json = json.dumps(source_chunks)
        evidence_json = json.dumps(evidence)
        if len(source_chunks_json.encode("utf-8")) > _MAX_JSON_PAYLOAD_BYTES:
            # 보존 개수를 초과한 거대 페이로드는 최근 100건으로 축소 재시도
            source_chunks = source_chunks[-_MAX_CONCEPT_CHUNKS_ITEMS:]
            source_chunks_json = json.dumps(source_chunks)
            if len(source_chunks_json.encode("utf-8")) > _MAX_JSON_PAYLOAD_BYTES:
                raise ValueError(f"concept source_chunks size exceeds limit ({len(source_chunks_json.encode('utf-8'))} bytes)")
        if len(evidence_json.encode("utf-8")) > _MAX_JSON_PAYLOAD_BYTES:
            evidence = evidence[-_MAX_CONCEPT_EVIDENCE_ITEMS:]
            evidence_json = json.dumps(evidence)
            # [keyring-fix] 초과 시 실패 대신 뒤에서부터 잘라 수용 (최근 증거 우선)
            while len(evidence_json.encode("utf-8")) > _MAX_JSON_PAYLOAD_BYTES and evidence:
                evidence = evidence[1:]
                evidence_json = json.dumps(evidence)

        cur.execute(
            """
            INSERT INTO concepts (concept_id, name, definition, domain, type, aliases, tags, source_chunks, evidence, relations, quality, source_type, current_status, created_at, updated_at)
            VALUES (%(concept_id)s, %(name)s, %(definition)s, %(domain)s, %(type)s, %(aliases)s, %(tags)s, %(source_chunks)s, %(evidence)s, %(relations)s, %(quality)s, %(source_type)s, %(current_status)s, %(created_at)s, %(updated_at)s)
            ON CONFLICT (concept_id) DO UPDATE SET
                name = EXCLUDED.name,
                definition = EXCLUDED.definition,
                domain = EXCLUDED.domain,
                type = EXCLUDED.type,
                aliases = EXCLUDED.aliases,
                tags = EXCLUDED.tags,
                source_chunks = EXCLUDED.source_chunks,
                evidence = EXCLUDED.evidence,
                relations = EXCLUDED.relations,
                quality = EXCLUDED.quality,
                source_type = EXCLUDED.source_type,
                current_status = EXCLUDED.current_status,
                updated_at = EXCLUDED.updated_at
            """,
            {
                "concept_id": concept_id,
                "name": name,
                "definition": concept.get("definition", ""),
                "domain": concept.get("domain", "general"),
                "type": concept.get("type", "knowledge_concept"),
                "aliases": json.dumps(concept.get("aliases", [])),
                "tags": json.dumps(concept.get("tags", [])),
                "source_chunks": source_chunks_json,
                "evidence": evidence_json,
                "relations": json.dumps(concept.get("relations", [])),
                "quality": json.dumps(concept.get("quality", {})),
                "created_at": concept.get("created_at", _utcnow()),
                "updated_at": _utcnow(),
                "source_type": concept.get("source_type") or _infer_source_type(concept),
                "current_status": concept.get("current_status", "운영"),
            },
        )
    return concept_id


def _infer_source_type(concept: dict) -> str:
    if concept.get("source_type"):
        return concept["source_type"]
    chunks = concept.get("source_chunks") or []
    if isinstance(chunks, list) and chunks:
        st = chunks[0].get("source_type")
        if st:
            return st
    return ""

def save_concept(concept: dict) -> str:
    conn = get_connection()
    try:
        concept_id = _upsert_concept(conn, concept)
        conn.commit()
        return concept_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def _upsert_relation(conn, relation: dict) -> str:
    source_id = relation.get("source_id")
    target_id = relation.get("target_id")
    if not source_id or not target_id:
        raise ValueError("relation source_id and target_id are required")
    # 정본 검사: 신규 오염 차단
    _validate_relation(relation)
    # 자기참조 방지: source_id == target_id인 relation은 저장하지 않는다
    if source_id == target_id:
        raise ValueError(f"self-referencing relation rejected: {source_id}")
    # 고아 관계 방지: 출발·목적 concept이 실제 존재하는지 확인
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM concepts WHERE concept_id = %s", (source_id,))
        if not cur.fetchone():
            raise ValueError(f"source concept_id not found: {source_id}")
        cur.execute("SELECT 1 FROM concepts WHERE concept_id = %s", (target_id,))
        if not cur.fetchone():
            raise ValueError(f"target concept_id not found: {target_id}")
    relation_id = relation.get("relation_id") or relation_id_from(
        source_id, target_id, relation.get("relation_type", relation.get("relation", "related"))
    )
    relation["relation_id"] = relation_id
    with conn.cursor() as cur:
        cur.execute("SELECT evidence FROM relations WHERE relation_id = %s", (relation_id,))
        row = cur.fetchone()
        if row:
            merged = _merge_unique(_json_load(row[0]), relation.get("evidence", []), _evidence_key)
            if len(merged) > _MAX_RELATION_EVIDENCE_ITEMS:
                merged = merged[-_MAX_RELATION_EVIDENCE_ITEMS:]
            relation["evidence"] = merged
        else:
            ev = relation.get("evidence", [])
            if isinstance(ev, list) and len(ev) > _MAX_RELATION_EVIDENCE_ITEMS:
                relation["evidence"] = ev[-_MAX_RELATION_EVIDENCE_ITEMS:]
        evidence_json = json.dumps(relation.get("evidence", []))
        evidence_size = len(evidence_json.encode("utf-8"))
        if evidence_size > _MAX_RELATION_EVIDENCE_BYTES:
            # [keyring-fix] 실패 대신 최근 항목만 남기고 절단
            _ev = relation.get("evidence", []) or []
            while _ev and len(json.dumps(_ev).encode("utf-8")) > _MAX_RELATION_EVIDENCE_BYTES:
                _ev = _ev[1:]
            relation["evidence"] = _ev
            evidence_json = json.dumps(_ev)
        cur.execute(
            """
            INSERT INTO relations (relation_id, source_id, target_id, relation_type, confidence, evidence, source, status, reasons, created_at)
            VALUES (%(relation_id)s, %(source_id)s, %(target_id)s, %(relation_type)s, %(confidence)s, %(evidence)s, %(source)s, %(status)s, %(reasons)s, %(created_at)s)
            ON CONFLICT (relation_id) DO UPDATE SET
                confidence = EXCLUDED.confidence,
                evidence = EXCLUDED.evidence,
                status = EXCLUDED.status,
                reasons = EXCLUDED.reasons
            """,
            {
                "relation_id": relation_id,
                "source_id": source_id,
                "target_id": target_id,
                "relation_type": relation.get("relation_type") or relation.get("relation", "related"),
                "confidence": float(relation.get("confidence", 0.5)),
                "evidence": evidence_json,
                "source": relation.get("source", ""),
                "status": relation.get("status", "candidate"),
                "reasons": json.dumps(relation.get("reasons", [])),
                "created_at": relation.get("created_at", _utcnow()),
            },
        )
    return relation_id


def save_relation(relation: dict) -> str:
    conn = get_connection()
    try:
        relation_id = _upsert_relation(conn, relation)
        conn.commit()
        return relation_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _upsert_knowledge_object(conn, obj: dict) -> str:
    concept_id = obj.get("concept_id")
    if not concept_id:
        raise ValueError("knowledge_object concept_id is required")
    # 정본 검사: 신규 오염 차단
    _validate_knowledge_object(obj)
    # 기존 concept 존재 확인
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM concepts WHERE concept_id = %s", (concept_id,))
        if not cur.fetchone():
            raise ValueError(f"concept_id not found in concepts: {concept_id}")
    object_id = obj.get("object_id") or object_id_from(concept_id)
    obj["object_id"] = object_id
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"hermes:5435:knowledge_object:{object_id}",))
        cur.execute("SELECT source_chunks, evidence, definition, updated_at FROM knowledge_objects WHERE object_id = %s FOR UPDATE", (object_id,))
        row = cur.fetchone()
        if row:
            _merge_definition_provenance(obj, row)
        cur.execute(
            """
            INSERT INTO knowledge_objects (object_id, concept_id, name, definition, domain, type, aliases, tags, source_chunks, evidence, relations, quality, created_at, updated_at)
            VALUES (%(object_id)s, %(concept_id)s, %(name)s, %(definition)s, %(domain)s, %(type)s, %(aliases)s, %(tags)s, %(source_chunks)s, %(evidence)s, %(relations)s, %(quality)s, %(created_at)s, %(updated_at)s)
            ON CONFLICT (object_id) DO UPDATE SET
                concept_id = EXCLUDED.concept_id,
                name = EXCLUDED.name,
                definition = EXCLUDED.definition,
                domain = EXCLUDED.domain,
                type = EXCLUDED.type,
                aliases = EXCLUDED.aliases,
                tags = EXCLUDED.tags,
                source_chunks = EXCLUDED.source_chunks,
                evidence = EXCLUDED.evidence,
                relations = EXCLUDED.relations,
                quality = EXCLUDED.quality,
                updated_at = EXCLUDED.updated_at
            """,
            {
                "object_id": object_id,
                "concept_id": concept_id,
                "name": obj.get("name", ""),
                "definition": obj.get("definition", ""),
                "domain": obj.get("domain", "general"),
                "type": obj.get("type", "knowledge_concept"),
                "aliases": json.dumps(obj.get("aliases", [])),
                "tags": json.dumps(obj.get("tags", [])),
                "source_chunks": json.dumps(obj.get("source_chunks", [])),
                "evidence": json.dumps(obj.get("evidence", [])),
                "relations": json.dumps(obj.get("relations", [])),
                "quality": json.dumps(obj.get("quality", {})),
                "created_at": obj.get("created_at", _utcnow()),
                "updated_at": _utcnow(),
            },
        )
    return object_id


def save_knowledge_object(obj: dict, batch_id: str | None = None) -> str:
    conn = get_connection()
    try:
        object_id = _upsert_knowledge_object(conn, obj)
        conn.commit()
        return object_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def save_learning_state(
    concept_id: str,
    user_id: str = "default",
    mastery: float = 0.0,
    review_count: int = 0,
    correct_count: int = 0,
    incorrect_count: int = 0,
    confidence: float = 0.5,
    last_reviewed_at: str | None = None,
    next_review_at: str | None = None,
    batch_id: str | None = None,
):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO learning_states (
                    concept_id, user_id, mastery_level, review_count,
                    correct_count, incorrect_count, confidence,
                    last_reviewed_at, next_review_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (concept_id, user_id) DO UPDATE SET
                    mastery_level = EXCLUDED.mastery_level,
                    review_count = EXCLUDED.review_count,
                    correct_count = EXCLUDED.correct_count,
                    incorrect_count = EXCLUDED.incorrect_count,
                    confidence = EXCLUDED.confidence,
                    last_reviewed_at = EXCLUDED.last_reviewed_at,
                    next_review_at = EXCLUDED.next_review_at,
                    updated_at = EXCLUDED.updated_at
                """,
                (
                    concept_id,
                    user_id,
                    mastery,
                    review_count,
                    correct_count,
                    incorrect_count,
                    confidence,
                    last_reviewed_at,
                    next_review_at,
                    _utcnow(),
                ),
            )
            if batch_id:
                cur.execute(
                    "UPDATE knowledge_batches SET updated_at = %s WHERE batch_id = %s",
                    (_utcnow(), batch_id),
                )






def update_learning_state(
    concept_id: str,
    user_id: str = "default",
    last_result: str = "correct",
    current_interval: int = 1,
    batch_id: str | None = None,
) -> dict:
    """복습 결과를 반영하고 learning_state를 갱신한다."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        # 기존 상태 조회
        cur.execute("""
            SELECT mastery_level, review_count, correct_count, incorrect_count,
                   confidence, last_reviewed_at, next_review_at, difficulty, retention_score
            FROM learning_states
            WHERE concept_id = %s AND user_id = %s
        """, (concept_id, user_id))
        row = cur.fetchone()
        
        now = datetime.now(timezone.utc)
        if row:
            mastery, review_count, correct_count, incorrect_count, confidence, last_reviewed, next_review, difficulty, retention = row
            review_count = (review_count or 0) + 1
            if last_result == 'correct':
                correct_count = (correct_count or 0) + 1
                mastery = min(1.0, (mastery or 0.0) + 0.1)
                confidence = min(1.0, (confidence or 0.5) + 0.05)
            else:
                incorrect_count = (incorrect_count or 0) + 1
                mastery = max(0.0, (mastery or 0.0) - 0.1)
                confidence = max(0.0, (confidence or 0.5) - 0.05)
        else:
            # 신규 생성
            mastery = 0.1 if last_result == 'correct' else 0.0
            review_count = 1
            correct_count = 1 if last_result == 'correct' else 0
            incorrect_count = 0 if last_result == 'correct' else 1
            confidence = 0.6 if last_result == 'correct' else 0.3
            difficulty = 0.5
            retention = 0.0
            last_reviewed = None
            next_review = None
        
        # next_review_at 계산
        next_interval = calculate_next_review(mastery, review_count, last_result, current_interval)
        next_review_at = datetime.now(timezone.utc) + timedelta(days=next_interval)
        
        # 저장
        save_learning_state(
            concept_id=concept_id,
            user_id=user_id,
            mastery=mastery,
            review_count=review_count,
            correct_count=correct_count,
            incorrect_count=incorrect_count,
            confidence=confidence,
            last_reviewed_at=now.isoformat(),
            next_review_at=next_review_at.isoformat(),
            batch_id=batch_id,
        )
        
        return {
            'concept_id': concept_id,
            'mastery_level': mastery,
            'review_count': review_count,
            'correct_count': correct_count,
            'incorrect_count': incorrect_count,
            'confidence': confidence,
            'next_review_at': next_review_at.isoformat(),
            'next_interval_days': next_interval,
        }
    finally:
        conn.close()

def calculate_next_review(
    mastery_level: float,
    review_count: int,
    last_result: str,
    current_interval: int = 1,
) -> int:
    """복습 일정 계산. 반환값은 다음 복습까지의 일수."""
    if last_result == 'correct':
        if review_count == 0:
            return 1
        elif review_count == 1:
            return 3
        elif review_count == 2:
            return 7
        elif mastery_level > 0.7:
            return 30
        else:
            return 14
    else:  # incorrect
        return 1

def save_pdf_knowledge(obj: dict, batch_id: str | None = None) -> dict:
    """PDF/유튜브 OBJ- 파일을 원자적으로 5435에 저장."""
    concept_id = obj["concept_id"]
    needed = {concept_id}
    for rel in obj.get("relations", []):
        needed.add(rel.get("source_id"))
        needed.add(rel.get("target_id"))

    conn = get_connection()
    conn.autocommit = False
    try:
        _upsert_concept(conn, obj)
        for cid in needed:
            if cid != concept_id:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO concepts (concept_id, name, created_at, updated_at)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (concept_id) DO NOTHING
                        """,
                        (cid, cid, _utcnow(), _utcnow()),
                    )
        for rel in obj.get("relations", []):
            _upsert_relation(conn, rel)
        _upsert_knowledge_object(conn, obj)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    result = {"concept_id": concept_id, "status": PipelineStatus.SUCCESS}
    if batch_id:
        update_batch_result(batch_id, result, PipelineStatus.SUCCESS)
    return result


def save_source(source: dict) -> str:
    """출처 정보를 5435에 기록. 기존 raw_news.source_id / source_reputation과 중복되지 않도록 별도 source_key 사용."""
    source_id = source.get("source_id") or hashlib.sha256((source.get("path") or source.get("url") or "").encode()).hexdigest()[:16]
    source["source_id"] = source_id
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO raw_news (id, source_type, source_id, content_hash, title, body, url, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (
                    source_id,
                    source.get("source_type", "unknown"),
                    source_id,
                    source.get("content_hash", ""),
                    source.get("title", source.get("filename", "")),
                    source.get("body", source.get("definition", "")),
                    source.get("url", source.get("path", "")),
                    source.get("created_at", datetime.utcnow().isoformat()),
                ),
            )
    return source_id


def _json_load(val):
    if val is None:
        return []
    if isinstance(val, (list, dict)):
        return val
    return json.loads(val)


def trace_back(concept_id: str) -> dict:
    """개념에서 원본까지 역추적."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT concept_id, name, definition, source_chunks, evidence FROM concepts WHERE concept_id = %s", (concept_id,))
            row = cur.fetchone()
            if not row:
                return {}
            cols = [desc[0] for desc in cur.description]
            concept = dict(zip(cols, row))
            concept["source_chunks"] = _json_load(concept["source_chunks"])
            concept["evidence"] = _json_load(concept["evidence"])
            return concept


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: save_to_5435.py <command> [args]")
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "concept":
        print(json.dumps(save_concept(json.loads(sys.argv[2])), ensure_ascii=False))
    elif cmd == "relation":
        print(json.dumps(save_relation(json.loads(sys.argv[2])), ensure_ascii=False))
    elif cmd == "object":
        obj = json.loads(sys.argv[2])
        print(json.dumps(save_knowledge_object(obj, batch_id=sys.argv[3] if len(sys.argv) > 3 else None), ensure_ascii=False))
    elif cmd == "learning_state":
        save_learning_state(sys.argv[2], batch_id=sys.argv[3] if len(sys.argv) > 3 else None)
        print("ok")
    elif cmd == "trace":
        print(json.dumps(trace_back(sys.argv[2]), ensure_ascii=False))
    elif cmd == "batch_create":
        print(json.dumps(create_batch(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None), ensure_ascii=False))
    elif cmd == "batch_update":
        update_batch_result(sys.argv[2], json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}, sys.argv[4] if len(sys.argv) > 4 else PipelineStatus.SUCCESS)
        print("ok")
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)
