#!/usr/bin/env python3
"""
validation output contract: 단일 출력 형식 SSOT
- 모든 검증 스크립트는 내부에서 print하지 않고 findings/syncs 구조를 반환한다.
- main 블록에서만 공통 포맷터로 stdout을 쓴다.
"""
from __future__ import annotations

import json
import sys
from typing import Any

STATUS = "pass|warning|fail"


def render(result: dict[str, Any], **kwargs: Any) -> str:
    """결과 dict를 JSON으로 직렬화. main에서만 호출."""
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"), **kwargs)


def ok(message: str, *, syncs: list[str] | None = None, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    return _result("pass", findings=[], message=message, syncs=syncs or [], meta=meta or {})


def warn(findings: list[dict[str, Any]], *, syncs: list[str] | None = None, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    return _result("warning", findings=findings, message="", syncs=syncs or [], meta=meta or {})


def fail(findings: list[dict[str, Any]], *, syncs: list[str] | None = None, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    return _result("fail", findings=findings, message="", syncs=syncs or [], meta=meta or {})


def emit(result: dict[str, Any], **kwargs: Any) -> int:
    """stdout 1회 기록 후 적절한 exit code 반환."""
    sys.stdout.write(render(result, **kwargs) + "\n")
    sys.stdout.flush()
    if result.get("status") == "fail":
        return 1
    if result.get("status") == "warning":
        return 2
    return 0


def _result(status: str, findings: list[dict[str, Any]], message: str, syncs: list[str], meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "status": status,
        "message": message,
        "findings": findings,
        "syncs": syncs,
        "meta": meta,
    }
