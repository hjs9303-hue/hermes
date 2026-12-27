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
import json
import os
import re
import shutil
import subprocess
import sys
import time

HOME = os.path.expanduser("~")
HERMES = os.path.join(HOME, ".hermes")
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
                except Exception:
                    pass
    return blobs, code_refs


def find_refs(path, blobs, code_refs):
    bn = os.path.basename(path)
    stem = os.path.splitext(bn)[0]
    refs = []
    for name, txt in blobs.items():
        if bn in txt or (stem and len(stem) >= 6 and stem in txt):
            refs.append(name)
    for rel, txt in code_refs.items():
        if bn in txt:
            refs.append(rel)
            if len(refs) >= 8:
                break
    return refs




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
        except Exception:
            pass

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

    if not args.paths:
        ap.error("provide --check-registry or at least one file path")

    abs_targets = [os.path.abspath(os.path.expanduser(p)) for p in args.paths]
    blobs, code_refs = _collect_sources(set(abs_targets))

    results = []
    blocked = 0
    quarantined = 0
    day_dir = os.path.join(QUARANTINE_ROOT, time.strftime("%Y-%m-%d"))
    manifest_path = os.path.join(day_dir, "MANIFEST.jsonl")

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
            rec = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                "src": p,
                "dst": dst,
                "grace_days": 7,
                "release_after": time.strftime("%Y-%m-%d", time.localtime(time.time() + 7 * 86400)),
            }
            with open(manifest_path, "a", encoding="utf-8") as mf:
                mf.write(json.dumps(rec, ensure_ascii=False) + "\n")
            quarantined += 1
            results.append({"path": p, "verdict": "QUARANTINED", "dst": dst})
        else:
            results.append({"path": p, "verdict": "SAFE_CANDIDATE", "refs": []})

    out = {"ok": blocked == 0, "blocked": blocked, "quarantined": quarantined, "results": results}
    print(json.dumps(out, ensure_ascii=False))
    sys.exit(1 if blocked > 0 else 0)


if __name__ == "__main__":
    main()
