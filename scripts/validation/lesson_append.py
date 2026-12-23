#!/usr/bin/env python3
"""
lesson_append: 교훈 디렉터리 상태 확인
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
    global_lesson = hermess_root / "governance" / "knowledge" / "LESSON"
    global_knowledge = hermess_root / "knowledge"
    for prof in profiles:
        # profile-local LESSON 우선, 없으면 글로벌 정본 사용 허용
        lesson_dir = hermess_root / "profiles" / prof / "governance" / "knowledge" / "LESSON"
        if not lesson_dir.exists():
            if global_lesson.exists():
                syncs.append(f"[{prof}] LESSON 글로벌 정본 사용")
            else:
                syncs.append(f"[{prof}] LESSON 디렉터리 미생성 (미검증)")
            continue
        count = len([f for f in lesson_dir.iterdir() if f.is_file()])
        if count == 0 and global_lesson.exists():
            syncs.append(f"[{prof}] LESSON 글로벌 정본 사용")
        elif count == 0:
            syncs.append(f"[{prof}] LESSON 파일 0개 (미검증)")
    return findings, syncs
