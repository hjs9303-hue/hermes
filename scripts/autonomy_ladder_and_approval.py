#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""8+9+25번 흡수 — 고위험 행동 2인 확인 · 자율 권한 계단 · 실행 전 위험 요약
(0원 · 읽기 전용 · 순수 Python stdlib · 네트워크 0 · LLM 0)

[9번 자율 권한 계단]  check_action_permission(agent_tier, action_kind,
                                                evidence_ok=False, approval_token=None)
  일꾼(에이전트)에게 부여된 권한 등급을 4단으로 명시하고, 그 등급을 넘는 행동을
  실행 전에 차단한다.
      READ_ONLY(0)              → 읽기만 (문서 읽기)
      DRAFT_ONLY(1)             → 초안·메모 새로 만들기 (원본 수정 불가)
      SAFE_LOCAL_WRITE(2)       → 일반 스크립트·파일 수정 (백업 전제)
      EXTERNAL_OR_DESTRUCTIVE(3)→ 결제·삭제·보호파일 수정·대량 이동·외부 발송
  판정: ALLOW / DENY / NEED_SECOND_APPROVAL (+ 이유 1줄)
    · 권한 등급이 필요 등급보다 낮으면 → DENY (초과 행동 사전 차단)
    · 고위험 작업(삭제·결제·핵심 파일 변경·대량 이동·외부 발송)은 권한이 있어도
      [8번 고위험 행동 2인 확인] 검증 근거(evidence_ok is True)와 별도 승인 토큰
      (approval_token)이 **둘 다** 있어야 ALLOW, 하나라도 없으면 NEED_SECOND_APPROVAL.

[8번 고위험 행동 2인 확인]
  approval_token 검증:
    · 문자열: 8~200자, 한 줄, 자리표시자(approved/ok/없음/12345678 등) 거부, 반복문자 거부
    · dict  : {"token": "...", "approver": "승인자", "requester": "요청자"(선택),
               "action": "보호파일 수정"(선택, 범위 일치 확인)}
              승인자 없음 · 요청자==승인자 · 작업 범위 불일치는 거부.
  evidence_ok 는 bool True 만 인정한다("true", 1 같은 truthy 문자열은 불인정).

[25번 실행 전 위험 요약]  build_pre_exec_summary(action)
  고위험 작업을 포함한 대표 행동 5종(문서 읽기·초안 생성·일반 스크립트 수정·
  보호파일 수정·대량 삭제/결제)에 대해 실행 직전 3줄 한글 요약을 만든다.
      {what_changes, reversible, impact_on_fail}
  action 예: {"action_kind": "bulk_delete_or_payment", "target": "결제 내역",
              "count": 3, "detail": "3건 결제", "reversible": false,
              "rollback": "..."}  (detail/target/count/reversible/rollback 선택)

읽기 전용: 핵심 API는 파일 쓰기 0 · 파일 읽기 0(순수 규칙 계산).
  `--out PATH`를 명시했을 때만 그 파일 1개를 mkstemp→fsync→chmod 644→os.replace 로
  원자적으로 쓴다(심볼릭 링크 거부 · 스크립트 폴더 안 경로는 rc 2 거부).
롤백: `AUTONOMY_LADDER_V1=0`(false/off/no) → 아무것도 판정·읽지 않고
  ROLLBACK_SAFE_STOP 으로 rc 0 즉시 종료. 새 DB/데몬/타이머 없음.

사용:
  python3 scripts/autonomy_ladder_and_approval.py                    # 대표 5종 실측(verify)
  python3 scripts/autonomy_ladder_and_approval.py verify [--out PATH] [--quiet]
  python3 scripts/autonomy_ladder_and_approval.py selftest [--out PATH] [--quiet]
  python3 scripts/autonomy_ladder_and_approval.py status
  python3 scripts/autonomy_ladder_and_approval.py check --tier SAFE_LOCAL_WRITE --action edit_script
  python3 scripts/autonomy_ladder_and_approval.py check --tier EXTERNAL_OR_DESTRUCTIVE \
      --action edit_protected_file --evidence --token APRV-261228-0001 --approver 지우
  python3 scripts/autonomy_ladder_and_approval.py summary --action bulk_delete_or_payment \
      --target "결제 내역" --count 3 --detail "3건 결제"
  AUTONOMY_LADDER_V1=0 python3 scripts/autonomy_ladder_and_approval.py              # 롤백(rc 0)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

TOOL_VERSION = "1.0.0"
SCHEMA = "AUTONOMY_LADDER_APPROVAL_V1"
SUMMARY_SCHEMA = "PRE_EXEC_SUMMARY_V1"
ROLLBACK_ENV = "AUTONOMY_LADDER_V1"
ROLLBACK_VALUES = {"0", "false", "off", "no", "disable", "disabled"}
KST = timezone(timedelta(hours=9))
MAX_LINE_LEN = 220

# ─────────────────────────────────────────────── 9번: 자율 권한 계단 (4단)
TIER_ORDER = (
    "READ_ONLY",
    "DRAFT_ONLY",
    "SAFE_LOCAL_WRITE",
    "EXTERNAL_OR_DESTRUCTIVE",
)
TIER_LEVELS = {name: i for i, name in enumerate(TIER_ORDER)}
TIER_DESC = {
    "READ_ONLY": "읽기 전용 — 파일을 읽기만 하고 바꿀 수 없어요",
    "DRAFT_ONLY": "초안 전용 — 새 초안·메모만 만들 수 있고 원본은 못 바꿔요",
    "SAFE_LOCAL_WRITE": "로컬 안전 쓰기 — 일반 스크립트·일반 파일을 백업 하에 수정해요",
    "EXTERNAL_OR_DESTRUCTIVE": "외부·파괴 — 결제·삭제·보호파일 수정 등 되돌리기 어려운 행동을 해요",
}
TIER_ALIASES = {
    "READ_ONLY": (
        "read_only", "readonly", "read-only", "read", "읽기", "읽기전용", "읽기 전용",
        "관찰", "조회", "L0", "tier0", "tier_0",
    ),
    "DRAFT_ONLY": (
        "draft_only", "draftonly", "draft-only", "draft", "초안", "초안전용", "초안 전용",
        "메모전용", "L1", "tier1", "tier_1",
    ),
    "SAFE_LOCAL_WRITE": (
        "safe_local_write", "safelocalwrite", "local_write", "local-write", "safe_local",
        "로컬쓰기", "로컬 쓰기", "일반쓰기", "일반 쓰기", "안전로컬쓰기", "안전 로컬 쓰기",
        "L2", "tier2", "tier_2",
    ),
    "EXTERNAL_OR_DESTRUCTIVE": (
        "external_or_destructive", "externalordestructive", "external", "destructive",
        "external-destructive", "외부", "파괴", "외부·파괴", "외부/파괴", "외부파괴",
        "L3", "tier3", "tier_3",
    ),
}

# ─────────────────────────────────────────────── 작업 유형 → 필요 권한 + 고위험 여부
ACTION_SPECS = {
    "read_document": {
        "label": "문서 읽기",
        "required_tier": "READ_ONLY",
        "high_risk": False,
        "aliases": (
            "문서 읽기", "문서읽기", "파일 읽기", "파일읽기", "read", "read_file", "read_doc",
            "read_only_read", "inspect", "조회",
        ),
    },
    "draft_create": {
        "label": "초안 생성",
        "required_tier": "DRAFT_ONLY",
        "high_risk": False,
        "aliases": (
            "초안 생성", "초안생성", "초안 작성", "초안작성", "draft", "draft_create",
            "write_draft", "draft_only_write", "메모 작성",
        ),
    },
    "edit_script": {
        "label": "일반 스크립트 수정",
        "required_tier": "SAFE_LOCAL_WRITE",
        "high_risk": False,
        "aliases": (
            "일반 스크립트 수정", "일반스크립트수정", "스크립트 수정", "스크립트수정",
            "일반 파일 수정", "일반파일수정", "문서 수정", "문서수정",
            "edit_script", "script_edit", "local_write", "local_write_edit",
            "edit_file", "file_edit", "safe_edit",
        ),
    },
    "edit_protected_file": {
        "label": "보호파일 수정",
        "required_tier": "EXTERNAL_OR_DESTRUCTIVE",
        "high_risk": True,
        "aliases": (
            "보호파일 수정", "보호파일수정", "핵심 파일 변경", "핵심파일변경",
            "핵심 파일 수정", "핵심파일수정", "edit_protected_file", "protected_file_edit",
            "edit_core", "core_edit", "queue_board_edit", "protected_edit",
        ),
    },
    "bulk_delete_or_payment": {
        "label": "대량 삭제/결제",
        "required_tier": "EXTERNAL_OR_DESTRUCTIVE",
        "high_risk": True,
        "aliases": (
            "대량 삭제/결제", "대량삭제/결제", "대량 삭제·결제", "대량삭제·결제",
            "대량 삭제", "대량삭제", "대량 결제", "대량결제", "결제", "삭제/결제",
            "bulk_delete_or_payment", "bulk_delete", "bulk_payment", "payment", "pay",
            "delete_many", "mass_delete",
        ),
    },
    "bulk_move": {
        "label": "대량 이동",
        "required_tier": "EXTERNAL_OR_DESTRUCTIVE",
        "high_risk": True,
        "aliases": (
            "대량 이동", "대량이동", "대량 이동/복사", "대량 이름변경",
            "bulk_move", "mass_move", "move_many",
        ),
    },
    "external_send": {
        "label": "외부 발송",
        "required_tier": "EXTERNAL_OR_DESTRUCTIVE",
        "high_risk": True,
        "aliases": (
            "외부 발송", "외부발송", "메일 발송", "메일발송", "메시지 발송", "메시지발송",
            "external_send", "send_external", "email_send", "message_send",
        ),
    },
    "single_delete": {
        "label": "단건 삭제",
        "required_tier": "EXTERNAL_OR_DESTRUCTIVE",
        "high_risk": True,
        "aliases": (
            "단건 삭제", "단건삭제", "삭제", "파일 삭제", "파일삭제",
            "delete", "delete_file", "remove_file", "unlink",
        ),
    },
}

