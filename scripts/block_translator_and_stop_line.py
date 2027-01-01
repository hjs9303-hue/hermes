#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""block_translator_and_stop_line.py — 막힘 자동 통역기 + 수리 중단선 (V1 · 0원 · 읽기 전용)

13번 막힘 자동 통역기
  차단 사유(blocked_reason) 한 줄을 아래 5칸으로 번역한다(LLM 0회).
    {cause, solver_part, required_condition, release_when, owner_type}
      - cause              : 막힘 원인 코드(영문 snake_case)
      - solver_part        : 이 막힘을 풀 수 있는 기존 부품(실제 스크립트/모듈)
      - required_condition : 풀리기 위해 충족돼야 하는 조건
      - release_when       : 언제 풀리는지
      - owner_type         : 풀 책임 유형(선행 티켓 / 자동 해제 / 일꾼 수리 / 사람 승인 / 총괄팀 결정 / UNKNOWN)
  * 모르는 사유는 억지로 맞히지 않고 정직하게 cause="UNKNOWN" (5칸 모두 UNKNOWN, matched=False, confidence=0.0).
  * 기존 zero_token_diag_matcher.py 를 보조 판독기로 재사용한다(없으면 내장 규칙만으로 동작).
  * 티켓 문맥(hold_reason·gate_reason·decision_owner·resume_after·rework_count 등)을 context 로 주면 더 정확히 번역한다.

45번 수리 중단선
  check_stop_line(attempts, max_retries=3) → STOP_AND_ESCALATE | CONTINUE
  * 연속 실패가 max_retries(기본 3회) 이상이면 자동 수리 STOP + 증거 요약 + 복구 방법 요약.
  * 성공이 하나라도 끼면 연속 실패는 0부터 다시 센다(fail,fail,ok,fail → 1회 → CONTINUE).
  * attempts 입력: 정수(연속 실패 횟수) · 시도 기록 list[dict|bool|str] · 카운터 dict
    (예: queue_failure_counters.json 의 {"timeout_no_heartbeat": 5, ...}) · 래퍼 dict {"attempts": [...], "ticket_id": ...}.

실측(live) — queue.db 읽기 전용
  scan_live() 는 queue.db 를 `file:...?mode=ro` URI + `PRAGMA query_only=ON` 으로만 열어
  활성·보류 티켓의 blocked_reason 을 번역·집계하고,
  queue_failure_counters.json 기준 수리 중단선 걸린 건수를 센다.

안전 규칙
  - 순수 Python stdlib (hashlib/json/os/re/sqlite3/sys/time/tempfile/importlib 외 안 씀).
  - 네트워크·LLM·서브프로세스 0회. 파일 쓰기 0회(읽기만 — 예외: CLI --out 출력 파일만).
  - 새 데몬/타이머/DB 0. delete=0. 기존 코어 파일 무수정.
  - queue.db 는 반드시 읽기 전용 연결만 쓴다.

롤백
  BLOCK_STOP_LINE_V1=0
    → translate(): matched=False, source="rollback"
    → check_stop_line(): decision="DISABLED", skipped=True
    → scan_live(): skipped JSON, rc=0

CLI
  python3 block_translator_and_stop_line.py translate "선행 미완료: 261227-361"
  python3 block_translator_and_stop_line.py translate --stdin
  python3 block_translator_and_stop_line.py stop-line --count 3
  python3 block_translator_and_stop_line.py stop-line --attempts-json '[{"ok": false}, ...]'
  python3 block_translator_and_stop_line.py stop-line --stdin
  python3 block_translator_and_stop_line.py live [--out live.json] [--top 10]
  python3 block_translator_and_stop_line.py status
  python3 block_translator_and_stop_line.py --selftest
  python3 block_translator_and_stop_line.py --meta
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
import tempfile
import time

# ---------------------------------------------------------------- 상수
ROLLBACK_ENV = "BLOCK_STOP_LINE_V1"
ROLLBACK_SPEC = "BLOCK_STOP_LINE_V1=0"
SCHEMA = "block_translator_and_stop_line_v1"
CAUSE_UNKNOWN = "UNKNOWN"

ENV_QUEUE_DB = "BLOCK_STOP_LINE_QUEUE_DB"
ENV_QUEUE_ROOT = "BLOCK_STOP_LINE_QUEUE_ROOT"
ENV_COUNTERS = "BLOCK_STOP_LINE_FAILURE_COUNTERS"
ENV_DIAG = "BLOCK_STOP_LINE_DIAG_MATCHER"

REQUIRED_KEYS = ("cause", "solver_part", "required_condition", "release_when", "owner_type")

OWNER_TYPES = ("선행 티켓", "자동 해제", "일꾼 수리", "사람 승인", "총괄팀 결정", "UNKNOWN")

DEFAULT_MAX_RETRIES = 3

DECISION_CONTINUE = "CONTINUE"
DECISION_STOP = "STOP_AND_ESCALATE"
DECISION_DISABLED = "DISABLED"


# ---------------------------------------------------------------- 공통 유틸
def enabled():
    """롤백 스위치. BLOCK_STOP_LINE_V1=0 이면 False."""
    return os.environ.get(ROLLBACK_ENV, "1").strip() != "0"


def _now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.localtime())


def _home():
    return os.path.expanduser("~")


def _default_queue_db():
    return os.environ.get(ENV_QUEUE_DB) or os.path.join(_home(), ".hermes", "state", "queue.db")


def _default_queue_root():
    return os.environ.get(ENV_QUEUE_ROOT) or os.path.join(_home(), ".hermes", "local_queue", "백로그_큐")


def _default_counters_path():
    return os.environ.get(ENV_COUNTERS) or os.path.join(_home(), ".hermes", "state", "queue_failure_counters.json")


def _default_diag_path():
    return os.environ.get(ENV_DIAG) or os.path.join(_home(), ".hermes", "scripts", "zero_token_diag_matcher.py")


def _int_or_none(v):
    try:
        if v is None or isinstance(v, bool):
            return None
        s = str(v).strip()
        if not s:
            return None
        return int(float(s))
    except Exception:
        return None


def _owner_for_ctx(ctx, default):
    """decision_owner 로 owner_type 보정(총괄 → 총괄팀 결정, pickle/피클 → 사람 승인)."""
    do = str((ctx or {}).get("decision_owner") or "").strip().lower()
    if "총괄" in do:
        return "총괄팀 결정"
    if do and ("pickle" in do or "피클" in do or "사람" in do or do == "user"):
        return "사람 승인"
    return default


def _ids_from(text):
    """티켓 ID 꼴(261227-P1-READING-APP-LIBRARY-CORE, 261228-212 등)만 뽑는다."""
    return list(dict.fromkeys(re.findall(r"\b\d{6}-[A-Za-z0-9][A-Za-z0-9_\-]*", text or "")))


# ---------------------------------------------------------------- 13번: 규칙별 빌더 (m, full_text, ctx) -> dict
def _b_fake_done(m, full, ctx):
    cnt = None
    mm = re.search(r"(\d+)\s*회\s*거짓\s*완료", full) or re.search(r"거짓\s*완료\s*(\d+)\s*회", full)
    if mm:
        cnt = _int_or_none(mm.group(1))
    if cnt is None:
        cnt = _int_or_none((ctx or {}).get("rework_count"))
    hr = str((ctx or {}).get("hold_reason") or "").strip()
    owner = _owner_for_ctx(ctx, "사람 승인")
    if cnt:
        req = "하루 %d회 거짓 완료 반송(자동 잠금) 해제 — 게이트 미통과 원인을 고친 뒤 재완료" % cnt
    else:
        req = "거짓 완료 반송(자동 잠금) 해제 — 게이트 미통과 원인을 고친 뒤 재완료"
    return {
        "cause": "fake_done_auto_lock",
        "cause_label": "거짓 완료 반송 자동 잠금",
        "solver_part": "queue_board.py(rework/ban) + work_core.py verify",
        "required_condition": req,
        "release_when": "decision_owner(%s)가 잠금을 풀고 rework 사유를 해소했을 때"
                        % ((ctx or {}).get("decision_owner") or "피클/총괄"),
        "owner_type": owner,
        "next_action": "거짓 완료 원인(게이트 미통과 항목)부터 고치고 잠금 해제를 요청하세요.",
        "confidence": 0.94,
        "used_context": bool(hr or (ctx or {}).get("rework_count")),
        "evidence": {"rework_count": cnt, "hold_reason": hr},
    }


