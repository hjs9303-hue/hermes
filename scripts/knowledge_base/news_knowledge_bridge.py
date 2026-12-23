#!/usr/bin/env python3
"""
news_knowledge_bridge.py
목적: 5434 events → 5435 concepts/knowledge_objects/relations 지식화 브리지.
저장 계약: save_to_5435.py의 UPSERT 함수를 재사용한다.
중복 방지: concept_id/object_id/relation_id는 내용 기반 해시.
기존 개념 재사용: _find_existing_concept_id로 정규화된 개념명 검색.
개인정보: 5435 승격 차단, 5434 원본 보존.
관계: concept→object는 knowledge_objects.concept_id로 연결, concept↔concept만 relations 사용.
"""

import os
import json
import hashlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import create_engine, text

logger = logging.getLogger("NewsKnowledgeBridge")

# 5434 접속정보: 공통 로더 사용
import os as _os_lb, sys as _sys_lb
if _os_lb.getenv('LIBS_SYSPATH_V1', '1') != '0' and '/home/fred9303/.hermes' not in _sys_lb.path:
    _sys_lb.path.insert(0, '/home/fred9303/.hermes')
from libs.core.db_config import get_operational_db_config, normalize_source  # noqa: E402
from libs.core.news_hardening import enrich_entities  # noqa: E402
from libs.core.pipeline_status import PipelineStatus
_OPERATIONAL_DB_CONFIG = get_operational_db_config()
from urllib.parse import quote_plus
HERMES_DB_URL = f"postgresql://{_OPERATIONAL_DB_CONFIG['user']}:{quote_plus(_OPERATIONAL_DB_CONFIG['password'])}@{_OPERATIONAL_DB_CONFIG['host']}:{_OPERATIONAL_DB_CONFIG['port']}/{_OPERATIONAL_DB_CONFIG['dbname']}"
if not os.environ.get("DATABASE_URL"):
    os.environ["DATABASE_URL"] = HERMES_DB_URL

# save_to_5435.py의 UPSERT 함수를 재사용
BRIDGE_DIR = Path(__file__).resolve().parent
HERMES_HOME = BRIDGE_DIR.parent.parent
SAVE_MODULE_PATH = HERMES_HOME / "scripts" / "knowledge_base" / "save_to_5435.py"
ASSET_MAPPER_PATH = HERMES_HOME / "libs" / "core" / "asset_mapper.py"

# 모듈/엔진 캐시
_save_module = None
_5434_engine = None
_asset_mapper = None


