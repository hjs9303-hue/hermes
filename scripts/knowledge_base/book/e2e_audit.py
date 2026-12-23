#!/usr/bin/env python3
"""Read-only evidence pack for the /book E2E acceptance test.

This intentionally reports missing evidence as FAIL/미확인.  It does not turn
UI cards or unit-test results into a pass condition.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from scripts.knowledge_base import save_to_5435 as store
from scripts.knowledge_base.book_report_service import find_book_candidates
from scripts.knowledge_base.book.integration_audit import strict_audit

ROOT = Path("/home/fred9303/.hermes")
REPORTS = ROOT / "nas_learnings/study/독서리포트"
OUT = ROOT / "runtime/audits"
BOOKS = ["라오어의 미국주식 무한매수법", "돈의 심리학", "사피엔스", "세상에 없는 책 9f2a7c"]
INPUTS = ["세상에 없는 책 9f2a7c", "데미안", "돈의 심리", "모건 하우절", "사피"]
POSITIVE_INPUTS = ["데미안", "돈의 심리", "사피"]
NEGATIVE_INPUTS = ["세상에 없는 책 9f2a7c", "모건 하우절"]
SECTIONS = ["자료 수준과 판본", "3분 브리핑", "책이 시작되는 배경과 저자의 세계관", "책 전체 논리 지도", "장별·논리 단계별 재구성", "핵심 주장 카드", "중요 사례와 근거", "개념 사전", "주장 관계망", "숫자·규칙·조건", "확인하지 못한 부분과 한계", "복습"]


def rows() -> dict[str, int]:
    result = {}
    with store.get_connection() as conn:
        with conn.cursor() as cur:
            for table in ("concepts", "knowledge_objects", "relations", "learning_states"):
                cur.execute(f"SELECT count(*) FROM {table}")
                result[table] = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM relations r LEFT JOIN concepts a ON a.concept_id=r.source_id LEFT JOIN concepts b ON b.concept_id=r.target_id WHERE a.concept_id IS NULL OR b.concept_id IS NULL")
            result["orphan_relations"] = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM concepts c LEFT JOIN knowledge_objects o ON o.concept_id=c.concept_id WHERE c.source_type='book' AND c.type <> 'asset' AND o.object_id IS NULL")
            result["orphan_nonasset_book_concepts"] = int(cur.fetchone()[0])
    return result


def report(title: str) -> dict:
    found = []
    for path in REPORTS.glob("*/메타.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("title") == title:
                found.append((path, data))
        except (OSError, json.JSONDecodeError):
            pass
    if not found:
        return {"exists": False}
    path, data = sorted(found, key=lambda v: str(v[1].get("saved_at") or ""))[-1]
    sec = data.get("report_sections") or {}
    units = sec.get("textbook_sections") or []
    unit_map = {str(x.get("title")): str(x.get("content") or "") for x in units if isinstance(x, dict)}
    claims = sec.get("claims") or []
    urls = set(re.findall(r"https?://[^\s)]+", data.get("source") or ""))
    traced = sum(1 for x in claims if isinstance(x, dict) and any(str(u).rstrip(".,)") in urls for u in (x.get("sources") or [])))
    return {"exists": True, "path": str(path.parent), "saved_at": data.get("saved_at"), "evidence_level": data.get("evidence_level"), "release_scope": sec.get("release_scope"), "chapter_validation": (sec.get("chapter_validation") or {}).get("passed"), "claim_evidence_validation": (sec.get("claim_evidence_validation") or {}).get("passed"), "source_lines": [x for x in (data.get("source") or "").splitlines() if "http" in x], "assessment": sec.get("material_assessment"), "bibliography": sec.get("bibliography"), "section_checks": {name: {"exists": bool(unit_map.get(name, "").strip()), "declared": name in unit_map, "chars": len(unit_map.get(name, ""))} for name in SECTIONS}, "claims": len(claims), "traced_claims": traced, "cases": len(sec.get("cases") or []), "claim_relations": sec.get("claim_relations") or [], "numbers": sec.get("numbers_and_rules") or []}


def assess(db_snapshot: dict[str, int], books: dict[str, dict], inputs: dict[str, list[dict]], topology: dict) -> tuple[dict[str, str], dict]:
    """Derive every verdict from this run's evidence; never carry stale prose."""
    positive_search = all(bool(inputs.get(query)) for query in POSITIVE_INPUTS)
    negative_search = all(not inputs.get(query) for query in NEGATIVE_INPUTS)
    complete_reports = [
        title for title, item in books.items()
        if item.get("exists")
        and item.get("release_scope") == "full_textbook"
        and item.get("chapter_validation") is True
        and item.get("claim_evidence_validation") is True
        and int(item.get("claims") or 0) >= 3
        and int(item.get("traced_claims") or 0) == int(item.get("claims") or 0)
        and all(check.get("exists") for check in (item.get("section_checks") or {}).values())
    ]
    stored_reports = [title for title, item in books.items() if item.get("exists") and item.get("saved_at")]
    db_consistent = (
        int(db_snapshot.get("concepts") or 0) > 0
        and int(db_snapshot.get("knowledge_objects") or 0) > 0
        and int(db_snapshot.get("orphan_relations") or 0) == 0
        and int(db_snapshot.get("orphan_nonasset_book_concepts") or 0) == 0
    )
    checks = {
        "topology_strict": bool(topology.get("strict_passed")),
        "positive_candidate_search": positive_search,
        "negative_candidate_rejection": negative_search,
        "complete_reports": complete_reports,
        "stored_reports": stored_reports,
        "db_consistent": db_consistent,
    }
    matrix = {
        # This audit does not send a production Telegram message.  It can
        # prove all 12 adapters are wired, but must not call that live UI E2E.
        "UI": "구조통과·실전송미검증" if checks["topology_strict"] else "FAIL",
        "자료 수집": "PASS" if positive_search and negative_search else "FAIL",
        "리포트 품질": "PASS" if complete_reports else "FAIL",
        "5435 정합성": "PASS" if db_consistent else "FAIL",
        "재사용/복리": "PASS" if complete_reports and db_consistent else "FAIL",
    }
    return matrix, checks


