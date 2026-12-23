"""
v2_pipeline_handlers: V2 파이프라인 단계별 핸들러.
각 단계는 PipelineContext의 필드를 읽고 갱신한다.
"""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from pipeline_registry import PipelineStage, StageResult

# 상대 import 허용

from multimodal_document_parser import parse_document
from semantic_chunker import chunk as chunk_text
from concept_extractor_v2_5 import migrate_accepted
from document_linker_v4_1 import build_relations
from confidence_filter import evaluate_relations
from merger import build_knowledge_object


# === PARSE ===
def handle_parse(ctx) -> StageResult:
    """문서를 파싱하여 DOC- 단위로 변환."""
    try:
        if not ctx.source_path:
            return StageResult(stage=PipelineStage.PARSE, success=False, error="source_path 없음")

        objects, metadata = parse_document(ctx.source_path)

        # KnowledgeObject → V2 DOC- 변환
        docs = []
        for obj in objects:
            doc_id = "DOC-" + hashlib.sha256(
                (obj.source.path if obj.source else ctx.source_path).encode()
            ).hexdigest()[:12]
            raw_content = obj.content
            if isinstance(raw_content, str) and raw_content.strip().startswith(("{", "[")):
                try:
                    parsed = json.loads(raw_content)
                    if isinstance(parsed, dict) and "headers" in parsed:
                        headers = parsed.get("headers", [])
                        sample = parsed.get("sample", [])
                        parts = []
                        if headers:
                            parts.append("Headers: " + ", ".join(str(h) for h in headers if h))
                        if sample:
                            sample_texts = []
                            for row in sample[:3]:
                                if isinstance(row, dict):
                                    sample_texts.append(", ".join(f"{k}:{v}" for k, v in row.items() if v))
                                else:
                                    sample_texts.append(str(row))
                            parts.append("Sample: " + " | ".join(sample_texts))
                        text_content = "\n".join(parts) if parts else raw_content[:200]
                    else:
                        text_content = raw_content[:200]
                except Exception:
                    text_content = raw_content[:200]
            else:
                text_content = raw_content
            docs.append({
                "document_id": doc_id,
                "content": text_content,
                "title": obj.title,
                "obj_type": obj.obj_type.value if hasattr(obj.obj_type, 'value') else str(obj.obj_type),
                "confidence": obj.confidence,
                "source_path": obj.source.path if obj.source else ctx.source_path,
                "resource_id": ctx.resource_id,
                "file_hash": ctx.file_hash,
                "provenance": dict(ctx.provenance),
                "metadata": {
                    "char_count": obj.char_count,
                    "word_count": obj.word_count,
                    "language": obj.language,
                },
            })

        ctx.chunks = docs
        ctx.metadata.update(metadata)
        return StageResult(stage=PipelineStage.PARSE, success=True, output_count=len(docs))
    except Exception as e:
        return StageResult(stage=PipelineStage.PARSE, success=False, error=str(e))


# === CHUNK ===
def handle_chunk(ctx) -> StageResult:
    """DOC- 단위 문서를 CHK- 청크로 분할."""
    try:
        if not ctx.chunks:
            return StageResult(stage=PipelineStage.CHUNK, success=False, error="chunks 없음")

        chunk_list = []
        chunk_order = 0
        for doc in ctx.chunks:
            doc_id = doc.get("document_id", "")
            text = doc.get("content", "")
            source_path = doc.get("source_path", ctx.source_path)
            resource_id = doc.get("resource_id", ctx.resource_id)
            file_hash = doc.get("file_hash", ctx.file_hash)

            if not text:
                continue

            raw_chunks = chunk_text(text, source_path=source_path)
            for ch in raw_chunks:
                chunk_id = f"CHK-{doc_id}-{chunk_order:03d}"
                chunk_list.append({
                    "document_id": doc_id,
                    "chunk_id": chunk_id,
                    "resource_id": resource_id,
                    "file_hash": file_hash,
                    "text_hash": ch.get("content_hash", ""),
                    "sequence": chunk_order,
                    "text": ch.get("content", ""),
                    "source_path": source_path,
                    "source": source_path,
                    "page": ch.get("page", ""),
                    "chunk_type": ch.get("chunk_type", ""),
                    "heading_path": ch.get("heading_path", []),
                    "created_at": datetime.now().isoformat(),
                    "schema_version": "2.0",
                })
                chunk_order += 1

        ctx.chunks = chunk_list  # CHK- 청크로 교체
        return StageResult(stage=PipelineStage.CHUNK, success=True, output_count=len(chunk_list))
    except Exception as e:
        return StageResult(stage=PipelineStage.CHUNK, success=False, error=str(e))


