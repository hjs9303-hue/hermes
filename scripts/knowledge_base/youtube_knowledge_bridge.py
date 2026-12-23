#!/usr/bin/env python3
"""
youtube_knowledge_bridge.py
목적: youtube_assets → 5435 knowledge_objects/concepts/relations 지식화 브리지.
원칙: 영상 자체를 concepts에 넣지 않고, 영상에서 추출된 개념만 concepts와 연결.
정보 보존 원칙: 원문의 조건/수치/실패조건/예외/사례/원칙을 concept/object/evidence로 분리 저장.
"""

import os
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

# 261221-YT-RSS1: rss_knowledge_harvester 등 외부에서 단독 import해도 libs를 찾게 한다
import sys as _sys
from pathlib import Path as _Path
_HERMES_HOME = _Path(__file__).resolve().parent.parent.parent
if str(_HERMES_HOME) not in _sys.path:
    _sys.path.insert(0, str(_HERMES_HOME))

from libs.core.pipeline_status import PipelineStatus
from libs.core.db_config import normalize_source

logger = logging.getLogger("YouTubeKnowledgeBridge")
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
logger.addHandler(handler)
logger.setLevel(logging.INFO)

BRIDGE_DIR = Path(__file__).resolve().parent
HERMES_HOME = BRIDGE_DIR.parent.parent
SAVE_MODULE_PATH = HERMES_HOME / "scripts" / "knowledge_base" / "save_to_5435.py"

_save_module = None


