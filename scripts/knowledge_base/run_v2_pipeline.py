"""
run_v2_pipeline: V2 파이프라인 등록 + 실제 파일 1개 시험.
"""
import sys
import json
import hashlib
from pathlib import Path

from pipeline_registry import PipelineRegistry, PipelineStage, registry
from document_pipeline_core import DocumentPipeline, build_default_context
from v2_pipeline_handlers import (
    handle_parse,
    handle_chunk,
    handle_extract,
    handle_link,
    handle_rank,
    handle_merge,
)


def _normalize_content(content: str) -> str:
    if not isinstance(content, str):
        return str(content)
    content = content.strip()
    if not (content.startswith("{") or content.startswith("[")):
        # [p.X] 페이지 마커는 정상 텍스트로 처리
        if content.startswith("[p."):
            return content
        return content
    try:
        obj = json.loads(content)
    except Exception:
        return content[:200]
    if isinstance(obj, dict) and "headers" in obj:
        headers = obj.get("headers", [])
        sample = obj.get("sample", [])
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
        return "\n".join(parts) if parts else content[:200]
    return content[:200]


def register_handlers(reg: PipelineRegistry):
    """V2 단계 핸들러 등록."""
    reg.register(PipelineStage.PARSE, handle_parse)
    reg.register(PipelineStage.CHUNK, handle_chunk)
    reg.register(PipelineStage.EXTRACT, handle_extract)
    reg.register(PipelineStage.LINK, handle_link)
    reg.register(PipelineStage.RANK, handle_rank)
    reg.register(PipelineStage.MERGE, handle_merge)


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser(description="V2 지식 파이프라인 시험")
    parser.add_argument("--input", required=True, help="입력 파일 경로")
    parser.add_argument("--stages", nargs="+", default=None, help="실행 단계 (기본: 전체)")
    parser.add_argument("--mock-parse", action="store_true", help="파일 대신 bitcoin_run2_parsed.json 사용")
    args = parser.parse_args()

    # 핸들러 등록
    register_handlers(registry)

    # 컨텍스트 생성
    ctx = build_default_context(args.input)

    # 파이프라인 실행
    pipe = DocumentPipeline(registry)
    stages = None
    if args.stages:
        stages = [PipelineStage(s) for s in args.stages]

    if args.mock_parse:
        # Parser 대신 parsed.json 사용
        parsed_path = Path(__file__).parent.parent.parent / "knowledge" / "objects" / "bitcoin_run2_parsed.json"
        if not parsed_path.exists():
            parsed_path = Path(__file__).parent / "bitcoin_run2_parsed.json"
        data = json.loads(parsed_path.read_text(encoding="utf-8"))
        docs = []
        for obj in data.get("objects", []):
            doc_id = "DOC-" + hashlib.sha256(
                (obj.get("source", {}).get("path", args.input) if isinstance(obj.get("source"), dict) else args.input).encode()
            ).hexdigest()[:12]
            raw_content = obj.get("content", "")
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
                "title": obj.get("title", ""),
                "obj_type": obj.get("obj_type", "text"),
                "confidence": obj.get("confidence", 0.7),
                "source_path": obj.get("source", {}).get("path", args.input) if isinstance(obj.get("source"), dict) else args.input,
                "metadata": {
                    "char_count": obj.get("char_count", 0),
                    "word_count": obj.get("word_count", 0),
                    "language": obj.get("language", "ko"),
                }
            })
        ctx.chunks = docs
        ctx.metadata.update(data.get("metadata", {}))
        ctx.stage_results.append({
            "stage": "parse",
            "success": True,
            "output_count": len(docs),
            "message": "mock parse",
            "error": "",
        })
        results = pipe.run(ctx, stages=[s for s in stages or list(PipelineStage) if s != PipelineStage.PARSE])
    else:
        results = pipe.run(ctx, stages=stages)

    # 결과 요약
    print(f"문서: {ctx.source_path}")
    print(f"DOC-: {ctx.document_id}")
    print()
    for r in results:
        status = "통과" if r.success else "실패"
        print(f"[{status}] {r.stage}: {r.output_count}개, {r.message}")
        if r.error:
            print(f"       오류: {r.error}")

    print()
    overall = all(s.get("success", False) for s in ctx.stage_results) if ctx.stage_results else False
    print(f"파이프라인 상태: {'완료' if overall else '실패'}")
    print(f"오류: {len(ctx.errors)}")
    for e in ctx.errors:
        print(f"  - {e}")

    # 식별자 연결 요약
    print()
    print("=== 식별자 연결 ===")
    doc_ids = set()
    chunk_ids = set()
    concept_ids = set()
    relation_ids = set()
    object_ids = set()

    for d in ctx.chunks:
        if isinstance(d, dict) and "document_id" in d:
            doc_ids.add(d["document_id"])
            chunk_ids.add(d.get("chunk_id", ""))

    for cid, c in ctx.concepts.items():
        concept_ids.add(cid)
        for sc in c.get("source_chunks", []):
            doc_ids.add(sc.get("document_id", ""))
            chunk_ids.add(sc.get("chunk_id", ""))

    for r in ctx.relations:
        relation_ids.add(r.get("relation_id", ""))

    for o in ctx.objects:
        object_ids.add(o.get("object_id", ""))
        concept_ids.add(o.get("concept_id", ""))
        for r in o.get("relations", []):
            relation_ids.add(r.get("relation_id", ""))

    print(f"DOC-: {len(doc_ids)}개")
    print(f"CHK-: {len(chunk_ids)}개")
    print(f"CON-: {len(concept_ids)}개")
    print(f"REL-: {len(relation_ids)}개")
    print(f"OBJ-: {len(object_ids)}개")

    # 결과 저장
    result_path = Path(__file__).parent / "v2_pipeline_result.json"
    result_data = {
        "source_path": ctx.source_path,
        "document_id": ctx.document_id,
        "results": [
            {"stage": r.stage, "success": r.success, "output_count": r.output_count, "message": r.message, "error": r.error}
            for r in results
        ],
        "stage_results": ctx.stage_results,
        "errors": ctx.errors,
        "doc_count": len(doc_ids),
        "chunk_count": len(chunk_ids),
        "concept_count": len(concept_ids),
        "relation_count": len(relation_ids),
        "object_count": len(object_ids),
    }
    result_path.write_text(json.dumps(result_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n결과 저장: {result_path}")
    
    # 4단계 브리지: concepts + relations를 5435에 저장
    try:
        import sys as _sys
        from pathlib import Path as _Path
        _bridge_dir = _Path(__file__).resolve().parent
        _hermes_home = _bridge_dir.parent.parent
        _sys.path.insert(0, str(_bridge_dir))
        _sys.path.insert(0, str(_hermes_home))
        from save_to_5435 import save_concept, save_relation, _CANONICAL_RELATION_TYPES
        
        # concepts 먼저 저장
        concepts_saved = 0
        for concept_id, concept in ctx.concepts.items():
            try:
                payload = {
                    'concept_id': concept_id,
                    'name': concept.get('name', ''),
                    'type': concept.get('type', 'knowledge_concept'),
                    'domain': concept.get('domain', 'general'),
                    'definition': concept.get('definition', ''),
                    'source_type': 'v2_pipeline',
                    'source_document': ctx.document_id,
                    'tags': concept.get('tags', []),
                    'aliases': concept.get('aliases', []),
                }
                save_concept(payload)
                concepts_saved += 1
            except Exception as exc:
                print(f"  concept 저장 실패 {concept_id}: {exc}")
        
        # relations 저장
        relations_saved = 0
        for rel in ctx.relations:
            rel_type = rel.get('relation', '')
            if rel_type not in _CANONICAL_RELATION_TYPES:
                continue
            payload = {
                'relation_id': rel.get('relation_id', ''),
                'source_id': rel.get('source_id', ''),
                'target_id': rel.get('target_id', ''),
                'relation_type': rel_type,
                'status': 'confirmed' if rel.get('confidence', 0) >= 0.75 else 'candidate',
                'source': 'run_v2_pipeline',
                'confidence': rel.get('confidence', 0.5),
            }
            save_relation(payload)
            relations_saved += 1
        
        print(f"5435 concepts 저장: {concepts_saved}개")
        print(f"5435 relations 저장: {relations_saved}개")
    except Exception as exc:
        print(f"4단계 브리지 실패: {exc}")
        import traceback
        traceback.print_exc()
