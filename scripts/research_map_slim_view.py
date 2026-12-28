#!/usr/bin/env python3
"""research_map_slim_view.py — 조사지도 ~100줄 얇은 목차 뷰 + 보관 후보 MANIFEST 생성기 (0원 · 순수 stdlib).

무엇을 하나:
  1) 조사지도 INDEX(기본 `조사지도_INDEX_로컬.md`, 1,083줄)를 읽어 **~100줄 얇은 목차 카드**
     `<root>/state/research_map_slim_toc.md` 1장을 원자 덮어쓰기로 만든다.
     - 분야별 최신 카드 3개씩 · 최근 7일 새 카드 10개 · 비대 통파일 보관 후보 요약 · 읽는 법.
  2) 조사지도 폴더를 읽기 전용으로 훑어 **비대 파일(기본 500줄↑) 보관 후보 MANIFEST**
     `<root>/state/research_map_archive_manifest.json` 을 만든다.
     - 항목마다 경로 · 크기(bytes) · 줄수 · SHA-256 · 복원명령만 기록.
     - 실제 삭제/이동/이름변경은 0건 (delete=0 · move=0).

안전장치:
  - 출력은 `<root>/state/` 안의 정해진 파일명 2개만. `..` 탈출 · 심볼릭 링크 출력 · 정본 이름 덮어쓰기 거부.
  - 입력은 읽기만 한다. 심볼릭 링크·비밀값 의심 파일명·금지 경로(`/mnt/nas_10tb/인우`)는 건너뛴다.
  - 롤백: 환경변수 `RESEARCH_SLIM_VIEW_V1=0` → 아무것도 쓰지 않고 rc=0.
  - 새 데몬/타이머/DB 없음. 잠금 파일 1개(0바이트)는 flock 전용.

사용:
  python3 ~/.hermes/scripts/research_map_slim_view.py
  python3 ~/.hermes/scripts/research_map_slim_view.py --dry-run
  python3 ~/.hermes/scripts/research_map_slim_view.py --selftest
"""

from __future__ import annotations

import argparse
import datetime as _dt
import fcntl
import hashlib
import json
import os
import re
import shlex
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
ENV_FLAG = "RESEARCH_SLIM_VIEW_V1"
SCHEMA_MANIFEST = "RESEARCH_MAP_ARCHIVE_MANIFEST_V1"

TOC_NAME = "research_map_slim_toc.md"
MANIFEST_NAME = "research_map_archive_manifest.json"
LOCK_NAME = ".research_map_slim_view.lock"
ALLOWED_OUTPUT_NAMES = (TOC_NAME, MANIFEST_NAME)

DEFAULT_THRESHOLD_LINES = 500
DEFAULT_MAX_LINES = 100
DEFAULT_INDEX_NAMES = ("조사지도_INDEX_로컬.md", "INDEX_로컬.md")
DEFAULT_NAS_RESEARCH_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도"
ARCHIVE_DIR_HINT = "_archive_bigfiles"

# state 정본/타 슬롯 산출물 — 절대 덮어쓰지 않는다.
PROTECTED_NAMES = frozenset(
    {
        "parts_index.json",
        "dependency_mesh.json",
        "parts_usage_scores.json",
        "library_catalog_v1.json",
        "library_map_5shelves.md",
        "map5_gaps_current.md",
        "queue.db",
        "state.db",
        "조사지도_INDEX_로컬.md",
        "INDEX_로컬.md",
    }
)
FORBIDDEN_PATH_TOKENS = ("/mnt/nas_10tb/인우", "/인우/")
SECRET_NAME_RE = re.compile(r"(?i)(\.env$|\.pem$|\.key$|secret|credential|oauth_token|id_rsa)")