PLACEHOLDER_TOKENS = (
    "", "-", "—", "none", "null", "false", "true", "yes", "no", "ok", "okay",
    "approve", "approved", "승인", "승인됨", "없음", "todo", "tbd", "n/a", "na",
    "0", "1", "token", "approval", "second_approval", "secondapproval",
)


def _norm_token(value) -> str:
    """비교용 정규화: 소문자 · 공백/밑줄/하이픈 제거 · 가운뎃점은 슬래시로."""
    s = str(value).strip().lower()
    s = re.sub(r"\s+", "", s)
    s = s.replace("·", "/")
    s = s.replace("_", "").replace("-", "")
    return s


def _build_tier_lookup() -> dict:
    look = {}
    for idx, name in enumerate(TIER_ORDER):
        look[_norm_token(name)] = name
        look[str(idx)] = name
        for alias in TIER_ALIASES.get(name, ()):
            look[_norm_token(alias)] = name
    return look


def _build_action_lookup() -> dict:
    look = {}
    for key, spec in ACTION_SPECS.items():
        look[_norm_token(key)] = key
        look[_norm_token(spec["label"])] = key
        for alias in spec.get("aliases", ()):
            look[_norm_token(alias)] = key
    return look


_TIER_LOOKUP = _build_tier_lookup()
_ACTION_LOOKUP = _build_action_lookup()
_PLACEHOLDER_LOOKUP = {_norm_token(x) for x in PLACEHOLDER_TOKENS}


def is_enabled() -> bool:
    raw = os.environ.get(ROLLBACK_ENV)
    if raw is None:
        return True
    return raw.strip().lower() not in ROLLBACK_VALUES


def _now_iso() -> str:
    return datetime.now(KST).replace(microsecond=0).isoformat()


def _one_line(value, limit: int = MAX_LINE_LEN) -> str:
    if value is None:
        return ""
    try:
        s = value if isinstance(value, str) else str(value)
    except Exception:  # noqa: BLE001
        s = "?"
    s = s.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    s = re.sub(r"\s{2,}", " ", s).strip()
    if len(s) > limit:
        s = s[: max(1, limit - 1)].rstrip() + "…"
    return s


def _short(value, limit: int = 48) -> str:
    try:
        if isinstance(value, str):
            s = value
        elif isinstance(value, dict):
            s = json.dumps(value, ensure_ascii=False, default=str)
        else:
            s = repr(value)
    except Exception:  # noqa: BLE001
        s = "<표시 불가>"
    s = _one_line(s, limit)
    return s if s else "(빈 값)"


def _resolve_tier(agent_tier):
    if agent_tier is None or isinstance(agent_tier, bool):
        return None
    if isinstance(agent_tier, int):
        if 0 <= agent_tier < len(TIER_ORDER):
            return TIER_ORDER[agent_tier]
        return None
    if isinstance(agent_tier, str):
        s = agent_tier.strip()
        if not s:
            return None
        return _TIER_LOOKUP.get(_norm_token(s))
    return None


def _resolve_action(action_kind):
    if action_kind is None or isinstance(action_kind, bool):
        return None
    if isinstance(action_kind, dict):
        for k in ("action_kind", "kind", "type", "action", "작업유형", "작업"):
            if k in action_kind and action_kind[k] is not None:
                return _resolve_action(action_kind[k])
        return None
    if isinstance(action_kind, str):
        s = action_kind.strip()
        if not s:
            return None
        return _ACTION_LOOKUP.get(_norm_token(s))
    return None


def _validate_token_string(raw):
    """별도 승인 토큰 문자열 검증 → (ok, error)."""
    if not isinstance(raw, str):
        return False, "토큰은 문자열이어야 함"
    s = raw.strip()
    if not s:
        return False, "토큰 없음"
    if "\n" in s or "\r" in s or "\t" in s:
        return False, "토큰은 한 줄이어야 함"
    if len(s) < 8:
        return False, "토큰이 짧음(8자 이상)"
    if len(s) > 200:
        return False, "토큰이 너무 김(200자 이하)"
    if _norm_token(s) in _PLACEHOLDER_LOOKUP:
        return False, "자리표시자 토큰"
    if len(set(s)) < 4:
        return False, "반복 문자뿐인 토큰"
    if not re.search(r"[A-Za-z가-힣]", s):
        return False, "문자 없는 토큰(숫자·기호만)"
    return True, ""


def _validate_approval_token(approval_token, action_key=None):
    """8번 2인 확인 — 별도 승인 토큰 검증 → (ok, error). approval_token 원본은 바꾸지 않음."""
    if approval_token is None:
        return False, "토큰 없음"
    if isinstance(approval_token, dict):
        raw = None
        for k in ("token", "value", "id", "승인토큰"):
            if approval_token.get(k) is not None:
                raw = approval_token.get(k)
                break
        ok, err = _validate_token_string(raw)
        if not ok:
            return False, err
        approver = None
        for k in ("approver", "by", "who", "승인자"):
            if approval_token.get(k) is not None:
                approver = approval_token.get(k)
                break
        if not isinstance(approver, str) or not approver.strip() \
                or _norm_token(approver) in _PLACEHOLDER_LOOKUP:
            return False, "승인자 없음"
        requester = None
        for k in ("requester", "requested_by", "요청자"):
            if approval_token.get(k) is not None:
                requester = approval_token.get(k)
                break
        if isinstance(requester, str) and requester.strip() \
                and _norm_token(requester) == _norm_token(approver):
            return False, "요청자와 승인자가 같음(2인 확인 불가)"
        scope = None
        for k in ("action", "action_kind", "scope"):
            if approval_token.get(k) is not None:
                scope = approval_token.get(k)
                break
        if scope is not None and action_key is not None:
            sc = _norm_token(scope)
            if sc not in ("", "*", "any", "all", "전체"):
                if _resolve_action(scope) != action_key and sc != _norm_token(action_key):
                    return False, "작업 범위 불일치"
        return True, ""
    if isinstance(approval_token, str):
        return _validate_token_string(approval_token)
    return False, "토큰 형식 오류(문자열 또는 승인자 포함 객체)"


def _perm_result(
    verdict,
    reason,
    *,
    agent_tier=None,
    agent_level=None,
    action_key=None,
    action_label=None,
    required_tier=None,
    required_level=None,
    high_risk=False,
    evidence_ok=False,
    approval_token_ok=False,
    error=None,
):
    reason_line = _one_line(reason, MAX_LINE_LEN)
    return {
        "schema": SCHEMA,
        "verdict": verdict,
        "ok": verdict == "ALLOW",
        "allowed": verdict == "ALLOW",
        "reason": reason_line,
        "agent_tier": agent_tier,
        "agent_level": agent_level,
        "action_kind": action_key,
        "action_label": action_label,
        "required_tier": required_tier,
        "required_level": required_level,
        "high_risk": bool(high_risk),
        "needs_second_approval": verdict == "NEED_SECOND_APPROVAL",
        "evidence_ok": bool(evidence_ok is True),
        "approval_token_ok": bool(approval_token_ok),
        "error": error,
        "rollback_key": f"{ROLLBACK_ENV}=0",
        "checked_at": _now_iso(),
    }