def _get_save_module():
    global _save_module
    if _save_module is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("save_to_5435", SAVE_MODULE_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _save_module = mod
    return _save_module


# 정보 단위 분류 패턴
_CLAIM_PATTERNS = {
    "number": re.compile(r"(?:약\s*)?[\d,]+(?:\.\d+)?\s*(?:%|원|달러|엔|회|일|주|개월|년|배|만|억|조|pips?)", re.IGNORECASE),
    "condition": re.compile(r"(?:조건|경우|때|상황|전제|한정|지속|이후|이전|까지|동안|떨어|올라|사|판|매수|매도|진입|청산|분할|누적|배분|기준|한도|범위)"),
    "failure": re.compile(r"(?:실패|손실|무효|불가|금지|피하는|주의|위험|방지|차단|잃|물려|훅|빠지|리스크|손해)"),
    "exception": re.compile(r"(?:예외|제외|다만|단|하지만|제외하고|제외한다|절대|안 되는|안돼|주의)"),
    "rule": re.compile(r"(?:떨어|올라|사|판|매수|매도|진입|청산|분할|누적|배분|기준|한도|범위|수익|손절|익절|추가매수|추가매도|기계적)"),
    "principle": re.compile(r"(?:원리|개념|정의|핵심|본질|사고|체계|방법|기법|전략|접근|배우|발견)"),
}

# 개념 후보 키워드 (하드코딩 아님, transcript 내 빈도/맥락 기반 후보 생성에 사용)
_CONCEPT_SIGNALS = {
    "investment_case": ["사례", "후기", "경험", "실제", "수익", "손실", "거래", "적용", "부자", "개미", "투자"],
    "strategy": ["전략", "기법", "방법", "실행", "규칙", "체계", "프레임워크", "매수", "매도", "진입", "청산"],
    "market_analysis": ["분석", "시장", "지수", "외국인", "매수", "매도", "조정", "반등", "악재", "투자", "부동산", "주식", "코스닥", "코스피"],
    "concept": ["개념", "원리", "정의", "정의", "배우", "이해", "핵심", "본질"],
    "education": ["교육", "강의", "설명", "강사", "채널", "구독자", "소개"],
}


def _split_claims(text: str) -> list[dict]:
    """원문 텍스트를 문장 단위로 분리하고 각 문장을 최소 규칙으로 분류한다."""
    claims = []
    sentences = re.split(r'(?<=[\.\!\?。？！\n])\s*', text)
    for idx, sentence in enumerate(sentences):
        sentence = sentence.strip()
        if not sentence or len(sentence) < 3:
            continue
        parts = re.split(r'(?<=[,，、])\s*', sentence)
        for part_idx, part in enumerate(parts):
            part = part.strip()
            if not part or len(part) < 2:
                continue
            matched_types = []
            for ctype, pat in _CLAIM_PATTERNS.items():
                if pat.search(part):
                    matched_types.append(ctype)
            claim_type = matched_types[0] if matched_types else "principle"
            claims.append({
                "claim_id": f"claim-{idx+1}-{part_idx+1}",
                "claim_type": claim_type,
                "text": part,
                "matched_types": matched_types,
            })
    return claims


def _extract_video_type(title: str, transcript: str) -> str:
    text = f"{title}\n{transcript[:500]}"
    for vtype, keywords in _CONCEPT_SIGNALS.items():
        if any(k in text for k in keywords):
            return vtype
    # 2026-09-01: 시그널이 약한 영상은 concept으로 통일. 필요시 로그로 모니터링.
    return "concept"


def _fallback_id(prefix: str, key: str) -> str:
    import hashlib
    return f"{prefix}-{hashlib.sha256(key.encode()).hexdigest()[:16]}"


_CANONICAL_VIDEO_TYPE_MAP = {
    "investment_case": "investment_case",
    "concept": "knowledge_concept",
    "education": "educational_material",
    "market_analysis": "video_concept",
    "strategy": "knowledge_concept",
}


def _make_concept_payload(concept_name: str, claims: list[dict], video_type: str, video_id: str, concept_id_from=None) -> dict:
    """개념 단위로 concept payload를 생성한다. 제목이 아닌 claims 기반으로 이름 생성."""
    concept_id = concept_id_from(concept_name) if concept_id_from else _fallback_id("CON", concept_name)
    definition_parts = []
    evidence = []
    source_chunks = []
    for claim in claims:
        if claim["claim_type"] in {"principle", "condition", "rule"}:
            definition_parts.append(claim["text"])
        evidence.append({
            "claim_id": claim["claim_id"],
            "source_type": "youtube_transcript",
            "video_id": video_id,
            "text": claim["text"],
            "claim_type": claim["claim_type"],
        })
        source_chunks.append({
            "chunk_id": claim["claim_id"],
            "source_type": "youtube_transcript",
            "source_id": video_id,
            "text": claim["text"],
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
    definition = " ".join(definition_parts)[:500]

    canonical_type = _CANONICAL_VIDEO_TYPE_MAP.get(video_type)
    if not canonical_type:
        raise ValueError(f"ambiguous video_type blocked: {video_type}")

    return {
        "concept_id": concept_id,
        "name": concept_name,
        "definition": definition,
        "domain": "investment",
        "type": canonical_type,
        "aliases": [video_id],
        "tags": [video_type, "youtube"],
        "source_chunks": source_chunks,
        "evidence": evidence,
        "relations": [],
        "source_type": "youtube",
        "current_status": "운영",
    }


def _make_object_payloads(concept_id: str, claims: list[dict], video_id: str, object_id_from=None) -> list[dict]:
    """claim_type별로 knowledge_object를 분리 생성한다."""
    objects = []
    grouped = {}
    for claim in claims:
        grouped.setdefault(claim["claim_type"], []).append(claim["text"])
    for ctype, texts in grouped.items():
        object_name = f"{concept_id}-{ctype}"
        object_id = object_id_from(object_name) if object_id_from else _fallback_id("OBJ", object_name)
        objects.append({
            "object_id": object_id,
            "concept_id": concept_id,
            "name": ctype,
            "definition": "\n".join(texts)[:1200],
            "domain": "youtube",
            "type": "video_transcript",
            "aliases": [video_id],
            "tags": [ctype, "youtube"],
            "source_chunks": [
                {
                    "document_id": f"YT-{video_id}",
                    "chunk_id": f"yt-{video_id}-{ctype}",
                    "source_type": "youtube",
                    "source_id": video_id,
                    "text": "\n".join(texts),
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            ],
            "evidence": [
                {
                    "source_document": f"YT-{video_id}",
                    "source_type": "youtube",
                    "source_path": "",
                    "method": "youtube_knowledge_bridge",
                    "claim_type": ctype,
                }
            ],
            "relations": [],
        })
    return objects


def _make_relation_payloads(source_id: str, target_id: str, relation_type: str, video_id: str, reasons: list[str], relation_id_from=None) -> dict:
    relation_id = relation_id_from(source_id, target_id, relation_type) if relation_id_from else _fallback_id("REL", f"{source_id}:{target_id}:{relation_type}")
    return {
        "relation_id": relation_id,
        "source_id": source_id,
        "target_id": target_id,
        "relation_type": relation_type,
        "confidence": 0.9,
        "evidence": [
            {
                "source_document": f"YT-{video_id}",
                "source_type": "youtube",
                "source_path": "",
            }
        ],
        "source": normalize_source("youtube_knowledge_bridge"),
        "status": "active",
        "reasons": reasons,
    }


def _group_claims_to_concepts(claims: list[dict], video_type: str) -> list[dict]:
    """원문 claims를 의미 단위로 그룹핑하여 개념 후보를 생성한다. 제목 문자열 매칭을 사용하지 않는다."""
    groups = {}
    for claim in claims:
        ctype = claim["claim_type"]
        groups.setdefault(ctype, []).append(claim)

    concepts = []
    for ctype, cclaims in groups.items():
        # generic 금지: 첫 번째 claim의 의미 있는 명사구 1~2개를 이름으로 사용
        name = ctype
        for c in cclaims[:3]:
            text = c.get("text", "")
            m = re.search(r'[가-힣]{2,4}(?:의|가|은|는|을|를|에|로|으로)?', text)
            if m:
                name = m.group(0)
                break
        concepts.append({
            "name": name,
            "claims": cclaims,
            "type": ctype,
        })
    return concepts


_LLM_STRUCTURE_PROMPT = """당신은 투자 지식 구조화 전문가다.
한국어 투자 영상 원문(transcript)을 읽고 다음 JSON 구조로 반환한다.

요구사항:
1. concept.name은 원문의 실제 핵심 개념을 대표하는 이름이어야 한다. generic 금지.
2. concept.definition은 개념의 본질을 1-2문장으로 정의한다.
3. claims는 원문에서 추출한 정보 단위이다.
4. claim_type은 다음 중 하나: principle, definition, condition, rule, number, example, exception, rationale, warning, comparison
5. importance는 1(high)~3(low) 범위.
6. source_span은 원문 구간 식별자(문장 인덱스 또는 구간 문자열)를 포함한다.
7. timestamp가 발견되면 포함한다.
8. 원문에 없는 정보는 생성하지 않는다. 없으면 null 또는 빈 문자열로 둔다.
9. concept은 영상에서 실제로 독립된 개념만 생성한다. 중복 금지.
10. 하나의 concept에 여러 claim_type을 연결할 수 있다.

JSON 스키마:
{
  "concepts": [
    {
      "name": "string",
      "definition": "string",
      "domain": "investment",
      "knowledge_type": "string",
      "claims": [
        {
          "claim": "string",
          "claim_type": "principle|definition|condition|rule|number|example|exception|rationale|warning|comparison",
          "importance": 1,
          "source_span": "string",
          "timestamp": "string|null",
          "source_text": "string"
        }
      ]
    }
  ]
}

원문:
{transcript}
"""


def _extract_structured_concepts(transcript: str, video_type: str) -> dict:
    """프록시 단일 경로. task=investment_text."""
    claims = _split_claims(transcript)
    concept_groups = _group_claims_to_concepts(claims, video_type)

    from libs.core.llm_endpoint import dispatcher
    import asyncio

    async def _run_dispatcher():
        full_prompt = _LLM_STRUCTURE_PROMPT.replace("{transcript}", transcript)
        return await dispatcher.call(
            task_type="investment_text",
            prompt=full_prompt,
            # 원문은 이미 full_prompt 안에 들어 있다. data 에 또 넣으면
            # 같은 자막이 두 번 실려 토큰이 2배가 되고 background 예산(40k)을
            # 넘겨 413 이 난다(2026-12-13 실측: 60k자 1회 pt=36,432 통과,
            # 2회 중복 시 413). 계보 정보만 따로 보낸다.
            data={"video_type": video_type},
        )

    try:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        result = loop.run_until_complete(_run_dispatcher())
        loop.close()
        if "error" in result:
            raise RuntimeError(result["error"])
        content = result.get("choices", [{}])[0].get("message", {}).get("content", "")
        if not content:
            raise RuntimeError("empty content from LLM")
        content_clean = content.strip()
        if content_clean.startswith("```"):
            content_clean = re.sub(r"^```(?:json)?\s*", "", content_clean)
            content_clean = re.sub(r"\s*```$", "", content_clean)
        try:
            data = json.loads(content_clean)
            logger.info(f"JSON parsed OK, keys: {list(data.keys())}")
        except json.JSONDecodeError:
            # 1. JSON 블록 정규식 탐색
            m = re.search(r"(\{[\s\S]*\})", content_clean)
            if m:
                try:
                    data = json.loads(m.group(1))
                    logger.info("JSON parsed OK via regex extraction")
                except json.JSONDecodeError:
                    data = None
            else:
                data = None
            # 2. 비표준 백슬래시 escape 완화 후 재시도
            if data is None:
                try:
                    fixed = re.sub(r'\\([^"\\/bfnrtu])', r'\1', content_clean)
                    data = json.loads(fixed)
                    logger.info("JSON parsed OK via slash escape normalization")
                except json.JSONDecodeError as je:
                    logger.error(f"JSON parse error at pos {je.pos}: {repr(content_clean[max(0,je.pos-20):je.pos+20])}")
                    raise
        if isinstance(data, dict) and "concepts" in data:
            return {"concepts": data["concepts"], "raw_claims": claims}
        raise ValueError(f"LLM response missing concepts, got keys: {list(data.keys())}")
    except Exception as exc:
        logger.error("LLM concept extraction failed: %s", exc)
        return {
            "concepts": [
                {
                    "name": g["name"],
                    "definition": " ".join(
                        c["text"] for c in g["claims"]
                        if c["claim_type"] in {"principle", "condition", "rule"}
                    )[:500],
                    "domain": "investment",
                    "knowledge_type": g["type"],
                    "claims": g["claims"],
                }
                for g in concept_groups
            ],
            "raw_claims": claims,
        }


def _validate_concept_name(name: str) -> bool:
    """개념 이름이 generic하지 않은지 검증한다."""
    generic_patterns = [
        r"^education-\w+$",
        r"^investment_case-\w+$",
        r"^market_analysis-\w+$",
        r"^concept-\w+$",
        r"^strategy-\w+$",
    ]
    for pat in generic_patterns:
        if re.match(pat, name):
            return False
    return True


def _extract_numbers(text: str) -> set[str]:
    return set(m.group(0) for m in re.finditer(r"(?:약\s*)?[\d,]+(?:\.\d+)?\s*(?:%|원|달러|엔|회|일|주|개월|년|배|만|억|조|pips?)", text, re.IGNORECASE))


def _extract_conditions(text: str) -> set[str]:
    conds = set()
    for m in re.finditer(r"(?:조건|경우|때|상황|전제|한정|지속|이후|이전|까지|동안|떨어|올라|사|판|매수|매도|진입|청산|분할|누적|배분|기준|한도|범위)", text):
        start = max(0, m.start() - 20)
        end = min(len(text), m.end() + 20)
        conds.add(text[start:end])
    return conds


def _validate_preservation(original_text: str, structured_data: dict) -> dict:
    """원문 숫자/조건/실패조건 보존율 검증."""
    original_numbers = _extract_numbers(original_text)
    original_conditions = _extract_conditions(original_text)
    original_failures = set(m.group(0) for m in re.finditer(r"(?:실패|손실|무효|불가|금지|피하는|주의|위험|방지|차단|잃|물려|훅|빠지|리스크|손해)", original_text))

    preserved_numbers = set()
    preserved_conditions = set()
    preserved_failures = set()

    for concept in structured_data.get("concepts", []):
        text = concept.get("definition", "") + " " + " ".join(c.get("claim", "") for c in concept.get("claims", []))
        preserved_numbers.update(_extract_numbers(text))
        preserved_conditions.update(_extract_conditions(text))
        preserved_failures.update(re.findall(r"(?:실패|손실|무효|불가|금지|피하는|주의|위험|방지|차단|잃|물려|훅|빠지|리스크|손해)", text))

    number_preserved = len(original_numbers & preserved_numbers)
    condition_preserved = len(original_conditions & preserved_conditions)
    failure_preserved = len(original_failures & preserved_failures)

    return {
        "number_preservation_rate": number_preserved / len(original_numbers) if original_numbers else 1.0,
        "condition_preservation_rate": condition_preserved / len(original_conditions) if original_conditions else 1.0,
        "failure_preservation_rate": failure_preserved / len(original_failures) if original_failures else 1.0,
        "missing_numbers": list(original_numbers - preserved_numbers),
        "missing_conditions": list(original_conditions - preserved_conditions),
        "missing_failures": list(original_failures - preserved_failures),
    }


def _match_existing_concepts(conn, concept_names: list[str]) -> list[dict]:
    """기존 5435 개념과 의미 기반 매칭 (보수적)."""
    results = []
    with conn.cursor() as cur:
        cur.execute("SELECT concept_id, name, definition FROM concepts WHERE type IN ('knowledge_concept', 'investment_concept', 'economic_concept')")
        rows = cur.fetchall()
    existing = [(row[0], row[1].lower(), (row[2] or "").lower()) for row in rows]
    for name in concept_names:
        name_lower = name.lower()
        for cid, ename, edef in existing:
            if ename == name_lower:
                results.append({"concept_id": cid, "name": ename, "match_type": "exact_name"})
                break
            elif name_lower in ename or ename in name_lower:
                results.append({"concept_id": cid, "name": ename, "match_type": "substring"})
                break
    return results


def _normalize_concepts(structured: dict, video_id: str) -> list[dict]:
    """
    _extract_structured_concepts() 출력을
    _make_concept_payload() / _make_object_payloads()가 기대하는
    schema로 변환한다.
    """
    concepts = []
    for idx, concept in enumerate(structured.get("concepts", [])):
        claims = []
        for c in concept.get("claims", []):
            text = c.get("text") or c.get("claim") or ""
            claims.append({
                "claim_id": c.get("claim_id") or f"claim-{idx+1}-{len(claims)+1}",
                "claim_type": c.get("claim_type") or c.get("knowledge_type") or "principle",
                "text": text,
                "matched_types": c.get("matched_types", []),
            })
        concepts.append({
            "name": concept.get("name", ""),
            "claims": claims,
            "type": concept.get("knowledge_type") or concept.get("type") or "principle",
        })
    return concepts


def _ensure_youtube_asset(video_id, url, title, transcript_text, summary, tags, source):
    """youtube_assets에 영상 행이 있으면 유지, 없으면 삽입. idempotent."""
    import psycopg2
    from libs.core.db_config import get_knowledge_db_config
    cfg = get_knowledge_db_config()
    conn = psycopg2.connect(
        host=cfg["host"], port=int(cfg["port"]),
        dbname=cfg["dbname"], user=cfg["user"],
        password=cfg["password"], connect_timeout=5,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM youtube_assets WHERE video_id = %s", (video_id,))
            if cur.fetchone():
                conn.close()
                return
            cur.execute(
                """INSERT INTO youtube_assets (video_id, url, title, language, duration, tags, summary, transcript, source, lesson_candidate, fetched_at)
                   VALUES (%s, %s, %s, 'ko', '', %s, %s, %s, %s, false, now())""",
                (video_id, url, title, json.dumps(tags or []), summary or "", transcript_text or "", source),
            )
        conn.commit()
    except Exception:
        conn.rollback()
    finally:
        conn.close()


def save_youtube_asset_to_knowledge(
    video_id: str,
    url: str,
    title: str,
    transcript_text: str = "",
    summary: str = "",
    tags: list | None = None,
    source: str = "youtube-content skill",
) -> dict:
    """
    youtube_assets 1건을 5435 concepts/knowledge_objects/relations로 지식화한다.
    - 원문 → 정보 단위 분해 → 개념 그룹핑 → object 분리 → evidence 연결 순서로 처리한다.
    - 제목을 개념 정본으로 사용하지 않는다.
    - youtube_assets 행이 없으면 먼저 삽입한다 (4-way 완료 판정 보장).
    """
    save = _get_save_module()
    concept_id_from = save.concept_id_from
    object_id_from = save.object_id_from
    relation_id_from = save.relation_id_from
    now = datetime.now(timezone.utc).isoformat()

    # Step 0: youtube_assets 행 보장
    try:
        _ensure_youtube_asset(video_id, url, title, transcript_text, summary, tags, source)
    except Exception as asset_err:
        logger.warning("youtube_assets INSERT 건너뜀: %s", asset_err)

    created_relations = []
    matched_concepts = []
    status = PipelineStatus.SUCCESS
    error = ""

    transcript = transcript_text or summary or ""
    claims = _split_claims(transcript)
    video_type = _extract_video_type(title, transcript)

    # Step 0: LLM 구조화 시도 → 실패하면 claim 기반 fallback
    structured = _extract_structured_concepts(transcript, video_type)
    concept_groups = _normalize_concepts(structured, video_id)

    # concept name이 비어있으면 claim 기반 키워드로 채움
    for group in concept_groups:
        if not group["name"]:
            group["name"] = _group_claims_to_concepts(group["claims"], video_type)[0]["name"]

    concept_ids = []
    object_ids = []

    # Step 1: concept_groups → concepts 저장
    for group in concept_groups:
        try:
            if not _validate_concept_name(group["name"]):
                raise ValueError(f"generic concept name blocked: {group['name']}")
            concept_payload = _make_concept_payload(
                concept_name=group["name"],
                claims=group["claims"],
                video_type=video_type,
                video_id=video_id,
                concept_id_from=concept_id_from,
            )
            with save.get_connection() as conn:
                concept_id = save.save_concept(concept_payload)
                conn.commit()
            concept_ids.append(concept_id)
        except Exception as exc:
            status = PipelineStatus.FAILED
            error = f"concept failed: {exc}"
            break

    # Step 2: 각 concept별 object 분리 저장
    if status != PipelineStatus.FAILED and concept_ids:
        claim_idx = 0
        for group_idx, group in enumerate(concept_groups):
            if group_idx >= len(concept_ids):
                break
            concept_id = concept_ids[group_idx]
            group_claims = group["claims"]
            try:
                obj_payloads = _make_object_payloads(concept_id, group_claims, video_id, object_id_from)
                for obj in obj_payloads:
                    with save.get_connection() as conn:
                        save._upsert_knowledge_object(conn, obj)
                        conn.commit()
                    object_ids.append(obj["object_id"])
            except Exception as exc:
                status = PipelineStatus.FAILED
                error = f"object failed: {exc}"
                break

    # Step 3: 의미 기반 relation 생성 (concept↔concept + concept↔object + concept↔evidence)
    if status != PipelineStatus.FAILED:
        try:
            with save.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT concept_id, name FROM concepts WHERE type IN ('knowledge_concept', 'investment_concept', 'economic_concept')"
                    )
                    existing = {row[1].lower(): row[0] for row in cur.fetchall()}
                    # Step 3b: concept↔object relations
                    cur.execute(
                        "SELECT object_id, concept_id FROM knowledge_objects WHERE concept_id = ANY(%s)",
                        (concept_ids,),
                    )
                    obj_map = {row[1]: row[0] for row in cur.fetchall()}

            # Step 3c: youtube_assets ↔ concepts 연결 (has_evidence = 1)
            with conn.cursor() as cur:
                cur.execute(
                    """UPDATE youtube_assets SET concept_ids = %s WHERE video_id = %s""",
                    (json.dumps(concept_ids), video_id),
                )
            conn.commit()

            for i, cid in enumerate(concept_ids):
                if i >= len(concept_groups):
                    continue
                group_name = concept_groups[i]["name"].lower()
                for ename, ecid in existing.items():
                    if ename in group_name or group_name in ename:
                        if ecid == cid:
                            continue
                        matched_concepts.append(ecid)
                        rel = _make_relation_payloads(
                            source_id=cid,
                            target_id=ecid,
                            relation_type="references",
                            video_id=video_id,
                            reasons=[f"concept match: {concept_groups[i]['name']} ~= {ename}"],
                            relation_id_from=relation_id_from,
                        )
                        with save.get_connection() as conn:
                            save._upsert_relation(conn, rel)
                            conn.commit()
                        created_relations.append(rel["relation_id"])
                        break

                # concept↔object relation: schema only supports concept↔concept
                # knowledge_objects.concept_id already links object to concept
        except Exception as exc:
            status = PipelineStatus.FAILED
            error = f"relation failed: {exc}"

    return {
        "video_id": video_id,
        "video_concept_ids": concept_ids if status != PipelineStatus.FAILED else [],
        "object_ids": object_ids,
        "matched_concepts": len(matched_concepts),
        "matched_concept_ids": matched_concepts,
        "relations_created": len(created_relations),
        "relation_ids": created_relations,
        "status": status,
        "error": error,
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="youtube knowledge bridge runner")
    parser.add_argument("--video-id", required=True)
    parser.add_argument("--url", default="")
    parser.add_argument("--title", default="")
    parser.add_argument("--transcript", default="")
    parser.add_argument("--summary", default="")
    parser.add_argument("--tags", default="youtube")
    parser.add_argument("--source", default="youtube-content skill")
    args = parser.parse_args()
    res = save_youtube_asset_to_knowledge(
        video_id=args.video_id,
        url=args.url or f"https://www.youtube.com/watch?v={args.video_id}",
        title=args.title or f"YouTube:{args.video_id}",
        transcript_text=args.transcript,
        summary=args.summary,
        tags=[t.strip() for t in args.tags.split(",") if t.strip()] or ["youtube"],
        source=args.source,
    )
    print(res)
