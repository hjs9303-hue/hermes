#!/usr/bin/env python3
"""Concept quality scanner for AI 교재 markdown files."""

import json, re, os
from pathlib import Path
from collections import defaultdict

ROOT = Path("/home/fred9303/.hermes/nas_learnings/study/AI교재")
OUT = ROOT / "_tools" / "quality_report.json"

HEADING = re.compile(r"^#{1,3}\s+(.+)$", re.M)

SECTION_KEYWORDS = {
    "concept": ["쉽게 설명", "핵심 개념", "개념 설명", "정의", "요약"],
    "case": ["실제 사례", "사례", "예시", "예제", "적용 사례"],
    "exam_point": ["시험 개념", "출제 포인트", "시험 포인트", "중요 포인트", "기출 포인트", "시험 출제"],
    "confusion": ["헷갈", "오답", "주의", "주의점", "틀리기 쉬운", "혼동"],
    "review": ["복습 카드", "플래시"],
    "problem": ["기출 문제", "예상 문제", "문제풀이", "문제 ("],
}
SECTION_RX = {
    k: re.compile(r"|".join(re.escape(w) for w in words)) for k, words in SECTION_KEYWORDS.items()
}

BACKGROUND_RX = re.compile(
    r"배경|왜|어떻게|역사|유래|필요|목적|발생|원리|동작|작동|배경 설명|배경\s*:",
    re.M,
)
EXAMPLE_BULLET_RX = re.compile(r"^\s*[-*]\s+.+", re.M)
Q_CARD_RX = re.compile(r"(?:\n|^)\s*Q\.", re.M)
STAR_CARD_RX = re.compile(r"(?:\n|^)\s*\*\*\s*(?:개념|계산|응용)\s*카드\s*\d*\s*\*\*:", re.M)
LEGACY_CARD_RX = re.compile(r"(?:개념|계산|응용)\s*카드\s*\d", re.M)
PROBLEM_RX = re.compile(r"###\s*문제\s*\d|①|②|③|④|⑤", re.M)
CONFUSION_PAIR_RX = re.compile(r"(vs|대비|비교|차이|≠|!=|다르)", re.M | re.I)


def score_file(path: Path):
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        return {"path": str(path.relative_to(ROOT)), "error": str(e)}

    section_hits = {k: 1 if v.search(text) else 0 for k, v in SECTION_RX.items()}
    review_cards = len(Q_CARD_RX.findall(text))
    if review_cards == 0:
        review_cards = len(STAR_CARD_RX.findall(text))
    if review_cards == 0:
        review_cards = len(LEGACY_CARD_RX.findall(text))
    problems = len(PROBLEM_RX.findall(text))
    examples = len(EXAMPLE_BULLET_RX.findall(text))
    has_background = 1 if BACKGROUND_RX.search(text) else 0
    has_confusion = section_hits.get("confusion", 0)
    has_confusion_pair = 1 if CONFUSION_PAIR_RX.search(text) else 0

    concept_len = 0
    m = re.search(r"#{1,3}\s*(?:쉽게 설명|핵심 개념|개념 설명|정의|요약|배경)\s*\n(.+?)(?:\n---|\n##|\Z)", text, re.S)
    if m:
        concept_len = len(m.group(1).strip())

    if section_hits.get("concept") and section_hits.get("case") and section_hits.get("exam_point") and review_cards >= 6:
        basic_grade = "A"
    elif section_hits.get("concept") and section_hits.get("case") and section_hits.get("exam_point") and review_cards >= 3:
        basic_grade = "B"
    else:
        basic_grade = "보강필요"

    lq_score = 0
    lq_score += 25 if section_hits.get("concept") else 0
    lq_score += 20 if section_hits.get("case") else 0
    lq_score += 20 if section_hits.get("exam_point") else 0
    lq_score += min(15, review_cards * 2.5)
    lq_score += 10 if has_background else 0
    lq_score += 10 if (has_confusion or has_confusion_pair) else 0
    lq_score = round(lq_score, 1)

    flags = []
    if concept_len < 300 and section_hits.get("concept"):
        flags.append("개념 설명 짧음")
    if examples < 3 and section_hits.get("case"):
        flags.append("사례 부족")
    if review_cards < 6:
        flags.append("복습카드 부족")
    if not (has_confusion or has_confusion_pair):
        flags.append("헷갈림/비교 없음")
    if basic_grade != "A":
        flags.append("기본구조 미달")

    return {
        "path": str(path.relative_to(ROOT)),
        "basic_grade": basic_grade,
        "lq_score": lq_score,
        "concept_len": concept_len,
        "examples": examples,
        "review_cards": review_cards,
        "problems": problems,
        "has_background": has_background,
        "has_confusion": has_confusion or has_confusion_pair,
        "flags": flags,
        "priority": len(flags),
    }


def main():
    items = []
    for p in sorted(ROOT.rglob("*.md")):
        rel = p.relative_to(ROOT)
        parts = list(rel.parts)
        if p.name in ["README.md", "학습인덱스.md"]:
            continue
        if any(part in ["00_교재설계", "00_합격전략서", "_tools"] for part in parts):
            continue
        if p.name in ["목차.md", "완성보고서.md", "최종완성보고서.md", "문제집_통합인덱스.md"]:
            continue
        items.append(score_file(p))

    items.sort(key=lambda x: (-x.get("priority", 9), x.get("lq_score", 0), x.get("path", "")))

    report = {
        "total": len(items),
        "basic_counts": defaultdict(int),
        "avg_lq_score": 0,
        "flag_counts": defaultdict(int),
        "priority_distribution": defaultdict(int),
        "files": items,
    }
    scores = []
    for f in items:
        report["basic_counts"][f.get("basic_grade", "unknown")] += 1
        report["avg_lq_score"] += f.get("lq_score", 0)
        scores.append(f.get("lq_score", 0))
        for flag in f.get("flags", []):
            report["flag_counts"][flag] += 1
        report["priority_distribution"][f.get("priority", 0)] += 1

    report["avg_lq_score"] = round(report["avg_lq_score"] / len(items), 1) if items else 0

    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"scanned={len(items)}")
    print(f"basic={dict(report['basic_counts'])}")
    print(f"avg_lq_score={report['avg_lq_score']}")
    print(f"flags={dict(report['flag_counts'])}")
    print(f"priority_dist={dict(report['priority_distribution'])}")
    print(f"report={OUT}")


if __name__ == "__main__":
    main()
