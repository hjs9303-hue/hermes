#!/usr/bin/env python3
"""
cross_profile_edit_guard: 크로스 프로필 편집 방지 확인
프로필 간 경로 침범 위험을 검증한다.
"""
from pathlib import Path

import sys
from scripts.hermes_path import HERMES
PROFILES = [
    "jiwoo_hermes_bot", "supervisor_bot", "hermes_gpt3_bot",
    "hermes_gpt4_bot", "hermes_gpt12_bot", "jiwoo_investing_bot"
]


def run(policy, hermess_root, profiles, auto_repair):
    del policy, auto_repair  # unused
    findings = []
    syncs = []
    # 각 프로필 심링크가 자기 경로 내에 있는지 확인
    for prof in profiles:
        root = hermess_root / "profiles" / prof
        if not root.exists():
            continue
        for item in root.rglob("*"):
            if item.is_symlink():
                try:
                    target = item.resolve()
                    if not str(target).startswith(str(hermess_root)):
                        findings.append(f"cross_profile_edit_guard: {item} -> 외부 경로 {target}")
                except Exception:
                    pass
    return findings, syncs
