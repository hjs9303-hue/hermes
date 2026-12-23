#!/usr/bin/env python3
"""
phase0: 사전 조건 확인
Hermes 환경의 기본 요소들을 검증한다.
"""
import os
from pathlib import Path

import sys
from scripts.hermes_path import HERMES
PROFILES = [
    "jiwoo_hermes_bot", "supervisor_bot",
    "jiwoo_investing_bot"
]


def run(policy, hermess_root, profiles, auto_repair):
    del policy, auto_repair  # unused
    findings = []
    syncs = []

    # 1. HERMES_HOME 구조 확인
    required_dirs = ["scripts", "skills", "profiles", "governance"]
    for d in required_dirs:
        p = hermess_root / d
        if not p.exists() or not p.is_dir():
            findings.append(f"phase0: {d} 디렉터리 없음")

    # 2. config.yaml 존재
    if not (hermess_root / "config.yaml").exists():
        findings.append("phase0: config.yaml 없음")

    # 3. 각 프로필 기본 구조
    for prof in profiles:
        p = hermess_root / "profiles" / prof
        if not p.exists():
            findings.append(f"phase0: 프로필 없음 {prof}")
            continue
        for sub in ["SOUL.md", "MEMORY.md"]:
            if not (p / sub).exists():
                findings.append(f"phase0: {prof}/{sub} 누락")

    return findings, syncs