def _b_stale_lease(m, full, ctx):
    also_ui = "ui_dynamic_gate" in full
    cond = "선점(next)이 새 lease_token을 발급해 이전 토큰이 재사용되지 않음"
    if also_ui:
        cond += " + ui_dynamic_gate 위반 0건"
    return {
        "cause": "stale_lease_token_reused",
        "cause_label": "낡은 lease_token 재사용 차단",
        "solver_part": "work_core.py(선점 lease_token 회전)" + (" + ui_dynamic_gate.py" if also_ui else ""),
        "required_condition": cond,
        "release_when": "새 lease_token으로 재선점하는 즉시",
        "owner_type": "일꾼 수리",
        "next_action": "work_core.py next 로 새 lease_token 을 받아 다시 선점하세요(이전 토큰 재사용 금지).",
        "confidence": 0.93,
        "used_context": False,
        "evidence": {"also_ui_dynamic_gate": also_ui},
    }


# 270101 지우님 지시(총괄팀 역류 근본 수리): "기준선" 이라는 단어 하나만으로 기술 업무를
#   총괄팀 결정으로 넘기던 오분류를 막는다. 실제 결정·승인·정책 맥락이 있을 때만 총괄팀 결정,
#   단순 기술 문맥의 "기준선"(예: 기준선 대비 위반 3건 수리)은 일꾼 수리(any)로 통과.
#   롤백(1초): BLOCK_STOP_LINE_UI_GATE_DECISION_V1=0 → 예전처럼 "기준선" 단어만으로 총괄팀 결정.
UI_GATE_DECISION_FLAG = "BLOCK_STOP_LINE_UI_GATE_DECISION_V1"
_UI_GATE_DECISION_RX = re.compile(
    r"(?:결정\s*대기|결정대기|"
    r"총괄\s*(?:기준선|결정|판단|팀|승인|예외)|총괄팀|"
    r"기준선\s*예외|예외\s*(?:승인|허용|인정)|"
    r"(?:정책|방침)\s*(?:결정|승인|변경|판단|허용)|"
    r"(?:승인|허용)\s*(?:대기|필요|요청|받|후|여부))",
    re.I)


def _ui_gate_decision_context(full):
    """ui_dynamic_gate 막힘을 총괄팀 결정으로 넘길 만한 실제 맥락인가(기준선 단어만으로는 아니다)."""
    if os.environ.get(UI_GATE_DECISION_FLAG, "1").strip() == "0":
        return "결정 대기" in full or "기준선" in full  # 롤백: 예전 동작 그대로
    return bool(_UI_GATE_DECISION_RX.search(full or ""))


def _b_ui_gate(m, full, ctx):
    route = ""
    rr = re.search(r"ui_dynamic_gate\s+(/[A-Za-z0-9_\-]+)", full) or \
        re.search(r"ui_dynamic_gate[^\n/]{0,12}(/[A-Za-z0-9_\-]+)", full)
    if rr:
        route = rr.group(1)
    cond = ("ui_dynamic_gate %s 위반 0건" % route if route else "ui_dynamic_gate 위반 0건")
    cond += "(버튼 가림·무반응 버튼·CLS 등 해소)"
    owner = "총괄팀 결정" if _ui_gate_decision_context(full) else "일꾼 수리"
    if owner == "총괄팀 결정" and "기준선" in full:
        cond += " — 또는 총괄 기준선 예외 승인"
    return {
        "cause": "ui_dynamic_gate_fail",
        "cause_label": "UI 동적 게이트 실패(실기기 화면 검사)",
        "solver_part": "ui_dynamic_gate.py + work_core.py verify",
        "required_condition": cond,
        "release_when": "게이트 통과 후 work_core verify 재실행이 통과할 때",
        "owner_type": owner,
        "next_action": ("총괄팀에 기준선 예외/수리 여부를 물으세요." if owner == "총괄팀 결정"
                        else "ui_dynamic_gate.py 위반 항목을 고치고 verify 를 다시 돌리세요."),
        "confidence": 0.93,
        "used_context": False,
        "evidence": {"route": route},
    }


def _b_switch(m, full, ctx):
    ms = re.search(r"zero_streak\s*(\d+)", full)
    streak = _int_or_none(ms.group(1)) if ms else None
    mm = re.search(r"연속\s*(\d+)", full)
    target = _int_or_none(mm.group(1)) if mm else None
    cond = "전환 조건 충족: zero_streak ≥ %d & folder_view_ready true" % (target or 30)
    if streak is not None:
        cond += " (현재 zero_streak %d)" % streak
    return {
        "cause": "switch_condition_unmet",
        "cause_label": "전환 조건 미충족(zero_streak 대기)",
        "solver_part": "queue_db.py(zero_streak) + folder_view_ready_watch.py",
        "required_condition": cond,
        "release_when": "조건 충족 시 자동 해제(매 회차 재확인)",
        "owner_type": "자동 해제",
        "next_action": "queue_bypass_history.jsonl 의 zero_streak 를 보고 조건을 채우세요(강행 금지).",
        "confidence": 0.92,
        "used_context": False,
        "evidence": {"zero_streak": streak, "target_streak": target or 30},
    }


def _b_scope(m, full, ctx):
    return {
        "cause": "scope_too_large",
        "cause_label": "10분 한도 초과 — 범위 구체화 필요",
        "solver_part": "총괄팀(티켓 분해) + work_core.py",
        "required_condition": "대상·하위범위·검증을 10분 이내로 구체화(티켓 쪼개기)",
        "release_when": "총괄팀이 10분 이내 단위로 범위를 다시 적었을 때",
        "owner_type": "총괄팀 결정",
        "next_action": "티켓을 10분 이내 단위로 쪼개고 대상·검증 명령을 함께 적으세요.",
        "confidence": 0.90,
        "used_context": False,
        "evidence": {},
    }


def _b_install(m, full, ctx):
    return {
        "cause": "install_decision_wait",
        "cause_label": "설치 결정 대기",
        "solver_part": "총괄팀 결정 + 설치 담당",
        "required_condition": "설치·기동 결정 및 설치 완료(SIDECAR_WORKER 기동)",
        "release_when": "총괄팀이 설치를 결정하고 설치가 끝났을 때",
        "owner_type": "총괄팀 결정",
        "next_action": "총괄팀에 설치 여부를 결정받으세요(설치 전 PoC 시작 불가).",
        "confidence": 0.90,
        "used_context": False,
        "evidence": {},
    }


def _b_children(m, full, ctx):
    mm = re.search(r"자식[^\n(]*\(([^)]+)\)", full)
    child = mm.group(1).strip() if mm else ""
    req = ("자식 조각(%s) 모두 완료" % child) if child else "자식 조각 모두 완료"
    return {
        "cause": "children_not_done",
        "cause_label": "자식 조각 완료 대기",
        "solver_part": "dep_unlock.py + 자식 티켓 일꾼",
        "required_condition": req,
        "release_when": "자식 조각이 모두 완료된 뒤 부모 티켓을 종합할 때",
        "owner_type": "선행 티켓",
        "next_action": "자식 조각부터 끝내세요(부모는 자식 완료 뒤 종합).",
        "confidence": 0.92,
        "used_context": False,
        "evidence": {"children": child},
    }


def _b_dep(m, full, ctx):
    after = full.split("선행 미완료", 1)[-1] if "선행 미완료" in full else full
    ids = _ids_from(after) or _ids_from(full)
    if ids:
        req = "선행 티켓 %s 완료 또는 취소" % ", ".join(ids)
        nxt = "선행 티켓을 먼저 끝내세요: %s" % ", ".join(ids)
    else:
        req = "선행 티켓 완료 또는 취소"
        nxt = "선행 티켓 완료를 기다리세요."
    return {
        "cause": "dependency_wait",
        "cause_label": "선행 티켓 완료 대기",
        "solver_part": "dep_unlock.py (선행 완료 시 자동 해제) + queue_board.py",
        "required_condition": req,
        "release_when": "선행이 완료·취소되면 다음 dep_unlock 회차에 자동 해제",
        "owner_type": "선행 티켓",
        "next_action": nxt,
        "confidence": 0.96,
        "used_context": False,
        "evidence": {"dependency_ids": ids},
    }


