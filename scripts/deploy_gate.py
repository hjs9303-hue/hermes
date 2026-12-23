#!/usr/bin/env python3
"""Single deployment gate (deploy_gate.py): AST + UI scan + optional git snapshot commit.
Usage:
  python3 ~/.hermes/scripts/deploy_gate.py             # dry-run gate check (default)
  python3 ~/.hermes/scripts/deploy_gate.py --skip-ui   # AST + git status only
  python3 ~/.hermes/scripts/deploy_gate.py --commit -m "snapshot: ..."
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys


def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h and pathlib.Path(env_h).exists():
        return pathlib.Path(env_h)
    return pathlib.Path("/home/fred9303/.hermes")


H = _resolve_hermes_home()
AST_BLOCK_KEYS = (
    "syntax_error",
    "plain_secret_literal",
    "hardcoded_data_queue_db",
    "root_new_py",
    "dead_board_path",
    "bare_except_pass",
)


def run_ast_gate() -> tuple[bool, dict]:
    """Run ast_bug_scan.py --json and evaluate blocking patterns."""
    cmd = [sys.executable, str(H / "scripts/ast_bug_scan.py"), "--json"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        return False, {"error": proc.stderr.strip() or f"rc={proc.returncode}"}
    data = json.loads(proc.stdout)
    counts = data.get("counts", {})
    blocked = {k: counts.get(k, 0) for k in AST_BLOCK_KEYS if counts.get(k, 0) > 0}
    return len(blocked) == 0, {"scanned": data.get("scanned", 0), "blocked": blocked, "counts": counts}


def run_ui_gate() -> tuple[bool, dict]:
    """Run ui_bug_scan.py --json and verify all 5 apps pass critical runtime checks."""
    cmd = [sys.executable, str(H / "scripts/ui_bug_scan.py"), "--json"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if proc.returncode != 0:
        return False, {"error": proc.stderr.strip() or f"rc={proc.returncode}"}
    data = json.loads(proc.stdout)
    failed = {}
    for app, info in data.items():
        if not isinstance(info, dict) or "err" in info:
            failed[app] = info
            continue
        if info.get("console_err", 0) > 0 or info.get("http_fail", 0) > 0 or info.get("hscroll") or info.get("vscroll_stuck"):
            failed[app] = {
                "console_err": info.get("console_err"),
                "http_fail": info.get("http_fail"),
                "hscroll": info.get("hscroll"),
                "vscroll_stuck": info.get("vscroll_stuck"),
            }
    return len(failed) == 0, {"apps_checked": len(data), "failed": failed}


def git_dirty_files() -> list[str]:
    """Return list of dirty entries in ~/.hermes git repo."""
    proc = subprocess.run(["git", "-C", str(H), "status", "--porcelain"], capture_output=True, text=True, timeout=15)
    return [line for line in proc.stdout.splitlines() if line.strip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Hermes single deployment gate")
    parser.add_argument("--skip-ui", action="store_true", help="Skip Playwright UI scan")
    parser.add_argument("--commit", action="store_true", help="Create git snapshot commit when gates pass")
    parser.add_argument("-m", "--message", default="chore(deploy_gate): verified snapshot", help="Commit message")
    args = parser.parse_args()

    ast_ok, ast_info = run_ast_gate()
    if args.skip_ui:
        ui_ok, ui_info = True, {"skipped": True}
    else:
        ui_ok, ui_info = run_ui_gate()

    dirty = git_dirty_files()
    passed = ast_ok and ui_ok
    result = {
        "gate_passed": passed,
        "ast": {"ok": ast_ok, **ast_info},
        "ui": {"ok": ui_ok, **ui_info},
        "git_dirty_count": len(dirty),
        "committed": False,
    }

    if args.commit:
        if not passed:
            result["commit_error"] = "gate_failed_rollback_required"
            print(json.dumps(result, ensure_ascii=False))
            return 1
        if dirty:
            subprocess.run(["git", "-C", str(H), "add", "-A"], check=True, timeout=20)
            subprocess.run(["git", "-C", str(H), "commit", "-m", args.message], check=True, timeout=20)
            result["committed"] = True

    print(json.dumps(result, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
