#!/usr/bin/env python3
"""
code_guard: 코드 보호 상태 확인
보호 디렉터리/파일의 무결성을 검증한다.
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

    # runtime_verify.py 정본 존재
    canonical = hermess_root / "scripts" / "runtime_verify.py"
    if not canonical.exists():
        findings.append("code_guard: 정본 runtime_verify.py 없음")
        return findings, syncs

    # Stale pyc 감지: __pycache__/*.pyc가 소스 .py보다 오래되면
    # import시 오래된 바이트코드를 읽어 ImportError/동작 오류가 발생할 수 있다.
    # 영향도가 높은 모듈 우선으로 검사한다.
    _SOURCE_ROOTS = [
        hermess_root / "hermes-agent",
        hermess_root / "libs",
    ]
    _WATCHED_MODULES = [
        "agent/auxiliary_client.py",
        "agent/skill_utils.py",
        "agent/agent_init.py",
        "run_agent.py",
        "analysis/technical/telegram_chart_handler.py",
        "tools/youtube_pipeline.py",
        "tools/content_acquisition.py",
    ]
    stale_pycs = []
    for rel in _WATCHED_MODULES:
        src = None
        for root in _SOURCE_ROOTS:
            candidate = root / rel
            if candidate.exists():
                src = candidate
                break
        if src is None:
            continue
        cache_dir = src.parent / "__pycache__"
        if not cache_dir.exists():
            continue
        stem = src.stem
        for pyc in cache_dir.glob(f"{stem}*.pyc"):
            try:
                if pyc.stat().st_mtime < src.stat().st_mtime:
                    stale_pycs.append((pyc, src))
            except OSError:
                pass

    if stale_pycs:
        stale_pyc_paths = [str(p) for p, _ in stale_pycs]
        findings.append(
            "code_guard: stale pyc detected -> "
            + ", ".join(stale_pyc_paths)
        )
        if auto_repair:
            for pyc_path, _ in stale_pycs:
                try:
                    pyc_path.unlink()
                    syncs.append(f"code_guard: stale pyc 삭제 {pyc_path}")
                except Exception as e:
                    findings.append(f"code_guard: stale pyc 삭제 실패 {pyc_path}: {e}")

    return findings, syncs
