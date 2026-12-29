#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""distill_orphan_diff.py — 📚 21+22+36번: 지식 증류기 + 자료 미아 방지기 + 변경분 문맥 전달 (0원 · 읽기 전용)

한 줄 요약:
  긴 문서·교훈을 원본 그대로 둔 채 핵심 규칙·주의·반례·롤백 1줄 요약으로 압축하고(21번),
  카탈로그에 없는 새 스크립트와 참조 0인 미연결 자산(미아)을 정확히 표시하고(22번),
  이전 버전 이후 달라진 줄 + 주변 1줄만 압축 전달한다(36번).

무엇을 하나:
  · distill <file> [--max-core 160]
        규칙/주의/반례/롤백 줄만 골라 1줄 핵심으로 압축(원본 파일·문자열 무변).
        lessons_work_core.md 형식(`+ [시각] 티켓 | 상태 | 성공패턴…`)은 따로 인식해
          - BLOCKED_VERIFY → 원인별 반례로 묶고
          - 성공패턴 → 검증 게이트 조합별 규칙으로 묶는다(중복 병합 ×N).
  · orphans [--scripts-dir DIR] [--catalog FILE] [--new-after "시각"] [--no-doc-scan] [--quiet]
        library_catalog_v1.json 기준으로
          ① 카탈로그에 없는 신규 scripts/*.py (스코프 = top-level + zr_modules, 카탈로그 정본 범위)
          ② 참조 0인 미연결 자산(미아) = 코드 참조 0 · 문서 참조 0 · 타이머 등록 0
        를 목록으로 표시. 참조는 scripts 트리 코드(.py/.sh/.html/.json/.md/.txt)와
        local_rules 문서·state 소형 문서·timer_config.yaml 만 스캔(스캔 캐시 JSON은 제외).
  · delta <old_file> <new_file> [--context 1] [--old-sha SHA]
        줄 단위 diff. 바뀐 줄 + 앞뒤 1줄 문맥만 압축 출력. 두 문서가 같으면 `NO_CHANGE`.
        --old-sha 를 주면 이전 기준 SHA 와 다를 때 STALE_BASE 로 멈춘다(rc 2).
  · selftest   격리(tempfile) 자체시험 — 라이브 상태 읽기/쓰기 0.
  · status     경로·롤백 스위치·카탈로그 상태 출력.

1초 롤백:
  DISTILL_ORPHAN_DIFF_V1=0 → 아무 파일도 읽지 않고 ROLLBACK_SAFE_STOP(rc 0).

읽기 전용 원칙:
  운영 상태 파일(~/.hermes/state/*)·스크립트 쓰기 0 · 삭제 0 · 이동 0.
  selftest 의 파일은 tempfile.TemporaryDirectory 안에만 만들고 끝나면 사라진다.
"""
from __future__ import annotations

import argparse
import contextlib
import difflib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

# ───────────────────────────── 상수 ─────────────────────────────
VERSION = "1.0.0"
ENV_FLAG = "DISTILL_ORPHAN_DIFF_V1"
SCHEMA_DISTILL = "KNOWLEDGE_DISTILL_V1"
SCHEMA_ORPHAN = "ORPHAN_SCAN_V1"
SCHEMA_DELTA = "DELTA_CONTEXT_V1"
STATUS_NO_CHANGE = "NO_CHANGE"
STATUS_ROLLBACK = "ROLLBACK_SAFE_STOP"
TOOL_NAME = "distill_orphan_diff.py"

KST = timezone(timedelta(hours=9))
KIND_ORDER = ("rule", "caution", "counterexample", "rollback")
KIND_LABEL = {"rule": "규칙", "caution": "주의", "counterexample": "반례", "rollback": "롤백"}

MAX_CORE_CHARS = 160
DEFAULT_CONTEXT = 1
DEFAULT_SCOPE_MODULE_DIRS = ("zr_modules",)   # 카탈로그 정본 스코프 = scripts/*.py + scripts/zr_modules/*.py
REF_EXTS = (".py", ".sh", ".html", ".json", ".md", ".txt")
DOC_EXTS = (".md", ".txt")
SKIP_DIR_NAMES = frozenset({"__pycache__", ".git", ".hg", ".svn"})
SKIP_DIR_PREFIXES = ("_archive", "archive", "_backup", "_staging", "_restore", "_bak",
                     "__drift", "_reports", "_archive_", ".tmp")
MAX_SCAN_FILE_BYTES = 1_000_000
DOC_STATE_FILES = ("lessons_work_core.md", "library_map_5shelves.md", "research_map_slim_toc.md")

# ───────────────────────────── 21번: 지식 증류 ─────────────────────────────
# 줄 종류 판별 키워드(순서 = 우선순위: 롤백 > 주의 > 반례 > 규칙)
KIND_PATTERNS: List[Tuple[str, re.Pattern]] = [
    ("rollback", re.compile(
        r"(?i:롤백|rollback|되돌리|원복)|(?<![A-Za-z0-9_])[A-Z][A-Z0-9_]{2,}=0\b")),
    ("caution", re.compile(
        r"주의|경고|금지|하지\s*말|말\s*것|조심|위험|차단|중단|멈춤|금기|무수정|"
        r"never|caution|warning|do\s+not|don't", re.IGNORECASE)),
    ("counterexample", re.compile(
        r"반례|예외|실패|오답|버그|함정|오탐|실수|회귀|BLOCKED|위반|어긋|틀리|오류", re.IGNORECASE)),
    ("rule", re.compile(
        r"규칙|원칙|표준|필수|정본|상한|허용|제한|철칙|의무|규정|기준|규약|기본값|강제|"
        r"우선\s*순위|반드시|해야\s*한다|하지\s*않는다|must|should|always", re.IGNORECASE)),
]

_LESSON_HEAD_RE = re.compile(r"^\s*([+-])\s*\[([^\]]+)\]\s+(.+?)\s*$")
_SP_VERIFY_RE = re.compile(r"검증\s+(\d+)\s*/\s*(\d+)\s+OK(?:\s*\(([^)]*)\))?")
_BLOCKED_RE = re.compile(r"BLOCKED_VERIFY\s*\(([^)]*)\)")
_TARGET_RE = re.compile(r"target=([^\s·]+)")
_BULLET_RE = re.compile(r"^(?:[>\s]+|[-*+•]\s+|\d+[\).]\s+|[①-⑳]\s*)+")
_TABLE_SEP_RE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_FOOTNOTE_RE = re.compile(r"\s*\[\^\d+\]")
_HEADER_BRACKET_RE = re.compile(r"^\[[^\]]+\]$")
_POINTER_ONLY_RE = re.compile(r"^[^:]{1,40}:\s*`?[^`\s]+\.(?:md|py|json|html|sh|txt|ya?ml)`?\.?$")


def _enabled() -> bool:
    """롤백 스위치: DISTILL_ORPHAN_DIFF_V1=0 이면 꺼짐(기본 켜짐)."""
    return os.environ.get(ENV_FLAG, "1").strip() != "0"


def _rollback_payload(schema: str) -> Dict[str, Any]:
    return {
        "schema": schema, "ok": True, "disabled": True, "status": STATUS_ROLLBACK,
        "env": f"{ENV_FLAG}=0", "tool_version": VERSION, "read_files": 0, "written": False,
    }


