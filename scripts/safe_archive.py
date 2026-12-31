#!/usr/bin/env python3
"""safe_archive.py — 0-token structural gatekeeper preventing wrongful script archiving.

3-layer guard:
  1) Single gate: checks 4 live reference sources before allowing quarantine move
     (scan_registry.json, systemd user units, crontab, active scripts/automation).
  2) 7-day grace period: moves verified unreferenced files to ~/.hermes/_quarantine/YYYY-MM-DD/
     with MANIFEST.jsonl (never directly into archive/).
  3) Registry live check: --check-registry verifies every enabled scan_registry.json target exists.
"""
import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
import time


def _resolve_hermes_dir():
    env_home = os.path.expanduser("~")
    candidate = os.path.join(env_home, ".hermes")
    if os.path.isdir(os.path.join(candidate, "scripts")):
        return env_home, candidate
    script_hermes = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.basename(script_hermes) == ".hermes" and os.path.isdir(script_hermes):
        return os.path.dirname(script_hermes), script_hermes
    return env_home, candidate


HOME, HERMES = _resolve_hermes_dir()
SCRIPTS_DIR = os.path.join(HERMES, "scripts")
AUTO_DIR = os.path.join(HERMES, "automation")
SCAN_REG = os.path.join(HERMES, "state", "scan_registry.json")
SYSTEMD_USER = os.path.join(HOME, ".config", "systemd", "user")
QUARANTINE_ROOT = os.path.join(HERMES, "_quarantine")
STALE_RULES = os.path.join(HERMES, "state", "stale_path_rules.json")


def _extract_script_tokens(cmd):
    raw = str(cmd).replace("[", " ").replace("]", " ").replace(",", " ").replace("'", " ").replace('"', " ")
    for tok in raw.split():
        if tok.endswith((".py", ".sh")):
            p = os.path.expanduser(tok)
            if not p.startswith("/"):
                p = os.path.join(HERMES, tok) if tok.startswith("scripts/") else os.path.join(SCRIPTS_DIR, tok)
            return p
    return None


def check_registry():
    if not os.path.exists(SCAN_REG):
        return {"ok": False, "error": "scan_registry_missing", "missing": []}
    with open(SCAN_REG, encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("scanners") or data.get("items") or data
    enabled = 0
    missing = []
    for it in items:
        if not isinstance(it, dict) or not it.get("enabled", True):
            continue
        enabled += 1
        sid = it.get("id") or it.get("name") or "?"
        target = _extract_script_tokens(it.get("cmd") or it.get("script") or "")
        if not target or not os.path.exists(target):
            missing.append({"id": sid, "target": target})
    return {
        "ok": len(missing) == 0,
        "enabled": enabled,
        "missing_count": len(missing),
        "missing": missing,
    }


def _collect_sources(exclude_paths):
    blobs = {}
    if os.path.exists(SCAN_REG):
        blobs["scan_registry.json"] = open(SCAN_REG, errors="ignore").read()
    if os.path.isdir(SYSTEMD_USER):
        parts = []
        for fn in os.listdir(SYSTEMD_USER):
            if fn.endswith((".service", ".timer")):
                p = os.path.join(SYSTEMD_USER, fn)
                if os.path.isfile(p):
                    parts.append(f"[{fn}]\n" + open(p, errors="ignore").read())
        blobs["systemd_user"] = "\n".join(parts)
    try:
        cr = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=5).stdout or ""
    except Exception:
        cr = ""
    if cr:
        blobs["crontab"] = cr

    code_refs = {}
    for base_label, root in [("scripts", SCRIPTS_DIR), ("automation", AUTO_DIR)]:
        if not os.path.isdir(root):
            continue
        for dp, dns, fns in os.walk(root):
            dns[:] = [
                d for d in dns
                if not d.startswith(".")
                and d not in ("_archive", "_quarantine", "archive_unused", "__pycache__")
                and "bak" not in d.lower()
            ]
            for fn in fns:
                if not fn.endswith((".py", ".sh")):
                    continue
                p = os.path.abspath(os.path.join(dp, fn))
                if p in exclude_paths:
                    continue
                try:
                    code_refs[f"{base_label}/{os.path.relpath(p, root)}"] = open(p, errors="ignore").read()
                except Exception as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return blobs, code_refs