def _b_resume(m, full, ctx):
    mm = re.search(r"(\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?)", full)
    when = mm.group(1).strip() if mm else ""
    if not when:
        when = str((ctx or {}).get("resume_after") or "").strip()
    req = ("재개 시각 %s 경과" % when) if when else "재개 시각 경과"
    rel = ("%s 이후 첫 dep_unlock 회차에 자동 해제" % when) if when else "재개 시각 이후 자동 해제"
    return {
        "cause": "resume_time_wait",
        "cause_label": "재개 시각 대기",
        "solver_part": "dep_unlock.py (재개시각 경과 시 자동 해제)",
        "required_condition": req,
        "release_when": rel,
        "owner_type": "자동 해제",
        "next_action": "재개 시각이 지나면 dep_unlock 이 자동으로 해제합니다.",
        "confidence": 0.95,
        "used_context": bool(not mm and when),
        "evidence": {"resume_at": when},
    }


def _b_return_quarantine(m, full, ctx):
    mm = re.search(r"반송\s*(\d+)\s*회", full)
    cnt = _int_or_none(mm.group(1)) if mm else None
    return {
        "cause": "return_quarantine",
        "cause_label": "반송 누적 격리",
        "solver_part": "queue_board.py 반송격리 + 총괄팀",
        "required_condition": ("반송 %d회 누적 격리 — 총괄팀이 원인 확인 후 재개/폐기 결정" % cnt)
                              if cnt else "반송 누적 격리 — 총괄팀이 원인 확인 후 재개/폐기 결정",
        "release_when": "총괄팀 결정 시",
        "owner_type": "총괄팀 결정",
        "next_action": "총괄팀에 반송 원인과 증거를 넘기세요.",
        "confidence": 0.88,
        "used_context": False,
        "evidence": {"return_count": cnt},
    }


def _b_missing_targets(m, full, ctx):
    owner = "총괄팀 결정" if "총괄팀" in full else "일꾼 수리"
    if owner == "총괄팀 결정":
        part = "queue_board.py context(대상 재지정) + 총괄팀"
        req = "지목한 대상 파일이 실제로 존재하거나, 총괄팀이 대상 교체·폐기를 승인"
        rel = "대상 파일을 고치거나 총괄팀이 승인할 때"
    else:
        part = "queue_board.py context(대상 재지정) + work_core.py verify"
        req = "지목한 대상 파일이 실제로 존재하도록 대상 재지정(없으면 티켓 폐기 제안)"
        rel = "대상 파일을 다시 지정하고 verify가 통과할 때"
    return {
        "cause": "missing_target_files",
        "cause_label": "대상 파일 없음",
        "solver_part": part,
        "required_condition": req,
        "release_when": rel,
        "owner_type": owner,
        "next_action": "지목한 대상 파일이 있는지 확인하고, 없으면 대상을 다시 지정하세요.",
        "confidence": 0.88,
        "used_context": bool((ctx or {}).get("gate_reason")),
        "evidence": {"gate_reason": str((ctx or {}).get("gate_reason") or "")},
    }


def _b_verify_incomplete(m, full, ctx):
    mm = re.search(r"SUMMARY\s*(\d+)\s*/\s*(\d+)", full)
    cur = _int_or_none(mm.group(1)) if mm else None
    tot = _int_or_none(mm.group(2)) if mm else None
    if cur is not None and tot is not None:
        req = "verify 전체 항목 통과(현재 SUMMARY %d/%d → %d/%d로 정리)" % (cur, tot, tot, tot)
    else:
        req = "verify 전체 항목 통과(미반영 편집·드리프트 정리)"
    return {
        "cause": "verify_incomplete",
        "cause_label": "검증 미통과(SUMMARY 미달)",
        "solver_part": "work_core.py verify + ui_dynamic_gate.py",
        "required_condition": req,
        "release_when": "검증 재실행이 통과할 때",
        "owner_type": "일꾼 수리",
        "next_action": "verify-all SUMMARY 미달 항목(미반영 편집·드리프트)을 정리하고 다시 검증하세요.",
        "confidence": 0.85,
        "used_context": False,
        "evidence": {"summary_current": cur, "summary_total": tot},
    }


def _b_return_limit(m, full, ctx):
    cnt = _int_or_none((ctx or {}).get("return_count"))
    if cnt is None:
        mm = re.search(r"(\d+)\s*회\s*반납", full)
        cnt = _int_or_none(mm.group(1)) if mm else None
    resume_at = str((ctx or {}).get("resume_after") or "").strip()
    if cnt:
        req = "반납 %d회 초과 해소 — 선행 일을 확인하고 총괄팀이 재개를 결정" % cnt
    else:
        req = "반납 초과 해소 — 선행 일을 확인하고 총괄팀이 재개를 결정"
    if resume_at:
        rel = "%s 이후 총괄팀이 재개를 결정했을 때" % resume_at
    else:
        rel = "총괄팀이 재개를 결정했을 때"
    return {
        "cause": "return_limit_exceeded",
        "cause_label": "반납 초과 — 대기열 자동 복귀 중단",
        "solver_part": "queue_board.py 반납한도(261213-35) + 총괄팀",
        "required_condition": req,
        "release_when": rel,
        "owner_type": "총괄팀 결정",
        "next_action": "반납 원인과 선행 일을 확인하고 총괄팀에 재개를 요청하세요.",
        "confidence": 0.90,
        "used_context": bool(cnt is not None or resume_at),
        "evidence": {"return_count": cnt, "escalated_to": str((ctx or {}).get("escalated_to") or ""),
                     "resume_after": resume_at},
    }


def _b_human_approval(m, full, ctx):
    owner = _owner_for_ctx(ctx, "사람 승인")
    return {
        "cause": "human_approval_wait",
        "cause_label": "사람 승인·결정 대기",
        "solver_part": "queue_board.py approve / hq_hold.py",
        "required_condition": "사람(decision_owner)의 승인·결정",
        "release_when": "사람이 승인하고 hold_reason을 비웠을 때",
        "owner_type": owner,
        "next_action": "decision_owner 에게 승인·결정을 요청하세요.",
        "confidence": 0.90,
        "used_context": bool((ctx or {}).get("decision_owner")),
        "evidence": {"decision_owner": str((ctx or {}).get("decision_owner") or ""),
                     "hold_reason": str((ctx or {}).get("hold_reason") or "")},
    }


def _b_team_decision(m, full, ctx):
    return {
        "cause": "team_decision_wait",
        "cause_label": "총괄팀 결정 대기",
        "solver_part": "총괄팀 결정",
        "required_condition": "총괄팀의 판단·결정",
        "release_when": "총괄팀이 결정을 내릴 때",
        "owner_type": "총괄팀 결정",
        "next_action": "총괄팀에 결정을 요청하세요.",
        "confidence": 0.86,
        "used_context": False,
        "evidence": {},
    }


def _b_gate_residual(m, full, ctx):
    return {
        "cause": "gate_reason_residual",
        "cause_label": "게이트 사유 잔존",
        "solver_part": "work_core.py verify + queue_board.py",
        "required_condition": "gate_reason 해소(게이트 지적 사항 수정 후 verify 통과)",
        "release_when": "게이트 사유를 고치고 verify가 통과할 때",
        "owner_type": "일꾼 수리",
        "next_action": "gate_reason 에 적힌 지적 사항을 고치고 verify 를 다시 돌리세요.",
        "confidence": 0.88,
        "used_context": bool((ctx or {}).get("gate_reason")),
        "evidence": {"gate_reason": str((ctx or {}).get("gate_reason") or "")},
    }


def _b_hold_residual(m, full, ctx):
    return {
        "cause": "hold_reason_residual",
        "cause_label": "보류 사유(hold_reason) 잔존",
        "solver_part": "hold_unblock.py + dep_unlock.py",
        "required_condition": "hold_reason 보류 사유 해소 후 hold 해제",
        "release_when": "hold_reason을 비우고 decision_owner가 승인할 때",
        "owner_type": _owner_for_ctx(ctx, "사람 승인"),
        "next_action": "hold_reason 에 적힌 보류 사유를 확인하고 해소하세요.",
        "confidence": 0.88,
        "used_context": bool((ctx or {}).get("hold_reason")),
        "evidence": {"hold_reason": str((ctx or {}).get("hold_reason") or ""),
                     "decision_owner": str((ctx or {}).get("decision_owner") or "")},
    }