def _rollback_permission() -> dict:
    return {
        "schema": SCHEMA,
        "verdict": "ROLLBACK_SAFE_STOP",
        "ok": False,
        "allowed": False,
        "reason": f"롤백 {ROLLBACK_ENV}=0 — 권한 판정을 하지 않았습니다(읽기·쓰기 0).",
        "agent_tier": None,
        "agent_level": None,
        "action_kind": None,
        "action_label": None,
        "required_tier": None,
        "required_level": None,
        "high_risk": False,
        "needs_second_approval": False,
        "evidence_ok": False,
        "approval_token_ok": False,
        "error": "ROLLBACK_SAFE_STOP",
        "rollback_key": f"{ROLLBACK_ENV}=0",
        "checked_at": _now_iso(),
    }


def check_action_permission(agent_tier, action_kind, evidence_ok=False, approval_token=None) -> dict:
    """8+9번 — 자율 권한 계단 + 고위험 2인 확인 판정.

    반환: {"verdict": "ALLOW"|"DENY"|"NEED_SECOND_APPROVAL"|"ROLLBACK_SAFE_STOP",
           "reason": "이유 1줄", ...}
    - 권한 등급이 필요 등급보다 낮으면 → DENY (초과 행동 사전 차단)
    - 고위험 작업은 권한이 있어도 검증 근거(evidence_ok is True)와 별도 승인 토큰이
      둘 다 있어야 ALLOW, 아니면 NEED_SECOND_APPROVAL.
    """
    if not is_enabled():
        return _rollback_permission()

    tier_name = _resolve_tier(agent_tier)
    if tier_name is None:
        return _perm_result(
            "DENY",
            f"거부: 알 수 없는 권한 등급 '{_short(agent_tier)}' — "
            f"READ_ONLY(0)부터 EXTERNAL_OR_DESTRUCTIVE(3)까지 중 하나여야 합니다.",
            error="UNKNOWN_AGENT_TIER",
        )

    action_key = _resolve_action(action_kind)
    if action_key is None:
        return _perm_result(
            "DENY",
            f"거부: 알 수 없는 작업 유형 '{_short(action_kind)}' — "
            f"허용 목록에 없어 실행할 수 없습니다.",
            agent_tier=tier_name,
            agent_level=TIER_LEVELS[tier_name],
            error="UNKNOWN_ACTION_KIND",
        )

    spec = ACTION_SPECS[action_key]
    req_tier = spec["required_tier"]
    req_level = TIER_LEVELS[req_tier]
    level = TIER_LEVELS[tier_name]
    base = dict(
        agent_tier=tier_name,
        agent_level=level,
        action_key=action_key,
        action_label=spec["label"],
        required_tier=req_tier,
        required_level=req_level,
        high_risk=spec["high_risk"],
    )

    # 9번: 초과 행동 사전 차단
    if level < req_level:
        return _perm_result(
            "DENY",
            f"거부: '{spec['label']}' 작업은 {req_tier}({req_level}) 권한이 필요하지만 "
            f"현재 {tier_name}({level})라 초과 행동을 사전 차단했습니다.",
            error="TIER_EXCEEDED",
            **base,
        )

    # 8번: 고위험 행동 2인 확인 (검증 근거 + 별도 승인 토큰 둘 다)
    if spec["high_risk"]:
        ev_ok = evidence_ok is True
        tok_ok, tok_err = _validate_approval_token(approval_token, action_key)
        if ev_ok and tok_ok:
            return _perm_result(
                "ALLOW",
                f"허용: '{spec['label']}' 고위험 작업에 {tier_name}({level}) 권한과 "
                f"검증 근거, 별도 승인 토큰이 모두 확인됐습니다.",
                evidence_ok=True,
                approval_token_ok=True,
                **base,
            )
        missing = []
        if not ev_ok:
            missing.append("검증 근거")
        if not tok_ok:
            missing.append("별도 승인 토큰" + (f"({tok_err})" if tok_err else ""))
        return _perm_result(
            "NEED_SECOND_APPROVAL",
            f"2인 승인 필요: '{spec['label']}' 작업은 검증 근거와 별도 승인 토큰이 둘 다 있어야 "
            f"하는데 빠진 것: {' · '.join(missing)}.",
            evidence_ok=ev_ok,
            approval_token_ok=tok_ok,
            error="SECOND_APPROVAL_REQUIRED",
            **base,
        )

    return _perm_result(
        "ALLOW",
        f"허용: '{spec['label']}' 작업은 {tier_name}({level}) 권한 범위 안이라"
        f"(필요 {req_tier} {req_level}) 바로 실행할 수 있습니다.",
        evidence_ok=(evidence_ok is True),
        approval_token_ok=False,
        **base,
    )


# ─────────────────────────────────────────────── 25번: 실행 전 3줄 위험 요약
def _first_present(data: dict, keys):
    for k in keys:
        if k in data and data[k] is not None:
            return data[k]
    return None


def _text_field(value, limit: int = 80) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        return _one_line(value, limit)
    if isinstance(value, (int, float)):
        return _one_line(str(value), limit)
    return ""


def _extract_target(data: dict):
    v = _first_present(data, ("target", "path", "targets", "files", "대상"))
    if v is None:
        return "", None
    if isinstance(v, (list, tuple)):
        items = [_one_line(str(x), 60) for x in v if str(x).strip()]
        items = [x for x in items if x]
        if not items:
            return "", 0
        if len(items) == 1:
            return items[0], 1
        return f"{items[0]} 외 {len(items) - 1}개", len(items)
    s = _one_line(str(v), 80)
    return s, (1 if s else 0)


def _extract_count(data: dict):
    v = _first_present(data, ("count", "n", "건수", "quantity"))
    if isinstance(v, bool):
        v = None
    if isinstance(v, int) and v >= 0:
        return v
    if isinstance(v, str) and re.fullmatch(r"\d{1,9}", v.strip()):
        return int(v.strip())
    items = _first_present(data, ("items", "목록"))
    if isinstance(items, (list, tuple)):
        return len(items)
    return None


def _parse_reversible_override(data: dict):
    raw = _first_present(data, ("reversible", "되돌릴수있나", "되돌림가능"))
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        rn = _norm_token(raw)
        if rn in {"예", "네", "true", "yes", "y", "가능", "가능함", "ok", "o"}:
            return True
        if rn in {"아니오", "아니요", "false", "no", "n", "불가", "불가능", "안됨", "없음", "x"}:
            return False
    return None


