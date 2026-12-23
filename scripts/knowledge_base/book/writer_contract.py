"""Provider-neutral output normalization for Book writers."""
from __future__ import annotations

from typing import Any

from .evidence_snapshot import EvidenceSnapshot


def resolve_claim_sources(claims: object, snapshot: EvidenceSnapshot) -> list[dict[str, Any]]:
    """Resolve snapshot card IDs to delivery URLs without expanding evidence."""
    resolved: list[dict[str, Any]] = []
    known_urls = {card.url for card in snapshot.cards}
    for item in claims if isinstance(claims, list) else []:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        raw = row.get("sources") if isinstance(row.get("sources"), list) else []
        urls = snapshot.urls_for(str(value) for value in raw if str(value).startswith("S"))
        urls.extend(str(value) for value in raw if str(value) in known_urls and str(value) not in urls)
        row["sources"] = urls
        resolved.append(row)
    return resolved
