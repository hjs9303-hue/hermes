#!/usr/bin/env python3
"""
textbook_cleanup — 원본 대본 잔해 자동 제거

TEXTBOOK_RULES.md 14번 금지: 원본 대본을 최종 교재에 넣지 않는다.
기존 표본 migration 후 남은 원본 대본 블록/섹션을 제거한다.
"""
from __future__ import annotations

import re
from pathlib import Path

_HERMES_HOME = Path.home() / ".hermes"
_TEXTBOOK_DIR = _HERMES_HOME / "knowledge" / "textbooks"

_RAW_BLOCK = re.compile(
    r'<details>\s*<summary>원본 대본 열기</summary>\s*```.*?```\s*</details>',
    re.DOTALL,
)
_LEGACY_SECTIONS = re.compile(r'^## (원본 대본|참고|원본 대본 확인|내용 구분|원본 계보)\b.*$', re.MULTILINE)


def _clean(text: str) -> str:
    # remove raw transcript block
    text = _RAW_BLOCK.sub('', text)
    # remove legacy non-final sections and their body until next section/EOF
    lines = text.splitlines()
    out = []
    skip = False
    for line in lines:
        if skip:
            if line.startswith('## ') or line.startswith('---'):
                skip = False
            else:
                continue
        if _LEGACY_SECTIONS.match(line):
            skip = True
            continue
        out.append(line)
    return '\n'.join(out)


def migrate(path: Path) -> bool:
    text = path.read_text(encoding='utf-8')
    cleaned = _clean(text)
    if cleaned != text:
        path.write_text(cleaned, encoding='utf-8')
        return True
    return False


def main() -> int:
    changed = 0
    for sub in ['investment', 'mixed']:
        for path in sorted((_TEXTBOOK_DIR / sub).glob('*.md')):
            if migrate(path):
                changed += 1
    print(f"cleaned {changed} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
