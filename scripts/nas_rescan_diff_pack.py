#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
nas_rescan_diff_pack.py — NAS 구조 변경 재스캔(depth<=3, 읽기 전용) + 깨진 경로(참조) 대조.

출처: CODEPACK_NAS_RESCAN_PROPAGATE_20261228 (261228 11:25 지우님 "나스 구조 바꿨거든? 다시 파악해서 문서전파해").
N100 슬롯4(261228-SELF-EVOLVING-NAS-PROPAGATE-SLOT4) 규격화 — 원본 코드팩의 안전 보장은 그대로 두고
"기존 코어에 얇게 연결"(n100_diag_snapshot.py 5분 스냅샷 → Drive N100_에서_온_자료)하기 위한 최소 기능만 더했다:
  · classify_broken : 깨진 참조를 실경로(concrete) / 자리표시(*·YYYY 등) / 시험·백업 전용으로 나눈다.
  · --refresh-ttl N : 출력 JSON 이 N초 안에 갱신돼 있으면 스캔을 건너뛰고 캐시 요약만 낸다(스냅샷 5분 코어 부담 0).
  · --baseline auto : 직전 latest 스냅샷의 디렉터리 목록을 기준선으로 써서 구조 변경(added/removed)을 자동 대조.
  · --defaults      : N100 기본값(root 2개 + ~/.hermes/scripts·~/.config/systemd/user 참조 스캔).

Safety guarantees (원본 코드팩과 동일):
  - Read-only NAS traversal (os.scandir, follow_symlinks=False), depth <= 3 by default.
  - Strictly excludes and refuses /mnt/nas_10tb/인우/ (NFC & NFD normalized).
  - Zero deletes, zero moves, zero writes onto NAS roots (/mnt/nas_10tb, /mnt/nas_4tb).
  - Atomic staging-only JSON output (write tmp + os.replace).
  - Redacts raw private/tailscale IPv4 addresses and secret-like tokens in outputs.
  - Rollback switch: set NAS_RESCAN_V1=0 to skip immediately with rc=0.

4 Mandatory Patch Fields:
  target_path:      ~/.hermes/scripts/nas_rescan_diff_pack.py (신규)
  base_sha256:      [미확인 — 신규 파일]
  rollback_env:     NAS_RESCAN_V1=0
  verification_cmd: python3 -m py_compile nas_rescan_diff_pack.py && python3 nas_rescan_diff_pack.py --selftest
