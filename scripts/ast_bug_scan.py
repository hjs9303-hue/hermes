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


# ---------------------------------------------------------------------------
# 조용한 실패 장부 (261224-5YR-SILENT1)
# - 종류마다 주인(owner) · 재시도(retries/retry_interval_h) · 만료일(expire_days)을 붙인다.
# - 만료일이 지나도 남아 있는 종류만 티켓으로 올린다(--ledger-apply 일 때만 실제 발행).
# - 같은 종류의 티켓은 silent_kind 표식으로 대기·진행중을 훑어 중복을 막는다.
# - ruff 3종은 lint(코드 품질)라 조용한 실패에서 뺀다(근거를 excluded 에 남긴다).
# ---------------------------------------------------------------------------
SILENT_KINDS = {
    "silent_except_io": {"owner": "실행팀", "retries": 2, "retry_interval_h": 24, "expire_days": 3},
    "sqlite_no_timeout": {"owner": "실행팀", "retries": 2, "retry_interval_h": 24, "expire_days": 7},
    "dead_nas_glob_board": {"owner": "실행팀", "retries": 1, "retry_interval_h": 24, "expire_days": 3},
    "linear_seen_values": {"owner": "실행팀", "retries": 1, "retry_interval_h": 24, "expire_days": 7},
    "root_new_py": {"owner": "총괄팀", "retries": 1, "retry_interval_h": 72, "expire_days": 7},
}
SILENT_EXCLUDED = {
    "ruff_unused_import": "코드 품질(lint) — 조용한 실패 아님",
    "ruff_unused_var": "코드 품질(lint) — 조용한 실패 아님",
    "ruff_undefined_name": "코드 품질(lint, F821) — 실행 시 NameError 로 드러남",
}
LEDGER = H / "state/silent_failure_ledger.json"
_QROOT_CANDIDATES = [H / "local_queue/백로그_큐"]


def _silent_ticket_exists(kind):
    """대기·진행중 티켓에 silent_kind 표식이 이미 있는지(중복 발행 방지)."""
    mark = "silent_kind: %s" % kind
    for q in _QROOT_CANDIDATES:
        if not q.exists():
            continue
        for d in (q / "대기",):
            if d.is_dir():
                for f in d.glob("*.md"):
                    try:
                        if mark in f.read_text(encoding="utf-8", errors="ignore"):
                            return True
                    except OSError:
                        pass
        pdir = q / "진행중"
        if pdir.is_dir():
            for f in pdir.rglob("*.md"):
                try:
                    if mark in f.read_text(encoding="utf-8", errors="ignore"):
                        return True
                except OSError:
                    pass
    return False


def _raise_silent_ticket(kind, e):
    """만료 뒤에도 남은 조용한 실패 종류를 queue_board add 로 티켓으로 올린다."""
    import subprocess
    qb = H / "scripts/queue_board.py"
    n = int(e.get("count") or 0)
    title = "[조용한실패] %s %d건 — 만료 %s 넘김 (주인 %s)" % (kind, n, str(e.get("expires_at") or "")[:10], e.get("owner") or "")
    content = (
        "## 조용한 실패 자동 티켓\n"
        "- silent_kind: %s\n"
        "- 건수: %d (first_seen %s, last_seen %s)\n"
        "- 주인: %s · 재시도 %s회/%s시간 · 만료일 %s\n"
        "- 만료일이 지나도 남아 있어 자동으로 올렸습니다. 같은 종류는 표식으로 중복을 막습니다.\n"
        "- 확인: python3 ~/.hermes/scripts/ast_bug_scan.py --json\n"
        % (kind, n, e.get("first_seen"), e.get("last_seen"), e.get("owner"), e.get("retries"),
           e.get("retry_interval_h"), str(e.get("expires_at") or "")[:10])
    )
    try:
        r = subprocess.run([sys.executable, str(qb), "add", "--title", title, "--content", content,
                            "--approved", "--source", "ast_bug_scan_silent", "--priority", "2",
                            "--size", "작음", "--recipe", "custom"],
                           capture_output=True, text=True, timeout=60)
    except Exception as _e:
        print("[ast_bug_scan ledger] ticket add ERR: %s" % _e, file=sys.stderr)
        return ""
    out = (r.stdout or "") + (r.stderr or "")
    import re as _re
    m = _re.search(r"\b(\d{6}-[A-Za-z0-9][A-Za-z0-9_-]*)\b", out)
    return m.group(1) if m else ""


def ledger_update(counts, create_tickets=False, now=None):
    """조용한 실패 장부 갱신. 만료 지난 종류만(create_tickets=True) 티켓으로 올린다."""
    import datetime
    now = now or datetime.datetime.now().astimezone()
    try:
        led = json.loads(LEDGER.read_text(encoding="utf-8"))
    except Exception:
        led = {}
    kinds = led.get("kinds") or {}
    for k, spec in SILENT_KINDS.items():
        n = int(counts.get(k, 0) or 0)
        e = dict(kinds.get(k) or {})
        if n > 0:
            if not e.get("first_seen"):
                e["first_seen"] = now.isoformat(timespec="seconds")
                e["expires_at"] = (now + datetime.timedelta(days=spec["expire_days"])).isoformat(timespec="seconds")
                e["ticket_id"] = ""
            e["last_seen"] = now.isoformat(timespec="seconds")
            e["count"] = n
            e["resolved_at"] = ""
        else:
            e["last_seen"] = now.isoformat(timespec="seconds")
            e["count"] = 0
            if not e.get("resolved_at"):
                e["resolved_at"] = now.isoformat(timespec="seconds")
        e["owner"] = spec["owner"]
        e["retries"] = spec["retries"]
        e["retry_interval_h"] = spec["retry_interval_h"]
        e["expire_days"] = spec["expire_days"]
        kinds[k] = e
    created = []
    if create_tickets:
        for k, e in kinds.items():
            if int(e.get("count") or 0) <= 0:
                continue
            try:
                exp = datetime.datetime.fromisoformat(e["expires_at"])
            except Exception:
                continue
            if now < exp:
                continue
            if _silent_ticket_exists(k):
                continue
            tid = _raise_silent_ticket(k, e)
            e["ticketed_at"] = now.isoformat(timespec="seconds")
            if tid:
                e["ticket_id"] = tid
                created.append(tid)
    led["kinds"] = kinds
    led["excluded"] = dict(SILENT_EXCLUDED)
    led["total_silent"] = sum(int(counts.get(k, 0) or 0) for k in SILENT_KINDS)
    led["updated_at"] = now.isoformat(timespec="seconds")
    try:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        LEDGER.write_text(json.dumps(led, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as _e:
        print("[ast_bug_scan ledger] write ERR: %s" % _e, file=sys.stderr)
    return {"total_silent": led["total_silent"], "created": created}


def main():
    args = [a for a in sys.argv[1:] if a not in ("--json", "--ledger-apply")]
    as_json = "--json" in sys.argv[1:]
    ledger_apply = "--ledger-apply" in sys.argv[1:]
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
    counts_now = {k: len(hits[k]) for k in keys}
    if not args:  # 전체 스캔일 때만 장부 갱신(단일 파일 게이트는 건수를 덮지 않는다)
        try:
            ledger_update(counts_now, create_tickets=ledger_apply)
        except Exception as _le:
            print("[ast_bug_scan ledger ERR] %s" % _le, file=sys.stderr)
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
