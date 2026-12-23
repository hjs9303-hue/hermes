"""Book understanding document -> existing 5435 knowledge payloads.

This module deliberately does not introduce book-specific knowledge types.
Books are source containers; reusable concepts and learning material use the
existing 5435 canonical types and must be persisted through save_to_5435.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Any


SOURCE_TIERS = {
    "A": "실제 원문 확인",
    "B": "공식 자료·부분 원문 확인",
    "C": "신뢰도 높은 2차 자료 교차확인",
    "D": "Hermes 해석·추론",
}


@dataclass(frozen=True)
class BookKnowledgePayload:
    source_id: str
    source_tier: str
    concepts: tuple[dict[str, Any], ...]
    educational_materials: tuple[dict[str, Any], ...]
    claim_relations: tuple[dict[str, Any], ...] = ()


def _stable_id(prefix: str, source_id: str, name: str) -> str:
    digest = sha256(f"{source_id}:{name.casefold()}".encode("utf-8")).hexdigest()[:16]
    return f"{prefix}-{digest}"


def _clean_list(value: Any, limit: int = 15) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value[:limit] if str(item).strip()]


def _concept_terms(sections: dict[str, Any]) -> list[str]:
    """Return display terms from either legacy strings or rich concept cards."""
    raw = sections.get("concept_dictionary")
    if not isinstance(raw, list):
        return []
    terms: list[str] = []
    for item in raw[:15]:
        if isinstance(item, dict):
            value = str(item.get("term") or "").strip()
        else:
            value = str(item).strip()
        if value:
            terms.append(value)
    return terms


def _relation_type(value: Any) -> str:
    """Map the report's Korean relation vocabulary to the 5435 enum."""
    return {
        "원인": "derived_from", "결과": "resulted_in", "전제": "prerequisite",
        "보완": "expands", "반론": "contradicts", "사례": "example_of",
        "예외": "contradicts", "비교": "related", "적용": "explains",
    }.get(str(value or "").strip(), "related")


def _existing_book_concept_id(store: Any, conn: Any, concept: dict[str, Any]) -> str | None:
    """Resolve a prior concept by semantic name or the book's stable slot ID.

    A regenerated claim may be worded differently, so exact-name matching
    alone cannot distinguish an update from a new concept.
    """
    existing = store._find_existing_concept_id(conn, concept["name"], domain=concept.get("domain"))
    if existing:
        return existing
    stable_id = str(concept.get("concept_id") or "")
    if not stable_id:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM concepts WHERE concept_id = %s", (stable_id,))
        return stable_id if cur.fetchone() else None


