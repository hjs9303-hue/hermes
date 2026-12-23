#!/usr/bin/env python3
"""Auto-expand review cards to at least 6 Q/A pairs, and standardize legacy card formats."""

import re
from pathlib import Path
from typing import List, Tuple

ROOT = Path("/home/fred9303/.hermes/nas_learnings/study/AI교재")
REPORT = ROOT / "_tools" / "learning_quality_report.json"

# --- patterns ---
SECTION_RX = {
    "concept": re.compile(r"#{1,3}\s*(쉽게 설명|핵심 개념|개념 설명|정의|요약|배경)\s*\n(.+?)(?:\n---|\n##|\Z)", re.S),
    "case": re.compile(r"#{1,3}\s*(실제\s*사례|사례|예시|예제)\s*\n(.+?)(?:\n---|\n##|\Z)", re.S),
    "exam_point": re.compile(r"#{1,3}\s*(시험\s*개념|출제\s*포인트|시험\s*포인트|중요\s*포인트|기출\s*포인트)\s*\n(.+?)(?:\n---|\n##|\Z)", re.S),
    "confusion": re.compile(r"#{1,3}\s*(헷갈|오답|주의|주의점|틀리기\s*쉬운|혼동|비교)\s*\n(.+?)(?:\n---|\n##|\Z)", re.S),
    "formula": re.compile(r"#{1,3}\s*(공식|공식\s*:|단위)\s*\n(.+?)(?:\n---|\n##|\Z)", re.S),
}
REVIEW_HEADING_RX = re.compile(r"^#{1,3}\s*복습\s*카드.*$", re.M)
PROBLEM_HEADING_RX = re.compile(r"^#{1,3}\s*(?:기출|예상)?\s*문제.*$", re.M)
LEGACY_CARD_RX = re.compile(r"\*\*\s*(?:개념|계산|응용)\s*카드\s*\d*\s*\*\*:\s*(.+)")
Q_CARD_RX = re.compile(r"(?:\n|^)\s*Q\.\s*(.+)")
A_CARD_RX = re.compile(r"(?:\n|^)\s*A\.\s*(.+)")

CARD_TEMPLATES = [
    ("핵심 정의", "{title}의 핵심 정의는?"),
    ("주요 원리/공식", "{title}의 주요 원리나 공식은?"),
    ("실제 적용 사례", "{title}의 실제 적용 사례는?"),
    ("시험 출제 포인트", "{title}의 시험 출제 포인트는?"),
    ("헷갈리는 부분", "{title}에서 자주 혼동하는 부분은?"),
    ("암기 포인트", "{title}을 암기하는 팁은?"),
]


def extract_section(text: str, name: str) -> str:
    m = SECTION_RX[name].search(text)
    return m.group(2).strip() if m else ""


def first_sentence(text: str, max_len: int = 120) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_len:
        return text
    for sep in [". ", ".", "。", "\n"]:
        idx = text.find(sep)
        if 0 < idx <= max_len:
            return text[: idx + len(sep)].strip()
    return text[:max_len].rstrip() + "..."


def bullet_lines(text: str, limit: int = 3) -> List[str]:
    lines = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("- ") or s.startswith("* "):
            lines.append(s[2:].strip())
        elif re.match(r"^\d+\.\s", s):
            lines.append(re.sub(r"^\d+\.\s", "", s))
        if len(lines) >= limit:
            break
    return lines


def generate_cards(title: str, text: str) -> List[Tuple[str, str]]:
    concept = extract_section(text, "concept")
    case = extract_section(text, "case")
    exam = extract_section(text, "exam_point")
    confusion = extract_section(text, "confusion")
    formula = extract_section(text, "formula")

    cards = []
    if concept:
        cards.append((CARD_TEMPLATES[0][1].format(title=title), first_sentence(concept, 140)))
    if formula:
        cards.append((CARD_TEMPLATES[1][1].format(title=title), first_sentence(formula, 140)))
    elif exam:
        cards.append((CARD_TEMPLATES[1][1].format(title=title), first_sentence(exam, 140)))
    if case:
        bl = bullet_lines(case, 2)
        if bl:
            cards.append((CARD_TEMPLATES[2][1].format(title=title), "; ".join(bl)))
    if exam:
        cards.append((CARD_TEMPLATES[3][1].format(title=title), first_sentence(exam, 140)))
    if confusion:
        cards.append((CARD_TEMPLATES[4][1].format(title=title), first_sentence(confusion, 140)))
    else:
        if concept:
            cards.append((CARD_TEMPLATES[4][1].format(title=title), "개념 정의와 유사 용어를 구분해서 암기하세요."))
    cards.append((CARD_TEMPLATES[5][1].format(title=title), f"{title}의 핵심 특징을 3가지로 요약하면 암기 쉽습니다."))
    return cards


def convert_legacy_cards(text: str) -> str:
    pattern = re.compile(r"\*\*(?:개념|계산|응용)\s*카드\s*\d*:\*\*\s*(.+)")

    def repl(m):
        content = m.group(1).strip()
        if ":" in content:
            q, a = content.split(":", 1)
            return f"Q. {q.strip()}\nA. {a.strip()}"
        return f"Q. {content}\nA. {content}"

    return pattern.sub(repl, text)


def has_standard_qa(text: str) -> bool:
    return bool(re.search(r"(?:\n|^)\s*Q\.", text))


def count_cards(text: str) -> int:
    q = len(re.findall(r"(?:\n|^)\s*Q\.", text))
    star = len(re.findall(r"(?:\n|^)\s*\*\*\s*(?:개념|계산|응용)\s*카드\s*\d*\s*\*\*:", text))
    legacy = len(re.findall(r"(?:개념|계산|응용)\s*카드\s*\d", text))
    return q + star + legacy


def process_file(path: Path) -> bool:
    original = path.read_text(encoding="utf-8", errors="ignore")
    text = original

    if re.search(r"(?:개념|계산|응용)\s*카드\s*\d", text):
        text = convert_legacy_cards(text)

    current_cards = count_cards(text)
    if current_cards >= 6:
        return False

    title = path.stem.replace("_", " ")

    review_match = REVIEW_HEADING_RX.search(text)
    if not review_match:
        problem_match = PROBLEM_HEADING_RX.search(text)
        if problem_match:
            insert_pos = problem_match.start()
        else:
            insert_pos = len(text)
        new_block = f"\n## 복습 카드\n\n"
        text = text[:insert_pos] + new_block + text[insert_pos:]
        review_match = REVIEW_HEADING_RX.search(text)

    review_start = review_match.end()
    next_heading = re.search(r"\n(?=#|$)", text[review_start:])
    if next_heading:
        review_end = review_start + next_heading.start()
    else:
        review_end = len(text)

    existing_block = text[review_start:review_end].strip()
    new_cards = generate_cards(title, text)
    needed = 6 - current_cards
    added = []
    for q, a in new_cards[:needed]:
        added.append(f"Q. {q}\nA. {a}\n")
    new_block = existing_block + ("\n" if existing_block else "") + "\n".join(added)
    text = text[:review_start] + "\n\n" + new_block + "\n" + text[review_end:]

    text = re.sub(r"\n{3,}", "\n\n", text)

    if text != original:
        path.write_text(text, encoding="utf-8")
        return True
    return False


def main():
    import json
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    changed = []
    for f in report["files"]:
        if f.get("basic_grade") != "B":
            continue
        p = ROOT / f["path"]
        if not p.exists():
            continue
        if process_file(p):
            changed.append(f["path"])
    print(f"changed={len(changed)}")
    for c in changed:
        print(c)


if __name__ == "__main__":
    main()