# 분야 10칸 — 위에서부터 우선(동점일 때 앞 분야).
DOMAINS: List[Tuple[str, Tuple[str, ...]]] = [
    ("투자", ("투자", "invest", "주식", "차트", "타점", "백테스트", "배당", "포트폴리오", "차분남", "코봉", "라오어", "레이더")),
    ("공부", ("study", "공부", "교재", "시험", "ncs", "면접", "법령", "문제", "회독", "부산교통", "운전직", "기계", "계산드릴", "ox")),
    ("교통·교번", ("교번", "shift", "기관사", "열차", "노선", "2호선", "출퇴근", "막차", "첫차")),
    ("AI·에이전트", ("에이전트", "ai", "hermes", "헤르메스", "gemini", "제미나이", "코덱스", "codex", "클로드", "llm", "프롬프트", "토큰", "위임", "슬롯", "유튜브", "yt")),
    ("정부혜택·보험", ("정부", "보조금", "환급", "국세", "지방세", "건강보험", "실손", "보험", "복지", "바우처", "혜택", "연금", "지원금")),
    ("쇼핑·적립", ("쇼핑", "타오바오", "무신사", "쿠팡", "네이버", "배송", "배대지", "적립", "포인트", "쿠폰", "구매", "직구")),
    ("음악", ("음악", "뮤직", "musewave", "멜론", "벅스", "지니", "플레이어", "노래", "가사")),
    ("디자인·앱", ("디자인", "ui", "ux", "테마", "폰트", "레이아웃", "대시보드", "앱", "html", "css", "샘플")),
    ("서버·NAS·큐", ("서버", "nas", "시놀로지", "n100", "백업", "서비스", "타이머", "데몬", "db", "큐", "잠금", "브릿지", "네트워크", "라우터", "통신")),
]
OTHER_DOMAIN = "기타"


def _is_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1") != "0"


# ---------------------------------------------------------------------------
# 측정 유틸 (읽기 전용)
# ---------------------------------------------------------------------------


def _measure_file(path: Path) -> Tuple[int, int, str]:
    """(bytes, newline_count, sha256) — 한 번 스트리밍 읽기로 셋 다 계산."""
    h = hashlib.sha256()
    size = 0
    lines = 0
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            size += len(chunk)
            lines += chunk.count(b"\n")
            h.update(chunk)
    return size, lines, h.hexdigest()


def _is_forbidden_or_secret(path: Path) -> bool:
    posix = path.as_posix()
    for tok in FORBIDDEN_PATH_TOKENS:
        if tok in posix:
            return True
    return bool(SECRET_NAME_RE.search(path.name))


def _kw_hit(hay: str, kw: str) -> bool:
    """한글 키워드는 부분 포함, ASCII 짧은 키워드는 단어 경계로 판정(예: 'ai'가 'email'에 안 걸리게)."""
    if not kw.isascii():
        return kw in hay
    return re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", hay) is not None


def classify_domain(text: str) -> str:
    hay = text.lower()
    best_name = OTHER_DOMAIN
    best_score = 0
    for name, kws in DOMAINS:
        score = 0
        for kw in kws:
            if _kw_hit(hay, kw):
                score += 1
        if score > best_score:
            best_score = score
            best_name = name
    return best_name


# ---------------------------------------------------------------------------
# INDEX 파싱 + 날짜
# ---------------------------------------------------------------------------

_LINK_BULLET_RE = re.compile(r"^\s*-\s+\[(?P<title>.+?)\]\((?P<link>[^)]+)\)\s*(?:—|--|-)?\s*(?P<desc>.*)$")
_CODE_BULLET_RE = re.compile(r"^\s*-\s+`(?P<name>[^`]+)`\s*(?:—|--|-)?\s*(?P<desc>.*)$")
_DATE_YMD_RE = re.compile(r"(20\d{2})[-_.](\d{1,2})[-_.](\d{1,2})")
_DATE_6_RE = re.compile(r"(?<!\d)(\d{2})(\d{2})(\d{2})(?!\d)")