def _clip(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip() + "…"


def _compress_core(line: str, max_chars: int = MAX_CORE_CHARS) -> str:
    """규칙 줄 하나를 1줄 핵심으로 압축(불릿·강조·각주 제거, 길면 문장 경계에서 컷)."""
    s = _BULLET_RE.sub("", line.strip())
    s = s.replace("**", "").replace("__", "")
    s = _FOOTNOTE_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_chars:
        cut = s[: max_chars - 1]
        best = -1
        for sep in ("。", ". ", " — ", " · ", ", ", "; "):
            pos = cut.rfind(sep)
            if pos >= max_chars // 2:
                best = max(best, pos + (len(sep) if sep == "。 " else 0))
        if best > 0:
            cut = cut[:best]
        s = cut.rstrip(" ,;·—-") + "…"
    return s


def _parse_log_line(line: str) -> Optional[Tuple[str, str, str, str]]:
    """lessons_work_core.md 형식 로그 줄 → (kind, key, core, example) 또는 None.

    `+ [2026-12-28 09:54] 티켓 | CANDIDATE_DONE | 성공패턴: 검증 8/8 OK (…) · target=x.py`
    `- [2026-12-28 10:10] 티켓 | BLOCKED_VERIFY (원인)`
    `- [BETTER_WAY 티켓] 코어 파일(x.py) 변경 — 변경 전 core_lock·영향도(dependents) 확인`
    """
    m = _LESSON_HEAD_RE.match(line)
    if not m:
        return None
    _mark, bracket, rest = m.groups()
    if bracket.startswith("BETTER_WAY"):
        if "코어 파일" in rest and "core_lock" in rest:
            return ("caution", "better_way:core_file_change",
                    "코어 파일 변경 전 core_lock·영향도(dependents) 확인", bracket.replace("BETTER_WAY", "").strip())
        core = _compress_core(rest)
        return ("caution", "better_way:" + _clip(rest, 60), core, "")
    parts = [p.strip() for p in rest.split(" | ")]
    ticket = parts[0]
    status = parts[1] if len(parts) > 1 else ""
    detail = " | ".join(parts[2:]) if len(parts) > 2 else ""
    if "BLOCKED_VERIFY" in status or "BLOCKED_VERIFY" in detail:
        bm = _BLOCKED_RE.search(status + " " + detail)
        reason = bm.group(1).strip() if bm else "unknown"
        return ("counterexample", "blocked:" + reason, f"BLOCKED_VERIFY({reason})", ticket)
    if "CANDIDATE_DONE" in status or "HOLD" in status:
        sm = _SP_VERIFY_RE.search(detail)
        if sm:
            n_ok, n_tot = sm.group(1), sm.group(2)
            gates = _parse_gates(detail)
            sig = "+".join(gates) if gates else None
            tm = _TARGET_RE.search(detail)
            target = tm.group(1) if tm else ""
            if "HOLD" in status:
                core = f"HOLD — 검증 {n_ok}/{n_tot} OK여도 완료 보류" + (f" · target={target}" if target else "")
                return ("caution", "hold:" + (target or sig or n_tot), core, ticket)
            core = f"성공패턴: 검증 {n_ok}/{n_tot} OK ({sig if sig else '게이트 미기재(줄 잘림)'})"
            return ("rule", f"success:{sig or 'unknown'}:{n_tot}", core, target or ticket)
    if "READY_TO_CLOSE" in status:
        return ("counterexample", "ready_to_close", "READY_TO_CLOSE(unknown) — 동일 실패 2회 누적 교훈", ticket)
    return None


def _parse_gates(detail: str) -> List[str]:
    """`성공패턴: 검증 N/N OK (gitleaks×2, py_compile×2) · target=x` 에서 게이트 이름만.

    lessons 줄이 길어 잘려 닫는 괄호가 없어도 콤마 구분으로 최대한 읽는다.
    """
    m = re.search(r"검증\s+\d+\s*/\s*\d+\s+OK\s*(.*)$", detail)
    if not m:
        return []
    tail = m.group(1).strip()
    if tail.startswith("("):
        tail = tail[1:]
    if ")" in tail:
        tail = tail.split(")", 1)[0]
    tail = tail.split("·")[0]
    gates = set()
    for g in tail.split(","):
        name = g.strip().split("×")[0].strip()
        if name and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
            gates.add(name)
    return sorted(gates)


def _classify_generic(line: str) -> Optional[str]:
    for kind, pat in KIND_PATTERNS:
        if pat.search(line):
            return kind
    return None


def distill(text: str, *, max_core_chars: int = MAX_CORE_CHARS) -> Dict[str, Any]:
    """긴 문서·교훈(text) → 규칙/주의/반례/롤백 1줄 요약 압축. 원본 문자열은 건드리지 않는다."""
    if not _enabled():
        return _rollback_payload(SCHEMA_DISTILL)
    if not isinstance(text, str):
        text = str(text)
    src_sha = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()
    lines = text.splitlines()
    buckets: Dict[Tuple[str, str], Dict[str, Any]] = {}
    in_fence = False
    kept_src = 0

    for lineno, raw in enumerate(lines, 1):
        s = raw.strip()
        if s.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not s:
            continue
        if s.startswith("#") or _TABLE_SEP_RE.match(s) or s.startswith("|"):
            continue
        if _HEADER_BRACKET_RE.match(s):
            continue
        parsed = _parse_log_line(raw)
        if parsed is not None:
            kind, key, core, example = parsed
            core = _compress_core(core, max_core_chars) if len(core) > max_core_chars else core
        else:
            plain = _BULLET_RE.sub("", raw.strip()).replace("**", "").strip()
            if _POINTER_ONLY_RE.match(plain):
                continue
            kind = _classify_generic(raw)
            if kind is None:
                continue
            core = _compress_core(raw, max_core_chars)
            if len(core) < 8:
                continue
            key = "line:" + core
            example = ""
        kept_src += 1
        bk = (kind, key)
        item = buckets.get(bk)
        if item is None:
            item = {"kind": kind, "core": core, "hits": 0, "lines": [], "examples": []}
            buckets[bk] = item
        item["hits"] += 1
        if len(item["lines"]) < 5:
            item["lines"].append(lineno)
        if example and example not in item["examples"] and len(item["examples"]) < 5:
            item["examples"].append(example)

    items = sorted(
        buckets.values(),
        key=lambda it: (KIND_ORDER.index(it["kind"]), -it["hits"],
                        it["lines"][0] if it["lines"] else 0),
    )
    out_lines = []
    for it in items:
        suffix = f" ×{it['hits']}" if it["hits"] > 1 else ""
        out_lines.append(f"[{KIND_LABEL[it['kind']]}] {it['core']}{suffix}")
    out_text = "\n".join(out_lines)

    in_chars = len(text)
    in_bytes = len(text.encode("utf-8", "replace"))
    out_bytes = len(out_text.encode("utf-8"))
    ratio = round(len(out_text) / in_chars, 4) if in_chars else None
    saved_pct = round((1.0 - ratio) * 100.0, 1) if ratio is not None else None
    by_kind = {k: sum(1 for it in items if it["kind"] == k) for k in KIND_ORDER}
    by_kind_hits = {k: sum(it["hits"] for it in items if it["kind"] == k) for k in KIND_ORDER}
    return {
        "schema": SCHEMA_DISTILL, "ok": True, "tool_version": VERSION,
        "source_sha256": src_sha,
        "input": {"lines": len(lines), "chars": in_chars, "bytes": in_bytes},
        "kept_source_lines": kept_src,
        "items": items,
        "by_kind": by_kind,
        "by_kind_hits": by_kind_hits,
        "output": {"lines": len(items), "chars": len(out_text), "bytes": out_bytes},
        "compression": {"ratio": ratio, "saved_pct": saved_pct},
        "text": out_text,
    }


# ───────────────────────────── 22번: 자료 미아 방지 ─────────────────────────────
_PY_NAME_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\.py\b")
_FROM_IMPORT_RE = re.compile(r"(?m)(?:^|[;\n'\"])\s*from\s+([A-Za-z_][\w.]*)\s+import\s+([^\n;]+)")
_IMPORT_RE = re.compile(r"(?m)(?:^|[;\n'\"])\s*import\s+([A-Za-z_][\w.]*(?:\s*,\s*[A-Za-z_][\w.]*)*)")
_IMPORT_MODULE_RE = re.compile(r"(?:import_module|__import__)\(\s*[\"']([A-Za-z_][\w.]*)[\"']")
_IDENT_RE = re.compile(r"^[A-Za-z_]\w*$")


def _parse_iso_ts(value: Any) -> Optional[float]:
    """'2026-12-28T10:54:41+09:00' · '2026-12-28 10:54' · '2026-12-28 10:54:41' → epoch 초."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt.timestamp()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=KST).timestamp()
        except ValueError:
            continue
    return None


def _fmt_ts(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, KST).strftime("%Y-%m-%d %H:%M:%S")


def _is_skipped_dir(name: str) -> bool:
    return name in SKIP_DIR_NAMES or any(name.startswith(p) for p in SKIP_DIR_PREFIXES)


def _extract_ref_stems(text: str) -> Tuple[set, set]:
    """다른 스크립트 본문에서 이 파일을 가리키는 이름을 뽑는다 → (전체 이름, import 이름).

    전체 = `x.py` 파일명 언급 + import 문 / import 이름 = import 문·import_module 로 실제 불러온 모듈.
    """
    import_stems = set()
    for m in _FROM_IMPORT_RE.finditer(text):
        mod = m.group(1).split(".")[-1]
        if mod:
            import_stems.add(mod)
        for part in m.group(2).replace("(", "").split(","):
            tok = part.strip().split(" ")[0]
            if tok and tok != "*" and _IDENT_RE.match(tok):
                import_stems.add(tok)
    for m in _IMPORT_RE.finditer(text):
        for mod in m.group(1).split(","):
            tok = mod.strip().split(" ")[0]
            last = tok.split(".")[-1]
            if last and _IDENT_RE.match(last):
                import_stems.add(last)
    for m in _IMPORT_MODULE_RE.finditer(text):
        last = m.group(1).split(".")[-1]
        if last:
            import_stems.add(last)
    all_stems = set(import_stems) | set(_PY_NAME_RE.findall(text))
    return all_stems, import_stems


def _default_doc_paths(hermes: Path) -> List[Path]:
    """문서·등록 참조 스캔 대상(작은 규칙·지도 문서 + timer_config). 스캔 캐시 JSON 은 제외."""
    paths: List[Path] = []
    tc = hermes / "timer_config.yaml"
    if tc.is_file():
        paths.append(tc)
    for p in sorted(hermes.glob("*.md")):
        if p.is_file():
            paths.append(p)
    rules = hermes / "local_rules"
    if rules.is_dir():
        for pat in ("*.md", "*.txt"):
            paths += sorted(p for p in rules.glob(pat) if p.is_file())
        ref = rules / "references"
        if ref.is_dir():
            paths += sorted(p for p in ref.glob("*.md") if p.is_file())
        cards = rules / "조사지도"
        if cards.is_dir():
            paths += sorted(p for p in cards.glob("*.md") if p.is_file())
    st = hermes / "state"
    for n in DOC_STATE_FILES:
        p = st / n
        if p.is_file():
            paths.append(p)
    return paths


def _purpose_of(path: Path) -> Tuple[bool, str]:
    """파일 앞부분에서 목적(모듈 docstring 첫 줄 또는 머리 주석)을 뽑는다."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            head = f.read(12288)
    except OSError:
        return False, ""
    m = re.search(r'^\s*(?:#[^\n]*\n|\s)*?(?:"""(.*?)"""|\'\'\'(.*?)\'\'\')', head, re.DOTALL)
    desc = ""
    if m:
        body = (m.group(1) if m.group(1) is not None else m.group(2)) or ""
        for ln in body.splitlines():
            ln = ln.strip()
            if ln:
                desc = ln
                break
    if not desc:
        for ln in head.splitlines():
            s = ln.strip()
            if s.startswith("#") and not s.startswith("#!") and "coding" not in s:
                body = s.lstrip("#").strip()
                if len(body) >= 10:
                    desc = body
                    break
    desc = _clip(desc.replace("**", ""), 120)
    return (len(desc) >= 8), desc


def _count_lines(path: Path) -> int:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def find_orphans(catalog: Any, scripts_dir: Any, *, doc_paths: Optional[Iterable[Any]] = None,
                 new_after: Any = None, module_dirs: Iterable[str] = DEFAULT_SCOPE_MODULE_DIRS,
                 scan_docs: bool = True, max_text_bytes: int = MAX_SCAN_FILE_BYTES) -> Dict[str, Any]:
    """22번 — 카탈로그 누락 신규 파일 + 참조 0인 미연결 자산(미아) 목록.

    catalog: library_catalog_v1.json 의 dict(또는 그 경로).
    scripts_dir: ~/.hermes/scripts (스코프 = top-level *.py + zr_modules/*.py — 카탈로그 정본 범위).
    참조 판정:
      · 코드 참조 = scripts 트리 안 다른 텍스트 파일이 파일명(`x.py`)·import 로 언급
      · 문서 참조 = local_rules·state 소형 문서·루트 *.md 가 파일명을 언급(스캔 캐시 JSON 제외)
      · 타이머 참조 = timer_config.yaml 에 실행 대상으로 이름이 있음
    """
    if not _enabled():
        return _rollback_payload(SCHEMA_ORPHAN)
    catalog_source = None
    catalog_sha = None
    if isinstance(catalog, (str, os.PathLike)):
        cp = Path(catalog)
        raw = cp.read_bytes()
        catalog_sha = hashlib.sha256(raw).hexdigest()
        catalog_source = str(cp)
        catalog = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(catalog, dict):
        catalog = {}
    entries = catalog.get("entries") if isinstance(catalog.get("entries"), dict) else {}
    gen_raw = catalog.get("generated_at")

    sdir = Path(scripts_dir)
    prefix = sdir.name  # 보통 "scripts"
    cutoff = _parse_iso_ts(new_after) if new_after is not None else _parse_iso_ts(gen_raw)

    # 1) 스코프 파일 열거 (top-level + zr_modules, 카탈로그 정본 범위)
    scope: List[Dict[str, Any]] = []
    for p in sorted(sdir.glob("*.py")):
        if p.is_file():
            scope.append({"key": f"{prefix}/{p.name}", "path": p, "name": p.name, "stem": p.stem})
    for md in module_dirs:
        sub = sdir / md
        if sub.is_dir():
            for p in sorted(sub.glob("*.py")):
                if p.is_file():
                    scope.append({"key": f"{prefix}/{md}/{p.name}", "path": p, "name": p.name, "stem": p.stem})
    for rec in scope:
        st = rec["path"].stat()
        rec["mtime"] = st.st_mtime
        rec["size_kb"] = round(st.st_size / 1024.0, 1)
        rec["in_catalog"] = rec["key"] in entries
        rec["catalog_status"] = (entries.get(rec["key"]) or {}).get("status") if rec["in_catalog"] else None
        rec["code_refs"] = []
        rec["import_refs"] = []
        rec["doc_refs"] = []
        rec["scheduler_refs"] = []

    # 같은 이름(동명) 파일: 참조가 어느 쪽인지 모호하므로 표시
    stem_count: Dict[str, int] = {}
    for rec in scope:
        stem_count[rec["stem"]] = stem_count.get(rec["stem"], 0) + 1
    ambiguous = sorted({rec["name"] for rec in scope if stem_count.get(rec["stem"], 0) > 1})

    key_to_rec = {rec["key"]: rec for rec in scope}
    stem_to_recs: Dict[str, List[Dict[str, Any]]] = {}
    for rec in scope:
        stem_to_recs.setdefault(rec["stem"], []).append(rec)

    # 2) 코드 참조 스캔 (scripts 트리 1회 훑기)
    scanned_texts = 0
    skipped_large = 0
    for root, dirs, files in os.walk(sdir):
        dirs[:] = sorted(d for d in dirs if not _is_skipped_dir(d))
        for fn in files:
            if not fn.endswith(REF_EXTS):
                continue
            p = Path(root) / fn
            try:
                if p.stat().st_size > max_text_bytes:
                    skipped_large += 1
                    continue
                body = p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            scanned_texts += 1
            rel = p.relative_to(sdir).as_posix()
            all_stems, import_stems = _extract_ref_stems(body)
            for st in all_stems:
                for rec in stem_to_recs.get(st, ()):
                    if rec["path"] != p and rel not in rec["code_refs"]:
                        rec["code_refs"].append(rel)
            for st in import_stems:
                for rec in stem_to_recs.get(st, ()):
                    if rec["path"] != p and rel not in rec["import_refs"]:
                        rec["import_refs"].append(rel)

    # 3) 문서·타이머 참조 스캔 (파일명 언급 기준, 단일 정규식 1회 훑기)
    doc_scanned = 0
    if scan_docs:
        hermes = sdir.resolve().parent
        tc = (hermes / "timer_config.yaml").resolve()
        paths = [Path(x) for x in doc_paths] if doc_paths is not None else _default_doc_paths(hermes)
        name_union = None
        if scope:
            name_union = re.compile("|".join(re.escape(n) for n in sorted({r["name"] for r in scope})))
        for dp in paths:
            try:
                if not dp.is_file() or dp.stat().st_size > max_text_bytes:
                    continue
                body = dp.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            doc_scanned += 1
            is_sched = dp.resolve() == tc
            try:
                label = dp.resolve().relative_to(hermes).as_posix()
            except ValueError:
                label = str(dp)
            hits = set(name_union.findall(body)) if name_union is not None else set()
            for nm in hits:
                for rec in stem_to_recs.get(Path(nm).stem, ()):
                    if rec["name"] != nm:
                        continue
                    bucket = rec["scheduler_refs"] if is_sched else rec["doc_refs"]
                    if label not in bucket:
                        bucket.append(label)

        # 261229 HERMES355: crontab(-l)에 등록된 스크립트도 스케줄 참조로 인정한다.
        #   (예: homev2_brief_snapshot.py — 2분 크론 실가동인데 timer_config.yaml에 없어 미아(orphan)로 오탐)
        #   DISTILL_ORPHAN_CRONTAB_V1=0 → 예전 동작(1초 롤백)
        if os.environ.get("DISTILL_ORPHAN_CRONTAB_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
            try:
                import subprocess
                _cron_body = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout
            except Exception:
                _cron_body = ""
            if _cron_body.strip():
                doc_scanned += 1
                _hits = set(name_union.findall(_cron_body)) if name_union is not None else set()
                for nm in _hits:
                    for rec in stem_to_recs.get(Path(nm).stem, ()):
                        if rec["name"] != nm:
                            continue
                        if "crontab" not in rec["scheduler_refs"]:
                            rec["scheduler_refs"].append("crontab")

    # 4) 카탈로그에 있으나 실물이 없는 항목
    stale_catalog = sorted(k for k in entries if k.startswith(prefix + "/") and k not in key_to_rec)

    # 5) 분류
    def classify(rec: Dict[str, Any]) -> str:
        if rec["import_refs"]:
            return "CONNECTED"        # 다른 스크립트가 import/실행으로 불러 씀
        if rec["code_refs"]:
            return "MENTIONED"        # 코드에서 이름만 언급(호출·import 0)
        if rec["scheduler_refs"]:
            return "SCHEDULED"        # timer_config.yaml 등록
        if rec["doc_refs"]:
            return "DOC_ONLY"         # 문서에서만 언급
        return "ORPHAN"               # 코드·문서·타이머 참조 전부 0 (미아)

    def to_record(rec: Dict[str, Any], with_purpose: bool = False) -> Dict[str, Any]:
        conn = classify(rec)
        out = {
            "path": rec["key"], "name": rec["name"],
            "mtime": _fmt_ts(rec["mtime"]), "size_kb": rec["size_kb"],
            "in_catalog": rec["in_catalog"], "catalog_status": rec["catalog_status"],
            "is_new": bool(cutoff is not None and rec["mtime"] > cutoff),
            "connection": conn,
            "code_refs": sorted(rec["code_refs"]),
            "import_refs": sorted(rec["import_refs"]),
            "doc_refs": sorted(rec["doc_refs"]),
            "scheduler_refs": sorted(rec["scheduler_refs"]),
            "ambiguous_name": rec["name"] in ambiguous,
        }
        if with_purpose:
            has_p, desc = _purpose_of(rec["path"])
            out["has_purpose"] = has_p
            out["purpose"] = desc
            out["lines"] = _count_lines(rec["path"])
        return out

    unregistered = [r for r in scope if not r["in_catalog"]]
    unregistered_new = [r for r in unregistered if cutoff is not None and r["mtime"] > cutoff]
    unregistered_old = [r for r in unregistered if not (cutoff is not None and r["mtime"] > cutoff)]
    new_recs = [to_record(r, with_purpose=True) for r in
                sorted(unregistered_new, key=lambda r: (-r["mtime"], r["key"]))]
    old_recs = [to_record(r, with_purpose=True) for r in
                sorted(unregistered_old, key=lambda r: (-r["mtime"], r["key"]))]

    def _conn_counts(recs: List[Dict[str, Any]]) -> Dict[str, int]:
        c = {"CONNECTED": 0, "MENTIONED": 0, "SCHEDULED": 0, "DOC_ONLY": 0, "ORPHAN": 0}
        for r in recs:
            c[r["connection"]] = c.get(r["connection"], 0) + 1
        return c

    conn_new = _conn_counts(new_recs)
    orphan_scope = [to_record(r, with_purpose=True) for r in
                    sorted((r for r in scope if classify(r) == "ORPHAN"), key=lambda r: r["key"])]
    orphan_new = [r for r in new_recs if r["connection"] == "ORPHAN"]
    new_no_purpose = [r["path"] for r in new_recs if not r.get("has_purpose")]

    summary = {
        "unregistered": len(unregistered),
        "unregistered_new": len(new_recs),
        "unregistered_old": len(old_recs),
        "new_connected": conn_new["CONNECTED"],
        "new_mentioned": conn_new["MENTIONED"],
        "new_scheduled": conn_new["SCHEDULED"],
        "new_doc_only": conn_new["DOC_ONLY"],
        "new_orphan": len(orphan_new),
        "new_without_purpose": len(new_no_purpose),
        "orphan_scope": len(orphan_scope),
        "catalog_orphan_flag": sum(1 for r in scope if r["catalog_status"] == "orphan"),
        "stale_catalog_entries": len(stale_catalog),
        "ambiguous_names": len(ambiguous),
        "scanned_texts": scanned_texts,
        "skipped_large_files": skipped_large,
        "docs_scanned": doc_scanned,
    }
    return {
        "schema": SCHEMA_ORPHAN, "ok": True, "tool_version": VERSION,
        "generated_at": datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "catalog": {"source": catalog_source, "generated_at": gen_raw,
                    "entries": len(entries), "sha256": catalog_sha},
        "cutoff": _fmt_ts(cutoff) if cutoff is not None else None,
        "scope": {"dirs": [f"{prefix}/*.py"] + [f"{prefix}/{d}/*.py" for d in module_dirs],
                  "files": len(scope), "in_catalog": sum(1 for r in scope if r["in_catalog"]),
                  "missing_from_catalog": len(unregistered), "ambiguous_names": ambiguous},
        "summary": summary,
        "unregistered_new": new_recs,
        "unregistered_old": old_recs,
        "new_orphans": orphan_new,
        "orphans": orphan_scope,
        "stale_catalog_entries": stale_catalog,
    }


# ───────────────────────────── 36번: 변경분 문맥 전달 ─────────────────────────────
def delta_context(old_text: str, new_text: str, *, context: int = DEFAULT_CONTEXT) -> Dict[str, Any]:
    """old_text → new_text 에서 달라진 줄 + 앞뒤 context줄만 압축 반환. 같으면 NO_CHANGE."""
    if not _enabled():
        return _rollback_payload(SCHEMA_DELTA)
    if old_text is None:
        old_text = ""
    if new_text is None:
        new_text = ""
    if not isinstance(old_text, str):
        old_text = str(old_text)
    if not isinstance(new_text, str):
        new_text = str(new_text)
    context = max(0, int(context))
    old_sha = hashlib.sha256(old_text.encode("utf-8", "replace")).hexdigest()
    new_sha = hashlib.sha256(new_text.encode("utf-8", "replace")).hexdigest()
    old_lines = old_text.splitlines()
    new_lines = new_text.splitlines()
    base: Dict[str, Any] = {
        "schema": SCHEMA_DELTA, "ok": True, "tool_version": VERSION,
        "old_sha256": old_sha, "new_sha256": new_sha,
        "old_lines": len(old_lines), "new_lines": len(new_lines), "context": context,
        "input": {"chars": len(old_text) + len(new_text)},
    }
    if old_sha == new_sha:
        base.update({
            "status": STATUS_NO_CHANGE, "changed": False,
            "changed_lines": {"added": 0, "removed": 0}, "hunks": [],
            "output": {"lines": 1, "chars": len(STATUS_NO_CHANGE)},
            "compression": {"ratio": 0.0, "saved_pct": 100.0},
            "text": STATUS_NO_CHANGE,
        })
        return base

    sm = difflib.SequenceMatcher(a=old_lines, b=new_lines, autojunk=False)
    hunks: List[Dict[str, Any]] = []
    total_added = total_removed = 0
    for idx, (tag, i1, i2, j1, j2) in enumerate(sm.get_opcodes(), 1):
        if tag == "equal":
            continue
        before = old_lines[max(0, i1 - context):i1] if context else []
        after = old_lines[i2:min(len(old_lines), i2 + context)] if context else []
        removed = old_lines[i1:i2]
        added = new_lines[j1:j2]
        total_added += len(added)
        total_removed += len(removed)
        hunks.append({
            "hunk": len(hunks) + 1, "op": tag,
            "old_start": i1 + 1, "old_end": i2,
            "new_start": j1 + 1, "new_end": j2,
            "context_before": before, "removed": removed, "added": added, "context_after": after,
        })

    out_lines: List[str] = []
    for h in hunks:
        old_part = (f"old {h['old_start']}-{h['old_end']}" if h["removed"]
                    else f"old {h['old_end']}(뒤 삽입)")
        new_part = (f"new {h['new_start']}-{h['new_end']}" if h["added"]
                    else f"new {h['new_start']}(삭제)")
        out_lines.append(
            f"@@ hunk {h['hunk']} · {old_part} → {new_part} "
            f"(-{len(h['removed'])} +{len(h['added'])}) @@"
        )
        for ln in h["context_before"]:
            out_lines.append("  " + ln)
        for ln in h["removed"]:
            out_lines.append("- " + ln)
        for ln in h["added"]:
            out_lines.append("+ " + ln)
        for ln in h["context_after"]:
            out_lines.append("  " + ln)
    out_text = "\n".join(out_lines)

    in_chars = len(old_text) + len(new_text)
    ratio = round(len(out_text) / in_chars, 4) if in_chars else 0.0
    base.update({
        "status": "CHANGED", "changed": True,
        "changed_lines": {"added": total_added, "removed": total_removed},
        "hunks": hunks,
        "hunk_count": len(hunks),
        "output": {"lines": len(out_lines), "chars": len(out_text)},
        "compression": {"ratio": ratio, "saved_pct": round((1.0 - ratio) * 100.0, 1)},
        "text": out_text,
    })
    return base


# ───────────────────────────── CLI ─────────────────────────────
def _read_text_file(path: str) -> str:
    return Path(path).expanduser().read_text(encoding="utf-8", errors="replace")


def _sha256_file(path: Path) -> Optional[str]:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _cmd_distill(args) -> int:
    p = Path(args.file).expanduser()
    if not p.is_file():
        print(json.dumps({"ok": False, "error": "file_not_found", "file": str(p)}, ensure_ascii=False))
        return 1
    res = distill(_read_text_file(str(p)), max_core_chars=args.max_core)
    res["file"] = str(p)
    res["file_sha256"] = _sha256_file(p)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


def _cmd_orphans(args) -> int:
    if args.catalog is None:
        cat_path = Path.home() / ".hermes" / "state" / "library_catalog_v1.json"
    else:
        cat_path = Path(args.catalog).expanduser()
    scripts_dir = Path(args.scripts_dir).expanduser() if args.scripts_dir else Path.home() / ".hermes" / "scripts"
    if not scripts_dir.is_dir():
        print(json.dumps({"ok": False, "error": "scripts_dir_not_found", "dir": str(scripts_dir)}, ensure_ascii=False))
        return 1
    if not cat_path.is_file():
        print(json.dumps({"ok": False, "error": "catalog_not_found", "file": str(cat_path)}, ensure_ascii=False))
        return 1
    res = find_orphans(str(cat_path), scripts_dir, new_after=args.new_after,
                       scan_docs=not args.no_doc_scan)
    res["catalog"]["source"] = str(cat_path)
    if args.quiet:
        names = [r["name"] for r in res["new_orphans"]]
        print(json.dumps({
            "ok": True, "tool_version": VERSION, "generated_at": res["generated_at"],
            "cutoff": res["cutoff"], "summary": res["summary"],
            "new_orphans": names,
        }, ensure_ascii=False))
    else:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


def _cmd_delta(args) -> int:
    old_p = Path(args.old).expanduser()
    new_p = Path(args.new).expanduser()
    for p in (old_p, new_p):
        if not p.is_file():
            print(json.dumps({"ok": False, "error": "file_not_found", "file": str(p)}, ensure_ascii=False))
            return 1
    old_sha_file = _sha256_file(old_p)
    new_sha_file = _sha256_file(new_p)
    base_check = {"old_file": str(old_p), "new_file": str(new_p),
                  "old_file_sha256": old_sha_file, "new_file_sha256": new_sha_file}
    if args.old_sha and old_sha_file and not old_sha_file.startswith(args.old_sha.lower()):
        print(json.dumps({"ok": False, "error": "STALE_BASE", "expected_old_sha": args.old_sha,
                          **base_check}, ensure_ascii=False))
        return 2
    old_text = _read_text_file(str(old_p))
    new_text = _read_text_file(str(new_p))
    res = delta_context(old_text, new_text, context=args.context)
    res.update(base_check)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0


def _cmd_status(args) -> int:
    hermes = Path.home() / ".hermes"
    cat_path = Path(args.catalog).expanduser() if args.catalog else hermes / "state" / "library_catalog_v1.json"
    scripts_dir = Path(args.scripts_dir).expanduser() if args.scripts_dir else hermes / "scripts"
    cat_info: Dict[str, Any] = {"path": str(cat_path), "exists": cat_path.is_file()}
    if cat_path.is_file():
        try:
            c = json.loads(cat_path.read_text(encoding="utf-8", errors="replace"))
            cat_info.update({"generated_at": c.get("generated_at"),
                             "entries": len(c.get("entries", {})) if isinstance(c.get("entries"), dict) else None})
        except (OSError, ValueError) as exc:
            cat_info["error"] = str(exc)
    print(json.dumps({
        "ok": True, "tool": TOOL_NAME, "tool_version": VERSION,
        "env_flag": ENV_FLAG, "enabled": _enabled(), "rollback": f"{ENV_FLAG}=0",
        "read_only": True, "delete": 0,
        "scripts_dir": {"path": str(scripts_dir), "exists": scripts_dir.is_dir()},
        "catalog": cat_info,
        "functions": ["distill(text)", "find_orphans(catalog, scripts_dir)", "delta_context(old_text, new_text)"],
        "commands": ["distill <file>", "orphans", "delta <old> <new>", "selftest", "status"],
    }, ensure_ascii=False, indent=1))
    return 0


def _write_text(p: Path, s: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(s, encoding="utf-8")


def run_selftest() -> int:
    """격리 자체시험 — tempfile 안에서만 파일 생성. 라이브 상태 읽기/쓰기 0."""
    checks = 0
    with tempfile.TemporaryDirectory(prefix="dod_selftest_") as td:
        root = Path(td)

        # ── 1) distill: 4종 추출 + 핵심 보존 + 병합 + 원본 무변 ──
        sample = "\n".join([
            "# 테스트 규칙 문서",
            "",
            "그냥 평범한 설명 문장이다.",
            "1) 원칙: 원본은 지우지 않는다 (delete=0).",
            "- 주의: 열쇠·토큰 값은 어디에도 적지 않는다.",
            "- 반례: 오전 9시 이전 호출은 실패한다.",
            "- 롤백: `TEST_FLAG_V1=0` 이면 아무것도 읽지 않는다.",
            "- 원칙: 원본은 지우지 않는다 (delete=0).",
            "",
            "+ [2026-12-28 10:00] T-1 | CANDIDATE_DONE | 성공패턴: 검증 4/4 OK (gitleaks×2, py_compile×2) · target=a.py",
            "+ [2026-12-28 10:05] T-2 | CANDIDATE_DONE | 성공패턴: 검증 4/4 OK (py_compile×3, gitleaks×3) · target=b.py",
            "+ [2026-12-28 10:06] T-6 | CANDIDATE_DONE | 성공패턴: 검증 6/6 OK (py_compile×3, gitleaks×3) · target=c.py",
            "+ [2026-12-28 10:07] T-7 | CANDIDATE_DONE | 성공패턴: 검증 3/3 OK (gitleaks×1, done_check_gate×1, py_compile×1,",
            "- [2026-12-28 10:10] T-3 | BLOCKED_VERIFY (missing_verify_target)",
            "- [2026-12-28 10:12] T-4 | BLOCKED_VERIFY (missing_verify_target)",
            "- [2026-12-28 10:15] T-5 | BLOCKED_VERIFY (checks_failed:done_check_gate)",
        ])
        before_sample = str(sample)
        res = distill(sample)
        assert sample == before_sample, "원본 문자열이 변했다"
        assert res["source_sha256"] == hashlib.sha256(sample.encode("utf-8")).hexdigest()
        assert res["input"]["lines"] == len(sample.splitlines())
        kinds = {it["kind"] for it in res["items"]}
        assert {"rule", "caution", "counterexample", "rollback"} <= kinds, kinds
        blobs = " ".join(it["core"] for it in res["items"])
        assert "원본은 지우지 않는다" in blobs, blobs
        assert "열쇠·토큰 값은 어디에도 적지 않는다" in blobs, blobs
        assert "TEST_FLAG_V1=0" in blobs and "[롤백]" in res["text"], res["text"]
        assert "오전 9시 이전 호출은 실패한다" in blobs, blobs
        assert "평범한 설명 문장이다" not in blobs, blobs
        rule_item = next(it for it in res["items"] if "원본은 지우지 않는다" in it["core"])
        assert rule_item["hits"] == 2 and rule_item["kind"] == "rule", rule_item
        sp = [it for it in res["items"] if "성공패턴" in it["core"]]
        assert len(sp) == 3, sp
        merged = next(it for it in sp if it["hits"] == 2)
        assert merged["core"] == "성공패턴: 검증 4/4 OK (gitleaks+py_compile)", merged
        six = next(it for it in sp if "검증 6/6" in it["core"])
        assert six["hits"] == 1, six
        # 줄이 잘려 닫는 괄호가 없어도 게이트를 읽는다
        trunc = next(it for it in sp if "검증 3/3" in it["core"])
        assert "done_check_gate+gitleaks+py_compile" in trunc["core"], trunc
        blocked = [it for it in res["items"] if "BLOCKED_VERIFY" in it["core"]]
        b_map = {it["core"]: it for it in blocked}
        assert b_map["BLOCKED_VERIFY(missing_verify_target)"]["hits"] == 2, blocked
        assert b_map["BLOCKED_VERIFY(checks_failed:done_check_gate)"]["hits"] == 1, blocked
        assert res["compression"]["ratio"] is not None and res["compression"]["ratio"] < 1.0, res["compression"]
        assert res["output"]["chars"] == len(res["text"])
        checks += 1

        # distill: 빈 문서·긴 줄 컷
        empty = distill("")
        assert empty["items"] == [] and empty["compression"]["ratio"] is None
        long_line = "- 원칙: " + ("아주 긴 규칙 문장 " * 40)
        cut = distill(long_line, max_core_chars=80)
        assert len(cut["items"]) == 1 and len(cut["items"][0]["core"]) <= 81 and cut["items"][0]["core"].endswith("…")
        checks += 1

        # ── 2) find_orphans: 정확 탐지 ──
        hr = root / "hermes"
        sd = hr / "scripts"
        zr = sd / "zr_modules"
        st = hr / "state"
        lr = hr / "local_rules"
        zr.mkdir(parents=True)
        st.mkdir(parents=True)
        lr.mkdir(parents=True)
        _write_text(hr / "timer_config.yaml", json.dumps({"items": [
            {"timer": "e-new-scheduled.timer", "exec": "python3 /x/scripts/e_new_scheduled.py"}]}))
        _write_text(lr / "r.md", "- 규칙: d_new_doc.py 와 b_caller.py 는 문서에서만 언급\n")
        _write_text(st / "lessons_work_core.md", "- [2026-12-28 10:00] T | CANDIDATE_DONE\n")
        fixtures = {
            "a_used.py": '"""쓰이는 도구."""\nx = 1\n',
            "b_caller.py": '"""a_used 와 zr g_new_import 를 부르는 호출자."""\nimport a_used\nfrom zr_modules import g_new_import\nPROTECTED = ["j_new_mentioned.py"]\nprint(a_used.x, g_new_import)\n',
            "c_new_orphan.py": '"""새 미아 도구 — 아무도 부르지 않는다."""\nprint(1)\n',
            "d_new_doc.py": '"""문서만 있는 새 도구."""\nprint(2)\n',
            "e_new_scheduled.py": '"""타이머 등록된 새 도구."""\nprint(3)\n',
            "f_old_orphan.py": '"""옛 미아."""\nprint(4)\n',
            "h_new_nopurpose.py": "print(6)\n",
        }
        for n, c in fixtures.items():
            _write_text(sd / n, c)
        _write_text(zr / "g_new_import.py", '"""zr 신규 import 로 불림."""\nprint(7)\n')
        _write_text(sd / "run_i.sh", "python3 -c 'import sys;sys.path.insert(0,\".\");import i_new_sh_called as m;print(m)'\n")
        _write_text(sd / "i_new_sh_called.py", '"""sh 인라인 import 로 불림."""\nprint(8)\n')
        _write_text(sd / "j_new_mentioned.py", '"""다른 파일 문자열 목록에 이름만 오른 파일."""\nprint(9)\n')
        old_ts = datetime(2026, 12, 28, 10, 0, tzinfo=KST).timestamp()
        new_ts = datetime(2026, 12, 28, 11, 30, tzinfo=KST).timestamp()
        for n in ("a_used.py", "b_caller.py", "f_old_orphan.py"):
            os.utime(sd / n, (old_ts, old_ts))
        for n in ("c_new_orphan.py", "d_new_doc.py", "e_new_scheduled.py", "h_new_nopurpose.py",
                  "i_new_sh_called.py", "j_new_mentioned.py"):
            os.utime(sd / n, (new_ts, new_ts))
        os.utime(zr / "g_new_import.py", (new_ts, new_ts))
        catalog = {
            "schema": "CENTRAL_LIBRARY_CATALOG_V1",
            "generated_at": "2026-12-28T10:54:41+09:00",
            "entries": {
                "scripts/a_used.py": {"status": "live"},
                "scripts/b_caller.py": {"status": "live"},
                "scripts/f_old_orphan.py": {"status": "orphan"},
                "scripts/gone_stale.py": {"status": "live"},
            },
        }
        snap_before = {p.relative_to(hr).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                       for p in hr.rglob("*") if p.is_file()}
        cat_before = json.dumps(catalog, sort_keys=True)
        o = find_orphans(catalog, sd)
        snap_after = {p.relative_to(hr).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in hr.rglob("*") if p.is_file()}
        assert snap_before == snap_after, "읽기 전용 위반: 입력 파일이 변했다"
        assert json.dumps(catalog, sort_keys=True) == cat_before, "catalog dict 가 변했다"
        sm = o["summary"]
        assert o["scope"]["files"] == 10, o["scope"]
        assert o["scope"]["in_catalog"] == 3, o["scope"]
        assert sm["unregistered_new"] == 7, sm        # c,d,e,h,g_new_import,i_new_sh_called,j_new_mentioned
        assert sm["unregistered_old"] == 0, sm
        assert sm["new_orphan"] == 2, sm              # c_new_orphan, h_new_nopurpose
        assert sm["new_doc_only"] == 1, sm            # d_new_doc
        assert sm["new_scheduled"] == 1, sm           # e_new_scheduled
        assert sm["new_connected"] == 2, sm           # g_new_import + i_new_sh_called (import)
        assert sm["new_mentioned"] == 1, sm           # j_new_mentioned (이름만 언급)
        assert sm["orphan_scope"] == 3, sm            # + f_old_orphan (in catalog, orphan)
        assert sm["stale_catalog_entries"] == 1, sm
        conn = {r["name"]: r["connection"] for r in o["unregistered_new"]}
        assert conn == {
            "c_new_orphan.py": "ORPHAN", "d_new_doc.py": "DOC_ONLY",
            "e_new_scheduled.py": "SCHEDULED", "h_new_nopurpose.py": "ORPHAN",
            "g_new_import.py": "CONNECTED", "i_new_sh_called.py": "CONNECTED",
            "j_new_mentioned.py": "MENTIONED",
        }, conn
        rec_j = next(r for r in o["unregistered_new"] if r["name"] == "j_new_mentioned.py")
        assert rec_j["code_refs"] == ["b_caller.py"] and rec_j["import_refs"] == [], rec_j
        assert sorted(r["name"] for r in o["new_orphans"]) == ["c_new_orphan.py", "h_new_nopurpose.py"]
        assert sorted(r["name"] for r in o["orphans"]) == ["c_new_orphan.py", "f_old_orphan.py", "h_new_nopurpose.py"]
        assert o["stale_catalog_entries"] == ["scripts/gone_stale.py"]
        rec_c = next(r for r in o["unregistered_new"] if r["name"] == "c_new_orphan.py")
        rec_h = next(r for r in o["unregistered_new"] if r["name"] == "h_new_nopurpose.py")
        assert rec_c["has_purpose"] is True and "새 미아 도구" in rec_c["purpose"] and rec_c["lines"] == 2, rec_c
        assert rec_h["has_purpose"] is False, rec_h
        assert sm["new_without_purpose"] == 1, sm
        assert "a_used.py" not in [r["name"] for r in o["orphans"]]
        # docs 스캔 끄기(타이머 포함): d_new_doc·e_new_scheduled 도 ORPHAN 이 된다
        o2 = find_orphans(catalog, sd, scan_docs=False)
        assert o2["summary"]["new_orphan"] == 4, o2["summary"]
        assert o2["summary"]["docs_scanned"] == 0
        checks += 1

        # ── 3) delta_context: NO_CHANGE / 변경 추출 / 문맥 1줄 ──
        old_text = "\n".join(f"line {i}" for i in range(1, 21)) + "\n"
        same = delta_context(old_text, old_text)
        assert same["status"] == STATUS_NO_CHANGE and same["text"] == "NO_CHANGE"
        assert same["old_sha256"] == same["new_sha256"] and same["hunks"] == []
        assert delta_context("", "")["status"] == STATUS_NO_CHANGE
        checks += 1
        new_text = old_text.replace("line 10\n", "line 10 changed\n")
        d = delta_context(old_text, new_text)
        assert d["status"] == "CHANGED" and d["changed_lines"] == {"added": 1, "removed": 1}, d["changed_lines"]
        h = d["hunks"][0]
        assert h["removed"] == ["line 10"] and h["added"] == ["line 10 changed"], h
        assert h["context_before"] == ["line 9"] and h["context_after"] == ["line 11"], h
        assert h["old_start"] == 10 and h["new_start"] == 10, h
        assert "line 1\n" not in d["text"] and "line 20" not in d["text"] and "line 2\n" not in d["text"]
        assert "line 9" in d["text"] and "line 10 changed" in d["text"] and "line 11" in d["text"]
        assert d["output"]["chars"] < d["input"]["chars"], d["compression"]
        checks += 1
        new2 = old_text.replace("line 3\n", "line 3 X\n").replace("line 18\n", "line 18 Y\n")
        d2 = delta_context(old_text, new2)
        assert d2["hunk_count"] == 2 and d2["changed_lines"] == {"added": 2, "removed": 2}, d2["changed_lines"]
        d3 = delta_context(old_text, old_text + "line 21\n")
        assert d3["changed_lines"] == {"added": 1, "removed": 0}
        assert d3["hunks"][0]["context_after"] == [] and d3["hunks"][0]["context_before"] == ["line 20"]
        d4 = delta_context(old_text, old_text.replace("line 5\n", ""))
        assert d4["changed_lines"] == {"added": 0, "removed": 1} and d4["hunks"][0]["removed"] == ["line 5"]
        d5 = delta_context(old_text, new_text, context=0)
        assert d5["hunks"][0]["context_before"] == [] and d5["hunks"][0]["context_after"] == []
        checks += 1

        # ── 4) CLI + 롤백 ──
        rule_file = root / "rule.md"
        _write_text(rule_file, "- 원칙: 원본 보존 delete=0\n- 롤백: `X_V1=0`\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["distill", str(rule_file)])
        out = json.loads(buf.getvalue())
        assert rc == 0 and out["ok"] is True and len(out["items"]) == 2, out
        checks += 1
        old_f = root / "old.txt"
        new_f = root / "new.txt"
        _write_text(old_f, old_text)
        _write_text(new_f, new_text)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["delta", str(old_f), str(new_f)])
        out = json.loads(buf.getvalue())
        assert rc == 0 and out["status"] == "CHANGED" and len(out["hunks"]) == 1, out
        old_sha = out["old_file_sha256"]
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["delta", str(old_f), str(new_f), "--old-sha", "0" * 64])
        out = json.loads(buf.getvalue())
        assert rc == 2 and out["error"] == "STALE_BASE", out
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["delta", str(old_f), str(new_f), "--old-sha", old_sha[:12]])
        assert rc == 0, rc
        checks += 1
        prev_env = os.environ.get(ENV_FLAG)
        os.environ[ENV_FLAG] = "0"
        try:
            rb1 = distill(sample)
            rb2 = delta_context(old_text, new_text)
            rb3 = find_orphans(catalog, sd)
            assert rb1["status"] == rb2["status"] == rb3["status"] == STATUS_ROLLBACK
            assert rb1["read_files"] == rb2["read_files"] == rb3["read_files"] == 0
            # 롤백이면 존재하지 않는 경로여도 읽지 않고 rc 0
            for argv in (["distill", str(root / "no_such_file.md")],
                         ["orphans", "--scripts-dir", str(root / "no_dir"), "--catalog", str(root / "no.json")],
                         ["delta", str(root / "no_old"), str(root / "no_new")],
                         ["status"]):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = main(argv)
                out = json.loads(buf.getvalue())
                assert rc == 0 and out.get("disabled") is True and out.get("env") == f"{ENV_FLAG}=0", (argv, out)
            checks += 1
        finally:
            if prev_env is None:
                os.environ.pop(ENV_FLAG, None)
            else:
                os.environ[ENV_FLAG] = prev_env
        # 롤백 해제 후 정상 복귀 확인
        assert distill("- 원칙: 다시 켜짐")["items"], "롤백 해제 후 동작 안 함"
        checks += 1

    print(json.dumps({"selftest": "PASS", "count": checks, "tool_version": VERSION,
                      "env_flag": ENV_FLAG}, ensure_ascii=False))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog=TOOL_NAME, description="지식 증류기 + 자료 미아 방지기 + 변경분 문맥 전달 (0원·읽기 전용)")
    ap.add_argument("--version", action="version", version=f"{TOOL_NAME} {VERSION}")
    sub = ap.add_subparsers(dest="cmd")

    p_distill = sub.add_parser("distill", help="규칙/주의/반례/롤백 1줄 요약 압축")
    p_distill.add_argument("file")
    p_distill.add_argument("--max-core", type=int, default=MAX_CORE_CHARS)

    p_orph = sub.add_parser("orphans", help="카탈로그 누락 신규 파일 + 참조 0 미아 목록")
    p_orph.add_argument("--scripts-dir", default=None)
    p_orph.add_argument("--catalog", default=None)
    p_orph.add_argument("--new-after", default=None, help='기준 시각 ("YYYY-MM-DD HH:MM" 또는 ISO). 생략 시 카탈로그 generated_at')
    p_orph.add_argument("--no-doc-scan", action="store_true", help="문서·타이머 참조 스캔 끄기(코드 참조만)")
    p_orph.add_argument("--quiet", action="store_true", help="요약 + 미아 이름만 한 줄 JSON")

    p_delta = sub.add_parser("delta", help="바뀐 줄 + 앞뒤 문맥 1줄만 압축")
    p_delta.add_argument("old")
    p_delta.add_argument("new")
    p_delta.add_argument("--context", type=int, default=DEFAULT_CONTEXT)
    p_delta.add_argument("--old-sha", default=None, help="이전 기준 SHA(앞자리만도 허용). 다르면 STALE_BASE rc 2")

    p_status = sub.add_parser("status", help="경로·롤백 스위치·카탈로그 상태")
    p_status.add_argument("--scripts-dir", default=None)
    p_status.add_argument("--catalog", default=None)

    sub.add_parser("selftest", help="격리 자체시험")
    args = ap.parse_args(argv)
    if args.cmd is None:
        ap.print_help()
        return 0

    if not _enabled():
        print(json.dumps({
            "ok": True, "disabled": True, "status": STATUS_ROLLBACK,
            "env": f"{ENV_FLAG}=0", "tool_version": VERSION, "written": False, "rc": 0,
        }, ensure_ascii=False))
        return 0

    if args.cmd == "selftest":
        return run_selftest()
    if args.cmd == "distill":
        return _cmd_distill(args)
    if args.cmd == "orphans":
        return _cmd_orphans(args)
    if args.cmd == "delta":
        return _cmd_delta(args)
    if args.cmd == "status":
        return _cmd_status(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
