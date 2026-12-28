#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""interface_contract_check.py — 부품 간 계약 검사 (연결부 불일치 차단 · 0원 · 읽기 전용).

무엇을 하나
  - 각자 멀쩡한 부품(모듈)을 **이어 붙이는 지점(연결부)**에서 터지는 문제를 먼저 잡는다.
      예) v1/v2 스키마 버전 어긋남 · None/빈 dict 응답 · 필수 키 누락 · 타입 불일치(bool이 int 자리)
  - 실제 라이브 모듈 6쌍의 입출력 연결부를 그 자리에서 호출해(읽기 전용) 계약과 대조한다.
      P1 zero_token_diag_matcher.diagnose()  출력 스키마 → 진단 결과 소비자(6키 고정 계약)
      P2 boss_card_3line.build_card()        facts 스키마   → 3줄 카드 소비자
      P3 jobcard_chain_hook.make_card/build_chain_plan  입력/출력 계약 → 연쇄 마감 소비자
      P4 alarmed_bridge.evaluate_bridges()   status/report 스키마 → 0건 판정 보고 소비자
      P5 intake_contract.inspect_pack()      Decision      → codepack_conveyor.intake_probe() (실제 가로 연결!)
      P6 cloud_envelope_receipt.parse_envelope/format_status/upsert_receipt → codepack_conveyor (실제 import 연결!)

안전 규칙
  - 순수 Python 표준 라이브러리만 사용. 네트워크 0 · LLM 0 · 서브프로세스 0.
  - **읽기 전용**: 라이브 파일 쓰기 0 · 삭제 0 · 새 데몬/타이머/DB 0.
  - 라이브 모듈은 import 해서 순수 함수만 호출한다(파일을 쓰는 upsert_receipt 는 라이브 실행에서
    직접 부르지 않고, 시그니처 결속과 격리 시험으로만 확인).

롤백
  INTERFACE_CONTRACT_CHECK_V1=0  → 아무 모듈도 읽지 않고 skipped JSON 1줄 · rc 0.

CLI
  python3 interface_contract_check.py            # 6쌍 라이브 검사 (사람용 요약)
  python3 interface_contract_check.py --json     # 같은 결과 JSON
  python3 interface_contract_check.py --selftest # 격리 자체 시험 (라이브 모듈 안 읽음)
  python3 interface_contract_check.py --list     # 검사 쌍 목록
  python3 interface_contract_check.py --version
  INTERFACE_CONTRACT_CHECK_V1=0 python3 interface_contract_check.py   # 롤백
