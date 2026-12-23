"""Compose learning surfaces only from already-grounded writer fields."""
from __future__ import annotations

from typing import Any


def compose_learning_sections(data: dict[str, Any]) -> dict[str, Any]:
    result = dict(data)
    claims = [x for x in result.get("claims", []) if isinstance(x, dict) and x.get("claim") and x.get("sources")]
    logic = [x for x in result.get("logic_map", []) if isinstance(x, dict) and x.get("what")]
    if not result.get("chapters"):
        result["chapters"] = [{
            "title": str(step.get("step") or f"논지 단계 {index}"),
            "question": str(step.get("why_now") or "왜 이 논지가 필요한가?"),
            "answer": str(step.get("what") or ""),
            "logic": str(step.get("connects_from") or "") + " → " + str(step.get("connects_to") or ""),
            "understanding": " ".join(str(step.get(key) or "") for key in ("what", "why_now", "takeaway")).strip(),
            "connects_from": str(step.get("connects_from") or ""), "connects_to": str(step.get("connects_to") or ""),
            "reader_question": str(step.get("takeaway") or ""), "common_misunderstanding": "확인 범위를 넘어 일반화하지 않는다.",
            "memory_sentence": str(step.get("takeaway") or step.get("what") or ""), "evidence_level": "C", "evidence": [],
        } for index, step in enumerate(logic, 1)]
    if not result.get("cases"):
        result["cases"] = [{
            "name": f"근거 사례 {index}", "what_happened": str(claim.get("evidence") or ""),
            "what_it_shows": str(claim.get("claim") or ""), "limit": str(claim.get("exception") or claim.get("scope") or ""),
            "evidence_level": "C", "sources": list(claim.get("sources") or []),
        } for index, claim in enumerate(claims, 1) if len(str(claim.get("evidence") or "")) >= 15]
    if not result.get("review_items"):
        result["review_items"] = []
        for index, claim in enumerate(claims, 1):
            if index % 3 == 1:
                question = "이 주장을 그대로 적용하면 안 되는 조건은 무엇인가?"
                answer = str(claim.get("exception") or claim.get("scope") or "확인 범위를 넘어 일반화하지 않는다.")
                explanation = str(claim.get("claim") or "")
            elif index % 3 == 2:
                question = "이 결론을 새로운 상황에 적용하기 전에 무엇을 확인해야 하는가?"
                answer = str(claim.get("scope") or claim.get("reason") or "적용 조건을 먼저 확인한다.")
                explanation = str(claim.get("evidence") or claim.get("reason") or "")
            else:
                question = "이 주장의 근거가 결론을 어떻게 뒷받침하는가?"
                answer = str(claim.get("reason") or claim.get("evidence") or "")
                explanation = str(claim.get("evidence") or claim.get("exception") or "")
            result["review_items"].append({"question": question, "answer": answer, "explanation": explanation})
    if not result.get("learning_map"):
        result["learning_map"] = [{
            "step": str(step.get("step") or f"단계 {index}"), "why_now": str(step.get("why_now") or ""),
            "takeaway": str(step.get("takeaway") or step.get("what") or ""),
        } for index, step in enumerate(logic, 1)]
    if not result.get("claim_relations") and len(logic) >= 2:
        result["claim_relations"] = [{
            "from": str(logic[index].get("what") or ""), "relation": "다음 논지",
            "to": str(logic[index + 1].get("what") or ""),
            "explanation": str(logic[index + 1].get("why_now") or ""),
        } for index in range(len(logic) - 1)]
    return result