def _get_save_module():
    global _save_module
    if _save_module is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("save_to_5435", SAVE_MODULE_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _save_module = mod
    return _save_module


def _get_5434_engine():
    global _5434_engine
    if _5434_engine is None:
        _5434_engine = create_engine(HERMES_DB_URL, pool_pre_ping=True, pool_size=5, max_overflow=0)
    return _5434_engine


def _get_asset_mapper():
    global _asset_mapper
    if _asset_mapper is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("asset_mapper", ASSET_MAPPER_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _asset_mapper = mod.AssetMapper()
    return _asset_mapper


def fetch_event(raw_news_id: str) -> dict | None:
    """5434 events에서 source_id=raw_news_id인 레코드 1건을 조회한다."""
    engine = _get_5434_engine()
    with engine.connect() as conn:
        row = conn.execute(
            text("""
                SELECT e.id, e.source_id AS event_source_id, category, event_type, sentiment, confidence,
                       summary, raw_text, processing_version, timestamp, primary_tickers,
                       decision_log, r.url, r.source_id AS source_message_id, r.title
                FROM events e
                LEFT JOIN raw_news r ON r.id::text = e.source_id::text
                WHERE e.source_id::text = :sid
                ORDER BY e.timestamp DESC
                LIMIT 1
            """),
            {"sid": str(raw_news_id)}
        ).fetchone()
    if not row:
        return None
    decision_log = row.decision_log if isinstance(row.decision_log, dict) else {}
    if isinstance(row.decision_log, str):
        try:
            decision_log = json.loads(row.decision_log)
        except (TypeError, json.JSONDecodeError):
            decision_log = {}
    return {
        "event_id": str(row.id),
        "raw_news_id": str(row.event_source_id),
        "category": row.category,
        "event_type": row.event_type,
        "sentiment": float(row.sentiment) if row.sentiment is not None else 0.0,
        "confidence": float(row.confidence) if row.confidence is not None else 0.5,
        "summary": row.summary or "",
        "raw_text": row.raw_text or "",
        "processing_version": row.processing_version or "llm-v1.0",
        "created_at": row.timestamp.isoformat() if row.timestamp else datetime.now(timezone.utc).isoformat(),
        "primary_tickers": row.primary_tickers or [],
        "entities": enrich_entities(
            f"{row.title or ''}\n{row.raw_text or ''}",
            decision_log.get("entities", []) if isinstance(decision_log, dict) else [],
        ),
        "source_url": row.url,
        "source_message_id": str(row.source_message_id) if row.source_message_id is not None else None,
        "source_title": row.title or "",
    }


# 개인정보 차단 패턴: 실제 개인정보만 대상
_PERSONAL_PATTERNS = [
    re.compile(r'\b\d{3}-\d{3,4}-\d{4}\b'),  # 전화번호
    re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'),  # 이메일
    re.compile(r'\b\d{6}-\d{7}\b'),  # 주민등록번호
    re.compile(r'[가-힣]+(시|도|군|구|읍|동)(?=\s*\d)'),  # 주소 패턴 (읍/동 등 + 숫자)
    re.compile(r'\b(비밀번호|주민등록번호|여권|운전면허|계좌|카드번호|주민번호|password|passwd|pwd)\b', re.IGNORECASE),
]

# 개인정보 차단 예외: 공적 인물/공적 활동 키워드
_PUBLIC_FIGURES = [
    '대통령', '장관', '의원', '총리', '부통령', '국방장관', '재무장관', '외무장관',
    '국가안보보좌관', '대사', '시진핑', '바이든', '트럼프', '푸틴',
    '베네수엘라', '이란', '러시아', '우크라이나', '미국', '중국', '일본', '유럽',
    'NATO', 'UN', 'WHO', 'IMF', 'World Bank'
]
_PUBLIC_ACTIVITY_KEYWORDS = [
    '정상회담', '협상', '제재', '정책', '발표', '성명', '회의', '방문', '외교', '무역',
    '경제', '안보', '군사', '작전', '훈련', '협정', '조약', '선언', '구호', '지원',
    '대응', '성과', '결정', '합의'
]


def _contains_personal_info(text: str) -> bool:
    if not text:
        return False
    has_public_figure = any(kw in text for kw in _PUBLIC_FIGURES)
    has_public_activity = any(kw in text for kw in _PUBLIC_ACTIVITY_KEYWORDS)
    if has_public_figure and has_public_activity:
        return False
    for pattern in _PERSONAL_PATTERNS:
        if pattern.search(text):
            return True
    return False


def _is_community_spam(title: str) -> bool:
    """5434 raw_news title이 community spam인지 판단."""
    if not title:
        return False
    # 공지/가이드/잡담/광고성 telegram community 메시지
    patterns = [
        r'⚡+',
        r'⛔.*필독',
        r'코봉',
        r'리마인드\s*\d+',
        r'중간\s*브리핑',
        r'중간\s*정합성',
        r'실시간\s*대응',
        r'감사를\s*매일\s*받는',
    ]
    for p in patterns:
        if re.search(p, title, re.IGNORECASE):
            return True
    return False


def _normalize_concept_name(text: str, primary_tickers=None) -> str:
    """event.summary를 장기 재사용 가능한 개념명으로 정규화.
    핵심: primary_tickers(심볼)가 있으면 접두사로 사용해 표현 차이로 인한
    concept 분산을 줄이고, 8단어 제한은 ticker 포함해 적용한다.
    """
    if not text:
        return "UNKNOWN"
    text = text.replace('\n', ' ').replace('\r', ' ').strip()
    text = re.sub(r'https?://\S+', '', text)
    # stable prefix from primary_tickers
    ticker_prefix = ""
    if primary_tickers:
        tickers = [t for t in primary_tickers if t and str(t).strip()]
        if tickers:
            ticker_prefix = str(tickers[0]).strip() + " "
    # keep alphanumeric/korean/punctuation only
    text = re.sub(r'[^\w\s가-힣,./-]', '', text).strip()
    # remove english stopwords
    text = re.sub(
        r'\b(approximately|about|around|reportedly|said|stated|announced|plans|to|investing|into|secure|dominance|in|the|is|are|was|were|will|would|could|should|may|might|can|shall|has|have|had|does|do|did|not|no|yes|a|an|this|that|these|those|what|which|who|when|where|why|how|for|with|by|from|on|at|as|into|through|during|before|after|above|below|between|out|off|over|under|again|further|then|once|here|there|all|each|every|both|few|more|most|other|some|such|nor|not|only|own|same|so|than|too|very|just|because|but|and|or|if|while|about|up|down)\b',
        '', text, flags=re.IGNORECASE
    )
    # remove korean particles/auxiliaries
    text = re.sub(
        r'(이라고|입니다|했다|한다|있다|없다|됩니다|하였다|하고|하며|에서|으로|는|은|이|가|을|를|의|에|와|과|도|만|부터|까지|처럼|같이|것|수|등|및)\b',
        '', text
    )
    text = re.sub(r'\s+', ' ', text).strip()
    text = re.sub(r'^\s*[,.]*\s*', '', text).strip()
    text = re.sub(r'\s*[,.]*\s*$', '', text).strip()
    # prepend ticker prefix and apply length limit
    combined = (ticker_prefix + text).strip()
    words = combined.split()
    if len(words) > 8:
        # keep ticker prefix words + remaining up to 8 total
        prefix_words = ticker_prefix.split() if ticker_prefix else []
        remaining = 8 - len(prefix_words)
        if remaining > 0:
            combined = ' '.join(prefix_words + words[len(prefix_words):len(prefix_words)+remaining])
        else:
            combined = ' '.join(prefix_words[:8])
    return combined if combined else "UNKNOWN"


def _extract_facts(event: dict) -> list:
    """event에서 검증 가능한 사실 객체를 추출."""
    facts = []
    raw_text = event.get('raw_text', '') or event.get('summary', '') or ''
    numbers = re.findall(r'\b\d{1,3}(?:,\d{3})*(?:\.\d+)?%?\b|\d{4,}(?=[조억만원%]|\s|$)', raw_text)
    for n in numbers[:5]:
        facts.append({'name': n, 'type': 'number'})
    entities = event.get('entities', [])
    if isinstance(entities, list):
        for ent in entities[:10]:
            if isinstance(ent, dict):
                facts.append({'name': ent.get('text', ''), 'type': ent.get('type', 'entity')})
            elif isinstance(ent, str):
                facts.append({'name': ent, 'type': 'entity'})
    return facts[:10]


def _find_existing_concept_id(concept_name: str, domain: str | None = None) -> str | None:
    """정규화된 concept_name으로 기존 concept을 검색하여 concept_id를 반환한다."""
    save = _get_save_module()
    conn = save.get_connection()
    try:
        cur = conn.cursor()
        if domain:
            cur.execute(
                """
                    SELECT concept_id FROM concepts
                    WHERE name = %s
                      AND domain = %s
                    LIMIT 1
                """,
                (concept_name, domain),
            )
        else:
            cur.execute(
                """
                    SELECT concept_id FROM concepts
                    WHERE name = %s
                    LIMIT 1
                """,
                (concept_name,),
            )
        row = cur.fetchone()
    finally:
        conn.close()
    return str(row[0]) if row else None


def _build_entity_links(event: dict, event_concept_id: str, raw_news_id: str, save) -> list[dict]:
    """Create reusable entity concepts and event→entity relation records."""
    entities = event.get("entities", []) or []
    links = []
    for entity in entities[:20]:
        if not isinstance(entity, dict):
            continue
        name = re.sub(r"\s+", " ", str(entity.get("name", "")).strip())[:180]
        if len(name) < 2:
            continue
        entity_type = str(entity.get("type", "entity")).strip() or "entity"
        context = str(entity.get("context", "")).strip()[:400]
        entity_id = save.concept_id_from(name, domain="news", concept_type="knowledge_concept")
        source_chunk = {
            "document_id": str(raw_news_id),
            "chunk_id": f"event-{event['event_id']}-entity-{hashlib.sha256(name.encode()).hexdigest()[:12]}",
            "source_type": "news",
            "source_id": str(raw_news_id),
            "event_id": event["event_id"],
            "text": context or event.get("summary", "")[:300],
            "source_url": event.get("source_url"),
            "source_message_id": event.get("source_message_id"),
            "created_at": event["created_at"],
        }
        entity_concept = {
            "concept_id": entity_id,
            "name": name,
            "definition": context or f"뉴스에서 확인된 {entity_type} 엔티티",
            "domain": "news",
            "type": "knowledge_concept",
            "aliases": [entity_type],
            "tags": ["news", "entity", entity_type],
            "source_chunks": [source_chunk],
            "evidence": [{
                "source_document": str(raw_news_id),
                "source_type": "news",
                "claim_id": source_chunk["chunk_id"],
                "text": source_chunk["text"],
                "source_url": event.get("source_url"),
                "source_message_id": event.get("source_message_id"),
                "confidence": float(entity.get("confidence", event.get("confidence", 0.5)) or 0.5),
                "created_at": event["created_at"],
            }],
            "relations": [],
            "quality": {"confidence": event.get("confidence", 0.5), "source": normalize_source("news_consumer_v2")},
            "source_type": "news",
            "current_status": "운영",
            "created_at": event["created_at"],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        try:
            save.save_concept(entity_concept)
            # An event may name itself as an entity after normalization.  A
            # self-reference is not knowledge and is rejected by the 5435
            # relation contract, so omit it before persistence.
            if entity_id == event_concept_id:
                logger.info("skip self-referencing entity link name=%s", name)
                continue
            conf = float(entity.get("confidence", event.get("confidence", 0.5)) or 0.5)
            status = "confirmed" if conf >= 0.75 else "candidate"
            links.append({
                "relation_id": save.relation_id_from(event_concept_id, entity_id, "references"),
                "source_id": event_concept_id,
                "target_id": entity_id,
                "relation_type": "references",
                "confidence": conf,
                "evidence": entity_concept["evidence"],
                "source": "news",
                "status": status,
                "reasons": [f"entity:{entity_type}"],
                "created_at": event["created_at"],
            })
        except Exception as exc:
            logger.warning(f"entity concept/link skipped name={name}: {exc}")
    return links


def save_event_to_5435(raw_news_id: str, batch_id: str | None = None) -> dict:
    # 0. 뉴스 선별: community spam 필터링
    from sqlalchemy import text as _text
    engine_5434 = _get_5434_engine()
    with engine_5434.connect() as conn:
        title_row = conn.execute(
            _text("SELECT title FROM raw_news WHERE id = :id"),
            {"id": str(raw_news_id)}
        ).fetchone()
    if title_row and _is_community_spam(title_row[0]):
        logger.info(f"community_spam skipped: {raw_news_id}")
        return {"status": "SKIP", "reason": "community_spam"}

    # 0.5 event_id 기반 중복 실행 방지: 이미 지식화된 event는 재생성하지 않는다
    save = _get_save_module()
    from libs.core.ssot_loader import get_ssot_loader
    ssot = get_ssot_loader()
    canonical_news = next(iter(ssot.get_canonical_source_types() & {'news'})) if ssot.get_canonical_source_types() & {'news'} else 'news'
    
    event_for_dup = fetch_event(raw_news_id)
    if event_for_dup:
        dup_conn = save.get_connection()
        try:
            dup_cur = dup_conn.cursor()
            dup_cur.execute(
                "SELECT concept_id FROM concepts WHERE source_type=%s AND source_chunks @> %s LIMIT 1",
                (canonical_news, json.dumps([{"event_id": event_for_dup["event_id"]}])),
            )
            dup_row = dup_cur.fetchone()
        finally:
            dup_conn.close()
        if dup_row:
            existing_concept_id = str(dup_row[0])
            entity_links = _build_entity_links(event_for_dup, existing_concept_id, raw_news_id, save)
            if entity_links:
                try:
                    for relation in entity_links:
                        save.save_relation(relation)
                    logger.info(f"news→5435 entity links synced: event={event_for_dup['event_id']} count={len(entity_links)}")
                except Exception as exc:
                    logger.warning(f"news→5435 entity link sync failed: {exc}")
            logger.info(
                f"news→5435 already_exists: event={event_for_dup['event_id']} concept={existing_concept_id}"
            )
            if batch_id:
                try:
                    update_batch_result(
                        batch_id,
                        {"status": "already_exists", "event_id": event_for_dup["event_id"], "concept_id": existing_concept_id},
                        BATCH_STATUS[PipelineStatus.SUCCESS],
                    )
                except Exception:
                    pass
            return {
                "status": "already_exists",
                "event_id": event_for_dup["event_id"],
                "raw_news_id": raw_news_id,
                "concept_id": existing_concept_id,
                "object_ids": [],
                "relation_ids": [],
                "batch_id": batch_id,
            }
    """
    5434 events 1건을 5435 지식 정본에 저장한다.
    기존 concept 재사용을 우선하며, 개인정보는 승격 차단한다.
    저장 이력은 knowledge_batches에 기록하여 재처리 가능하게 한다.

    Returns:
        dict: {event_id, concept_id, object_ids, relation_ids, status, batch_id?}
    """
    save = _get_save_module()
    concept_id_from = save.concept_id_from
    object_id_from = save.object_id_from
    create_batch = save.create_batch
    update_batch_result = save.update_batch_result
    BATCH_STATUS = save.BATCH_STATUS
    batch = create_batch("news_event", str(raw_news_id), batch_id=batch_id)
    batch_id = batch.get("batch_id") if isinstance(batch, dict) else None

    # 1. 5434 events 조회
    event = fetch_event(raw_news_id)
    if event is None:
        logger.warning(f"event not found in 5434 for raw_news_id={raw_news_id}")
        if batch_id:
            try:
                update_batch_result(batch_id, {"status": "not_found", "raw_news_id": str(raw_news_id)}, BATCH_STATUS[PipelineStatus.FAILED])
            except Exception:
                pass
        return {"status": "not_found", "raw_news_id": raw_news_id}

    summary = event.get("summary", "") or ""
    raw_text = event.get("raw_text", "") or ""

    # 2. 개인정보 차단
    if _contains_personal_info(summary) or _contains_personal_info(raw_text):
        logger.info(f"news→5435 skipped: personal_info detected for event={event.get('event_id')}")
        if batch_id:
            try:
                update_batch_result(batch_id, {"status": "skipped_personal_info", "event_id": event.get("event_id")}, BATCH_STATUS[PipelineStatus.FAILED])
            except Exception:
                pass
        return {"status": "skipped_personal_info", "raw_news_id": raw_news_id}

    # 3. concept_name 정규화: primary_tickers를 안정적 접두사로 사용하고,
    #    summary 정규화와 합쳐 8단어로 제한한다.
    primary_tickers = event.get("primary_tickers", [])
    ticker_tokens = [str(t).strip() for t in primary_tickers if t and str(t).strip()]
    ticker_prefix = ' '.join(ticker_tokens[:2]) + ' ' if ticker_tokens else ''
    raw_concept = _normalize_concept_name(summary)
    if raw_concept == "UNKNOWN" or not raw_concept:
        concept_name = (ticker_prefix + "news event").strip()
    else:
        combined = (ticker_prefix + raw_concept).strip()
        words = combined.split()
        if len(words) > 8:
            concept_name = ' '.join(words[:8])
        else:
            concept_name = combined
    if not concept_name or len(concept_name.strip()) < 2:
        logger.warning(f"news→5435 skipped: empty/near-empty concept_name for event={event.get('event_id')}")
        if batch_id:
            try:
                update_batch_result(batch_id, {"status": "skipped_empty_concept", "event_id": event.get("event_id")}, BATCH_STATUS[PipelineStatus.FAILED])
            except Exception:
                pass
        return {"status": "skipped_empty_concept", "raw_news_id": raw_news_id}

    # 3.1 URL-only 뉴스: 본문이 없으면 의미 있는 concept 생성이 불가능하므로 스킵
    raw_text = event.get("raw_text", "") or ""
    summary_text = event.get("summary", "") or ""
    if (not raw_text.strip() or raw_text.strip().startswith("http")) and (not summary_text.strip() or summary_text.strip().startswith("http")):
        logger.warning(f"news→5435 skipped: url_only content for event={event.get('event_id')}")
        if batch_id:
            try:
                update_batch_result(batch_id, {"status": "skipped_url_only", "event_id": event.get("event_id")}, BATCH_STATUS[PipelineStatus.FAILED])
            except Exception:
                pass
        return {"status": "skipped_url_only", "raw_news_id": raw_news_id}

    concept_def = summary[:500]

    # 3.5 사실 추출 전 concept_name 유효성 검증
    facts = _extract_facts(event)
    if not facts and (not concept_name or len(concept_name.strip()) < 3):
        logger.warning(f"news→5435 skipped: empty concept_name and no facts for event={event.get('event_id')}")
        if batch_id:
            try:
                update_batch_result(batch_id, {"status": "skipped_empty_concept", "event_id": event.get("event_id")}, BATCH_STATUS[PipelineStatus.FAILED])
            except Exception:
                pass
        return {"status": "skipped_empty_concept", "raw_news_id": raw_news_id}

    # 4. concept_id는 저장부가 최종 결정한다.
    concept_id = concept_id_from(concept_name, domain='news', concept_type='news_event')

    concept = {
        "concept_id": concept_id,
        "name": concept_name,  # 이미 8단어로 제한됨
        "definition": concept_def,
        "domain": "news",
        "type": "event_concept",
        "aliases": [event.get("event_type", ""), event.get("category", "")],
        "tags": ["news", event.get("source_type", "RSS"), event.get("event_type", "")],
        "source_chunks": [
            {
                "document_id": str(raw_news_id),
                "chunk_id": f"event-{event['event_id']}",
                "source_type": canonical_news,
                "source_id": str(raw_news_id),
                "event_id": event["event_id"],
                "text": summary[:500],
                "source_url": event.get("source_url"),
                "source_message_id": event.get("source_message_id"),
                "created_at": event["created_at"],
            }
        ],
        "evidence": [
            {
                "source_document": str(raw_news_id),
                "source_type": canonical_news,
                "claim_id": f"event-{event['event_id']}",
                "text": summary[:300],
                "source_url": event.get("source_url"),
                "source_message_id": event.get("source_message_id"),
                "confidence": event.get("confidence", 0.5),
                "created_at": event["created_at"],
            }
        ],
        "relations": [],
        "quality": {"confidence": event.get("confidence", 0.5), "source": normalize_source("news_consumer_v2")},
        "source_type": "news",
        "current_status": "운영",
        "created_at": event["created_at"],
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }

    # 5. knowledge_object: 사실만 저장 (concept.name 중복 금지)
    facts = _extract_facts(event)
    objects_to_save = []
    for fact in facts:
        object_id = object_id_from(concept_id + ':' + fact['name'])
        knowledge_object = {
            "object_id": object_id,
            "concept_id": concept_id,
            "name": fact['name'],
            "definition": fact['name'],
            "domain": "news",
            "type": "knowledge_concept",
            "aliases": [],
            "tags": ["news", event.get("event_type", ""), fact['type']],
            "source_type": "news",
            "source_chunks": concept["source_chunks"],
            "evidence": concept["evidence"],
            "relations": [],
            "quality": {"confidence": event.get("confidence", 0.5), "source": normalize_source("news_consumer_v2")},
            "created_at": event["created_at"],
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        objects_to_save.append(knowledge_object)

    # 6. relations: concept → object는 knowledge_objects.concept_id로 연결
    #    concept → concept (causes/affects/related/references)는 의미 확인 시에만 생성
    relations_to_save = []

    # 6.5 뉴스 자산 연결: primary_tickers가 있으면 asset_mapper로 정규화하고
    #    5435에 기존 자산 concept이 있을 때만 analyzes_asset 관계를 생성한다.
    primary_tickers = event.get("primary_tickers", []) or []
    if primary_tickers:
        mapper = _get_asset_mapper()
        for raw_ticker in primary_tickers:
            if not isinstance(raw_ticker, str) or not raw_ticker.strip():
                continue
            normalized = mapper.normalize(raw_ticker.strip())
            if not normalized:
                continue
            asset_concept_id = save.concept_id_from(normalized)
            if asset_concept_id == concept_id:
                logger.info(
                    "news raw_news_id=%s: skip self-referencing asset link %s",
                    raw_news_id, raw_ticker,
                )
                continue
            conn_check = save.get_connection()
            try:
                cur = conn_check.cursor()
                cur.execute('SELECT 1 FROM concepts WHERE concept_id = %s', (asset_concept_id,))
                if cur.fetchone():
                    asset_rel_id = save.relation_id_from(concept_id, asset_concept_id, 'analyzes_asset')
                    rel_conf = float(event.get('confidence', 0.5) or 0.5)
                    rel_status = 'confirmed' if rel_conf >= 0.75 else 'candidate'
                    relations_to_save.append({
                        'relation_id': asset_rel_id,
                        'source_id': concept_id,
                        'target_id': asset_concept_id,
                        'relation_type': 'analyzes_asset',
                        'confidence': rel_conf,
                        'evidence': concept['evidence'],
                        # 5435 relations.source의 정본 허용값을 사용한다.
                        # 브리지 식별은 relation_type/source_chunks로 보존한다.
                        'source': 'news',
                        'status': rel_status,
                        'reasons': [f'primary_ticker:{raw_ticker}'],
                        'created_at': event['created_at'],
                    })
                else:
                    logger.info(f'news raw_news_id={raw_news_id}: asset concept {asset_concept_id} not found in 5435, skip asset linking')
            finally:
                conn_check.close()

    # 6.6 명시적 기업·기관·기술·프로젝트 엔티티를 독립 개념으로 만들고
    #     사건 개념과 references 관계로 연결한다.
    relations_to_save.extend(_build_entity_links(event, concept_id, raw_news_id, save))

    # 7. 5435에 원자적으로 저장
    try:
        conn = save.get_connection()
        conn.autocommit = False
        try:
            save.save_concept(concept)
            for obj in objects_to_save:
                save._upsert_knowledge_object(conn, obj)
            for rel in relations_to_save:
                save._upsert_relation(conn, rel)
            conn.commit()
            saved_concept_id = concept["concept_id"]
            saved_object_ids = [o["object_id"] for o in objects_to_save]
            saved_relation_ids = [r["relation_id"] for r in relations_to_save]
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        logger.info(
            f"news→5435 saved: event={event['event_id']} concept={saved_concept_id} "
            f"objects={len(saved_object_ids)} relations={len(saved_relation_ids)}"
        )

        result = {
            "status": PipelineStatus.SUCCESS,
            "event_id": event["event_id"],
            "raw_news_id": raw_news_id,
            "concept_id": saved_concept_id,
            "object_ids": saved_object_ids,
            "relation_ids": saved_relation_ids,
            "batch_id": batch_id,
        }
        if batch_id:
            try:
                update_batch_result(batch_id, {"status": "saved", "concept_id": saved_concept_id, "object_count": len(saved_object_ids)}, BATCH_STATUS[PipelineStatus.SUCCESS])
            except Exception:
                pass
        return result

    except Exception as e:
        logger.error(f"news→5435 save failed for event={event['event_id']}: {e}")
        error_msg = str(e)
        if batch_id:
            try:
                update_batch_result(batch_id, {"status": "error", "error": error_msg, "event_id": event.get("event_id")}, BATCH_STATUS[PipelineStatus.FAILED])
            except Exception:
                pass
        return {
            "status": "error",
            "event_id": event["event_id"],
            "raw_news_id": raw_news_id,
            "error": error_msg,
            "batch_id": batch_id,
        }
    finally:
        # PROCESSING 잔여 방지: 성공/실패와 무관하게 배치 상태를 확정
        if batch_id:
            try:
                with save.get_connection() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "UPDATE knowledge_batches SET status='done', updated_at=%s WHERE batch_id=%s AND status='PROCESSING'",
                            (save._utcnow_iso(), batch_id),
                        )
            except Exception:
                pass
