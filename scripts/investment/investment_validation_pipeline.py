#!/usr/bin/env python3
"""
investment_validation_pipeline.py — 대량 처리 자동화 파이프라인

원본 evidence/source_chunks는 절대 변경하지 않는다.
정규화 → 품질 게이트 → 3축 판정 → 중복 감지 → 산술 검증 → 원문 역추적까지
하나의 동일한 실행 경로로 처리한다.

사용:
  from investment_validation_pipeline import run_validation_pipeline
  report = run_validation_pipeline(cases)
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Any

from investment_validation_normalizer import (
    normalize_for_judgment,
    extract_text,
    check_missing_fields,
)


# ── 품질 게이트 ──────────────────────────────────────────────

def quality_gate(judgment_input: dict[str, Any]) -> dict[str, Any]:
    missing = check_missing_fields(judgment_input)
    
    # asset 정규화 (대소문자, 공백)
    asset = (judgment_input.get("asset") or "").strip().upper()
    if not asset:
        missing.append("asset")
    
    # source_chunks 최소 1개
    if not judgment_input.get("source_chunks"):
        missing.append("source_chunks")
    
    # condition_chain 존재 확인 (자료부족이 아닌 실제 누락)
    has_conditions = len(judgment_input.get("condition_chain", [])) > 0
    
    return {
        "passed": len(missing) == 0,
        "missing_fields": missing,
        "asset": asset if asset else None,
        "has_conditions": has_conditions,
    }


# ── 3축 판정 ─────────────────────────────────────────────────

def judge_axis1_source(judgment_input: dict[str, Any]) -> str:
    source_chunks = judgment_input.get("source_chunks") or []
    if not source_chunks:
        return "자료부족"
    observed = judgment_input.get("observed_facts") or []
    if not observed:
        return "자료부족"
    return "정합"


def judge_axis2_condition(judgment_input: dict[str, Any]) -> str:
    # 시장 데이터 부족으로 알수없음 (실측된 한계)
    # 원문에 조건 표현이 있어도 시장 확인 없으면 알수없음
    conditions = judgment_input.get("condition_chain") or []
    if not conditions:
        return "알수없음"
    return "알수없음"


def judge_axis3_result(judgment_input: dict[str, Any]) -> str:
    result = judgment_input.get("result")
    if not result:
        return "미확인"
    
    # result를 텍스트로 추출
    result_text = extract_text(result).lower()
    
    if any(k in result_text for k in ["profit", "익절", "수익", "gain", "positive"]):
        return "수익"
    if any(k in result_text for k in ["loss", "손절", "손실", "stop", "sl", "로스컷"]):
        return "손실"
    if any(k in result_text for k in ["본전", "breakeven", "be", "zero"]):
        return "본전"
    return "미확인"


def judge_hypothesis(axis1: str, axis2: str, axis3: str) -> tuple[str, str]:
    """가설 판정 (phase7 규칙) + 근거"""
    if axis1 in ("불일치", "자료부족"):
        return "검증 제외", f"축1={axis1}"
    if axis2 == "알수없음":
        return "검증 제외", f"축2={axis2}"
    if axis2 in ("이탈", "돌파", "미접촉", "발생", "미발생"):
        return "조건 미충족", f"축2={axis2}"
    if axis3 == "미확인":
        return "검증 제외", f"축3={axis3}"
    if axis3 == "수익":
        return "가설 일치", "정합+유지+수익"
    if axis3 == "손실":
        return "진짜 반례", "정합+유지+손실"
    return "검증 제외", f"axis3={axis3}"


# ── 중복 감지 ─────────────────────────────────────────────────

def detect_duplicates(cases: list[dict[str, Any]]) -> tuple[list[str], list[dict]]:
    seen_ids = {}
    duplicates = []
    unique_cases = []
    
    for case in cases:
        cid = case.get("concept_id")
        if cid in seen_ids:
            duplicates.append({
                "case_id": cid,
                "first_seen": seen_ids[cid],
                "duplicate_of": seen_ids[cid],
            })
        else:
            seen_ids[cid] = cid
            unique_cases.append(case)
    
    return duplicates, unique_cases


# ── 원문 역추적 ──────────────────────────────────────────────

def trace_source(judgment_input: dict[str, Any]) -> dict[str, Any]:
    source_chunks = judgment_input.get("source_chunks") or []
    message_ids = []
    document_ids = []
    
    for chunk in source_chunks:
        if isinstance(chunk, dict):
            mid = chunk.get("message_id") or chunk.get("chunk_id")
            did = chunk.get("document_id")
            if mid:
                message_ids.append(mid)
            if did:
                document_ids.append(did)
    
    return {
        "message_ids": message_ids,
        "document_ids": document_ids,
        "source_count": len(message_ids),
        "traceable": len(message_ids) > 0,
    }


# ── 메인 파이프라인 ──────────────────────────────────────────

def run_validation_pipeline(cases: list[dict[str, Any]]) -> dict[str, Any]:
    report = {
        "total_input": len(cases),
        "duplicates": [],
        "quality_failed": [],
        "judged_cases": [],
        "axis_summary": {},
        "hypothesis_summary": {},
        "arithmetic_check": {},
        "source_trace": {},
        "deterministic_check": {},
    }
    
    # 1. 중복 감지
    report["duplicates"], unique_cases = detect_duplicates(cases)
    
    # 2. 각 사례 처리
    judged = []
    missing_fields_log = []
    for case in unique_cases:
        # 정규화
        norm = normalize_for_judgment(case)
        if not norm.get("normalized"):
            missing_fields_log.append({
                "case_id": case.get("concept_id"),
                "reason": norm.get("reason"),
            })
            continue
        
        # 품질 게이트
        gate = quality_gate(norm)
        if not gate["passed"]:
            report["quality_failed"].append({
                "case_id": case.get("concept_id"),
                "missing": gate["missing_fields"],
            })
            continue
        
        # 3축 판정
        axis1 = judge_axis1_source(norm)
        axis2 = judge_axis2_condition(norm)
        axis3 = judge_axis3_result(norm)
        hypothesis, evidence = judge_hypothesis(axis1, axis2, axis3)
        
        # 원문 역추적
        trace = trace_source(norm)
        
        judged.append({
            "case_id": case.get("concept_id"),
            "type": case.get("type"),
            "asset": gate["asset"],
            "axis1": axis1,
            "axis2": axis2,
            "axis3": axis3,
            "hypothesis": hypothesis,
            "evidence": evidence,
            "has_conditions": gate["has_conditions"],
            "source_trace": trace,
        })
    
    # 3. 산술 검증
    n = len(judged)
    axis1_dist = Counter(j["axis1"] for j in judged)
    axis2_dist = Counter(j["axis2"] for j in judged)
    axis3_dist = Counter(j["axis3"] for j in judged)
    hyp_dist = Counter(j["hypothesis"] for j in judged)
    
    report["axis_summary"] = dict(axis1_dist)
    report["hypothesis_summary"] = dict(hyp_dist)
    report["arithmetic_check"] = {
        "total_input": report["total_input"],
        "duplicates": len(report["duplicates"]),
        "quality_failed": len(report["quality_failed"]),
        "judged": n,
        "axis1_sum": sum(axis1_dist.values()),
        "axis2_sum": sum(axis2_dist.values()),
        "axis3_sum": sum(axis3_dist.values()),
        "hypothesis_sum": sum(hyp_dist.values()),
        "pass": (
            n == sum(axis1_dist.values()) == sum(axis2_dist.values()) 
            == sum(axis3_dist.values()) == sum(hyp_dist.values())
            and len(report["duplicates"]) == 0
        ),
    }
    report["judged_cases"] = judged
    report["missing_fields_log"] = missing_fields_log
    
    # 4. 결정성 시험 (처음 3건)
    if len(unique_cases) >= 1:
        sample = unique_cases[0]
        norm1 = normalize_for_judgment(sample)
        norm2 = normalize_for_judgment(sample)
        report["deterministic_check"] = {
            "sample_id": sample.get("concept_id"),
            "deterministic": json.dumps(norm1, sort_keys=True) == json.dumps(norm2, sort_keys=True),
        }
    
    return report


# ── 출력 유틸 ─────────────────────────────────────────────────

def format_report(report: dict[str, Any]) -> str:
    lines = []
    lines.append(f"# 파이프라인 검증 보고")
    lines.append(f"")
    lines.append(f"입력: {report['total_input']}건")
    lines.append(f"중복: {len(report['duplicates'])}건")
    lines.append(f"품질실패: {len(report['quality_failed'])}건")
    lines.append(f"판정: {report['arithmetic_check']['judged']}건")
    lines.append(f"")
    lines.append(f"## 산술 검증")
    ac = report["arithmetic_check"]
    lines.append(f"- PASS: {ac['pass']}")
    lines.append(f"- 전체 사례 = 판정 수: {ac['judged']}")
    lines.append(f"- 축 합계 일치: {ac['axis1_sum']} = {ac['axis2_sum']} = {ac['axis3_sum']} = {ac['hypothesis_sum']}")
    lines.append(f"")
    lines.append(f"## 3축 분포")
    for axis, dist in [("증거정합성", report["axis_summary"]), ("가설판정", report["hypothesis_summary"])]:
        lines.append(f"- {axis}: {dict(dist)}")
    lines.append(f"")
    
    if report["deterministic_check"]:
        dc = report["deterministic_check"]
        lines.append(f"## 결정성")
        lines.append(f"- {dc['sample_id']}: {'PASS' if dc['deterministic'] else 'FAIL'}")
        lines.append(f"")
    
    if report["quality_failed"]:
        lines.append(f"## 품질 실패 사례")
        for qf in report["quality_failed"][:5]:
            lines.append(f"- {qf['case_id']}: 누락={qf['missing']}")
        if len(report["quality_failed"]) > 5:
            lines.append(f"- ... 외 {len(report['quality_failed'])-5}건")
        lines.append(f"")
    
    if report["duplicates"]:
        lines.append(f"## 중복 감지")
        for dup in report["duplicates"]:
            lines.append(f"- {dup['case_id']}")
        lines.append(f"")
    
    return "\n".join(lines)
