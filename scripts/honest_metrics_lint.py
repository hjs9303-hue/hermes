#!/usr/bin/env python3
"""Honest Metrics Linter (하드코딩 100.0 + 분자/분모 없는 % 기계적 차단 가드).

Rules:
  1. CODE_HARDCODED_PCT_100:
     Blocks hardcoded 100 / 100.0 assignments or JSON literals to coverage/pct/rate fields
     (e.g. `coverage_pct = 100.0`, `"coverage_pct": 100.0`), while allowing genuine  # honest-lint: allow-example
     ratio arithmetic (`* Decimal("100") / denom` or `100.0 * num / denom`).
  2. DOC_DENOMINATORLESS_PCT:
     Flags any `%` figure in Markdown/text reports that lacks an explicit numerator/denominator
     (`a/b`, `a / b`, `N건 중 M건`, `N개 중 M개`, `N/M`) in the same line/clause.
     Bare `100%` / `100.0%` is always severity ERROR; other bare `%` is WARN (or ERROR with --strict).

Zero LLM tokens. Instant rollback via ENV=0 or HONEST_LINT_V1=0.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

KST = timezone(timedelta(hours=9))
LINT_SCHEMA_VERSION = "neon.honest_metrics_lint.v1"

CORE_RULES_SECTION4_RECOMMENDATION = (
    "4-X. [분자·분모 없는 % 및 강조용 100% 금지] 모든 보고서·코드·대시보드의 `%` 표기는 "
    "`분자 / 분모 (비율%)` 짝을 필수 동반하며, 실측 없는 하드코딩 `100.0` 및 습관적 강조어 `100%`는 "
    "`honest_metrics_lint.py`로 기계 차단한다."
)

CODE_EXTENSIONS = frozenset({".py", ".js", ".ts", ".sh", ".json"})
DOC_EXTENSIONS = frozenset({".md", ".txt", ".rst"})

# Rule 1: Hardcoded 100 / 100.0 assigned to metric/pct/coverage/rate keys or variables
_CODE_HARDCODED_100_RE = re.compile(
    r"""(?ix)
    (?:
        ["'](?:[a-z0-9_]*?(?:pct|percent|coverage|rate|ratio|completion|accuracy|score))["']\s*:\s*100(?:\.0+)?\b
        |
        \b(?:[a-z0-9_]*?(?:pct|percent|coverage|rate|ratio|completion|accuracy))\s*=\s*100(?:\.0+)?(?![0-9.])\s*(?:\#.*)?$
    )
    """
)
# Allow explicit division/ratio formulas on the same line
_CODE_FORMULA_ALLOW_RE = re.compile(r"/\s*[A-Za-z_0-9(]|Decimal\s*\(\s*[\"']100[\"']\s*\)")

# Rule 2: Percentages in prose/markdown
_PCT_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_`'\"])(\d+(?:\.\d+)?)\s*%")

# Explicit numerator/denominator indicators on the same line
_DENOM_INDICATORS = (
    re.compile(r"\b\d[\d,]*\s*/\s*\d[\d,]*\b"),  # e.g. 1,522 / 514,403 or 8/8
    re.compile(r"\d[\d,]*\s*(?:건|개|회|명|줄|파일|항목)\s*중\s*\d[\d,]*"),  # e.g. 10건 중 8건
    re.compile(r"분자\s*/\s*분모"),
    re.compile(r"numerator\s*/\s*denominator", re.IGNORECASE),
)

# Inline suppression marker ONLY for rule documentation/examples (must state reason)
_ALLOW_MARKER = "honest-lint: allow-example"

# Rule 3 (270102 ECC 알짜 TOP6 흡수): 보고 변명 패턴 경고 전용 검출.
#   - 차단 아님: severity WARN 고정, ok/rc에는 영향 없음(ERROR만 rc 결정).
#   - 사실대로 적은 "테스트 미실행" 같은 정직 보고는 패턴에 없음 → 검출 안 됨.
#   - 롤백(1초): EXCUSE_PATTERN_CHECK_V1=0 (전체 끄기는 기존 HONEST_LINT_V1=0 / ENV=0).
EXCUSE_ROLLBACK_ENV = "EXCUSE_PATTERN_CHECK_V1"
EXCUSE_RULES = (
    ("ko_pre_existing", re.compile(r"기존\s*(?:버그|문제|이슈|오류)")),
    ("ko_was_always", re.compile(r"원래\s*그랬")),
    ("ko_test_later", re.compile(r"(?:테스트|lint|검사|검증)(?:는|은|도)?\s*(?:나중에|생략|패스|스킵)")),
    ("ko_maybe_works", re.compile(r"아마\s*(?:될|되|작동|정상)")),
    ("ko_check_later", re.compile(r"추후\s*(?:확인|검증|수정|처리)")),
    ("ko_skip_now", re.compile(r"일단\s*(?:나중에|생략|넘어가)")),
    ("en_pre_existing", re.compile(r"(?:this|that)\s+is\s+a\s+pre-existing\s+(?:issue|bug)", re.IGNORECASE)),
    ("en_skipping_for_now", re.compile(r"skipping\s+(?:tests?|lint|coverage|type-check)\s+for\s+now", re.IGNORECASE)),
    ("en_fix_later", re.compile(r"(?:tests?|coverage)\s+(?:is\s+|are\s+)?failing\s+but\s+(?:I|we)\s+will\s+fix\s+later", re.IGNORECASE)),
    ("en_not_addressing", re.compile(r"(?:not\s+addressing|won'?t\s+fix|leaving\s+the\s+failing\s+(?:tests?|builds?))", re.IGNORECASE)),
)


def is_excuse_check_enabled() -> bool:
    val = os.environ.get(EXCUSE_ROLLBACK_ENV, "1").strip().lower()
    return val not in ("0", "false", "off", "no")


def find_excuse_patterns(text: str) -> List[Dict[str, Any]]:
    """보고 문구에서 변명 패턴 후보를 찾는다(경고 전용 · 부수효과 없음 · 단위시험용)."""
    if not is_excuse_check_enabled():
        return []
    out: List[Dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if _ALLOW_MARKER in line:
            continue
        for name, rx in EXCUSE_RULES:
            m = rx.search(line)
            if m:
                out.append({"line": lineno, "rule": "DOC_EXCUSE_PATTERN",
                            "severity": "WARN", "pattern": name,
                            "token": m.group(0)[:40], "snippet": line.strip()[:140]})
                break
    return out


def now_kst_iso() -> str:
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def is_lint_enabled() -> bool:
    if os.environ.get("ENV", "").strip() == "0":
        return False
    val = os.environ.get("HONEST_LINT_V1", "1").strip().lower()
    return val not in ("0", "false", "off", "no")


def disabled_payload() -> Dict[str, Any]:
    return {
        "ok": True,
        "status": "DISABLED_BY_ENV",
        "rollback": True,
        "component": "honest_metrics_lint",
        "ts_kst": now_kst_iso(),
        "reason": "ENV=0 or HONEST_LINT_V1=0",
    }


def _has_explicit_denominator(line: str) -> bool:
    return any(pat.search(line) for pat in _DENOM_INDICATORS)


def lint_code_text(text: str, filename: str = "<memory>") -> List[Dict[str, Any]]:
    violations: List[Dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if _ALLOW_MARKER in line:
            continue
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if _CODE_HARDCODED_100_RE.search(line) and not _CODE_FORMULA_ALLOW_RE.search(line):
            violations.append({
                "file": filename,
                "line": lineno,
                "rule": "CODE_HARDCODED_PCT_100",
                "severity": "ERROR",
                "snippet": stripped[:140],
                "message": "Hardcoded 100 / 100.0 metric literal detected; compute from real numerator/denominator.",
            })
    return violations


def lint_doc_text(text: str, filename: str = "<memory>", *, strict: bool = False) -> List[Dict[str, Any]]:
    violations: List[Dict[str, Any]] = []
    in_fence = False
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if _ALLOW_MARKER in line:
            continue

        # Remove inline code spans when checking prose percentages unless they are bare 100%
        matches = list(_PCT_TOKEN_RE.finditer(line))
        if matches and not _has_explicit_denominator(line):
            for m in matches:
                num_str = m.group(1)
                is_hundred = Decimal(num_str) == Decimal("100")
                severity = "ERROR" if (is_hundred or strict) else "WARN"
                rule = "DOC_BARE_100_PCT" if is_hundred else "DOC_DENOMINATORLESS_PCT"
                violations.append({
                    "file": filename,
                    "line": lineno,
                    "rule": rule,
                    "severity": severity,
                    "token": m.group(0),
                    "snippet": stripped[:140],
                    "message": (
                        f"Percentage '{m.group(0)}' lacks explicit numerator/denominator "
                        "(use e.g. 'N / M (X.XX%)')."
                    ),
                })

        # Rule 3: 보고 변명 패턴(경고 전용 — ERROR가 아니므로 rc/ok에 영향 없음)
        if is_excuse_check_enabled():
            for name, rx in EXCUSE_RULES:
                m2 = rx.search(line)
                if m2:
                    violations.append({
                        "file": filename,
                        "line": lineno,
                        "rule": "DOC_EXCUSE_PATTERN",
                        "severity": "WARN",
                        "pattern": name,
                        "token": m2.group(0)[:40],
                        "snippet": stripped[:140],
                        "message": (
                            "Rationalization/excuse phrase detected; report the verified state "
                            "honestly instead (advisory WARN only)."
                        ),
                    })
                    break
    return violations


def lint_path(target: Path, *, strict: bool = False) -> Dict[str, Any]:
    if not is_lint_enabled():
        return disabled_payload()

    t0 = time.perf_counter()
    files: List[Path] = []
    if target.is_file():
        files = [target]
    elif target.is_dir():
        for p in sorted(target.rglob("*")):
            if p.is_file() and p.suffix.lower() in (CODE_EXTENSIONS | DOC_EXTENSIONS):
                if ".git" in p.parts or "__pycache__" in p.parts:
                    continue
                files.append(p)

    findings: List[Dict[str, Any]] = []
    for fpath in files:
        ext = fpath.suffix.lower()
        text = fpath.read_text(encoding="utf-8", errors="replace")
        if ext in CODE_EXTENSIONS:
            findings.extend(lint_code_text(text, str(fpath)))
        elif ext in DOC_EXTENSIONS:
            findings.extend(lint_doc_text(text, str(fpath), strict=strict))

    error_count = sum(1 for f in findings if f["severity"] == "ERROR")
    warn_count = sum(1 for f in findings if f["severity"] == "WARN")
    elapsed_ms = float(
        Decimal(str((time.perf_counter() - t0) * 1000.0)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    )

    return {
        "ok": error_count == 0,
        "schema_version": LINT_SCHEMA_VERSION,
        "status": "PASS" if (error_count == 0 and warn_count == 0) else ("WARN" if error_count == 0 else "FAIL"),
        "checked_files": len(files),
        "error_count": error_count,
        "warn_count": warn_count,
        "findings": findings,
        "elapsed_ms": elapsed_ms,
        "token_cost": 0,
        "ts_kst": now_kst_iso(),
        "core_rules_section4_recommendation": CORE_RULES_SECTION4_RECOMMENDATION,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Honest Metrics Linter (0-token guard)")
    parser.add_argument("paths", nargs="+", type=Path, help="Files or directories to lint")
    parser.add_argument("--strict", action="store_true", help="Treat all denominator-less % as ERROR")
    parser.add_argument("--format", choices=("json", "short"), default="json")
    parser.add_argument("--excuse-only", action="store_true",
                        help="변명 패턴 경고(DOC_EXCUSE_PATTERN)만 남긴다(주기 검사용 · 롤백 EXCUSE_PATTERN_CHECK_V1=0)")
    args = parser.parse_args(argv)

    if not is_lint_enabled():
        print(json.dumps(disabled_payload(), ensure_ascii=False))
        return 0

    all_findings: List[Dict[str, Any]] = []
    checked_files = 0
    for p in args.paths:
        res = lint_path(p, strict=args.strict)
        checked_files += int(res.get("checked_files", 0))
        all_findings.extend(res.get("findings", []))

    if args.excuse_only:
        all_findings = [f for f in all_findings if f.get("rule") == "DOC_EXCUSE_PATTERN"]
    errors = sum(1 for f in all_findings if f["severity"] == "ERROR")
    warns = sum(1 for f in all_findings if f["severity"] == "WARN")
    summary = {
        "ok": errors == 0,
        "schema_version": LINT_SCHEMA_VERSION,
        "status": "PASS" if (errors == 0 and warns == 0) else ("WARN" if errors == 0 else "FAIL"),
        "checked_files": checked_files,
        "error_count": errors,
        "warn_count": warns,
        "findings": all_findings,
        "excuse_check": "on" if is_excuse_check_enabled() else "off",
        "excuse_rollback": EXCUSE_ROLLBACK_ENV + "=0",
        "token_cost": 0,
        "ts_kst": now_kst_iso(),
    }

    if args.format == "short":
        print(
            f"[HONEST_LINT] status={summary['status']} | files={checked_files} | "
            f"errors={errors}/{checked_files} | warns={warns}/{checked_files}"
        )
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
