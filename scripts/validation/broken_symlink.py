#!/usr/bin/env python3
"""
broken_symlink: 깨진 심링크 검사
"""
from pathlib import Path

import sys
from scripts.hermes_path import HERMES
PROFILES = [
    "jiwoo_hermes_bot", "supervisor_bot", "hermes_gpt3_bot",
    "hermes_gpt4_bot", "hermes_gpt12_bot", "jiwoo_investing_bot"
]


def run(policy, hermess_root, profiles, auto_repair):
    findings = []
    syncs = []
    auto_repair_enabled = policy.get("modules", {}).get("broken_symlink", {}).get("auto_repair", False)
    for prof in profiles:
        root = hermess_root / "profiles" / prof
        if not root.exists():
            continue
        for symlink in root.rglob("*"):
            if symlink.is_symlink():
                try:
                    resolved = symlink.resolve()
                    if not resolved.exists():
                        findings.append(f"broken_symlink: {symlink} -> {resolved}")
                        if auto_repair and auto_repair_enabled:
                            try:
                                symlink.unlink()
                                syncs.append(f"broken_symlink: {symlink} 삭제")
                            except Exception as e:
                                findings.append(f"broken_symlink: {symlink} 삭제 실패 {e}")
                except Exception:
                    findings.append(f"broken_symlink: {symlink} (unresolvable)")
                    if auto_repair and auto_repair_enabled:
                        try:
                            symlink.unlink()
                            syncs.append(f"broken_symlink: {symlink} 삭제")
                        except Exception as e:
                            findings.append(f"broken_symlink: {symlink} 삭제 실패 {e}")
    return findings, syncs
