#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
library_8zone_tagger.py (v2.2.0) — Read-only 8-Zone / 5-Shelf Central Library tagger.

Changelog (v2.2.0, 2026-12-28 KST) — 구조개선-39 정확도 보강·미분류 축소·입력 가드 보강:
- Accuracy 1 (directory zone hint, DIR_HINT_BONUS=5): pack/dir names whose normalized segment is a
  zone keyword (APP_V1->app, DATA_V1->data, OPS_V1->ops, ROUTER_V1->router, QUALITY_V1->inspection,
  *_CONTRACT(S)_V1->inspection, tests/->inspection, investment/->data, knowledge/->data) give the
  matching zone +5. Newly ingested codepack README/manifest/sources files stop being UNKNOWN.
- Accuracy 2 (test files): tests/ paths and test_*.py / *_test.py files are always 검수대(inspection);
  strong import/symbol signals no longer pull test files into ops/data/comms/tools.
- Accuracy 3 (recent-intake tokens): added safe name tokens for real recent scripts —
  ops: approve_proposals, codepack_needed, needed_now, grafana, hold_dep, reopen,
       workers_registry, worker_status, ghost_claim
  work: fast_close_exit · data: pubres, concept_network, treasure, readme, manifest,
       sha256_manifest, sha256sums · router: free_llm_helper · inspection: bug_scan.
- Guard 6 (input symlink hardening): classify_file/build_manifest reject/skip any input whose
  resolved path escapes --root even when the file itself is not a symlink (parent-dir symlink).
  v2.1.0 checked the resolved path only for `path.is_symlink()`; direct symlink escape still
  raises SYMLINK_ESCAPE_REJECTED, parent-dir escape now raises OUTSIDE_ROOT_REJECTED.

Changelog (v2.1.0, 2026-12-28 KST) — C2-MAP5-OBSERVE codex_verifier_02 반례 5/5 정정:
- Correction 1 (full 64-hex SHA256): every file's sha256 is computed over the WHOLE file
  (streamed in 1MiB chunks), never just the head or binary header. Receipt SHA binding
  requires an exact 64-hex match; short prefixes are rejected.
- Correction 2 (relative-path normalization): index keys (parts / reverse_refs / receipts /
  target_hashes) are normalized to canonical POSIX paths relative to --root. Same-basename
  files in other folders never match (basename fallback removed; duplicate normalized keys
  fail closed).
- Correction 3 (receipt time / lease_epoch / verifier): LIVE_VERIFIED requires a receipt
  with strict-int rc==0, full-SHA match, lease_epoch equal to the current lease_epoch from
  the index, a parseable verified_at timestamp, and a non-empty verifier. All are recorded.
- Correction 4 (30-day coverage): CANDIDATE_ORPHAN requires coverage_complete AND at least
  30 days of observation coverage (coverage_days / distinct coverage_dates / start-end
  span; the most conservative vote wins). 0-day, 29-day or duplicate-date lists stay UNKNOWN.
- Correction 5 (input symlink escape + forbidden path): the scan never follows a symlink
  that escapes --root or lands in /mnt/nas_10tb/인우/ (resolved-path check on NFC text).
  Forbidden roots, indexes and secret-like targets are skipped without reading contents.

Changelog (v2.0.0, 2026-12-28 10:37 KST):
- Fix 1: Extend scanning from code-only (.py/.js/.sh) to state files (.json, .jsonl,
  .md, .yaml, .yml, .toml, .ini, .cfg, .db, .sqlite, .sqlite3, .txt, .csv). Binary
  SQLite/large files are inspected via metadata/header only; forbidden paths
  (/mnt/nas_10tb/인우/) and secret-like files are skipped without reading contents.
- Fix 2: Never judge LIVE or orphan from filename alone. Accept optional receipt_index
  alongside parts_index and dependency_mesh. Mark LIVE_VERIFIED only when real
  caller/reverse_refs > 0 AND strict int receipt_verified_rc == 0. Mark
  CANDIDATE_ORPHAN only when coverage_complete is True AND reverse_refs == 0 AND
  caller_count == 0. Otherwise honestly mark UNKNOWN.
- Fix 3: Strict output-path allowlist lock. --out must live strictly inside an explicit
  safe staging directory (--staging-dir). Rejects '..' traversal, symlink escapes,
  canonical filenames, and overwriting existing staging files unless
  --allow-overwrite-staging is explicitly set. Atomic write uses flock + tmp + os.replace.