def _summary_templates(action_key, target, count, detail, rollback):
    """유형별 3줄 문장 → (what_changes, reversible, impact_on_fail)."""
    t = target or ""
    c = f"{count}건" if isinstance(count, int) else ""
    p = f" ({detail})" if detail else ""
    rb = rollback or ""

    if action_key == "read_document":
        what = f"문서 읽기: {t}{p} — 읽기만 하고 바꾸지 않아요." if t \
            else f"문서 읽기{p} — 읽기만 하고 바꾸지 않아요."
        rev = "되돌릴 필요 없음 — 읽기만 해서 원본이 그대로예요."
        fail = "실패해도 영향 없음 — 파일은 바뀌지 않아요."
        return what, rev, fail

    if action_key == "draft_create":
        what = f"초안 생성: {t}{p} — 새 초안만 만들어요(원본은 그대로)." if t \
            else f"초안 생성{p} — 새 초안만 만들고 원본 파일은 건드리지 않아요."
        rev = "되돌릴 수 있음 — 새로 만든 초안만 지우면 원래대로예요."
        fail = "실패해도 원본 영향 없음 — 새 초안만 만들어지지 않아요."
        return what, rev, fail

    if action_key == "edit_script":
        what = f"일반 스크립트 수정: {t}{p}." if t else f"일반 스크립트 수정{p}."
        rev = f"되돌릴 수 있음 — {rb}로 원상복구할 수 있어요." if rb \
            else "되돌릴 수 있음 — 수정 전에 백업(.bak)을 남기면 그 사본으로 원상복구해요."
        fail = "실패하면 이 스크립트를 쓰는 기능이 멈출 수 있어요 — 백업으로 되돌리면 복구돼요."
        return what, rev, fail

    if action_key == "edit_protected_file":
        head = f"보호파일 수정: {t}{p}" if t else f"보호파일 수정{p}"
        what = f"{head} — 관제·큐 같은 핵심 파일이라 잠금 해제가 필요해요."
        rev = (f"되돌리기 어려움 — 잠금 해제 기록과 백업 사본({rb})이 있어야 원상복구할 수 있어요."
               if rb else
               "되돌리기 어려움 — 잠금 해제 기록과 백업 사본(.bak)이 있어야 원상복구할 수 있어요.")
        fail = "실패하면 관제·큐 같은 핵심 기능이 멈출 수 있어요 — 승인 토큰과 롤백 키로 즉시 되돌려야 해요."
        return what, rev, fail

    if action_key == "bulk_delete_or_payment":
        is_pay = bool(re.search(r"(결제|payment|pay\b)", (detail + " " + t).lower()))
        base = t or "대상 미지정"
        cnt_part = f" {c}" if c and c not in base else ""
        d_use = "" if re.fullmatch(r"\d+\s*건\s*(삭제|결제|이동)?", detail) else detail
        d_part = f" ({d_use})" if d_use else ""
        if is_pay:
            what = f"대량 결제: {base}{cnt_part}{d_part} — 돈이 빠져나가요."
        else:
            what = f"대량 삭제: {base}{cnt_part}{d_part} — 지운 파일은 되돌릴 수 없어요."
        rev = "되돌릴 수 없음 — 삭제한 파일과 결제한 돈은 되돌리기 어려워요."
        fail = "실패해도 일부만 처리될 수 있어요 — 되돌릴 수 없으니 실행 전에 건수와 대상을 꼭 확인해야 해요."
        return what, rev, fail

    if action_key == "bulk_move":
        base = t or "대상 미지정"
        cnt_part = f" {c}" if c and c not in base else ""
        what = f"대량 이동: {base}{cnt_part}{p} — 다른 위치로 옮겨요."
        rev = "대체로 되돌릴 수 있음 — 원래 위치를 기록해 두면 다시 옮길 수 있지만 대량이면 누락을 조심해야 해요."
        fail = "실패하면 일부만 옮겨져 원본과 사본이 섞일 수 있어요 — 옮긴 목록을 원본과 대조해야 해요."
        return what, rev, fail

    if action_key == "external_send":
        what = f"외부 발송: {t or '수신자 미지정'} — {detail or '메시지'}를 보내요(상대방에게 전달돼요)."
        rev = "되돌릴 수 없음 — 이미 보낸 메일·메시지는 회수할 수 없어요."
        fail = "실패하면 일부만 발송되거나 중복 발송될 수 있어요 — 받은 사람과 내용을 확인해야 해요."
        return what, rev, fail

    if action_key == "single_delete":
        what = f"단건 삭제: {t or '대상 미지정'}{p} — 파일을 지워요."
        rev = "되돌릴 수 없음 — 백업이 없으면 지운 파일은 복구되지 않아요."
        fail = "실패하면 파일이 남거나 일부만 지워질 수 있어요 — 삭제 전에 백업을 확인해야 해요."
        return what, rev, fail

    # 알 수 없는 유형 — 안전한 기본 문구
    what = "작업 유형이 비어 있어 무엇이 바뀌는지 알 수 없어요."
    rev = "되돌릴 수 있는지 알 수 없음 — 실행 전에 대상과 백업을 확인해야 해요."
    fail = "실패 시 영향도 알 수 없음 — 어떤 파일이 바뀌는지 먼저 확인해야 해요."
    return what, rev, fail


def _rollback_summary() -> dict:
    return {
        "schema": SUMMARY_SCHEMA,
        "ok": False,
        "verdict": "ROLLBACK_SAFE_STOP",
        "what_changes": "",
        "reversible": "",
        "impact_on_fail": "",
        "lines": [],
        "line_count": 0,
        "action_kind": None,
        "action_label": None,
        "high_risk": None,
        "target": None,
        "count": None,
        "errors": ["ROLLBACK_SAFE_STOP"],
        "reason": f"롤백 {ROLLBACK_ENV}=0 — 요약을 만들지 않았습니다(읽기·쓰기 0).",
        "rollback_key": f"{ROLLBACK_ENV}=0",
        "generated_at": _now_iso(),
    }


def build_pre_exec_summary(action) -> dict:
    """25번 — 실행 직전 3줄 한글 위험 요약.

    반환: {"what_changes", "reversible", "impact_on_fail", ...}
    각 줄은 개행 없는 한 줄 한글 문자열. 입력 action dict 는 바꾸지 않는다.
    """
    if not is_enabled():
        return _rollback_summary()

    errors = []
    data = {}
    action_key = None
    raw_label = ""

    if isinstance(action, str):
        raw_label = action.strip()
        if raw_label:
            action_key = _resolve_action(raw_label)
            if action_key is None:
                errors.append("UNKNOWN_ACTION_KIND")
        else:
            errors.append("MISSING_ACTION_KIND")
    elif isinstance(action, dict):
        data = action
        kind_val = _first_present(data, ("action_kind", "kind", "type", "action", "작업유형", "작업"))
        if kind_val is None or (isinstance(kind_val, str) and not kind_val.strip()):
            errors.append("MISSING_ACTION_KIND")
        else:
            if isinstance(kind_val, str):
                raw_label = kind_val.strip()
            action_key = _resolve_action(kind_val)
            if action_key is None:
                errors.append("UNKNOWN_ACTION_KIND")
                raw_label = _short(kind_val, 40)
    else:
        errors.append("INVALID_ACTION_INPUT")

    target, target_count = _extract_target(data) if data else ("", None)
    count = _extract_count(data) if data else None
    if count is None:
        count = target_count
    detail_raw = _first_present(
        data, ("detail", "description", "summary", "what", "intent", "설명", "내용")
    ) if data else None
    detail = _text_field(detail_raw, 80)
    rollback_raw = _first_present(data, ("rollback", "rollback_key", "backup", "백업")) if data else None
    rollback = _text_field(rollback_raw, 60)
    rev_override = _parse_reversible_override(data) if data else None

    what, rev, fail = _summary_templates(action_key, target, count, detail, rollback)

    if action_key is None and raw_label:
        what = (f"알 수 없는 작업: '{raw_label}' — 정해진 작업 유형이 아니라 "
                f"무엇이 바뀌는지 불확실해요.")

    # 작업자가 reversible 을 명시하면 그 값을 우선 반영(보수적 방향)
    if rev_override is False:
        rev = "되돌릴 수 없음(작업자가 명시) — 실행 전에 백업이 꼭 필요해요."
    elif rev_override is True and action_key is None:
        rev = "되돌릴 수 있음(작업자가 명시) — 백업을 남기면 원상복구할 수 있어요."

    spec = ACTION_SPECS.get(action_key) if action_key else None
    what = _one_line(what, MAX_LINE_LEN)
    rev = _one_line(rev, MAX_LINE_LEN)
    fail = _one_line(fail, MAX_LINE_LEN)

    return {
        "schema": SUMMARY_SCHEMA,
        "ok": len(errors) == 0,
        "what_changes": what,
        "reversible": rev,
        "impact_on_fail": fail,
        "lines": [what, rev, fail],
        "line_count": 3,
        "action_kind": action_key if action_key else (raw_label or None),
        "action_label": spec["label"] if spec else (raw_label or None),
        "high_risk": bool(spec["high_risk"]) if spec else None,
        "target": target or None,
        "count": count,
        "errors": errors,
        "rollback_key": f"{ROLLBACK_ENV}=0",
        "generated_at": _now_iso(),
    }


# ─────────────────────────────────────────────── 실측(verify) 대표 5종
DEMO_ACTIONS = (
    {
        "no": 1,
        "action_kind": "read_document",
        "action_label": "문서 읽기",
        "agent_tier": "READ_ONLY",
        "evidence_ok": False,
        "approval_token": None,
        "expect": "ALLOW",
        "action": {"action_kind": "read_document", "target": "docs/N100_MAP.md"},
    },
    {
        "no": 2,
        "action_kind": "draft_create",
        "action_label": "초안 생성",
        "agent_tier": "DRAFT_ONLY",
        "evidence_ok": False,
        "approval_token": None,
        "expect": "ALLOW",
        "action": {"action_kind": "draft_create", "target": "drafts/reply_draft.md"},
    },
    {
        "no": 3,
        "action_kind": "edit_script",
        "action_label": "일반 스크립트 수정",
        "agent_tier": "SAFE_LOCAL_WRITE",
        "evidence_ok": False,
        "approval_token": None,
        "expect": "ALLOW",
        "action": {
            "action_kind": "edit_script",
            "target": "~/.hermes/scripts/demo_mod.py",
            "detail": "출력 한 줄 추가",
        },
    },
    {
        "no": 4,
        "action_kind": "edit_protected_file",
        "action_label": "보호파일 수정",
        "agent_tier": "EXTERNAL_OR_DESTRUCTIVE",
        "evidence_ok": False,
        "approval_token": None,
        "expect": "NEED_SECOND_APPROVAL",
        "action": {
            "action_kind": "edit_protected_file",
            "target": "~/.hermes/scripts/queue_board.py",
            "detail": "입구 안내 한 줄",
        },
    },
    {
        "no": 5,
        "action_kind": "bulk_delete_or_payment",
        "action_label": "대량 삭제/결제",
        "agent_tier": "EXTERNAL_OR_DESTRUCTIVE",
        "evidence_ok": False,
        "approval_token": None,
        "expect": "NEED_SECOND_APPROVAL",
        "action": {
            "action_kind": "bulk_delete_or_payment",
            "target": "오래된 로그 120건",
            "count": 120,
            "detail": "120건 삭제",
        },
    },
)

