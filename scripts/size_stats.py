#!/usr/bin/env python3
"""백로그_큐/완료/의 size 태그 티켓을 집계해 공유/규모_사례기록.md '2차 관측' 아래에 자동 갱신한다."""

from __future__ import annotations

import argparse
import re
import shutil
from datetime import datetime
from pathlib import Path

DONE_DIR = Path("/home/fred9303/.hermes/local_queue/백로그_큐/완료")
LOG_FILE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/규모_사례기록.md")

START_MARK = "<!-- SIZE_STATS_START -->"
END_MARK = "<!-- SIZE_STATS_END -->"
SIZES = ("작음", "중간", "큼")
MISTAKE_RE = re.compile(r"(?:\b(?:reap|handoff|reject)\b|반려(?:됨|:|\s*\()|되선점|자동\s*반납|인계(?:됨|:|\s*→))", re.I)


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    fm: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, parts[2]


def parse_iso(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(val)
    except ValueError:
        return None


def fmt_dur(sec: float | None) -> str:
    if sec is None or sec < 0:
        return "-"
    total_sec = int(round(sec))
    mins, s = divmod(total_sec, 60)
    hrs, m = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}시간 {m}분"
    if mins > 0:
        return f"{mins}분 {s}초" if s else f"{mins}분"
    return f"{s}초"


def extract_progress_section(body: str) -> str:
    m = re.search(r"^##\s*진행\s*기록\s*$([\s\S]*)", body, re.M)
    return m.group(1) if m else ""


def collect_tickets(done_dir: Path) -> list[dict]:
    rows: list[dict] = []
    for p in sorted(done_dir.glob("*.md")):
        txt = p.read_text(encoding="utf-8", errors="replace")
        fm, body = parse_frontmatter(txt)
        size = fm.get("size", "").strip()
        if size not in SIZES:
            continue
        created = parse_iso(fm.get("created"))
        claimed = parse_iso(fm.get("claimed_at"))
        completed = parse_iso(fm.get("completed_at"))
        claim_dur = (completed - claimed).total_seconds() if (claimed and completed) else None
        total_dur = (completed - created).total_seconds() if (created and completed) else None

        prog = extract_progress_section(body)
        has_mistake = bool(MISTAKE_RE.search(prog))
        rows.append(
            {
                "id": fm.get("id") or p.stem.split("_", 1)[0],
                "size": size,
                "claim_sec": claim_dur,
                "total_sec": total_dur,
                "mistake": has_mistake,
            }
        )
    return rows


def render_block(rows: list[dict], now_str: str) -> str:
    lines = [
        START_MARK,
        f"### 자동 집계 (`size_stats.py`, {now_str} 기준 · 총 {len(rows)}건)",
        "",
        "| 규모 | 건수 | 표본 판정 | 선점→완료 평균 | 선점→완료 최대 | 총 소요 평균 | 총 소요 최대 | 실수(반려·되선점·인계) |",
        "|---|---:|---|---:|---:|---:|---:|---:|",
    ]
    for sz in SIZES:
        sub = [r for r in rows if r["size"] == sz]
        cnt = len(sub)
        claims = [r["claim_sec"] for r in sub if r["claim_sec"] is not None]
        totals = [r["total_sec"] for r in sub if r["total_sec"] is not None]
        mistakes = sum(1 for r in sub if r["mistake"])

        c_avg = fmt_dur(sum(claims) / len(claims)) if claims else "-"
        c_max = fmt_dur(max(claims)) if claims else "-"
        t_avg = fmt_dur(sum(totals) / len(totals)) if totals else "-"
        t_max = fmt_dur(max(totals)) if totals else "-"

        if cnt < 3:
            status = "표본 부족"
            c_avg_disp = f"표본 부족 ({c_avg})" if claims else "표본 부족"
            t_avg_disp = f"표본 부족 ({t_avg})" if totals else "표본 부족"
        else:
            status = "집계 가능"
            c_avg_disp = c_avg
            t_avg_disp = t_avg

        lines.append(
            f"| {sz} | {cnt}건 | {status} | {c_avg_disp} | {c_max} | {t_avg_disp} | {t_max} | {mistakes}건 |"
        )
    lines.append("")
    lines.append(
        "> ※ 3건 미만 규모는 평균을 신뢰할 수 없어 **표본 부족**으로 표시합니다. "
        "실수는 `## 진행 기록`에 반려·되선점·인계 이력이 있는 건수입니다."
    )
    lines.append(END_MARK)
    return "\n".join(lines)


def update_markdown(md_path: Path, block: str) -> str:
    orig = md_path.read_text(encoding="utf-8")
    if START_MARK in orig and END_MARK in orig:
        new_text = re.sub(
            re.escape(START_MARK) + r"[\s\S]*?" + re.escape(END_MARK),
            block,
            orig,
            count=1,
        )
        return new_text

    # '## 2차 관측' 섹션의 끝(다음 '## ' 직전 또는 파일 끝)에 덧붙임
    m = re.search(r"^##\s*2차 관측[^\n]*\n", orig, re.M)
    if not m:
        return orig.rstrip() + "\n\n## 2차 관측\n\n" + block + "\n"
    rest = orig[m.end():]
    m_next = re.search(r"^##\s+", rest, re.M)
    insert_at = m.end() + (m_next.start() if m_next else len(rest))
    prefix = orig[:insert_at].rstrip()
    suffix = orig[insert_at:].lstrip("\n")
    if suffix:
        return prefix + "\n\n" + block + "\n\n" + suffix
    return prefix + "\n\n" + block + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description="규모별 평균 소요 자동 집계")
    ap.add_argument("--dry-run", action="store_true", help="파일 수정 없이 표만 출력")
    args = ap.parse_args()

    rows = collect_tickets(DONE_DIR)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    block = render_block(rows, now_str)
    print(block)

    if not args.dry_run:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        bak = LOG_FILE.with_name(f"{LOG_FILE.name}.bak_261212_167_{ts}")
        if not list(LOG_FILE.parent.glob(f"{LOG_FILE.name}.bak_261212_167_*")):
            shutil.copy2(LOG_FILE, bak)
        updated = update_markdown(LOG_FILE, block)
        LOG_FILE.write_text(updated, encoding="utf-8")
        print(f"\nUPDATED: {LOG_FILE}")


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()

