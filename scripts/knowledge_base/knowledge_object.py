"""
Knowledge Object v1.0
모든 NAS 지식 파이프라인 스킬이 사용하는 공통 데이터 구조.
"""

from __future__ import annotations

import json
import hashlib
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Optional
from enum import Enum


class KnowledgeObjectType(str, Enum):
    """지식 객체의 유형."""
    TEXT = "text"
    TABLE = "table"
    FORMULA = "formula"
    IMAGE = "image"
    EXAMPLE = "example"
    CODE = "code"
    CONCEPT = "concept"
    KEYWORD = "keyword"
    HEADING = "heading"
    DEFINITION = "definition"
    EXPLANATION = "explanation"
    QUESTION = "question"


class RelationshipType(str, Enum):
    """개념 간 관계 유형."""
    PREREQUISITE = "prerequisite"
    RELATED = "related"
    CONTRADICTS = "contradicts"
    EXPANDS = "expands"
    EXAMPLE_OF = "example_of"
    PART_OF = "part_of"
    SAME_AS = "same_as"


@dataclass
class SourceInfo:
    """출처 정보."""
    path: str  # /mnt/nas_10tb/...
    filename: str = ""
    page_range: str = ""  # "12-15"
    url: str = ""
    doc_id: str = ""  # 과거 호환용, legacy_ids로 대체 예정
    source_type: str = ""  # pdf, hwp, web, telegram, epub, text
    license: str = ""
    file_hash: str = ""  # sha256:... 파일 내용 동일성
    resource_id: str = ""  # DOCU-xxxxxxxx Hermes 안정 식별자
    legacy_ids: list[str] = field(default_factory=list)  # 과거 DOC-* 참조
    actual_path: str = ""  # 현재 실제 경로 (path와 분리 가능)
    backup_path: str = ""  # 복구용 백업 경로

    def __post_init__(self):
        if not self.filename and self.path:
            self.filename = self.path.split("/")[-1]
        if not self.doc_id and self.path:
            raw = f"{self.path}:{self.page_range}"
            self.doc_id = "DOC-" + hashlib.sha256(raw.encode()).hexdigest()[:12]
        if not self.source_type and self.path:
            ext = self.path.split(".")[-1].lower() if "." in self.path else ""
            self.source_type = {
                "pdf": "pdf",
                "hwp": "hwp",
                "hwpx": "hwp",
                "epub": "epub",
                "txt": "text",
                "md": "text",
                "html": "web",
                "htm": "web",
            }.get(ext, "unknown")

    @classmethod
    def from_dict(cls, d: dict) -> "SourceInfo":
        """dict에서 SourceInfo 복원."""
        d = dict(d)
        for k in ["file_hash", "resource_id", "actual_path", "backup_path"]:
            if k not in d:
                d[k] = ""
        if "legacy_ids" not in d:
            d["legacy_ids"] = []
        return cls(**d)


@dataclass
class Evidence:
    """근거 출처."""
    source: SourceInfo
    quote: str = ""  # 원문 인용
    page_ref: str = ""
    confidence_contribution: float = 1.0  # 이 출처가 전체 신뢰도에 기여하는 비율


@dataclass
class KnowledgeLink:
    """개념 간 연결."""
    target_id: str
    relation: RelationshipType
    weight: float = 0.5
    source: str = "auto"  # auto | manual

    def to_dict(self):
        return {
            "target_id": self.target_id,
            "relation": self.relation.value,
            "weight": self.weight,
            "source": self.source,
        }