# 우선순위 순 — 먼저 맞는 것이 대표 cause, 나머지 맞는 것은 related_causes 로 남긴다.
_RULES = [
    ("fake_done_auto_lock",
     re.compile(r"거짓\s*완료|가짜\s*완료|fake[_ ]?(?:done|bounce)", re.I), _b_fake_done),
    ("stale_lease_token_reused",
     re.compile(r"stale_lease_token_reused|lease_token[^\n]{0,12}(?:재사용|회전하지)", re.I), _b_stale_lease),
    ("ui_dynamic_gate_fail",
     re.compile(r"ui_dynamic_gate|UI\s*동적\s*게이트", re.I), _b_ui_gate),
    ("switch_condition_unmet",
     re.compile(r"전환\s*조건\s*미충족|zero_streak|folder_view_ready", re.I), _b_switch),
    ("scope_too_large",
     re.compile(r"10분\s*한도\s*초과|규모\s*미지정[^\n]{0,20}한도|예상\s*\d+\s*분[^\n]{0,20}(?:한도|초과)", re.I),
     _b_scope),
    ("install_decision_wait",
     re.compile(r"미설치|설치\s*결정\s*대기|설치\s*불가|SIDECAR_WORKER_V1\s*0건", re.I), _b_install),
    ("children_not_done",
     re.compile(r"자식[^\n]{0,60}완료\s*뒤|자식\s*(?:조각|티켓)[^\n]{0,30}완료|하위\s*(?:조각|티켓)[^\n]{0,30}완료", re.I),
     _b_children),
    ("dependency_wait",
     re.compile(r"선행\s*미완료", re.I), _b_dep),
    ("resume_time_wait",
     re.compile(r"재개시각\s*대기|resume_after\s*[:：]?\s*대기", re.I), _b_resume),
    ("return_quarantine",
     re.compile(r"반송\s*격리|반송\s*\d+\s*회", re.I), _b_return_quarantine),
    ("missing_target_files",
     re.compile(r"실물\s*0건|지목한\s*파일이\s*모두\s*없|파일이\s*모두\s*없습니다|실제\s*파일\s*0건|파일\s*0건", re.I),
     _b_missing_targets),
    ("verify_incomplete",
     re.compile(r"verify[- ]?all\s*SUMMARY|SUMMARY\s*\d+\s*/\s*\d+|완료\s*불가", re.I), _b_verify_incomplete),
    ("return_limit_exceeded",
     re.compile(r"반납\s*\d+\s*회\s*초과|반납\s*초과|대기열\s*자동\s*복귀\s*중단", re.I), _b_return_limit),
    ("human_approval_wait",
     re.compile(r"사람\s*승인|사람\s*결정|결정\s*대기|승인\s*필요|승인\s*대기|결재\s*전|판단\s*승인|사람\s*답", re.I),
     _b_human_approval),
    ("team_decision_wait",
     re.compile(r"총괄팀|총괄\s*(?:기준선|결정|판단)|기준선\s*예외|별건\s*수리", re.I), _b_team_decision),
    ("gate_reason_residual",
     re.compile(r"차단\s*사유\s*잔존[^\n]{0,8}gate_reason|gate_reason", re.I), _b_gate_residual),
    ("hold_reason_residual",
     re.compile(r"차단\s*사유\s*잔존[^\n]{0,8}hold_reason|hold_reason", re.I), _b_hold_residual),
]

# zero_token_diag_matcher 가 준 cause 중 기존 부품이 분명한 것만 solver_part 로 연결(지어내지 않음).
DIAG_PART_MAP = {
    "ui_dynamic_gate_fail": "ui_dynamic_gate.py + work_core.py verify",
    "verify_fail": "work_core.py verify",
    "file_held": "core_lock.py",
    "sqlite_locked": "queue.db/research.db 잠금 해제(RESEARCH_DB_BUSY_TIMEOUT_V1)",
    "sha_mismatch": "work_core.py verify + exit_sha_guard.py",
    "timeout_no_heartbeat": "work_core.py (하트비트) — 20분 이내 단위로 쪼개기",
}


# ---------------------------------------------------------------- zero_token_diag_matcher 보조 판독기
_ZDM_CACHE = {"path": None, "inst": None, "module": None}


def _load_diag_matcher():
    """기존 zero_token_diag_matcher.py 를 읽기 전용으로 로드(없으면 None)."""
    path = _default_diag_path()
    if not os.path.isfile(path):
        alt = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zero_token_diag_matcher.py")
        if os.path.isfile(alt):
            path = alt
    if not os.path.isfile(path):
        return None
    if _ZDM_CACHE.get("path") == path and _ZDM_CACHE.get("inst") is not None:
        return _ZDM_CACHE["inst"]
    try:
        spec = importlib.util.spec_from_file_location("zero_token_diag_matcher", path)
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        inst = mod.DiagMatcher()
        _ZDM_CACHE["path"] = path
        _ZDM_CACHE["inst"] = inst
        _ZDM_CACHE["module"] = mod
        return inst
    except Exception:
        return None


def _diag_lookup(text):
    inst = _load_diag_matcher()
    if inst is None:
        return None
    try:
        return inst.diagnose(text)
    except Exception:
        return None


# ---------------------------------------------------------------- 13번: translate()
def _unknown_translation(note="", source="none"):
    return {
        "cause": CAUSE_UNKNOWN,
        "cause_label": "알 수 없는 막힘",
        "solver_part": CAUSE_UNKNOWN,
        "required_condition": CAUSE_UNKNOWN,
        "release_when": CAUSE_UNKNOWN,
        "owner_type": CAUSE_UNKNOWN,
        "next_action": "원문 사유를 그대로 사람/총괄에게 넘기세요.",
        "matched": False,
        "confidence": 0.0,
        "source": source,
        "related_causes": [],
        "evidence": {},
        "note": note,
        "rollback_env": ROLLBACK_SPEC,
        "enabled": enabled(),
    }


def _rollback_translation():
    d = _unknown_translation("BLOCK_STOP_LINE_V1=0 롤백 상태 — 막힘 통역을 건너뜁니다.", source="rollback")
    d["skipped"] = True
    d["enabled"] = False
    return d


def translate(blocked_reason, context=None):
    """차단 사유를 {cause, solver_part, required_condition, release_when, owner_type} 로 번역한다.

    모르면 추측하지 않고 5칸 모두 "UNKNOWN"(matched=False, confidence=0.0)을 돌려준다.
    context(dict) 가 있으면 hold_reason·gate_reason 을 함께 읽고 decision_owner·rework_count 로 보정한다.
    """
    if not enabled():
        return _rollback_translation()
    ctx = dict(context) if isinstance(context, dict) else {}
    raw = "" if blocked_reason is None else str(blocked_reason).strip()
    if not raw:
        alt = str(ctx.get("hold_reason") or ctx.get("gate_reason") or "").strip()
        if alt:
            raw = alt
        else:
            d = _unknown_translation("blocked_reason이 비어 있어요.")
            d["evidence"] = {"blocked_reason": ""}
            return d

    full_parts = [raw]
    for key in ("hold_reason", "gate_reason"):
        val = str(ctx.get(key) or "").strip()
        if val and val not in raw:
            full_parts.append(val)
    full = " ".join(full_parts)

    matches = []
    for cause, rx, builder in _RULES:
        mm = rx.search(full)
        if not mm:
            continue
        try:
            built = builder(mm, full, ctx)
        except Exception:
            built = None
        if not built:
            continue
        built.setdefault("cause", cause)
        built.setdefault("cause_label", cause)
        built.setdefault("confidence", 0.85)
        built.setdefault("evidence", {})
        built.setdefault("used_context", False)
        matches.append(built)

    if matches:
        primary = dict(matches[0])
        used_ctx = bool(primary.pop("used_context", False))
        related = [x["cause"] for x in matches[1:] if x.get("cause") and x["cause"] != primary.get("cause")]
        out = {
            "cause": primary.get("cause") or CAUSE_UNKNOWN,
            "cause_label": primary.get("cause_label") or "",
            "solver_part": primary.get("solver_part") or CAUSE_UNKNOWN,
            "required_condition": primary.get("required_condition") or CAUSE_UNKNOWN,
            "release_when": primary.get("release_when") or CAUSE_UNKNOWN,
            "owner_type": primary.get("owner_type") or CAUSE_UNKNOWN,
            "next_action": primary.get("next_action") or "",
            "matched": True,
            "confidence": round(float(primary.get("confidence") or 0.0), 2),
            "source": "builtin+context" if used_ctx else "builtin",
            "related_causes": related,
            "evidence": primary.get("evidence") or {},
            "rollback_env": ROLLBACK_SPEC,
            "enabled": True,
        }
        return out

    # 내장 규칙에 없으면 기존 zero_token_diag_matcher.py 에게 한 번 물어본다.
    dm = _diag_lookup(full)
    if dm and dm.get("matched"):
        cause = str(dm.get("cause") or "").strip()
        if cause and cause != CAUSE_UNKNOWN:
            hint = str(dm.get("fix_hint") or "").strip()
            part = DIAG_PART_MAP.get(cause) or ("zero_token_diag_matcher.py 처방 — " + hint[:120])
            return {
                "cause": cause,
                "cause_label": "zero_token_diag_matcher 판독",
                "solver_part": part,
                "required_condition": hint or CAUSE_UNKNOWN,
                "release_when": "처방 적용 후 재검증이 통과할 때",
                "owner_type": "일꾼 수리",
                "next_action": hint[:200],
                "matched": True,
                "confidence": round(float(dm.get("confidence") or 0.0) * 0.9, 2),
                "source": "zero_token_diag_matcher:" + str(dm.get("source") or ""),
                "related_causes": [],
                "evidence": {"diag_rollback_env": dm.get("rollback_env") or ""},
                "rollback_env": ROLLBACK_SPEC,
                "enabled": True,
            }

    d = _unknown_translation("알려진 막힘 규칙·zero_token_diag_matcher 어디에도 맞지 않아요.")
    d["evidence"] = {"blocked_reason": raw}
    return d


