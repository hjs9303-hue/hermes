"""Book 기능의 단일 계약(SSOT)."""
from __future__ import annotations

import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[3]
CONTRACT_PATH = _ROOT / "runtime" / "registry" / "book_feature_contract.json"


def load_contract() -> dict:
    return json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))


_CONTRACT = load_contract()
BOOK_PROFILES = tuple(_CONTRACT["profiles"])
BOOK_COMMANDS = tuple(_CONTRACT["commands"])
BOOK_MODES = tuple(_CONTRACT["modes"])
BOOK_INLINE_ACTIONS = tuple(_CONTRACT["inline_actions"])


def validate_profile(profile: str) -> None:
    if profile not in BOOK_PROFILES:
        raise ValueError(f"book 기능이 등록되지 않은 프로필입니다: {profile}")


def normalize_mode(value: str | None) -> str | None:
    aliases = {
        "핵심": "quick",
        "핵심 3분": "quick",
        "전체": "full",
        "전체 해설": "full",
        "정밀": "grounded",
        "자료 기반 정밀": "grounded",
    }
    mode = (value or "").strip().casefold()
    mode = aliases.get(mode, mode)
    return mode if mode in BOOK_MODES else None


def verified_receipt(receipt: object) -> bool:
    """A nonempty response is not necessarily a successful document send."""
    if isinstance(receipt, dict):
        return (receipt.get("ok") is not False and receipt.get("success") is not False
                and bool(receipt.get("message_id") or receipt.get("id")))
    return (getattr(receipt, "success", True) is not False
            and bool(getattr(receipt, "message_id", None)))


def completion_result(result: dict, *, delivered: bool) -> dict:
    """Final completion requires artifacts, both receipts and verified knowledge."""
    if result.get("needs_material"):
        return {"status": "NEEDS_SOURCE", "complete": False, "stage": "coverage",
                "message": result.get("message") or "장별 근거가 부족합니다. 확보한 자료는 보존했습니다."}
    if not result.get("ok"):
        return {"status": "TECHNICAL_FAILURE", "complete": False, "stage": "generation",
                "message": "검증된 교재 생성 결과가 없어 완료로 판정하지 않았습니다."}
    sections = (result.get("meta") or {}).get("report_sections") or {}
    knowledge = result.get("knowledge") or {}
    if knowledge.get("verified") is not True:
        return {"status": "TECHNICAL_FAILURE", "complete": False, "stage": "knowledge",
                "message": "검증된 내용을 저장했지만 지식 저장 확인에 실패했습니다. 전체 작업은 미완료입니다."}
    scope = sections.get("release_scope")
    if scope not in {"full_textbook", "partial_textbook"}:
        return {"status": "NEEDS_SOURCE", "complete": False, "stage": "coverage",
                "message": "장별 학습 범위가 확인되지 않아 완성 교재로 판정하지 않았습니다."}
    if scope == "partial_textbook":
        coverage = sections.get("coverage_map") if isinstance(sections.get("coverage_map"), dict) else {}
        units = sections.get("chapter_units") if isinstance(sections.get("chapter_units"), list) else []
        grounded = len(units) if units else int(coverage.get("chapter_grounded") or 0)
        total = int(coverage.get("toc_count") or len(coverage.get("chapters") or []))
        return {
            "status": "PARTIAL",
            "complete": False,
            "stage": "coverage",
            "grounded_chapters": grounded,
            "total_chapters": total,
            "message": (
                f"확인된 {grounded}/{total}개 장의 부분 교재와 지식 저장은 검증했지만, "
                "책 전체를 이해시키는 최종 교재는 아직 완성되지 않았습니다."
            ),
        }
    if not delivered:
        return {"status": "TECHNICAL_FAILURE", "complete": False, "stage": "delivery",
                "message": "파일 전달을 모두 확인하지 못했습니다. 저장본은 보존했습니다."}
    return {"status": "FULL", "complete": True, "stage": "complete",
            "message": "전체 범위 교재의 파일 전달과 지식 저장을 확인했습니다."}