"""

from __future__ import annotations

import argparse
import ast
import dataclasses
import hashlib
import importlib
import inspect
import json
import os
import re
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

VERSION = "1.0.0"
SCHEMA = "interface_contract_check_v1"
ROLLBACK_ENV = "INTERFACE_CONTRACT_CHECK_V1"
ROLLBACK_SPEC = "INTERFACE_CONTRACT_CHECK_V1=0"

SCRIPTS_DIR_ENV = "INTERFACE_CONTRACT_SCRIPTS_DIR"
STATE_DIR_ENV = "INTERFACE_CONTRACT_STATE_DIR"
QUEUE_ROOT_ENV = "INTERFACE_CONTRACT_QUEUE_ROOT"

KST = timezone(timedelta(hours=9))
_FLAG_OFF_VALUES = frozenset({"0", "false", "off", "no"})

HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX40 = re.compile(r"^[0-9a-f]{40}$")

# 라이브 연결부가 합의한 계약 버전 (부품이 v2로 바뀌면 여기서 어긋남을 잡는다)
EXPECTED_VERSIONS = {
    "zero_token_diag_matcher": "zero_token_diag_matcher_v1",
    "boss_card_3line": "1.0.0",
    "jobcard_chain_hook": "1.0.0",
    "alarmed_bridge": "1.1.0",
    "intake_contract": "intake_decision_v1",
    "cloud_envelope_receipt": "cloud_envelope_v1",
}

ALLOWED_TYPES = ("str", "int", "float", "num", "bool", "dict", "list", "tuple")

_MANAGED_MODULES = (
    "zero_token_diag_matcher",
    "boss_card_3line",
    "jobcard_chain_hook",
    "alarmed_bridge",
    "intake_contract",
    "cloud_envelope_receipt",
    "codepack_conveyor",
)

_UNSET = object()


# ---------------------------------------------------------------------------
# 스위치 · 경로
# ---------------------------------------------------------------------------

def is_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    e = os.environ if env is None else env
    raw = str(e.get(ROLLBACK_ENV, "1")).strip().lower()
    return raw not in _FLAG_OFF_VALUES


def _scripts_dir(env: Optional[Dict[str, str]] = None) -> Path:
    e = os.environ if env is None else env
    v = (e.get(SCRIPTS_DIR_ENV) or "").strip()
    if v:
        return Path(v)
    return Path.home() / ".hermes" / "scripts"


def _state_dir(env: Optional[Dict[str, str]] = None) -> Path:
    e = os.environ if env is None else env
    v = (e.get(STATE_DIR_ENV) or "").strip()
    if v:
        return Path(v)
    return Path.home() / ".hermes" / "state"


def _queue_root(env: Optional[Dict[str, str]] = None) -> Path:
    e = os.environ if env is None else env
    v = (e.get(QUEUE_ROOT_ENV) or "").strip()
    if v:
        return Path(v)
    return Path.home() / ".hermes" / "local_queue" / "백로그_큐"


def _now_kst_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


# ---------------------------------------------------------------------------
# 계약 엔진 (producer payload → consumer 계약)
# ---------------------------------------------------------------------------

def _strict_type_ok(value: Any, expected: str) -> Tuple[bool, str]:
    """엄격 타입 검사 — bool 이 int/float 자리를 사칭하면 거부한다."""
    if expected == "bool":
        return isinstance(value, bool), type(value).__name__
    if expected == "int":
        if isinstance(value, bool):
            return False, "bool(rejected_for_int)"
        return isinstance(value, int), type(value).__name__
    if expected == "float":
        if isinstance(value, bool):
            return False, "bool(rejected_for_float)"
        return isinstance(value, float), type(value).__name__
    if expected == "num":
        if isinstance(value, bool):
            return False, "bool(rejected_for_num)"
        return isinstance(value, (int, float)), type(value).__name__
    if expected == "str":
        return isinstance(value, str), type(value).__name__
    if expected == "dict":
        return isinstance(value, dict), type(value).__name__
    if expected == "list":
        return isinstance(value, list), type(value).__name__
    if expected == "tuple":
        return isinstance(value, tuple), type(value).__name__
    return False, "unknown_expected_type:%s" % expected


def _resolve_path(payload: Any, path: str) -> Tuple[bool, Any]:
    cur = payload
    for part in path.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return False, None
            cur = cur[part]
        elif isinstance(cur, (list, tuple)) and part.isdigit():
            idx = int(part)
            if idx >= len(cur):
                return False, None
            cur = cur[idx]
        else:
            return False, None
    return True, cur


def validate_contract_spec(contract: Any) -> Dict[str, Any]:
    if not isinstance(contract, dict):
        raise ValueError("contract spec must be a dict")
    cid = contract.get("contract_id")
    if not _is_nonempty_str(cid):
        raise ValueError("contract requires non-empty string 'contract_id'")
    for key in ("required_fields", "non_empty_fields", "allow_none_fields", "allowed_keys"):
        val = contract.get(key, [])
        if not isinstance(val, list) or not all(isinstance(x, str) and x for x in val):
            raise ValueError("contract %r must be a list of non-empty strings" % key)
    for key in ("field_types", "enums", "prefixes", "ranges", "const_fields", "list_len_eq", "list_len_min"):
        val = contract.get(key, {})
        if not isinstance(val, dict):
            raise ValueError("contract %r must be a dict" % key)
    for path, t in (contract.get("field_types") or {}).items():
        if t not in ALLOWED_TYPES:
            raise ValueError("unsupported field type %r for %r" % (t, path))
    return contract


def _is_nonempty_str(v: Any) -> bool:
    return isinstance(v, str) and v.strip() != ""


def check_version(expected: Optional[str], actual: Any, field: str = "schema_version") -> List[str]:
    """버전 문자열 대조 — v1/v2 불일치·누락·타입 오류를 잡는다."""
    if expected is None:
        return []
    if actual is None:
        return ["missing_schema_version"]
    if not isinstance(actual, str):
        return ["invalid_schema_version_type:%s" % type(actual).__name__]
    if not actual.strip():
        return ["missing_schema_version"]
    if actual != expected:
        return ["schema_version_mismatch:expected=%s:actual=%s" % (expected, actual)]
    return []


def check_contract(payload: Any, contract: Dict[str, Any], actual_version: Any = _UNSET) -> Dict[str, Any]:
    """producer payload 1개를 consumer 계약 1장과 대조한다(순수 함수)."""
    validate_contract_spec(contract)
    cid = contract["contract_id"]
    expected_ver = contract.get("expected_version")
    errors: List[str] = []
    actual_ver: Any = None

    # 1) None / 비-dict / 빈 dict 응답 혼동
    if payload is None:
        errors.append("payload_is_none")
        return _fmt_result(False, cid, expected_ver, None, errors)
    if not isinstance(payload, dict):
        errors.append("payload_not_object:%s" % type(payload).__name__)
        return _fmt_result(False, cid, expected_ver, None, errors)
    if not payload and contract.get("forbid_empty_object", True):
        errors.append("payload_is_empty_object")
        return _fmt_result(False, cid, expected_ver, None, errors)

    # 2) v1/v2 스키마 버전 어긋남
    if expected_ver is not None:
        if actual_version is not _UNSET:
            actual_ver = actual_version
        else:
            actual_ver = payload.get(contract.get("version_field", "schema_version"))
        errors.extend(check_version(expected_ver, actual_ver))

    allow_none = set(contract.get("allow_none_fields", []))

    # 3) 필수 키 누락 · None · 빈 값
    for path in contract.get("required_fields", []):
        found, val = _resolve_path(payload, path)
        if not found:
            errors.append("missing_required_field:%s" % path)
            continue
        if val is None and path not in allow_none:
            errors.append("required_field_is_none:%s" % path)

    for path in contract.get("non_empty_fields", []):
        found, val = _resolve_path(payload, path)
        if not found or val is None:
            continue
        if isinstance(val, str) and not val.strip():
            errors.append("required_field_is_empty:%s" % path)
        elif isinstance(val, (list, dict, tuple)) and len(val) == 0:
            errors.append("required_field_is_empty:%s" % path)

    # 4) 엄격 타입 대조 (bool 이 int/float 자리 사칭하면 따로 표시)
    for path, expected_type in (contract.get("field_types") or {}).items():
        found, val = _resolve_path(payload, path)
        if not found or val is None:
            continue
        ok, got = _strict_type_ok(val, expected_type)
        if not ok:
            if isinstance(val, bool) and expected_type in ("int", "float", "num"):
                errors.append("bool_pretending_to_%s:%s" % (expected_type, path))
            else:
                errors.append("type_mismatch:%s:expected=%s:actual=%s" % (path, expected_type, got))

    # 5) 허용값(enum) · 접두사 · 범위 · 상수 · 길이 · 여분 키
    for path, allowed in (contract.get("enums") or {}).items():
        found, val = _resolve_path(payload, path)
        if found and val is not None and val not in allowed:
            errors.append("enum_mismatch:%s:value=%r:allowed=%r" % (path, val, list(allowed)))

    for path, prefixes in (contract.get("prefixes") or {}).items():
        found, val = _resolve_path(payload, path)
        if found and isinstance(val, str) and not any(val.startswith(p) for p in prefixes):
            errors.append("prefix_mismatch:%s:value=%r" % (path, val[:48]))

    for path, bounds in (contract.get("ranges") or {}).items():
        found, val = _resolve_path(payload, path)
        if found and isinstance(val, (int, float)) and not isinstance(val, bool):
            lo, hi = bounds
            if val < lo or val > hi:
                errors.append("out_of_range:%s:value=%r:min=%r:max=%r" % (path, val, lo, hi))

    for path, expected_val in (contract.get("const_fields") or {}).items():
        found, val = _resolve_path(payload, path)
        if not found:
            errors.append("missing_required_field:%s" % path)
            continue
        if type(val) is not type(expected_val) or val != expected_val:
            errors.append("const_mismatch:%s:expected=%r:actual=%r" % (path, expected_val, val))

    for path, n in (contract.get("list_len_eq") or {}).items():
        found, val = _resolve_path(payload, path)
        if found and isinstance(val, (list, tuple)) and len(val) != n:
            errors.append("list_length_mismatch:%s:expected=%d:actual=%d" % (path, n, len(val)))

    for path, n in (contract.get("list_len_min") or {}).items():
        found, val = _resolve_path(payload, path)
        if found and isinstance(val, (list, tuple)) and len(val) < n:
            errors.append("list_length_min_mismatch:%s:minimum=%d:actual=%d" % (path, n, len(val)))

    allowed_keys = contract.get("allowed_keys")
    if allowed_keys:
        allowed_set = set(allowed_keys)
        for k in payload:
            if k not in allowed_set:
                errors.append("extraneous_key:%s" % k)

    return _fmt_result(len(errors) == 0, cid, expected_ver, actual_ver, errors)


def _fmt_result(ok: bool, contract_id: str, expected_version: Any, actual_version: Any,
                errors: List[str]) -> Dict[str, Any]:
    return {
        "ok": bool(ok),
        "verdict": "PASS" if ok else "REJECT",
        "contract_id": contract_id,
        "expected_version": expected_version,
        "actual_version": actual_version,
        "errors": list(errors),
    }


# ---------------------------------------------------------------------------
# 라이브 계약 정의 (실제 모듈 출력 모양과 1:1)
# ---------------------------------------------------------------------------

# P1 — zero_token_diag_matcher.diagnose() : 키 6개 고정
CONTRACT_ZERO_DIAG = {
    "contract_id": "zero_diag_result_v1",
    "required_fields": ["matched", "cause", "fix_hint", "rollback_env", "source", "confidence"],
    "non_empty_fields": ["cause", "fix_hint", "source"],
    "field_types": {
        "matched": "bool", "cause": "str", "fix_hint": "str",
        "rollback_env": "str", "source": "str", "confidence": "float",
    },
    "prefixes": {"source": ["regression_cases:", "regression_latch:", "builtin",
                            "lessons_work_core.md", "none", "rollback"]},
    "ranges": {"confidence": [0.0, 1.0]},
    "allowed_keys": ["matched", "cause", "fix_hint", "rollback_env", "source", "confidence"],
}

CONTRACT_ZERO_STATUS = {
    "contract_id": "zero_diag_status_v1",
    "required_fields": [
        "schema", "enabled", "rollback_env", "state_dir", "pattern_count", "learned",
        "llm_calls", "readonly",
        "learned.regression_cases", "learned.regression_latch", "learned.lessons_lines",
        "learned.lessons_reasons", "learned.lessons_reason_names",
    ],
    "non_empty_fields": ["schema", "rollback_env", "state_dir"],
    "field_types": {
        "schema": "str", "enabled": "bool", "rollback_env": "str", "state_dir": "str",
        "pattern_count": "int", "learned": "dict", "llm_calls": "int", "readonly": "bool",
        "learned.regression_cases": "int", "learned.regression_latch": "int",
        "learned.lessons_lines": "int", "learned.lessons_reasons": "int",
        "learned.lessons_reason_names": "list",
    },
    "const_fields": {"readonly": True, "llm_calls": 0},
    "ranges": {"pattern_count": [15, 1000]},
    "allowed_keys": ["schema", "enabled", "rollback_env", "state_dir", "pattern_count",
                     "learned", "llm_calls", "readonly", "note"],
}

# P2 — boss_card_3line.build_card() : 3줄 카드 + facts
CONTRACT_CARD = {
    "contract_id": "boss_card_v1",
    "expected_version": "1.0.0",
    "version_field": "version",
    "required_fields": [
        "ok", "enabled", "version", "lines", "text", "errors", "facts",
        "facts.generated_epoch", "facts.sources", "facts.proposals_counts", "facts.queue_counts",
        "facts.sources.scorecard", "facts.sources.queue_counts", "facts.sources.block_triage",
        "facts.sources.regression", "facts.sources.ask_pending", "facts.sources.map5_gaps",
        "facts.sources.proposals_scanned",
        "facts.proposals_counts.boss_wait", "facts.proposals_counts.exit48",
        "facts.proposals_counts.coord_wait", "facts.proposals_counts.dev_wait",
        "facts.proposals_counts.other", "facts.proposals_counts.approved_cleanup",
    ],
    "non_empty_fields": ["version", "lines", "text"],
    "field_types": {
        "ok": "bool", "enabled": "bool", "version": "str", "lines": "list",
        "text": "str", "errors": "list", "facts": "dict",
        "facts.generated_epoch": "num", "facts.sources": "dict",
        "facts.proposals_counts": "dict", "facts.queue_counts": "dict",
        "facts.sources.scorecard": "bool", "facts.sources.queue_counts": "bool",
        "facts.sources.block_triage": "bool", "facts.sources.regression": "bool",
        "facts.sources.ask_pending": "bool", "facts.sources.map5_gaps": "bool",
        "facts.sources.proposals_scanned": "int",
        "facts.proposals_counts.boss_wait": "int", "facts.proposals_counts.exit48": "int",
        "facts.proposals_counts.coord_wait": "int", "facts.proposals_counts.dev_wait": "int",
        "facts.proposals_counts.other": "int", "facts.proposals_counts.approved_cleanup": "int",
    },
    "const_fields": {"enabled": True},
    "list_len_eq": {"lines": 3},
    "allowed_keys": ["ok", "enabled", "version", "lines", "text", "errors", "facts"],
}

# P3 — jobcard_chain_hook : 입력 카드/검증결과 + 출력 플랜
CONTRACT_JOBCARD_CARD = {
    "contract_id": "jobcard_card_v1",
    "required_fields": ["req_id", "input_sha", "downstream_tickets"],
    "non_empty_fields": ["req_id", "input_sha", "downstream_tickets"],
    "field_types": {"req_id": "str", "input_sha": "str", "downstream_tickets": "list"},
}

CONTRACT_JOBCARD_VERIFY = {
    "contract_id": "jobcard_verify_result_v1",
    "required_fields": ["req_id", "input_sha", "verify_rc", "artifact_sha"],
    "non_empty_fields": ["req_id", "input_sha", "artifact_sha"],
    "field_types": {"req_id": "str", "input_sha": "str", "verify_rc": "int", "artifact_sha": "list"},
}

CONTRACT_JOBCARD_PLAN_PASS = {
    "contract_id": "jobcard_plan_pass_v1",
    "expected_version": "1.0.0",
    "version_field": "version",
    "required_fields": [
        "ok", "actions", "blocked_reasons", "chain_stopped", "enabled", "version",
        "req_id", "input_sha", "verify_rc", "artifact_count",
    ],
    "non_empty_fields": ["version", "req_id", "input_sha"],
    "field_types": {
        "ok": "bool", "actions": "list", "blocked_reasons": "list", "chain_stopped": "bool",
        "enabled": "bool", "version": "str", "req_id": "str", "input_sha": "str",
        "verify_rc": "int", "artifact_count": "int",
    },
    "const_fields": {"ok": True, "chain_stopped": False, "enabled": True, "verify_rc": 0, "artifact_count": 1},
    "list_len_eq": {"actions": 4, "blocked_reasons": 0},
    "allowed_keys": ["ok", "actions", "blocked_reasons", "chain_stopped", "enabled", "version",
                     "req_id", "input_sha", "verify_rc", "artifact_count", "at"],
}

CONTRACT_JOBCARD_PLAN_BLOCKED = {
    "contract_id": "jobcard_plan_blocked_v1",
    "expected_version": "1.0.0",
    "version_field": "version",
    "required_fields": [
        "ok", "actions", "blocked_reasons", "chain_stopped", "withheld", "enabled",
        "version", "req_id", "input_sha",
    ],
    "non_empty_fields": ["version"],
    "field_types": {
        "ok": "bool", "actions": "list", "blocked_reasons": "list", "chain_stopped": "bool",
        "withheld": "list", "enabled": "bool", "version": "str", "req_id": "str", "input_sha": "str",
    },
    "const_fields": {"ok": False, "chain_stopped": True, "enabled": True},
    "list_len_eq": {"actions": 0, "withheld": 4},
    "list_len_min": {"blocked_reasons": 1},
    "allowed_keys": ["ok", "actions", "blocked_reasons", "chain_stopped", "withheld", "enabled",
                     "version", "req_id", "input_sha", "verify_rc", "at"],
}

CONTRACT_ACTION_STATE = {
    "contract_id": "jobcard_action_state_update_v1",
    "expected_version": "1.0.0",
    "version_field": "version",
    "required_fields": ["step", "type", "req_id", "input_sha", "from_state", "to_state",
                        "verify_rc", "artifact_count", "artifact_sha", "source", "version"],
    "non_empty_fields": ["type", "req_id", "input_sha", "from_state", "to_state", "source", "version"],
    "field_types": {
        "step": "int", "type": "str", "req_id": "str", "input_sha": "str",
        "from_state": "str", "to_state": "str", "verify_rc": "int",
        "artifact_count": "int", "artifact_sha": "list", "source": "str", "version": "str",
    },
    "const_fields": {"step": 1, "type": "state_update", "verify_rc": 0, "source": "jobcard_chain_hook"},
    "allowed_keys": ["step", "type", "req_id", "input_sha", "from_state", "to_state",
                     "verify_rc", "artifact_count", "artifact_sha", "source", "version", "at"],
}

CONTRACT_ACTION_LESSON = {
    "contract_id": "jobcard_action_lesson_line_v1",
    "required_fields": ["step", "type", "req_id", "input_sha", "kind", "line"],
    "non_empty_fields": ["type", "req_id", "input_sha", "kind", "line"],
    "field_types": {
        "step": "int", "type": "str", "req_id": "str", "input_sha": "str",
        "kind": "str", "line": "str",
    },
    "const_fields": {"step": 2, "type": "lesson_line"},
    "allowed_keys": ["step", "type", "req_id", "input_sha", "kind", "line"],
}

CONTRACT_ACTION_PROMOTE = {
    "contract_id": "jobcard_action_promote_tickets_v1",
    "required_fields": ["step", "type", "req_id", "input_sha", "from_state", "to_state",
                        "target_tickets", "count", "unblocked_by"],
    "non_empty_fields": ["type", "req_id", "input_sha", "from_state", "to_state", "unblocked_by"],
    "field_types": {
        "step": "int", "type": "str", "req_id": "str", "input_sha": "str",
        "from_state": "str", "to_state": "str", "target_tickets": "list",
        "count": "int", "unblocked_by": "str",
    },
    "const_fields": {"step": 3, "type": "promote_tickets"},
    "allowed_keys": ["step", "type", "req_id", "input_sha", "from_state", "to_state",
                     "target_tickets", "count", "unblocked_by"],
}

CONTRACT_NOTIFY_PAYLOAD = {
    "contract_id": "jobcard_notify_payload_v1",
    "required_fields": ["kind", "req_id", "input_sha12", "state", "artifact_count",
                        "promoted_tickets", "lesson", "text"],
    "non_empty_fields": ["kind", "req_id", "input_sha12", "state", "lesson", "text"],
    "field_types": {
        "kind": "str", "req_id": "str", "input_sha12": "str", "state": "str",
        "artifact_count": "int", "promoted_tickets": "list", "lesson": "str", "text": "str",
    },
    "const_fields": {"kind": "jobcard_chain_done"},
    "allowed_keys": ["kind", "req_id", "input_sha12", "state", "artifact_count",
                     "promoted_tickets", "lesson", "text", "at"],
}

CONTRACT_ACTION_NOTIFY = {
    "contract_id": "jobcard_action_notify_v1",
    "required_fields": ["step", "type", "channel", "req_id", "input_sha", "payload"],
    "non_empty_fields": ["type", "channel", "req_id", "input_sha"],
    "field_types": {
        "step": "int", "type": "str", "channel": "str", "req_id": "str",
        "input_sha": "str", "payload": "dict",
    },
    "const_fields": {"step": 4, "type": "notify"},
    "allowed_keys": ["step", "type", "channel", "req_id", "input_sha", "payload"],
}

# P4 — alarmed_bridge.evaluate_bridges() : status/report 스키마
ALARMED_STATUSES = ["SAFE_TO_DELETE", "ACTIVE", "WATCHING", "HOLD", "UNKNOWN"]

_BIG = 10 ** 9
CONTRACT_ALARMED_STATUS = {
    "contract_id": "alarmed_bridge_status_v1",
    "expected_version": "1.1.0",
    "version_field": "version",
    "required_fields": [
        "ok", "enabled", "version", "generated_at", "generated_at_kst", "threshold_days",
        "state_dir", "hits_log", "hits_log_exists", "hits_log_bad_lines", "registry_bad",
        "summary", "bridges",
        "summary.total", "summary.safe_to_delete", "summary.active", "summary.watching",
        "summary.hold", "summary.unknown", "summary.ban_drafts",
    ],
    "non_empty_fields": ["version", "generated_at", "generated_at_kst", "state_dir", "hits_log"],
    "field_types": {
        "ok": "bool", "enabled": "bool", "version": "str",
        "generated_at": "str", "generated_at_kst": "str", "threshold_days": "int",
        "state_dir": "str", "hits_log": "str", "hits_log_exists": "bool",
        "hits_log_bad_lines": "int", "registry_bad": "int", "summary": "dict", "bridges": "list",
        "summary.total": "int", "summary.safe_to_delete": "int", "summary.active": "int",
        "summary.watching": "int", "summary.hold": "int", "summary.unknown": "int",
        "summary.ban_drafts": "int",
    },
    "const_fields": {"ok": True, "enabled": True, "threshold_days": 7},
    "ranges": {
        "threshold_days": [1, 365], "hits_log_bad_lines": [0, _BIG], "registry_bad": [0, _BIG],
        "summary.total": [0, _BIG], "summary.safe_to_delete": [0, _BIG], "summary.active": [0, _BIG],
        "summary.watching": [0, _BIG], "summary.hold": [0, _BIG], "summary.unknown": [0, _BIG],
        "summary.ban_drafts": [0, _BIG],
    },
    "allowed_keys": ["ok", "enabled", "version", "generated_at", "generated_at_kst",
                     "threshold_days", "state_dir", "hits_log", "hits_log_exists",
                     "hits_log_bad_lines", "registry_bad", "summary", "bridges", "message"],
}

CONTRACT_ALARMED_ENTRY = {
    "contract_id": "alarmed_bridge_entry_v1",
    "required_fields": [
        "bridge_id", "old_name", "new_name", "registered_at", "registered_at_kst",
        "first_seen_kst", "last_hit_at", "last_hit_kst", "last_caller", "hits_total",
        "hits_recent", "zero_hit_days", "observed_days", "threshold_days", "status",
        "safe_to_delete", "delete_allowed", "reason", "message", "ban_draft",
    ],
    "allow_none_fields": ["registered_at", "registered_at_kst", "first_seen_kst", "last_hit_at",
                          "last_hit_kst", "zero_hit_days", "observed_days"],
    "non_empty_fields": ["bridge_id", "reason", "message"],
    "field_types": {
        "bridge_id": "str", "old_name": "str", "new_name": "str",
        "registered_at": "str", "registered_at_kst": "str", "first_seen_kst": "str",
        "last_hit_at": "str", "last_hit_kst": "str", "last_caller": "str",
        "hits_total": "int", "hits_recent": "int", "zero_hit_days": "num",
        "observed_days": "num", "threshold_days": "int", "status": "str",
        "safe_to_delete": "bool", "delete_allowed": "bool", "reason": "str",
        "message": "str", "ban_draft": "str",
    },
    "enums": {"status": ALARMED_STATUSES},
    "const_fields": {"delete_allowed": False},
    "ranges": {
        "hits_total": [0, _BIG], "hits_recent": [0, _BIG], "zero_hit_days": [0.0, 1e6],
        "observed_days": [0.0, 1e6], "threshold_days": [1, 365],
    },
}

# P5 — intake_contract.inspect_pack() → Decision (데이터클래스)
INTAKE_DECISION_FIELDS = ("status", "reason", "idempotency_key", "targets",
                          "queue_revision", "local_verifiers", "elapsed_ms")
INTAKE_DECISION_ATTR_TYPES = {
    "status": "str", "reason": "str", "idempotency_key": "str", "targets": "tuple",
    "queue_revision": "str", "local_verifiers": "tuple", "elapsed_ms": "num",
}
INTAKE_DECISION_STATUSES = ["GO", "WAIT"]

# P6 — cloud_envelope_receipt.parse_envelope() → dict 8키
ENVELOPE_KEYS = ["ok", "status", "reason", "req_id", "base_sha", "kind", "target", "rollback"]
CONTRACT_ENVELOPE = {
    "contract_id": "cloud_envelope_parse_v1",
    "required_fields": list(ENVELOPE_KEYS),
    "field_types": {
        "ok": "bool", "status": "str", "reason": "str", "req_id": "str",
        "base_sha": "str", "kind": "str", "target": "str", "rollback": "str",
    },
    "enums": {"status": ["GO", "WAIT", "REJECTED"]},
    "allowed_keys": list(ENVELOPE_KEYS),
}

CONTRACT_LEDGER_ROW = {
    "contract_id": "cloud_comm_ledger_row_v1",
    "required_fields": ["ts", "req_id", "kind", "base_sha", "status", "source", "reason"],
    "non_empty_fields": ["ts", "req_id", "kind", "status"],
    "field_types": {
        "ts": "str", "req_id": "str", "kind": "str", "base_sha": "str",
        "status": "str", "source": "str", "reason": "str",
    },
    "allowed_keys": ["ts", "req_id", "kind", "base_sha", "status", "source", "reason"],
}


# ---------------------------------------------------------------------------
# 수집기(Acc) — 쌍별 검사 결과 누적
# ---------------------------------------------------------------------------

class _Acc:
    def __init__(self, pair_id: str, title: str, producer: str, consumer: str, boundary: str):
        self.pair_id = pair_id
        self.title = title
        self.producer = producer
        self.consumer = consumer
        self.boundary = boundary
        self.errors: List[str] = []
        self.notes: List[str] = []
        self.checks = 0
        self.expected_version: Optional[str] = None
        self.actual_version: Optional[str] = None
        self.version_ok: Optional[bool] = None

    def contract(self, payload: Any, spec: Dict[str, Any], actual_version: Any = _UNSET,
                 label: str = "") -> Dict[str, Any]:
        self.checks += 1
        res = check_contract(payload, spec, actual_version=actual_version)
        for e in res["errors"]:
            self.errors.append(("%s: %s" % (label, e)) if label else e)
        return res

    def expect(self, cond: Any, code: str) -> bool:
        self.checks += 1
        if not cond:
            self.errors.append(code)
        return bool(cond)

    def version(self, expected: str, actual: Any, label: str = "") -> bool:
        self.checks += 1
        self.expected_version = expected
        self.actual_version = actual if isinstance(actual, (str, type(None))) else repr(actual)
        errs = check_version(expected, actual)
        if errs:
            self.version_ok = False
            for e in errs:
                self.errors.append(("%s: %s" % (label, e)) if label else e)
            return False
        if self.version_ok is None:
            self.version_ok = True
        return True

    def note(self, text: str) -> None:
        self.notes.append(text)

    def skip(self, why: str) -> Dict[str, Any]:
        return self._out("SKIP", None, self.notes + [why])

    def result(self) -> Dict[str, Any]:
        return self._out("PASS" if not self.errors else "MISMATCH", not self.errors, self.notes)

    def _out(self, status: str, ok: Any, notes: List[str]) -> Dict[str, Any]:
        return {
            "pair_id": self.pair_id,
            "title": self.title,
            "producer": self.producer,
            "consumer": self.consumer,
            "boundary": self.boundary,
            "status": status,
            "ok": ok,
            "checks": self.checks,
            "errors": list(self.errors),
            "notes": list(notes),
            "expected_version": self.expected_version,
            "actual_version": self.actual_version,
            "version_ok": self.version_ok,
        }


_LOADED_STAT: Dict[str, Tuple[int, int]] = {}


def _import_live(name: str, scripts_dir: Path) -> Any:
    """scripts_dir 에서 라이브 모듈을 import 한다(다른 폴더 캐시·바뀐 파일 캐시는 버림)."""
    sd = Path(scripts_dir).resolve()
    try:
        st = (sd / (name + ".py")).stat()
        want_stat: Optional[Tuple[int, int]] = (st.st_mtime_ns, st.st_size)
    except OSError:
        want_stat = None
    for m in list(_MANAGED_MODULES):
        mod = sys.modules.get(m)
        if mod is None:
            continue
        f = getattr(mod, "__file__", "") or ""
        try:
            same = Path(f).resolve().parent == sd
        except Exception:
            same = False
        if not same:
            del sys.modules[m]
            _LOADED_STAT.pop(m, None)
        elif m == name and want_stat is not None and _LOADED_STAT.get(m) not in (None, want_stat):
            del sys.modules[m]
            _LOADED_STAT.pop(m, None)
    sds = str(sd)
    if sds in sys.path:
        sys.path.remove(sds)
    sys.path.insert(0, sds)
    mod = importlib.import_module(name)
    if want_stat is not None:
        _LOADED_STAT[name] = want_stat
    return mod


# ---------------------------------------------------------------------------
# 6쌍 라이브 계약 검사
# ---------------------------------------------------------------------------

def _pair_p1(sd: Path, st: Path, qr: Path) -> Dict[str, Any]:
    acc = _Acc(
        "P1_zero_diag_output", "zero_token_diag_matcher 진단 출력 스키마",
        "zero_token_diag_matcher.diagnose()", "진단 JSON 소비자(6키 고정 계약)",
        "진단 결과 출력 → 소비자",
    )
    try:
        Z = _import_live("zero_token_diag_matcher", sd)
    except Exception as exc:
        return acc.skip("모듈 import 실패: %s: %s" % (type(exc).__name__, str(exc)[:120]))

    expected = EXPECTED_VERSIONS["zero_token_diag_matcher"]
    acc.version(expected, getattr(Z, "SCHEMA", None), label="module.SCHEMA")

    matcher = Z.DiagMatcher(state_dir=str(st))
    res_known_raw = matcher.diagnose("OperationalError: database is locked")
    res_unknown_raw = matcher.diagnose("zzz_no_such_error_token_qqq 계약검사용 문장")
    status_raw = matcher.status()
    acc.contract(res_known_raw, CONTRACT_ZERO_DIAG, label="known")
    acc.contract(res_unknown_raw, CONTRACT_ZERO_DIAG, label="unknown")
    res_known = res_known_raw if isinstance(res_known_raw, dict) else {}
    res_unknown = res_unknown_raw if isinstance(res_unknown_raw, dict) else {}
    status = status_raw if isinstance(status_raw, dict) else {}
    acc.version(expected, status.get("schema"), label="status.schema")
    acc.contract(status_raw, CONTRACT_ZERO_STATUS, actual_version=status.get("schema"), label="status")

    # 의미 불변식 — 소비자가 기대하는 값
    acc.expect(res_known.get("matched") is True, "known_diagnose_not_matched")
    acc.expect(res_known.get("cause") == "sqlite_locked",
               "known_diagnose_cause_changed:%r" % (res_known.get("cause"),))
    acc.expect(res_unknown.get("matched") is False, "unknown_diagnose_should_not_match")
    if res_unknown.get("matched") is False:
        acc.expect(res_unknown.get("cause") == "UNKNOWN", "unmatched_cause_not_UNKNOWN")
        acc.expect(res_unknown.get("confidence") == 0.0, "unmatched_confidence_not_zero")
    acc.note("알려진 오류 1건(sqlite_locked) + 미지 오류 1건(UNKNOWN) + status 1건 대조")
    return acc.result()


def _pair_p2(sd: Path, st: Path, qr: Path) -> Dict[str, Any]:
    acc = _Acc(
        "P2_boss_card_facts", "boss_card_3line facts·3줄 카드 스키마",
        "boss_card_3line.build_card()", "3줄 카드 소비자(lines 3개 · facts 키)",
        "카드 facts 출력 → 소비자",
    )
    try:
        B = _import_live("boss_card_3line", sd)
    except Exception as exc:
        return acc.skip("모듈 import 실패: %s: %s" % (type(exc).__name__, str(exc)[:120]))

    acc.version(EXPECTED_VERSIONS["boss_card_3line"], getattr(B, "VERSION", None), label="module.VERSION")
    card_raw = B.build_card(st, qr, enabled=True)
    acc.contract(card_raw, CONTRACT_CARD, label="card")
    card = card_raw if isinstance(card_raw, dict) else {}

    acc.expect(card.get("ok") is True, "card_not_ok:%r" % (card.get("errors"),))
    lines = card.get("lines")
    if isinstance(lines, list):
        acc.expect(all(_is_nonempty_str(x) for x in lines), "card_line_blank_or_not_str")
        acc.expect(card.get("text") == "\n".join(lines), "card_text_not_join_of_lines")
    acc.expect(card.get("errors") == [], "card_errors_not_empty")
    facts = card.get("facts") if isinstance(card.get("facts"), dict) else {}
    sources = facts.get("sources") if isinstance(facts.get("sources"), dict) else {}
    acc.expect(sources.get("scorecard") is True, "facts_source_scorecard_false")
    acc.expect(isinstance(facts.get("queue_counts"), dict) and len(facts.get("queue_counts") or {}) > 0,
               "facts_queue_counts_empty")
    prop = facts.get("proposals_counts") if isinstance(facts.get("proposals_counts"), dict) else {}
    acc.expect(sum(int(v) for v in prop.values() if isinstance(v, int)) >= 0, "facts_proposals_counts_negative")
    acc.note("라이브 상태 폴더=%s · 제안함 스캔=%r건" % (st, sources.get("proposals_scanned")))
    return acc.result()


def _pair_p3(sd: Path, st: Path, qr: Path) -> Dict[str, Any]:
    acc = _Acc(
        "P3_jobcard_io", "jobcard_chain_hook 입력/출력 계약",
        "jobcard_chain_hook.make_card()/build_chain_plan()", "연쇄 마감 소비자(4단 actions)",
        "작업카드 입력 → 4단 플랜 출력",
    )
    try:
        J = _import_live("jobcard_chain_hook", sd)
    except Exception as exc:
        return acc.skip("모듈 import 실패: %s: %s" % (type(exc).__name__, str(exc)[:120]))

    acc.version(EXPECTED_VERSIONS["jobcard_chain_hook"], getattr(J, "VERSION", None), label="module.VERSION")
    req_id = "261228-IFACE4-PROBE"
    sha = "a" * 64
    art = "b" * 64
    card = J.make_card(req_id, sha, downstream_tickets=["261228-IFACE4-NEXT"],
                       title="계약 검사용", target="scripts/x.py")
    verify_ok = {"req_id": req_id, "input_sha": sha, "verify_rc": 0, "artifact_sha": [art]}
    acc.contract(card, CONTRACT_JOBCARD_CARD, label="input_card")
    acc.contract(verify_ok, CONTRACT_JOBCARD_VERIFY, label="input_verify")
    acc.expect(bool(HEX64.match(str(card.get("input_sha", "")))), "card_input_sha_not_hex64")

    plan_raw = J.build_chain_plan(card, verify_ok, now="2026-12-28T12:00:00+09:00")
    acc.contract(plan_raw, CONTRACT_JOBCARD_PLAN_PASS, label="plan_pass")
    plan = plan_raw if isinstance(plan_raw, dict) else {}
    actions = plan.get("actions") if isinstance(plan.get("actions"), list) else []
    order = list(getattr(J, "ACTION_ORDER", []))
    acc.expect(order == ["state_update", "lesson_line", "promote_tickets", "notify"],
               "ACTION_ORDER_changed:%r" % (order,))
    acc.expect([a.get("type") for a in actions if isinstance(a, dict)] == order,
               "action_types_or_order_mismatch")
    action_specs = [CONTRACT_ACTION_STATE, CONTRACT_ACTION_LESSON,
                    CONTRACT_ACTION_PROMOTE, CONTRACT_ACTION_NOTIFY]
    if len(actions) == 4:
        for i, (a, spec) in enumerate(zip(actions, action_specs)):
            acc.contract(a, spec, label="action%d" % (i + 1))
            acc.expect(isinstance(a.get("step"), int) and a.get("step") == i + 1, "action_step_mismatch:%d" % (i + 1))
            acc.expect(a.get("req_id") == req_id, "action_req_id_mismatch:%d" % (i + 1))
            acc.expect(a.get("input_sha") == sha, "action_input_sha_mismatch:%d" % (i + 1))
        notify_payload = actions[3].get("payload")
        acc.contract(notify_payload, CONTRACT_NOTIFY_PAYLOAD, label="notify_payload")
        if isinstance(notify_payload, dict):
            acc.expect(notify_payload.get("input_sha12") == sha[:12], "notify_input_sha12_mismatch")
            acc.expect(notify_payload.get("promoted_tickets") == ["261228-IFACE4-NEXT"], "notify_promoted_tickets_mismatch")
        promo = actions[2]
        if isinstance(promo, dict):
            acc.expect(promo.get("count") == len(promo.get("target_tickets") or []), "promote_count_mismatch")
            acc.expect(promo.get("target_tickets") == ["261228-IFACE4-NEXT"], "promote_targets_mismatch")
    else:
        acc.expect(False, "actions_count_not_4:%d" % len(actions))

    # 차단 경로 1 — rc=1
    plan_block_raw = J.build_chain_plan(card, dict(verify_ok, verify_rc=1))
    acc.contract(plan_block_raw, CONTRACT_JOBCARD_PLAN_BLOCKED, label="plan_block_rc1")
    plan_block = plan_block_raw if isinstance(plan_block_raw, dict) else {}
    acc.expect("verify_rc_not_zero" in (plan_block.get("blocked_reasons") or []), "blocked_reason_missing_verify_rc_not_zero")
    acc.expect(plan_block.get("withheld") == order, "blocked_withheld_not_ACTION_ORDER")
    # 차단 경로 2 — SHA 불일치
    plan_sha_raw = J.build_chain_plan(card, dict(verify_ok, input_sha="c" * 64))
    acc.contract(plan_sha_raw, CONTRACT_JOBCARD_PLAN_BLOCKED, label="plan_block_sha")
    plan_sha = plan_sha_raw if isinstance(plan_sha_raw, dict) else {}
    acc.expect("input_sha_mismatch" in (plan_sha.get("blocked_reasons") or []), "blocked_reason_missing_input_sha_mismatch")
    # 차단 경로 3 — bool 을 rc 로 넣으면 엄격 정수 0 이 아니므로 막아야 함
    plan_bool = J.build_chain_plan(card, dict(verify_ok, verify_rc=False))
    plan_bool = plan_bool if isinstance(plan_bool, dict) else {}
    acc.expect(plan_bool.get("ok") is False and "verify_rc_not_zero" in (plan_bool.get("blocked_reasons") or []),
               "bool_rc_not_blocked")
    acc.note("정상 1건 + 차단 3건(rc=1 · SHA 불일치 · bool rc) 대조")
    return acc.result()


def _pair_p4(sd: Path, st: Path, qr: Path) -> Dict[str, Any]:
    acc = _Acc(
        "P4_alarmed_bridge_status", "alarmed_bridge status/report 스키마",
        "alarmed_bridge.evaluate_bridges()", "0건 판정 보고 소비자(summary · bridges[])",
        "다리 판정 출력 → 보고 소비자",
    )
    try:
        A = _import_live("alarmed_bridge", sd)
    except Exception as exc:
        return acc.skip("모듈 import 실패: %s: %s" % (type(exc).__name__, str(exc)[:120]))

    acc.version(EXPECTED_VERSIONS["alarmed_bridge"], getattr(A, "VERSION", None), label="module.VERSION")
    res_raw = A.evaluate_bridges(state_dir=st, zero_days=7)
    acc.contract(res_raw, CONTRACT_ALARMED_STATUS, label="status")
    res = res_raw if isinstance(res_raw, dict) else {}

    summary = res.get("summary") if isinstance(res.get("summary"), dict) else {}
    bridges = res.get("bridges") if isinstance(res.get("bridges"), list) else []
    total = summary.get("total")
    acc.expect(total == len(bridges), "summary_total_not_len_bridges:%r vs %d" % (total, len(bridges)))
    cats = ("safe_to_delete", "active", "watching", "hold", "unknown")
    if all(isinstance(summary.get(k), int) for k in cats) and isinstance(total, int):
        acc.expect(sum(summary[k] for k in cats) == total, "summary_categories_sum_mismatch")
    if isinstance(summary.get("ban_drafts"), int) and isinstance(total, int):
        acc.expect(0 <= summary["ban_drafts"] <= total, "summary_ban_drafts_out_of_range")

    for i, entry in enumerate(bridges[:20]):
        acc.contract(entry, CONTRACT_ALARMED_ENTRY, label="bridge%d" % i)
        if isinstance(entry, dict):
            acc.expect(entry.get("safe_to_delete") is (entry.get("status") == "SAFE_TO_DELETE"),
                       "bridge_safe_to_delete_flag_mismatch:%d" % i)
    if not bridges:
        acc.note("라이브 다리 0개 — summary 불변식·빈 목록 스키마 확인(항목 스키마는 격리 시험에서 확인)")
    else:
        acc.note("라이브 다리 %d개 항목 스키마 대조" % min(len(bridges), 20))

    try:
        txt_status = A.format_status(res)
        txt_report = A.format_report(res)
        acc.expect(isinstance(txt_status, str) and bool(txt_status.strip()), "format_status_not_str")
        acc.expect(isinstance(txt_report, str) and bool(txt_report.strip()), "format_report_not_str")
    except Exception as exc:
        acc.expect(False, "format_output_exception:%s:%s" % (type(exc).__name__, str(exc)[:80]))
    return acc.result()


def _check_decision(acc: _Acc, dec: Any, label: str) -> None:
    acc.checks += 1
    for name in INTAKE_DECISION_FIELDS:
        if not hasattr(dec, name):
            acc.errors.append("%s: missing_attr:%s" % (label, name))
            continue
        val = getattr(dec, name)
        if val is None:
            acc.errors.append("%s: attr_is_none:%s" % (label, name))
            continue
        ok, got = _strict_type_ok(val, INTAKE_DECISION_ATTR_TYPES[name])
        if not ok:
            if isinstance(val, bool) and INTAKE_DECISION_ATTR_TYPES[name] in ("int", "float", "num"):
                acc.errors.append("%s: bool_pretending_to_%s:%s" % (label, INTAKE_DECISION_ATTR_TYPES[name], name))
            else:
                acc.errors.append("%s: type_mismatch:%s:expected=%s:actual=%s" % (label, name, INTAKE_DECISION_ATTR_TYPES[name], got))
    status = getattr(dec, "status", None)
    if status is not None and status not in INTAKE_DECISION_STATUSES:
        acc.errors.append("%s: enum_mismatch:status:value=%r" % (label, status))
    reason = getattr(dec, "reason", None)
    if isinstance(reason, str) and not reason.strip():
        acc.errors.append("%s: required_field_is_empty:reason" % label)
    for tname in ("targets", "local_verifiers"):
        tval = getattr(dec, tname, None)
        if isinstance(tval, tuple) and not all(isinstance(x, str) for x in tval):
            acc.errors.append("%s: tuple_item_not_str:%s" % (label, tname))
    ems = getattr(dec, "elapsed_ms", None)
    if isinstance(ems, (int, float)) and not isinstance(ems, bool) and not (0.0 <= ems <= 1e9):
        acc.errors.append("%s: out_of_range:elapsed_ms:%r" % (label, ems))


def _pair_p5(sd: Path, st: Path, qr: Path) -> Dict[str, Any]:
    acc = _Acc(
        "P5_intake_decision", "intake_contract Decision ↔ codepack_conveyor.intake_probe",
        "intake_contract.inspect_pack()", "codepack_conveyor.intake_probe() (실제 호출 연결)",
        "Decision 7필드 → 소비자 속성 읽기",
    )
    try:
        IC = _import_live("intake_contract", sd)
    except Exception as exc:
        return acc.skip("intake_contract import 실패: %s: %s" % (type(exc).__name__, str(exc)[:120]))

    # 버전 상수는 없음 — Decision 데이터클래스 필드 시그니처를 v1 계약으로 고정한다.
    expected = EXPECTED_VERSIONS["intake_contract"]
    Decision = getattr(IC, "Decision", None)
    fields = tuple(f.name for f in dataclasses.fields(Decision)) if dataclasses.is_dataclass(Decision) else ()
    actual_ver = expected if fields == INTAKE_DECISION_FIELDS else "decision_fields:%r" % (fields,)
    acc.version(expected, actual_ver, label="Decision.fields_signature")

    blob = b"not-a-zip-contract-probe"
    sha = hashlib.sha256(blob).hexdigest()
    cases = [
        ("disabled", dict(filename="not.zip", blob=b"x", expected_sha256="0" * 64, scope=None,
                          current_targets={}, queue_view=None, enabled=False, budget_seconds=1.0),
         "WAIT", "intake_disabled"),
        ("bad_name", dict(filename="not_a_pack.zip", blob=b"x", expected_sha256="0" * 64, scope=None,
                          current_targets={}, queue_view=None, enabled=True, budget_seconds=1.0),
         "WAIT", "name_not_codepack"),
        ("hash_mismatch", dict(filename="CODEPACK_PROBE.zip", blob=blob, expected_sha256="0" * 64,
                               scope=None, current_targets={}, queue_view=None, enabled=True, budget_seconds=1.0),
         "WAIT", "archive_hash_mismatch"),
        ("bad_zip", dict(filename="CODEPACK_PROBE.zip", blob=blob, expected_sha256=sha,
                         scope=None, current_targets={}, queue_view=None, enabled=True, budget_seconds=1.0),
         "WAIT", "invalid_pack_or_policy:BadZipFile"),
    ]
    for label, kw, want_status, want_reason in cases:
        dec = IC.inspect_pack(**kw)
        _check_decision(acc, dec, label)
        acc.expect(getattr(dec, "status", None) == want_status,
                   "%s: status_mismatch:want=%s:got=%r" % (label, want_status, getattr(dec, "status", None)))
        acc.expect(getattr(dec, "reason", None) == want_reason,
                   "%s: reason_mismatch:want=%s:got=%r" % (label, want_reason, getattr(dec, "reason", None)))

    # 실제 소비자 연결: codepack_conveyor.intake_probe() 가 Decision 을 읽어 문자열을 돌려준다.
    try:
        CC = _import_live("codepack_conveyor", sd)
    except Exception as exc:
        return acc.skip("codepack_conveyor import 실패: %s: %s" % (type(exc).__name__, str(exc)[:120]))
    probe = CC.intake_probe("CODEPACK_PROBE.zip", blob, sha)
    acc.expect(isinstance(probe, str) and probe.startswith("WAIT("), "conveyor_probe_not_WAIT_str:%r" % (probe,))
    acc.expect("invalid_pack_or_policy:BadZipFile" in str(probe), "conveyor_probe_reason_missing:%r" % (probe,))
    acc.note("Decision 4경로(꺼짐·이름오류·해시불일치·깨진zip) + conveyor.intake_probe 실제 호출 1건")
    return acc.result()


def _pair_p6(sd: Path, st: Path, qr: Path) -> Dict[str, Any]:
    acc = _Acc(
        "P6_cloud_envelope_to_conveyor", "cloud_envelope_receipt ↔ codepack_conveyor",
        "cloud_envelope_receipt.parse_envelope()/format_status()", "codepack_conveyor (실제 import 소비자)",
        "3줄 봉투 dict → 코드팩 컨베이어",
    )
    try:
        CER = _import_live("cloud_envelope_receipt", sd)
        CC = _import_live("codepack_conveyor", sd)
    except Exception as exc:
        return acc.skip("모듈 import 실패: %s: %s" % (type(exc).__name__, str(exc)[:120]))

    # 버전 상수 없음 — 구조 표지(상수·정규식·상태값)로 v1 계약을 고정한다.
    expected = EXPECTED_VERSIONS["cloud_envelope_receipt"]
    markers_ok = all(hasattr(CER, n) for n in (
        "ALLOWED_KINDS", "REQ_ID_RE", "TERMINAL_APPLIED", "TERMINAL_READY_TO_PLUG",
        "ALLOWED_STATUS_PREFIXES", "DEFAULT_LEDGER", "parse_envelope", "format_status", "upsert_receipt"))
    actual_ver = expected if markers_ok else "markers_missing"
    acc.version(expected, actual_ver, label="module.markers")
    acc.expect(getattr(CC, "VERDICT_READY", None) == "READY_TO_PLUG", "conveyor_VERDICT_READY_changed")
    acc.expect(getattr(CC, "VERDICT_REJECTED", None) == "REJECTED", "conveyor_VERDICT_REJECTED_changed")

    base40 = "a" * 40
    go_text = ("REQ_ID: CODEPACK_IFACE4_PROBE\nBASE_SHA: %s\nKIND: CODEPACK\n"
               "TARGET: scripts/x.py\nROLLBACK: X_V1=0\n" % base40)
    wait_text = ("REQ_ID: CODEPACK_IFACE4_PROBE\nBASE_SHA: UNVERIFIED\nKIND: CODEPACK\n")
    rej_text = "hello"

    go_raw = CER.parse_envelope(go_text)
    acc.contract(go_raw, CONTRACT_ENVELOPE, label="envelope_go")
    go = go_raw if isinstance(go_raw, dict) else {}
    acc.expect(go.get("ok") is True and go.get("status") == "GO", "go_envelope_not_GO:%r" % (go.get("status"),))
    acc.expect(bool(CER.REQ_ID_RE.match(str(go.get("req_id", "")))), "go_req_id_not_REQ_ID_RE")
    acc.expect(go.get("base_sha") == base40, "go_base_sha_not_lower")
    acc.expect(go.get("kind") in CER.ALLOWED_KINDS, "go_kind_not_ALLOWED_KINDS")

    wait_raw = CER.parse_envelope(wait_text)
    acc.contract(wait_raw, CONTRACT_ENVELOPE, label="envelope_wait")
    wait = wait_raw if isinstance(wait_raw, dict) else {}
    acc.expect(wait.get("ok") is True and wait.get("status") == "WAIT", "unverified_envelope_not_WAIT:%r" % (wait.get("status"),))

    rej_raw = CER.parse_envelope(rej_text)
    acc.contract(rej_raw, CONTRACT_ENVELOPE, label="envelope_rej")
    rej = rej_raw if isinstance(rej_raw, dict) else {}
    acc.expect(rej.get("ok") is False and rej.get("status") == "REJECTED" and _is_nonempty_str(rej.get("reason")),
               "rejected_envelope_shape_bad")

    # 실제 가로 연결 — 컨베이어가 자기 verdict 문자열을 CER.upsert_receipt(status=...)에 그대로 넘긴다.
    try:
        fmt_ready = CER.format_status(CC.VERDICT_READY)
        fmt_rej = CER.format_status(CC.VERDICT_REJECTED, "bad_zip")
        acc.expect(fmt_ready == "READY_TO_PLUG", "format_status_READY_TO_PLUG_mismatch:%r" % (fmt_ready,))
        acc.expect(fmt_rej == "REJECTED(bad_zip)", "format_status_REJECTED_mismatch:%r" % (fmt_rej,))
    except Exception as exc:
        acc.expect(False, "conveyor_verdict_rejected_by_format_status:%s:%s" % (type(exc).__name__, str(exc)[:80]))

    try:
        sig = inspect.signature(CER.upsert_receipt)
        sig.bind(ledger_path=Path("/tmp/x.tsv"), req_id=str(go.get("req_id")), kind="CODEPACK",
                 base_sha=str(go.get("base_sha")), status=CC.VERDICT_READY,
                 source="NAS:probe", reason="ok")
    except Exception as exc:
        acc.expect(False, "upsert_signature_mismatch:%s:%s" % (type(exc).__name__, str(exc)[:80]))

    # 실제 라이브 원장(CER 이 쓴 줄 → CC.read_ledger 가 읽는 행) — 읽기만 한다.
    ledger = Path(str(getattr(CER, "DEFAULT_LEDGER", "")))
    try:
        rows = CC.read_ledger(ledger) if ledger.exists() else {}
    except Exception as exc:
        rows = {}
        acc.expect(False, "read_ledger_exception:%s:%s" % (type(exc).__name__, str(exc)[:80]))
    if rows:
        bad = 0
        for rid, row in list(rows.items())[:50]:
            res = check_contract(row, CONTRACT_LEDGER_ROW)
            acc.checks += 1
            if not res["ok"]:
                bad += 1
                for e in res["errors"]:
                    acc.errors.append("ledger_row(%s): %s" % (rid, e))
                continue
            if not CER.REQ_ID_RE.match(str(row.get("req_id", ""))):
                bad += 1
                acc.errors.append("ledger_row(%s): req_id_not_REQ_ID_RE" % rid)
            if row.get("kind") not in CER.ALLOWED_KINDS:
                bad += 1
                acc.errors.append("ledger_row(%s): kind_not_ALLOWED_KINDS:%r" % (rid, row.get("kind")))
            if not str(row.get("status", "")).startswith(tuple(CER.ALLOWED_STATUS_PREFIXES)):
                bad += 1
                acc.errors.append("ledger_row(%s): status_prefix_not_allowed:%r" % (rid, row.get("status")))
        acc.note("라이브 원장 %d행 중 %d행 스키마 대조(오류 %d행)" % (min(len(rows), 50), min(len(rows), 50) - bad, bad))
    else:
        acc.note("라이브 원장 비어 있음 또는 없음 — 봉투 dict 스키마만 확인")
    return acc.result()


PAIRS: List[Tuple[str, str, Callable[[Path, Path, Path], Dict[str, Any]]]] = [
    ("P1_zero_diag_output", "zero_token_diag_matcher 진단 출력 스키마", _pair_p1),
    ("P2_boss_card_facts", "boss_card_3line facts·3줄 카드 스키마", _pair_p2),
    ("P3_jobcard_io", "jobcard_chain_hook 입력/출력 계약", _pair_p3),
    ("P4_alarmed_bridge_status", "alarmed_bridge status/report 스키마", _pair_p4),
    ("P5_intake_decision", "intake_contract Decision ↔ codepack_conveyor.intake_probe", _pair_p5),
    ("P6_cloud_envelope_to_conveyor", "cloud_envelope_receipt ↔ codepack_conveyor", _pair_p6),
]


# ---------------------------------------------------------------------------
# 전체 실행
# ---------------------------------------------------------------------------

def run_checks(scripts_dir: Optional[Path] = None, state_dir: Optional[Path] = None,
               queue_root: Optional[Path] = None, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    e = os.environ if env is None else env
    sd = Path(scripts_dir) if scripts_dir else _scripts_dir(e)
    st = Path(state_dir) if state_dir else _state_dir(e)
    qr = Path(queue_root) if queue_root else _queue_root(e)

    results: List[Dict[str, Any]] = []
    for pair_id, _title, fn in PAIRS:
        try:
            res = fn(sd, st, qr)
        except Exception as exc:  # 예상 못 한 예외도 통과시키지 않는다
            res = {
                "pair_id": pair_id, "title": _title, "producer": "", "consumer": "", "boundary": "",
                "status": "ERROR", "ok": False, "checks": 0,
                "errors": ["exception:%s:%s" % (type(exc).__name__, str(exc)[:160])],
                "notes": [], "expected_version": None, "actual_version": None, "version_ok": None,
            }
        results.append(res)

    passed = sum(1 for r in results if r["status"] == "PASS")
    mismatch = sum(1 for r in results if r["status"] in ("MISMATCH", "ERROR"))
    skipped = sum(1 for r in results if r["status"] == "SKIP")
    total_checks = sum(int(r.get("checks") or 0) for r in results)
    total_errors = sum(len(r.get("errors") or []) for r in results)
    ok = mismatch == 0 and skipped == 0

    return {
        "ok": ok,
        "enabled": True,
        "schema": SCHEMA,
        "version": VERSION,
        "rollback_env": ROLLBACK_SPEC,
        "generated_at": _now_kst_iso(),
        "scripts_dir": str(sd),
        "state_dir": str(st),
        "queue_root": str(qr),
        "verdict": "PASS" if ok else ("MISMATCH" if mismatch else "INCOMPLETE"),
        "summary": {
            "pairs": len(results), "pass": passed, "mismatch": mismatch, "skip": skipped,
            "checks": total_checks, "errors": total_errors,
        },
        "pairs": results,
    }


def rollback_report() -> Dict[str, Any]:
    return {
        "ok": True, "enabled": False, "skipped": True, "schema": SCHEMA, "version": VERSION,
        "rollback_env": ROLLBACK_SPEC, "verdict": "SKIPPED", "generated_at": _now_kst_iso(),
        "summary": {"pairs": 0, "pass": 0, "mismatch": 0, "skip": 0, "checks": 0, "errors": 0},
        "pairs": [],
    }


def _format_human(report: Dict[str, Any]) -> str:
    s = report.get("summary") or {}
    lines = []
    if not report.get("enabled"):
        lines.append("계약 검사: 꺼짐 (%s)" % ROLLBACK_SPEC)
        return "\n".join(lines)
    lines.append("부품 간 계약 검사 — %s · %d쌍 중 PASS %d · 불일치 %d · 건너뜀 %d · 세부 검사 %d건"
                 % (report.get("verdict"), s.get("pairs", 0), s.get("pass", 0),
                    s.get("mismatch", 0), s.get("skip", 0), s.get("checks", 0)))
    for r in report.get("pairs", []):
        lines.append("  [%s] %s — %s (검사 %d건%s)"
                     % (r.get("status"), r.get("pair_id"), r.get("title"), r.get("checks", 0),
                        "" if not r.get("errors") else ", 오류 %d" % len(r["errors"])))
        if r.get("expected_version") or r.get("actual_version"):
            lines.append("        버전 기대=%s / 실제=%s" % (r.get("expected_version"), r.get("actual_version")))
        for e in r.get("errors") or []:
            lines.append("        ! %s" % e)
        for n in r.get("notes") or []:
            lines.append("        · %s" % n)
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 격리 자체 시험 (라이브 모듈·상태 안 읽음 · 전부 메모리 픽스처)
# ---------------------------------------------------------------------------

def _valid_zero_diag() -> Dict[str, Any]:
    return {"matched": True, "cause": "sqlite_locked", "fix_hint": "힌트",
            "rollback_env": "RESEARCH_DB_BUSY_TIMEOUT_V1=0", "source": "builtin", "confidence": 0.95}


def _valid_card() -> Dict[str, Any]:
    return {
        "ok": True, "enabled": True, "version": "1.0.0",
        "lines": ["① 좋아진 숫자: 완료 1건", "② 막힌 곳 없음", "③ 결재할 건 없음"],
        "text": "① 좋아진 숫자: 완료 1건\n② 막힌 곳 없음\n③ 결재할 건 없음",
        "errors": [],
        "facts": {
            "generated_epoch": 1798426556.7,
            "sources": {"scorecard": True, "queue_counts": True, "block_triage": True,
                        "regression": True, "ask_pending": True, "map5_gaps": False,
                        "proposals_scanned": 3},
            "proposals_counts": {"boss_wait": 0, "exit48": 0, "coord_wait": 1,
                                 "dev_wait": 2, "other": 0, "approved_cleanup": 0},
            "queue_counts": {"대기": 1, "진행중": 1},
        },
    }


def _valid_plan_pass() -> Dict[str, Any]:
    sha = "a" * 64
    rid = "261228-TEST"
    return {
        "ok": True, "actions": [
            {"step": 1, "type": "state_update", "req_id": rid, "input_sha": sha,
             "from_state": "RUNNING", "to_state": "CANDIDATE_DONE", "verify_rc": 0,
             "artifact_count": 1, "artifact_sha": ["b" * 64], "source": "jobcard_chain_hook",
             "version": "1.0.0"},
            {"step": 2, "type": "lesson_line", "req_id": rid, "input_sha": sha,
             "kind": "lesson", "line": "[검증완료] x"},
            {"step": 3, "type": "promote_tickets", "req_id": rid, "input_sha": sha,
             "from_state": "WAITING_PREDECESSOR", "to_state": "READY",
             "target_tickets": ["261228-NEXT"], "count": 1, "unblocked_by": rid},
            {"step": 4, "type": "notify", "channel": "사내연락망", "req_id": rid, "input_sha": sha,
             "payload": {"kind": "jobcard_chain_done", "req_id": rid, "input_sha12": sha[:12],
                         "state": "CANDIDATE_DONE", "artifact_count": 1,
                         "promoted_tickets": ["261228-NEXT"], "lesson": "x", "text": "y"}},
        ],
        "blocked_reasons": [], "chain_stopped": False, "enabled": True, "version": "1.0.0",
        "req_id": rid, "input_sha": sha, "verify_rc": 0, "artifact_count": 1,
    }


def _valid_plan_blocked() -> Dict[str, Any]:
    return {
        "ok": False, "actions": [], "blocked_reasons": ["verify_rc_not_zero"],
        "chain_stopped": True, "withheld": ["state_update", "lesson_line", "promote_tickets", "notify"],
        "enabled": True, "version": "1.0.0", "req_id": "261228-TEST",
        "input_sha": "a" * 64, "verify_rc": 1,
    }


def _valid_alarmed_status() -> Dict[str, Any]:
    return {
        "ok": True, "enabled": True, "version": "1.1.0",
        "generated_at": "2026-12-28T03:00:00+00:00", "generated_at_kst": "2026-12-28T12:00:00+09:00",
        "threshold_days": 7, "state_dir": "/tmp/state", "hits_log": "/tmp/state/hits.jsonl",
        "hits_log_exists": False, "hits_log_bad_lines": 0, "registry_bad": 0,
        "summary": {"total": 0, "safe_to_delete": 0, "active": 0, "watching": 0,
                    "hold": 0, "unknown": 0, "ban_drafts": 0},
        "bridges": [],
    }


def _valid_alarmed_entry() -> Dict[str, Any]:
    return {
        "bridge_id": "legacy_lookup_v1", "old_name": "legacy_lookup", "new_name": "new_lookup",
        "registered_at": "2026-12-18T03:00:00+00:00", "registered_at_kst": "2026-12-18T12:00:00+09:00",
        "first_seen_kst": "2026-12-18T12:00:00+09:00", "last_hit_at": None, "last_hit_kst": None,
        "last_caller": "", "hits_total": 0, "hits_recent": 0, "zero_hit_days": 10.0,
        "observed_days": 10.0, "threshold_days": 7, "status": "SAFE_TO_DELETE",
        "safe_to_delete": True, "delete_allowed": False, "reason": "zero_hits_for_threshold",
        "message": "이제 지워도 안전한 다리 — 0건 10.0일째 (기준 7일 충족)",
        "ban_draft": "03 반례지도 금지 패턴: legacy_lookup 호출 금지",
    }


def _valid_decision() -> types.SimpleNamespace:
    return types.SimpleNamespace(status="WAIT", reason="intake_disabled", idempotency_key="",
                                 targets=(), queue_revision="", local_verifiers=(), elapsed_ms=0.01)


def _valid_envelope() -> Dict[str, Any]:
    return {"ok": True, "status": "GO", "reason": "envelope_valid",
            "req_id": "CODEPACK_PROBE_261228", "base_sha": "a" * 40, "kind": "CODEPACK",
            "target": "scripts/x.py", "rollback": "X_V1=0"}


def _selftest() -> int:
    cases: List[Tuple[str, Callable[[], Tuple[bool, str]]]] = []

    def add(name: str):
        def deco(fn):
            cases.append((name, fn))
            return fn
        return deco

    def _run(payload: Any, spec: Dict[str, Any], av: Any = _UNSET) -> Dict[str, Any]:
        return check_contract(payload, spec, actual_version=av)

    base_contract = {
        "contract_id": "probe_v2", "expected_version": "2.0",
        "required_fields": ["schema_version", "rc", "status", "items"],
        "non_empty_fields": ["status", "items"],
        "field_types": {"schema_version": "str", "rc": "int", "status": "str", "items": "list"},
        "enums": {"status": ["ready", "wait"]},
        "const_fields": {"rc": 0},
        "ranges": {"rc": [0, 0]},
        "allowed_keys": ["schema_version", "rc", "status", "items"],
    }
    good = {"schema_version": "2.0", "rc": 0, "status": "ready", "items": [1]}

    @add("engine_pos_valid_v2")
    def _():
        r = _run(good, base_contract)
        return r["ok"] and r["verdict"] == "PASS", str(r["errors"])

    @add("engine_pos_valid_v1")
    def _():
        c1 = {"contract_id": "legacy_v1", "expected_version": "1.0",
              "required_fields": ["schema_version", "ok"], "field_types": {"schema_version": "str", "ok": "bool"}}
        r = _run({"schema_version": "1.0", "ok": True}, c1)
        return r["ok"], str(r["errors"])

    @add("engine_neg_version_v1_vs_v2")
    def _():
        r = _run(dict(good, schema_version="1.0"), base_contract)
        return (not r["ok"]) and any(e.startswith("schema_version_mismatch:expected=2.0:actual=1.0") for e in r["errors"]), str(r["errors"])

    @add("engine_neg_version_missing")
    def _():
        p = dict(good); p.pop("schema_version")
        r = _run(p, base_contract)
        return (not r["ok"]) and "missing_schema_version" in r["errors"], str(r["errors"])

    @add("engine_neg_version_type")
    def _():
        r = _run(dict(good, schema_version=2), base_contract)
        return (not r["ok"]) and "invalid_schema_version_type:int" in r["errors"], str(r["errors"])

    @add("engine_neg_none_payload")
    def _():
        r = _run(None, base_contract)
        return (not r["ok"]) and r["errors"] == ["payload_is_none"], str(r["errors"])

    @add("engine_neg_non_dict")
    def _():
        r = _run(["x"], base_contract)
        return (not r["ok"]) and r["errors"] == ["payload_not_object:list"], str(r["errors"])

    @add("engine_neg_empty_dict")
    def _():
        r = _run({}, base_contract)
        return (not r["ok"]) and r["errors"] == ["payload_is_empty_object"], str(r["errors"])

    @add("engine_neg_missing_required")
    def _():
        p = dict(good); p.pop("items")
        r = _run(p, base_contract)
        return (not r["ok"]) and "missing_required_field:items" in r["errors"], str(r["errors"])

    @add("engine_neg_required_none")
    def _():
        r = _run(dict(good, status=None), base_contract)
        return (not r["ok"]) and "required_field_is_none:status" in r["errors"], str(r["errors"])

    @add("engine_neg_blank_string")
    def _():
        r = _run(dict(good, status="   "), base_contract)
        return (not r["ok"]) and "required_field_is_empty:status" in r["errors"], str(r["errors"])

    @add("engine_neg_empty_list")
    def _():
        r = _run(dict(good, items=[]), base_contract)
        return (not r["ok"]) and "required_field_is_empty:items" in r["errors"], str(r["errors"])

    @add("engine_neg_type_mismatch")
    def _():
        r = _run(dict(good, rc="0"), base_contract)
        return (not r["ok"]) and any(e.startswith("type_mismatch:rc:expected=int:actual=str") for e in r["errors"]), str(r["errors"])

    @add("engine_neg_bool_for_int_false")
    def _():
        r = _run(dict(good, rc=False), base_contract)
        return (not r["ok"]) and "bool_pretending_to_int:rc" in r["errors"], str(r["errors"])

    @add("engine_neg_bool_for_int_true")
    def _():
        r = _run(dict(good, rc=True), base_contract)
        return (not r["ok"]) and "bool_pretending_to_int:rc" in r["errors"], str(r["errors"])

    @add("engine_neg_bool_for_float")
    def _():
        c = {"contract_id": "f", "required_fields": ["confidence"], "field_types": {"confidence": "float"}}
        r = _run({"confidence": True}, c)
        return (not r["ok"]) and "bool_pretending_to_float:confidence" in r["errors"], str(r["errors"])

    @add("engine_pos_int_for_num")
    def _():
        c = {"contract_id": "n", "required_fields": ["v"], "field_types": {"v": "num"}}
        r = _run({"v": 1}, c)
        return r["ok"], str(r["errors"])

    @add("engine_neg_enum")
    def _():
        r = _run(dict(good, status="bogus"), base_contract)
        return (not r["ok"]) and any(e.startswith("enum_mismatch:status") for e in r["errors"]), str(r["errors"])

    @add("engine_neg_prefix")
    def _():
        c = {"contract_id": "p", "required_fields": ["source"], "field_types": {"source": "str"},
             "prefixes": {"source": ["builtin", "regression_cases:"]}}
        r = _run({"source": "other:x"}, c)
        return (not r["ok"]) and any(e.startswith("prefix_mismatch:source") for e in r["errors"]), str(r["errors"])

    @add("engine_neg_range")
    def _():
        c = {"contract_id": "r", "required_fields": ["confidence"], "field_types": {"confidence": "float"},
             "ranges": {"confidence": [0.0, 1.0]}}
        r = _run({"confidence": 1.7}, c)
        return (not r["ok"]) and any(e.startswith("out_of_range:confidence") for e in r["errors"]), str(r["errors"])

    @add("engine_neg_extraneous_key")
    def _():
        r = _run(dict(good, extra="x"), base_contract)
        return (not r["ok"]) and "extraneous_key:extra" in r["errors"], str(r["errors"])

    @add("engine_neg_list_len")
    def _():
        c = {"contract_id": "l", "required_fields": ["lines"], "field_types": {"lines": "list"},
             "list_len_eq": {"lines": 3}}
        r = _run({"lines": ["a", "b"]}, c)
        return (not r["ok"]) and any(e.startswith("list_length_mismatch:lines:expected=3:actual=2") for e in r["errors"]), str(r["errors"])

    @add("engine_neg_list_len_min")
    def _():
        c = {"contract_id": "m", "required_fields": ["blocked_reasons"], "field_types": {"blocked_reasons": "list"},
             "list_len_min": {"blocked_reasons": 1}}
        r = _run({"blocked_reasons": []}, c)
        return (not r["ok"]) and any(e.startswith("list_length_min_mismatch") for e in r["errors"]), str(r["errors"])

    @add("engine_neg_nested_missing")
    def _():
        r = _run({"facts": {}}, CONTRACT_CARD, av="1.0.0")
        return (not r["ok"]) and "missing_required_field:facts.sources" in r["errors"], str(r["errors"])

    @add("engine_neg_nested_type")
    def _():
        p = _valid_card()
        p["facts"]["proposals_counts"]["boss_wait"] = "3"
        r = _run(p, CONTRACT_CARD)
        return (not r["ok"]) and any(e.startswith("type_mismatch:facts.proposals_counts.boss_wait:expected=int") for e in r["errors"]), str(r["errors"])

    @add("engine_neg_const")
    def _():
        e = _valid_alarmed_entry(); e["delete_allowed"] = True
        r = _run(e, CONTRACT_ALARMED_ENTRY)
        return (not r["ok"]) and any(e_.startswith("const_mismatch:delete_allowed") for e_ in r["errors"]), str(r["errors"])

    @add("engine_neg_tuple_type")
    def _():
        d = _valid_decision(); d.targets = ["x"]
        acc = _Acc("t", "t", "p", "c", "b"); _check_decision(acc, d, "d")
        return any("type_mismatch:targets:expected=tuple:actual=list" in x for x in acc.errors), str(acc.errors)

    @add("engine_check_version_helper")
    def _():
        okv = (check_version("1.0", "1.0") == [] and check_version("1.0", "2.0")[0].startswith("schema_version_mismatch")
               and check_version("1.0", None) == ["missing_schema_version"]
               and check_version("1.0", 1) == ["invalid_schema_version_type:int"])
        return okv, "check_version"

    # --- 경계 계약 픽스처: 정상 PASS + 불일치 차단 --------------------------------

    @add("pair_contract_p1_valid_and_bad")
    def _():
        ok1 = _run(_valid_zero_diag(), CONTRACT_ZERO_DIAG)["ok"]
        bad_conf = _valid_zero_diag(); bad_conf["confidence"] = "0.95"
        bad_miss = _valid_zero_diag(); bad_miss.pop("cause")
        bad_none = _run(None, CONTRACT_ZERO_DIAG)
        ok2 = (not _run(bad_conf, CONTRACT_ZERO_DIAG)["ok"]
               and not _run(bad_miss, CONTRACT_ZERO_DIAG)["ok"]
               and not bad_none["ok"])
        # 계약 버전(SCHEMA)이 v2로 바뀌면 version() 이 차단한다
        acc = _Acc("p", "p", "p", "c", "b"); acc.version("zero_token_diag_matcher_v1", "zero_token_diag_matcher_v2")
        return ok1 and ok2 and acc.version_ok is False, "p1"

    @add("pair_contract_p2_card_valid_and_v2_drift")
    def _():
        ok1 = _run(_valid_card(), CONTRACT_CARD)["ok"]
        card2 = _valid_card(); card2["version"] = "2.0.0"
        r2 = _run(card2, CONTRACT_CARD)
        short = _valid_card(); short["lines"] = short["lines"][:2]
        r3 = _run(short, CONTRACT_CARD)
        ok2 = (not r2["ok"]) and any(e.startswith("schema_version_mismatch:expected=1.0.0:actual=2.0.0") for e in r2["errors"])
        ok3 = (not r3["ok"]) and any(e.startswith("list_length_mismatch:lines") for e in r3["errors"])
        return ok1 and ok2 and ok3, str(r2["errors"] + r3["errors"])

    @add("pair_contract_p3_plan_pass_and_blocked")
    def _():
        ok_pass = _run(_valid_plan_pass(), CONTRACT_JOBCARD_PLAN_PASS)["ok"]
        ok_blk = _run(_valid_plan_blocked(), CONTRACT_JOBCARD_PLAN_BLOCKED)["ok"]
        bad = _valid_plan_pass(); bad["actions"] = bad["actions"][:3]
        r_bad = _run(bad, CONTRACT_JOBCARD_PLAN_PASS)
        bad_rc = _valid_plan_pass(); bad_rc["verify_rc"] = False
        r_bad_rc = _run(bad_rc, CONTRACT_JOBCARD_PLAN_PASS)
        ok2 = (not r_bad["ok"]) and (not r_bad_rc["ok"])
        # 액션 하나 타입 오류
        act = dict(_valid_plan_pass()["actions"][0]); act["verify_rc"] = "0"
        r_act = _run(act, CONTRACT_ACTION_STATE)
        ok3 = (not r_act["ok"]) and any(e.startswith("type_mismatch:verify_rc") for e in r_act["errors"])
        return ok_pass and ok_blk and ok2 and ok3, str(r_bad["errors"] + r_bad_rc["errors"] + r_act["errors"])

    @add("pair_contract_p4_alarmed_status_and_entry")
    def _():
        ok1 = _run(_valid_alarmed_status(), CONTRACT_ALARMED_STATUS)["ok"]
        ok2 = _run(_valid_alarmed_entry(), CONTRACT_ALARMED_ENTRY)["ok"]
        bad_sum = _valid_alarmed_status(); bad_sum["summary"].pop("hold")
        r3 = _run(bad_sum, CONTRACT_ALARMED_STATUS)
        bad_status = _valid_alarmed_entry(); bad_status["status"] = "BOGUS"
        r4 = _run(bad_status, CONTRACT_ALARMED_ENTRY)
        bad_del = _valid_alarmed_entry(); bad_del["delete_allowed"] = True
        r5 = _run(bad_del, CONTRACT_ALARMED_ENTRY)
        ok3 = (not r3["ok"]) and (not r4["ok"]) and (not r5["ok"])
        return ok1 and ok2 and ok3, str(r3["errors"] + r4["errors"] + r5["errors"])

    @add("pair_contract_p5_decision_attrs")
    def _():
        acc = _Acc("p5", "p5", "p", "c", "b"); _check_decision(acc, _valid_decision(), "ok")
        ok1 = not acc.errors
        acc2 = _Acc("p5", "p5", "p", "c", "b"); bad = _valid_decision(); bad.status = "MAYBE"; _check_decision(acc2, bad, "bad")
        acc3 = _Acc("p5", "p5", "p", "c", "b"); miss = _valid_decision(); del miss.targets; _check_decision(acc3, miss, "miss")
        ok2 = any("enum_mismatch:status" in x for x in acc2.errors) and any("missing_attr:targets" in x for x in acc3.errors)
        return ok1 and ok2, str(acc.errors + acc2.errors + acc3.errors)

    @add("pair_contract_p6_envelope")
    def _():
        ok1 = _run(_valid_envelope(), CONTRACT_ENVELOPE)["ok"]
        bad = _valid_envelope(); bad.pop("rollback")
        r2 = _run(bad, CONTRACT_ENVELOPE)
        rej = dict(_valid_envelope(), ok=False, status="REJECTED", reason="header_too_short",
                   req_id="", base_sha="", kind="", target="", rollback="")
        ok3 = _run(rej, CONTRACT_ENVELOPE)["ok"]
        badst = dict(_valid_envelope(), status="OK")
        r4 = _run(badst, CONTRACT_ENVELOPE)
        return ok1 and (not r2["ok"]) and ok3 and (not r4["ok"]), str(r2["errors"] + r4["errors"])

    @add("rollback_flag_logic")
    def _():
        ok = (is_enabled({"INTERFACE_CONTRACT_CHECK_V1": "0"}) is False
              and is_enabled({"INTERFACE_CONTRACT_CHECK_V1": "false"}) is False
              and is_enabled({"INTERFACE_CONTRACT_CHECK_V1": "off"}) is False
              and is_enabled({}) is True
              and is_enabled({"INTERFACE_CONTRACT_CHECK_V1": "1"}) is True)
        rep = rollback_report()
        ok2 = rep["enabled"] is False and rep["verdict"] == "SKIPPED" and rep["pairs"] == [] and rep["ok"] is True
        return ok and ok2, "rollback"

    @add("readonly_self_source_scan")
    def _():
        try:
            src = Path(__file__).read_text(encoding="utf-8")
            tree = ast.parse(src)
        except Exception as exc:
            return False, "read fail: %s" % exc
        bad: List[str] = []
        net = {"urllib", "socket", "subprocess", "http", "ftplib", "smtplib", "requests", "shutil"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] in net:
                        bad.append("import:" + a.name)
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.split(".")[0] in net:
                    bad.append("from:" + node.module)
            elif isinstance(node, ast.Call):
                fn = node.func
                name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                if name in ("unlink", "remove", "rmtree", "replace", "rename", "mkdir", "makedirs",
                            "write_text", "write_bytes", "rmdir"):
                    if name == "remove" and ast.unparse(fn) == "sys.path.remove":
                        continue
                    bad.append("call:" + name)
                if name == "open":
                    mode_args = list(node.args[1:2]) + [kw.value for kw in node.keywords if kw.arg == "mode"]
                    for arg in mode_args:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str) and any(c in arg.value for c in "wa+x"):
                            bad.append("open_write")
        return not bad, "bad=%r" % bad

    @add("stdlib_only_imports")
    def _():
        try:
            src = Path(__file__).read_text(encoding="utf-8")
        except Exception as exc:
            return False, "read fail: %s" % exc
        mods = set(re.findall(r"^(?:import|from)\s+([A-Za-z_][A-Za-z0-9_]*)", src, re.M))
        all_mods = set(sys.stdlib_module_names) | {"__future__"}
        bad = sorted(m for m in mods if m not in all_mods)
        return not bad, "non_stdlib=%r" % bad

    passed = 0
    failed: List[str] = []
    for name, fn in cases:
        try:
            ok, detail = fn()
        except Exception as exc:
            ok, detail = False, "exception:%s:%s" % (type(exc).__name__, exc)
        if ok:
            passed += 1
            print("PASS %s" % name)
        else:
            failed.append("%s :: %s" % (name, detail))
            print("FAIL %s :: %s" % (name, detail))
    print("SELFTEST_SUMMARY pass=%d fail=%d total=%d" % (passed, len(failed), len(cases)))
    return 0 if not failed else 1


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="부품 간 계약 검사 (연결부 불일치 차단 · 0원 · 읽기 전용 · 롤백 %s=0)" % ROLLBACK_ENV)
    ap.add_argument("--json", action="store_true", help="결과를 JSON으로 출력")
    ap.add_argument("--selftest", action="store_true", help="격리 자체 시험 실행")
    ap.add_argument("--list", action="store_true", help="검사 쌍 목록 출력")
    ap.add_argument("--version", action="store_true", help="버전 출력")
    args = ap.parse_args(argv)

    if args.version:
        print("%s %s" % (SCHEMA, VERSION))
        return 0
    if args.list:
        for pid, title, _fn in PAIRS:
            print("%s  %s" % (pid, title))
        return 0
    if args.selftest:
        return _selftest()

    if not is_enabled():
        rep = rollback_report()
        print(json.dumps(rep, ensure_ascii=False, indent=1) if args.json else _format_human(rep))
        return 0

    report = run_checks()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(_format_human(report))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