# ---------------------------------------------------------------- 45번: check_stop_line()
_SUCCESS_WORDS = {"ok", "success", "succeeded", "pass", "passed", "성공", "정상", "continue", "완료", "해제", "통과"}
_FAIL_WORDS = {"fail", "failed", "error", "err", "실패", "blocked", "timeout", "stop", "abort", "예외", "반송"}


def _attempt_ok(rec):
    """시도 기록 dict 에서 성공 여부를 판정한다(보수적: 애매하면 실패)."""
    for k in ("ok", "success", "passed", "succeeded"):
        if k in rec and isinstance(rec[k], bool):
            return rec[k]
    for k in ("status", "result", "outcome", "decision", "state"):
        if k in rec and str(rec[k]).strip():
            s = str(rec[k]).strip().lower()
            if s in _SUCCESS_WORDS:
                return True
            if s in _FAIL_WORDS:
                return False
            # 한국어 조합 등은 실패로 본다(보수)
            return False
    for k in ("rc", "exit_code", "returncode"):
        if k in rec and rec[k] is not None:
            try:
                return int(rec[k]) == 0
            except Exception:
                return False
    if "ok" in rec:
        return bool(rec["ok"])
    return False


def _norm_attempt(item, index=0):
    if isinstance(item, dict):
        ok = _attempt_ok(item)
        reason = ""
        for k in ("reason", "error", "cause", "msg", "message", "blocked_reason", "detail"):
            v = item.get(k)
            if v:
                reason = str(v).strip()
                break
        at = ""
        for k in ("at", "ts", "time", "timestamp", "when"):
            v = item.get(k)
            if v:
                at = str(v).strip()
                break
        action = ""
        for k in ("action", "op", "kind", "tool", "step"):
            v = item.get(k)
            if v:
                action = str(v).strip()
                break
        rc = item.get("rc", item.get("exit_code"))
        return {
            "ok": bool(ok),
            "reason": reason or ("성공" if ok else "실패"),
            "at": at,
            "action": action,
            "rc": rc,
            "ticket_id": str(item.get("ticket_id") or item.get("id") or ""),
            "rollback_env": str(item.get("rollback_env") or ""),
            "counter": str(item.get("counter") or ""),
            "index": index,
        }
    if isinstance(item, bool):
        return {"ok": item, "reason": "성공" if item else "실패", "at": "", "action": "", "rc": None,
                "ticket_id": "", "rollback_env": "", "counter": "", "index": index}
    if isinstance(item, str):
        s = item.strip()
        ok = s.lower() in _SUCCESS_WORDS
        return {"ok": ok, "reason": "성공" if ok else (s or "실패"), "at": "", "action": "", "rc": None,
                "ticket_id": "", "rollback_env": "", "counter": "", "index": index}
    if isinstance(item, (int, float)) and not isinstance(item, bool):
        rc = int(item)
        return {"ok": rc == 0, "reason": "rc=%d" % rc, "at": "", "action": "", "rc": rc,
                "ticket_id": "", "rollback_env": "", "counter": "", "index": index}
    return {"ok": False, "reason": "알 수 없는 시도 기록", "at": "", "action": "", "rc": None,
            "ticket_id": "", "rollback_env": "", "counter": "", "index": index}


def _normalize_attempts(attempts):
    """다양한 attempts 입력을 (records, meta) 로 정규화한다."""
    meta = {}
    if attempts is None:
        return [], meta
    if isinstance(attempts, bool):
        raise TypeError("attempts must not be bool")
    if isinstance(attempts, int):
        n = max(0, int(attempts))
        meta["consecutive_override"] = n
        meta["total_override"] = n
        return [], meta
    if isinstance(attempts, (list, tuple)):
        return [_norm_attempt(x, i) for i, x in enumerate(attempts)], meta
    if isinstance(attempts, dict):
        for key in ("attempts", "history", "records", "runs", "tries"):
            if key in attempts:
                recs, m2 = _normalize_attempts(attempts[key])
                meta.update(m2)
                for k in ("ticket_id", "cause", "rollback_env", "max_retries"):
                    if k in attempts and attempts[k] not in (None, ""):
                        meta[k] = attempts[k]
                return recs, meta
        nums = {}
        all_numeric = bool(attempts)
        for k, v in attempts.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nums[k] = int(v)
            elif isinstance(v, str) and v.strip().lstrip("-").isdigit():
                nums[k] = int(v.strip())
            else:
                all_numeric = False
        if all_numeric and nums:
            recs = []
            breakdown = {}
            for k, v in nums.items():
                if v <= 0:
                    continue
                breakdown[k] = v
                for _ in range(min(v, 1000)):
                    recs.append({"ok": False, "reason": k, "at": "", "action": "", "rc": None,
                                 "ticket_id": "", "rollback_env": "", "counter": k, "index": len(recs)})
            meta["counter_breakdown"] = breakdown
            return recs, meta
        for k in ("consecutive_failures", "fail_count", "failure_count", "failures", "count"):
            if k in attempts and isinstance(attempts[k], (int, float)) and not isinstance(attempts[k], bool):
                n = max(0, int(attempts[k]))
                meta["consecutive_override"] = n
                meta["total_override"] = n
                for kk in ("ticket_id", "cause", "rollback_env"):
                    if kk in attempts and attempts[kk] not in (None, ""):
                        meta[kk] = attempts[kk]
                return [], meta
        if any(k in attempts for k in ("ok", "status", "result", "rc", "outcome")):
            return [_norm_attempt(attempts, 0)], meta
        raise TypeError("unsupported attempts dict: %r" % (list(attempts)[:6],))
    raise TypeError("unsupported attempts type: %s" % type(attempts).__name__)


def _stop_line_rollback(max_retries):
    return {
        "schema": SCHEMA,
        "enabled": False,
        "skipped": True,
        "decision": DECISION_DISABLED,
        "stop": False,
        "consecutive_failures": None,
        "max_retries": max_retries,
        "remaining_retries": None,
        "total_attempts": 0,
        "total_failures": 0,
        "total_successes": 0,
        "reason_code": "ROLLBACK_DISABLED",
        "evidence": {},
        "evidence_summary": "BLOCK_STOP_LINE_V1=0 롤백 — 수리 중단선 판정을 건너뜁니다.",
        "recovery": {},
        "rollback_env": ROLLBACK_SPEC,
        "checked_at": _now_iso(),
    }


