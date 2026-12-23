#!/usr/bin/env python3
"""
investment_validation_normalizer.py — 공통 의미 정규화층

원본 evidence/condition_chain은 건드리지 않고,
자료 유형별로 다른 구조를 3축 판정용 공통 입력으로 변환한다.

사용:
  from investment_validation_normalizer import normalize_for_judgment
  judgment_input = normalize_for_judgment(concept)
"""
from __future__ import annotations

import json
import re
from typing import Any


def _to_list(val: Any) -> list[Any]:
    if val is None:
        return []
    if isinstance(val, list):
        return val
    return [val]


def normalize_for_judgment(concept: dict[str, Any]) -> dict[str, Any]:
    ctype = concept.get("type")
    evidence = concept.get("evidence") or {}
    
    # evidence가 list인 경우 첫 항목 추출 (구조 불일치 해소)
    if isinstance(evidence, list):
        if evidence and isinstance(evidence[0], dict):
            evidence = evidence[0]
        else:
            evidence = {}
    
    condition_chain = concept.get("condition_chain")
    source_chunks = concept.get("source_chunks") or []

    observed_facts: list[Any] = []
    author_judgment: list[Any] = []
    condition_items: list[Any] = []
    asset: str | None = None

    if ctype == "trade_experience":
        # evidence: 단일 object, condition_chain: list[dict] (flat)
        observed_facts = _to_list(evidence.get("observed_facts"))
        author_judgment = _to_list(evidence.get("author_judgment"))
        condition_items = _to_list(condition_chain)

    elif ctype == "investment_case":
        # evidence: 단일 object, condition_chain: list[dict] (nested action/condition)
        observed_facts = _to_list(evidence.get("observed_facts"))
        author_judgment = _to_list(evidence.get("author_judgment"))
        condition_items = _to_list(condition_chain)

    elif ctype == "observation_candidate":
        # evidence: object 또는 list[object] 모두 허용
        if isinstance(evidence, list) and evidence:
            first = evidence[0]
        elif isinstance(evidence, dict):
            first = evidence
        else:
            first = {}
        
        # observed_facts가 JSON 문자열일 수 있음 → 파싱
        raw_observed = first.get("observed_facts")
        if isinstance(raw_observed, str):
            try:
                observed_facts_dict = json.loads(raw_observed)
            except json.JSONDecodeError:
                observed_facts_dict = {}
        elif isinstance(raw_observed, dict):
            observed_facts_dict = raw_observed
        else:
            observed_facts_dict = {}
        
        observed_facts = _to_list(observed_facts_dict)
        author_judgment = _to_list(first.get("author_judgment"))
        condition_items = _to_list(
            first.get("condition_chain") or condition_chain
        )
        
        # observed_facts dict에서 asset 추출
        if not asset and isinstance(observed_facts_dict, dict):
            asset = observed_facts_dict.get("asset")

    else:
        # 알 수 없는 타입: 원본 보존 후 자료부족으로 처리
        return {
            "concept_id": concept.get("concept_id"),
            "type": ctype,
            "normalized": False,
            "reason": f"unknown_type:{ctype}",
            "observed_facts": [],
            "author_judgment": [],
            "condition_chain": [],
            "asset": evidence.get("asset") if isinstance(evidence, dict) else None,
            "action": evidence.get("action") if isinstance(evidence, dict) else None,
            "result": evidence.get("result") if isinstance(evidence, dict) else None,
            "source_chunks": source_chunks,
        }

    asset = evidence.get("asset") if isinstance(evidence, dict) else None
    asset_source = None
    
    if asset:
        asset_source = "structural"  # evidence.asset 필드에 값 존재
    else:
        combined = " ".join(
        extract_text(v) for v in [observed_facts, author_judgment, condition_items, source_chunks] if v
    )
        # 원문에서 직접 자산 명시 확인
        upper = combined.upper()
        if "BTC" in upper or "비트코인" in combined or "비트" in combined:
            asset = "BTC"
            asset_source = "direct_text"
        elif "TSLA" in upper or "테슬라" in combined:
            asset = "TSLA"
            asset_source = "direct_text"
        elif "ETH" in upper or "이더리움" in combined or "이더" in combined:
            asset = "ETH"
            asset_source = "direct_text"
        elif "SOL" in upper or "솔라나" in combined:
            asset = "SOL"
            asset_source = "direct_text"
        elif "DOGE" in upper or "도지" in combined:
            asset = "DOGE"
            asset_source = "direct_text"
        elif "XRP" in upper or "리플" in combined:
            asset = "XRP"
            asset_source = "direct_text"
        elif "ADA" in upper or "에이다" in combined:
            asset = "ADA"
            asset_source = "direct_text"
        else:
            # K suffix만 있는 경우: 추론값으로 표시
            if re.search(r'\d+K', combined):
                asset = infer_asset_from_text(combined)
                asset_source = "inferred" if asset else None
            else:
                asset = None
                asset_source = None

    return {
        "concept_id": concept.get("concept_id"),
        "type": ctype,
        "normalized": True,
        "reason": None,
        "observed_facts": observed_facts,
        "author_judgment": author_judgment,
        "condition_chain": condition_items,
        "asset": asset,
        "asset_source": asset_source,
        "action": evidence.get("action") if isinstance(evidence, dict) else None,
        "result": evidence.get("result") if isinstance(evidence, dict) else None,
        "source_chunks": source_chunks,
    }


def extract_text(field: Any) -> str:
    """list/dict에서 텍스트만 추출."""
    if field is None:
        return ""
    if isinstance(field, str):
        return field
    if isinstance(field, list):
        parts = []
        for item in field:
            parts.append(extract_text(item))
        return " ".join(parts)
    if isinstance(field, dict):
        # condition_chain nested 구조 처리
        if "content" in field:
            return str(field.get("content", ""))
        if "condition" in field and isinstance(field["condition"], dict):
            return str(field["condition"].get("content", ""))
        if "action" in field and isinstance(field["action"], dict):
            return str(field["action"].get("content", ""))
        return " ".join(str(v) for v in field.values())
    return str(field)




def infer_asset_from_text(text: str) -> str | None:
    """원문 텍스트에서 자산 심볼 추론."""
    if not text:
        return None
    upper = text.upper()
    if "TSLA" in upper or "테슬라" in text:
        return "TSLA"
    if "BTC" in upper or "비트코인" in text or "비트" in text:
        return "BTC"
    if "ETH" in upper or "이더리움" in text or "이더" in text:
        return "ETH"
    if "SOL" in upper or "솔라나" in text:
        return "SOL"
    if "DOGE" in upper or "도지" in text:
        return "DOGE"
    if "XRP" in upper or "리플" in text:
        return "XRP"
    if "ADA" in upper or "에이다" in text:
        return "ADA"
    if re.search(r'\d+K', text):
        return "BTC"
    return None

def check_missing_fields(judgment_input: dict[str, Any]) -> list[str]:
    """필수 필드 누락 검사."""
    missing = []
    if not judgment_input.get("source_chunks"):
        missing.append("source_chunks")
    if not judgment_input.get("observed_facts"):
        missing.append("observed_facts")
    if not judgment_input.get("author_judgment"):
        missing.append("author_judgment")
    # asset은 quality_gate에서 별도 검사
    # result는 미확인일 수 있으므로 필수 아님
    return missing