@dataclass
class KnowledgeObject:
    """
    공통 지식 객체.

    모든 스킬은 이 객체를 입력으로 받고 출력으로 내놓는다.
    스키마 변경은 이 파일 한 곳에서만 관리.
    """

    # === 식별 ===
    id: str = ""  # 자동 생성
    schema_version: str = "1.1"
    content_hash: str = ""  # sha256 of normalized(content)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())

    # === 내용 ===
    obj_type: KnowledgeObjectType = KnowledgeObjectType.TEXT
    title: str = ""
    content: str = ""
    summary: str = ""
    aliases: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    language: str = "ko"
    questions: list[str] = field(default_factory=list)  # 질문 후보
    citation: str = ""  # 간단 인용 표기

    # === 구조 ===
    concepts: list[str] = field(default_factory=list)  # 개념 ID 목록
    entities: list[str] = field(default_factory=list)  # 명사/고유명사
    formulas: list[str] = field(default_factory=list)  # 공식 문자열
    keywords: list[str] = field(default_factory=list)

    # === 출처 ===
    source: Optional[SourceInfo] = None
    evidence: list[Evidence] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)  # {"parent_resource_id": "DOCU-..."}

    # === 평가 ===
    confidence: float = 0.0  # 0.0 ~ 1.0
    quality_score: float = 0.0
    deprecated: bool = False
    deprecation_reason: str = ""

    # === 연결 ===
    links: list[KnowledgeLink] = field(default_factory=list)
    relations: dict = field(default_factory=dict)  # {"prerequisite": [...], "related": [...], "expands": [...]}

    # === 메타 ===
    char_count: int = 0
    word_count: int = 0
    extra: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.id:
            raw = f"{self.title}:{self.content[:100]}:{self.source.path if self.source else ''}"
            self.id = "KO-" + hashlib.sha256(raw.encode()).hexdigest()[:16]
        if not self.content_hash and self.content:
            normalized = "\n".join(
                line.strip() for line in self.content.splitlines() if line.strip()
            )
            self.content_hash = hashlib.sha256(normalized.encode()).hexdigest()
        if not self.updated_at:
            self.updated_at = datetime.now().isoformat()
        if not self.char_count and self.content:
            self.char_count = len(self.content)
        if not self.word_count and self.content:
            self.word_count = len(self.content.split())

    def to_dict(self) -> dict:
        """JSON 직렬화."""
        d = asdict(self)
        d["obj_type"] = self.obj_type.value
        if self.source:
            d["source"] = asdict(self.source)
        d["evidence"] = [asdict(e) for e in self.evidence]
        d["links"] = [
            {
                "target_id": l.target_id,
                "relation": l.relation.value,
                "weight": l.weight,
                "source": l.source,
            }
            for l in self.links
        ]
        d["relations"] = dict(self.relations)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "KnowledgeObject":
        """JSON 역직렬화."""
        d = dict(d)
        d["obj_type"] = KnowledgeObjectType(d.get("obj_type", "text"))
        if d.get("source"):
            d["source"] = SourceInfo.from_dict(d["source"])
        d["evidence"] = [Evidence(**e) for e in d.get("evidence", [])]
        d["links"] = [
            KnowledgeLink(
                target_id=l["target_id"],
                relation=RelationshipType(l["relation"]),
                weight=l.get("weight", 0.5),
                source=l.get("source", "auto"),
            )
            for l in d.get("links", [])
        ]
        d["relations"] = dict(d.get("relations", {}))
        return cls(**d)

    def to_json(self, indent=2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    @classmethod
    def from_json(cls, text: str) -> "KnowledgeObject":
        return cls.from_dict(json.loads(text))

    def merge_with(self, other: "KnowledgeObject", keep_sources: bool = True) -> "KnowledgeObject":
        """
        다른 KnowledgeObject와 병합.
        - content: 더 긴 쪽
        - evidence: 합집합 (path 중복 제거)
        - aliases: 합집합
        - confidence: max(self.confidence, other.confidence)
        """
        merged = KnowledgeObject(
            id=self.id,
            schema_version=self.schema_version,
            obj_type=self.obj_type,
            title=self.title or other.title,
            content=self.content if len(self.content) >= len(other.content) else other.content,
            summary=self.summary or other.summary,
            aliases=list(set(self.aliases + other.aliases)),
            tags=list(set(self.tags + other.tags)),
            concepts=list(set(self.concepts + other.concepts)),
            entities=list(set(self.entities + other.entities)),
            formulas=list(set(self.formulas + other.formulas)),
            keywords=list(set(self.keywords + other.keywords)),
            confidence=max(self.confidence, other.confidence),
            deprecated=False,
            updated_at=datetime.now().isoformat(),
        )

        if keep_sources:
            if self.source:
                merged.source = self.source
            if other.source and other.source.path != (self.source.path if self.source else ""):
                merged.evidence = self.evidence + other.evidence
            else:
                merged.evidence = self.evidence

        return merged

    def is_duplicate_of(self, other: "KnowledgeObject", threshold: float = 0.92) -> bool:
        """다른 객체와 중복인지 판단. exact duplicate만 true 반환."""
        if self.content_hash and other.content_hash:
            return self.content_hash == other.content_hash
        from difflib import SequenceMatcher
        title_sim = SequenceMatcher(None, self.title or "", other.title or "").ratio()
        content_sim = SequenceMatcher(None, self.content or "", other.content or "").ratio()
        return max(title_sim, content_sim) >= threshold

    def similarity_to(self, other: "KnowledgeObject") -> float:
        """다른 객체와 유사도 반환. 3-tier 분류에 사용."""
        if self.content_hash and other.content_hash and self.content_hash == other.content_hash:
            return 1.0
        from difflib import SequenceMatcher
        title_sim = SequenceMatcher(None, self.title or "", other.title or "").ratio()
        content_sim = SequenceMatcher(None, self.content or "", other.content or "").ratio()
        return max(title_sim, content_sim)

    def relation_to(self, other: "KnowledgeObject") -> str:
        """다른 객체와의 관계 분류: duplicate / related / new"""
        sim = self.similarity_to(other)
        if sim >= 0.92:
            return "duplicate"
        if sim >= 0.8:
            return "related"
        return "new"

    def classify_and_link(self, other: "KnowledgeObject", relation: str = "auto"):
        """유사도 기반으로 관계를 분류하고 links/relations에 자동 반영."""
        rel = self.relation_to(other)
        if rel == "new":
            return rel
        rel_type = RelationshipType.SAME_AS if rel == "duplicate" else RelationshipType.RELATED
        self.add_link(other.id, rel_type, weight=1.0 if rel == "duplicate" else 0.5, source="auto")
        bucket = "same_as" if rel == "duplicate" else "related"
        self.relations.setdefault(bucket, [])
        if other.id not in self.relations[bucket]:
            self.relations[bucket].append(other.id)
        if relation == "manual":
            self.add_link(other.id, rel_type, weight=0.7, source="manual")
            bucket = "manual_" + bucket
            self.relations.setdefault(bucket, [])
            if other.id not in self.relations[bucket]:
                self.relations[bucket].append(other.id)
        return rel

    def add_link(self, target_id: str, relation: RelationshipType, weight: float = 0.5, source: str = "auto"):
        """링크 추가 (중복 방지)."""
        for l in self.links:
            if l.target_id == target_id and l.relation == relation and l.source == source:
                return
        self.links.append(KnowledgeLink(target_id=target_id, relation=relation, weight=weight, source=source))


# === 편의 함수 ===

def create_knowledge_object(
    content: str,
    title: str = "",
    obj_type: KnowledgeObjectType = KnowledgeObjectType.TEXT,
    source_path: str = "",
    source_type: str = "",
    page_range: str = "",
    confidence: float = 0.0,
    citation: str = "",
) -> KnowledgeObject:
    """간단 생성 헬퍼."""
    source = SourceInfo(path=source_path, page_range=page_range) if source_path else None
    if source and source_type:
        source.source_type = source_type
    return KnowledgeObject(
        content=content,
        title=title,
        obj_type=obj_type,
        source=source,
        confidence=confidence,
        citation=citation,
    )
