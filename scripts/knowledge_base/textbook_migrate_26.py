#!/usr/bin/env python3
"""
Migrate existing textbook files to rule_version 2.6 structure.

Actions:
- bump rule_version to 2.6
- remap legacy section headers to canonical 9 sections
- drop non-final sections (raw transcript, internal notes)
"""
from __future__ import annotations

import re
from pathlib import Path

_HERMES_HOME = Path.home() / ".hermes"
_TEXTBOOK_DIR = _HERMES_HOME / "knowledge" / "textbooks"

_SECTION_MAP = {
    "영상 전체 내용": "한눈에 이해하기",
    "핵심 개념": "핵심 주장",
    "배울 점": "내용을 쉽게 풀어 설명",
    "실전 적용": "화자의 전망과 주장",
    "반대 관점과 한계": "한계와 생각할 점",
    "투자 부품": "핵심적으로 알아둘 것",
    "원본 대본": None,
    "참고": None,
    "원본 대본 확인": None,
    "내용 구분": None,
    "원본 계보": None,
}

_CANONICAL_SECTIONS = [
    "한눈에 이해하기",
    "핵심 주장",
    "내용을 쉽게 풀어 설명",
    "핵심 논리",
    "화자의 전망과 주장",
    "핵심적으로 알아둘 것",
    "한계와 생각할 점",
    "검증 필요",
    "복습",
]


def migrate(path: Path) -> bool:
    text = path.read_text(encoding="utf-8")
    original = text

    # bump rule_version
    text = re.sub(r"rule_version:\s*[^\n]+", "rule_version: 2.6", text)

    lines = text.splitlines()
    new_lines = []
    changed = False
    for line in lines:
        m = re.match(r"^(##\s+\d+\.\s*)(.+)$", line)
        if m:
            title = m.group(2).strip()
            mapped = _SECTION_MAP.get(title)
            if mapped is None:
                changed = True
                continue
            if mapped != title:
                new_line = f"{m.group(1)}{mapped}"
                if new_line != line:
                    changed = True
                new_lines.append(new_line)
                continue
        new_lines.append(line)

    new_text = "\n".join(new_lines)
    if new_text != original:
        path.write_text(new_text, encoding="utf-8")
        return True
    return False


def main() -> int:
    changed = 0
    for sub in ["investment", "mixed"]:
        for path in sorted((_TEXTBOOK_DIR / sub).glob("*.md")):
            if migrate(path):
                changed += 1
    print(f"migrated {changed} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