def check_stop_line(attempts, max_retries=DEFAULT_MAX_RETRIES, ticket_id=None, cause=None):
    """연속 실패가 max_retries 이상이면 STOP_AND_ESCALATE + 증거/복구 요약, 아니면 CONTINUE."""
    try:
        max_retries = int(max_retries)
    except Exception:
        max_retries = DEFAULT_MAX_RETRIES
    if max_retries < 1:
        raise ValueError("max_retries must be >= 1")

    if not enabled():
        return _stop_line_rollback(max_retries)

    recs, meta = _normalize_attempts(attempts)
    if meta.get("max_retries") is not None and int(max_retries) == DEFAULT_MAX_RETRIES:
        try:
            max_retries = int(meta["max_retries"])
        except Exception:
            pass

    total = meta.get("total_override")
    if total is None:
        total = len(recs)
    total_fail = sum(1 for r in recs if not r["ok"])
    total_ok = sum(1 for r in recs if r["ok"])
    if meta.get("total_override") is not None:
        total_fail = meta["total_override"]
        total_ok = 0

    if meta.get("consecutive_override") is not None:
        consec = int(meta["consecutive_override"])
    else:
        consec = 0
        for r in reversed(recs):
            if not r["ok"]:
                consec += 1
            else:
                break

    stop = consec >= max_retries
    decision = DECISION_STOP if stop else DECISION_CONTINUE
    remaining = 0 if stop else max(0, max_retries - consec)
    reason_code = "NO_ATTEMPTS" if total == 0 else ("RETRY_LIMIT_EXCEEDED" if stop else "RETRY_ALLOWED")

    # 증거 요약
    recent = [r for r in recs if not r["ok"]][-5:]
    recent_summary = []
    for r in recent:
        bit = r.get("reason") or "실패"
        if r.get("action"):
            bit += "(%s)" % r["action"]
        if r.get("at"):
            bit += "@%s" % r["at"]
        recent_summary.append(bit[:120])
    distinct = sorted({(r.get("reason") or "실패") for r in recs if not r["ok"]})
    last_failure = None
    if recent:
        lf = recent[-1]
        last_failure = {"reason": lf.get("reason", ""), "at": lf.get("at", ""),
                        "action": lf.get("action", ""), "rc": lf.get("rc")}
    breakdown = meta.get("counter_breakdown")
    tid = str(ticket_id or meta.get("ticket_id") or (recs[-1].get("ticket_id") if recs else "") or "")
    cs = str(cause or meta.get("cause") or "")

    evidence = {
        "ticket_id": tid,
        "cause": cs,
        "consecutive_failures": consec,
        "total_attempts": total,
        "total_failures": total_fail,
        "total_successes": total_ok,
        "recent_failures": recent_summary,
        "last_failure": last_failure,
        "distinct_reasons": distinct,
        "counter_breakdown": breakdown,
    }
    if recs:
        ats = [r["at"] for r in recs if r.get("at")]
        if ats:
            evidence["first_at"] = ats[0]
            evidence["last_at"] = ats[-1]

    if stop:
        head = ""
        if tid:
            head += "%s: " % tid
        summary = "%s연속 실패 %d회 ≥ 한도 %d회 → 자동 수리 STOP·에스컬레이션." % (head, consec, max_retries)
        if recent_summary:
            summary += " 최근 실패: " + " · ".join(recent_summary)
    elif total == 0:
        summary = "시도 기록 없음 → 첫 시도 가능(한도 %d회)." % max_retries
    else:
        head = ("%s: " % tid) if tid else ""
        summary = "%s연속 실패 %d회 < 한도 %d회 → CONTINUE(남은 재시도 %d회)." % (
            head, consec, max_retries, remaining)

    # 복구 방법 요약
    rbenv = ""
    for r in recs:
        if r.get("rollback_env"):
            rbenv = r["rollback_env"]
            break
    if not rbenv and isinstance(attempts, dict):
        rbenv = str(attempts.get("rollback_env") or "")
    where = [
        "~/.hermes/state/queue_failure_counters.json",
        "~/.hermes/state/work_core_runs/ 최신 영수증",
        "~/.hermes/logs/ 최근 로그",
        "티켓 머리말의 blocked_reason",
    ]
    if stop:
        steps = [
            "자동 수리를 멈추고 원본 로그·영수증·티켓을 그대로 보존하세요(추가 손상 방지).",
            "최근 실패 사유를 확인하세요: " + (", ".join(distinct[:5]) if distinct else "아래 최근 실패 기록"),
            ("롤백 스위치를 먼저 확인하세요: " + rbenv) if rbenv else "원인과 묶인 롤백 스위치가 있으면 먼저 끄세요.",
            "총괄팀에 증거 요약과 함께 넘기고, 사람이 원인을 확인한 뒤에만 다시 시도하세요.",
        ]
        escalate_to = "총괄팀"
    else:
        steps = [
            "재시도 가능(남은 %d회). 같은 실패가 반복되면 로그를 남기고, 한도에 닿으면 자동으로 STOP됩니다." % remaining,
            "성공하면 연속 실패는 0부터 다시 셉니다.",
        ]
        escalate_to = ""

    return {
        "schema": SCHEMA,
        "enabled": True,
        "decision": decision,
        "stop": stop,
        "consecutive_failures": consec,
        "max_retries": max_retries,
        "remaining_retries": remaining,
        "total_attempts": total,
        "total_failures": total_fail,
        "total_successes": total_ok,
        "reason_code": reason_code,
        "evidence": evidence,
        "evidence_summary": summary,
        "recovery": {
            "do_not_retry": stop,
            "steps": steps,
            "where_to_look": where,
            "rollback_env": rbenv,
            "escalate_to": escalate_to,
        },
        "rollback_env": ROLLBACK_SPEC,
        "checked_at": _now_iso(),
    }


# ---------------------------------------------------------------- 실측(live): queue.db 읽기 전용 + 티켓 머리말
def _sha256_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def _read_text(path, limit=200000):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except Exception:
        return ""


def _parse_frontmatter(text):
    """티켓 머리말(--- 블록)의 key: value 만 단순 파싱(읽기 전용 · 외부 라이브러리 없음)."""
    if not text:
        return {}
    t = text.lstrip("\ufeff")
    block = ""
    if t.startswith("---"):
        mm = re.search(r"^---\s*\n(.*?)\n---", t, re.S | re.M)
        if mm:
            block = mm.group(1)
    if not block:
        block = "\n".join(t.splitlines()[:80])
    out = {}
    for ln in block.splitlines():
        if ":" not in ln or ln.startswith((" ", "\t", "-")):
            continue
        k, v = ln.split(":", 1)
        k = k.strip()
        if not re.match(r"^[A-Za-z0-9_]+$", k):
            continue
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
            v = v[1:-1]
        out[k] = v
    return out


def _ro_uri(db_path):
    """file:...?mode=ro URI(경로 특수문자만 최소 이스케이프)."""
    s = str(db_path).replace("%", "%25").replace("?", "%3F").replace("#", "%23")
    return "file:%s?mode=ro" % s


def _connect_ro(db_path):
    con = sqlite3.connect(_ro_uri(db_path), uri=True, timeout=5.0)
    try:
        con.execute("PRAGMA query_only=ON")
        con.execute("PRAGMA busy_timeout=5000")
    except Exception:
        pass
    return con


def _iter_ticket_index(root):
    """대기·보류·진행중 폴더의 .md 를 파일명 -> 경로 로 한 번만 색인한다(읽기 전용)."""
    idx = {}
    for sub in ("보류", "대기", "진행중"):
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames
                           if not (d.startswith("_") or d.startswith("archive") or d.startswith("아카이브"))]
            for fn in filenames:
                if fn.endswith(".md"):
                    idx.setdefault(fn, os.path.join(dirpath, fn))
    return idx


def _bump(d, key):
    d[key] = int(d.get(key, 0)) + 1


