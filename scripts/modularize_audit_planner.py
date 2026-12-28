#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
modularize_audit_planner.py (v1.1.0)
Read-only bloat/unmodularized scanner and zero-breakage split-plan generator.

Rules:
- Pure Python stdlib only. Zero network calls, zero file moves, delete=0.
- Skips /mnt/nas_10tb/인우/ and secret-like filenames without reading contents.
- Outputs safe compat_shim split-plan JSON strictly inside --staging-dir.
- 1-second rollback: MODULARIZE_AUDIT_V1=0 skips scanning and exits rc=0.
- v1.1.0 (261228): files larger than 512KB are streamed in full (accurate line
  count + full-file SHA-256, truncated_read=false). 1-second rollback:
  MODULARIZE_AUDIT_FULLREAD_V1=0 restores the old 512KB head-truncated read.
"""
from __future__ import annotations

import argparse
import ast
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.1.0"
ENV_FLAG = "MODULARIZE_AUDIT_V1"
FULLREAD_ENV_FLAG = "MODULARIZE_AUDIT_FULLREAD_V1"
DEFAULT_MODULE_MAX_LINES = 300
DEFAULT_BUNDLE_MAX_BYTES = 100 * 1024
DEFAULT_HTML_MAX_BYTES = 150 * 1024
DEFAULT_MAX_READ_BYTES = 512 * 1024

CODE_EXTS = {".py", ".js", ".sh", ".html", ".css"}
FORBIDDEN_PATH_TOKENS = ("/mnt/nas_10tb/인우", "nas_10tb/인우")
SECRET_NAME_RE = re.compile(
    r"(?i)(^\.env($|\.)|secret|credential|password|id_rsa|\.pem$|\.key$|\.p12$|\.pfx$|oauth_token|api_key)"
)
CANONICAL_PROTECTED_NAMES = {
    "parts_index.json",
    "dependency_mesh.json",
    "receipt_index.json",
    "queue.db",
    "research.db",
    "tickets_wal.db",
    "core_lock.py",
}

RESPONSIBILITY_CLUSTERS = {
    "queue_control": ("claim", "lease", "reclaim", "queue", "board_lock", "unlock"),
    "gate_verify": ("verify", "check_gate", "audit", "ratchet", "policy", "selftest"),
    "comms_wake": ("team_bus", "notify", "wake", "ack_", "post_event", "ingest"),
    "data_storage": ("sqlite", "lookup", "fts", "rollup", "restore", "backup", "sha256"),
    "llm_router": ("llm", "proxy", "route_work", "preflight", "fallback", "token"),
    "ui_render": ("render", "playtrack", "dosearch", "theme", "modal", "viewport"),
}


def _env_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1").strip() != "0"


def _fullread_enabled() -> bool:
    return os.environ.get(FULLREAD_ENV_FLAG, "1").strip() != "0"


def _is_forbidden_or_secret(path: Path) -> Optional[str]:
    norm = str(path).replace("\\", "/")
    for tok in FORBIDDEN_PATH_TOKENS:
        if tok in norm:
            return "FORBIDDEN_PATH"
    if SECRET_NAME_RE.search(path.name):
        return "SECRET_PATTERN_NAME"
    return None


def _read_text_safe(path: Path, max_bytes: int, *, full_read: bool = True) -> Tuple[str, int, str, bool]:
    size = path.stat().st_size
    h = hashlib.sha256()
    if size > max_bytes and not full_read:
        with open(path, "rb") as f:
            raw = f.read(max_bytes)
        h.update(raw)
        truncated = True
    else:
        # v1.1.0: stream the whole file in 1MB chunks so line count and SHA-256 are exact
        # even above max_bytes (rollback: MODULARIZE_AUDIT_FULLREAD_V1=0 -> old head read).
        parts: List[bytes] = []
        with open(path, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)
                parts.append(chunk)
        raw = b"".join(parts)
        truncated = False
    sha = h.hexdigest()
    text = raw.decode("utf-8", errors="replace")
    return text, text.count("\n") + (1 if text and not text.endswith("\n") else 0), sha, truncated


def _py_top_defs(text: str) -> List[str]:
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    defs: List[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defs.append(node.name)
    return defs


def _detect_clusters(name_low: str, text_low: str, py_defs: List[str]) -> List[str]:
    corpus = " ".join([name_low] + [d.lower() for d in py_defs])
    hits: List[str] = []
    for cluster, tokens in RESPONSIBILITY_CLUSTERS.items():
        if any(t in corpus for t in tokens):
            hits.append(cluster)
        elif sum(1 for t in tokens if t in text_low[:4000]) >= 2:
            hits.append(cluster)
    return hits


def _build_split_plan(entry: Dict[str, Any]) -> Dict[str, Any]:
    stem = Path(entry["path"]).stem
    ext = entry["ext"]
    if ext == ".py":
        clusters = entry["clusters"] or ["core_helpers", "handlers"]
        targets = [f"{stem}_parts/{stem}_{c}.py" for c in clusters[:4]]
        return {
            "strategy": "compat_shim_facade",
            "keep_entrypoint": entry["path"],
            "proposed_modules": targets,
            "preserve_callers": True,
            "forbid_import_star": True,
            "rollback_env": f"{ENV_FLAG}=0",
            "delete_count": 0,
        }
    if ext in {".html", ".js", ".css"}:
        return {
            "strategy": "static_slice_data_slot",
            "keep_entrypoint": entry["path"],
            "proposed_modules": [
                f"{stem}_src/modules/01_tokens.css",
                f"{stem}_src/modules/02_state.js",
                f"{stem}_src/modules/03_render.js",
            ],
            "preserve_callers": True,
            "no_bundler": True,
            "rollback_env": f"{ENV_FLAG}=0",
            "delete_count": 0,
        }
    return {
        "strategy": "shell_lib_extract",
        "keep_entrypoint": entry["path"],
        "proposed_modules": [f"{stem}_lib/common.sh"],
        "preserve_callers": True,
        "rollback_env": f"{ENV_FLAG}=0",
        "delete_count": 0,
    }


def scan_workspace(
    root: Path,
    *,
    module_max_lines: int = DEFAULT_MODULE_MAX_LINES,
    bundle_max_bytes: int = DEFAULT_BUNDLE_MAX_BYTES,
    html_max_bytes: int = DEFAULT_HTML_MAX_BYTES,
    max_read_bytes: int = DEFAULT_MAX_READ_BYTES,
) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    skipped: List[Dict[str, str]] = []
    cluster_map: Dict[str, List[str]] = defaultdict(list)
    full_read = _fullread_enabled()

    for p in sorted(root.rglob("*")):
        if not p.is_file() or any(
            part in {"__pycache__", ".git", "node_modules", "_archive", ".staging_modplan"}
            for part in p.parts
        ):
            continue
        blocked = _is_forbidden_or_secret(p)
        if blocked:
            skipped.append({"path": p.relative_to(root).as_posix(), "reason": blocked})
            continue
        ext = p.suffix.lower()
        if ext not in CODE_EXTS:
            continue
        size = p.stat().st_size
        text, lines, sha, truncated = _read_text_safe(p, max_read_bytes, full_read=full_read)
        py_defs = _py_top_defs(text) if ext == ".py" and not truncated else []
        rel = p.relative_to(root).as_posix()
        clusters = _detect_clusters(p.name.lower(), text.lower(), py_defs)
        for c in clusters:
            cluster_map[c].append(rel)

        reasons: List[str] = []
        if lines > module_max_lines:
            reasons.append(f"OVER_LINES:{lines}>{module_max_lines}")
        if ext == ".html" and size > html_max_bytes:
            reasons.append(f"OVER_HTML_BYTES:{size}>{html_max_bytes}")
        if ext in {".js", ".css"} and size > bundle_max_bytes:
            reasons.append(f"OVER_BUNDLE_BYTES:{size}>{bundle_max_bytes}")
        if len(clusters) >= 3:
            reasons.append(f"MULTI_RESPONSIBILITY:{len(clusters)}")

        rec: Dict[str, Any] = {
            "path": rel,
            "ext": ext,
            "bytes": size,
            "lines": lines,
            "sha256_head": sha[:16],
            "truncated_read": truncated,
            "py_top_defs": len(py_defs),
            "clusters": clusters,
            "flagged": bool(reasons),
            "reasons": reasons,
        }
        if reasons:
            rec["split_plan"] = _build_split_plan(rec)
        entries.append(rec)

    flagged = sorted(
        [e for e in entries if e["flagged"]],
        key=lambda x: (-len(x["reasons"]), -x["bytes"], -x["lines"]),
    )
    dup_clusters = {
        k: sorted(v) for k, v in sorted(cluster_map.items()) if len(v) >= 2
    }
    ext_counts = Counter(e["ext"] for e in flagged)

    return {
        "schema_version": "MODULARIZE_AUDIT_PLAN_V1",
        "tool_version": VERSION,
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds"),
        "mode": "READ_ONLY_PLAN_ONLY",
        "delete_count": 0,
        "move_count": 0,
        "rollback_env": f"{ENV_FLAG}=0",
        "thresholds": {
            "module_max_lines": module_max_lines,
            "bundle_max_bytes": bundle_max_bytes,
            "html_max_bytes": html_max_bytes,
        },
        "summary": {
            "scanned_files": len(entries),
            "flagged_files": len(flagged),
            "skipped_sensitive": len(skipped),
            "flagged_by_ext": dict(sorted(ext_counts.items())),
            "duplicate_responsibility_clusters": len(dup_clusters),
        },
        "duplicate_clusters": dup_clusters,
        "top_targets": flagged[:30],
    }


def validate_out_path(out_path: Path, staging_dir: Path, *, allow_overwrite: bool = False) -> Path:
    if ".." in out_path.parts:
        raise ValueError("PATH_TRAVERSAL_REJECTED")
    staging_res = staging_dir.resolve(strict=False)
    out_res = out_path.resolve(strict=False)
    if out_res == staging_res:
        raise ValueError("OUT_IS_STAGING_DIR")
    try:
        out_res.relative_to(staging_res)
    except ValueError as exc:
        raise ValueError("OUT_OUTSIDE_STAGING_REJECTED") from exc
    if out_res.name.lower() in CANONICAL_PROTECTED_NAMES:
        raise ValueError("CANONICAL_OVERWRITE_REJECTED")
    if out_res.exists() and not allow_overwrite:
        raise ValueError("OVERWRITE_BLOCKED")
    return out_res


def atomic_write_json(target: Path, payload: Dict[str, Any], *, staging_dir: Path, allow_overwrite: bool = False) -> Path:
    safe = validate_out_path(target, staging_dir, allow_overwrite=allow_overwrite)
    safe.parent.mkdir(parents=True, exist_ok=True)
    lock_path = safe.with_suffix(safe.suffix + ".lock")
    body = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    with open(lock_path, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        fd, tmp = tempfile.mkstemp(prefix=".modplan_", suffix=".tmp", dir=str(safe.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tf:
                tf.write(body)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp, safe)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
    return safe


def _selftest() -> int:
    passed = 0

    def check(cond: bool, label: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"SELFTEST_FAIL:{label}")
        passed += 1

    with tempfile.TemporaryDirectory(prefix="modplan_test_") as td:
        root = Path(td) / "ws"
        staging = Path(td) / "staging"
        outside = Path(td) / "outside"
        root.mkdir(); staging.mkdir(); outside.mkdir()

        # Positive bloated Python (>300L + multi-responsibility)
        big_py = [
            "def claim_ticket(): return 1",
            "def verify_gate(): return 2",
            "def post_event_ack(): return 3",
            "def lookup_sqlite_fts(): return 4",
        ] + [f"def helper_{i}(): return {i}" for i in range(320)]
        (root / "mega_core.py").write_text("\n".join(big_py) + "\n", encoding="utf-8")

        # Small clean module (must not be flagged)
        (root / "tiny_ok.py").write_text("def ok():\n    return True\n", encoding="utf-8")

        # Giant JS bundle (>100KB)
        (root / "music-app-main.js").write_text("function render_card(){}\n" + ("// x\n" * 22000), encoding="utf-8")

        # Giant HTML (>150KB)
        (root / "index.html").write_text("<html><body>" + ("<p>a</p>" * 20000) + "</body></html>", encoding="utf-8")

        # Secret & forbidden path (must be skipped without reading)
        (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
        (root / "api_key.js").write_text("const k = 'nope';\n", encoding="utf-8")
        fdir = root / "mnt/nas_10tb/인우"
        fdir.mkdir(parents=True)
        (fdir / "private.py").write_text("x = 1\n", encoding="utf-8")

        # Second Python touching same cluster (duplicate cluster detection)
        (root / "other_ops.py").write_text("def claim_lease(): return True\n", encoding="utf-8")

        plan = scan_workspace(root)
        paths_flagged = {t["path"] for t in plan["top_targets"]}
        check("mega_core.py" in paths_flagged, "big_py_flagged")
        check("music-app-main.js" in paths_flagged, "big_js_flagged")
        check("index.html" in paths_flagged, "big_html_flagged")
        check("tiny_ok.py" not in paths_flagged, "small_py_clean")
        check(plan["summary"]["skipped_sensitive"] == 3, "secrets_and_forbidden_skipped")
        check(plan["delete_count"] == 0 and plan["move_count"] == 0, "delete0_move0")
        check("queue_control" in plan["duplicate_clusters"], "dup_cluster_detected")

        mega = next(t for t in plan["top_targets"] if t["path"] == "mega_core.py")
        check(mega["split_plan"]["strategy"] == "compat_shim_facade", "py_compat_shim")
        check(mega["split_plan"]["forbid_import_star"] is True, "forbid_import_star")

        # Staging lock tests
        safe_out = staging / "plan.json"
        check(atomic_write_json(safe_out, plan, staging_dir=staging).exists(), "safe_write_ok")
        for lbl, fn, err in [
            ("overwrite_blocked", lambda: atomic_write_json(safe_out, plan, staging_dir=staging), "OVERWRITE_BLOCKED"),
            ("traversal_blocked", lambda: validate_out_path(staging / ".." / "outside" / "x.json", staging), "PATH_TRAVERSAL_REJECTED"),
            ("outside_blocked", lambda: validate_out_path(outside / "x.json", staging), "OUT_OUTSIDE_STAGING_REJECTED"),
            ("canonical_blocked", lambda: validate_out_path(staging / "core_lock.py", staging), "CANONICAL_OVERWRITE_REJECTED"),
        ]:
            ok = False
            try:
                fn()
            except ValueError as e:
                ok = err in str(e)
            check(ok, lbl)

    prev = os.environ.get(ENV_FLAG)
    try:
        os.environ[ENV_FLAG] = "0"
        check(_env_enabled() is False, "env_rollback_disabled")
    finally:
        if prev is None:
            os.environ.pop(ENV_FLAG, None)
        else:
            os.environ[ENV_FLAG] = prev

    print(json.dumps({"selftest": "PASS", "version": VERSION, "rc": 0, "cases": passed, "env_flag": ENV_FLAG}, ensure_ascii=False))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only modularization bloat scanner & split-plan generator")
    parser.add_argument("--root", type=Path)
    parser.add_argument("--staging-dir", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--allow-overwrite", action="store_true")
    parser.add_argument("--module-max-lines", type=int, default=DEFAULT_MODULE_MAX_LINES)
    parser.add_argument("--bundle-max-bytes", type=int, default=DEFAULT_BUNDLE_MAX_BYTES)
    parser.add_argument("--html-max-bytes", type=int, default=DEFAULT_HTML_MAX_BYTES)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)

    if not _env_enabled():
        print(json.dumps({"ok": True, "disabled": True, "env": f"{ENV_FLAG}=0", "rc": 0}))
        return 0
    if args.selftest:
        return _selftest()
    if not args.root or not args.root.is_dir():
        parser.error("--root must be an existing directory unless --selftest is used")

    plan = scan_workspace(
        args.root,
        module_max_lines=args.module_max_lines,
        bundle_max_bytes=args.bundle_max_bytes,
        html_max_bytes=args.html_max_bytes,
    )
    if args.out:
        st_dir = args.staging_dir or (args.root / ".staging_modplan")
        written = atomic_write_json(args.out, plan, staging_dir=st_dir, allow_overwrite=args.allow_overwrite)
        print(json.dumps({"ok": True, "out": str(written), "summary": plan["summary"]}, ensure_ascii=False))
    else:
        print(json.dumps(plan["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