def _date_from_text(text: str) -> Optional[_dt.date]:
    m = _DATE_YMD_RE.search(text)
    if m:
        try:
            return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    m = _DATE_6_RE.search(text)
    if m:
        try:
            return _dt.date(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    return None


def _extract_date(entry: Dict[str, str]) -> Optional[_dt.date]:
    for field in ("link", "title", "desc"):
        d = _date_from_text(entry.get(field, ""))
        if d:
            return d
    return None


def parse_index(index_path: Path) -> Dict[str, Any]:
    """INDEX_로컬.md를 읽어 불릿 항목(title/link/desc/section/domain/date)으로 정리한다. 읽기만 한다."""
    raw = index_path.read_text(encoding="utf-8", errors="replace")
    lines = raw.splitlines()
    entries: List[Dict[str, Any]] = []
    section = ""
    for line in lines:
        s = line.strip()
        if s.startswith("## "):
            section = s[3:].strip()
            continue
        m = _LINK_BULLET_RE.match(line)
        if m:
            title, link, desc = m.group("title").strip(), m.group("link").strip(), m.group("desc").strip()
        else:
            m = _CODE_BULLET_RE.match(line)
            if not m:
                continue
            title = m.group("name").strip()
            link = title
            desc = m.group("desc").strip()
        e = {"title": title, "link": link, "desc": desc, "section": section}
        e["date"] = _extract_date(e)
        e["domain"] = classify_domain(f"{title} {link} {desc}")
        entries.append(e)
    return {"lines": len(lines), "bytes": index_path.stat().st_size, "entries": entries}


# ---------------------------------------------------------------------------
# 조사지도 폴더 스캔 → MANIFEST
# ---------------------------------------------------------------------------


def scan_research_dir(research_dir: Path, threshold_lines: int) -> Dict[str, Any]:
    """조사지도 폴더를 읽기 전용으로 훑어 비대 파일(>=threshold_lines) 후보를 모은다. 아무것도 옮기지 않는다."""
    files_scanned = 0
    files_skipped = 0
    read_errors = 0
    candidates: List[Dict[str, Any]] = []
    total_bytes = 0

    for dirpath, dirnames, filenames in os.walk(research_dir, followlinks=False):
        dpath = Path(dirpath)
        # 심볼릭 링크 디렉터리는 내려가지 않는다.
        dirnames[:] = sorted(d for d in dirnames if not (dpath / d).is_symlink())
        for fn in sorted(filenames):
            p = dpath / fn
            if p.is_symlink() or not p.is_file():
                files_skipped += 1
                continue
            if _is_forbidden_or_secret(p):
                files_skipped += 1
                continue
            try:
                size, lines, sha = _measure_file(p)
            except OSError:
                read_errors += 1
                continue
            files_scanned += 1
            total_bytes += size
            if lines >= threshold_lines:
                rel = p.relative_to(research_dir).as_posix()
                archive_hint = research_dir / ARCHIVE_DIR_HINT / rel
                candidates.append(
                    {
                        "path": rel,
                        "bytes": size,
                        "lines": lines,
                        "sha256": sha,
                        "restore_cmd": "cp -n %s %s" % (shlex.quote(str(archive_hint)), shlex.quote(str(p))),
                    }
                )

    candidates.sort(key=lambda c: (-c["lines"], c["path"]))
    return {
        "files_scanned": files_scanned,
        "files_skipped": files_skipped,
        "read_errors": read_errors,
        "total_bytes": total_bytes,
        "candidates": candidates,
        "candidates_total_bytes": sum(c["bytes"] for c in candidates),
        "candidates_total_lines": sum(c["lines"] for c in candidates),
    }


# ---------------------------------------------------------------------------
# 얇은 목차 (~100줄)
# ---------------------------------------------------------------------------


def _clip(s: str, n: int) -> str:
    s = re.sub(r"\s+", " ", s or "").strip()
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + "…"


def _fmt_int(n: int) -> str:
    return f"{n:,}"


def _read_gap_line(root: Path) -> str:
    gap_path = root / "state" / "map5_gaps_current.md"
    if not gap_path.is_file():
        return "- 01 조사지도 빈칸: (map5_gaps_current.md 없음 — 0-A 스캐너를 먼저 돌리면 여기에 표시)"
    try:
        txt = gap_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "- 01 조사지도 빈칸: (읽기 실패)"
    m = re.search(
        r"^\|\s*01 조사지도\s*\|\s*([\d,]+)\s*\|\s*([\d,]+)\s*\|\s*([\d,]+)\s*\|\s*(.*?)\s*\|",
        txt,
        re.MULTILINE,
    )
    if not m:
        return "- 01 조사지도 빈칸: (map5_gaps_current.md에 01 조사지도 행 없음)"
    total = int(m.group(1).replace(",", ""))
    verified = int(m.group(2).replace(",", ""))
    gap = int(m.group(3).replace(",", ""))
    pct = (verified / total * 100.0) if total else 0.0
    reasons = m.group(4).strip()
    return f"- **01 조사지도 빈칸**: 검증 {verified}/{total} ({pct:.1f}%) · 빈칸 {gap} ({reasons}) — 출처 `state/map5_gaps_current.md`"


def _entry_line(e: Dict[str, Any], include_domain: bool = False) -> str:
    d = e.get("date")
    date_s = d.isoformat() if d else "날짜?"
    link = _clip(str(e.get("link", "")), 90)
    text = _clip(str(e.get("desc", "")) or str(e.get("title", "")), 70)
    dom = f" [{e.get('domain')}]" if include_domain else ""
    tail = f" — {text}" if text else ""
    return f"- {date_s}{dom} · `{link}`{tail}"


def build_toc(
    index_info: Dict[str, Any],
    scan_info: Dict[str, Any],
    gap_line: str,
    index_path: Path,
    research_dir: Path,
    threshold_lines: int,
    max_lines: int,
    now: Optional[_dt.datetime] = None,
) -> List[str]:
    now = now or _dt.datetime.now()
    entries: List[Dict[str, Any]] = index_info["entries"]
    out: List[str] = []

    header = (
        f"# 조사지도 얇은 목차 (원본 INDEX {_fmt_int(index_info['lines'])}줄 → 이 카드 · 자동 생성 0원 · delete=0)"
    )
    out.append(header)
    out.append(
        f"> 원본 `{index_path.name}` {_fmt_int(index_info['lines'])}줄/{_fmt_int(index_info['bytes'])}B **무수정** · "
        f"스캔 {_fmt_int(scan_info['files_scanned'])}파일 · 보관 후보(≥{threshold_lines}줄) **{len(scan_info['candidates'])}개** · "
        f"생성 {now.strftime('%Y-%m-%d %H:%M')} · 롤백 `{ENV_FLAG}=0`"
    )
    out.append(
        f"> 규칙: 작업 전 이 카드부터 1초에 훑고 → 필요할 때만 원본 INDEX나 "
        f"`state/{MANIFEST_NAME}`을 연다 (원본 이동·삭제 0)."
    )
    out.append(gap_line)
    out.append("")

    # 1) 분야별 최신 카드 3개씩
    by_domain: Dict[str, List[Dict[str, Any]]] = {name: [] for name, _ in DOMAINS}
    by_domain[OTHER_DOMAIN] = []
    for e in entries:
        by_domain.setdefault(e["domain"], []).append(e)

    out.append(f"## 1. 분야별 최신 카드 (분야별 최신 3개씩 · 전체 {_fmt_int(len(entries))}장 중)")
    order = [name for name, _ in DOMAINS] + [OTHER_DOMAIN]
    for name in order:
        items = by_domain.get(name, [])
        if not items:
            continue
        items_sorted = sorted(items, key=lambda e: (e["date"] or _dt.date.min, e["link"]), reverse=True)
        seen_links = set()
        picked: List[Dict[str, Any]] = []
        for e in items_sorted:
            if e["link"] in seen_links:
                continue
            seen_links.add(e["link"])
            picked.append(e)
            if len(picked) >= 3:
                break
        out.append(f"### {name} ({len(items)}건)")
        for e in picked:
            out.append(_entry_line(e))
    out.append("")

    # 2) 최근 7일 새 카드
    since = (now.date() - _dt.timedelta(days=7))
    recent: List[Dict[str, Any]] = []
    seen = set()
    for e in sorted(entries, key=lambda e: (e["date"] or _dt.date.min), reverse=True):
        d = e.get("date")
        if not d or d < since:
            continue
        key = (e["link"], e["title"])
        if key in seen:
            continue
        seen.add(key)
        recent.append(e)
        if len(recent) >= 10:
            break
    out.append(f"## 2. 최근 7일 새 카드 ({len(recent)}장 · {since.isoformat()} 이후)")
    if recent:
        for e in recent:
            out.append(_entry_line(e, include_domain=True))
    else:
        out.append("- (최근 7일 날짜가 붙은 카드 없음 — 원본 INDEX의 최신 항목 참조)")
    out.append("")

    # 3) 비대 통파일 보관 후보 요약
    cands = scan_info["candidates"]
    out.append(
        f"## 3. 비대 통파일 보관 후보 (≥{threshold_lines}줄 · {len(cands)}개 · "
        f"{_fmt_int(scan_info['candidates_total_bytes'])}B · 이동 0)"
    )
    if cands:
        for c in cands[:6]:
            out.append(
                f"- `{_clip(c['path'], 70)}` — {_fmt_int(c['lines'])}줄 · {_fmt_int(c['bytes'])}B · "
                f"SHA `{c['sha256'][:12]}`"
            )
        if len(cands) > 6:
            out.append(f"- 외 {len(cands) - 6}개 — 전체 해시·복원명령은 `state/{MANIFEST_NAME}`")
    else:
        out.append(f"- (≥{threshold_lines}줄 비대 파일 없음)")
    out.append("")

    # 4) 읽는 법
    out.append("## 4. 읽는 법 · 검색 · 갱신")
    out.append(f"- 카드 먼저 → 원본: `{index_path}` · 보관 MANIFEST: `state/{MANIFEST_NAME}`")
    out.append(f"- 검색: `grep -rn \"<키워드>\" {shlex.quote(str(research_dir))} --include=\"*.md\" | head`")
    out.append("- 복원(나중에 실제 이동한 뒤에만): MANIFEST 각 항목의 `restore_cmd` 그대로 실행 (`cp -n`).")
    out.append("- 갱신: `python3 ~/.hermes/scripts/research_map_slim_view.py` (매번 이 카드·MANIFEST 1장 원자 덮어쓰기)")
    out.append(f"- 롤백: `{ENV_FLAG}=0` → 아무것도 쓰지 않고 rc=0")

    # 줄 수 상한 (엄격)
    max_lines = max(int(max_lines), 12)
    if len(out) > max_lines:
        out = out[: max_lines - 1]
        out.append("…(이하 생략 — 원본 INDEX_로컬.md · state/research_map_archive_manifest.json 참조)")
    return out


# ---------------------------------------------------------------------------
# 원자 쓰기 (state 안 허용 파일명만)
# ---------------------------------------------------------------------------


def _validate_output(out_path: Path, state_dir: Path) -> Tuple[bool, str]:
    if out_path.name in PROTECTED_NAMES:
        return False, f"protected_canonical_filename:{out_path.name}"
    if out_path.name not in ALLOWED_OUTPUT_NAMES:
        return False, f"output_name_not_allowed:{out_path.name}"
    if ".." in out_path.parts:
        return False, "path_traversal_detected"
    try:
        state_real = state_dir.resolve(strict=True)
    except FileNotFoundError:
        return False, "state_dir_missing"
    if not state_real.is_dir():
        return False, "state_dir_not_directory"
    if state_dir.is_symlink():
        return False, "state_dir_symlink_refused"
    if out_path.is_symlink():
        return False, "symlink_output_refused"
    parent_real = out_path.parent.resolve(strict=False)
    target_real = out_path.resolve(strict=False)
    try:
        parent_real.relative_to(state_real)
        target_real.relative_to(state_real)
    except ValueError:
        return False, "escape_outside_state_dir"
    if parent_real != state_real:
        return False, "must_be_direct_child_of_state_dir"
    return True, "ok"


def _flock(lock_path: Path, retries: int = 2, sleep_s: float = 5.0):
    """잠금 대기 상한: 비블로킹 시도 최대 3회(2회 대기) — waste_guard 규칙."""
    lf = open(lock_path, "a+", encoding="utf-8")
    ok = False
    for i in range(retries + 1):
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            ok = True
            break
        except BlockingIOError:
            if i < retries:
                time.sleep(sleep_s)
    if not ok:
        lf.close()
        return None
    return lf


def atomic_write_text(out_path: Path, content: str, state_dir: Path, lock_handle=None) -> Dict[str, Any]:
    ok, reason = _validate_output(out_path, state_dir)
    if not ok:
        return {"written": False, "reason": reason}
    own_lock = False
    lf = lock_handle
    if lf is None:
        lf = _flock(state_dir / LOCK_NAME)
        if lf is None:
            return {"written": False, "reason": "lock_busy_timeout"}
        own_lock = True
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=str(state_dir), prefix=".research_map_slim.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as tf:
            tf.write(content)
            tf.flush()
            os.fsync(tf.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, out_path)
        tmp = None
    except Exception as e:  # noqa: BLE001
        if tmp and os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return {"written": False, "reason": f"write_error:{type(e).__name__}"}
    finally:
        if own_lock and lf is not None:
            try:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
            finally:
                lf.close()
    return {"written": True, "reason": "ok", "path": str(out_path), "bytes": len(content.encode("utf-8"))}


# ---------------------------------------------------------------------------
# 전체 실행
# ---------------------------------------------------------------------------


def _default_research_dir(root: Path) -> Path:
    local = root / "local_rules" / "조사지도"
    if local.is_dir():
        return local
    nas = Path(DEFAULT_NAS_RESEARCH_DIR)
    if nas.is_dir():
        return nas
    return local


def _find_index(research_dir: Path, explicit: Optional[Path]) -> Optional[Path]:
    if explicit is not None:
        return explicit if explicit.is_file() else None
    for name in DEFAULT_INDEX_NAMES:
        p = research_dir / name
        if p.is_file():
            return p
    return None


def run(
    root: Path,
    research_dir: Optional[Path] = None,
    index_file: Optional[Path] = None,
    state_dir: Optional[Path] = None,
    threshold_lines: int = DEFAULT_THRESHOLD_LINES,
    max_lines: int = DEFAULT_MAX_LINES,
    dry_run: bool = False,
    now: Optional[_dt.datetime] = None,
) -> Dict[str, Any]:
    now = now or _dt.datetime.now()
    if not _is_enabled():
        return {
            "ok": True,
            "disabled": True,
            "env": f"{ENV_FLAG}=0",
            "written": False,
            "rc": 0,
            "delete_count": 0,
            "move_count": 0,
        }

    root = Path(root).expanduser()
    research_dir = Path(research_dir).expanduser() if research_dir else _default_research_dir(root)
    state_dir = Path(state_dir).expanduser() if state_dir else (root / "state")

    if not research_dir.is_dir():
        return {"ok": False, "reason": "research_dir_missing", "research_dir": str(research_dir), "written": False}
    if not state_dir.is_dir():
        return {"ok": False, "reason": "state_dir_missing", "state_dir": str(state_dir), "written": False}

    idx = _find_index(research_dir, Path(index_file).expanduser() if index_file else None)
    if idx is None:
        return {"ok": False, "reason": "index_file_missing", "research_dir": str(research_dir), "written": False}

    index_info = parse_index(idx)
    scan_info = scan_research_dir(research_dir, threshold_lines)
    gap_line = _read_gap_line(root)
    toc_lines = build_toc(
        index_info, scan_info, gap_line, idx, research_dir, threshold_lines, max_lines, now=now
    )
    toc_text = "\n".join(toc_lines) + "\n"

    manifest = {
        "schema": SCHEMA_MANIFEST,
        "version": VERSION,
        "generated_at": now.astimezone().strftime("%Y-%m-%dT%H:%M:%S%z") if now.tzinfo else now.strftime("%Y-%m-%dT%H:%M:%S") + " (local)",
        "rollback_env": f"{ENV_FLAG}=0",
        "mode": "READ_ONLY_MANIFEST_ONLY",
        "delete_count": 0,
        "move_count": 0,
        "research_dir": str(research_dir),
        "archive_dir_hint": str(research_dir / ARCHIVE_DIR_HINT),
        "index_file": str(idx),
        "index_lines": index_info["lines"],
        "index_bytes": index_info["bytes"],
        "slim_toc_lines": len(toc_lines),
        "threshold_lines": threshold_lines,
        "summary": {
            "files_scanned": scan_info["files_scanned"],
            "files_skipped": scan_info["files_skipped"],
            "read_errors": scan_info["read_errors"],
            "scanned_total_bytes": scan_info["total_bytes"],
            "archive_candidates": len(scan_info["candidates"]),
            "candidates_total_bytes": scan_info["candidates_total_bytes"],
            "candidates_total_lines": scan_info["candidates_total_lines"],
        },
        "candidates": scan_info["candidates"],
    }
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"

    toc_path = state_dir / TOC_NAME
    manifest_path = state_dir / MANIFEST_NAME

    summary = {
        "ok": True,
        "version": VERSION,
        "dry_run": dry_run,
        "research_dir": str(research_dir),
        "index_file": str(idx),
        "index_lines": index_info["lines"],
        "index_bytes": index_info["bytes"],
        "index_entries": len(index_info["entries"]),
        "slim_toc_lines": len(toc_lines),
        "max_lines": max_lines,
        "files_scanned": scan_info["files_scanned"],
        "files_skipped": scan_info["files_skipped"],
        "threshold_lines": threshold_lines,
        "archive_candidates": len(scan_info["candidates"]),
        "candidates_total_bytes": scan_info["candidates_total_bytes"],
        "candidates_total_lines": scan_info["candidates_total_lines"],
        "toc_out": str(toc_path),
        "manifest_out": str(manifest_path),
        "delete_count": 0,
        "move_count": 0,
        "written": False,
    }

    if dry_run:
        return summary

    # 두 파일을 같은 잠금 아래 원자 교체.
    lock = _flock(state_dir / LOCK_NAME)
    if lock is None:
        summary.update({"ok": False, "reason": "lock_busy_timeout"})
        return summary
    try:
        w1 = atomic_write_text(toc_path, toc_text, state_dir, lock_handle=lock)
        if not w1.get("written"):
            summary.update({"ok": False, "reason": "toc_" + str(w1.get("reason"))})
            return summary
        w2 = atomic_write_text(manifest_path, manifest_text, state_dir, lock_handle=lock)
        if not w2.get("written"):
            summary.update({"ok": False, "reason": "manifest_" + str(w2.get("reason"))})
            return summary
    finally:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        finally:
            lock.close()

    summary.update(
        {
            "written": True,
            "toc_bytes": w1.get("bytes"),
            "manifest_bytes": w2.get("bytes"),
        }
    )
    return summary


# ---------------------------------------------------------------------------
# 자체 시험 (--selftest)
# ---------------------------------------------------------------------------


def _selftest() -> int:
    passed = 0

    def check(cond: bool, name: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"SELFTEST_FAIL: {name}")
        passed += 1

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        root = base / ".hermes"
        rmap = root / "local_rules" / "조사지도"
        state = root / "state"
        rmap.mkdir(parents=True)
        state.mkdir(parents=True)

        # INDEX fixture: 200여 줄(도메인·날짜 섞음) — 원본은 무수정이어야 한다.
        idx = rmap / "조사지도_INDEX_로컬.md"
        idx_lines = ["# 조사지도 한눈 목차 (자체시험)", ""]
        idx_lines.append("- `자동적재_2026-12-27.md` — 완료 티켓 핵심 사실 자동 적재 (2026-12-27)")
        idx_lines.append("<!-- AUTO-UNIFIED-INDEX-START -->")
        idx_lines.append("## 자동 색인 — 조사지도 추가 문서")
        for i in range(150):
            dom = ["투자", "공부", "교번", "에이전트", "정부혜택", "쇼핑", "음악", "디자인", "서버"][i % 9]
            day = 1 + (i % 27)
            month = 12 if i > 60 else 11
            idx_lines.append(
                f"- [{dom} 조사 카드 {i}](2026-{month:02d}-{day:02d}_{dom}_카드_{i}.md) — {dom} 관련 조사 요약 {i}"
            )
        idx_lines.append("## 통합 색인 — 티켓 증거 저장소 (공유/백로그_큐/증거/)")
        idx_lines.append("- 개별 티켓 실측 증거 1083건 보관 (조회: `ls 공유/백로그_큐/증거/ | grep <티켓ID>`)")
        idx.write_text("\n".join(idx_lines) + "\n", encoding="utf-8")
        idx_bytes_before = idx.read_bytes()

        big1 = rmap / "자동적재_2026-12-20.md"
        big1.write_text("big line\n" * 1200, encoding="utf-8")
        big2 = rmap / "archive_raw_261222" / "그래프_맵.md"
        big2.parent.mkdir()
        big2.write_text("graph\n" * 600, encoding="utf-8")
        small = rmap / "짧은_카드.md"
        small.write_text("short\nok\n", encoding="utf-8")
        sec = rmap / "api_secret.txt"
        sec.write_text("line\n" * 600, encoding="utf-8")  # 600줄이어도 비밀 의심 이름 → 제외

        # 원본 무변경 기준 해시
        before = {p.relative_to(rmap).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(rmap.rglob("*")) if p.is_file()}

        res = run(root, threshold_lines=500, max_lines=100)
        check(res["ok"] is True and res["written"] is True, "run_ok")
        check(res["index_lines"] == len(idx_lines), "index_lines_count")
        check(res["slim_toc_lines"] <= 100, "toc_capped_100")
        check(res["files_scanned"] == 4, "secret_skipped_from_scan")  # idx, big1, big2, small
        check(res["files_skipped"] == 1, "secret_skip_count")
        check(res["archive_candidates"] == 2, "threshold_500_candidates")  # big1, big2 (idx 158줄?)

        toc = (state / TOC_NAME).read_text(encoding="utf-8")
        check(len(toc.splitlines()) <= 100, "toc_file_le_100_lines")
        check("## 1. 분야별 최신 카드" in toc and "## 2. 최근 7일 새 카드" in toc, "toc_sections")
        check("## 3. 비대 통파일 보관 후보" in toc and "자동적재_2026-12-20.md" in toc, "toc_bigfile_section")
        check("01 조사지도 빈칸" in toc, "gap_line_present")

        man = json.loads((state / MANIFEST_NAME).read_text(encoding="utf-8"))
        check(man["schema"] == SCHEMA_MANIFEST and man["delete_count"] == 0 and man["move_count"] == 0, "manifest_meta")
        paths = [c["path"] for c in man["candidates"]]
        check("자동적재_2026-12-20.md" in paths and "archive_raw_261222/그래프_맵.md" in paths, "manifest_candidate_paths")
        check("api_secret.txt" not in paths, "secret_not_in_manifest")
        for c in man["candidates"]:
            p = rmap / c["path"]
            b = p.read_bytes()
            check(c["sha256"] == hashlib.sha256(b).hexdigest(), f"manifest_sha_match:{c['path']}")
            check(c["bytes"] == len(b) and c["lines"] == b.count(b"\n"), f"manifest_size_lines:{c['path']}")
            check("cp -n" in c["restore_cmd"] and c["path"] in c["restore_cmd"], f"manifest_restore_cmd:{c['path']}")
            check(set(c.keys()) == {"path", "bytes", "lines", "sha256", "restore_cmd"}, f"manifest_only_fields:{c['path']}")

        # 원본 무변경 · 이동/삭제 0
        after = {p.relative_to(rmap).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(rmap.rglob("*")) if p.is_file()}
        check(before == after and set(before) == set(after), "originals_unchanged")
        check(idx.read_bytes() == idx_bytes_before, "index_bytes_unchanged")
        check(big1.exists() and big2.exists() and small.exists() and sec.exists(), "all_originals_still_exist")

        # 재실행: 같은 파일명 원자 덮어쓰기 · 임시파일 잔여 0 · state에 정해진 파일만
        res2 = run(root, threshold_lines=500, max_lines=100)
        check(res2["ok"] is True, "rerun_ok")
        leftovers = [p.name for p in state.iterdir() if ".tmp" in p.name]
        check(leftovers == [], "no_tmp_leftovers")
        state_names = sorted(p.name for p in state.iterdir())
        check(state_names == sorted([TOC_NAME, MANIFEST_NAME, LOCK_NAME]), f"state_only_allowed_files:{state_names}")

        # 줄 수 상한 40
        res3 = run(root, threshold_lines=500, max_lines=40)
        check(res3["ok"] is True and res3["slim_toc_lines"] <= 40, "toc_capped_40")
        check(len((state / TOC_NAME).read_text(encoding="utf-8").splitlines()) <= 40, "toc_file_le_40")

        # dry-run: 아무것도 안 씀
        toc_hash = (state / TOC_NAME).read_bytes()
        res4 = run(root, threshold_lines=500, max_lines=100, dry_run=True)
        check(res4["ok"] is True and res4["written"] is False, "dry_run_ok")
        check((state / TOC_NAME).read_bytes() == toc_hash, "dry_run_no_write")

        # 롤백: ENV=0 → 파일 그대로, written False, rc 0
        prev = os.environ.get(ENV_FLAG)
        try:
            os.environ[ENV_FLAG] = "0"
            res5 = run(root, threshold_lines=500, max_lines=100)
            check(res5["ok"] is True and res5.get("disabled") is True and res5.get("written") is False, "rollback_disabled")
            check((state / TOC_NAME).read_bytes() == toc_hash, "rollback_no_write")
        finally:
            if prev is None:
                os.environ.pop(ENV_FLAG, None)
            else:
                os.environ[ENV_FLAG] = prev

        # 출력 보호: 정본 이름 · 허용 밖 이름 · 탈출 · 심볼릭 링크 거부
        w_prot = atomic_write_text(state / "map5_gaps_current.md", "x", state)
        check(w_prot["written"] is False and "protected_canonical_filename" in w_prot["reason"], "protected_name_blocked")
        w_bad = atomic_write_text(state / "other.md", "x", state)
        check(w_bad["written"] is False and "output_name_not_allowed" in w_bad["reason"], "non_allowed_name_blocked")
        w_esc = atomic_write_text(state / ".." / "escape.md", "x", state)
        check(w_esc["written"] is False, "traversal_blocked")

        outside = base / "outside.md"
        outside.write_text("keep", encoding="utf-8")
        toc_real = state / TOC_NAME
        toc_real.unlink()
        toc_real.symlink_to(outside)
        w_sym = atomic_write_text(toc_real, "evil", state)
        check(w_sym["written"] is False and w_sym["reason"] == "symlink_output_refused", "symlink_output_blocked")
        check(outside.read_text(encoding="utf-8") == "keep", "outside_untouched")

    print(f"RESEARCH_SLIM_VIEW_SELFTEST_PASS count={passed} rc=0")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="조사지도 ~100줄 얇은 목차 뷰 + 보관 후보 MANIFEST 생성기 (delete=0)")
    ap.add_argument("--root", type=Path, default=Path.home() / ".hermes", help="기준 루트 (기본 ~/.hermes)")
    ap.add_argument("--research-dir", type=Path, default=None, help="조사지도 폴더 (기본 <root>/local_rules/조사지도)")
    ap.add_argument("--index-file", type=Path, default=None, help="INDEX 파일 (기본 조사지도_INDEX_로컬.md)")
    ap.add_argument("--state-dir", type=Path, default=None, help="출력 state 폴더 (기본 <root>/state)")
    ap.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD_LINES, help="비대 파일 기준 줄 수 (기본 500)")
    ap.add_argument("--max-lines", type=int, default=DEFAULT_MAX_LINES, help="목차 카드 최대 줄 수 (기본 100)")
    ap.add_argument("--dry-run", action="store_true", help="쓰지 않고 요약 JSON만 출력")
    ap.add_argument("--selftest", action="store_true", help="격리 자체 시험 실행")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    res = run(
        root=args.root,
        research_dir=args.research_dir,
        index_file=args.index_file,
        state_dir=args.state_dir,
        threshold_lines=args.threshold,
        max_lines=args.max_lines,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False))
    if res.get("disabled"):
        return 0
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
