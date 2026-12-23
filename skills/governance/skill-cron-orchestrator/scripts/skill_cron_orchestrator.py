#!/usr/bin/env python3
"""
skill-cron-orchestrator: cron job과 스킬을 자동 연결하고 실행 결과 검증
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import yaml

HERMES_HOME = Path(os.getenv("HERMES_HOME", Path.home() / ".hermes"))
REG_PATH = HERMES_HOME / "governance" / "registry" / "skills_registry.yaml"


def orchestrate(dry_run=True):
    reg = yaml.safe_load(REG_PATH.read_text()) if REG_PATH.exists() else {"skills": {}}
    skills = reg.get("skills", {})
    cronable = [name for name, meta in skills.items() if meta.get("usage")]
    print(f"cronable_skills={len(cronable)}")
    for name in cronable[:20]:
        print(f"  - {name}")
    if dry_run:
        print("mode=dry_run")
        return 0
    print("cron_apply=not_implemented")
    return 0


def main():
    dry = "--apply" not in sys.argv
    sys.exit(orchestrate(dry_run=dry))


if __name__ == "__main__":
    main()