def main() -> None:
    started = rows()
    books = {title: report(title) for title in BOOKS}
    inputs = {q: [{"title": x.get("title"), "url": x.get("url"), "type": x.get("source_type")} for x in find_book_candidates(q)] for q in INPUTS}
    topology = strict_audit()
    matrix, checks = assess(started, books, inputs, topology)
    payload = {"generated_at": datetime.now().isoformat(), "db_snapshot": started, "books": books, "input_search": inputs,
               "topology": topology, "checks": checks, "matrix": matrix,
               "notes": [
                   "판정은 이번 실행의 후보 검색, 저장물, 5435 무결성, 12프로필 엄격 감사에서 계산했다.",
                   "운영 Telegram 전송은 수행하지 않았으므로 UI는 구조 통과와 실전송 미검증을 분리했다.",
               ]}
    OUT.mkdir(parents=True, exist_ok=True)
    stem = OUT / "book_e2e_actual_evidence"
    stem.with_suffix(".json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# /book 실제 E2E 증거", "", "이 문서는 실제 실행 결과만 기록한다. UI 카드·구조 테스트는 판정 근거가 아니다.", "", "## 영역 판정", ""]
    for k, v in payload["matrix"].items(): lines.append(f"- {k}: {v}")
    lines += ["", "## DB 처리 전 기준", "", *[f"- {k}: {v}" for k, v in started.items()], "", "## 도서별 실제 저장물", ""]
    for title, item in books.items():
        lines += [f"### {title}", f"- 저장물: {item.get('path', '없음')}", f"- 자료 수준: {item.get('assessment') or '없음'}", f"- 주장 URL 추적: {item.get('traced_claims', 0)}/{item.get('claims', 0)}", f"- 주장 관계: {len(item.get('claim_relations') or [])}", f"- 숫자 규칙: {len(item.get('numbers') or [])}"]
        lines += [f"- 실제 수집 출처: {value}" for value in item.get("source_lines", [])]
        lines += [f"- {name}: {'있음' if value['exists'] else '없음'} ({value['chars']}자)" for name, value in item.get("section_checks", {}).items()]
        lines.append("")
    lines += ["## 실패 입력 실제 검색", ""]
    for q, result in inputs.items(): lines.append(f"- {q}: {json.dumps(result, ensure_ascii=False)}")
    lines += ["", "## 판정 근거", "", f"- 12프로필 엄격 연결: {'통과' if checks['topology_strict'] else '실패'}", f"- 정상 후보 검색: {'통과' if checks['positive_candidate_search'] else '실패'}", f"- 허위 후보 차단: {'통과' if checks['negative_candidate_rejection'] else '실패'}", f"- 완결 리포트: {', '.join(checks['complete_reports']) or '없음'}", f"- 저장·재사용 가능 리포트: {', '.join(checks['stored_reports']) or '없음'}", f"- 5435 고아 데이터 없음: {'통과' if checks['db_consistent'] else '실패'}", "", "## 검증 경계", "", *[f"- {x}" for x in payload["notes"]]]
    stem.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(stem.with_suffix(".md"))


if __name__ == "__main__":
    main()
