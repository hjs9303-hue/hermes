"""YouTube·독서 공통 지식 추출 결과 계약과 출처 검증."""
from __future__ import annotations

import re
from typing import Any


CLAIM_FIELDS = ("claim", "reason", "evidence", "assumption", "scope", "exception", "counterargument", "hermes_judgement")


def source_urls(evidence_text: str) -> set[str]:
    return {url.rstrip(".,)") for url in re.findall(r"https?://[^\s)]+", evidence_text or "")}


def normalize_claims(value: Any) -> list[dict[str, Any]]:
    """Keep only structured claim cards; never promote plain prose to a claim."""
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if isinstance(item, dict) and str(item.get("claim") or "").strip():
            result.append(dict(item))
    return result


def validate_claim_cards(claims: Any, evidence_text: str, minimum: int = 5) -> list[str]:
    cards = normalize_claims(claims)
    errors: list[str] = []
    if len(cards) < minimum:
        errors.append(f"주장 카드 {minimum}개 미만")
    urls = source_urls(evidence_text)
    for index, card in enumerate(cards, 1):
        missing = [field for field in CLAIM_FIELDS if not str(card.get(field) or "").strip()]
        if missing:
            errors.append(f"주장 {index}: 필수 필드 누락({','.join(missing)})")
        refs = card.get("sources")
        if not isinstance(refs, list) or not any(str(ref).strip().rstrip(".,)") in urls for ref in refs):
            errors.append(f"주장 {index}: 실제 출처 URL 미연결")
    return errors


def relation_rows(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    rows = []
    for item in value:
        if not isinstance(item, dict):
            continue
        source = str(item.get("from") or "").strip()
        target = str(item.get("to") or "").strip()
        relation = str(item.get("relation") or "").strip()
        if source and target and relation:
            rows.append({"from": source, "relation": relation, "to": target, "explanation": str(item.get("explanation") or "").strip()})
    return rows