def scan_live(queue_db=None, queue_root=None, counters_path=None,
              max_retries=DEFAULT_MAX_RETRIES, top=10):
    """queue.db(읽기 전용) 기준 현재 막힌 티켓 통역 집계 + 수리 중단선 걸린 건수."""
    if not enabled():
        return {"schema": SCHEMA, "enabled": False, "skipped": True,
                "rollback_env": ROLLBACK_SPEC, "generated_at": _now_iso()}
    db_path = queue_db or _default_queue_db()
    root = queue_root or _default_queue_root()
    cpath = counters_path or _default_counters_path()
    out = {
        "schema": SCHEMA,
        "generated_at": _now_iso(),
        "enabled": True,
        "queue_db": {"path": db_path, "exists": os.path.isfile(db_path), "readonly": True,
                     "sha256_before": "", "sha256_after": "", "unchanged": None,
                     "folder_counts": {}},
        "tickets_root": root,
        "blocked": {"scanned_rows": 0, "total": 0, "by_cause": {}, "by_owner_type": {},
                    "by_solver_part": {}, "unknown_total": 0, "unknown_reasons": [],
                    "items": [], "top": []},
        "stop_line": {"max_retries": max_retries, "source": cpath, "tickets_in_file": 0,
                      "tripped_count": 0, "cleared_count": 0, "tripped": [],
                      "counters_updated_at": ""},
        "supplemental_rework": {"checked": 0, "tripped": []},
        "warnings": [],
    }
    warnings = out["warnings"]
    if not os.path.isfile(db_path):
        warnings.append("queue_db_missing:%s" % db_path)
        return out
    out["queue_db"]["sha256_before"] = _sha256_file(db_path)

    rows = []
    try:
        con = _connect_ro(db_path)
        try:
            cur = con.cursor()
            try:
                for folder, n in cur.execute("SELECT folder, COUNT(*) FROM tickets GROUP BY folder"):
                    out["queue_db"]["folder_counts"][str(folder)] = int(n)
            except Exception:
                warnings.append("folder_counts_failed")
            try:
                rows = cur.execute(
                    "SELECT filename, id, folder, status, priority, title, stage, tier, resume_after, updated_at "
                    "FROM tickets WHERE folder IN ('보류','대기','진행중') "
                    "OR status IN ('보류','대기','진행중')"
                ).fetchall()
            except Exception as exc:
                warnings.append("tickets_query_failed:%s" % str(exc)[:80])
        finally:
            con.close()
    except Exception as exc:
        warnings.append("queue_db_open_failed:%s" % str(exc)[:80])
        out["queue_db"]["sha256_after"] = _sha256_file(db_path)
        return out

    out["blocked"]["scanned_rows"] = len(rows)
    index = None
    items = []
    for row in rows:
        filename, tid, folder, status, priority, title, stage, tier, resume_after, updated_at = row
        tid = str(tid or "")
        folder = str(folder or "")
        status = str(status or "")
        path = os.path.join(root, str(filename or ""))
        if not os.path.isfile(path):
            if index is None:
                index = _iter_ticket_index(root)
            path = index.get(os.path.basename(str(filename or "")), "")
        meta = {}
        if path and os.path.isfile(path):
            meta = _parse_frontmatter(_read_text(path))
        else:
            warnings.append("ticket_file_missing:%s" % (tid or filename))

        # 보조 신호: 거짓 완료 반송 횟수(rework_count) 도 같은 중단선으로 판정
        rwc = _int_or_none(meta.get("rework_count"))
        if rwc is not None:
            out["supplemental_rework"]["checked"] += 1
            if rwc > 0:
                sl = check_stop_line(rwc, max_retries=max_retries, ticket_id=tid)
                if sl.get("decision") == DECISION_STOP:
                    out["supplemental_rework"]["tripped"].append({
                        "ticket_id": tid, "field": "rework_count", "count": rwc,
                        "decision": sl["decision"], "evidence_summary": sl.get("evidence_summary", ""),
                    })

        br = str(meta.get("blocked_reason") or "").strip()
        is_blocked = (folder == "보류" or status == "보류" or bool(br))
        if not is_blocked:
            continue

        ctx = {
            "id": tid, "folder": folder, "status": status, "priority": str(priority or ""),
            "title": str(title or ""),
            "resume_after": str(meta.get("resume_after") or resume_after or ""),
            "hold_reason": str(meta.get("hold_reason") or ""),
            "gate_reason": str(meta.get("gate_reason") or ""),
            "decision_owner": str(meta.get("decision_owner") or ""),
            "rework_count": meta.get("rework_count", ""),
            "block_bounce_count": meta.get("block_bounce_count", ""),
            "return_count": meta.get("return_count", ""),
            "escalated_to": meta.get("escalated_to", ""),
            "ready": meta.get("ready", ""), "claimable": meta.get("claimable", ""),
            "depends_on": meta.get("depends_on", ""),
        }
        tr = translate(br, ctx)
        it = {
            "id": tid, "priority": str(priority or ""), "folder": folder, "status": status,
            "title": str(title or ""), "blocked_reason": br,
            "cause": tr.get("cause"), "cause_label": tr.get("cause_label", ""),
            "solver_part": tr.get("solver_part"), "required_condition": tr.get("required_condition"),
            "release_when": tr.get("release_when"), "owner_type": tr.get("owner_type"),
            "matched": bool(tr.get("matched")), "confidence": tr.get("confidence"),
            "source": tr.get("source"), "related_causes": tr.get("related_causes") or [],
        }
        items.append(it)

    out["blocked"]["items"] = items
    out["blocked"]["total"] = len(items)
    for it in items:
        _bump(out["blocked"]["by_cause"], str(it.get("cause") or CAUSE_UNKNOWN))
        _bump(out["blocked"]["by_owner_type"], str(it.get("owner_type") or CAUSE_UNKNOWN))
        _bump(out["blocked"]["by_solver_part"], str(it.get("solver_part") or CAUSE_UNKNOWN))
        if not it.get("matched") or it.get("cause") == CAUSE_UNKNOWN:
            out["blocked"]["unknown_total"] += 1
            r = it.get("blocked_reason") or "(사유 없음)"
            if r not in out["blocked"]["unknown_reasons"]:
                out["blocked"]["unknown_reasons"].append(r)
    # 요약 상위: 막힘 많은 cause 순
    by_cause_sorted = sorted(out["blocked"]["by_cause"].items(), key=lambda kv: (-kv[1], kv[0]))
    out["blocked"]["by_cause"] = dict(by_cause_sorted)
    out["blocked"]["top_causes"] = [{"cause": k, "count": v} for k, v in by_cause_sorted[:int(top or 10)]]

    # 수리 중단선: queue_failure_counters.json (읽기 전용)
    try:
        cd = None
        if os.path.isfile(cpath):
            with open(cpath, "r", encoding="utf-8") as f:
                cd = json.load(f)
        if isinstance(cd, dict):
            tickets = cd.get("tickets") or {}
            out["stop_line"]["tickets_in_file"] = len(tickets)
            out["stop_line"]["counters_updated_at"] = str(cd.get("updated_at") or "")
            tripped = []
            cleared = 0
            for tid, counter in tickets.items():
                res = check_stop_line(counter, max_retries=max_retries, ticket_id=str(tid))
                if res.get("decision") == DECISION_STOP:
                    tripped.append({
                        "ticket_id": str(tid),
                        "decision": res["decision"],
                        "consecutive_failures": res["consecutive_failures"],
                        "total_failures": res["total_failures"],
                        "counter_breakdown": (res.get("evidence") or {}).get("counter_breakdown"),
                        "evidence_summary": res.get("evidence_summary", ""),
                        "rollback_env": (res.get("recovery") or {}).get("rollback_env", ""),
                    })
                else:
                    cleared += 1
            tripped.sort(key=lambda x: (-int(x.get("consecutive_failures") or 0), x["ticket_id"]))
            out["stop_line"]["tripped"] = tripped
            out["stop_line"]["tripped_count"] = len(tripped)
            out["stop_line"]["cleared_count"] = cleared
        else:
            warnings.append("counters_unreadable:%s" % cpath)
    except Exception as exc:
        warnings.append("counters_error:%s" % str(exc)[:80])

    out["queue_db"]["sha256_after"] = _sha256_file(db_path)
    out["queue_db"]["unchanged"] = (out["queue_db"]["sha256_before"] == out["queue_db"]["sha256_after"])
    return out


# ---------------------------------------------------------------- 상태/메타
def status():
    diag_path = _default_diag_path()
    if not os.path.isfile(diag_path):
        alt = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zero_token_diag_matcher.py")
        if os.path.isfile(alt):
            diag_path = alt
    return {
        "schema": SCHEMA,
        "enabled": enabled(),
        "rollback_env": ROLLBACK_SPEC,
        "rule_count": len(_RULES),
        "causes": [r[0] for r in _RULES],
        "owner_types": list(OWNER_TYPES),
        "default_max_retries": DEFAULT_MAX_RETRIES,
        "diag_matcher": {"available": os.path.isfile(diag_path), "path": diag_path},
        "paths": {
            "queue_db": _default_queue_db(),
            "queue_root": _default_queue_root(),
            "failure_counters": _default_counters_path(),
        },
        "readonly": True,
        "llm_calls": 0,
        "note": ("BLOCK_STOP_LINE_V1=0 — 막힘 통역·중단선 꺼짐" if not enabled() else ""),
    }


def meta():
    return {
        "schema": SCHEMA,
        "name": "block_translator_and_stop_line.py",
        "version": "1.0",
        "absorb": {"13": "막힘 자동 통역기", "45": "수리 중단선"},
        "rollback_env": ROLLBACK_SPEC,
        "readonly": True,
        "stdlib_only": True,
        "delete": 0,
    }


