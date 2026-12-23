"""
canonical_registry.py
중복 지식의 SSOT(Single Source of Truth) 레지스트리.

duplicate-knowledge-merger와 knowledge-evolution이 함께 사용.
"""

from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional
from knowledge_object import (
    KnowledgeObject,
    KnowledgeObjectType,
    KnowledgeLink,
    RelationshipType,
)


@dataclass
class CanonicalEntry:
    """Canonical Knowledge 단위."""
    canonical_id: str
    term: str
    definition: str
    aliases: list[str] = field(default_factory=list)
    obj_type: KnowledgeObjectType = KnowledgeObjectType.CONCEPT
    confidence: float = 0.0
    source_ids: list[str] = field(default_factory=list)
    merged_from: list[str] = field(default_factory=list)
    deprecated: bool = False
    deprecation_reason: str = ""
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    version: int = 1

    def to_dict(self) -> dict:
        d = asdict(self)
        d["obj_type"] = self.obj_type.value
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "CanonicalEntry":
        d = dict(d)
        d["obj_type"] = KnowledgeObjectType(d.get("obj_type", "concept"))
        return cls(**d)


class CanonicalRegistry:
    """
    Canonical Knowledge Registry.

    사용:
        reg = CanonicalRegistry()
        reg.load("canonical.json")
        reg.upsert(ko)
        entry = reg.lookup("열역학")
        reg.deprecate("CON-001", reason="개정으로 무효")
        reg.save("canonical.json")
    """

    def __init__(self):
        self.entries: dict[str, CanonicalEntry] = {}
        self._alias_index: dict[str, str] = {}  # alias -> canonical_id

    def load(self, path: str):
        """JSON 파일에서 로드."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        for entry_data in data.get("entries", []):
            entry = CanonicalEntry.from_dict(entry_data)
            self.entries[entry.canonical_id] = entry
            self._rebuild_alias_index()

    def save(self, path: str):
        """JSON 파일로 저장."""
        data = {
            "schema_version": "1.0",
            "updated_at": datetime.now().isoformat(),
            "count": len(self.entries),
            "entries": [e.to_dict() for e in self.entries.values()],
        }
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def upsert(self, ko: KnowledgeObject) -> CanonicalEntry:
        """
        KnowledgeObject를 Registry에 추가 또는 갱신.

        1. 제목/aliases로 기존 항목 검색
        2. 중복이면 confidence 비교 후 병합
        3. 없으면 신규 생성
        """
        existing = self._find_by_term(ko.title, ko.aliases)

        if existing:
            # 업데이트
            entry = existing
            entry.confidence = max(entry.confidence, ko.confidence)
            entry.updated_at = datetime.now().isoformat()
            entry.version += 1

            # source 추가
            if ko.source and ko.source.doc_id not in entry.source_ids:
                entry.source_ids.append(ko.source.doc_id)

            # aliases 병합
            entry.aliases = list(set(entry.aliases + ko.aliases + [ko.title]))

            # definition 교체 (confidence 더 높을 때)
            if ko.confidence >= existing.confidence and ko.content:
                entry.definition = ko.content

            # merged_from 기록
            if ko.id not in entry.merged_from:
                entry.merged_from.append(ko.id)
        else:
            # 신규 생성
            cid = "CON-" + hashlib.sha256(ko.id.encode()).hexdigest()[:16]
            entry = CanonicalEntry(
                canonical_id=cid,
                term=ko.title,
                definition=ko.content,
                aliases=ko.aliases + [ko.title],
                obj_type=ko.obj_type,
                confidence=ko.confidence,
                source_ids=[ko.source.doc_id] if ko.source else [],
            )
            self.entries[cid] = entry

        self._rebuild_alias_index()
        return entry

    def lookup(self, term: str) -> Optional[CanonicalEntry]:
        """용어/alias로 조회."""
        cid = self._alias_index.get(term.lower())
        if cid:
            return self.entries.get(cid)
        # 제목 직접 검색
        for entry in self.entries.values():
            if entry.term == term or term in entry.aliases:
                return entry
        return None

    def deprecate(self, canonical_id: str, reason: str = ""):
        """항목 폐기."""
        entry = self.entries.get(canonical_id)
        if entry:
            entry.deprecated = True
            entry.deprecation_reason = reason
            entry.updated_at = datetime.now().isoformat()

    def get_active(self) -> list[CanonicalEntry]:
        """활성 항목만 반환."""
        return [e for e in self.entries.values() if not e.deprecated]

    def get_deprecated(self) -> list[CanonicalEntry]:
        """폐기 항목 반환."""
        return [e for e in self.entries.values() if e.deprecated]

    def find_duplicates(self, threshold: float = 0.85) -> list[tuple[str, str, float]]:
        """중복 의심 항목 쌍 반환 (id1, id2, 유사도)."""
        from difflib import SequenceMatcher
        entries = list(self.entries.values())
        duplicates = []
        for i in range(len(entries)):
            for j in range(i + 1, len(entries)):
                sim = SequenceMatcher(
                    None,
                    entries[i].definition,
                    entries[j].definition,
                ).ratio()
                if sim >= threshold:
                    duplicates.append((entries[i].canonical_id, entries[j].canonical_id, sim))
        return duplicates

    def stats(self) -> dict:
        """통계."""
        return {
            "total": len(self.entries),
            "active": len(self.get_active()),
            "deprecated": len(self.get_deprecated()),
            "avg_confidence": sum(e.confidence for e in self.entries.values()) / max(len(self.entries), 1),
        }

    def _find_by_term(self, title: str, aliases: list[str]) -> Optional[CanonicalEntry]:
        """용어/alias로 기존 항목 검색."""
        for alias in aliases + [title]:
            cid = self._alias_index.get(alias.lower())
            if cid:
                return self.entries.get(cid)
        return None

    def _rebuild_alias_index(self):
        """alias 인덱스 재구성."""
        self._alias_index = {}
        for entry in self.entries.values():
            for alias in entry.aliases:
                self._alias_index[alias.lower()] = entry.canonical_id
