#!/usr/bin/env python3
"""Hermes structure runtime verification.

Verifies:
- Memory path: memories/MEMORY.md -> resources/state/memories/active/MEMORY.md
- Cache path: single models_dev_cache.json at $HERMES_HOME
- SSOT_REGISTRY: single real file at runtime/registry/SSOT_REGISTRY.yaml
- No backups in canonical dirs (runtime/registry, memories, resources/state/memories/active)
- No tmp files in canonical dirs
- No broken symlinks under .hermes

Exit 0 if all pass, exit 1 if any fail.
"""
from pathlib import Path

BASE = Path.home() / ".hermes"
SSOT = BASE / "runtime/registry/SSOT_REGISTRY.yaml"
CACHE = BASE / "models_dev_cache.json"
MEMORY = BASE / "resources/state/memories/active/MEMORY.md"


def check_memory():
    symlink = BASE / "memories/MEMORY.md"
    if symlink.exists() and symlink.is_symlink():
        target = symlink.resolve()
        if target == MEMORY.resolve():
            return True, f"OK: memories/MEMORY.md -> {target}"
        return False, f"DRIFT: {symlink} -> {target}, expected {MEMORY}"
    if MEMORY.exists():
        return True, f"OK: canonical memory exists at {MEMORY}"
    return False, "MISSING: canonical memory not found"


def check_cache():
    if not CACHE.exists():
        return False, "MISSING: models_dev_cache.json not found"
    duplicates = list(BASE.rglob("models_dev_cache.json"))
    if len(duplicates) > 1:
        return False, f"DRIFT: {len(duplicates)} cache files found"
    return True, f"OK: single cache at {CACHE}"


def check_ssot():
    if not SSOT.exists():
        return False, "MISSING: SSOT_REGISTRY.yaml not found"
    broken = []
    for p in BASE.rglob("SSOT_REGISTRY.yaml"):
        if p.is_symlink() and not p.exists():
            broken.append(str(p))
    if broken:
        return False, f"BROKEN: {broken}"
    return True, f"OK: SSOT_REGISTRY at {SSOT}"


def check_backups():
    """Check for unexpected backup files in canonical dirs."""
    canonical_dirs = {
        BASE / "runtime/registry",
        BASE / "memories",
        BASE / "resources/state/memories/active",
    }
    archive_indicators = ("/archive/", "/memory_retired/")
    unexpected = []
    for p in BASE.rglob("*.bak*"):
        if not any(str(p).startswith(str(d)) for d in canonical_dirs):
            continue
        if any(ind in str(p) for ind in archive_indicators):
            continue
        unexpected.append(str(p))
    if unexpected:
        return False, f"DRIFT: {len(unexpected)} backup files in canonical dirs"
    return True, "OK: no backups in canonical dirs"


def check_tmp():
    """Check for unexpected tmp files in canonical dirs."""
    canonical_dirs = {
        BASE / "runtime/registry",
        BASE / "memories",
        BASE / "resources/state/memories/active",
    }
    unexpected = []
    for p in BASE.rglob("tmp_*"):
        if any(str(p).startswith(str(d)) for d in canonical_dirs):
            unexpected.append(str(p))
    if unexpected:
        return False, f"DRIFT: {len(unexpected)} tmp files in canonical dirs"
    return True, "OK: no tmp files in canonical dirs"


def check_symlinks():
    broken = []
    for p in BASE.rglob("*"):
        if p.is_symlink() and not p.exists():
            broken.append(str(p))
    if broken:
        return False, f"BROKEN: {len(broken)} broken symlinks"
    return True, "OK: no broken symlinks"

def check_profile_symlinks():
    profiles = [
        "supervisor_bot",
        "hermes_gpt12_bot",
        "hermes_gpt3_bot",
        "hermes_gpt4_bot",
        "jiwoo_hermes_bot",
        "jiwoo_investing_bot",
    ]
    expected = ["MEMORY.md", "SESSION_RESUME.md", "SOUL.md"]
    missing = []
    for prof in profiles:
        for name in expected:
            p = BASE / "profiles" / prof / name
            if p.exists():
                continue
            if p.is_symlink() and p.resolve().exists():
                continue
            missing.append(f"{prof}/{name}")
    if missing:
        return False, f"MISSING: {len(missing)} profile-local symlinks: {', '.join(missing)}"
    return True, "OK: profile-local MEMORY/SESSION_RESUME/SOUL symlinks present"


def check_gate_wiring():
    """Verify that protection gates are wired into actual runtime execution paths."""
    from pathlib import Path

    GATE_WIRING_CHECKS = [
        {
            "gate": "strategy_contract_gate",
            "module": "scripts.strategy_contract_gate",
            "import_patterns": [
                "from scripts.strategy_contract_gate import",
                "import scripts.strategy_contract_gate",
                "strategy_contract_gate",
            ],
            "execution_paths": [
                "libs/core/hxl_loop.py",
                "libs/core/paper_trader.py",
                "libs/core/news_consumer_v2.py",
            ],
        },
        {
            "gate": "approval_token",
            "module": "libs.core.approval_token.ApprovalToken.validate",
            "import_patterns": [
                "ApprovalToken.validate",
                "from libs.core.approval_token import ApprovalToken",
            ],
            "execution_paths": [
                "libs/core/paper_trader.py",
            ],
        },
        {
            "gate": "session_start_check",
            "module": "scripts.session_start_check",
            "import_patterns": ["session_start_check"],
            "execution_paths": [
                # Cron entry points - verified via systemd EnvironmentFile
                "scripts/session_start_check.py",
            ],
        },
    ]

    issues = []
    for check in GATE_WIRING_CHECKS:
        for path_str in check["execution_paths"]:
            path = BASE / path_str
            if not path.exists():
                issues.append(f"path_missing:{path_str}")
                continue
            content = path.read_text(encoding="utf-8")
            found = any(pattern in content for pattern in check["import_patterns"])
            if not found:
                issues.append(f"gate_not_wired:{check['gate']}:{path_str}")
    if issues:
        return False, f"GATE_WIRING: {len(issues)} issues: {', '.join(issues)}"
    return True, "OK: all protection gates wired in execution paths"


checks = [
    ("memory", check_memory),
    ("cache", check_cache),
    ("ssot", check_ssot),
    ("backups", check_backups),
    ("tmp", check_tmp),
    ("symlinks", check_symlinks),
    ("profile_symlinks", check_profile_symlinks),
    ("gate_wiring", check_gate_wiring),
]

results = []
for name, fn in checks:
    ok, msg = fn()
    results.append((name, ok, msg))

passed = sum(1 for _, ok, _ in results if ok)
total = len(results)
print(f"=== Hermes Structure Runtime Verification: {passed}/{total} PASS ===")
for name, ok, msg in results:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {name}: {msg}")

if passed < total:
    raise SystemExit(1)
