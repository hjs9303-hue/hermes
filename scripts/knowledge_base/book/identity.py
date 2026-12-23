"""Stable edition identity for every Book stage."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Any


def _normalized(value: object) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", str(value or "").casefold())


def _isbn(value: object) -> str:
    digits = re.sub(r"[^0-9Xx]", "", str(value or ""))
    return digits.upper() if len(digits) in {10, 13} else ""


@dataclass(frozen=True)
class BookIdentity:
    book_id: str
    title: str
    author: str
    publisher: str
    year: str
    isbn: str
    edition_url: str

    def as_dict(self) -> dict[str, str]:
        return {
            "book_id": self.book_id,
            "title": self.title,
            "author": self.author,
            "publisher": self.publisher,
            "year": self.year,
            "isbn": self.isbn,
            "edition_url": self.edition_url,
        }


def resolve_book_identity(title: str, candidate: dict[str, Any] | None = None) -> BookIdentity:
    candidate = candidate or {}
    meta = candidate.get("book_meta") if isinstance(candidate.get("book_meta"), dict) else {}
    canonical_title = str(meta.get("title") or candidate.get("title") or title).strip()
    # Web/API clients historically supplied these fields both nested and
    # flat.  Identity must not change merely because transport shape changes;
    # otherwise a retry misses the chapter checkpoint and rewrites a book.
    author = str(meta.get("author") or candidate.get("author") or "").strip()
    publisher = str(meta.get("publisher") or candidate.get("publisher") or "").strip()
    year = str(meta.get("year") or candidate.get("year") or "").strip()
    isbn = _isbn(meta.get("isbn") or candidate.get("isbn"))
    edition_url = str(candidate.get("url") or "").strip()
    if isbn:
        book_id = f"isbn-{isbn}"
    else:
        material = "|".join((_normalized(canonical_title), _normalized(author), _normalized(publisher), year, edition_url.casefold()))
        book_id = "edition-" + sha256(material.encode("utf-8")).hexdigest()[:24]
    return BookIdentity(book_id, canonical_title, author, publisher, year, isbn, edition_url)



def normalize_book_request(query: str) -> str:
    text = re.sub(r"^(?:/book|/독서)\s+", "", query.strip(), flags=re.I)
    text = re.sub(r"[『』「」“”\"]", "", text)
    text = re.sub(r"(?:이|가)\s*쓴\s*", " ", text)
    text = re.sub(r"\s*(?:책(?:을|좀)?\s*)?(?:읽어\s*줘|분석해\s*줘|요약해\s*줘|알려\s*줘|찾아\s*줘)\s*$", "", text)
    return re.sub(r"\s+", " ", text).strip()


def select_book_candidate(query: str, candidates: list[dict]) -> dict:
    """Conservative automatic selection shared by every transport.

    Search rank is not identity evidence. Select only an exact title/author
    request with a complete catalogue identity and no competing edition.
    """
    request = normalize_book_request(query)
    requested = _normalized(request)
    matching = []
    for candidate in candidates:
        meta = candidate.get('book_meta') or {}
        title = _normalized(meta.get('title') or candidate.get('title'))
        author = _normalized(meta.get('author'))
        publisher = _normalized(meta.get('publisher'))
        aliases = {title, title + author, author + title, title + author + publisher, title + publisher}
        if title and (requested in aliases or (_isbn(request) and _isbn(request) == _isbn(meta.get("isbn")))):
            matching.append(candidate)
    # Unknown metadata may conceal a different work; never silently discard
    # an exact-title contender merely because its metadata is incomplete.
    identities = {resolve_book_identity(query, row).book_id for row in matching}
    if len(identities) == 1 and matching:
        candidate = max(matching, key=lambda row: len(str(row.get('book_meta') or {})))
        meta = candidate.get('book_meta') or {}
        if (candidate.get('source_type') in {'korean_bookstore', 'openlibrary', 'google_books'}
                and not candidate.get('provisional_identity') and not candidate.get('evidence_only')
                and str(candidate.get('url') or '').startswith(('https://', 'http://'))
                and _isbn(meta.get('isbn')) and meta.get('author') and meta.get('publisher')):
            signatures = {(_normalized((row.get('book_meta') or {}).get('title') or row.get('title')),
                           _normalized((row.get('book_meta') or {}).get('author')),
                           _normalized((row.get('book_meta') or {}).get('publisher'))) for row in matching}
            if len(signatures) == 1:
                return {'action': 'selected', 'candidate': candidate, 'reason': 'exact_catalogue_identity'}
    if candidates:
        import difflib
        ranked = sorted(candidates, key=lambda row: (
            int(bool(_normalized((row.get('book_meta') or {}).get('author'))) and _normalized((row.get('book_meta') or {}).get('author')) in requested),
            difflib.SequenceMatcher(None, requested, _normalized((row.get('book_meta') or {}).get('title') or row.get('title'))).ratio(),
        ), reverse=True)
        return {'action': 'clarify', 'candidates': matching or ranked, 'reason': 'ambiguous_or_incomplete_identity',
                'question': '이 책이 맞나요?' if len(matching or ranked) == 1 else '설명과 맞는 책을 골라주세요. 제목과 저자를 함께 표시했습니다.'}
    return {'action': 'not_found', 'candidates': [], 'reason': 'no_catalogue_identity'}