"""


from __future__ import annotations


import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple


VERSION = "1.0.0"
ROLLBACK_ENV = "NAS_RESCAN_V1"
PATCH_META: Dict[str, str] = {
    "module": "nas_rescan_diff_pack.py",
    "target_path": "~/.hermes/scripts/nas_rescan_diff_pack.py (신규)",
    "base_sha256": "[미확인 — 신규 파일]",
    "rollback_env": f"{ROLLBACK_ENV}=0",
    "verification_cmd": "python3 -m py_compile nas_rescan_diff_pack.py && python3 nas_rescan_diff_pack.py --selftest",
}
DEFAULT_MAX_DEPTH = 3
DEFAULT_ROOTS = ("/mnt/nas_10tb", "/mnt/nas_4tb")
FORBIDDEN_PREFIXES_RAW = (
    "/mnt/nas_10tb/인우",
    "/mnt/nas_10tb/inwoo",
)
NAS_WRITE_DENY_PREFIXES = (
    "/mnt/nas_10tb",
    "/mnt/nas_4tb",
)


SCAN_REF_EXTENSIONS = {
    ".py", ".sh", ".bash", ".service", ".timer", ".cron",
    ".conf", ".cfg", ".ini", ".json", ".yaml", ".yml", ".md", ".txt",
}
SKIP_REF_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv",
    "_archive", "_quarantine", ".cache",
}


# 261228-STRUCT10-UI-NAS-SLOT2: 따옴표 안 경로는 공백을 포함한 실경로다(예: ".../텔레그램 채널 자료").
# 종전에는 공백에서 끊어 ".../텔레그램" 같은 깨진 조각을 만들어 깨진 경로로 오분류했다.
QUOTED_PATH_REF_RE = re.compile(r"(['\"])(/mnt/nas_(?:10tb|4tb)(?:/[^'\"\n\r]*)?)\1")
# 따옴표 밖 경로 — 공백·따옴표·백슬래시(문자열 이스케이프 \n 등)에서 끊는다.
PATH_REF_RE = re.compile(r"(/mnt/nas_(?:10tb|4tb)(?:/[^\s'\"`<>|;,\\)\]]*)?)")
PRIVATE_IP_RE = re.compile(
    r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
    r"|192\.168\.\d{1,3}\.\d{1,3}"
    r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
    r"|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3})\b"
)
SECRET_RE = re.compile(
    r"(?i)((?:api[_-]?key|token|secret|password|passwd|bearer|authorization)\s*[:=]\s*['\"]?)([^\s'\",;]+)"
)
# 깨진 참조 분류용: 코드가 아니라 문서·템플릿이 만든 자리표시(glob·변수·날짜틀 등).
PLACEHOLDER_PATH_RE = re.compile(r"[*?{}\[\]<>|~]|YYYY|%s|\.\.\.")
# 시험·백업·아카이브 사본에서만 나온 참조(운영 반영 대상 아님).
NONLIVE_SOURCE_MARKERS = ("/tests/", "/backups/", "/archive_unused/", "/_archive", "/backup_", "/.tmp", "legacy_quarantine", "/logs/")

# 261228-STRUCT10-UI-NAS-SLOT2: 문서 문장 끝의 한국어 조사가 경로에 붙어 "...json에" 처럼 보이는 것 → 조사 제거 후 실경로 확인
TRAILING_JOSA = ("에서는", "에서도", "으로는", "에서", "으로", "까지", "부터", "에게", "에는", "에도", "에", "로", "을", "를", "의", "은", "는", "이", "가", "도", "와", "과", "만")
# 줄 문맥으로 시험·카나리아·예시 문자열을 가려낸다(참조 줄 포함 앞뒤 FIXTURE_WINDOW_LINES 줄)
FIXTURE_WINDOW_LINES = 6
FIXTURE_WINDOW_MARKERS = ("canary", "selftest", "self-test", "self_test", "fixture", "example.com",
                          "REDACTED", "dirty =", "테스트용", "예시", "가짜", "고장 주입",
                          "사라진", "더 이상", "폐기")
COMMENT_LINE_PREFIXES = ("#", "//", "*", "--", "<!--", ";")
MAX_HITS_PER_REF = 10


def is_clean_path(path_str: str) -> bool:
    """출력 경로가 깨지지 않은 실경로 꼴인가(NFC·절대경로·제어문자/백슬래시/공백 없음·끝 "-"·"_" 아님)."""
    try:
        raw = str(path_str)
    except Exception:
        return False
    if not raw or raw != _norm_path_str(raw):
        return False
    if not (raw.startswith("/mnt/nas_10tb") or raw.startswith("/mnt/nas_4tb")):
        return False
    if any(ord(ch) < 32 or ch == "\x7f" for ch in raw) or "\\" in raw or raw != raw.strip():
        return False
    if "//" in raw:
        return False
    if len(raw) > 3 and raw.endswith(("/", "-", "_")):
        return False
    return True


def _ref_aliases(path_str: str) -> List[str]:
    """존재 확인 후보: 원문 → 끝의 한국어 조사 제거 → 앞 공백 정리."""
    p = _norm_path_str(path_str)
    cands = [p]
    for j in TRAILING_JOSA:
        if len(p) > len(j) + 1 and p.endswith(j):
            q = p[: -len(j)]
            if q and q not in cands:
                cands.append(q)
            break
    return cands


def iter_path_refs(content: str):
    """본문에서 /mnt/nas_* 참조를 (원문, 1-based 줄번호)로 순서대로 뽑는다 — 따옴표 안 공백 경로 우선."""
    found: List[Tuple[int, str]] = []
    covered: List[Tuple[int, int]] = []
    for m in QUOTED_PATH_REF_RE.finditer(content):
        raw = m.group(2)
        if "," in raw:
            # 따옴표 안 쉼표 목록(".../지시원장.py, ledger.jsonl") → 경로 조각만 나눠서 본다
            for piece in raw.split(","):
                piece = piece.strip()
                if piece.startswith("/mnt/nas"):
                    found.append((m.start(2), piece))
        else:
            found.append((m.start(2), raw))
        covered.append((m.start(2), m.end(2)))
    for m in PATH_REF_RE.finditer(content):
        pos = m.start(1)
        if any(a <= pos < b for a, b in covered):
            continue
        found.append((pos, m.group(1)))
    found.sort(key=lambda x: x[0])
    for pos, raw in found:
        yield raw, content.count("\n", 0, pos) + 1


def _line_context(lines: List[str], lineno: int) -> Dict:
    """참조 줄의 문맥 — 주석 줄인지(comment), 시험·카나리아·예시 창 안인지(fixture)."""
    idx = max(0, min(len(lines) - 1, lineno - 1))
    line = lines[idx] if lines else ""
    stripped = line.strip()
    comment = bool(stripped) and stripped.startswith(COMMENT_LINE_PREFIXES)
    lo = max(0, idx - FIXTURE_WINDOW_LINES)
    hi = min(len(lines), idx + FIXTURE_WINDOW_LINES + 1)
    window = "\n".join(lines[lo:hi])
    fixture = any(mk in window for mk in FIXTURE_WINDOW_MARKERS)
    # 이전 경로 → 새 경로 별칭 사전(예: "/mnt/nas_10tb/old": "/mnt/nas_10tb/new") 의 키는 실참조가 아니다
    alias = bool(re.search(r"['\"]/mnt/nas[^'\"]*['\"]\s*:\s*['\"]/mnt/nas", line))
    return {"excerpt": stripped[:240], "comment": comment, "fixture": fixture, "alias": alias}




def _norm_path_str(path_str: str) -> str:
    """Normalize Unicode (NFC) and POSIX slashes for safe comparison."""
    s = unicodedata.normalize("NFC", str(path_str)).replace("\\", "/")
    if len(s) > 1:
        s = s.rstrip("/")
    return s




def is_forbidden_path(path_str: str, extra_forbidden: Sequence[str] = ()) -> bool:
    """Return True if path_str points to or inside a forbidden NAS path."""
    norm = _norm_path_str(path_str)
    # Also check resolved-like collapsed components without hitting forbidden dirs
    parts = norm.split("/")
    collapsed: List[str] = []
    for p in parts:
        if p in ("", "."):
            continue
        if p == "..":
            if collapsed:
                collapsed.pop()
            continue
        collapsed.append(p)
    clean = "/" + "/".join(collapsed)


    for raw in (*FORBIDDEN_PREFIXES_RAW, *extra_forbidden):
        fp = _norm_path_str(raw)
        if clean == fp or clean.startswith(fp + "/"):
            return True
    return False




def _forbidden_like(path_str: str, extra_forbidden: Sequence[str] = ()) -> bool:
    """is_forbidden_path 보다 한 단계 넓게: 정규식이 '(' 등에서 끊어 만든 인우* 조각도 막는다."""
    if is_forbidden_path(path_str, extra_forbidden):
        return True
    norm = _norm_path_str(path_str)
    for raw in (*FORBIDDEN_PREFIXES_RAW, *extra_forbidden):
        if norm.startswith(_norm_path_str(raw)):
            return True
    return False




def is_nas_write_target(out_path: str) -> bool:
    """Refuse writing JSON output directly onto NAS mount roots."""
    norm = _norm_path_str(os.path.abspath(out_path))
    for prefix in NAS_WRITE_DENY_PREFIXES:
        fp = _norm_path_str(prefix)
        if norm == fp or norm.startswith(fp + "/"):
            return True
    return False




def sanitize_text(text: str) -> str:
    """Redact private/CGNAT IPv4 addresses and secret-like key/value pairs."""
    out = PRIVATE_IP_RE.sub("[REDACTED_IP]", text)
    out = SECRET_RE.sub(r"\1[REDACTED]", out)
    return out




def sanitize_obj(obj):
    if isinstance(obj, str):
        return sanitize_text(obj)
    if isinstance(obj, list):
        return [sanitize_obj(v) for v in obj]
    if isinstance(obj, dict):
        return {sanitize_text(str(k)): sanitize_obj(v) for k, v in obj.items()}
    return obj




def scan_directories(
    roots: Sequence[str],
    max_depth: int = DEFAULT_MAX_DEPTH,
    extra_forbidden: Sequence[str] = (),
    max_entries: int = 5000,
) -> Dict:
    """Read-only directory scan up to max_depth (follow_symlinks=False)."""
    if max_depth < 1 or max_depth > 3:
        raise ValueError(f"max_depth must be between 1 and 3, got {max_depth}")


    dirs_found: List[str] = []
    skipped_forbidden: List[str] = []
    errors: List[Dict[str, str]] = []
    truncated = False
    missing_roots: List[str] = []


    def _walk(current: str, depth: int) -> None:
        nonlocal truncated
        if len(dirs_found) >= max_entries:
            truncated = True
            return
        if is_forbidden_path(current, extra_forbidden):
            skipped_forbidden.append(_norm_path_str(current))
            return
        try:
            with os.scandir(current) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            errors.append({"path": _norm_path_str(current), "error": exc.__class__.__name__})
            return


        for entry in entries:
            if len(dirs_found) >= max_entries:
                truncated = True
                return
            child = os.path.join(current, entry.name)
            if is_forbidden_path(child, extra_forbidden):
                skipped_forbidden.append(_norm_path_str(child))
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError as exc:
                errors.append({"path": _norm_path_str(child), "error": exc.__class__.__name__})
                continue
            if not is_dir:
                continue
            dirs_found.append(_norm_path_str(child))
            if depth < max_depth:
                _walk(child, depth + 1)


    for root in roots:
        norm_root = _norm_path_str(root)
        if is_forbidden_path(norm_root, extra_forbidden):
            skipped_forbidden.append(norm_root)
            continue
        if not os.path.isdir(norm_root):
            missing_roots.append(norm_root)
            continue
        dirs_found.append(norm_root)
        _walk(norm_root, 1)


    unique_dirs = sorted(set(dirs_found))
    unique_forbidden = sorted(set(skipped_forbidden))
    return {
        "schema": "NAS_RESCAN_TREE_V1",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds"),
        "roots": [_norm_path_str(r) for r in roots],
        "missing_roots": missing_roots,
        "max_depth": max_depth,
        "dir_count": len(unique_dirs),
        "directories": unique_dirs,
        "skipped_forbidden": unique_forbidden,
        "truncated": truncated,
        "errors": errors,
    }




def diff_trees(current_dirs: Iterable[str], baseline_dirs: Iterable[str]) -> Dict:
    cur = {_norm_path_str(p) for p in current_dirs if not is_forbidden_path(p)}
    base = {_norm_path_str(p) for p in baseline_dirs if not is_forbidden_path(p)}
    added = sorted(cur - base)
    removed = sorted(base - cur)
    unchanged = cur & base
    return {
        "added_count": len(added),
        "removed_count": len(removed),
        "unchanged_count": len(unchanged),
        "added": added,
        "removed": removed,
    }




def _ref_exists(ref_path: str, live_norm: Set[str]) -> bool:
    for cand in _ref_aliases(ref_path):
        if cand in live_norm or any(d.startswith(cand + "/") for d in live_norm) or os.path.exists(cand):
            return True
    return False


def scan_broken_references(
    ref_roots: Sequence[str],
    live_dirs: Optional[Set[str]] = None,
    max_file_bytes: int = 2_000_000,
    extra_forbidden: Sequence[str] = (),
) -> Dict:
    """Scan local scripts/configs for /mnt/nas_* references and detect missing paths."""
    live_norm = {_norm_path_str(p) for p in (live_dirs or set())}
    refs: Dict[str, List[str]] = {}
    hits: Dict[str, List[Dict]] = {}
    scanned_files = 0


    for root in ref_roots:
        if not os.path.exists(root):
            continue
        if os.path.isfile(root):
            file_iter: Iterable[str] = [root]
        else:
            def _gen(base: str) -> Iterable[str]:
                for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
                    dirnames[:] = [d for d in sorted(dirnames) if d not in SKIP_REF_DIRS]
                    for fn in sorted(filenames):
                        ext = os.path.splitext(fn)[1].lower()
                        if ext in SCAN_REF_EXTENSIONS or fn in ("crontab",):
                            yield os.path.join(dirpath, fn)
            file_iter = _gen(root)


        for fpath in file_iter:
            try:
                if os.path.getsize(fpath) > max_file_bytes:
                    continue
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except OSError:
                continue
            scanned_files += 1
            fp_norm = _norm_path_str(fpath)
            lines = content.splitlines()
            ctx_cache: Dict[int, Dict] = {}
            for raw, lineno in iter_path_refs(content):
                p = _norm_path_str(raw.rstrip(".,:;"))
                if _forbidden_like(p, extra_forbidden):
                    continue
                refs.setdefault(p, [])
                if fp_norm not in refs[p] and len(refs[p]) < 10:
                    refs[p].append(fp_norm)
                hl = hits.setdefault(p, [])
                if len(hl) < MAX_HITS_PER_REF:
                    ctx = ctx_cache.get(lineno)
                    if ctx is None:
                        ctx = _line_context(lines, lineno)
                        ctx_cache[lineno] = ctx
                    hl.append({"source": fp_norm, "line": lineno, **ctx})


    broken: List[Dict] = []
    valid_count = 0
    for ref_path, sources in sorted(refs.items()):
        if _ref_exists(ref_path, live_norm):
            valid_count += 1
        else:
            broken.append({"path": ref_path, "sources": sources, "hits": hits.get(ref_path, [])})


    return {
        "scanned_files": scanned_files,
        "unique_refs": len(refs),
        "valid_count": valid_count,
        "broken_count": len(broken),
        "broken": broken,
    }




def classify_broken(broken: Sequence[Dict]) -> Dict:
    """깨진 참조를 ① 실경로(concrete, 운영 코드) ② 자리표시 ③ 시험·백업·카나리아 ④ 주석·문서 문장 ⑤ 비정규(깨진) 경로로 나눈다.

    261228-STRUCT10-UI-NAS-SLOT2: 줄 문맥(hits: comment·fixture)을 보아 카나리아·셀프테스트 픽스처·주석
    속 언급을 실경로에서 뺀다. hits 가 없는 옛 입력({path, sources})은 종전 규칙 그대로 판정한다.
    이 모듈 자신의 셀프테스트 픽스처 문자열(/mnt/nas_10tb/old_missing_folder 등)은
    실제 참조가 아니므로 출처가 nas_rescan_diff_pack.py 인 것은 제외한다.
    """
    self_name = Path(__file__).name
    concrete: List[Dict] = []
    placeholder: List[str] = []
    nonlive: List[str] = []
    prose: List[str] = []
    malformed: List[str] = []

    def _hit_live(h: Dict) -> bool:
        if h.get("comment") or h.get("fixture") or h.get("alias"):
            return False
        src = str(h.get("source") or "")
        if any(m in src for m in NONLIVE_SOURCE_MARKERS) or src.endswith("/" + self_name):
            return False
        if src.endswith((".log", "log.txt")):
            return False  # 과거 로그 문장
        return True

    for item in broken or []:
        if not isinstance(item, dict):
            continue
        p = _norm_path_str(item.get("path", ""))
        srcs = [str(s) for s in (item.get("sources") or [])]
        if not p:
            continue
        hits = [h for h in (item.get("hits") or []) if isinstance(h, dict)]
        if hits:
            live_hits = [h for h in hits if _hit_live(h)]
            if live_hits:
                if not is_clean_path(p):
                    malformed.append(p)
                    continue
                if PLACEHOLDER_PATH_RE.search(p):
                    placeholder.append(p)
                    continue
                out_srcs: List[str] = []
                for h in live_hits:
                    s = str(h.get("source") or "")
                    if s and s not in out_srcs:
                        out_srcs.append(s)
                concrete.append({"path": p, "sources": out_srcs[:3],
                                 "lines": [h.get("line") for h in live_hits[:3]]})
            elif any(h.get("comment") or h.get("alias") for h in hits) and not any(h.get("fixture") for h in hits):
                prose.append(p)  # 주석 줄·이전경로 별칭 사전에서만 언급된 경로(문서·이력)
            else:
                nonlive.append(p)  # 시험·카나리아·백업·자기 픽스처·과거 로그
            continue
        if not is_clean_path(p):
            malformed.append(p)
            continue
        if PLACEHOLDER_PATH_RE.search(p):
            placeholder.append(p)
            continue
        live_srcs = [s for s in srcs
                     if not any(m in s for m in NONLIVE_SOURCE_MARKERS)
                     and not s.endswith("/" + self_name)]
        if not live_srcs:
            nonlive.append(p)
            continue
        concrete.append({"path": p, "sources": live_srcs[:3]})
    concrete.sort(key=lambda x: x["path"])
    return {
        "concrete_count": len(concrete),
        "placeholder_count": len(placeholder),
        "nonlive_count": len(nonlive),
        "prose_count": len(prose),
        "malformed_count": len(malformed),
        "concrete": concrete,
        "placeholder": sorted(placeholder),
        "nonlive": sorted(nonlive),
        "prose": sorted(prose),
        "malformed": sorted(malformed),
    }




def _result_summary(result: Dict, refreshed: bool = True, cache_age_s: Optional[float] = None) -> Dict:
    """stdout·diag 스냅샷용 작은 요약(전체 트리는 파일에만 둔다)."""
    tree = result.get("tree") if isinstance(result.get("tree"), dict) else {}
    refs = result.get("refs") if isinstance(result.get("refs"), dict) else None
    cls = result.get("classified") if isinstance(result.get("classified"), dict) else {}
    diff = result.get("diff") if isinstance(result.get("diff"), dict) else None
    integ = result.get("integrity") if isinstance(result.get("integrity"), dict) else verify_integrity(result)
    return {
        "schema": "NAS_RESCAN_SUMMARY_V1",
        "version": VERSION,
        "status": result.get("status", "ok"),
        "generated_at": tree.get("generated_at"),
        "refreshed": bool(refreshed),
        "cache_age_s": cache_age_s,
        "dir_count": tree.get("dir_count", 0),
        "missing_roots": tree.get("missing_roots", []),
        "truncated": bool(tree.get("truncated")),
        "skipped_forbidden_count": len(tree.get("skipped_forbidden") or []),
        "error_count": len(tree.get("errors") or []),
        "diff_summary": (
            {k: diff.get(k) for k in ("added_count", "removed_count", "unchanged_count")}
            if diff is not None else None
        ),
        "diff_omissions": integ.get("diff_omissions"),
        "integrity_ok": integ.get("ok"),
        "broken_ref_count": refs.get("broken_count") if refs is not None else None,
        "concrete_broken_count": cls.get("concrete_count"),
        "placeholder_broken_count": cls.get("placeholder_count"),
        "nonlive_broken_count": cls.get("nonlive_count"),
        "prose_broken_count": cls.get("prose_count"),
        "malformed_broken_count": cls.get("malformed_count"),
        "concrete_broken": (cls.get("concrete") or [])[:10],
        "out_path": result.get("out_path"),
        "out_sha256": result.get("out_sha256"),
    }



def verify_integrity(result: Dict, baseline_dirs: Optional[Iterable[str]] = None) -> Dict:
    """261228-STRUCT10-UI-NAS-SLOT2: 증분 diff 누락 0 · 깨진(비정규) 경로 0 · 스캔 오류 0 판정.

    - diff 불변식: 현재 트리 = (기준선 ∩ 현재) ∪ added ∧ 기준선 = (기준선 ∩ 현재) ∪ removed ∧ 카운트 = 목록 길이
    - baseline_dirs 를 주면 added/removed 가 실제 집합 차이와 한 건도 어긋남 없는지 대조(누락 0)
    - 트리·깨진 참조 어디에도 비정규(깨진) 경로·금지 경로가 없어야 ok
    """
    tree = result.get("tree") if isinstance(result.get("tree"), dict) else {}
    diff = result.get("diff") if isinstance(result.get("diff"), dict) else None
    refs = result.get("refs") if isinstance(result.get("refs"), dict) else {}
    cls = result.get("classified") if isinstance(result.get("classified"), dict) else {}
    errors = list(tree.get("errors") or [])
    missing_roots = list(tree.get("missing_roots") or [])
    truncated = bool(tree.get("truncated"))
    cur = {_norm_path_str(p) for p in (tree.get("directories") or [])}
    forbidden_leaks = sorted(p for p in cur if is_forbidden_path(p))
    malformed_tree = sorted(p for p in cur if not is_clean_path(p))
    diff_consistent = True
    diff_omissions = 0
    if diff is not None:
        added = [_norm_path_str(p) for p in (diff.get("added") or [])]
        removed = [_norm_path_str(p) for p in (diff.get("removed") or [])]
        if diff.get("added_count") != len(added) or diff.get("removed_count") != len(removed):
            diff_consistent = False
        if diff.get("unchanged_count") != len(cur) - len(set(added) & cur):
            diff_consistent = False
        diff_omissions += len([p for p in added if p not in cur]) + len([p for p in removed if p in cur])
        if baseline_dirs is not None:
            base = {_norm_path_str(p) for p in baseline_dirs if not is_forbidden_path(p)}
            exp_added = cur - base
            exp_removed = base - cur
            diff_omissions += (len(exp_added - set(added)) + len(exp_removed - set(removed))
                               + len(set(added) - exp_added) + len(set(removed) - exp_removed))
    malformed_broken = int(cls.get("malformed_count") or 0)
    ok = (not errors and not truncated and not missing_roots and not forbidden_leaks
          and not malformed_tree and diff_consistent and diff_omissions == 0 and malformed_broken == 0)
    return {
        "schema": "NAS_RESCAN_INTEGRITY_V1",
        "ok": bool(ok),
        "error_count": len(errors),
        "truncated": truncated,
        "missing_roots": missing_roots,
        "forbidden_leaks": len(forbidden_leaks),
        "malformed_tree_paths": len(malformed_tree),
        "malformed_broken_refs": malformed_broken,
        "broken_ref_count": refs.get("broken_count"),
        "concrete_broken_count": cls.get("concrete_count"),
        "prose_broken_count": cls.get("prose_count"),
        "nonlive_broken_count": cls.get("nonlive_count"),
        "diff_present": diff is not None,
        "diff_consistent": bool(diff_consistent),
        "diff_omissions": int(diff_omissions),
    }



def ttl_status(out_path: str, ttl_sec: int = 21600, now: Optional[float] = None) -> Dict:
    """261228-STRUCT10-UI-NAS-SLOT2: 증분 스냅샷 캐시(out) 나이·TTL 판정 — 5분 스냅샷·Drive 전파(6h)가 보는 상태 그대로."""
    now = time.time() if now is None else float(now)
    p = Path(out_path) if out_path else None
    try:
        st = p.stat() if p else None
    except OSError:
        st = None
    if st is None:
        return {"schema": "NAS_RESCAN_TTL_V1", "out_path": out_path, "exists": False,
                "ttl_s": int(ttl_sec), "age_s": None, "fresh": False, "next_refresh_in_s": 0}
    age = max(0.0, now - st.st_mtime)
    obj = _load_cached_result(out_path) or {}
    tree = obj.get("tree") if isinstance(obj.get("tree"), dict) else {}
    diff = obj.get("diff") if isinstance(obj.get("diff"), dict) else None
    fresh = age < int(ttl_sec)
    return {
        "schema": "NAS_RESCAN_TTL_V1",
        "out_path": out_path,
        "exists": True,
        "ttl_s": int(ttl_sec),
        "age_s": round(age, 1),
        "fresh": bool(fresh),
        "next_refresh_in_s": round(max(0.0, int(ttl_sec) - age), 1),
        "generated_at": tree.get("generated_at"),
        "dir_count": tree.get("dir_count"),
        "diff_summary": (
            {k: diff.get(k) for k in ("added_count", "removed_count", "unchanged_count")}
            if diff is not None else None
        ),
    }




def atomic_write_json(out_path: str, payload: Dict) -> str:
    """Write sanitized JSON atomically to a staging path outside NAS roots."""
    if is_nas_write_target(out_path):
        raise PermissionError(f"Refusing to write output inside NAS root: {out_path}")
    target = Path(out_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    clean_payload = sanitize_obj(payload)
    raw = json.dumps(clean_payload, ensure_ascii=False, indent=2) + "\n"
    tmp_path = target.with_name(f".{target.name}.tmp.{os.getpid()}")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp_path, target)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()




def run_selftest() -> int:
    """Run positive and negative self-tests inside a temp directory."""
    with tempfile.TemporaryDirectory(prefix="nas_rescan_test_") as td:
        nas_root = os.path.join(td, "nas_10tb")
        os.makedirs(os.path.join(nas_root, "hermes", "01_docs", "sub_ok"))
        os.makedirs(os.path.join(nas_root, "hermes", "01_docs", "sub_ok", "too_deep_4"))
        os.makedirs(os.path.join(nas_root, "인우", "secret_folder"))
        os.makedirs(os.path.join(nas_root, "media_new"))


        # Test NFC / NFD forbidden detection
        assert is_forbidden_path("/mnt/nas_10tb/인우/a/b") is True
        nfd_inwoo = unicodedata.normalize("NFD", "/mnt/nas_10tb/인우/a")
        assert is_forbidden_path(nfd_inwoo) is True
        assert is_forbidden_path("/mnt/nas_10tb/인우/../hermes") is False
        assert is_forbidden_path("/mnt/nas_10tb/hermes/01_docs") is False


        # Test scan with temp extra_forbidden matching temp 인우
        temp_inwoo = os.path.join(nas_root, "인우")
        tree = scan_directories([nas_root], max_depth=3, extra_forbidden=[temp_inwoo])
        joined = "\n".join(tree["directories"])
        assert "secret_folder" not in joined, "Forbidden folder leaked!"
        assert "too_deep_4" not in joined, "Depth > 3 leaked!"
        assert "sub_ok" in joined, "Depth 3 folder missing!"
        assert tree["skipped_forbidden"], "Forbidden skip was not recorded!"


        # Test diff
        baseline_dirs = [
            _norm_path_str(nas_root),
            _norm_path_str(os.path.join(nas_root, "old_moved_dir")),
            _norm_path_str(os.path.join(nas_root, "hermes")),
        ]
        diff = diff_trees(tree["directories"], baseline_dirs)
        assert diff["removed_count"] == 1 and "old_moved_dir" in diff["removed"][0]
        assert any("media_new" in p for p in diff["added"])


        # Test ref scanner + sanitization
        ref_dir = os.path.join(td, "scripts")
        os.makedirs(ref_dir)
        sample_script = os.path.join(ref_dir, "backup_test.sh")
        with open(sample_script, "w", encoding="utf-8") as f:
            f.write(
                "SRC=/mnt/nas_10tb/old_missing_folder\n"
                "SKIP=/mnt/nas_10tb/인우/private\n"
                "HOST=192.168.1.50\n"
                "TOKEN=abc123secret\n"
            )
        refs = scan_broken_references([ref_dir], live_dirs=set())
        assert refs["broken_count"] == 1
        assert refs["broken"][0]["path"] == "/mnt/nas_10tb/old_missing_folder"


        # Test sanitization
        san = sanitize_text("ip=192.168.0.10 api_key=my_secret_123")
        assert "192.168.0.10" not in san and "[REDACTED_IP]" in san
        assert "my_secret_123" not in san and "[REDACTED]" in san


        # Test atomic output + NAS write guard
        assert is_nas_write_target("/mnt/nas_10tb/out.json") is True
        assert is_nas_write_target("/mnt/nas_4tb/sub/out.json") is True
        out_file = os.path.join(td, "staging", "result.json")
        sha = atomic_write_json(out_file, {"tree": tree, "diff": diff, "refs": refs, "ip": "10.0.0.5"})
        assert len(sha) == 64
        loaded = json.loads(Path(out_file).read_text(encoding="utf-8"))
        assert loaded["ip"] == "[REDACTED_IP]"


        # Test classify_broken — 실경로 / 자리표시 / 시험·백업 출처 구분
        cls = classify_broken([
            {"path": "/mnt/nas_10tb/live_missing", "sources": ["/home/x/.hermes/scripts/a.py"]},
            {"path": "/mnt/nas_10tb/hermes/foo/*.md", "sources": ["/home/x/.hermes/scripts/b.py"]},
            {"path": "/mnt/nas_10tb/only_test", "sources": ["/home/x/.hermes/scripts/tests/t.py"]},
            {"path": "/mnt/nas_10tb/self_fixture", "sources": ["/home/x/.hermes/scripts/nas_rescan_diff_pack.py"]},
        ])
        assert cls["concrete_count"] == 1 and cls["concrete"][0]["path"] == "/mnt/nas_10tb/live_missing"
        assert cls["placeholder_count"] == 1 and cls["nonlive_count"] == 2


        # Test --refresh-ttl: 신선한 out 파일이면 재스캔 없이 캐시 요약(refreshed=False)
        import contextlib
        import io
        fresh_out = os.path.join(td, "fresh", "latest.json")
        cached_result = {
            "status": "ok",
            "tree": {"generated_at": "2026-12-28T00:00:00+09:00", "dir_count": 7,
                     "missing_roots": [], "skipped_forbidden": [], "truncated": False,
                     "directories": ["/mnt/nas_10tb"]},
            "refs": {"broken_count": 1, "broken": [
                {"path": "/mnt/nas_10tb/cache_only", "sources": ["/home/x/.hermes/scripts/a.py"]}]},
            "classified": cls,
        }
        atomic_write_json(fresh_out, cached_result)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_ttl = main(["--out", fresh_out, "--refresh-ttl", "3600", "--root", os.path.join(td, "no_such_root")])
        out_ttl = json.loads(buf.getvalue())
        assert rc_ttl == 0 and out_ttl["refreshed"] is False
        assert out_ttl["dir_count"] == 7 and out_ttl["concrete_broken_count"] == 1


        # 261228-STRUCT10-UI-NAS-SLOT2: 따옴표 안 공백 경로 · 조사 붙은 문서 경로 · 이스케이프 조각 · 픽스처/주석 문맥
        ctx_dir = os.path.join(td, "ctx_scripts")
        os.makedirs(ctx_dir)
        with open(os.path.join(ctx_dir, "spaced.py"), "w", encoding="utf-8") as f:
            f.write('D = "/mnt/nas_10tb/hermes/폴더 이름/자료"\n'
                    'T = "/mnt/nas_10tb/missing quoted path/file.txt"\n')
        with open(os.path.join(ctx_dir, "prose.py"), "w", encoding="utf-8") as f:
            f.write('"""진행 상황은 /mnt/nas_10tb/music/state_ok.json에 적어요."""\n'
                    'STATE = "/mnt/nas_10tb/music/state_ok.json"\n')
        with open(os.path.join(ctx_dir, "canary.py"), "w", encoding="utf-8") as f:
            f.write('def canary_selftest():\n    canaries = [\n        check("/mnt/nas_10tb/canary_bad.lock"),\n    ]\n')
        with open(os.path.join(ctx_dir, "escaped.py"), "w", encoding="utf-8") as f:
            f.write('MSG = "폴더: /mnt/nas_10tb/hermes/real_dir\\n- 참고 파일: x"\n')
        os.makedirs(os.path.join(td, "nas_10tb", "hermes", "폴더 이름", "자료"))
        os.makedirs(os.path.join(td, "nas_10tb", "hermes", "real_dir"))
        os.makedirs(os.path.join(td, "nas_10tb", "music"))
        Path(os.path.join(td, "nas_10tb", "music", "state_ok.json")).write_text("{}", encoding="utf-8")
        virtual_live = {"/mnt/nas_10tb/hermes/폴더 이름/자료", "/mnt/nas_10tb/music/state_ok.json",
                        "/mnt/nas_10tb/hermes/real_dir"}
        ctx_refs = scan_broken_references([ctx_dir], live_dirs=virtual_live)
        ctx_cls = classify_broken(ctx_refs["broken"])
        ctx_paths = [b["path"] for b in ctx_refs["broken"]]
        assert "/mnt/nas_10tb/missing quoted path/file.txt" in ctx_paths, ctx_paths  # 따옴표 안 공백 경로 온전히
        assert "/mnt/nas_10tb/hermes/폴더 이름/자료" not in ctx_paths, ctx_paths       # 공백 포함 실경로는 valid
        assert "/mnt/nas_10tb/music/state_ok.json에" not in ctx_paths, ctx_paths        # 조사 제거 뒤 실경로 → valid
        assert all("\\n" not in p for p in ctx_paths), ctx_paths                       # 이스케이프 조각 없음
        cpaths = [c["path"] for c in ctx_cls["concrete"]]
        assert cpaths == ["/mnt/nas_10tb/missing quoted path/file.txt"], cpaths
        assert "/mnt/nas_10tb/canary_bad.lock" in ctx_cls["nonlive"], ctx_cls
        assert ctx_cls["malformed_count"] == 0, ctx_cls

        # integrity: 정상 diff → ok · 누락 주입 → diff_omissions>0 · 깨진 경로 판정
        ok_res = {"tree": {"directories": ["/mnt/nas_10tb", "/mnt/nas_10tb/a"], "errors": [],
                                                   "missing_roots": [], "truncated": False},
                  "diff": {"added": ["/mnt/nas_10tb/a"], "removed": [], "unchanged": ["/mnt/nas_10tb"],
                           "added_count": 1, "removed_count": 0, "unchanged_count": 1}}
        integ_ok = verify_integrity(ok_res, baseline_dirs=["/mnt/nas_10tb"])
        assert integ_ok["ok"] and integ_ok["diff_omissions"] == 0, integ_ok
        bad_res = {"tree": ok_res["tree"],
                   "diff": {"added": [], "removed": [], "unchanged": ["/mnt/nas_10tb"],
                            "added_count": 0, "removed_count": 0, "unchanged_count": 1}}
        integ_bad = verify_integrity(bad_res, baseline_dirs=["/mnt/nas_10tb"])
        assert (not integ_bad["ok"]) and integ_bad["diff_omissions"] > 0, integ_bad
        assert is_clean_path("/mnt/nas_10tb/a\\n-") is False and is_clean_path("/mnt/nas_10tb/a\n") is False
        assert is_clean_path("/mnt/nas_10tb/good/path") is True
        assert is_clean_path("/mnt/nas_10tb/폴더 이름/자료") is True

        # ttl_status: 방금 쓴 out 은 신선 · 2시간 전으로 돌리면 만료
        ttl_s = ttl_status(fresh_out, 3600)
        assert ttl_s["exists"] and ttl_s["fresh"] is True, ttl_s
        old_t = time.time() - 7200
        os.utime(fresh_out, (old_t, old_t))
        ttl_e = ttl_status(fresh_out, 3600)
        assert ttl_e["fresh"] is False and ttl_e["next_refresh_in_s"] == 0, ttl_e


        # Test rollback switch behavior
        old_env = os.environ.get("NAS_RESCAN_V1")
        try:
            os.environ["NAS_RESCAN_V1"] = "0"
            rc = main([])
            assert rc == 0
        finally:
            if old_env is None:
                os.environ.pop("NAS_RESCAN_V1", None)
            else:
                os.environ["NAS_RESCAN_V1"] = old_env


    print("SELFTEST_OK: all positive/negative checks passed (rc=0)")
    return 0




def _load_cached_result(out_path: str) -> Optional[Dict]:
    try:
        p = Path(out_path)
        if not p.is_file():
            return None
        obj = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(obj, dict) and isinstance(obj.get("tree"), dict):
            return obj
    except (OSError, ValueError):
        return None
    return None



def _baseline_dirs_from(base_obj: Dict) -> List[str]:
    tree = base_obj.get("tree")
    dirs = tree.get("directories", []) if isinstance(tree, dict) else base_obj.get("directories", [])
    return dirs if isinstance(dirs, list) else []




def main(argv: Optional[Sequence[str]] = None) -> int:
    if os.environ.get(ROLLBACK_ENV, "1").strip().lower() in ("0", "false", "off", "no"):
        print(json.dumps({"status": "skipped", "reason": f"{ROLLBACK_ENV}=0"}, ensure_ascii=False))
        return 0


    parser = argparse.ArgumentParser(description="Read-only NAS rescan & broken-reference scanner")
    parser.add_argument("--selftest", action="store_true", help="Run built-in self-tests")
    parser.add_argument("--meta", action="store_true", help="Print 4 mandatory patch metadata fields")
    parser.add_argument("--root", action="append", default=[], help="NAS root(s) to scan")
    parser.add_argument("--max-depth", type=int, default=DEFAULT_MAX_DEPTH, help="Max directory depth (1..3)")
    parser.add_argument("--baseline", default="", help="Optional previous tree JSON file for diff (또는 auto=직전 out)")
    parser.add_argument("--scan-refs", action="append", default=[], help="Script/config dir(s) to check for broken /mnt/nas_* refs")
    parser.add_argument("--out", default="", help="Staging JSON output path (outside NAS)")
    parser.add_argument("--refresh-ttl", type=int, default=0,
                        help="0=항상 스캔 · >0 이고 out 이 N초 안에 갱신돼 있으면 스캔을 건너뛰고 캐시 요약만 출력")
    parser.add_argument("--defaults", action="store_true",
                        help="N100 기본 참조 스캔 경로 추가 (~/.hermes/scripts, ~/.config/systemd/user)")
    parser.add_argument("--verify-integrity", action="store_true",
                        help="--out 스냅샷의 무결성(누락 0·깨진 경로 0·오류 0)을 판정해 출력")
    parser.add_argument("--ttl-status", action="store_true",
                        help="--out 스냅샷 캐시의 나이/TTL 판정을 출력(Drive 6h 전파가 보는 상태)")
    parser.add_argument("--ttl-sec", type=int, default=0,
                        help="--ttl-status 기준 TTL 초(0이면 --refresh-ttl, 그것도 0이면 21600)")
    args = parser.parse_args(argv)


    if args.meta:
        print(json.dumps(PATCH_META, ensure_ascii=False, indent=2))
        return 0


    if args.selftest:
        return run_selftest()


    if args.ttl_status or args.verify_integrity:
        out_p = args.out or str(Path.home() / ".hermes" / "state" / "nas_rescan_latest.json")
        if args.ttl_status:
            ttl_s = args.ttl_sec if args.ttl_sec > 0 else (args.refresh_ttl or 21600)
            print(json.dumps(sanitize_obj(ttl_status(out_p, ttl_s)), ensure_ascii=False, indent=2))
            return 0
        obj = _load_cached_result(out_p)
        if obj is None:
            print(json.dumps({"schema": "NAS_RESCAN_INTEGRITY_V1", "ok": False, "error": "no_out",
                              "out_path": out_p}, ensure_ascii=False))
            return 1
        integ = verify_integrity(obj)
        print(json.dumps(sanitize_obj(integ), ensure_ascii=False, indent=2))
        return 0 if integ.get("ok") else 1


    cached: Optional[Dict] = None
    if args.out and args.refresh_ttl > 0:
        try:
            age = time.time() - os.path.getmtime(args.out)
        except OSError:
            age = None
        if age is not None and age < args.refresh_ttl:
            cached = _load_cached_result(args.out)
            if cached is not None:
                summ = _result_summary(cached, refreshed=False, cache_age_s=round(age, 1))
                summ["out_path"] = args.out
                try:
                    summ["out_sha256"] = hashlib.sha256(Path(args.out).read_bytes()).hexdigest()
                except OSError:
                    summ["out_sha256"] = None
                print(json.dumps(sanitize_obj(summ), ensure_ascii=False, indent=2))
                return 0


    roots = args.root if args.root else list(DEFAULT_ROOTS)
    scan_refs = list(args.scan_refs)
    if args.defaults:
        scan_refs += [str(Path.home() / ".hermes" / "scripts"), str(Path.home() / ".config" / "systemd" / "user")]


    baseline_dirs: Optional[List[str]] = None
    if args.baseline == "auto":
        prev = cached if cached is not None else (_load_cached_result(args.out) if args.out else None)
        if prev is not None:
            baseline_dirs = _baseline_dirs_from(prev)
    elif args.baseline:
        with open(args.baseline, "r", encoding="utf-8") as f:
            baseline_dirs = _baseline_dirs_from(json.load(f))


    tree = scan_directories(roots, max_depth=args.max_depth)
    result: Dict = {"status": "ok", "version": VERSION, "tree": tree}


    if baseline_dirs is not None:
        result["diff"] = diff_trees(tree["directories"], baseline_dirs)


    if scan_refs:
        result["refs"] = scan_broken_references(scan_refs, live_dirs=set(tree["directories"]))
        result["classified"] = classify_broken(result["refs"].get("broken") or [])


    # 261228-STRUCT10-UI-NAS-SLOT2: 무결성(증분 diff 누락 0 · 깨진 경로 0 · 오류 0)을 결과에 함께 남긴다
    result["integrity"] = verify_integrity(result, baseline_dirs) if baseline_dirs is not None else verify_integrity(result)


    if args.out:
        sha = atomic_write_json(args.out, result)
        result["out_path"] = args.out
        result["out_sha256"] = sha


    print(json.dumps(sanitize_obj(_result_summary(result, refreshed=True, cache_age_s=None)),
                     ensure_ascii=False, indent=2))
    return 0




if __name__ == "__main__":
    sys.exit(main())