def build_book_knowledge_payload(
    *,
    source_id: str,
    title: str,
    author: str = "",
    source_tier: str = "C",
    report_sections: dict[str, Any] | None = None,
) -> BookKnowledgePayload:
    """Build canonical payloads without writing to 5435.

    The caller decides when the report has passed its quality gate, then uses
    the shared save_to_5435 functions. Empty or unsupported material produces
    no concepts rather than fabricated knowledge.
    """
    source_id = source_id.strip()
    title = title.strip()
    if not source_id or not title:
        raise ValueError("source_id and title are required")
    if source_tier not in SOURCE_TIERS:
        raise ValueError(f"unsupported source tier: {source_tier}")

    sections = report_sections or {}
    # ``identity`` is deliberately independent from generated prose.  Earlier
    # versions hashed the complete concept sentence, so every rewrite of the
    # same book created a fresh 5435 concept.  Chapter number and canonical
    # report slots remain stable while their explanations can improve.
    names: list[tuple[str, str, list[str], str]] = []
    for unit in sections.get("chapter_units", []) if isinstance(sections.get("chapter_units"), list) else []:
        if not isinstance(unit, dict) or not str(unit.get("chapter_index") or "").isdigit():
            continue
        index = int(unit["chapter_index"])
        chapter_title = str(unit.get("title") or f"{index}장").strip()
        name = f"{title} · {index}장 {chapter_title}"
        teaching = [str(unit.get(field) or "").strip() for field in (
            "problem", "reasoning", "explanation", "limitations", "application", "connection",
        )]
        teaching.extend(
            str(case.get("case") or "").strip()
            for case in (unit.get("actual_cases") or []) if isinstance(case, dict)
        )
        names.append((name, "장별 학습 단위", [text for text in teaching if text], f"chapter:{index}"))
    for field, label in (
        ("themes", "핵심 주제"),
        ("frameworks", "핵심 프레임워크"),
        ("characters_or_concepts", "핵심 개념"),
        ("core_principles", "핵심 원리"),
        ("insights", "핵심 통찰"),
        ("arguments", "핵심 논지"),
        ("frameworks", "핵심 프레임워크"),
        ("context", "역사적 맥락"),
        ("practical_connections", "실생활 연결"),
    ):
        for position, item in enumerate(_clean_list(sections.get(field)), 1):
            names.append((item, label, [item], f"{field}:{position}"))
    for position, item in enumerate(_concept_terms(sections), 1):
        names.append((item, "개념 사전", [item], f"concept_dictionary:{position}"))
    for position, item in enumerate(sections.get("claims", []) if isinstance(sections.get("claims"), list) else [], 1):
        if isinstance(item, dict) and str(item.get("claim") or "").strip():
            claim = str(item["claim"]).strip()
            names.append((claim, "핵심 주장", [claim, str(item.get("reason") or "").strip()], f"claim:{position}"))
    # Relation endpoints are first-class concepts too.  Without this, a model
    # can emit a valid directed graph whose endpoint wording is not identical
    # to a dictionary term, causing every relation to disappear at persistence.
    for position, item in enumerate(sections.get("claim_relations", []) if isinstance(sections.get("claim_relations"), list) else [], 1):
        if isinstance(item, dict):
            for endpoint_name, endpoint in (("from", item.get("from")), ("to", item.get("to"))):
                value = str(endpoint or "").strip()
                if value:
                    names.append((value, "주장 관계 노드", [value], f"relation:{position}:{endpoint_name}"))

    concepts: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    seen: set[str] = set()
    for name, label, evidence_terms, identity in names:
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        concept_id = _stable_id("CON-book", source_id, identity)
        # Preserve actual teaching content even when a theme appeared before
        # its richer concept/claim card in the canonical input.
        explanations = []
        for card in sections.get("concept_dictionary", []) if isinstance(sections.get("concept_dictionary"), list) else []:
            if isinstance(card, dict) and str(card.get("term") or "").strip() == name:
                explanations.extend(str(card.get(field) or "").strip() for field in
                    ("definition", "explanation", "easy_explanation", "example", "why_it_matters"))
        for card in sections.get("claims", []) if isinstance(sections.get("claims"), list) else []:
            if isinstance(card, dict) and str(card.get("claim") or "").strip() == name:
                explanations.extend(str(card.get(field) or "").strip() for field in ("reason", "evidence", "exception"))
        teaching = list(dict.fromkeys(text for text in explanations if text))
        evidence_terms = list(dict.fromkeys([*evidence_terms, *teaching]))
        if label == "장별 학습 단위":
            definition = "\n".join(evidence_terms)
        else:
            definition = "\n".join(teaching) or f"{title}에서 다루는 {label}: {name}"
        evidence = [{
            "source_type": "book",
            "source_id": source_id,
            "source_tier": source_tier,
            "title": title,
            "author": author,
            "label": SOURCE_TIERS[source_tier],
        }]
        if label == "핵심 주장":
            claim_card = next((item for item in sections.get("claims", []) if isinstance(item, dict) and str(item.get("claim") or "").strip() == name), {})
            evidence.extend({
                "source_type": "book_evidence",
                "source_id": str(url).strip(),
                "source_tier": source_tier,
                "title": title,
            } for url in (claim_card.get("sources") or []) if str(url).strip().startswith(("http://", "https://")))
        chunks = [{"source_type": "book", "source_id": source_id, "text": term} for term in evidence_terms]
        concepts.append({
            "concept_id": concept_id,
            "name": name,
            "type": "knowledge_concept",
            "domain": "general",
            "source_type": "book",
            "source_chunks": chunks,
            "evidence": evidence,
            "definition": definition,
            "book_slot": identity,
        })
        materials.append({
            "object_id": _stable_id("EDU-book", source_id, identity),
            "concept_id": concept_id,
            "name": f"{title} · {name}",
            "definition": definition,
            "domain": "general",
            "type": "educational_material",
            "source_chunks": chunks,
            "evidence": evidence,
            "book_slot": identity,
        })

    relations = sections.get("claim_relations")
    safe_relations = tuple(item for item in relations if isinstance(item, dict)) if isinstance(relations, list) else ()
    return BookKnowledgePayload(source_id, source_tier, tuple(concepts), tuple(materials), safe_relations)


