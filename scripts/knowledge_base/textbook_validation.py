#!/usr/bin/env python3
"""
textbook_validation.py — 교재 파이프라인 정합성 검증

단일 책임: 모듈 import, 규칙-생성기 버전 일치, 파이프라인 종단 검증을 한 번에 확인한다.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

_HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
_SCRIPTS_DIR = _HERMES_HOME / "scripts" / "knowledge_base"
_RULES_PATH = _HERMES_HOME / "knowledge" / "textbooks" / "TEXTBOOK_RULES.md"

MODULES = [
    "textbook_source",
    "textbook_prompt",
    "textbook_verify",
    "textbook_format",
    "textbook_state",
    "textbook_builder",
]


def check_imports() -> list[str]:
    sys.path.insert(0, str(_SCRIPTS_DIR))
    failed = []
    for name in MODULES:
        try:
            importlib.import_module(name)
        except Exception as exc:
            failed.append(f"{name}: {exc}")
    return failed


def check_rule_version_consistency() -> list[str]:
    """현재 규칙과 다른 과거 산출물은 재생성 후보이지 실행 실패가 아니다."""
    stale = []
    try:
        sys.path.insert(0, str(_SCRIPTS_DIR))
        from textbook_prompt import get_rule_version
        rule_version = get_rule_version()
    except Exception as exc:
        return [f"rule_version_load: {exc}"]

    generated_files = list((_HERMES_HOME / "knowledge" / "textbooks" / "general").glob("*.md"))
    for path in generated_files:
        text = path.read_text(encoding="utf-8")
        if "rule_version:" in text:
            current = text.split("rule_version:", 1)[1].splitlines()[0].strip()
            current = current.strip('"\'')
            if current != rule_version:
                stale.append(f"{path.name}: rule_version={current}, expected={rule_version}")
    return stale


def check_pipeline_end_to_end() -> list[str]:
    issues = []
    try:
        sys.path.insert(0, str(_SCRIPTS_DIR))
        from textbook_source import load_source
        from textbook_prompt import build_user_prompt, get_system_prompt, TEXTBOOK_SECTIONS

        source = load_source("DQUqbGr0W6o")
        if not source:
            return ["pipeline: DQUqbGr0W6o source load failed"]

        prompt = build_user_prompt(
            title=source["title"],
            channel=source["channel"],
            upload_date=source["upload_date"],
            video_id=source["video_id"],
            classification=source["classification"],
            cleaned_transcript=source["transcript"][:200],
        )
        system = get_system_prompt()
        if not system.startswith("You are a careful textbook writer"):
            issues.append("pipeline: system prompt unexpected start")
        if len(TEXTBOOK_SECTIONS) != 9:
            issues.append(f"pipeline: expected 9 sections, got {len(TEXTBOOK_SECTIONS)}")
    except Exception as exc:
        issues.append(f"pipeline: {exc}")
    return issues


def main() -> int:
    import_issues = check_imports()
    stale_outputs = check_rule_version_consistency()
    pipeline_issues = check_pipeline_end_to_end()
    all_issues = import_issues + pipeline_issues
    if all_issues:
        print("ISSUES_FOUND")
        for issue in all_issues:
            print(f"- {issue}")
        return 1
    print("ALL_VALIDATION_PASSED")
    if stale_outputs:
        print(f"STALE_TEXTBOOKS_REGENERATE={len(stale_outputs)}")
        for item in stale_outputs:
            print(f"- {item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
