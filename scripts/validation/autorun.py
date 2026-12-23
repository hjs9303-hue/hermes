#!/usr/bin/env python3
"""
autorun: 자동 실행 상태 확인
cron/systemd 자동화 상태를 검증한다.
"""
import json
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
    # 정본 구조: jobs.json은 각 profile의 cron 디렉터리에 존재.
    # 미구성 profile은 누락을 findings로 처리하되, 기본 운영 profile만 필수로 검증.
    # supervisor_bot is currently a gateway supervisory profile, not a cron
    # owner. An empty jobs.json is therefore not an autorun failure for it.
    mandatory_profiles = {
        "jiwoo_hermes_bot", "jiwoo_investing_bot"
    }
    # 2026-12-12: 크론이 전역 ~/.hermes/cron/jobs.json 으로 통합된 뒤로는
    # 프로필별 jobs.json 이 전부 비활성 사본이다. 전역에 활성 잡이 있으면
    # 자동 실행은 정상이므로 프로필 활성 0개를 실패로 보지 않는다.
    global_enabled = 0
    try:
        gpath = hermess_root / "cron" / "jobs.json"
        if gpath.exists():
            gdata = json.loads(gpath.read_text())
            global_enabled = sum(1 for j in gdata.get("jobs", []) if j.get("enabled"))
    except Exception as e:
        findings.append(f"autorun: 전역 jobs.json 읽기 오류 {e}")
    if global_enabled == 0:
        findings.append("autorun: 전역 활성 잡 0개")
    for prof in profiles:
        jobs_path = hermess_root / "profiles" / prof / "cron" / "jobs.json"
        if not jobs_path.exists():
            continue
        try:
            data = json.loads(jobs_path.read_text())
            enabled = sum(1 for j in data.get("jobs", []) if j.get("enabled"))
            if enabled == 0 and prof in mandatory_profiles and global_enabled == 0:
                findings.append(f"autorun: {prof} 활성 잡 0개")
        except Exception as e:
            findings.append(f"autorun: {prof} jobs.json 읽기 오류 {e}")
    return findings, syncs
