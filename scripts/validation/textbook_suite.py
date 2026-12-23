#!/usr/bin/env python3
"""
textbook_suite: 교재 파이프라인 사전/사중/사후 검증 모듈

runtime_verify.py 연동용 래퍼.
내부적으로 textbook_verify_suite.py를 실행하고 결과를 변환한다.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent.parent
_SUITE = _SCRIPTS / "knowledge_base" / "textbook_verify_suite.py"


def run(policy, hermess_root, profiles, auto_repair):  # noqa: ARG001
    findings = []
    syncs = []
    if not _SUITE.exists():
        findings.append(f"textbook_verify_suite.py 누락: {_SUITE}")
        return findings, syncs
    proc = subprocess.run(
        [sys.executable, str(_SUITE)],
        cwd=str(_SUITE.parent),
        capture_output=True,
        text=True,
        timeout=300,
    )
    out = (proc.stdout or "").strip()
    if proc.returncode != 0 or "PASS" not in out:
        findings.append(f"textbook_suite FAIL: rc={proc.returncode}")
        if out:
            findings.append(out[:500])
    else:
        syncs.append("textbook_suite PASS")
    return findings, syncs
