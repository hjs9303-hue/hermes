import json
import os
import sys
from pathlib import Path

import pytest

from knowledge_dedup import extract_key

CASES = [
    ("DECISION-2026-08-01-backlog-ssot-migration.md", ("DECISION", "20260801")),
    ("INCIDENT-2026-08-05-test.md", ("INCIDENT", "20260805")),
    ("LESSON-2026-07-30-test.md", ("LESSON", "20260730")),
    ("TASK-2026-07-30_123456-test.md", ("TASK", "20260730123456")),
    ("INC-20260730-test.md", ("INCIDENT", "20260730")),
    ("교훈-2026-07-30-SSOT-YAML-REPLACE-BAN.md", ("LESSON", "20260730")),
    ("DECISION-20260804_234516-_2026-08-05__candidate_approve_runner_py_________knowledge_g.md", ("DECISION", "20260804")),
    ("DECISION-HRECP-2026-07-30.md", ("UNKNOWN", "")),
    ("random-file.md", ("UNKNOWN", "")),
    ("README.md", ("UNKNOWN", "")),
    ("2026-08-05-something.md", ("UNKNOWN", "")),
    ("DECISION-something.md", ("UNKNOWN", "")),
]

FAIL_THRESHOLD = 0.01


@pytest.mark.parametrize("stem,expected", CASES)
def test_extract_key(stem, expected):
    assert extract_key(Path(stem)) == expected


def test_unknown_ratio_within_threshold():
    knowledge_root = Path(os.environ.get("HERMES_KNOWLEDGE_ROOT", Path.home() / ".hermes" / "governance" / "knowledge"))
    prefixes = ("DECISION", "INCIDENT", "LESSON", "TASK", "INC", "교훈")
    total = 0
    unknown = 0
    for sub in ["DECISION", "INCIDENT", "LESSON", "P2_BACKLOG/items"]:
        d = knowledge_root / sub
        if not d.exists():
            continue
        for p in d.glob("*.md"):
            if not p.name.startswith(prefixes):
                continue
            total += 1
            ftype, _ = extract_key(p)
            if ftype == "UNKNOWN":
                unknown += 1
    ratio = unknown / total if total else 0.0
    assert ratio <= FAIL_THRESHOLD, json.dumps({
        "unknown_ratio": ratio,
        "unknown": unknown,
        "total": total,
        "threshold": FAIL_THRESHOLD,
    }, ensure_ascii=False)