Rules:
- Pure Python stdlib only. Zero network calls, zero file moves, delete=0.
- 1-second rollback: LIBRARY_TAGGER_V1=0 skips tagging and exits rc=0 immediately.
"""





from __future__ import annotations


import argparse
import ast
import datetime as dt
import fcntl
import hashlib
import json
import os
import posixpath
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


VERSION = "2.2.0"
ENV_FLAG = "LIBRARY_TAGGER_V1"
DEFAULT_INDEX_MAX_LINES = 150
DEFAULT_MODULE_MAX_LINES = 300
DEFAULT_MAX_TEXT_READ_BYTES = 262_144
SQLITE_HEADER_MAGIC = b"SQLite format 3\x00"
HASH_CHUNK_BYTES = 1 << 20
MIN_COVERAGE_DAYS = 30
KST = dt.timezone(dt.timedelta(hours=9))
FULL_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_CONFLICT = object()


CODE_EXTS = {".py", ".js", ".sh"}
STATE_BINARY_EXTS = {".db", ".sqlite", ".sqlite3"}
STATE_TEXT_EXTS = {
    ".json", ".jsonl", ".md", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".txt", ".csv",
}
TARGET_EXTS = CODE_EXTS | STATE_BINARY_EXTS | STATE_TEXT_EXTS


FORBIDDEN_PATH_TOKENS = ("/mnt/nas_10tb/인우", "nas_10tb/인우")
SECRET_NAME_RE = re.compile(
    r"""(?i)(^\.env($|\.)|secret|credential|password|id_rsa|\.pem$|\.key$|\.p12$|\.pfx$|oauth_token|api_key)""",
)
CANONICAL_PROTECTED_NAMES = {
    "parts_index.json", "dependency_mesh.json", "receipt_index.json",
    "queue.db", "research.db", "tickets_wal.db",
}


ZONES: Dict[str, Dict[str, Any]] = {
    "inspection": {
        "label": "검수대(검사)", "shelf": "03_counterexample",
        "name_tokens": ("policy_gate", "qa_core", "done_exit", "done_check", "audit", "verify", "gate", "lint", "scan", "smoke", "regression", "checker", "ratchet", "watchdog", "xray", "guard", "sentinel", "bug_scan"),
        "import_tokens": ("qa_core", "policy_gate", "done_exit_hard_gate", "ast_grep_verify", "verify_audit_gate", "periodic_audit", "regression"),
        "sym_tokens": ("verify", "check_gate", "audit", "detect_", "validate_", "selftest", "is_fake", "regression", "lint_"),
    },
    "ops": {
        "label": "상황실(관제)", "shelf": "04_dependency",
        "name_tokens": ("zr_queue", "queue_board", "qb_", "supervisor", "load_gate", "dep_unlock", "core_lock", "booster", "claim", "lease", "scheduler", "timer_hub", "hygiene", "control_plane", "stale_ticket", "queue", "approve_proposals", "codepack_needed", "needed_now", "grafana", "hold_dep", "reopen", "workers_registry", "worker_status", "ghost_claim"),
        "import_tokens": ("queue_board", "qb_core", "qb_claim", "qb_split", "zr_queue", "supervisor_core", "load_gate", "dep_unlock", "core_lock"),
        "sym_tokens": ("claim", "lease", "reclaim", "unlock", "relock", "queue_counts", "board_lock", "dep_unlock", "dispatch_ticket"),
    },
    "app": {
        "label": "전시관(앱)", "shelf": "05_performance",
        "name_tokens": ("ui_bug", "app_builder", "shift", "music", "musewave", "study", "invest", "health", "opengym", "dashboard", "collab", "theme", "ui_kit", "sw-", "sw_", "widget", "render", "route"),
        "import_tokens": ("app_builder", "routes", "shift_db", "ui_bug_scan", "playwright"),
        "sym_tokens": ("render_", "playtrack", "dosearch", "build_html", "viewport", "theme_", "ui_smoke", "dom_"),
    },
    "data": {
        "label": "중앙 도서관(데이터)", "shelf": "01_research",
        "name_tokens": ("core_kit", "research_db", "research_usage", "parts_index", "dependency_mesh", "knowledge", "index", "catalog", "rollup", "backup", "restore", "nas_mirror", "restic", "seoga", "digest", "kv_state", "qlog", "lesson", "tagger", "조사지도", "pubres", "concept_network", "treasure", "readme", "manifest", "sha256_manifest", "sha256sums"),
        "import_tokens": ("core_kit", "research_db", "sqlite3", "kv_state", "qlog_hook", "parts_index", "dependency_mesh"),
        "sym_tokens": ("lookup", "fts", "build_index", "sync_index", "atomic_write", "sha256", "rollup", "restore", "tag_file"),
    },
    "comms": {
        "label": "우편실(통신)", "shelf": "04_dependency",
        "name_tokens": ("ticket_wake", "team_bus", "external_ingest", "hive", "notify", "ntfy", "telegram", "drive", "gemini_box", "inbox", "reply", "ask_", "webhook", "bus", "comm"),
        "import_tokens": ("team_bus", "ticket_wake_core", "queue_board_notify", "ntfy_core", "external_ingest_pipeline"),
        "sym_tokens": ("post_event", "send_message", "notify", "ingest", "harvest", "collect_box", "ack_", "wake_"),
    },
    "work": {
        "label": "작업실(작업코어)", "shelf": "02_code",
        "name_tokens": ("work_core", "combo_wave", "recipe_exec", "backlog_worker", "gemini_worker", "codex_worker", "agent_wake", "exec_engine", "runner", "intake", "fast_close", "stable_input_rev", "fast_close_exit"),
        "import_tokens": ("work_core", "recipe_exec_engine", "stable_input_rev", "codepack_intake_contract"),
        "sym_tokens": ("prep_decision", "work_core_run", "execute_recipe", "close_ticket", "intake_", "run_stage", "checkpoint"),
    },
    "tools": {
        "label": "공구실(지원)", "shelf": "02_code",
        "name_tokens": ("weekly_diet", "diet_", "helper", "util", "cleanup", "archive", "format", "compress", "pack", "extract", "dedup", "diff", "trim", "slim", "convert", "patch_tool"),
        "import_tokens": ("shutil", "zipfile", "tarfile", "gzip"),
        "sym_tokens": ("archive_candidate", "dedupe", "compress", "slim_", "diet_", "cleanup_"),
    },
    "router": {
        "label": "안내 데스크(라우터)", "shelf": "02_code",
        "name_tokens": ("free_llm", "free_preflight", "skill_router", "zero_script_router", "llm_proxy", "llm_router", "route_work", "preflight", "router5", "usage_recorder", "advice_recycle", "find_advice", "free_llm_helper"),
        "import_tokens": ("skill_router", "zero_script_router", "free_llm_helper", "free_preflight", "skill_usage_recorder"),
        "sym_tokens": ("route_work", "preflight", "select_model", "fallback_chain", "match_skill", "rank_skills", "dispatch_route"),
    },
}


DIR_HINT_BONUS = 5
DIR_ZONE_HINTS: Dict[str, str] = {
    "app": "app", "ui": "app",
    "data": "data", "db": "data", "knowledge": "data", "knowledge_base": "data", "investment": "data",
    "ops": "ops", "control": "ops", "control_plane": "ops",
    "router": "router",
    "quality": "inspection", "qa": "inspection", "test": "inspection", "tests": "inspection",
    "audit": "inspection", "verify": "inspection", "contract": "inspection", "contracts": "inspection",
    "comms": "comms", "mail": "comms", "notify": "comms",
    "work": "work", "tools": "tools",
}
_DIR_VERSION_RE = re.compile(r"_v\d+$")


def _directory_zone_hints(rel_path: str) -> List[Tuple[str, str]]:
    """Zone hints from canonical pack/directory names (rel_path directory segments only)."""
    hints: List[Tuple[str, str]] = []
    seen: set = set()
    for seg in rel_path.replace("\\", "/").split("/")[:-1]:
        norm = _DIR_VERSION_RE.sub("", seg.lower()).strip("._-")
        if not norm:
            continue
        zone = DIR_ZONE_HINTS.get(norm)
        if zone is None and (norm.endswith("_contracts") or norm.endswith("_contract")):
            zone = DIR_ZONE_HINTS.get("contract")
        if zone and zone in ZONES and zone not in seen:
            seen.add(zone)
            hints.append((zone, f"dir:{seg}"))
    return hints


JS_IMPORT_RE = re.compile(r"""(?:import\s+.*?\s+from\s+|require\s*\()\s*['"]([^'"]+)['"]""")
JS_FUNC_RE = re.compile(r"""\bfunction\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(""")
SH_SOURCE_RE = re.compile(r"""(?:^|\s)(?:source|\.)\s+([^\s;|&]+)""")
SH_FUNC_RE = re.compile(r"""^\s*([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{""", re.M)




def _env_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1").strip() != "0"




def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()




def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _contains_forbidden(path_like: Any) -> bool:
    if path_like is None:
        return False
    s = _nfc(str(path_like)).replace("\\", "/")
    return any(tok in s for tok in FORBIDDEN_PATH_TOKENS)


def _is_forbidden_or_secret(path: Path, resolved: Optional[str] = None) -> Optional[str]:
    raw = str(path).replace("\\", "/")
    real = resolved if resolved is not None else os.path.realpath(str(path))
    if _contains_forbidden(raw) or _contains_forbidden(real):
        return "FORBIDDEN_PATH"
    if SECRET_NAME_RE.search(path.name) or (real and SECRET_NAME_RE.search(os.path.basename(real))):
        return "SECRET_PATTERN_NAME"
    return None


def _strict_int_zero(val: Any) -> bool:
    return type(val) is int and val == 0


def _inside_root(real_path: str, root_resolved: Path) -> bool:
    try:
        Path(real_path).relative_to(root_resolved)
        return True
    except (ValueError, OSError):
        return False



def _sha256_file_stream(path: Path, chunk_size: int = HASH_CHUNK_BYTES) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(chunk_size)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


def _read_file_safe(path: Path, max_text_bytes: int) -> Tuple[Optional[str], int, str, str, bool]:
    """Return (text, line_count, full_sha256, sha_scope, truncated_read).

    The SHA-256 is ALWAYS over the complete file (streamed) so a change past the
    text-read cap or in the binary tail still changes the digest.
    """
    ext = path.suffix.lower()
    size = path.stat().st_size
    sha_hex = _sha256_file_stream(path)
    if ext in STATE_BINARY_EXTS:
        with open(path, "rb") as f:
            head = f.read(16)
        return None, 0, sha_hex, "full_stream", size > 16
    if size > max_text_bytes:
        with open(path, "rb") as f:
            chunk = f.read(max_text_bytes)
        text = chunk.decode("utf-8", errors="replace")
        return text, len(text.splitlines()), sha_hex, "full_stream", True
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    return text, len(text.splitlines()), sha_hex, "full_stream", False



def _extract_signals(path: Path, text: Optional[str]) -> Tuple[List[str], List[str], str]:
    ext = path.suffix.lower()
    imports: List[str] = []
    symbols: List[str] = []
    if ext in STATE_BINARY_EXTS:
        return imports, symbols, "BINARY_HEADER_ONLY"
    if text is None:
        return imports, symbols, "SKIPPED"
    if ext == ".py":
        try:
            tree = ast.parse(text, filename=str(path))
        except SyntaxError:
            return imports, symbols, "SYNTAX_ERROR"
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(alias.name.lower())
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.append(node.module.lower())
                for alias in node.names:
                    imports.append(alias.name.lower())
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                symbols.append(node.name.lower())
        return imports, symbols, "AST_OK"
    if ext == ".js":
        return [m.lower() for m in JS_IMPORT_RE.findall(text)], [m.lower() for m in JS_FUNC_RE.findall(text)], "REGEX_OK"
    if ext == ".sh":
        return [m.lower() for m in SH_SOURCE_RE.findall(text)], [m.lower() for m in SH_FUNC_RE.findall(text)], "REGEX_OK"
    return imports, symbols, "STATE_META_OK"




def _load_json_safe(path: Optional[Path]) -> Dict[str, Any]:
    if not path or not path.exists():
        return {}
    try:
        real = os.path.realpath(str(path))
        if _contains_forbidden(path) or _contains_forbidden(real):
            return {}
        data = json.loads(Path(real).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _normalize_rel_key(key: Any, root_resolved: Optional[Path] = None) -> Optional[str]:
    """Canonical POSIX relative path for an index key; None if it cannot bind to --root.

    Absolute keys under --root become relative; traversal keys and absolute keys outside
    --root are rejected. A key is never reduced to a bare basename fallback.
    """
    if not isinstance(key, str):
        return None
    raw = _nfc(key).strip().replace("\\", "/")
    if not raw:
        return None
    if raw.startswith("/"):
        if root_resolved is None:
            return None
        root_s = _nfc(str(root_resolved)).replace("\\", "/").rstrip("/")
        if raw == root_s or not raw.startswith(root_s + "/"):
            return None
        raw = raw[len(root_s) + 1:]
    while raw.startswith("./"):
        raw = raw[2:]
    norm = posixpath.normpath(raw)
    if norm in ("", ".", "..") or norm.startswith("../") or norm.startswith("/"):
        return None
    return norm


def _normalize_rel_map(raw: Any, root_resolved: Optional[Path]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        nk = _normalize_rel_key(k, root_resolved)
        if nk is None:
            continue
        out[nk] = _CONFLICT if nk in out else v
    return out


def _norm_epoch(value: Any) -> Optional[int]:
    if type(value) is int:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _first_epoch(*sources: Any) -> Optional[int]:
    found = []
    for src in sources:
        if isinstance(src, dict):
            for key in ("lease_epoch", "current_lease_epoch"):
                if key in src:
                    e = _norm_epoch(src.get(key))
                    if e is not None:
                        found.append(e)
    if not found:
        return None
    if len(set(found)) != 1:
        return None  # conflicting epochs across indexes -> fail closed
    return found[0]


def _parse_when(value: Any) -> Optional[dt.datetime]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if value <= 0:
            return None
        try:
            secs = float(value) / 1000.0 if value >= 1e12 else float(value)
            return dt.datetime.fromtimestamp(secs, KST)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
        if d.tzinfo is None:
            d = d.replace(tzinfo=KST)
        return d.astimezone(KST)
    return None


def _date_key(value: Any) -> Optional[str]:
    d = _parse_when(value)
    return d.date().isoformat() if d else None


_NUM_DAY_KEYS = ("coverage_days", "observation_days", "observed_days")
_DATE_LIST_KEYS = ("coverage_dates", "observed_dates", "observation_dates", "covered_dates")
_START_KEYS = ("coverage_started_at", "observation_started_at", "coverage_start", "observed_from", "first_observed_at")
_END_KEYS = ("coverage_ended_at", "observation_ended_at", "coverage_end", "observed_to", "last_observed_at", "observed_at", "generated_at")


def _coverage_evidence(dep_mesh: Dict[str, Any]) -> Dict[str, Any]:
    dep = dep_mesh if isinstance(dep_mesh, dict) else {}
    cov = dep.get("coverage") if isinstance(dep.get("coverage"), dict) else {}
    complete_flags: List[bool] = []
    if "coverage_complete" in dep:
        complete_flags.append(dep.get("coverage_complete") is True)
    if "complete" in cov:
        complete_flags.append(cov.get("complete") is True)
    if "coverage_complete" in cov:
        complete_flags.append(cov.get("coverage_complete") is True)
    complete = bool(complete_flags) and all(complete_flags)
    votes: List[Tuple[float, str]] = []
    for src_name, src in (("dep_mesh", dep), ("dep_mesh.coverage", cov)):
        num_keys = _NUM_DAY_KEYS + (("days",) if src is cov else ())
        for key in num_keys:
            if key in src:
                v = src.get(key)
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0:
                    votes.append((float(v), f"{src_name}.{key}"))
                else:
                    votes.append((0.0, f"{src_name}.{key}:invalid"))
        list_keys = _DATE_LIST_KEYS + (("dates",) if src is cov else ())
        for key in list_keys:
            if key in src:
                vals = src.get(key)
                if isinstance(vals, list):
                    days = {_date_key(x) for x in vals}
                    days.discard(None)
                    votes.append((float(len(days)), f"{src_name}.{key}:distinct_days"))
                else:
                    votes.append((0.0, f"{src_name}.{key}:invalid"))
        start_val = next((src[k] for k in _START_KEYS if k in src and src[k] is not None), None)
        if start_val is not None:
            end_val = next((src[k] for k in _END_KEYS if k in src and src[k] is not None), None)
            if end_val is None:
                end_val = dep.get("observed_at") or dep.get("generated_at")
            sdt, edt = _parse_when(start_val), _parse_when(end_val)
            if sdt is not None and edt is not None:
                delta = (edt - sdt).total_seconds()
                votes.append((float(int(delta // 86400)) if delta >= 0 else 0.0, f"{src_name}.start_end_span"))
            else:
                votes.append((0.0, f"{src_name}.start_end:invalid"))
    if votes:
        days, source = min(votes, key=lambda x: (x[0], x[1]))
        sources = ";".join(sorted({v[1] for v in votes}))
    else:
        days, source, sources = None, None, ""
    return {
        "coverage_complete": bool(complete),
        "coverage_days": days,
        "coverage_source": source,
        "coverage_sources": sources,
        "coverage_meets_min": (days is not None and days >= MIN_COVERAGE_DAYS),
        "min_coverage_days": MIN_COVERAGE_DAYS,
    }


_RECEIPT_SHA_KEYS = ("sha256", "file_sha256", "target_sha256", "target_hash", "sha")
_RECEIPT_TIME_KEYS = ("verified_at", "receipt_verified_at", "verified_ts", "ts", "timestamp")
_RECEIPT_VERIFIER_KEYS = ("verifier", "verified_by", "who", "actor", "agent", "source", "by")


def _prepare_indices(root: Path, parts_index: Dict[str, Any], dep_mesh: Dict[str, Any], receipt_index: Dict[str, Any]) -> Dict[str, Any]:
    root_res = root.resolve(strict=False)
    parts_raw = parts_index.get("parts") if isinstance(parts_index.get("parts"), dict) else parts_index
    receipt_raw = receipt_index.get("receipts") if isinstance(receipt_index.get("receipts"), dict) else receipt_index
    rev_raw = dep_mesh.get("reverse_refs") if isinstance(dep_mesh.get("reverse_refs"), dict) else {}
    return {
        "root_res": root_res,
        "parts": _normalize_rel_map(parts_raw, root_res),
        "reverse_refs": _normalize_rel_map(rev_raw, root_res),
        "receipts": _normalize_rel_map(receipt_raw, root_res),
        "current_epoch": _first_epoch(receipt_index, dep_mesh, parts_index),
        "coverage": _coverage_evidence(dep_mesh if isinstance(dep_mesh, dict) else {}),
    }


def _receipt_sha_value(entry: Dict[str, Any], rel: str, root_res: Path) -> Tuple[Optional[str], Optional[str]]:
    for key in _RECEIPT_SHA_KEYS:
        if key in entry and entry.get(key) is not None:
            v = entry.get(key)
            return (v.strip() if isinstance(v, str) else None), key
    th = entry.get("target_hashes")
    if isinstance(th, dict):
        nm = _normalize_rel_map(th, root_res)
        v = nm.get(rel)
        return (v.strip() if isinstance(v, str) else None), "target_hashes"
    return None, None


def _validate_receipt(entry: Any, rel: str, current_sha: str, current_epoch: Optional[int], root_res: Path) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "present": isinstance(entry, dict), "valid": False, "reject_reasons": [],
        "receipt_verified_rc": None, "receipt_sha256": None, "receipt_sha_field": None,
        "sha_match": None, "lease_epoch": None, "current_lease_epoch": current_epoch,
        "epoch_match": None, "receipt_verified_at": None, "verifier": None,
    }
    if not isinstance(entry, dict):
        out["reject_reasons"].append("receipt_missing")
        return out
    rc = entry.get("receipt_verified_rc")
    out["receipt_verified_rc"] = rc if type(rc) in (int, bool) else None
    if not _strict_int_zero(rc):
        out["reject_reasons"].append("rc_not_strict_int_zero")
    sha_val, sha_field = _receipt_sha_value(entry, rel, root_res)
    out["receipt_sha256"] = sha_val
    out["receipt_sha_field"] = sha_field
    if sha_val is None:
        out["sha_match"] = False
        out["reject_reasons"].append("receipt_sha_missing")
    elif not FULL_SHA256_RE.match(sha_val.lower()):
        out["sha_match"] = False
        out["reject_reasons"].append("receipt_sha_not_full64")
    else:
        out["sha_match"] = (sha_val.lower() == current_sha.lower())
        if not out["sha_match"]:
            out["reject_reasons"].append("receipt_sha_mismatch_stale")
    re_epoch = _norm_epoch(entry.get("lease_epoch"))
    out["lease_epoch"] = re_epoch
    if re_epoch is None:
        out["epoch_match"] = False
        out["reject_reasons"].append("receipt_lease_epoch_missing")
    elif current_epoch is None:
        out["epoch_match"] = False
        out["reject_reasons"].append("current_lease_epoch_missing")
    elif re_epoch != current_epoch:
        out["epoch_match"] = False
        out["reject_reasons"].append("receipt_lease_epoch_stale")
    else:
        out["epoch_match"] = True
    raw_time = next((entry[k] for k in _RECEIPT_TIME_KEYS if k in entry and entry[k] is not None), None)
    when = _parse_when(raw_time)
    if when is None:
        out["reject_reasons"].append("receipt_verified_at_missing_or_invalid")
    else:
        out["receipt_verified_at"] = when.isoformat(timespec="seconds")
    raw_verifier = next((entry[k] for k in _RECEIPT_VERIFIER_KEYS if k in entry and entry[k] is not None), None)
    if isinstance(raw_verifier, str) and raw_verifier.strip():
        out["verifier"] = raw_verifier.strip()
    else:
        out["reject_reasons"].append("receipt_verifier_missing")
    out["valid"] = not out["reject_reasons"]
    return out


def _extract_evidence(rel: str, prepared: Dict[str, Any], current_sha: str) -> Dict[str, Any]:
    part_entry = prepared["parts"].get(rel)
    if part_entry is _CONFLICT:
        part_entry = None
    caller_count = part_entry.get("caller_count") if isinstance(part_entry, dict) and type(part_entry.get("caller_count")) is int else None
    raw_ref = prepared["reverse_refs"].get(rel)
    if raw_ref is _CONFLICT:
        raw_ref = None
    reverse_refs = raw_ref if type(raw_ref) is int else (len(raw_ref) if isinstance(raw_ref, list) else None)
    rec_entry = prepared["receipts"].get(rel)
    if rec_entry is _CONFLICT:
        rec_entry = None
    receipt = _validate_receipt(rec_entry, rel, current_sha, prepared.get("current_epoch"), prepared["root_res"])
    ev: Dict[str, Any] = {
        "caller_count": caller_count,
        "reverse_refs": reverse_refs,
        "receipt_verified_rc": receipt["receipt_verified_rc"],
        "receipt_valid": receipt["valid"],
        "receipt_reject_reasons": receipt["reject_reasons"],
        "receipt_sha256": receipt["receipt_sha256"],
        "receipt_sha_field": receipt["receipt_sha_field"],
        "sha_match": receipt["sha_match"],
        "lease_epoch": receipt["lease_epoch"],
        "current_lease_epoch": receipt["current_lease_epoch"],
        "epoch_match": receipt["epoch_match"],
        "receipt_verified_at": receipt["receipt_verified_at"],
        "verifier": receipt["verifier"],
    }
    ev.update(dict(prepared.get("coverage") or {}))
    return ev


def _evaluate_status(rel_path: str, ev: Dict[str, Any]) -> Tuple[str, str]:
    low = rel_path.lower()
    name = Path(rel_path).name.lower()
    if "_archive/" in low or "/archive/" in low or name.endswith(".bak"):
        return "legacy", "explicit_archive_path"
    callers, rev_refs = ev.get("caller_count"), ev.get("reverse_refs")
    has_ref = (type(callers) is int and callers > 0) or (type(rev_refs) is int and rev_refs > 0)
    if has_ref and ev.get("receipt_valid") is True:
        return "LIVE_VERIFIED", "ref_gt0_and_valid_bound_receipt"
    if (
        ev.get("coverage_complete") is True
        and ev.get("coverage_meets_min") is True
        and type(rev_refs) is int and rev_refs == 0
        and type(callers) is int and callers == 0
    ):
        return "CANDIDATE_ORPHAN", f"complete_coverage_ge{MIN_COVERAGE_DAYS}d_zero_refs"
    if has_ref:
        return "UNKNOWN", "ref_gt0_but_receipt_not_valid"
    if ev.get("coverage_complete") is True and not ev.get("coverage_meets_min"):
        return "UNKNOWN", f"coverage_days_below_{MIN_COVERAGE_DAYS}d"
    return "UNKNOWN", "insufficient_ref_or_receipt_evidence"



def _infer_role(rel_path: str, line_count: int, ext: str, index_max: int, mod_max: int, status: str) -> str:
    low = rel_path.lower()
    name = Path(rel_path).name.lower()
    if status == "legacy":
        return "legacy"
    if status == "CANDIDATE_ORPHAN":
        return "orphan"
    if "test_" in name or name.endswith("_test.py") or "/tests/" in low or "selftest" in name:
        return "test"
    if ext in STATE_BINARY_EXTS:
        return "state_db"
    if ext in STATE_TEXT_EXTS:
        return "index_card" if ("index" in name and line_count <= index_max) else "state_file"
    if "index" in name and line_count <= index_max:
        return "index_card"
    return "monolith" if line_count > mod_max else "satellite"




def _infer_shelf(domain: str, rel_path: str, symbols: List[str]) -> str:
    low = rel_path.lower()
    if any(k in low for k in ("regression", "lesson", "counterexample", "반례", "교훈")):
        return "03_counterexample"
    if any(k in low for k in ("dependency", "dep_mesh", "parts_index", "의존")):
        return "04_dependency"
    if any(k in low for k in ("metric", "scorecard", "perf", "throughput", "성과")):
        return "05_performance"
    if any(k in low for k in ("조사지도", "research", "index_로컬", "catalog")):
        return "01_research"
    if domain in ZONES:
        return ZONES[domain]["shelf"]
    if any("verify" in s or "regression" in s for s in symbols):
        return "03_counterexample"
    return "UNKNOWN"




def _guard_input_file(path: Path, root_resolved: Path) -> str:
    """Validate an input file: no input (symlink OR parent-dir symlink) may escape --root."""
    was_symlink = path.is_symlink()
    real = os.path.realpath(str(path))
    if was_symlink:
        if _contains_forbidden(real) or not _inside_root(real, root_resolved):
            raise ValueError(f"SYMLINK_ESCAPE_REJECTED: {path} -> {real}")
    if _contains_forbidden(path) or _contains_forbidden(real):
        raise ValueError(f"FORBIDDEN_PATH_REJECTED: {path}")
    if not _inside_root(real, root_resolved):
        raise ValueError(f"OUTSIDE_ROOT_REJECTED: {path} -> {real}")
    if not os.path.isfile(real):
        raise ValueError(f"INPUT_NOT_FILE_REJECTED: {path}")
    return real


def classify_file(path: Path, root: Path, *, parts_index: Optional[Dict[str, Any]] = None, dep_mesh: Optional[Dict[str, Any]] = None, receipt_index: Optional[Dict[str, Any]] = None, index_max_lines: int = DEFAULT_INDEX_MAX_LINES, module_max_lines: int = DEFAULT_MODULE_MAX_LINES, max_text_read_bytes: int = DEFAULT_MAX_TEXT_READ_BYTES, min_score: int = 3, min_margin: int = 1, _prepared: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    root_res = root.resolve(strict=False)
    _guard_input_file(path, root_res)
    parts_index, dep_mesh, receipt_index = parts_index or {}, dep_mesh or {}, receipt_index or {}
    prepared = _prepared if _prepared is not None else _prepare_indices(root, parts_index, dep_mesh, receipt_index)
    rel = path.relative_to(root).as_posix()
    ext = path.suffix.lower()
    st = path.stat()
    text, line_count, sha_hex, sha_scope, truncated = _read_file_safe(path, max_text_read_bytes)
    imports, symbols, parse_status = _extract_signals(path, text)
    stem_low, rel_low = path.stem.lower(), rel.lower()
    scores: Dict[str, int] = {}
    reasons: Dict[str, List[str]] = {}
    for zone, spec in ZONES.items():
        s, rs = 0, []
        for tok in spec["name_tokens"]:
            if tok in stem_low:
                s += 4; rs.append(f"name:{tok}")
            elif tok in rel_low:
                s += 2; rs.append(f"path:{tok}")
        for tok in spec["import_tokens"]:
            if any(tok in imp for imp in imports):
                s += 3; rs.append(f"imp:{tok}")
        for tok in spec["sym_tokens"]:
            if any(tok in sym for sym in symbols):
                s += 2; rs.append(f"sym:{tok}")
        if s > 0:
            scores[zone], reasons[zone] = s, rs[:4]
    dir_hints = _directory_zone_hints(rel)
    for z, r in dir_hints:
        scores[z] = scores.get(z, 0) + DIR_HINT_BONUS
        reasons.setdefault(z, []).append(r)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    is_test_file = (
        rel_low.startswith("tests/") or "/tests/" in rel_low
        or stem_low.startswith("test_") or stem_low.endswith("_test")
    )
    if is_test_file:
        domain, confidence = "inspection", "high"
        top_score = max(scores.get("inspection", 0), 1)
        why = (["test:test_file"] + [x for x in reasons.get("inspection", []) if x])[:4]
    elif not ranked:
        domain, confidence, top_score, why = "UNKNOWN", "none", 0, ["no_signal"]
    else:
        top_zone, top_score = ranked[0]
        second_score = ranked[1][1] if len(ranked) > 1 else 0
        if top_score < min_score or (top_score - second_score) < min_margin:
            domain, confidence = "UNKNOWN", "ambiguous"
            why = [f"tie:{top_zone}={top_score}/{ranked[1][0]}={second_score}" if len(ranked) > 1 else f"weak:{top_zone}={top_score}"]
        else:
            domain = top_zone
            confidence = "high" if (top_score - second_score) >= 3 else "medium"
            why = reasons[top_zone]
    ev = _extract_evidence(rel, prepared, sha_hex)
    status, status_reason = _evaluate_status(rel, ev)
    role = _infer_role(rel, line_count, ext, index_max_lines, module_max_lines, status)
    map_shelf = _infer_shelf(domain, rel, symbols)
    limit = index_max_lines if "index" in stem_low else module_max_lines
    return {
        "path": rel, "ext": ext, "kind": "code" if ext in CODE_EXTS else "state",
        "lines": line_count, "bytes": st.st_size, "sha256": sha_hex,
        "sha_scope": sha_scope, "truncated_read": truncated, "parse_status": parse_status,
        "domain": domain, "domain_label": ZONES[domain]["label"] if domain in ZONES else "미분류(UNKNOWN)",
        "map_shelf": map_shelf, "role": role, "status": status, "status_reason": status_reason,
        "evidence": ev, "score": top_score, "confidence": confidence, "reasons": why,
        "line_limit": limit, "over_limit": (ext not in STATE_BINARY_EXTS) and (line_count > limit),
    }



def validate_out_path(out_path: Path, staging_dir: Path, *, allow_overwrite_staging: bool = False) -> Path:
    if ".." in out_path.parts:
        raise ValueError("PATH_TRAVERSAL_REJECTED: '..' segment is forbidden in --out")
    staging_resolved = staging_dir.resolve(strict=False)
    out_resolved = out_path.resolve(strict=False)
    if out_resolved == staging_resolved:
        raise ValueError("OUT_INVALID: --out must be a file inside --staging-dir")
    try:
        out_resolved.relative_to(staging_resolved)
    except ValueError as exc:
        raise ValueError(f"OUT_OUTSIDE_STAGING_REJECTED: {out_resolved} escapes {staging_resolved}") from exc
    if _contains_forbidden(out_path) or _contains_forbidden(out_resolved):
        raise ValueError(f"FORBIDDEN_PATH_REJECTED: {out_resolved}")
    if out_resolved.name.lower() in CANONICAL_PROTECTED_NAMES:
        raise ValueError(f"CANONICAL_OVERWRITE_REJECTED: {out_resolved.name} is protected")
    if out_resolved.exists() and not allow_overwrite_staging:
        raise ValueError(f"OVERWRITE_BLOCKED: {out_resolved} exists; pass --allow-overwrite-staging")
    return out_resolved



def atomic_write_json(target: Path, payload: Dict[str, Any], *, staging_dir: Path, allow_overwrite_staging: bool = False) -> Path:
    safe_target = validate_out_path(target, staging_dir, allow_overwrite_staging=allow_overwrite_staging)
    safe_target.parent.mkdir(parents=True, exist_ok=True)
    lock_path = safe_target.with_suffix(safe_target.suffix + ".lock")
    data = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        fd, tmp_name = tempfile.mkstemp(prefix=".tagger_", suffix=".tmp", dir=str(safe_target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tf:
                tf.write(data); tf.flush(); os.fsync(tf.fileno())
            os.replace(tmp_name, safe_target)
        finally:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    return safe_target




def _iter_input_files(root: Path, root_resolved: Path) -> Tuple[List[Path], List[Dict[str, str]]]:
    """Walk root without following directory symlinks; record any symlinked dir in skipped."""
    files: List[Path] = []
    skipped: List[Dict[str, str]] = []
    skip_dirs = {"__pycache__", ".git", "node_modules", ".staging_tagger"}
    for dirpath, dirnames, filenames in os.walk(str(root), topdown=True, followlinks=False):
        dp = Path(dirpath)
        keep = []
        for d in sorted(dirnames):
            if d in skip_dirs:
                continue
            full = dp / d
            if full.is_symlink():
                rel = full.relative_to(root).as_posix()
                real = os.path.realpath(str(full))
                reason = "SYMLINK_ESCAPE" if (_contains_forbidden(real) or not _inside_root(real, root_resolved)) else "SYMLINK_DIR_SKIPPED"
                skipped.append({"path": rel, "reason": reason})
                continue
            keep.append(d)
        dirnames[:] = keep
        for fn in sorted(filenames):
            files.append(dp / fn)
    return files, skipped


def build_manifest(root: Path, *, parts_index_path: Optional[Path] = None, dep_mesh_path: Optional[Path] = None, receipt_index_path: Optional[Path] = None, index_max_lines: int = DEFAULT_INDEX_MAX_LINES, module_max_lines: int = DEFAULT_MODULE_MAX_LINES, max_text_read_bytes: int = DEFAULT_MAX_TEXT_READ_BYTES) -> Dict[str, Any]:
    root_res = root.resolve(strict=False)
    if _contains_forbidden(root) or _contains_forbidden(root_res):
        raise ValueError(f"FORBIDDEN_ROOT_REJECTED: {root}")
    parts_index, dep_mesh, receipt_index = _load_json_safe(parts_index_path), _load_json_safe(dep_mesh_path), _load_json_safe(receipt_index_path)
    prepared = _prepare_indices(root, parts_index, dep_mesh, receipt_index)
    entries, skipped_sensitive = [], []
    candidate_files, walk_skipped = _iter_input_files(root, root_res)
    skipped_sensitive.extend(walk_skipped)
    for p in candidate_files:
        rel = p.relative_to(root).as_posix()
        real = os.path.realpath(str(p))
        if p.is_symlink():
            if _contains_forbidden(real) or not _inside_root(real, root_res):
                skipped_sensitive.append({"path": rel, "reason": "SYMLINK_ESCAPE"})
                continue
            if not os.path.isfile(real):
                skipped_sensitive.append({"path": rel, "reason": "SYMLINK_BROKEN"})
                continue
            blocked = _is_forbidden_or_secret(p, resolved=real)
            if blocked:
                skipped_sensitive.append({"path": rel, "reason": blocked})
                continue
        else:
            if not os.path.isfile(real):
                continue
            if not _inside_root(real, root_res):
                skipped_sensitive.append({"path": rel, "reason": "OUTSIDE_ROOT_SKIPPED"})
                continue
            blocked = _is_forbidden_or_secret(p, resolved=real)
            if blocked:
                skipped_sensitive.append({"path": rel, "reason": blocked})
                continue
        if p.suffix.lower() not in TARGET_EXTS:
            continue
        entries.append(classify_file(p, root, parts_index=parts_index, dep_mesh=dep_mesh, receipt_index=receipt_index, index_max_lines=index_max_lines, module_max_lines=module_max_lines, max_text_read_bytes=max_text_read_bytes, _prepared=prepared))
    zone_counts = Counter(e["domain"] for e in entries)
    shelf_counts = Counter(e["map_shelf"] for e in entries)
    status_counts = Counter(e["status"] for e in entries)
    kind_counts = Counter(e["kind"] for e in entries)
    over_limit_files = sorted([{"path": e["path"], "lines": e["lines"], "limit": e["line_limit"], "domain": e["domain"]} for e in entries if e["over_limit"]], key=lambda x: -x["lines"])
    return {
        "schema_version": "CENTRAL_LIBRARY_8ZONE_V2", "tool_version": VERSION,
        "generated_at": dt.datetime.now(KST).isoformat(timespec="seconds"),
        "mode": "READ_ONLY_TAG_ONLY", "delete_count": 0, "move_count": 0, "env_rollback": f"{ENV_FLAG}=0",
        "receipt_policy": {"sha256": "full64_required", "lease_epoch": "required_match", "verified_at": "required", "verifier": "required"},
        "coverage_policy": {"min_days": MIN_COVERAGE_DAYS},
        "limits": {"index_max_lines": index_max_lines, "module_max_lines": module_max_lines, "max_text_read_bytes": max_text_read_bytes},
        "summary": {
            "total_files": len(entries), "code_files": kind_counts.get("code", 0), "state_files": kind_counts.get("state", 0),
            "skipped_sensitive_count": len(skipped_sensitive), "unknown_domain_count": zone_counts.get("UNKNOWN", 0),
            "over_limit_count": len(over_limit_files), "zone_counts": dict(sorted(zone_counts.items())),
            "shelf_counts": dict(sorted(shelf_counts.items())), "status_counts": dict(sorted(status_counts.items())),
        },
        "skipped": skipped_sensitive,
        "over_limit_top20": over_limit_files[:20],
        "delta_4fields": {e["path"]: {"domain": e["domain"], "map_shelf": e["map_shelf"], "role": e["role"], "status": e["status"]} for e in entries},
        "files": entries,
    }



def _selftest() -> int:
    passed = 0

    def check(cond: bool, label: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"SELFTEST_FAIL: {label}")
        passed += 1

    with tempfile.TemporaryDirectory(prefix="lib8zone_v21_test_") as td:
        base = Path(td)
        root, staging, outside = base / "workspace", base / "staging", base / "outside"
        root.mkdir(); staging.mkdir(); outside.mkdir()
        fixtures = {
            "policy_gate.py": "import qa_core\ndef validate_gate():\n    return True\n",
            "zr_queue.py": "import load_gate\ndef claim_ticket():\n    return True\n",
            "ui_bug_scan.js": "import './theme.js';\nfunction render_card(){}\n",
            "core_kit.py": "import sqlite3\ndef lookup_fts():\n    return []\n",
            "team_bus.py": "def post_event():\n    return True\n",
            "work_core.py": "import recipe_exec_engine\ndef close_ticket():\n    return True\n",
            "weekly_diet_0tok.sh": "#!/usr/bin/env bash\narchive_candidate() {\n  echo ok\n}\n",
            "free_preflight.py": "import skill_router\ndef preflight_check():\n    return True\n",
            "mystery_42.py": "def foo(x):\n    return x + 1\n",
            "dead_zero.py": "def noop():\n    return None\n",
            "regression_cases.json": '{"cases": []}\n',
            "regression_checks.jsonl": '{"ok": true}\n',
            "lessons_work_core.md": "# lessons\n" * 20,
            "config.yaml": "mode: observe\n",
            "settings.toml": "[library]\nmax_lines = 300\n",
            "notes.txt": "hello\n",
            "metrics.csv": "k,v\n1,2\n",
            ".env": "SECRET_DO_NOT_READ=1\n",
            "oauth_token.json": '{"token": "never_read"}\n',
            "pkg_a/dup.py": "import qa_core\ndef validate_gate():\n    return True\n",
            "pkg_b/dup.py": "def other():\n    return 1\n",
        }
        for rel, body in fixtures.items():
            fp = root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(body, encoding="utf-8")
        # v2.2.0 accuracy fixtures: recent-intake folder hints, test files, new tokens
        extra_fixtures = {
            "tests/test_brake_probe_cli_slot2.py": "def probe():\n    return 1\n",
            "zr_modules/workers_registry.py": "def resolve_worker_id(name):\n    return name\n",
            "zr_modules/pubres_quality_ops_v1.py": "def lookup_quality():\n    return True\n",
            "investment/source_path_normalizer.py": "def normalize_source_path(p):\n    return p\n",
            "zr_modules/hold_dep_reopen.py": "def reopen_hold():\n    return True\n",
            "zr_modules/fast_close_exit.py": "def fast_close_exit():\n    return True\n",
            "grafana_push.py": "def push():\n    return True\n",
            "ticket_bug_scan.py": "def bug_scan():\n    return []\n",
            "zr_modules/ghost_claim_guard.py": "def ghost_claim():\n    return True\n",
            "worker_status_watcher.py": "def watch():\n    return True\n",
            "codepack_needed_now_30l.py": "def needed_now():\n    return []\n",
            "auto_approve_proposals.state.json": '{"count": 0}\n',
            "free_llm_helper.py": "def route():\n    return None\n",
            "keyring_contracts_v1/ELIGIBILITY_CONTRACT_V1/eligibility_contract.py": "def evaluate():\n    return True\n",
            "keyring_contracts_v1/ELIGIBILITY_CONTRACT_V1/README.md": "# eligibility\n",
            "public_research_v1/APP_V1/README.md": "# app\n",
            "public_research_v1/APP_V1/test_asset_contract.py": "def test_ok():\n    return True\n",
            "public_research_v1/OPS_V1/ticket_candidate.json": '{"title": "t"}\n',
            "public_research_v1/DATA_V1/manifest.json": '{"v": 1}\n',
            "public_research_v1/ROUTER_V1/test_strict_json.py": "def test_ok():\n    return True\n",
            "public_research_v1/QUALITY_V1/README.md": "# quality\n",
        }
        for rel, body in extra_fixtures.items():
            fp = root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(body, encoding="utf-8")
        (root / "research_sample.db").write_bytes(SQLITE_HEADER_MAGIC + b"\x00" * 128)
        fdir = root / "mnt/nas_10tb/인우"
        fdir.mkdir(parents=True)
        (fdir / "private.txt").write_text("do not read\n", encoding="utf-8")
        big = root / "big_notes.txt"
        big.write_text("a" * (DEFAULT_MAX_TEXT_READ_BYTES + 4096), encoding="utf-8")
        sha_big_before = hashlib.sha256(big.read_bytes()).hexdigest()
        sha = {rel: hashlib.sha256((root / rel).read_bytes()).hexdigest() for rel in ("policy_gate.py", "zr_queue.py", "pkg_a/dup.py")}
        now_iso = "2026-12-28T10:00:00+09:00"
        parts_p = staging / "parts_index_in.json"
        parts_p.write_text(json.dumps({"parts": {
            "policy_gate.py": {"caller_count": 3},
            "zr_queue.py": {"caller_count": 2},
            "dead_zero.py": {"caller_count": 0},
            "pkg_a/dup.py": {"caller_count": 3},
        }}), encoding="utf-8")
        mesh_p = staging / "dep_mesh_in.json"
        mesh_p.write_text(json.dumps({
            "lease_epoch": 7,
            "coverage_complete": True,
            "coverage_days": 30,
            "reverse_refs": {
                "policy_gate.py": ["work_core.py"],
                "zr_queue.py": ["supervisor_core.py"],
                "dead_zero.py": 0,
                "pkg_a/dup.py": ["pkg_b/dup.py"],
            },
        }), encoding="utf-8")
        receipt_ok = {
            "receipt_verified_rc": 0, "sha256": None, "lease_epoch": 7,
            "verified_at": now_iso, "verifier": "codex_verifier_01",
        }
        rec_p = staging / "receipt_index_in.json"
        rec_p.write_text(json.dumps({"lease_epoch": 7, "receipts": {
            "policy_gate.py": dict(receipt_ok, sha256=sha["policy_gate.py"]),
            "zr_queue.py": dict(receipt_ok, sha256=sha["zr_queue.py"], receipt_verified_rc=False),
            "pkg_a/dup.py": dict(receipt_ok, sha256=sha["pkg_a/dup.py"]),
        }}), encoding="utf-8")

        m = build_manifest(root, parts_index_path=parts_p, dep_mesh_path=mesh_p, receipt_index_path=rec_p)
        bp = {e["path"]: e for e in m["files"]}
        # --- v2.2.0 accuracy: directory zone hints, test files, recent-intake tokens ---
        check(bp["zr_modules/workers_registry.py"]["domain"] == "ops", "v22_workers_registry_ops")
        check(bp["zr_modules/pubres_quality_ops_v1.py"]["domain"] == "data", "v22_pubres_data")
        check(bp["investment/source_path_normalizer.py"]["domain"] == "data", "v22_investment_dir_data")
        check(bp["zr_modules/hold_dep_reopen.py"]["domain"] == "ops", "v22_hold_dep_ops")
        check(bp["zr_modules/fast_close_exit.py"]["domain"] == "work", "v22_fast_close_work")
        check(bp["grafana_push.py"]["domain"] == "ops", "v22_grafana_ops")
        check(bp["ticket_bug_scan.py"]["domain"] == "inspection", "v22_bug_scan_inspection")
        check(bp["zr_modules/ghost_claim_guard.py"]["domain"] == "ops", "v22_ghost_claim_ops")
        check(bp["worker_status_watcher.py"]["domain"] == "ops", "v22_worker_status_ops")
        check(bp["codepack_needed_now_30l.py"]["domain"] == "ops", "v22_codepack_needed_ops")
        check(bp["auto_approve_proposals.state.json"]["domain"] == "ops", "v22_approve_proposals_ops")
        check(bp["free_llm_helper.py"]["domain"] == "router", "v22_free_llm_helper_router")
        check(bp["tests/test_brake_probe_cli_slot2.py"]["domain"] == "inspection", "v22_test_file_inspection")
        check(bp["keyring_contracts_v1/ELIGIBILITY_CONTRACT_V1/eligibility_contract.py"]["domain"] == "inspection", "v22_contract_dir_inspection")
        check(bp["keyring_contracts_v1/ELIGIBILITY_CONTRACT_V1/README.md"]["domain"] == "inspection", "v22_contract_readme_inspection")
        check(bp["public_research_v1/APP_V1/README.md"]["domain"] == "app", "v22_app_pack_dir")
        check(bp["public_research_v1/APP_V1/test_asset_contract.py"]["domain"] == "inspection", "v22_pack_test_inspection")
        check(bp["public_research_v1/OPS_V1/ticket_candidate.json"]["domain"] == "ops", "v22_ops_pack_dir")
        check(bp["public_research_v1/DATA_V1/manifest.json"]["domain"] == "data", "v22_data_pack_dir")
        check(bp["public_research_v1/ROUTER_V1/test_strict_json.py"]["domain"] == "inspection", "v22_pack_router_test_inspection")
        check(bp["public_research_v1/QUALITY_V1/README.md"]["domain"] == "inspection", "v22_quality_pack_dir")
        check(m["summary"]["state_files"] >= 8, "state_files_scanned")
        check("regression_cases.json" in bp and bp["regression_cases.json"]["kind"] == "state", "json_state")
        check("regression_checks.jsonl" in bp, "jsonl_state")
        check("lessons_work_core.md" in bp, "md_state")
        check("config.yaml" in bp and "settings.toml" in bp, "yaml_toml_state")
        check("research_sample.db" in bp and bp["research_sample.db"]["parse_status"] == "BINARY_HEADER_ONLY", "sqlite_header_only")
        check(bp["research_sample.db"]["sha256"] == hashlib.sha256((root / "research_sample.db").read_bytes()).hexdigest(), "sqlite_full_sha")
        check(".env" not in bp and "oauth_token.json" not in bp, "secrets_skipped")
        check("mnt/nas_10tb/인우/private.txt" not in bp, "forbidden_dir_skipped")
        check(bp["policy_gate.py"]["status"] == "LIVE_VERIFIED", "live_verified_with_ref_and_int_rc0")
        check(bp["zr_queue.py"]["status"] == "UNKNOWN", "bool_false_rc_not_live")
        check(bp["work_core.py"]["status"] == "UNKNOWN", "filename_only_stays_unknown")
        check(bp["dead_zero.py"]["status"] == "CANDIDATE_ORPHAN", "complete_coverage_30d_zero_refs_orphan")
        check(bp["mystery_42.py"]["domain"] == "UNKNOWN", "ambiguous_domain_unknown")
        check(bp["pkg_a/dup.py"]["status"] == "LIVE_VERIFIED", "exact_rel_path_match_live")
        check(bp["pkg_b/dup.py"]["status"] == "UNKNOWN", "same_basename_other_folder_not_live")
        ev_ok = bp["policy_gate.py"]["evidence"]
        check(ev_ok.get("receipt_valid") is True and ev_ok.get("sha_match") is True and ev_ok.get("epoch_match") is True, "receipt_binding_fields")
        check(ev_ok.get("receipt_verified_at") == now_iso and ev_ok.get("verifier") == "codex_verifier_01" and ev_ok.get("lease_epoch") == 7, "receipt_time_epoch_verifier_recorded")
        check(ev_ok.get("coverage_days") == 30.0 and ev_ok.get("coverage_source") == "dep_mesh.coverage_days", "coverage_30d_recorded")
        check(bp["big_notes.txt"]["truncated_read"] is True and bp["big_notes.txt"]["sha_scope"] == "full_stream", "big_text_head_capped_read")
        check(bp["big_notes.txt"]["sha256"] == sha_big_before, "big_text_full_sha_matches_whole_file")

        # --- Correction 1: tail change past the head cap must change the full SHA-256 ---
        with open(big, "ab") as fh:
            fh.write(b"TAIL_CHANGED\n")
        sha_big_after = hashlib.sha256(big.read_bytes()).hexdigest()
        check(sha_big_after != sha_big_before, "tail_change_changes_whole_sha")
        bp_tail = {e["path"]: e for e in build_manifest(root, parts_index_path=parts_p, dep_mesh_path=mesh_p, receipt_index_path=rec_p)["files"]}
        check(bp_tail["big_notes.txt"]["sha256"] == sha_big_after and bp_tail["big_notes.txt"]["sha256"] != bp["big_notes.txt"]["sha256"], "tail_change_detected")

        # --- Correction 2: basename-only index key must not bind to any folder file ---
        parts_base = staging / "parts_basename_only.json"
        parts_base.write_text(json.dumps({"parts": {"dup.py": {"caller_count": 9}, "policy_gate.py": {"caller_count": 3}}}), encoding="utf-8")
        mesh_base = staging / "dep_mesh_base_only.json"
        mesh_base.write_text(json.dumps({"lease_epoch": 7, "coverage_complete": False, "reverse_refs": {"policy_gate.py": ["work_core.py"]}}), encoding="utf-8")
        rec_base = staging / "receipt_base_only.json"
        rec_base.write_text(json.dumps({"lease_epoch": 7, "receipts": {"policy_gate.py": dict(receipt_ok, sha256=sha["policy_gate.py"])}}), encoding="utf-8")
        bp_base = {e["path"]: e for e in build_manifest(root, parts_index_path=parts_base, dep_mesh_path=mesh_base, receipt_index_path=rec_base)["files"]}
        check(bp_base["pkg_a/dup.py"]["status"] == "UNKNOWN" and bp_base["pkg_b/dup.py"]["status"] == "UNKNOWN", "basename_only_key_not_bound")
        check(bp_base["policy_gate.py"]["status"] == "LIVE_VERIFIED", "root_level_rel_key_still_binds")
        parts_abs = staging / "parts_abs_key.json"
        parts_abs.write_text(json.dumps({"parts": {
            str((root / "policy_gate.py").resolve()): {"caller_count": 3},
            "./pkg_a/dup.py": {"caller_count": 3},
        }}), encoding="utf-8")
        bp_abs = {e["path"]: e for e in build_manifest(root, parts_index_path=parts_abs, dep_mesh_path=mesh_p, receipt_index_path=rec_p)["files"]}
        check(bp_abs["policy_gate.py"]["status"] == "LIVE_VERIFIED" and bp_abs["pkg_a/dup.py"]["status"] == "LIVE_VERIFIED", "absolute_and_dot_rel_keys_normalized")

        # --- Correction 3: stale / short SHA, stale epoch, missing verifier/time -> never LIVE ---
        def _variant(name, mutate):
            d = {"lease_epoch": 7, "receipts": {
                "policy_gate.py": dict(receipt_ok, sha256=sha["policy_gate.py"]),
            }}
            mutate(d)
            p = staging / f"rec_{name}.json"
            p.write_text(json.dumps(d), encoding="utf-8")
            return {e["path"]: e for e in build_manifest(root, parts_index_path=parts_p, dep_mesh_path=mesh_p, receipt_index_path=p)["files"]}["policy_gate.py"]

        v_stale_sha = _variant("stale_sha", lambda d: d["receipts"]["policy_gate.py"].__setitem__("sha256", "0" * 64))
        check(v_stale_sha["status"] == "UNKNOWN" and "receipt_sha_mismatch_stale" in v_stale_sha["evidence"]["receipt_reject_reasons"], "stale_sha_receipt_rejected")
        v_short = _variant("short_sha", lambda d: d["receipts"]["policy_gate.py"].__setitem__("sha256", sha["policy_gate.py"][:12]))
        check(v_short["status"] == "UNKNOWN" and "receipt_sha_not_full64" in v_short["evidence"]["receipt_reject_reasons"], "short_sha_receipt_rejected")
        v_epoch = _variant("stale_epoch", lambda d: d["receipts"]["policy_gate.py"].__setitem__("lease_epoch", 6))
        check(v_epoch["status"] == "UNKNOWN" and "receipt_lease_epoch_stale" in v_epoch["evidence"]["receipt_reject_reasons"], "stale_epoch_receipt_rejected")
        v_no_verifier = _variant("no_verifier", lambda d: d["receipts"]["policy_gate.py"].pop("verifier"))
        check(v_no_verifier["status"] == "UNKNOWN" and "receipt_verifier_missing" in v_no_verifier["evidence"]["receipt_reject_reasons"], "missing_verifier_rejected")
        v_no_time = _variant("no_time", lambda d: d["receipts"]["policy_gate.py"].pop("verified_at"))
        check(v_no_time["status"] == "UNKNOWN" and "receipt_verified_at_missing_or_invalid" in v_no_time["evidence"]["receipt_reject_reasons"], "missing_verified_at_rejected")

        # --- Correction 4: 30-day coverage aggregation consistency ---
        def _cov(name, mesh_extra):
            mp = staging / f"mesh_{name}.json"
            mp.write_text(json.dumps(mesh_extra), encoding="utf-8")
            return {e["path"]: e for e in build_manifest(root, parts_index_path=parts_p, dep_mesh_path=mp, receipt_index_path=rec_p)["files"]}["dead_zero.py"]

        base_mesh = {"lease_epoch": 7, "coverage_complete": True, "reverse_refs": {"dead_zero.py": 0}}
        v0 = _cov("cov0", dict(base_mesh, coverage_days=0))
        check(v0["status"] == "UNKNOWN" and v0["evidence"]["coverage_days"] == 0.0, "zero_day_coverage_not_orphan")
        v29 = _cov("cov29", dict(base_mesh, coverage_days=29))
        check(v29["status"] == "UNKNOWN", "29_day_coverage_not_orphan")
        dup_dates = ["2026-12-0%d" % (i % 5 + 1) for i in range(40)]
        vdup = _cov("covdup", dict(base_mesh, coverage_dates=dup_dates))
        check(vdup["status"] == "UNKNOWN" and vdup["evidence"]["coverage_days"] == 5.0, "duplicate_dates_counted_distinct")
        month_dates = ["2026-12-%02d" % d for d in range(1, 31)]
        v30 = _cov("cov30", dict(base_mesh, coverage_dates=month_dates))
        check(v30["status"] == "CANDIDATE_ORPHAN" and v30["evidence"]["coverage_days"] == 30.0, "30_distinct_dates_orphan")
        vspan0 = _cov("covspan0", dict(base_mesh, observation_started_at="2026-12-28T09:00:00+09:00", generated_at="2026-12-28T18:00:00+09:00"))
        check(vspan0["status"] == "UNKNOWN" and vspan0["evidence"]["coverage_days"] == 0.0, "same_day_span_zero_not_orphan")
        vmin = _cov("covmin", dict(base_mesh, coverage_days=45, coverage_dates=month_dates[:10]))
        check(vmin["status"] == "UNKNOWN" and vmin["evidence"]["coverage_days"] == 10.0, "conservative_min_vote")
        vnocov = _cov("covnone", dict(base_mesh))
        check(vnocov["status"] == "UNKNOWN" and vnocov["evidence"]["coverage_days"] is None, "no_coverage_evidence_not_orphan")
        vnested = _cov("covnested", {"lease_epoch": 7, "coverage": {"complete": True, "days": 30}, "reverse_refs": {"dead_zero.py": 0}})
        check(vnested["status"] == "CANDIDATE_ORPHAN" and vnested["evidence"]["coverage_days"] == 30.0, "nested_coverage_dict_30d_orphan")
        vpartial = _cov("covpartial", {"lease_epoch": 7, "coverage_complete": False, "coverage_days": 60, "reverse_refs": {"dead_zero.py": 0}})
        check(vpartial["status"] == "UNKNOWN", "incomplete_coverage_not_orphan")

        # --- Correction 5: input symlink escape + forbidden path ---
        (outside / "leak.txt").write_text("OUTSIDE_SECRET\n", encoding="utf-8")
        (outside / "secret.key").write_text("KEY\n", encoding="utf-8")
        (outside / "dir").mkdir()
        (outside / "dir" / "inside.txt").write_text("outside dir\n", encoding="utf-8")
        (root / "escape_link.txt").symlink_to(outside / "leak.txt")
        (root / "secret_link.txt").symlink_to(outside / "secret.key")
        (root / "forbidden_link.txt").symlink_to("/mnt/nas_10tb/인우/private.txt")
        (root / "internal_link.txt").symlink_to(root / "notes.txt")
        (root / "dir_escape").symlink_to(outside / "dir")
        m_sym = build_manifest(root, parts_index_path=parts_p, dep_mesh_path=mesh_p, receipt_index_path=rec_p)
        bp_sym = {e["path"]: e for e in m_sym["files"]}
        skipped_map = {s["path"]: s["reason"] for s in m_sym["skipped"]}
        check("escape_link.txt" not in bp_sym and skipped_map.get("escape_link.txt") == "SYMLINK_ESCAPE", "symlink_escape_skipped")
        check("secret_link.txt" not in bp_sym and skipped_map.get("secret_link.txt") in ("SYMLINK_ESCAPE", "SECRET_PATTERN_NAME"), "secret_target_symlink_skipped")
        check("forbidden_link.txt" not in bp_sym and skipped_map.get("forbidden_link.txt") == "SYMLINK_ESCAPE", "forbidden_symlink_skipped")
        check(skipped_map.get("dir_escape") == "SYMLINK_ESCAPE" and "dir_escape/inside.txt" not in bp_sym, "dir_symlink_not_followed")
        check("internal_link.txt" in bp_sym and bp_sym["internal_link.txt"]["sha256"] == hashlib.sha256((root / "notes.txt").read_bytes()).hexdigest(), "internal_symlink_allowed")
        hit_escape = False
        try:
            classify_file(root / "escape_link.txt", root)
        except ValueError as exc:
            hit_escape = "SYMLINK_ESCAPE_REJECTED" in str(exc)
        check(hit_escape, "classify_file_direct_symlink_escape_rejected")
        hit_parent_escape = False
        try:
            classify_file(root / "dir_escape" / "inside.txt", root)
        except ValueError as exc:
            hit_parent_escape = ("OUTSIDE_ROOT_REJECTED" in str(exc) or "SYMLINK_ESCAPE_REJECTED" in str(exc))
        check(hit_parent_escape, "classify_file_parent_dir_symlink_escape_rejected")
        bad_root = base / "mnt" / "nas_10tb" / "인우"
        bad_root.mkdir(parents=True)
        (bad_root / "x.txt").write_text("x\n", encoding="utf-8")
        hit_root = False
        try:
            build_manifest(bad_root)
        except ValueError as exc:
            hit_root = "FORBIDDEN_ROOT_REJECTED" in str(exc)
        check(hit_root, "forbidden_root_rejected")

        # --- output staging locks (kept from v2.0.0) ---
        safe_out = staging / "manifest_v2.json"
        check(atomic_write_json(safe_out, m, staging_dir=staging).exists(), "safe_staging_write_ok")
        for label, fn, token in [
            ("overwrite_blocked", lambda: atomic_write_json(safe_out, m, staging_dir=staging, allow_overwrite_staging=False), "OVERWRITE_BLOCKED"),
            ("traversal_blocked", lambda: validate_out_path(staging / ".." / "outside" / "evil.json", staging), "PATH_TRAVERSAL_REJECTED"),
            ("canonical_blocked", lambda: validate_out_path(staging / "parts_index.json", staging), "CANONICAL_OVERWRITE_REJECTED"),
            ("outside_blocked", lambda: validate_out_path(outside / "bad.json", staging), "OUT_OUTSIDE_STAGING_REJECTED"),
        ]:
            hit = False
            try:
                fn()
            except ValueError as e:
                hit = token in str(e)
            check(hit, label)
        escape_link = staging / "escape_link.json"
        escape_link.symlink_to(outside / "target.json")
        hit_sym = False
        try:
            validate_out_path(escape_link, staging)
        except ValueError as e:
            hit_sym = "OUT_OUTSIDE_STAGING_REJECTED" in str(e)
        check(hit_sym, "symlink_escape_blocked")
        atomic_write_json(safe_out, m, staging_dir=staging, allow_overwrite_staging=True)
        check(True, "overwrite_allowed_with_flag")
        check(m["delete_count"] == 0 and m["move_count"] == 0, "delete0_move0")
    prev = os.environ.get(ENV_FLAG)
    try:
        os.environ[ENV_FLAG] = "0"
        check(_env_enabled() is False, "env_rollback_flag")
    finally:
        os.environ.pop(ENV_FLAG, None) if prev is None else os.environ.__setitem__(ENV_FLAG, prev)
    print(json.dumps({"selftest": "PASS", "version": VERSION, "rc": 0, "cases": passed, "env_flag": ENV_FLAG}, ensure_ascii=False))
    return 0



def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only 8-Zone / 5-Shelf Central Library tagger v2")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--parts-index", type=Path, default=None)
    parser.add_argument("--dep-mesh", type=Path, default=None)
    parser.add_argument("--receipt-index", type=Path, default=None)
    parser.add_argument("--staging-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--allow-overwrite-staging", action="store_true")
    parser.add_argument("--index-max", type=int, default=DEFAULT_INDEX_MAX_LINES)
    parser.add_argument("--module-max", type=int, default=DEFAULT_MODULE_MAX_LINES)
    parser.add_argument("--max-text-read-bytes", type=int, default=DEFAULT_MAX_TEXT_READ_BYTES)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if not _env_enabled():
        print(json.dumps({"ok": True, "disabled": True, "env": f"{ENV_FLAG}=0", "rc": 0}))
        return 0
    if args.selftest:
        return _selftest()
    if not args.root or not args.root.is_dir():
        parser.error("--root must be an existing directory unless --selftest is used")
    if _contains_forbidden(args.root) or _contains_forbidden(args.root.resolve(strict=False)):
        print(json.dumps({"ok": False, "error": "FORBIDDEN_ROOT_REJECTED", "root": str(args.root)}, ensure_ascii=False))
        return 2
    try:
        manifest = build_manifest(args.root, parts_index_path=args.parts_index, dep_mesh_path=args.dep_mesh, receipt_index_path=args.receipt_index, index_max_lines=args.index_max, module_max_lines=args.module_max, max_text_read_bytes=args.max_text_read_bytes)
        if args.out:
            written = atomic_write_json(args.out, manifest, staging_dir=args.staging_dir or (args.root / ".staging_tagger"), allow_overwrite_staging=args.allow_overwrite_staging)
            print(json.dumps({"ok": True, "out": str(written), "summary": manifest["summary"]}, ensure_ascii=False))
        else:
            print(json.dumps(manifest["summary"], ensure_ascii=False, indent=2))
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    return 0



if __name__ == "__main__":
    raise SystemExit(main())
