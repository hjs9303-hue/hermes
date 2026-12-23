#!/usr/bin/env python3
"""diagram_check.py — 마크다운 문서의 ```text 그림이 지우님 폰 폭을 넘는지 본다.

쓰는 법:
    python3 ~/.hermes/scripts/diagram_check.py <파일.md> [<파일2.md> ...]

기준 (지우님 결정 2026-12-12, 티켓 261212-166):
    - 한 줄 34칸(한글 17자)까지 안전. 35~40칸은 경고, 40칸을 넘으면 실패.
    - 그림 한 장에 상자(┌) 10개까지. 넘으면 실패.
    - 색 표시(🟩 좋음 / 🟥 나쁨 / ⬜ 보통)가 없으면 경고만.

exit 0 = 통과, 1 = 실패, 2 = 파일을 읽을 수 없음.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

SAFE_W = 34
FAIL_W = 40
MAX_BOX = 10
FENCE = re.compile(r"^```(?:text|txt)\s*$", re.M)
COLORS = ("🟩", "🟥", "⬜")


def width(line: str) -> int:
    """화면 칸 수 — 한글·한자·이모지는 2칸으로 센다."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line)


def diagrams(text: str):
    """```text 블록 안의 줄 목록을 차례로 낸다."""
    # 261220-1264: 대문자·부가정보·물결 울타리도 같은 도식으로 본다(검사 없이 통과 방지)
    out, lines, inside, marker = [], [], False, ""
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r"^(```+|~~~+)\s*(?:text|txt)\b", s, re.I)
        if not inside and m:
            inside, lines, marker = True, [], m.group(1)[0]
        elif inside and re.fullmatch(re.escape(marker) + r"{3,}", s):
            inside = False
            out.append(lines)
        elif inside:
            lines.append(line)
    if inside:
        out.append(lines)
    return out


def check(path: Path) -> bool:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        print(f"✗ {path.name} — 열 수 없음: {err}")
        return False
    blocks = diagrams(text)
    if not blocks:
        print(f"· {path.name} — text 그림 없음 (검사할 것 없음)")
        return True
    ok = True
    print(f"· {path.name} — 그림 {len(blocks)}개")
    for i, lines in enumerate(blocks, 1):
        body = [l for l in lines if l.strip()]
        if not body:
            # 261220-1056: 빈 도식 블록은 검수할 게 없는 게 아니라 깨진 도식이다
            print(f"  {i}) 빈 도식 블록 — 실패")
            ok = False
            continue
        maxw = max((width(l) for l in body), default=0)
        boxes = sum(l.count("┌") for l in body)
        colors = [c for c in COLORS if any(c in l for l in body)]
        notes = []
        if maxw > FAIL_W:
            where = [str(n) for n, l in enumerate(lines, 1) if width(l) > FAIL_W]
            notes.append(f"폭 {maxw}칸 (기준 {FAIL_W}칸 초과, {','.join(where)}번째 줄)")
            ok = False
        elif maxw > SAFE_W:
            notes.append(f"폭 {maxw}칸 경고 (안전 {SAFE_W}칸)")
        if boxes > MAX_BOX:
            notes.append(f"상자 {boxes}개 (기준 {MAX_BOX}개 초과)")
            ok = False
        if not colors:
            notes.append("색 표시 없음")
        print(f"  {i}) {len(body)}줄 · 폭 {maxw}칸 · 상자 {boxes}개"
              + (f" · {' / '.join(notes)}" if notes else " · 정상"))
    print(("OK" if ok else "실패 — 위 줄을 줄이거나 그림을 나눠 주세요"))
    return ok


def main() -> int:
    if sys.argv[1:] in (["-h"], ["--help"]):
        print(__doc__.strip())
        return 0
    if any(a.startswith("-") for a in sys.argv[1:]):
        print(__doc__.strip())
        return 2
    if len(sys.argv) < 2:
        print(__doc__.strip())
        return 2
    results = [check(Path(a)) for a in sys.argv[1:]]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
