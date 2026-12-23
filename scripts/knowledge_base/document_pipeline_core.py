"""
document_pipeline_core.py: V2 파이프라인 오케스트레이터.
정본 저장 책임은 실행기(DocumentPipeline)에 둔다.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from pipeline_registry import PipelineRegistry, PipelineStage, StageResult

HERMES_HOME = Path(
    Path(__file__).resolve().parents[3]
    if "__file__" in globals()
    else Path(__file__).resolve().parent.parent.parent
)
if str(HERMES_HOME) not in [str(Path.home() / ".hermes"), "/home/fred9303/.hermes"]:
    HERMES_HOME = Path.home() / ".hermes"

CANONICAL_ROOT = HERMES_HOME / "knowledge"
CANONICAL_PATHS = {
    "documents": CANONICAL_ROOT / "documents",
    "chunks": CANONICAL_ROOT / "chunks",
    "concepts": CANONICAL_ROOT / "concepts",
    "relations": CANONICAL_ROOT / "relations",
    "objects": CANONICAL_ROOT / "objects",
    "pipeline_state": CANONICAL_ROOT / "pipeline_state",
}
RUNTIME_REGISTRY = HERMES_HOME / "runtime" / "registry" / "knowledge_registry.json"

_VARIABLE_META_FIELDS = {"created_at", "updated_at", "processed_at"}
_VARIABLE_META_FIELDS_OBJ = _VARIABLE_META_FIELDS | {"relations"}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _strip_variable_meta(payload: dict, extra_fields: set | None = None) -> dict:
    fields = set(extra_fields or _VARIABLE_META_FIELDS)
    return {k: v for k, v in payload.items() if k not in fields}


def _write_preserving_legacy(path: Path, payload: dict, variable_fields: set | None = None) -> str:
    """
    Return write outcome:
      - 'written' : new file created
      - 'skipped' : existing identical content
      - 'conflict': existing different content, not overwritten
    """
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            existing = None
        normalized = _strip_variable_meta(payload, variable_fields)
        normalized_existing = _strip_variable_meta(existing, variable_fields) if isinstance(existing, dict) else None
        if normalized_existing is not None and normalized == normalized_existing:
            return "skipped"
        return "conflict"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return "written"


@dataclass
class PipelineContext:
    """
    V2: 단계 간 전달 컨텍스트.
    각 단계의 독립적인 출력을 그대로 보관.
    """
    source_path: str = ""
    document_id: str = ""  # legacy
    resource_id: str = ""  # Hermes 안정 식별자
    file_hash: str = ""  # sha256:...
    provenance: dict = field(default_factory=dict)
    source_hash: str = ""
    chunks: list[dict] = field(default_factory=list)
    concepts: Dict[str, dict] = field(default_factory=dict)
    relations: List[dict] = field(default_factory=list)
    objects: List[dict] = field(default_factory=list)
    documents: List[dict] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    errors: List[str] = field(default_factory=list)
    current_stage: str = ""
    stage_results: List[dict] = field(default_factory=list)


class DocumentPipeline:
    """
    V2: 문서 처리 파이프라인 실행기.
    - 각 단계 핸들러는 결과 생성만 담당.
    - DocumentPipeline이 정본 저장과 상태 기록을 담당.
    """

    def __init__(self, registry: Optional[PipelineRegistry] = None):
        self.registry = registry or PipelineRegistry()

    def run(self, ctx: PipelineContext, stages: List[PipelineStage] = None) -> List[StageResult]:
        if stages is None:
            stages = list(PipelineStage)

        results: List[StageResult] = []
        executed_stages = set()
        for stage in stages:
            executed_stages.add(stage.value)
            ctx.current_stage = stage.value
            for handler in self.registry.get_handlers(stage):
                try:
                    result = handler(ctx)
                    results.append(result)
                    stage_record = {
                        "stage": stage.value,
                        "success": result.success,
                        "output_count": result.output_count,
                        "message": result.message,
                        "error": result.error or "",
                    }
                    ctx.stage_results.append(stage_record)
                    if not result.success:
                        ctx.errors.append(f"{stage.value}: {result.error or result.message}")
                except Exception as e:
                    err = f"{stage.value} handler exception: {e}"
                    ctx.errors.append(err)
                    results.append(StageResult(stage=stage.value, success=False, error=str(e)))
                    ctx.stage_results.append({
                        "stage": stage.value,
                        "success": False,
                        "output_count": 0,
                        "message": "",
                        "error": err,
                    })

        save_ok = True
        try:
            save_ok = self.save_results(ctx, results)
        except Exception as e:
            save_ok = False
            ctx.errors.append(f"save_results exception: {e}")

        if not save_ok:
            for st in ctx.stage_results:
                if st["stage"] == "save":
                    st["success"] = False
                    st["error"] = "save_results failed"
            if not any(e.startswith("save_results exception") for e in ctx.errors):
                ctx.errors.append("save_results exception:unknown failure")

        return results

    def run_all(self, ctx: PipelineContext) -> List[StageResult]:
        return self.run(ctx, stages=list(PipelineStage))

    def _source_hash(self, source_path: str) -> str:
        if not source_path:
            return ""
        try:
            data = Path(source_path).read_bytes()
            return hashlib.sha256(data).hexdigest()
        except Exception:
            return ""

    def _existing_objects_map(self) -> Dict[str, dict]:
        m: Dict[str, dict] = {}
        objs_dir = CANONICAL_PATHS["objects"]
        if not objs_dir.exists():
            return m
        for fp in objs_dir.glob("*.json"):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                continue
            oid = data.get("object_id")
            if oid:
                m[oid] = data
        return m

    def _build_object_payload(self, concept_id: str, concept: dict, relations: list[dict]) -> dict:
        obj = {
            "object_id": "OBJ-" + hashlib.sha256(concept_id.encode()).hexdigest()[:16],
            "concept_id": concept_id,
            "name": concept.get("name", ""),
            "definition": concept.get("definition", ""),
            "domain": concept.get("domain", ""),
            "type": concept.get("type", "knowledge_concept"),
            "aliases": concept.get("aliases", []) or [],
            "tags": concept.get("tags", {}) or {},
            "source_chunks": concept.get("source_chunks", []) or [],
            "evidence": concept.get("evidence", []) or [],
            "relations": relations or [],
            "quality": {
                "concept_confidence": concept.get("confidence", 0.5),
                "relation_summary": self._relation_summary(relations),
                "status": concept.get("quality", {}).get("status", "accepted") if isinstance(concept.get("quality"), dict) else "accepted",
            },
            "created_at": concept.get("created_at") or _now_iso(),
            "updated_at": _now_iso(),
        }
        return obj

    def _relation_summary(self, relations: list[dict]) -> dict:
        summary = {"confirmed": 0, "candidate": 0, "rejected": 0, "total": 0}
        for r in relations:
            st = r.get("status", "")
            if st in summary:
                summary[st] += 1
            summary["total"] += 1
        return summary

    def save_results(self, ctx: PipelineContext, results: List[StageResult]) -> bool:
        if not ctx.source_path:
            raise ValueError("source_path가 비어 있어 저장할 수 없음")

        if not ctx.source_hash:
            ctx.source_hash = self._source_hash(ctx.source_path)

        if not ctx.document_id:
            ctx.document_id = "DOC-" + hashlib.sha256(ctx.source_path.encode()).hexdigest()[:12]

        processed_at = _now_iso()
        stage_success = all(r.success for r in results)
        success = stage_success and not ctx.errors

        documents_dir = CANONICAL_PATHS["documents"]
        documents_dir.mkdir(parents=True, exist_ok=True)
        doc_file = documents_dir / f"{ctx.document_id}.json"

        document_payload = {
            "document_id": ctx.document_id,
            "source_hash": ctx.source_hash,
            "pipeline_version": "2.0",
            "processed_at": processed_at,
            "status": "completed" if success else "failed",
            "chunks": [c.get("chunk_id") for c in ctx.chunks if isinstance(c, dict)],
            "knowledge_objects": [o.get("object_id") for o in ctx.objects if isinstance(o, dict)],
            "errors": ctx.errors,
            "failure_type": "" if success else "pipeline_error",
            "retry_count": 0,
            "extra": {
                "source_path": ctx.source_path,
                "metadata": ctx.metadata,
            },
        }
        _write_preserving_legacy(doc_file, document_payload)

        chunks_dir = CANONICAL_PATHS["chunks"]
        concepts_dir = CANONICAL_PATHS["concepts"]
        relations_dir = CANONICAL_PATHS["relations"]
        objects_dir = CANONICAL_PATHS["objects"]

        chunk_written = 0
        chunk_skipped = 0
        chunk_conflict = 0
        for c in ctx.chunks:
            if not isinstance(c, dict):
                continue
            cid = c.get("chunk_id")
            if not cid:
                continue
            fp = chunks_dir / f"{cid}.json"
            outcome = _write_preserving_legacy(fp, c)
            if outcome == "written":
                chunk_written += 1
            elif outcome == "skipped":
                chunk_skipped += 1
            else:
                chunk_conflict += 1

        concept_written = 0
        concept_skipped = 0
        concept_conflict = 0
        for cid, c in ctx.concepts.items():
            if not cid:
                continue
            fp = concepts_dir / f"{cid}.json"
            outcome = _write_preserving_legacy(fp, c, variable_fields=_VARIABLE_META_FIELDS)
            if outcome == "written":
                concept_written += 1
            elif outcome == "skipped":
                concept_skipped += 1
            else:
                concept_conflict += 1

        relation_written = 0
        relation_skipped = 0
        relation_conflict = 0
        for idx, r in enumerate(ctx.relations):
            if not isinstance(r, dict):
                continue
            rid = r.get("relation_id") or f"REL-{ctx.document_id}-{idx:04d}"
            fp = relations_dir / f"{rid}.json"
            outcome = _write_preserving_legacy(fp, r)
            if outcome == "written":
                relation_written += 1
            elif outcome == "skipped":
                relation_skipped += 1
            else:
                relation_conflict += 1

        existing_objects = self._existing_objects_map()
        object_written = 0
        object_skipped = 0
        object_conflict = 0
        concept_index = {cid: c for cid, c in ctx.concepts.items() if cid}
        for o in ctx.objects:
            if not isinstance(o, dict):
                continue
            oid = o.get("object_id")
            concept_id = o.get("concept_id")
            if not oid or not concept_id:
                continue
            payload = self._build_object_payload(
                concept_id,
                concept_index.get(concept_id, {}),
                o.get("relations", []) or [],
            )
            fp = objects_dir / f"{oid}.json"
            if fp.exists():
                existing = existing_objects.get(oid)
                if existing is not None:
                    existing_core = _strip_variable_meta(existing, _VARIABLE_META_FIELDS_OBJ)
                    payload_core = _strip_variable_meta(payload, _VARIABLE_META_FIELDS_OBJ)
                    if existing_core == payload_core:
                        object_skipped += 1
                        continue
                object_conflict += 1
                continue
            fp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            object_written += 1

        save_errors = []
        if chunk_conflict:
            save_errors.append(f"chunk_conflict:{chunk_conflict}:same_id_with_different_content")
        if concept_conflict:
            save_errors.append(f"concept_conflict:{concept_conflict}:same_id_with_different_content")
        if relation_conflict:
            save_errors.append(f"relation_conflict:{relation_conflict}:same_id_with_different_content")
        if object_conflict:
            save_errors.append(f"object_conflict:{object_conflict}:same_id_with_different_content")
        ctx.errors.extend(save_errors)

        stage_results = [
            {"stage": "PARSE", "success": any(s["stage"] == "parse" and s["success"] for s in ctx.stage_results), "error": ""},
            {"stage": "CHUNK", "success": any(s["stage"] == "chunk" and s["success"] for s in ctx.stage_results), "error": ""},
            {"stage": "EXTRACT", "success": any(s["stage"] == "extract" and s["success"] for s in ctx.stage_results), "error": ""},
            {"stage": "LINK", "success": any(s["stage"] == "link" and s["success"] for s in ctx.stage_results), "error": ""},
            {"stage": "RANK", "success": any(s["stage"] == "rank" and s["success"] for s in ctx.stage_results), "error": ""},
            {"stage": "MERGE", "success": any(s["stage"] == "merge" and s["success"] for s in ctx.stage_results), "error": ""},
            {"stage": "SAVE", "success": len(save_errors) == 0, "error": "; ".join(save_errors) if save_errors else ""},
            {"stage": "INDEX", "success": True, "error": ""},
        ]
        executed_stages = {s["stage"].lower() for s in ctx.stage_results}
        for s in stage_results:
            if s["stage"].lower() not in executed_stages:
                s["success"] = True
                s["error"] = ""
        ctx.stage_results = stage_results

        pipeline_state_dir = CANONICAL_PATHS["pipeline_state"]
        state_file = pipeline_state_dir / f"{ctx.document_id}.json"
        state_payload = {
            "document_id": ctx.document_id,
            "source_hash": ctx.source_hash,
            "pipeline_version": "2.0",
            "processed_at": processed_at,
            "status": "completed" if success and not save_errors else "failed",
            "stages": stage_results,
            "chunks": [c.get("chunk_id") for c in ctx.chunks if isinstance(c, dict)],
            "knowledge_objects": [o.get("object_id") for o in ctx.objects if isinstance(o, dict)],
            "errors": ctx.errors,
            "failure_type": "" if success and not save_errors else "pipeline_error",
            "retry_count": 0,
            "extra": {
                "source_path": ctx.source_path,
                "metadata": ctx.metadata,
                "counts": {
                    "chunks": len(ctx.chunks),
                    "concepts": len(ctx.concepts),
                    "relations": len(ctx.relations),
                    "objects": len(ctx.objects),
                },
                "write_stats": {
                    "chunk_written": chunk_written,
                    "chunk_skipped": chunk_skipped,
                    "chunk_conflict": chunk_conflict,
                    "concept_written": concept_written,
                    "concept_skipped": concept_skipped,
                    "concept_conflict": concept_conflict,
                    "relation_written": relation_written,
                    "relation_skipped": relation_skipped,
                    "relation_conflict": relation_conflict,
                    "object_written": object_written,
                    "object_skipped": object_skipped,
                    "object_conflict": object_conflict,
                },
            },
        }
        self._atomic_write_json(state_file, state_payload)

        index_ok = True
        try:
            self._update_runtime_registry(ctx, state_payload)
        except Exception as registry_err:
            index_ok = False
            ctx.errors.append(f"registry_update_exception:{registry_err}")
            stage_results[-1]["success"] = False
            stage_results[-1]["error"] = f"registry_update_exception:{registry_err}"
            state_payload["status"] = "failed"
            state_payload["failure_type"] = "pipeline_error"
            self._atomic_write_json(state_file, state_payload)

        return index_ok

    def _atomic_write_json(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    def _update_runtime_registry(self, ctx: PipelineContext, state_payload: dict) -> None:
        RUNTIME_REGISTRY.parent.mkdir(parents=True, exist_ok=True)
        if RUNTIME_REGISTRY.exists():
            try:
                registry_data = json.loads(RUNTIME_REGISTRY.read_text(encoding="utf-8"))
            except Exception:
                registry_data = {}
        else:
            registry_data = {}

        if "objects" not in registry_data or not isinstance(registry_data["objects"], dict):
            registry_data["objects"] = {}

        doc_meta = {
            "document_id": ctx.document_id,
            "source_path": ctx.source_path,
            "source_hash": ctx.source_hash,
            "status": state_payload.get("status", "unknown"),
            "processed_at": state_payload.get("processed_at"),
            "objects": state_payload.get("knowledge_objects", []),
        }
        registry_data["objects"][ctx.document_id] = doc_meta
        registry_data["updated_at"] = datetime.now(timezone.utc).isoformat()
        registry_data["canonical_path"] = str(RUNTIME_REGISTRY)

        counts = state_payload.get("extra", {}).get("counts", {})
        registry_data.setdefault("stats", {})
        registry_data["stats"]["total_objects"] = len(registry_data.get("objects", {}))
        registry_data["stats"]["total_chunks"] = counts.get("chunks", 0)
        registry_data["stats"]["total_concepts"] = counts.get("concepts", 0)
        registry_data["stats"]["total_relations"] = counts.get("relations", 0)

        self._atomic_write_json(RUNTIME_REGISTRY, registry_data)


def build_default_context(source_path: str) -> PipelineContext:
    """기본 컨텍스트 생성. DOC- 식별자 자동 생성."""
    doc_id = "DOC-" + hashlib.sha256(source_path.encode()).hexdigest()[:12]
    return PipelineContext(source_path=source_path, document_id=doc_id)