def _has_python_import_ref(txt, stem):
    """Return True if Python source imports or dynamically loads `stem`."""
    if not stem or not re.search(rf"\b{re.escape(stem)}\b", txt):
        return False
    try:
        tree = ast.parse(txt)
    except SyntaxError:
        return bool(
            re.search(
                rf"(?:^|\n)\s*(?:import|from)\s+[^\n#]*\b{re.escape(stem)}\b"
                rf"|import_module\(\s*['\"][^'\"]*\b{re.escape(stem)}\b",
                txt,
            )
        )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == stem or stem in alias.name.split("."):
                    return True
        elif isinstance(node, ast.ImportFrom):
            if node.module and stem in node.module.split("."):
                return True
            for alias in node.names:
                if alias.name == stem:
                    return True
        elif isinstance(node, ast.Call):
            fn = node.func
            is_imp = (
                (isinstance(fn, ast.Name) and fn.id == "__import__")
                or (isinstance(fn, ast.Attribute) and fn.attr == "import_module")
            )
            if is_imp and node.args and isinstance(node.args[0], ast.Constant):
                val = node.args[0].value
                if isinstance(val, str) and stem in val.split("."):
                    return True
    return False


def find_refs(path, blobs, code_refs):
    bn = os.path.basename(path)
    stem = os.path.splitext(bn)[0]
    is_py_target = path.endswith(".py") or os.path.isdir(path)
    refs = []
    for name, txt in blobs.items():
        if bn in txt or (stem and len(stem) >= 6 and stem in txt):
            refs.append(name)
        elif stem and re.search(rf"(?:-m\s+|/){re.escape(stem)}\b", txt):
            refs.append(name)
    for rel, txt in code_refs.items():
        matched = bn in txt
        if not matched and is_py_target and rel.endswith(".py"):
            matched = _has_python_import_ref(txt, stem)
        if matched:
            refs.append(rel)
            if len(refs) >= 8:
                break
    return refs


def post_move_smoke(moved_path, reg_before=None):
    """Verify live registry and active code references remain intact after a move."""
    if os.path.exists(SCAN_REG):
        reg_after = check_registry()
        before_miss = (reg_before or {}).get("missing_count", 0)
        after_miss = reg_after.get("missing_count", 0)
        if (reg_before and reg_before.get("ok") and not reg_after.get("ok")) or after_miss > before_miss:
            return {
                "ok": False,
                "reason": "registry_broken_after_move",
                "missing": reg_after.get("missing", []),
            }
    blobs, code_refs = _collect_sources(set())
    refs = find_refs(moved_path, blobs, code_refs)
    if refs:
        return {
            "ok": False,
            "reason": "live_refs_detected_after_move",
            "refs": refs,
        }
    return {"ok": True}




