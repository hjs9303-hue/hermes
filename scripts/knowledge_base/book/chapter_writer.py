"""Independent chapter writer orchestration for Book 2.0."""
from __future__ import annotations

from dataclasses import dataclass, replace
import json
import re
from typing import Any, Callable

from scripts.knowledge_base.book.evidence_snapshot import EvidenceSnapshot
from scripts.knowledge_base.book.chapter_contract import validate_chapter_units, chapter_duplicate_errors


class WriterUnavailable(RuntimeError):
    """The configured writer cannot accept another request right now.

    This is deliberately distinct from a bad chapter response.  Continuing
    through every remaining chapter after a provider quota/rate failure only
    burns calls and delays a resumable job.
    """


@dataclass(frozen=True)
class ChapterWriteResult:
    units: tuple[dict[str, Any], ...]
    errors: tuple[str, ...]
    failures: tuple[dict[str, Any], ...] = ()


def _focused_excerpt(text: str, title: str, budget: int) -> str:
    """Select a title-relevant window even when transcript headings are noisy."""
    if len(text) <= budget:
        return text
    folded = text.casefold()
    exact = folded.rfind(title.casefold()) if title else -1
    if exact >= 0:
        start = max(0, exact - min(700, budget // 5))
        return text[start:start + budget]
    terms = [term.casefold() for term in re.findall(r"[0-9A-Za-z가-힣]{2,}", title)
             if term not in {"그리고", "그러나", "대한", "하는"}]
    width = max(600, budget)
    candidates = {0, max(0, len(text) - width)}
    for term in terms:
        start = 0
        while (found := folded.find(term, start)) >= 0:
            candidates.add(max(0, found - width // 4))
            start = found + len(term)
    def score(start: int) -> tuple[int, int]:
        window = folded[start:start + width]
        return (sum(1 for term in terms if term in window), sum(window.count(term) for term in terms))
    anchor = max(candidates, key=score)
    return text[anchor:anchor + width]


def chapter_evidence_context(row: dict[str, Any], snapshot: EvidenceSnapshot, limit: int = 8000) -> str:
    """Build a fair chapter-only evidence window from explicitly allowed cards."""
    allowed = set(row.get("evidence_cards") or [])
    title = str(row.get("title") or "").strip()
    blocks: list[str] = []
    cards = [card for card in snapshot.cards if card.card_id in allowed]
    prepared: list[tuple[Any, str, bool]] = []
    for card in cards:
        if card.role == "official_excerpt":
            from scripts.knowledge_base.book.coverage_map import official_chapter_body
            excerpt = official_chapter_body(title, card.excerpt)
            if excerpt:
                prepared.append((card, excerpt, True))
            continue
        prepared.append((card, card.excerpt, False))
    per_card = max(700, limit // max(1, len(prepared)))
    for card, text, is_official in prepared:
        if is_official:
            header = f"[{card.card_id}] {card.title} / {title}\n"
            blocks.append(header + text[:max(80, per_card - len(header))])
            continue
        header = f"[{card.card_id}] {card.title}\n"
        excerpt = _focused_excerpt(text, title, max(80, per_card - len(header)))
        blocks.append(header + excerpt)
    return "\n\n".join(blocks)[:limit]


def build_chapter_prompt(row: dict[str, Any], snapshot: EvidenceSnapshot) -> str:
    context = chapter_evidence_context(row, snapshot)
    return f"""책의 한 장만 독립적으로 분석한다.
장 번호: {row.get('index')}
장 제목: {row.get('title')}
허용된 근거 카드: {', '.join(row.get('evidence_cards') or [])}

장 전용 근거:
{context}

다른 장이나 일반적인 책 소개를 섞지 마라. 실제 근거에서 확인되는 문제, 저자의 이유와 논리,
실제 사례를 먼저 설명하고, 확인되지 않은 부분은 limitations에 적어라. 교육용 가상 사례는
책의 사례와 분리하고 educational_example_is_ai=true로 표시한다. connection에는 이 장이 앞뒤 장 및
책 전체 논리에서 맡는 역할을 근거 범위 안에서 설명한다. JSON 객체만 반환하라.
{{"chapter_index":{row.get('index')},"title":"{row.get('title')}","problem":"","reasoning":"","actual_cases":[{{"case":"","source_cards":[]}}],"explanation":"","limitations":"","application":"","connection":"","review_question":"","source_cards":[],"educational_example":"","educational_example_is_ai":false}}"""


def write_pending_chapters(
    rows: list[dict[str, Any]],
    snapshot: EvidenceSnapshot,
    writer: Callable[[str], dict[str, Any]],
    resume_failures: dict | None = None,
    comparison_units: list[dict] | None = None,
    checkpoint: Callable[[dict], None] | None = None,
    progress: Callable[[str], None] | None = None,
) -> ChapterWriteResult:
    """Validate each chapter; repair explanation gaps once without widening evidence."""
    units: list[dict[str, Any]] = []
    errors: list[str] = []
    failures: list[dict[str, Any]] = []
    for row in rows:
        index = row.get("index")
        if progress is not None:
            progress(f"writing_chapter:{index}:started")
        prompt = build_chapter_prompt(row, snapshot)
        previous = (resume_failures or {}).get(str(index), {})
        if previous and ((previous.get("resume_attempted") and previous.get("kind") != "TECHNICAL_FAILURE") or previous.get("kind") in {"NEEDS_SOURCE", "VALIDATION_BLOCKED"}):
            failures.append(previous)
            errors.extend(previous.get("errors") or [f"{index}장 근거 변경 또는 수동 검토 필요"])
            continue
        draft = previous.get("draft")
        try:
            unit = dict(draft) if isinstance(draft, dict) else writer(prompt)
        except WriterUnavailable as exc:
            errors.append(f"{index}장 집필 공급자 일시 중단: {exc}")
            failures.append({"chapter_index": index, "kind": "PROVIDER_UNAVAILABLE", "stage": "writer", "errors": [errors[-1]]})
            # Earlier valid units have already been checkpointed.  Do not
            # turn a temporary provider limit into many duplicate requests.
            break
        except Exception as exc:
            errors.append(f"{index}장 집필 실패: {exc}")
            failures.append({"chapter_index": index, "kind": "TECHNICAL_FAILURE", "stage": "writer", "errors": [errors[-1]]})
            continue
        if not isinstance(unit, dict) or not unit:
            errors.append(f"{index}장 응답 형식 오류")
            failures.append({"chapter_index": index, "kind": "TECHNICAL_FAILURE", "stage": "structure", "errors": [errors[-1]]})
            continue
        unit["chapter_index"] = index
        unit["title"] = str(row.get("title") or unit.get("title") or "")
        check = validate_chapter_units([unit], {"chapters": [row]})
        duplicates = chapter_duplicate_errors(unit, [*(comparison_units or []), *units])
        if duplicates:
            check = replace(check, passed=False, errors=check.errors + tuple(duplicates), repairable_errors=check.repairable_errors + tuple(duplicates))
        # Citation failures and missing real cases must never trigger prose
        # padding. Only isolated explanation gaps are eligible for repair.
        if check.errors and set(check.errors) == set(check.repairable_errors):
            try:
                repaired = writer(
                    prompt + "\n\n해당 장의 부족한 설명만 한 번 보완한다. 확인된 주장과 사례, 근거 카드 연결을 유지하고 "
                    "새로운 책 내용을 추측하지 마라. 완전한 장 JSON을 반환하라.\n보완 항목:\n"
                    + "\n".join(check.repairable_errors)
                    + "\n기존 장:\n" + json.dumps(unit, ensure_ascii=False)
                )
                if not isinstance(repaired, dict) or not repaired:
                    raise ValueError("보완 응답 형식 오류")
                repaired["chapter_index"] = index
                repaired["title"] = unit["title"]
                unit = repaired
                check = validate_chapter_units([unit], {"chapters": [row]})
                duplicates = chapter_duplicate_errors(unit, [*(comparison_units or []), *units])
                if duplicates:
                    check = replace(check, passed=False, errors=check.errors + tuple(duplicates), repairable_errors=check.repairable_errors + tuple(duplicates))
            except Exception as exc:
                errors.append(f"{index}장 보완 실패: {exc}")
                failures.append({"chapter_index": index, "kind": "TECHNICAL_FAILURE", "stage": "repair", "errors": [errors[-1]], "draft": unit})
                continue
        if check.passed:
            if checkpoint is not None:
                try:
                    checkpoint(unit)
                except Exception as exc:
                    errors.append(f"{index}장 체크포인트 저장 실패: {exc}")
                    failures.append({"chapter_index": index, "kind": "TECHNICAL_FAILURE", "stage": "checkpoint", "errors": [errors[-1]], "draft": unit})
                    continue
            units.append(unit)
            if progress is not None:
                progress(f"writing_chapter:{index}:completed")
        else:
            errors.extend(check.errors)
            hard_errors = set(check.errors) - set(check.repairable_errors) - set(check.source_errors)
            kind = "VALIDATION_BLOCKED" if hard_errors else ("NEEDS_SOURCE" if check.source_errors else "NEEDS_REVISION")
            failures.append({"chapter_index": index, "kind": kind, "stage": "validation", "errors": list(check.errors), "draft": unit})
    for failure in failures:
        if (resume_failures or {}).get(str(failure.get("chapter_index"))):
            failure["resume_attempted"] = True
    return ChapterWriteResult(tuple(units), tuple(errors), tuple(failures))


def chapter_synthesis_context(units: list[dict[str, Any]], limit: int = 12000) -> str:
    """Give every verified chapter an equal share, including the last chapter."""
    if not units:
        return ""
    share = max(1, limit // len(units))
    blocks = []
    for unit in units:
        fields = [str(unit.get(field) or "") for field in ("problem", "reasoning", "explanation", "limitations")]
        cases = "; ".join(str(case.get("case") or "") for case in unit.get("actual_cases", []) if isinstance(case, dict))
        heading = f"{unit.get('chapter_index')}장 {unit.get('title')} / 근거 {','.join(unit.get('source_cards') or [])}"
        budget = max(0, (share - len(heading) - 35) // 5)
        block = heading + "\n" + "\n".join(label + value[:budget] for label, value in zip(("질문: ", "논리: ", "해설: ", "한계: ", "사례: "), [*fields, cases]))
        blocks.append(block[:share])
    return "\n".join(blocks)


def repair_synthesis_summary(summary, units, errors, writer):
    """One bounded repair of the synthesis; chapter prose and claims stay immutable."""
    eligible = {"책 전체를 이해하기 위한 심층 설명이 400자 미만", "확인된 장을 연결하는 전체 통합 해설이 800자 미만", "핵심 논지의 연결 구조가 부족"}
    if not units or not errors or not set(errors) <= eligible:
        return None
    prompt = ("검증된 장들을 연결하는 통합 해설만 보완하라. 근거에 없는 사실·사례·숫자는 추가하지 마라. "
              "각 장의 고유한 질문과 논리를 쉽게 연결하고 예외를 설명하라. 같은 문장 반복으로 분량을 채우지 마라. "
              "summary_detail 문자열 하나를 가진 JSON 객체만 반환하라.\n보완 항목: " + ", ".join(errors)
              + "\n기존 해설:\n" + summary[:6000] + "\n검증된 장별 내용:\n" + chapter_synthesis_context(units))
    response = writer(prompt)
    if not isinstance(response, dict) or set(response) != {"summary_detail"}:
        return None
    value = response.get("summary_detail")
    return value if isinstance(value, str) and value.strip() else None
