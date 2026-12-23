"""Immutable user-owned Book sources and chapter projections.

The original material is preserved once. Chapter projections are derived
views used by coverage and writers; they never replace the original file.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import time
from typing import Any


DEFAULT_ROOT = Path(__file__).parents[3] / "runtime" / "book_sources"


@dataclass(frozen=True)
class StoredBookSource:
    book_id: str
    digest: str
    path: str
    chars: int
    created_at: int
    label: str


def store_user_material(
    book_id: str,
    text: str,
    *,
    label: str = "사용자 제공 자료",
    metadata: dict[str, Any] | None = None,
    root: Path | None = None,
) -> StoredBookSource:
    cleaned = re.sub(r"\r\n?", "\n", str(text or "")).strip()
    if len(cleaned) < 200:
        raise ValueError("사용자 자료는 200자 이상이어야 합니다")
    digest = sha256(cleaned.encode("utf-8")).hexdigest()
    folder = (root or DEFAULT_ROOT) / book_id
    folder.mkdir(parents=True, exist_ok=True)
    source_path = folder / f"{digest}.txt"
    if not source_path.exists():
        temporary = source_path.with_suffix(".tmp")
        temporary.write_text(cleaned, encoding="utf-8")
        temporary.replace(source_path)
    record = StoredBookSource(book_id, digest, str(source_path), len(cleaned), int(time.time()), label)
    manifest_path = folder / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    except (OSError, json.JSONDecodeError):
        manifest = {}
    sources = manifest.get("sources") if isinstance(manifest.get("sources"), list) else []
    if not any(item.get("digest") == digest for item in sources if isinstance(item, dict)):
        sources.append({**asdict(record), "metadata": metadata or {}})
    payload = {"version": 1, "book_id": book_id, "sources": sources}
    temporary = manifest_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(manifest_path)
    return record


def load_user_materials(book_id: str, root: Path | None = None) -> list[tuple[StoredBookSource, str]]:
    folder = (root or DEFAULT_ROOT) / book_id
    manifest_path = folder / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    loaded = []
    for item in manifest.get("sources") or []:
        if not isinstance(item, dict):
            continue
        try:
            record = StoredBookSource(**{key: item[key] for key in StoredBookSource.__dataclass_fields__})
            path = Path(record.path)
            text = path.read_text(encoding="utf-8")
        except (KeyError, TypeError, OSError):
            continue
        if sha256(text.encode("utf-8")).hexdigest() == record.digest:
            loaded.append((record, text))
    return loaded


def split_material_by_toc(text: str, toc_items: list[str]) -> list[tuple[int, str, str]]:
    """Return ordered chapter bodies when headings can be located twice or outside the TOC."""
    if not toc_items:
        return []
    positions: list[tuple[int, int, str]] = []
    cursor = 0
    for index, title in enumerate(toc_items, 1):
        pattern = re.compile(re.escape(title), re.IGNORECASE)
        matches = list(pattern.finditer(text))
        candidates = [match for match in matches if match.start() >= cursor]
        if not candidates:
            continue
        # A first occurrence near a contents marker is usually the TOC. Prefer
        # the later occurrence when available, which is the chapter heading.
        match = candidates[1] if len(candidates) > 1 and candidates[0].start() < max(5000, len(text) // 8) else candidates[0]
        positions.append((index, match.start(), title))
        cursor = match.end()
    chunks: list[tuple[int, str, str]] = []
    for offset, (index, start, title) in enumerate(positions):
        end = positions[offset + 1][1] if offset + 1 < len(positions) else len(text)
        body = text[start:end].strip()
        if len(body) >= 300:
            chunks.append((index, title, body))
    return chunks