def check_stale():
    if os.environ.get("SAFE_ARCHIVE_STALE_V1", "1") == "0":
        return {"ok": True, "skipped": "SAFE_ARCHIVE_STALE_V1=0", "rule_hits": [], "missing_scripts": []}
    if not os.path.exists(STALE_RULES):
        return {"ok": False, "error": "stale_path_rules_missing", "rule_hits": [], "missing_scripts": []}
    with open(STALE_RULES, encoding="utf-8") as f:
        cfg = json.load(f)
    rules = cfg.get("rules") or []
    rule_hits = []
    missing_map = {}
    ref_pat = re.compile(r"(?:~/.hermes/|/home/fred9303/\.hermes/)(scripts/[a-zA-Z0-9_./-]+\.py)")

    scan_files = []
    if os.path.isdir(SCRIPTS_DIR):
        for fn in sorted(os.listdir(SCRIPTS_DIR)):
            if fn.endswith((".py", ".sh")):
                p = os.path.join(SCRIPTS_DIR, fn)
                if os.path.isfile(p):
                    scan_files.append((fn, p))

    contents = {}
    for fn, p in scan_files:
        try:
            lines = open(p, encoding="utf-8", errors="ignore").read().splitlines()
            active = "\n".join(l for l in lines if not l.lstrip().startswith("#"))
            contents[fn] = active
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

    for rule in rules:
        old = rule.get("old") or ""
        if not old:
            continue
        ignores = set(rule.get("ignore_files") or [])
        files = [fn for fn, body in contents.items() if fn not in ignores and old in body]
        if files:
            rule_hits.append({
                "id": rule.get("id") or old,
                "old": old,
                "new": rule.get("new") or "",
                "count": len(files),
                "files": sorted(files)[:10],
            })

    for fn, body in contents.items():
        if fn == "safe_archive.py":
            continue
        for m in ref_pat.finditer(body):
            rel = m.group(1)
            if any(x in rel for x in ("bak", "tmp", "example", "test_", "nonexistent")):
                continue
            full = os.path.join(HERMES, rel)
            if not os.path.exists(full):
                missing_map.setdefault(rel, set()).add(fn)

    missing_scripts = [
        {"path": rel, "callers": sorted(callers)[:6]}
        for rel, callers in sorted(missing_map.items())
    ]
    ok = (len(rule_hits) == 0 and len(missing_scripts) == 0)
    return {
        "ok": ok,
        "rules_count": len(rules),
        "rule_hit_count": len(rule_hits),
        "missing_script_count": len(missing_scripts),
        "rule_hits": rule_hits,
        "missing_scripts": missing_scripts,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-registry", action="store_true")
    ap.add_argument("--check-stale", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--quarantine", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("paths", nargs="*")
    args = ap.parse_args()

    if args.check_registry:
        res = check_registry()
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res["ok"] else 2)

    if args.check_stale:
        res = check_stale()
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res["ok"] else 1)

    if args.smoke:
        reg = check_registry()
        print(json.dumps({"ok": reg["ok"], "registry": reg}, ensure_ascii=False))
        sys.exit(0 if reg["ok"] else 1)

    if not args.paths:
        ap.error("provide --check-registry or at least one file path")

    abs_targets = [os.path.abspath(os.path.expanduser(p)) for p in args.paths]
    blobs, code_refs = _collect_sources(set(abs_targets))

    results = []
    blocked = 0
    quarantined = 0
    day_dir = os.path.join(QUARANTINE_ROOT, time.strftime("%Y-%m-%d"))
    manifest_path = os.path.join(day_dir, "MANIFEST.jsonl")
    reg_before = check_registry() if (args.quarantine and os.path.exists(SCAN_REG)) else None

    for p in abs_targets:
        if not os.path.exists(p):
            results.append({"path": p, "verdict": "MISSING"})
            continue
        refs = find_refs(p, blobs, code_refs)
        if refs:
            blocked += 1
            results.append({"path": p, "verdict": "BLOCKED", "refs": refs})
            continue
        if args.quarantine:
            os.makedirs(day_dir, exist_ok=True)
            dst = os.path.join(day_dir, os.path.basename(p))
            shutil.move(p, dst)
            smoke = post_move_smoke(p, reg_before=reg_before)
            if not smoke["ok"]:
                shutil.move(dst, p)
                blocked += 1
                results.append({"path": p, "verdict": "ROLLED_BACK", "smoke": smoke})
                continue
            rec = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                "src": p,
                "dst": dst,
                "grace_days": 7,
                "release_after": time.strftime("%Y-%m-%d", time.localtime(time.time() + 7 * 86400)),
                "smoke_ok": True,
            }
            with open(manifest_path, "a", encoding="utf-8") as mf:
                mf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            quarantined += 1
            results.append({"path": p, "verdict": "QUARANTINED", "dst": dst, "smoke_ok": True})
        else:
            results.append({"path": p, "verdict": "SAFE_CANDIDATE", "refs": []})

    out = {"ok": blocked == 0, "blocked": blocked, "quarantined": quarantined, "results": results}
    print(json.dumps(out, ensure_ascii=False))
    sys.exit(1 if blocked > 0 else 0)


if __name__ == "__main__":
    main()
