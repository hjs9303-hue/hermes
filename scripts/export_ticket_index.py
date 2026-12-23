#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261220-931: 큐 티켓 1줄 색인 생성기.

대기·진행중·완료·제안함·보류 티켓 제목을 한 줄씩 모아
공유/제미나이_발신함/티켓_1줄_색인.md 를 상시 갱신한다.
(제미나이가 같은 설계를 다시 내지 않도록 '이미 있는 일' 목록을 먼저 보게 한다.)

사용법:
  python3 export_ticket_index.py                # 색인 갱신
  python3 export_ticket_index.py --dry-run      # 파일 쓰지 않고 요약만
  python3 export_ticket_index.py --limit 800    # 분류별 상한(기본 800)
"""
import argparse
import pathlib
import re
import sys
from datetime import datetime

SHARED = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
ROOT = SHARED / "백로그_큐"
OUT = SHARED / "제미나이_발신함" / "티켓_1줄_색인.md"
SUBS = ("대기", "진행중", "완료", "제안함", "보류")

TITLE_RE = re.compile(r'^title:\s*"?(.+?)"?\s*$', re.M)
ID_RE = re.compile(r'^id:\s*"?(.+?)"?\s*$', re.M)
PRIO_RE = re.compile(r'^priority:\s*"?(.+?)"?\s*$', re.M)
BAD = (".bak", "백업", "__pycache__", "_archive", "아카이브", "/_")


def one_line(p):
    """티켓 md 한 개 → (id, prio, title) 또는 None."""
    try:
        head = p.read_text(encoding="utf-8", errors="ignore")[:4000]
    except OSError:
        return None
    m = TITLE_RE.search(head)
    title = (m.group(1) if m else p.stem).strip()
    if not title:
        return None
    i = ID_RE.search(head)
    tid = (i.group(1) if i else "").strip()
    if not tid:
        mm = re.search(r"(\d{6}-[\w\-]+)", p.name)
        tid = mm.group(1) if mm else p.stem[:24]
    pr = PRIO_RE.search(head)
    prio = (pr.group(1) if pr else "").strip()
    return tid, prio, re.sub(r"\s+", " ", title)


def collect(sub, limit):
    d = ROOT / sub
    if not d.is_dir():
        return []
    rows = []
    for p in d.rglob("*.md"):
        s = str(p)
        if any(b in s for b in BAD):
            continue
        if p.name.startswith("_"):
            continue
        r = one_line(p)
        if r:
            rows.append((p.stat().st_mtime, r))
    rows.sort(key=lambda x: -x[0])          # 최신 먼저
    return [r for _, r in rows[:limit]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--limit", type=int, default=800, help="분류별 상한")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    data = {sub: collect(sub, a.limit) for sub in SUBS}
    total = sum(len(v) for v in data.values())
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    lines = ["# 티켓 1줄 색인 (자동 생성 · %s)" % stamp,
             "",
             "> 제미나이 설계 전 '이미 있는 일' 확인용. 갱신: `python3 ~/.hermes/scripts/export_ticket_index.py`",
             "> " + " · ".join("%s %d" % (s, len(data[s])) for s in SUBS) + " · 합계 %d줄" % total,
             ""]
    for sub in SUBS:
        lines.append("## %s (%d)" % (sub, len(data[sub])))
        if not data[sub]:
            lines.append("- (없음)")
        for tid, prio, title in data[sub]:
            lines.append("- `%s`%s %s" % (tid, (" [%s]" % prio) if prio else "", title))
        lines.append("")
    text = "\n".join(lines)

    if a.dry_run:
        print("(미리보기) " + " · ".join("%s %d" % (s, len(data[s])) for s in SUBS) + " · 합계 %d줄" % total)
        print("\n".join(lines[:14]))
        return 0

    out = pathlib.Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print("색인 갱신: " + " · ".join("%s %d" % (s, len(data[s])) for s in SUBS)
          + " · 합계 %d줄 → %s" % (total, out))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