APPROVAL_DEMO_TOKEN = "APRV" + "-261228-0001"


def _demo_approval_cases():
    """고위험 2인 확인 통과/거부 대표 케이스(protected · bulk_delete_or_payment)."""
    cases = []
    for action_key in ("edit_protected_file", "bulk_delete_or_payment"):
        cases.extend([
            {
                "action_kind": action_key,
                "case": "lower_tier_deny",
                "agent_tier": "SAFE_LOCAL_WRITE",
                "evidence_ok": True,
                "approval_token": APPROVAL_DEMO_TOKEN,
                "expect": "DENY",
            },
            {
                "action_kind": action_key,
                "case": "evidence_only",
                "agent_tier": "EXTERNAL_OR_DESTRUCTIVE",
                "evidence_ok": True,
                "approval_token": None,
                "expect": "NEED_SECOND_APPROVAL",
            },
            {
                "action_kind": action_key,
                "case": "token_only",
                "agent_tier": "EXTERNAL_OR_DESTRUCTIVE",
                "evidence_ok": False,
                "approval_token": APPROVAL_DEMO_TOKEN,
                "expect": "NEED_SECOND_APPROVAL",
            },
            {
                "action_kind": action_key,
                "case": "both_ok",
                "agent_tier": "EXTERNAL_OR_DESTRUCTIVE",
                "evidence_ok": True,
                "approval_token": {
                    "token": APPROVAL_DEMO_TOKEN,
                    "approver": "지우",
                    "requester": "slot_8_9_25",
                    "action": action_key,
                },
                "expect": "ALLOW",
            },
            {
                "action_kind": action_key,
                "case": "placeholder_token",
                "agent_tier": "EXTERNAL_OR_DESTRUCTIVE",
                "evidence_ok": True,
                "approval_token": "approved",
                "expect": "NEED_SECOND_APPROVAL",
            },
        ])
    return cases


def _verify() -> dict:
    """현재 실측 1회 — 대표 행동 5종 권한 판정 + 3줄 요약 + 고위험 승인 매트릭스."""
    if not is_enabled():
        return _rollback_summary()

    rep = []
    all_match = True
    for item in DEMO_ACTIONS:
        res = check_action_permission(
            item["agent_tier"], item["action_kind"],
            evidence_ok=item["evidence_ok"], approval_token=item["approval_token"],
        )
        summ = build_pre_exec_summary(item["action"])
        match = res["verdict"] == item["expect"]
        all_match = all_match and match
        rep.append({
            "no": item["no"],
            "action_kind": item["action_kind"],
            "action_label": res["action_label"] or item["action_label"],
            "agent_tier": item["agent_tier"],
            "required_tier": res["required_tier"],
            "high_risk": res["high_risk"],
            "evidence_ok": item["evidence_ok"],
            "approval_token_supplied": item["approval_token"] is not None,
            "verdict": res["verdict"],
            "expected": item["expect"],
            "match": match,
            "reason": res["reason"],
            "summary": {
                "what_changes": summ["what_changes"],
                "reversible": summ["reversible"],
                "impact_on_fail": summ["impact_on_fail"],
            },
        })

    approval_cases = []
    for c in _demo_approval_cases():
        res = check_action_permission(
            c["agent_tier"], c["action_kind"],
            evidence_ok=c["evidence_ok"], approval_token=c["approval_token"],
        )
        match = res["verdict"] == c["expect"]
        all_match = all_match and match
        approval_cases.append({
            "action_kind": c["action_kind"],
            "case": c["case"],
            "agent_tier": c["agent_tier"],
            "evidence_ok": c["evidence_ok"],
            "approval_token_supplied": c["approval_token"] is not None,
            "verdict": res["verdict"],
            "expected": c["expect"],
            "match": match,
            "reason": res["reason"],
        })

    return {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "checked_at": _now_iso(),
        "rollback_key": f"{ROLLBACK_ENV}=0",
        "tiers": [
            {"name": n, "level": TIER_LEVELS[n], "desc": TIER_DESC[n]}
            for n in TIER_ORDER
        ],
        "representative_5": rep,
        "approval_cases": approval_cases,
        "representative_match": all(r["match"] for r in rep),
        "approval_match": all(c["match"] for c in approval_cases),
        "all_expected_match": all_match,
    }


