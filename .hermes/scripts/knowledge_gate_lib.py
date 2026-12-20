#!/usr/bin/env python3
"""knowledge_gate_lib.py — frontmatter 8필드 검사 라이브러리."""
import re

FROZEN = ["id", "type", "status", "created", "source", "related", "quality_score", "review_date"]
VALID_STATUS = {"proposed", "validated", "active", "deprecated", "archived"}


def check_file(path: str):
    with open(path, encoding="utf-8") as f:
        t = f.read()
    m = re.match(r'^---\n(.*?)\n---\n', t, re.DOTALL)
    if not m:
        return False, "NO_FRONTMATTER"
    fm = m.group(1)
    present = [k for k in FROZEN if re.search(rf'^{k}:', fm, re.MULTILINE)]
    if len(present) != 8:
        missing = [k for k in FROZEN if k not in present]
        return False, f"MISSING_FIELDS:{','.join(missing)}"
    sm = re.search(r'^status:\s*(\w+)', fm, re.MULTILINE)
    if not sm or sm.group(1) not in VALID_STATUS:
        return False, "BAD_STATUS"
    qm = re.search(r'^quality_score:\s*(\d+)', fm, re.MULTILINE)
    if not qm or not (0 <= int(qm.group(1)) <= 100):
        return False, "BAD_QUALITY_SCORE"
    return True, "PASS"
