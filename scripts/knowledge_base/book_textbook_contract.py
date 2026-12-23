"""독서 교재의 고정 학습 설계와 누락 검증.

영상 교재의 9개 섹션 원칙을 책의 정보 소유권에 맞게 옮긴다.  이 모듈은
새 사실을 만들지 않고, 이미 검증·생성된 구조화 데이터의 배치를 책임진다.
"""
from __future__ import annotations

from typing import Any


BOOK_TEXTBOOK_SECTIONS = (
    "자료 수준과 판본",
    "3분 브리핑",
    "책이 시작되는 배경과 저자의 세계관",
    "책 전체 논리 지도",
    "장별·논리 단계별 재구성",
    "핵심 주장 카드",
    "중요 사례와 근거",
    "개념 사전",
    "주장 관계망",
    "숫자·규칙·조건",
    "확인하지 못한 부분과 한계",
    "복습",
)


def _text(value: object) -> str:
    return str(value or "").strip()


def _bullets(items: object, fields: tuple[str, ...] = ()) -> str:
    if not isinstance(items, list):
        return ""
    rows: list[str] = []
    for item in items:
        if isinstance(item, dict):
            bits = [_text(item.get(field)) for field in fields]
            value = " — ".join(bit for bit in bits if bit)
        else:
            value = _text(item)
        if value:
            rows.append(f"- {value}")
    return "\n".join(rows)


def build_book_textbook_sections(data: dict[str, Any], sections: dict[str, Any], evidence_note: str) -> list[dict[str, str]]:
    """Build the nine learning units from model output without inventing content."""
    chapters = sections.get("chapters") or []
    claims = sections.get("claims") or []
    learning_map = sections.get("logic_map") or sections.get("learning_map") or []
    examples = sections.get("cases") or sections.get("everyday_examples") or []
    concepts = sections.get("concept_dictionary") or []
    reviews = sections.get("review_items") or []
    questions = sections.get("discussion_questions") or []
    caveats = sections.get("caveats") or []
    assessment = data.get("material_assessment") if isinstance(data.get("material_assessment"), dict) else {}
    bibliography = data.get("bibliography") if isinstance(data.get("bibliography"), dict) else {}
    brief = data.get("three_minute_brief") if isinstance(data.get("three_minute_brief"), dict) else {}
    worldview = data.get("worldview") if isinstance(data.get("worldview"), dict) else {}
    relations = data.get("claim_relations") or []
    rules = data.get("numbers_and_rules") or []
    gaps = list(dict.fromkeys(data.get("coverage_gaps") or []))
    c_tier = str(assessment.get("level") or "").upper() == "C"
    assessment_text = _bullets([
        f"자료 수준 {assessment.get('level') or 'D'} — {assessment.get('basis') or ''}",
        f"확인한 범위: {assessment.get('confirmed_scope') or ''}",
        f"확인하지 못한 범위: {assessment.get('missing_scope') or ''}",
        *[f"{key}: {value}" for key, value in bibliography.items() if value],
    ])
    brief_text = _bullets(brief, ()) if isinstance(brief, list) else _bullets([
        f"문제: {brief.get('problem') or ''}", f"저자의 답: {brief.get('answer') or ''}",
        f"왜 그렇게 말하는가: {brief.get('why') or ''}", f"독자에게 요구하는 변화: {brief.get('reader_move') or ''}",
    ])
    learning_context = data.get("learning_context") or sections.get("learning_context") or []
    context_source = (
        _bullets(learning_context, ("label", "title", "explanation"))
        if learning_context else _bullets(data.get("background") or [])
    )
    context_text = context_source + "\n" + _bullets([f"{key}: {value}" for key, value in worldview.items() if value])
    verification = "\n".join(part for part in (evidence_note, _bullets(gaps), _bullets(caveats)) if part)
    units = [
        {"title": BOOK_TEXTBOOK_SECTIONS[0], "content": assessment_text},
        {"title": BOOK_TEXTBOOK_SECTIONS[1], "content": brief_text},
        {"title": BOOK_TEXTBOOK_SECTIONS[2], "content": context_text},
        {"title": BOOK_TEXTBOOK_SECTIONS[3], "content": _bullets(learning_map, ("step", "what", "why_now", "connects_from", "connects_to", "takeaway"))},
        {"title": BOOK_TEXTBOOK_SECTIONS[4], "content": "" if c_tier else _text(data.get("summary_detail")) + "\n\n" + _bullets(chapters, ("title", "question", "answer", "logic", "case", "connects_to", "memory_sentence"))},
        {"title": BOOK_TEXTBOOK_SECTIONS[5], "content": _bullets(claims, ("claim", "reason", "scope", "evidence", "exception", "hermes_judgement"))},
        {"title": BOOK_TEXTBOOK_SECTIONS[6], "content": _bullets(examples, ("name", "what_happened", "what_it_shows", "limit"))},
        {"title": BOOK_TEXTBOOK_SECTIONS[7], "content": _bullets(concepts, ("term", "plain_definition", "definition", "book_role", "related", "misunderstanding"))},
        {"title": BOOK_TEXTBOOK_SECTIONS[8], "content": _bullets(relations, ("from", "relation", "to", "explanation"))},
        {"title": BOOK_TEXTBOOK_SECTIONS[9], "content": _bullets(rules, ("rule", "value", "condition", "exception", "evidence_level"))},
        {"title": BOOK_TEXTBOOK_SECTIONS[10], "content": verification},
        {"title": BOOK_TEXTBOOK_SECTIONS[11], "content": _bullets(reviews, ("question", "answer", "explanation")) + "\n" + _bullets(questions)},
    ]
    # Missing C-tier evidence is an explicit boundary, not an invitation to
    # fill the unit with generic prose or duplicated source text.
    unavailable = "이 자료 수준에서는 확인되지 않아 생성하지 않음. 원문 또는 독립 근거가 추가되면 보완한다."
    return [{**item, "content": _text(item.get("content")) or unavailable} for item in units]


def validate_book_textbook_sections(units: object) -> list[str]:
    """Return human-readable errors; a release cannot omit a learning role."""
    if not isinstance(units, list):
        return ["12섹션 사고 구조 학습 설계가 없음"]
    titles = [_text(item.get("title")) for item in units if isinstance(item, dict)]
    if titles != list(BOOK_TEXTBOOK_SECTIONS):
        return ["12섹션 사고 구조 학습 설계의 제목 또는 순서가 다름"]
    errors: list[str] = []
    for item in units:
        if len(_text(item.get("content"))) < 24:
            errors.append(f"{item.get('title')} 섹션이 너무 짧음")
    return errors