# === EXTRACT ===
def handle_extract(ctx) -> StageResult:
    """CHK- 청크에서 CON- 개념을 추출."""
    try:
        if not ctx.chunks:
            return StageResult(stage=PipelineStage.EXTRACT, success=False, error="chunks 없음")

        concepts = {}
        seen_ids = set()

        for ch in ctx.chunks:
            doc_id = ch.get("document_id", "")
            chk_id = ch.get("chunk_id", "")
            content = ch.get("text", ch.get("content", ""))

            if not content.strip():
                continue

            # 간단한 추출: 청크 텍스트에서 용어/정의 패턴 추출
            concept_id = f"CON-{hashlib.sha256(chk_id.encode()).hexdigest()[:12]}"

            if concept_id in seen_ids:
                continue
            seen_ids.add(concept_id)

            # 첫 줄을 용어, 나머지를 정의로 간주
            # [p.X] 페이지 마커는 건너뛴다
            lines = content.strip().splitlines()
            meaningful = [ln.strip() for ln in lines if not ln.strip().startswith("[p.")]
            name = meaningful[0].strip() if meaningful else content[:50]
            definition = "\n".join(meaningful[1:]).strip() if len(meaningful) > 1 else ""

            old = {
                "concept_id": concept_id,
                "name": name,
                "definition": definition,
                "source_chunks": [{"document_id": doc_id, "chunk_id": chk_id}],
            }
            concept = migrate_accepted(old)
            concepts[concept_id] = concept

        ctx.concepts = concepts
        return StageResult(stage=PipelineStage.EXTRACT, success=True, output_count=len(concepts))
    except Exception as e:
        return StageResult(stage=PipelineStage.EXTRACT, success=False, error=str(e))


# === LINK ===
def handle_link(ctx) -> StageResult:
    """CON- 개념 간 REL- 관계를 생성."""
    try:
        if not ctx.concepts:
            return StageResult(stage=PipelineStage.LINK, success=False, error="concepts 없음")

        relations = build_relations(ctx.concepts)
        ctx.relations = relations
        return StageResult(stage=PipelineStage.LINK, success=True, output_count=len(relations))
    except Exception as e:
        return StageResult(stage=PipelineStage.LINK, success=False, error=str(e))


# === RANK ===
def handle_rank(ctx) -> StageResult:
    """REL- 관계의 신뢰도를 평가."""
    try:
        if not ctx.relations:
            return StageResult(stage=PipelineStage.RANK, success=False, error="relations 없음")

        evaluated = evaluate_relations(ctx.relations, ctx.concepts)
        ctx.relations = evaluated
        return StageResult(stage=PipelineStage.RANK, success=True, output_count=len(evaluated))
    except Exception as e:
        return StageResult(stage=PipelineStage.RANK, success=False, error=str(e))


# === MERGE ===
def handle_merge(ctx) -> StageResult:
    """CON- 개념 + REL- 관계 → OBJ- 지식 객체 생성."""
    try:
        if not ctx.concepts:
            return StageResult(stage=PipelineStage.MERGE, success=False, error="concepts 없음")

        objects = []
        for concept_id, concept in ctx.concepts.items():
            # 해당 concept_id가 source/target인 관계만 필터링
            related = [r for r in ctx.relations if r.get("source_id") == concept_id or r.get("target_id") == concept_id]
            obj = build_knowledge_object(concept, related)
            if obj:
                objects.append(obj)

        ctx.objects = objects
        return StageResult(stage=PipelineStage.MERGE, success=True, output_count=len(objects))
    except Exception as e:
        return StageResult(stage=PipelineStage.MERGE, success=False, error=str(e))