# ---------------------------------------------------------------- 내장 셀프테스트
def selftest():
    results = []

    def ck(name, cond, detail=""):
        results.append((name, bool(cond), detail))
        print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(detail)[:200]) if detail else ""))

    old_env = {k: os.environ.get(k) for k in (ROLLBACK_ENV, ENV_QUEUE_DB, ENV_QUEUE_ROOT, ENV_COUNTERS, ENV_DIAG)}
    try:
        for k in (ROLLBACK_ENV, ENV_QUEUE_DB, ENV_QUEUE_ROOT, ENV_COUNTERS, ENV_DIAG):
            os.environ.pop(k, None)

        r1 = translate("선행 미완료: 261227-361")
        ck("translate_dependency", r1.get("cause") == "dependency_wait" and
           "261227-361" in r1.get("required_condition", "") and r1.get("owner_type") == "선행 티켓" and
           all(k in r1 and r1[k] for k in REQUIRED_KEYS), r1.get("cause"))
        r2 = translate("재개시각 대기: 2026-12-28 20:30")
        ck("translate_resume", r2.get("cause") == "resume_time_wait" and "2026-12-28 20:30" in r2.get("release_when", ""),
           r2.get("cause"))
        r3 = translate("[재검증] work_core verify BLOCKED — ui_dynamic_gate /shift rc=1: 버튼가림")
        ck("translate_ui_gate", r3.get("cause") == "ui_dynamic_gate_fail" and "ui_dynamic_gate.py" in r3.get("solver_part", ""),
           r3.get("cause"))
        r4 = translate("오늘 날씨가 참 맑네요 랜덤 텍스트")
        ck("unknown_honest", r4.get("cause") == "UNKNOWN" and r4.get("matched") is False and
           all(r4[k] == "UNKNOWN" for k in REQUIRED_KEYS), r4.get("cause"))

        s2 = check_stop_line(2)
        ck("stopline_2_continue", s2["decision"] == DECISION_CONTINUE and s2["consecutive_failures"] == 2, s2["decision"])
        s3 = check_stop_line(3)
        ck("stopline_3_stop", s3["decision"] == DECISION_STOP and s3["stop"] is True and
           s3.get("evidence_summary") and s3.get("recovery", {}).get("do_not_retry") is True, s3["decision"])
        s4 = check_stop_line([False, False, False, True, False])
        ck("stopline_reset_after_success", s4["decision"] == DECISION_CONTINUE and s4["consecutive_failures"] == 1,
           s4["consecutive_failures"])
        s5 = check_stop_line({"timeout_no_heartbeat": 5, "verify_fail": 0})
        ck("stopline_counter_dict", s5["decision"] == DECISION_STOP and s5["consecutive_failures"] == 5, s5["decision"])

        # 롤백
        os.environ[ROLLBACK_ENV] = "0"
        rb1 = translate("선행 미완료: 1")
        rb2 = check_stop_line(3)
        rb3 = scan_live()
        os.environ.pop(ROLLBACK_ENV, None)
        ck("rollback", rb1.get("source") == "rollback" and rb1.get("cause") == "UNKNOWN" and
           rb2.get("decision") == DECISION_DISABLED and rb3.get("skipped") is True)
        rb4 = translate("선행 미완료: 261227-361")
        ck("rollback_restore", rb4.get("cause") == "dependency_wait", rb4.get("cause"))

        # 격리 실측(임시 DB·임시 티켓) — 라이브 무접촉
        with tempfile.TemporaryDirectory() as td:
            dbp = os.path.join(td, "queue.db")
            con = sqlite3.connect(dbp)
            con.execute("CREATE TABLE tickets(filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT, owner TEXT, "
                        "claimed_by TEXT, priority TEXT, title TEXT, stage TEXT, tier TEXT, lease_until TEXT, "
                        "resume_after TEXT, updated_at REAL)")
            con.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT, "
                        "ticket_id TEXT, detail TEXT, generation TEXT DEFAULT '')")
            con.execute("INSERT INTO tickets VALUES('보류/선행대기/T1.md','T1','보류','보류','any','','P1','티켓1','','','', '', 1)")
            con.execute("INSERT INTO tickets VALUES('대기/T2.md','T2','대기','대기','any','','P2','티켓2','','','', '', 2)")
            con.commit()
            con.close()
            os.makedirs(os.path.join(td, "queue", "보류", "선행대기"))
            os.makedirs(os.path.join(td, "queue", "대기"))
            with open(os.path.join(td, "queue", "보류", "선행대기", "T1.md"), "w", encoding="utf-8") as f:
                f.write("---\nid: T1\nblocked_reason: \"선행 미완료: 261227-361\"\n---\n")
            with open(os.path.join(td, "queue", "대기", "T2.md"), "w", encoding="utf-8") as f:
                f.write("---\nid: T2\nblocked_reason: \"\"\n---\n")
            cp = os.path.join(td, "counters.json")
            with open(cp, "w", encoding="utf-8") as f:
                json.dump({"version": 1, "tickets": {"T1": {"timeout_no_heartbeat": 4, "verify_fail": 0},
                                                       "T2": {"timeout_no_heartbeat": 1, "verify_fail": 0}},
                           "updated_at": "2026-12-28T12:00:00+09:00"}, f)
            lv = scan_live(queue_db=dbp, queue_root=os.path.join(td, "queue"), counters_path=cp)
            ck("live_fixture", lv["blocked"]["total"] == 1 and lv["blocked"]["by_cause"].get("dependency_wait") == 1 and
               lv["stop_line"]["tripped_count"] == 1 and lv["queue_db"]["unchanged"] is True,
               (lv["blocked"]["total"], lv["stop_line"]["tripped_count"]))
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    failed = [r for r in results if not r[1]]
    print("SELFTEST_SUMMARY: pass=%d fail=%d" % (len(results) - len(failed), len(failed)))
    return 0 if not failed else 1


# ---------------------------------------------------------------- CLI
USAGE = """block_translator_and_stop_line.py — 막힘 자동 통역기 + 수리 중단선 (0원 · 읽기 전용)

사용:
  python3 block_translator_and_stop_line.py translate "<blocked_reason>"     # JSON 1줄
  python3 block_translator_and_stop_line.py translate --stdin               # 한 줄마다 JSON 1줄
  python3 block_translator_and_stop_line.py stop-line --count 3
  python3 block_translator_and_stop_line.py stop-line --attempts-json '[{"ok": false}, ...]'
  python3 block_translator_and_stop_line.py stop-line --stdin                # JSON 한 건씩
  python3 block_translator_and_stop_line.py live [--out live.json] [--top 10]
  python3 block_translator_and_stop_line.py status
  python3 block_translator_and_stop_line.py --selftest
  python3 block_translator_and_stop_line.py --meta

롤백: BLOCK_STOP_LINE_V1=0
출력: translate -> {cause, solver_part, required_condition, release_when, owner_type, ...}
      stop-line -> {decision: CONTINUE | STOP_AND_ESCALATE, consecutive_failures, evidence, evidence_summary, recovery, ...}
"""


def _emit(obj, out_path=None):
    s = json.dumps(obj, ensure_ascii=False)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(obj, ensure_ascii=False, indent=1))
    print(s)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        sys.stdout.write(USAGE)
        return 0
    cmd = args[0]
    rest = args[1:]

    if cmd == "--selftest":
        return selftest()
    if cmd == "--meta":
        print(json.dumps(meta(), ensure_ascii=False))
        return 0
    if cmd == "status":
        print(json.dumps(status(), ensure_ascii=False))
        return 0
    if cmd == "translate":
        if "--stdin" in rest:
            for line in sys.stdin.read().splitlines():
                if not line.strip():
                    continue
                _emit(translate(line))
            return 0
        text = " ".join(a for a in rest if a != "--json")
        _emit(translate(text))
        return 0
    if cmd == "stop-line":
        max_retries = DEFAULT_MAX_RETRIES
        ticket_id = None
        cause = None
        payload = None
        if "--max-retries" in rest:
            i = rest.index("--max-retries")
            max_retries = int(rest[i + 1])
        if "--ticket-id" in rest:
            i = rest.index("--ticket-id")
            ticket_id = rest[i + 1]
        if "--cause" in rest:
            i = rest.index("--cause")
            cause = rest[i + 1]
        if "--count" in rest:
            i = rest.index("--count")
            payload = int(rest[i + 1])
        elif "--attempts-json" in rest:
            i = rest.index("--attempts-json")
            payload = json.loads(rest[i + 1])
        elif "--stdin" in rest:
            payload = json.loads(sys.stdin.read())
        else:
            payload = 0
        res = check_stop_line(payload, max_retries=max_retries, ticket_id=ticket_id, cause=cause)
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if cmd == "live":
        out_path = None
        top = 10
        if "--out" in rest:
            i = rest.index("--out")
            out_path = rest[i + 1]
        if "--top" in rest:
            i = rest.index("--top")
            top = int(rest[i + 1])
        res = scan_live(top=top)
        _emit(res, out_path=out_path)
        return 0
    # 서브커맨드 없이 사유 텍스트만 온 경우도 translate
    _emit(translate(" ".join(args)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