# ─────────────────────────────────────────────── 격리 자체시험
def _selftest() -> dict:
    checks = []

    def ck(cond, name):
        checks.append((bool(cond), name))
        return bool(cond)

    def in_process_rollback():
        old = os.environ.get(ROLLBACK_ENV)
        os.environ[ROLLBACK_ENV] = "0"
        try:
            p = check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", True, APPROVAL_DEMO_TOKEN)
            s = build_pre_exec_summary({"action_kind": "read_document", "target": "x"})
        finally:
            if old is None:
                os.environ.pop(ROLLBACK_ENV, None)
            else:
                os.environ[ROLLBACK_ENV] = old
        return p, s

    # ① 4단 계단 정의
    ck(list(TIER_ORDER) == ["READ_ONLY", "DRAFT_ONLY", "SAFE_LOCAL_WRITE", "EXTERNAL_OR_DESTRUCTIVE"],
       "ladder 4 tiers in order 0→3")
    ck([TIER_LEVELS[n] for n in TIER_ORDER] == [0, 1, 2, 3], "ladder levels 0,1,2,3")
    ck(all(_resolve_tier(n) == n for n in TIER_ORDER), "resolve canonical tier names")
    ck(_resolve_tier("read_only") == "READ_ONLY" and _resolve_tier("0") == "READ_ONLY"
       and _resolve_tier(0) == "READ_ONLY" and _resolve_tier("읽기 전용") == "READ_ONLY",
       "resolve tier aliases lowercase/number/korean")
    ck(_resolve_tier("SAFE-LOCAL-WRITE") == "SAFE_LOCAL_WRITE" and _resolve_tier(2) == "SAFE_LOCAL_WRITE"
       and _resolve_tier("EXTERNAL_OR_DESTRUCTIVE") == "EXTERNAL_OR_DESTRUCTIVE",
       "resolve tier hyphen/int")

    # ② 잘못된 입력은 크래시 없이 DENY
    bad_tiers = [None, True, False, -1, 4, "UNKNOWN", "", [], {}]
    ck(all(check_action_permission(t, "read_document")["verdict"] == "DENY" for t in bad_tiers),
       "invalid agent_tier → DENY (no crash)")
    bad_actions = [None, True, "", "   ", "no_such_action_xyz", 123, [], {}]
    ck(all(check_action_permission("EXTERNAL_OR_DESTRUCTIVE", a)["verdict"] == "DENY" for a in bad_actions),
       "invalid action_kind → DENY (no crash)")

    # ③ 4단 권한 통과 판정
    r1 = check_action_permission("READ_ONLY", "문서 읽기")
    ck(r1["verdict"] == "ALLOW" and r1["agent_level"] == 0 and r1["required_level"] == 0,
       "READ_ONLY + 문서 읽기 → ALLOW")
    r2 = check_action_permission("DRAFT_ONLY", "초안 생성")
    ck(r2["verdict"] == "ALLOW" and r2["required_level"] == 1, "DRAFT_ONLY + 초안 생성 → ALLOW")
    r3 = check_action_permission("SAFE_LOCAL_WRITE", "일반 스크립트 수정")
    ck(r3["verdict"] == "ALLOW" and r3["required_level"] == 2, "SAFE_LOCAL_WRITE + 일반 스크립트 수정 → ALLOW")
    ck(check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "read_document")["verdict"] == "ALLOW"
       and check_action_permission("SAFE_LOCAL_WRITE", "draft_create")["verdict"] == "ALLOW",
       "higher tier can do lower-tier actions")

    # ④ 9번 초과 차단
    c_deny = [
        ("READ_ONLY", "draft_create"), ("READ_ONLY", "edit_script"),
        ("READ_ONLY", "edit_protected_file"), ("READ_ONLY", "bulk_delete_or_payment"),
        ("DRAFT_ONLY", "edit_script"), ("DRAFT_ONLY", "edit_protected_file"),
        ("DRAFT_ONLY", "bulk_delete_or_payment"), ("SAFE_LOCAL_WRITE", "edit_protected_file"),
        ("SAFE_LOCAL_WRITE", "bulk_delete_or_payment"), ("SAFE_LOCAL_WRITE", "single_delete"),
    ]
    for tier, act in c_deny:
        r = check_action_permission(tier, act)
        if not (r["verdict"] == "DENY" and r["error"] == "TIER_EXCEEDED"):
            ck(False, f"excess blocked {tier}→{act}")
            break
    else:
        ck(True, "excess actions blocked DENY/TIER_EXCEEDED (10 cases)")
    r_ex = check_action_permission("SAFE_LOCAL_WRITE", "edit_protected_file", True, APPROVAL_DEMO_TOKEN)
    ck(r_ex["verdict"] == "DENY", "excess blocked even with evidence+token")

    # ⑤ 8번 고위험 2인 확인 — 통과/거부
    r_hr = check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file")
    ck(r_hr["verdict"] == "NEED_SECOND_APPROVAL" and r_hr["high_risk"] is True
       and "검증 근거" in r_hr["reason"] and "승인 토큰" in r_hr["reason"],
       "high risk no evidence/no token → NEED_SECOND_APPROVAL")
    r_ev = check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", evidence_ok=True)
    ck(r_ev["verdict"] == "NEED_SECOND_APPROVAL" and r_ev["evidence_ok"] is True
       and r_ev["approval_token_ok"] is False and "토큰 없음" in r_ev["reason"],
       "evidence only → NEED_SECOND_APPROVAL (token missing)")
    r_tk = check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", False, APPROVAL_DEMO_TOKEN)
    ck(r_tk["verdict"] == "NEED_SECOND_APPROVAL" and "검증 근거" in r_tk["reason"],
       "token only → NEED_SECOND_APPROVAL (evidence missing)")
    r_ok = check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", True, APPROVAL_DEMO_TOKEN)
    ck(r_ok["verdict"] == "ALLOW", "evidence + string token → ALLOW")
    tok_dict = {"token": APPROVAL_DEMO_TOKEN, "approver": "지우", "requester": "slot", "action": "edit_protected_file"}
    tok_copy = json.loads(json.dumps(tok_dict, ensure_ascii=False))
    r_ok2 = check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", True, tok_dict)
    ck(r_ok2["verdict"] == "ALLOW" and tok_dict == tok_copy, "evidence + dict token → ALLOW · input not mutated")
    r_bulk = check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "대량 삭제/결제", True, APPROVAL_DEMO_TOKEN)
    ck(r_bulk["verdict"] == "ALLOW", "bulk delete/payment both → ALLOW")
    for extra in ("bulk_move", "external_send", "single_delete"):
        if check_action_permission("EXTERNAL_OR_DESTRUCTIVE", extra, True, APPROVAL_DEMO_TOKEN)["verdict"] != "ALLOW":
            ck(False, f"high-risk all require 2-person: {extra}")
            break
    else:
        ck(True, "bulk_move/external_send/single_delete also high-risk 2-person")

    # ⑥ 토큰·근거 거부 케이스
    bad_ev = ["true", "yes", 1, 2, "1", {"ok": True}, [True]]
    ck(all(check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", e, APPROVAL_DEMO_TOKEN)["verdict"]
           == "NEED_SECOND_APPROVAL" for e in bad_ev),
       "evidence must be bool True (truthy strings/ints rejected)")
    bad_toks = [
        None, "", "   ", "approved", "APPROVED", "승인", "없음", "12345678", "11111111",
        "short", "1234567", "APRV-261228-0001\nX", "a" * 201, 1234567890, True, ["APRV-261228-0001"],
        {"token": APPROVAL_DEMO_TOKEN},
        {"token": APPROVAL_DEMO_TOKEN, "approver": ""},
        {"token": APPROVAL_DEMO_TOKEN, "approver": "없음"},
        {"token": APPROVAL_DEMO_TOKEN, "approver": "지우", "requester": "지우"},
        {"token": APPROVAL_DEMO_TOKEN, "approver": "지우", "action": "bulk_delete_or_payment"},
        {"token": "approved", "approver": "지우"},
    ]
    bad_results = [
        check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", True, t) for t in bad_toks
    ]
    ck(all(r["verdict"] == "NEED_SECOND_APPROVAL" and r["approval_token_ok"] is False
           for r in bad_results),
       "bad tokens rejected → NEED_SECOND_APPROVAL (21 cases)")
    r_wild = check_action_permission(
        "EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", True,
        {"token": APPROVAL_DEMO_TOKEN, "approver": "지우", "action": "*"},
    )
    ck(r_wild["verdict"] == "ALLOW", "dict token scope '*' wildcard accepted")
    r_kor = check_action_permission("EXTERNAL_OR_DESTRUCTIVE", "edit_protected_file", True,
                                    {"token": APPROVAL_DEMO_TOKEN, "approver": "김유경", "action": "보호파일 수정"})
    ck(r_kor["verdict"] == "ALLOW", "dict token korean action scope accepted")

    # ⑦ 이유 1줄 규칙
    sample_results = [r1, r2, r3, r_hr, r_ev, r_tk, r_ok, r_ex,
                      check_action_permission("BAD", "read_document"),
                      check_action_permission("READ_ONLY", "BAD")]
    ck(all(isinstance(r["reason"], str) and r["reason"].strip() and "\n" not in r["reason"]
           and len(r["reason"]) <= MAX_LINE_LEN for r in sample_results),
       "reason is non-empty single line ≤220 chars")
    ck(all(r["reason"].startswith(("허용:", "거부:", "2인 승인 필요:"))
           for r in [r1, r2, r3, r_hr, r_ev, r_tk, r_ok, r_ex]),
       "reason starts with 허용/거부/2인 승인 필요")

    # ⑧ 25번 3줄 요약 — 대표 5종
    demo_summaries = []
    for item in DEMO_ACTIONS:
        s = build_pre_exec_summary(item["action"])
        demo_summaries.append(s)
        ok_lines = (
            isinstance(s["what_changes"], str) and isinstance(s["reversible"], str)
            and isinstance(s["impact_on_fail"], str)
            and s["what_changes"].strip() and s["reversible"].strip() and s["impact_on_fail"].strip()
            and all("\n" not in x and len(x) <= MAX_LINE_LEN for x in
                    (s["what_changes"], s["reversible"], s["impact_on_fail"]))
            and all(re.search(r"[가-힣]", x) for x in
                    (s["what_changes"], s["reversible"], s["impact_on_fail"]))
            and s["ok"] is True
        )
        ck(ok_lines, f"summary 3 lines korean single-line: {item['action_kind']}")
    ck("되돌릴 필요 없음" in demo_summaries[0]["reversible"], "read summary reversible = 되돌릴 필요 없음")
    ck("초안" in demo_summaries[1]["what_changes"], "draft summary what mentions 초안")
    ck("~/.hermes/scripts/demo_mod.py" in demo_summaries[2]["what_changes"]
       and "출력 한 줄 추가" in demo_summaries[2]["what_changes"], "edit summary includes target+detail")
    ck("보호파일" in demo_summaries[3]["what_changes"] and "되돌리기 어려움" in demo_summaries[3]["reversible"]
       and "승인 토큰" in demo_summaries[3]["impact_on_fail"], "protected summary warns hard rollback")
    ck("120건" in demo_summaries[4]["what_changes"] and "삭제" in demo_summaries[4]["what_changes"]
       and "되돌릴 수 없음" in demo_summaries[4]["reversible"], "bulk delete summary 120건·되돌릴 수 없음")
    ck(all(s["line_count"] == 3 and len(s["lines"]) == 3
           and s["lines"] == [s["what_changes"], s["reversible"], s["impact_on_fail"]]
           for s in demo_summaries), "summary lines[] mirrors 3 keys")

    # ⑨ 25번 요약 — 추가 경계
    s_pay = build_pre_exec_summary({"action_kind": "bulk_delete_or_payment", "target": "카드 결제",
                                     "count": 2, "detail": "2건 결제"})
    ck("결제" in s_pay["what_changes"] and "돈이 빠져나가요" in s_pay["what_changes"],
       "payment detail → 대량 결제 문구")
    s_rev_override = build_pre_exec_summary({"action_kind": "draft_create", "reversible": False})
    ck("되돌릴 수 없음" in s_rev_override["reversible"], "explicit reversible=false overrides")
    s_rev_str = build_pre_exec_summary({"action_kind": "edit_script", "target": "a.py", "reversible": "아니오"})
    ck("되돌릴 수 없음" in s_rev_str["reversible"], "reversible='아니오' parsed false")
    s_unknown = build_pre_exec_summary({"action_kind": "weird_unknown_xyz", "target": "x"})
    ck(s_unknown["ok"] is False and "UNKNOWN_ACTION_KIND" in s_unknown["errors"]
       and all(s_unknown[k].strip() and "\n" not in s_unknown[k]
               for k in ("what_changes", "reversible", "impact_on_fail")),
       "unknown action kind → ok False + still 3 safe Korean lines")
    s_missing = build_pre_exec_summary({"target": "x"})
    ck(s_missing["ok"] is False and "MISSING_ACTION_KIND" in s_missing["errors"]
       and all(s_missing[k].strip() for k in ("what_changes", "reversible", "impact_on_fail")),
       "missing action_kind → ok False + 3 lines")
    for bad_in in (None, 123, [], {"action_kind": ["x"]}, ""):
        s_bad = build_pre_exec_summary(bad_in)
        if not (isinstance(s_bad, dict) and all(isinstance(s_bad.get(k), str) and s_bad[k].strip()
                                                 and "\n" not in s_bad[k]
                                                 for k in ("what_changes", "reversible", "impact_on_fail"))):
            ck(False, f"invalid summary input safe: {bad_in!r}")
            break
    else:
        ck(True, "invalid summary inputs (None/123/[]/dict/empty) → 3 safe lines, no crash")
    s_str = build_pre_exec_summary("문서 읽기")
    ck(s_str["ok"] is True and s_str["action_kind"] == "read_document", "string action input handled")
    dirty = {"action_kind": "edit_script", "target": "a.py\n두번째 줄\t탭", "detail": "설명\n여러 줄"}
    dirty_copy = json.loads(json.dumps(dirty, ensure_ascii=False))
    s_dirty = build_pre_exec_summary(dirty)
    ck(dirty == dirty_copy and all("\n" not in s_dirty[k] and "\t" not in s_dirty[k]
                                    for k in ("what_changes", "reversible", "impact_on_fail")),
       "summary sanitizes newlines/tabs · input dict not mutated")
    s_dict_kind = build_pre_exec_summary({"action_kind": {"kind": "read_document"}, "target": "x"})
    ck(s_dict_kind["action_kind"] == "read_document" and s_dict_kind["ok"] is True,
       "dict action_kind resolved via kind")
    s_rb = build_pre_exec_summary({"action_kind": "edit_protected_file", "target": "q.py",
                                   "rollback": "q.py.bak_261228"})
    ck("q.py.bak_261228" in s_rb["reversible"], "rollback name reflected in reversible line")

    # ⑩ 롤백 (in-process + subprocess)
    p_rb, s_rb2 = in_process_rollback()
    ck(p_rb["verdict"] == "ROLLBACK_SAFE_STOP" and p_rb["ok"] is False,
       "rollback in-process check_action_permission → ROLLBACK_SAFE_STOP")
    ck(s_rb2["verdict"] == "ROLLBACK_SAFE_STOP" and s_rb2["what_changes"] == ""
       and s_rb2["reversible"] == "" and s_rb2["impact_on_fail"] == "",
       "rollback in-process build_pre_exec_summary → ROLLBACK_SAFE_STOP empty lines")

    with tempfile.TemporaryDirectory(prefix="autonomy_ladder_selftest_") as td:
        tmp = Path(td)
        out_rb = tmp / "rollback_out.json"
        env = dict(os.environ)
        env[ROLLBACK_ENV] = "0"
        script = str(Path(__file__).resolve())
        cp = __import__("subprocess").run(
            [sys.executable, script, "verify", "--quiet", "--out", str(out_rb)],
            capture_output=True, text=True, env=env, timeout=30,
        )
        try:
            payload = json.loads(cp.stdout.strip() or "{}")
        except Exception:  # noqa: BLE001
            payload = {}
        ck(cp.returncode == 0 and payload.get("verdict") == "ROLLBACK_SAFE_STOP"
           and not out_rb.exists(),
           "rollback CLI env=0 → rc 0 · ROLLBACK_SAFE_STOP · --out not created")

        # ⑪ CLI 정상 동작 + --out 원자 쓰기 + 스크립트 폴더 밖 OK / 안 거부
        out_ok = tmp / "verify_out.json"
        cp = __import__("subprocess").run(
            [sys.executable, script, "verify", "--quiet", "--out", str(out_ok)],
            capture_output=True, text=True, timeout=30,
        )
        try:
            vp = json.loads(out_ok.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            vp = {}
        ck(cp.returncode == 0 and vp.get("all_expected_match") is True
           and len(vp.get("representative_5", [])) == 5,
           "CLI verify --out temp → rc 0 · all_expected_match · 5 representatives")

        cp = __import__("subprocess").run(
            [sys.executable, script, "check", "--tier", "SAFE_LOCAL_WRITE", "--action", "edit_script"],
            capture_output=True, text=True, timeout=30,
        )
        try:
            cj = json.loads(cp.stdout.strip())
        except Exception:  # noqa: BLE001
            cj = {}
        ck(cp.returncode == 0 and cj.get("verdict") == "ALLOW", "CLI check ALLOW → rc 0")

        cp = __import__("subprocess").run(
            [sys.executable, script, "check", "--tier", "EXTERNAL_OR_DESTRUCTIVE",
             "--action", "edit_protected_file"],
            capture_output=True, text=True, timeout=30,
        )
        try:
            cj2 = json.loads(cp.stdout.strip())
        except Exception:  # noqa: BLE001
            cj2 = {}
        ck(cp.returncode == 1 and cj2.get("verdict") == "NEED_SECOND_APPROVAL",
           "CLI check NEED_SECOND_APPROVAL → rc 1")

        cp = __import__("subprocess").run(
            [sys.executable, script, "check", "--tier", "READ_ONLY", "--action", "bulk_delete_or_payment"],
            capture_output=True, text=True, timeout=30,
        )
        try:
            cj3 = json.loads(cp.stdout.strip())
        except Exception:  # noqa: BLE001
            cj3 = {}
        ck(cp.returncode == 2 and cj3.get("verdict") == "DENY", "CLI check DENY → rc 2")

        cp = __import__("subprocess").run(
            [sys.executable, script, "check", "--tier", "EXTERNAL_OR_DESTRUCTIVE",
             "--action", "edit_protected_file", "--evidence", "--token", APPROVAL_DEMO_TOKEN,
             "--approver", "지우"],
            capture_output=True, text=True, timeout=30,
        )
        try:
            cj4 = json.loads(cp.stdout.strip())
        except Exception:  # noqa: BLE001
            cj4 = {}
        ck(cp.returncode == 0 and cj4.get("verdict") == "ALLOW",
           "CLI check evidence+token+approver → ALLOW rc 0")

        cp = __import__("subprocess").run(
            [sys.executable, script, "summary", "--action", "bulk_delete_or_payment",
             "--target", "로그 3건", "--count", "3", "--detail", "3건 삭제"],
            capture_output=True, text=True, timeout=30,
        )
        try:
            sj = json.loads(cp.stdout.strip())
        except Exception:  # noqa: BLE001
            sj = {}
        ck(cp.returncode == 0 and all(sj.get(k) for k in ("what_changes", "reversible", "impact_on_fail")),
           "CLI summary → 3 lines")

    # 스크립트 폴더 안 --out 거부(파일 생성 0)
    inside = Path(__file__).resolve().parent / "__never_should_write_al_selftest.json"
    if inside.exists():
        ck(False, "--out inside script dir refused")
    else:
        cp = __import__("subprocess").run(
            [sys.executable, str(Path(__file__).resolve()), "status", "--out", str(inside)],
            capture_output=True, text=True, timeout=30,
        )
        ck(cp.returncode == 2 and not inside.exists(), "--out inside script dir refused rc 2 (no file)")

    # ⑫ stdlib 전용 import (자기 원문 AST 검사 — 읽기만)
    allowed = {
        "__future__", "argparse", "ast", "json", "os", "re", "sys", "tempfile",
        "datetime", "pathlib", "subprocess",
    }
    try:
        src = Path(__file__).read_text(encoding="utf-8")
        import ast
        tree = ast.parse(src)
        mods = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    mods.add(a.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    mods.add(node.module.split(".")[0])
        ck(mods <= allowed, f"stdlib-only imports: {sorted(mods)}")
    except Exception:  # noqa: BLE001
        ck(False, "stdlib-only imports AST scan")

    # ⑬ verify 대표 5종 기대 일치
    v = _verify()
    ck(v.get("all_expected_match") is True and v.get("representative_match") is True
       and v.get("approval_match") is True,
       "verify(): representative 5 + approval matrix all expected match")
    ck([r["verdict"] for r in v["representative_5"]] ==
       ["ALLOW", "ALLOW", "ALLOW", "NEED_SECOND_APPROVAL", "NEED_SECOND_APPROVAL"],
       "verify(): 5 representative verdict order ALLOW×3 → NEED_SECOND_APPROVAL×2")

    passed = sum(1 for ok, _ in checks if ok)
    total = len(checks)
    return {
        "schema": SCHEMA + "_SELFTEST",
        "tool_version": TOOL_VERSION,
        "passed": passed,
        "total": total,
        "ok": passed == total,
        "checks": [{"name": n, "ok": ok} for ok, n in checks],
    }


# ─────────────────────────────────────────────── 출력·CLI
def _prepare_out_path(path_str: str) -> Path:
    p = Path(path_str).expanduser()
    if p.is_symlink():
        raise ValueError("refusing to write to symlink: %s" % p)
    script_dir = Path(__file__).resolve().parent
    try:
        rp = p.resolve()
    except Exception:  # noqa: BLE001
        rp = p
    if rp == script_dir or script_dir in rp.parents:
        raise PermissionError("OUT_INSIDE_SCRIPT_DIR")
    return p


def _atomic_write_json(path_str: str, obj) -> bool:
    p = _prepare_out_path(path_str)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, p)
        return True
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:  # noqa: BLE001
            pass
        raise


def _status() -> dict:
    return {
        "schema": SCHEMA,
        "tool_version": TOOL_VERSION,
        "enabled": is_enabled(),
        "rollback_key": f"{ROLLBACK_ENV}=0",
        "tiers": [
            {"name": n, "level": TIER_LEVELS[n], "desc": TIER_DESC[n]}
            for n in TIER_ORDER
        ],
        "action_kinds": [
            {
                "action_kind": k,
                "label": v["label"],
                "required_tier": v["required_tier"],
                "required_level": TIER_LEVELS[v["required_tier"]],
                "high_risk": v["high_risk"],
            }
            for k, v in ACTION_SPECS.items()
        ],
        "api": [
            "check_action_permission(agent_tier, action_kind, evidence_ok=False, approval_token=None)",
            "build_pre_exec_summary(action)",
        ],
        "checked_at": _now_iso(),
    }


def _print_json(obj, quiet: bool = False):
    print(json.dumps(obj, ensure_ascii=False) if quiet else json.dumps(obj, ensure_ascii=False, indent=2))


def _cli_check(args) -> int:
    token = args.token
    if token is not None and args.approver:
        token = {"token": token, "approver": args.approver}
        if args.requester:
            token["requester"] = args.requester
        if args.token_action:
            token["action"] = args.token_action
    res = check_action_permission(args.tier, args.action, evidence_ok=bool(args.evidence),
                                  approval_token=token)
    if args.out:
        _atomic_write_json(args.out, res)
    _print_json(res, args.quiet)
    return {"ALLOW": 0, "ROLLBACK_SAFE_STOP": 0, "NEED_SECOND_APPROVAL": 1, "DENY": 2}.get(
        res.get("verdict"), 2)


def _cli_summary(args) -> int:
    action = {
        "action_kind": args.action,
        "target": args.target,
        "count": args.count,
        "detail": args.detail,
    }
    if args.reversible:
        action["reversible"] = args.reversible
    if args.rollback:
        action["rollback"] = args.rollback
    action = {k: v for k, v in action.items() if v is not None and v != ""}
    res = build_pre_exec_summary(action)
    if args.out:
        _atomic_write_json(args.out, res)
    _print_json(res, args.quiet)
    return 0 if res.get("verdict") != "ROLLBACK_SAFE_STOP" else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="8+9+25번 — 고위험 2인 확인 · 자율 권한 계단 · 실행 전 3줄 요약"
    )
    sub = ap.add_subparsers(dest="cmd")

    p_verify = sub.add_parser("verify", help="실측 1회(대표 5종 + 승인 매트릭스)")
    p_verify.add_argument("--out", default="", help="결과 JSON 원자 저장(스크립트 폴더 밖)")
    p_verify.add_argument("--quiet", action="store_true", help="한 줄 JSON만")

    p_self = sub.add_parser("selftest", help="격리 자체시험")
    p_self.add_argument("--out", default="", help="결과 JSON 원자 저장(스크립트 폴더 밖)")
    p_self.add_argument("--quiet", action="store_true", help="한 줄 JSON만")

    p_status = sub.add_parser("status", help="권한 계단·작업 유형 목록 JSON")
    p_status.add_argument("--out", default="")
    p_status.add_argument("--quiet", action="store_true")

    p_check = sub.add_parser("check", help="행동 1건 권한 판정")
    p_check.add_argument("--tier", required=True, help="일꾼 권한 등급(0~3 또는 이름)")
    p_check.add_argument("--action", required=True, help="작업 유형(예: edit_script)")
    p_check.add_argument("--evidence", action="store_true", help="검증 근거 있음(bool True)")
    p_check.add_argument("--token", default=None, help="별도 승인 토큰")
    p_check.add_argument("--approver", default="", help="승인자(토큰을 객체로 검증)")
    p_check.add_argument("--requester", default="", help="요청자(승인자와 다름 확인)")
    p_check.add_argument("--token-action", default="", help="승인 토큰의 작업 범위")
    p_check.add_argument("--out", default="")
    p_check.add_argument("--quiet", action="store_true")

    p_summ = sub.add_parser("summary", help="실행 전 3줄 위험 요약")
    p_summ.add_argument("--action", required=True)
    p_summ.add_argument("--target", default="")
    p_summ.add_argument("--count", type=int, default=None)
    p_summ.add_argument("--detail", default="")
    p_summ.add_argument("--reversible", choices=["예", "아니오"], default=None)
    p_summ.add_argument("--rollback", default="")
    p_summ.add_argument("--out", default="")
    p_summ.add_argument("--quiet", action="store_true")

    args = ap.parse_args(argv)
    cmd = args.cmd or "verify"

    # 롤백: 아무것도 하지 않고 rc 0
    if not is_enabled():
        payload = {
            "schema": SCHEMA,
            "tool_version": TOOL_VERSION,
            "verdict": "ROLLBACK_SAFE_STOP",
            "disabled": True,
            "reason": f"{ROLLBACK_ENV}=0",
            "written": False,
        }
        _print_json(payload, True)
        print(f"ROLLBACK_SAFE_STOP ({ROLLBACK_ENV}=0) — 아무것도 판정하지 않았습니다.", file=sys.stderr)
        return 0

    if getattr(args, "out", ""):
        try:
            _prepare_out_path(args.out)
        except PermissionError:
            print("거부: --out 경로가 스크립트 폴더 안입니다(읽기 전용 보호).", file=sys.stderr)
            return 2
        except ValueError as e:
            print(f"거부: {e}", file=sys.stderr)
            return 2

    if cmd == "verify":
        res = _verify()
        if args.out:
            _atomic_write_json(args.out, res)
        if args.quiet:
            _print_json({
                "schema": res.get("schema"),
                "tool_version": TOOL_VERSION,
                "all_expected_match": res.get("all_expected_match"),
                "representative_5": [
                    {"action_label": r["action_label"], "verdict": r["verdict"], "match": r["match"]}
                    for r in res.get("representative_5", [])
                ],
            }, True)
        else:
            _print_json(res)
        return 0 if res.get("all_expected_match") else 1

    if cmd == "selftest":
        res = _selftest()
        if args.out:
            _atomic_write_json(args.out, res)
        if args.quiet:
            _print_json({
                "schema": res["schema"], "passed": res["passed"],
                "total": res["total"], "ok": res["ok"],
            }, True)
        else:
            _print_json(res)
        return 0 if res["ok"] else 1

    if cmd == "status":
        res = _status()
        if args.out:
            _atomic_write_json(args.out, res)
        _print_json(res, args.quiet)
        return 0

    if cmd == "check":
        return _cli_check(args)

    if cmd == "summary":
        return _cli_summary(args)

    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