def persist_book_knowledge(payload: BookKnowledgePayload, *, user_id: str = "default") -> dict[str, Any]:
    """Persist an already validated payload through the shared 5435 gate."""
    from scripts.knowledge_base import save_to_5435 as store

    concept_ids: list[str] = []
    material_ids: list[str] = []
    matched_ids: list[str] = []
    relation_ids: list[str] = []
    asset_id = _stable_id("CON-book-asset", payload.source_id, payload.source_id)
    asset = {
        "concept_id": asset_id,
        "name": payload.source_id,
        "type": "asset",
        "domain": "general",
        "source_type": "book",
        "definition": "책 독서 이해 문서의 지식 컨테이너",
        "source_chunks": [{"source_type": "book", "source_id": payload.source_id}],
        "evidence": [{"source_type": "book", "source_id": payload.source_id, "source_tier": payload.source_tier}],
    }
    asset_id = store.save_concept(asset)
    concepts_by_name: dict[str, str] = {}
    new_concept_ids: list[str] = []
    relation_reused = 0
    for concept in payload.concepts:
        with store.get_connection() as conn:
            existing = _existing_book_concept_id(store, conn, concept)
        if existing:
            # Re-save under the canonical existing id so save_to_5435 merges
            # this book's source chunks and evidence into the long-lived
            # concept instead of recording only an asset→concept edge.
            enriched = dict(concept)
            enriched["concept_id"] = existing
            target_id = store.save_concept(enriched)
        else:
            target_id = store.save_concept(dict(concept))
        concept_ids.append(target_id)
        if existing:
            matched_ids.append(target_id)
        else:
            new_concept_ids.append(target_id)
        concepts_by_name[str(concept.get("name") or "").casefold()] = target_id
        asset_relation_id = store.relation_id_from(asset_id, target_id, "references")
        with store.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM relations WHERE relation_id = %s", (asset_relation_id,))
                asset_relation_existed = bool(cur.fetchone())
        saved_relation_id = store.save_relation({
            "relation_id": asset_relation_id,
            "source_id": asset_id,
            "target_id": target_id,
            "relation_type": "references",
            "confidence": 0.8 if existing else 0.6,
            "evidence": concept.get("evidence", []),
            # The existing 5435 relations table permits the canonical
            # provenance value "manual"; preserve book provenance in evidence
            # and reasons without widening the live DB constraint here.
            "source": "manual",
            "status": "candidate",
            "reasons": ["책 이해 문서에서 추출된 개념"],
        })
        relation_ids.append(saved_relation_id)
        relation_reused += int(asset_relation_existed)
        concept["concept_id"] = target_id
    for material in payload.educational_materials:
        material = dict(material)
        # Match the concept id selected above rather than the provisional ID.
        idx = len(material_ids)
        material["concept_id"] = concept_ids[idx]
        material_ids.append(store.save_knowledge_object(material))
    for concept_id in concept_ids:
        with store.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM learning_states WHERE concept_id = %s AND user_id = %s", (concept_id, user_id))
                already_learning = bool(cur.fetchone())
        if not already_learning:
            store.save_learning_state(concept_id, user_id=user_id, confidence=0.0)

    # The asset→concept links preserve provenance.  The report's own directed
    # claim graph is stored as distinct 5435 relations as well, so a reader can
    # query cause, prerequisite, exception and counterargument relationships.
    for item in payload.claim_relations:
        if not isinstance(item, dict):
            continue
        source = concepts_by_name.get(str(item.get("from") or "").casefold())
        target = concepts_by_name.get(str(item.get("to") or "").casefold())
        if not source or not target or source == target:
            continue
        kind = _relation_type(item.get("relation"))
        relation_id = store.relation_id_from(source, target, kind)
        with store.get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM relations WHERE relation_id = %s", (relation_id,))
                existed = bool(cur.fetchone())
        store.save_relation({
            "relation_id": relation_id, "source_id": source, "target_id": target,
            "relation_type": kind, "confidence": 0.6,
        "evidence": [{"source_type": "book", "source_id": payload.source_id,
                      "source_tier": payload.source_tier,
                      "explanation": str(item.get("explanation") or "")},
                     *[{"source_type": "book_evidence", "source_id": str(url).strip(),
                        "source_tier": payload.source_tier}
                       for url in (item.get("sources") or [])
                       if str(url).strip().startswith(("http://", "https://"))]],
            # Live 5435 keeps Book provenance in evidence. Its current source
            # constraint accepts ``manual`` for these directed graph edges.
            "source": "manual", "status": "candidate",
            "reasons": [f"책 주장 관계: {item.get('relation') or '관련'}"],
        })
        relation_ids.append(relation_id)
        relation_reused += int(existed)
    # Read back committed identities; a writer return value alone is not proof
    # that all requested learning objects survived persistence.
    with store.get_connection() as conn:
        with conn.cursor() as cur:
            for table, column, identifiers in (
                ("concepts", "concept_id", [asset_id, *concept_ids]),
                ("knowledge_objects", "object_id", material_ids),
                ("relations", "relation_id", relation_ids),
            ):
                for identifier in set(identifiers):
                    cur.execute(f"SELECT 1 FROM {table} WHERE {column} = %s", (identifier,))
                    if not cur.fetchone():
                        raise RuntimeError(f"Book knowledge verification failed: {table}")
            for concept_id in concept_ids:
                cur.execute("SELECT 1 FROM learning_states WHERE concept_id = %s AND user_id = %s", (concept_id, user_id))
                if not cur.fetchone():
                    raise RuntimeError("Book learning state verification failed")
    return {
        "ok": True,
        "verified": bool(concept_ids and material_ids),
        "source_id": payload.source_id,
        "concept_ids": concept_ids,
        "educational_material_ids": material_ids,
        "matched_concept_ids": matched_ids,
        "new_concept_ids": new_concept_ids,
        "relation_ids": relation_ids,
        "new_relation_count": len(relation_ids) - relation_reused,
        "reused_relation_count": relation_reused,
        "learning_states": len(concept_ids),
    }
