#!/usr/bin/env python3
"""
analysis_path_sanity_check — analysis/technical 경로 일관성 검증

정본 = import 경로 = 실제 파일 위치 3개가 일치하는지 확인.
반복 실수 #1(경로 이름으로 판단)을 자동 탐지한다.

검증 항목:
  1. analysis/technical가 실제 디렉터리인지 (심볼릭 링크 아님)
  2. libs/analysis/technical가 존재하지 않는지
  3. 활성 코드에 libs.analysis.technical.* import 잔여 없는지
  4. analysis.technical.* import가 실제로 resolve 되는지
  5. analysis/technical에 최소 .py 파일이 있는지
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

_HERMES_HOME = Path.home() / ".hermes"
_ANALYSIS_DIR = _HERMES_HOME / "analysis" / "technical"
_LIBS_DIR = _HERMES_HOME / "libs" / "analysis" / "technical"


def _check_analysis_is_real_dir() -> tuple[str, str | None]:
    if not _ANALYSIS_DIR.exists():
        return "FAIL", f"analysis/technical가 존재하지 않음: {_ANALYSIS_DIR}"
    if not _ANALYSIS_DIR.is_dir():
        return "FAIL", f"analysis/technical가 디렉터리가 아님: {_ANALYSIS_DIR}"
    if _ANALYSIS_DIR.is_symlink():
        target = os.readlink(_ANALYSIS_DIR)
        return "FAIL", f"analysis/technical가 심볼릭 링크임: {target}"
    return "PASS", None


def _check_no_libs_dir() -> tuple[str, str | None]:
    if _LIBS_DIR.exists():
        return "FAIL", f"libs/analysis/technical가 아직 존재함: {_LIBS_DIR}"
    return "PASS", None


def _check_no_libs_imports() -> tuple[str, str | None]:
    search_roots = [
        _HERMES_HOME / "analysis",
        _HERMES_HOME / "scripts",
        _HERMES_HOME / "services",
        _HERMES_HOME / "profiles",
        _HERMES_HOME / "plugins",
    ]
    skip_roots = {
        _HERMES_HOME / "scripts" / "validation",
    }
    hits = []
    for root in search_roots:
        if not root.exists():
            continue
        if any(root == sr or root in sr.parents for sr in skip_roots):
            continue
        for py in root.rglob("*.py"):
            if "__pycache__" in str(py):
                continue
            try:
                txt = py.read_text(encoding="utf-8")
            except Exception:
                continue
            if re.search(r"libs\.analysis\.technical\.", txt):
                hits.append(str(py.relative_to(_HERMES_HOME)))
    if hits:
        return "FAIL", f"libs.analysis.technical.* import 잔여 ({len(hits)}건): {hits[:5]}"
    return "PASS", None


def _check_import_resolves() -> tuple[str, str | None]:
    """analysis.technical.* import가 실제로 resolve 되는지."""
    sys.path.insert(0, str(_HERMES_HOME))
    test_imports = [
        "analysis.technical.telegram_chart_handler",
        "analysis.technical.enrichment",
        "analysis.technical.telegram_formatter",
        "analysis.technical.technical_master",
        "analysis.technical.market_structure",
    ]
    failed = []
    for mod in test_imports:
        try:
            m = __import__(mod, fromlist=["__file__"])
            f = getattr(m, "__file__", None)
            if f is None:
                failed.append(f"{mod}: __file__ 없음")
            elif not str(_ANALYSIS_DIR) in f:
                failed.append(f"{mod}: 실제 경로 불일치 → {f}")
        except ImportError as e:
            failed.append(f"{mod}: ImportError {e}")

    if failed:
        return "FAIL", f"import resolve 불일치 ({len(failed)}건): {'; '.join(failed[:3])}"
    return "PASS", None


def _check_min_files() -> tuple[str, str | None]:
    py_count = len(list(_ANALYSIS_DIR.glob("*.py"))) if _ANALYSIS_DIR.is_dir() else 0
    if py_count < 5:
        return "FAIL", f"analysis/technical .py 파일 부족: {py_count}개"
    return "PASS", f"{py_count}개 .py 파일 확인"


def run() -> bool:
    checks = [
        ("analysis_real_dir", _check_analysis_is_real_dir),
        ("no_libs_dir", _check_no_libs_dir),
        ("no_libs_imports", _check_no_libs_imports),
        ("import_resolves", _check_import_resolves),
        ("min_files", _check_min_files),
    ]

    results = {}
    all_pass = True
    for name, fn in checks:
        status, detail = fn()
        results[name] = (status, detail)
        if status != "PASS":
            all_pass = False

    print("=" * 50)
    print("analysis/technical 경로 일관성 검증")
    print("=" * 50)
    for name, (status, detail) in results.items():
        icon = "✅" if status == "PASS" else "❌"
        print(f"{icon} {name}: {status}")
        if detail:
            print(f"    → {detail}")

    passed = sum(1 for s, _ in results.values() if s == "PASS")
    failed = sum(1 for s, _ in results.values() if s == "FAIL")
    print(f"\n총 {passed + failed}항목: PASS {passed}, FAIL {failed}")

    if all_pass:
        print("\n✅ 정본 = import = 실제 위치 3개 일치.")
    else:
        print("\n❌ 불일치 항목 있음. 수동 교정 필요.")

    return all_pass


if __name__ == "__main__":
    run()
