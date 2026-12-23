#!/usr/bin/env python3
"""Unified 0-token 14-pattern AST bug scanner (shared standard: skills/ast-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/ast_bug_scan.py          # full scan
  python3 ~/.hermes/scripts/ast_bug_scan.py --json   # JSON output
  python3 ~/.hermes/scripts/ast_bug_scan.py path.py  # single-file gate
"""
import ast, collections, json, os, pathlib, re, sys

def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h and pathlib.Path(env_h).exists():
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/scripts").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"

H = _resolve_hermes_home()
SKIP_PARTS = ("/archive/", "/_archive/", "/_archive_", "/.archive/", "/bak_", "/backups/", "/_backups/", "__pycache__", "/node_modules/", "/.git/")
SELF_NAME = "ast_bug_scan.py"

def is_active(p: pathlib.Path) -> bool:
    s = str(p)
    return not any(x in s for x in SKIP_PARTS)

def scan_file(p: pathlib.Path, hits: dict) -> bool:
    rel = str(p.relative_to(H)) if str(p).startswith(str(H)) else str(p)
    is_self = (p.name == SELF_NAME)
    try:
        src = p.read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(src, filename=rel)
        if "data/queue.db" in src and p.name != "ast_bug_scan.py":
            hits["hardcoded_data_queue_db"].append(f"{rel}:L1")
        if not is_self and "보류" in src and "입구우회" not in src:
            for m in re.finditer(r'(?:["\']보류["\']\s*\)?\s*\.glob\(|glob\.glob\([^\n)]*보류[^\n)]*\.md[^\n)]*\))', src):
                seg = m.group(0)
                if "rglob(" not in seg and "recursive=True" not in seg and "**" not in seg:
                    hits["hold_shallow_glob"].append(rel)
                    break

    except SyntaxError as e:
        hits["syntax_error"].append(f"{rel}:L{e.lineno} {e.msg}")
        return False
    except Exception as _scan_exc:
        print(f"[ast_bug_scan ERR] {rel}: {_scan_exc}", file=sys.stderr)
        return False

    if not is_self:
        if re.search(r"^from\s+libs\.", src, re.M) and "sys.path" not in src and "LIBS_SYSPATH_V1" not in src and "CORE038_SYSPATH_V1" not in src:
            hits["libs_no_syspath"].append(rel)
        if "공유/작업판/대기" in src or '작업판") / "대기"' in src:
            hits["dead_board_path"].append(rel)
        for m in re.finditer(r'(진행중|대기)"\)\.glob\("\*\.md"', src):
            ln = src[:m.start()].count("\n") + 1
            hits["dead_nas_glob_board"].append(f"{rel}:L{ln}")
        for m in re.finditer(r"\bin\s+\w*seen\w*\.values\(\)", src):
            ln = src[:m.start()].count("\n") + 1
            hits["linear_seen_values"].append(f"{rel}:L{ln}")
        for m in re.finditer(r"^\s*(?:LOAD_MAX|LOAD_HARD_MAX)\s*=\s*([0-9]+(?:\.[0-9]+)?)", src, re.M):
            try:
                if float(m.group(1)) < 15.0:
                    ln = src[:m.start()].count("\n") + 1
                    hits["load_max_below_15"].append(f"{rel}:L{ln}={m.group(1)}")
            except ValueError:
                pass
        for m in re.finditer(r"(?i)(?:api_key|secret_key|access_token)\s*=\s*['\"](sk-|AIza|ghp_|xoxb-)[A-Za-z0-9_\-]{12,}", src):
            ln = src[:m.start()].count("\n") + 1
            hits["plain_secret_literal"].append(f"{rel}:L{ln}")  # never print secret value!
        for m in re.finditer(r"(?i)(?:QUOTA_LOCK_MAX|LOCK_MAX_SEC|cooldown_sec|lock_sec)\s*=\s*([0-9]+)", src):
            try:
                if int(m.group(1)) > 14400:
                    ln = src[:m.start()].count("\n") + 1
                    hits["quota_lock_over_4h"].append(f"{rel}:L{ln}={m.group(1)}s")
            except ValueError:
                pass
        if "EMPTY_AGENT" in src and not any(k in src for k in ("EMPTY_AGENT_GUARD", "handle_empty_agent", "retry_empty_agent", "fallback")):
            for m in re.finditer(r"EMPTY_AGENT", src):
                ln = src[:m.start()].count("\n") + 1
                hits["empty_agent_unhandled"].append(f"{rel}:L{ln}")
                break

    top_defs = collections.defaultdict(list)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            top_defs[node.name].append(node.lineno)
    for nm, lns in top_defs.items():
        if len(lns) > 1:
            hits["duplicate_top_def"].append(f"{rel}:{nm} L{lns}")

    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler) and len(node.body) == 1 and isinstance(node.body[0], ast.Pass):
            if node.type is None:
                hits["bare_except_pass"].append(f"{rel}:L{node.lineno}")
        elif isinstance(node, ast.Try):
            has_pass = any(isinstance(hnd.body[0], ast.Pass) and len(hnd.body) == 1 for hnd in node.handlers if hnd.body)
            if has_pass and not is_self:
                body_src = ast.dump(ast.Module(body=node.body, type_ignores=[]))
                if any(k in body_src for k in ("sqlite3", "queue.db", "open")):
                    hits["silent_except_io"].append(f"{rel}:L{node.lineno}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            vid = getattr(node.func.value, "id", "")
            if vid == "subprocess" and node.func.attr in ("run", "check_output", "check_call"):
                if not any(kw.arg == "timeout" for kw in node.keywords):
                    hits["subprocess_no_timeout"].append(f"{rel}:L{node.lineno}")
            elif vid == "requests" and node.func.attr in ("get", "post", "put", "delete", "patch", "head"):
                if not any(kw.arg == "timeout" for kw in node.keywords):
                    hits["requests_no_timeout"].append(f"{rel}:L{node.lineno}")
            elif vid == "sqlite3" and node.func.attr == "connect":
                if not any(kw.arg == "timeout" for kw in node.keywords):
                    hits["sqlite_no_timeout"].append(f"{rel}:L{node.lineno}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in node.args.defaults:
                if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                    hits["mutable_default_arg"].append(f"{rel}:{node.name}:L{node.lineno}")
    return True

RUFF_BIN = os.environ.get("AST_RUFF_BIN") or "/home/fred9303/.local/bin/ruff"


def run_ruff(files, hits):
    """ruff(0.1초 0토큰) 미사용 import·죽은 변수·미정의 이름 검출. AST_RUFF=0 이면 끈다."""
    if os.environ.get("AST_RUFF", "1") == "0":
        return 0
    import subprocess as _sp
    binp = RUFF_BIN
    if not (os.path.isfile(binp) and os.access(binp, os.X_OK)):
        return 0
    paths = [str(f) for f in files]
    if not paths:
        return 0
    try:
        r = _sp.run([binp, "check", "--select", "F401,F841,F821",
                     "--output-format", "json", "--no-cache", *paths],
                    capture_output=True, text=True, timeout=20)
        rows = json.loads(r.stdout or "[]")
    except Exception as _e:
        print("[ast_bug_scan ruff ERR] %s" % _e, file=sys.stderr)
        return 0
    for row in rows:
        code = row.get("code") or ""
        fn = row.get("filename") or ""
        try:
            fn = str(pathlib.Path(fn).resolve().relative_to(H))
        except Exception:
            pass
        loc = (row.get("location") or {}).get("row") or 0
        if code == "F401":
            hits["ruff_unused_import"].append("%s:L%s" % (fn, loc))
        elif code == "F841":
            hits["ruff_unused_var"].append("%s:L%s" % (fn, loc))
        elif code == "F821":
            hits["ruff_undefined_name"].append("%s:L%s" % (fn, loc))
    return len(rows)

def main():
    args = [a for a in sys.argv[1:] if a != "--json"]
    as_json = "--json" in sys.argv[1:]
    hits = collections.defaultdict(list)
    if args:
        files = [pathlib.Path(a).resolve() for a in args if pathlib.Path(a).is_file()]
    else:
        files = []
        for rt in (H / "scripts", H / "services/runtime/dashboard"):
            if rt.exists():
                files.extend(p for p in sorted(rt.rglob("*.py")) if p.is_file() and is_active(p))
    scanned = sum(1 for p in files if scan_file(p, hits))
    ruff_n = run_ruff(files, hits)
    freeze_file = H / "state/scripts_root_freeze.json"
    freeze_set = None
    if freeze_file.exists():
        try:
            freeze_set = set(json.loads(freeze_file.read_text(encoding="utf-8")).get("root_py", []))
        except Exception:
            freeze_set = None
    if freeze_set is not None:
        scripts_dir = H / "scripts"
        for p in files:
            if p.parent == scripts_dir and p.name not in freeze_set:
                hits["root_new_py"].append(f"scripts/{p.name}")

    keys = (
        "syntax_error", "libs_no_syspath", "dead_board_path", "bare_except_pass",
        "duplicate_top_def", "mutable_default_arg", "requests_no_timeout",
        "subprocess_no_timeout", "sqlite_no_timeout",
        "silent_except_io", "dead_nas_glob_board", "load_max_below_15",
        "linear_seen_values", "plain_secret_literal",
        "quota_lock_over_4h", "empty_agent_unhandled", "hardcoded_data_queue_db", "hold_shallow_glob",
        "root_new_py", "ruff_unused_import", "ruff_unused_var", "ruff_undefined_name",
    )
    if as_json:
        print(json.dumps({"scanned": scanned, "pattern_count": len(keys), "counts": {k: len(hits[k]) for k in keys}, "samples": {k: hits[k][:8] for k in keys}}, ensure_ascii=False))
        return
    print(f"SCANNED={scanned} ({len(keys)} patterns)")
    for k in keys:
        arr = hits[k]
        print(f"[{k}] {len(arr)}")
        for item in arr[:5]:
            print(f"  - {item}")

if __name__ == "__main__":
    main()
