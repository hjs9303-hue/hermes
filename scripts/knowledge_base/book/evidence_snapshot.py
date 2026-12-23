"""Immutable, model-neutral evidence boundary for Book generation.

The writer receives cards from this module rather than an unstructured blend
of search results and transcripts.  Every later writer can use the same card
IDs; only this module owns the URL and excerpt that substantiate a claim.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Iterable, Protocol


class SourceLike(Protocol):
    url: str
    title: str
    role: str
    excerpt: str
    confidence: str


@dataclass(frozen=True)
class EvidenceCard:
    card_id: str
    url: str
    title: str
    role: str
    excerpt: str
    digest: str


@dataclass(frozen=True)
class EvidenceSnapshot:
    """The exact public evidence set permitted for one Book report."""

    title: str
    cards: tuple[EvidenceCard, ...]
    digest: str
    version: int = 1

    @classmethod
    def from_sources(cls, title: str, sources: Iterable[SourceLike]) -> "EvidenceSnapshot":
        cards: list[EvidenceCard] = []
        seen: set[str] = set()
        for source in sources:
            url = str(getattr(source, "url", "") or "").strip()
            excerpt = re.sub(r"\s+", " ", str(getattr(source, "excerpt", "") or "")).strip()
            if not url or len(excerpt) < 80:
                continue
            # Same text reposted under another URL is one piece of evidence.
            normalized = re.sub(r"[^0-9A-Za-z가-힣]", "", excerpt.casefold())
            digest = sha256(f"{url}\n{normalized}".encode("utf-8")).hexdigest()
            content_key = sha256(normalized.encode("utf-8")).hexdigest()
            if content_key in seen:
                continue
            seen.add(content_key)
            cards.append(EvidenceCard(
                card_id=f"S{len(cards) + 1:03d}",
                url=url,
                title=str(getattr(source, "title", "") or "").strip(),
                role=str(getattr(source, "role", "") or "public_source").strip(),
                excerpt=excerpt,
                digest=digest,
            ))
        material = "\n".join(f"{card.card_id}:{card.digest}" for card in cards)
        return cls(title=title.strip(), cards=tuple(cards), digest=sha256(material.encode("utf-8")).hexdigest())

    def writer_context(self, limit: int = 18_000) -> str:
        """Return bounded, attributed writer input without granting source ownership."""
        rows: list[str] = []
        # Official previews carry the book's structure and deserve more of the
        # bounded context than derivative explainers.  Equal slicing used to
        # truncate a 23-item TOC while preserving several repetitive videos.
        weights = [3 if card.role == "official_excerpt" else 1 for card in self.cards]
        weight_total = max(1, sum(weights))
        for card, weight in zip(self.cards, weights):
            header = f"[{card.card_id}] [{card.role}] {card.title}\n[URL] {card.url}\n"
            allocation = max(320, int(limit * weight / weight_total))
            excerpt = card.excerpt[:max(80, allocation - len(header) - 2)]
            row = f"{header}{excerpt}"
            rows.append(row)
        return "\n\n".join(rows)[:limit]

    def urls_for(self, card_ids: Iterable[object]) -> list[str]:
        by_id = {card.card_id: card.url for card in self.cards}
        return [by_id[str(card_id)] for card_id in card_ids if str(card_id) in by_id]

    def contains_url(self, url: object) -> bool:
        return str(url) in {card.url for card in self.cards}

    def manifest(self) -> dict[str, object]:
        """Return the durable identity of this snapshot without duplicating excerpts."""
        return {
            "version": self.version,
            "title": self.title,
            "digest": self.digest,
            "cards": [
                {
                    "card_id": card.card_id,
                    "url": card.url,
                    "title": card.title,
                    "role": card.role,
                    "digest": card.digest,
                }
                for card in self.cards
            ],
        }
