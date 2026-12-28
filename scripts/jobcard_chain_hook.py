#!/usr/bin/env python3
"""jobcard_chain_hook.py — 「작업카드 1장」 3단계 연쇄 마감 어댑터 (0원 · 순수 stdlib).

무엇을 하나:
- 「시작 자동 준비 · 실행 단일 금고 · 끝 rc=0 연쇄 마감」 3단계 중 **「끝」 한 칸**만 떼어 낸 순수 함수 어댑터.
- (req_id, input_sha) 이름표가 붙은 **작업카드 1장(card)** 과 **검증 결과 1장(verify_result)** 만 본다.
- 아래 세 조건을 **모두** 만족할 때만 4단 묶음(actions)을 만든다:
    1) verify_rc 가 엄격한 정수 0 (bool·str·float·None 거부)
    2) card.input_sha == verify_result.input_sha (둘 다 비어 있지 않음)
    3) artifact_sha 가 1개 이상 (비어 있지 않은 문자열, str 또는 list[str])
  → ① state_update(상태 갱신) ② lesson_line(검증 교훈 1줄)
    ③ promote_tickets(후행 티켓 승격) ④ notify(사내연락망 알림 페이로드)
- 하나라도 빠지거나 어긋나면 ok=False · actions=[] · blocked_reasons=[...] (후행 자동 정지).
- 부작용 0: 평상시 파일·DB·네트워크를 하나도 건드리지 않는다.
  (CLI `--out` 을 명시한 경우에만 그 한 파일을 원자적으로 쓴다.)
- 롤백: 환경변수 JOBCARD_CHAIN_V1=0 → 아무것도 읽지 않고 blocked(rollback_flag_off) · rc 0.

기존 파일(work_core.py · done_exit_hard_gate.py · queue_board.py 등) 무수정 · delete=0.
새 데몬/타이머/DB 없음 · LLM 호출 0회.
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

VERSION = "1.0.0"
ENV_FLAG = "JOBCARD_CHAIN_V1"
_FLAG_OFF_VALUES = {"0", "false", "off", "no"}

ACTION_ORDER = ["state_update", "lesson_line", "promote_tickets", "notify"]

_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_SECRET_RE = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|oauth[_-]?token|token|secret|password|passwd|bearer)\b"
    r"\s*[:=]\s*\S+"
)
_WS_RE = re.compile(r"\s+")


# ---------------------------------------------------------------------------
# 작은 순수 도우미
# ---------------------------------------------------------------------------

def _enabled() -> bool:
    raw = os.environ.get(ENV_FLAG, "1")
    return str(raw).strip().lower() not in _FLAG_OFF_VALUES


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _norm_sha(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip().lower()


def _artifact_list(value: Any) -> List[str]:
    """artifact_sha 를 '비어 있지 않은 문자열 목록'으로 정규화. 없으면 []."""
    if isinstance(value, str):
        s = value.strip()
        return [s] if s else []
    if isinstance(value, (list, tuple)):
        out: List[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
        return out
    return []


def _ticket_list(value: Any, req_id: str) -> List[str]:
    """후행 티켓 목록 정규화 — 자기 자신·빈칸·중복 제거."""
    if isinstance(value, str):
        raw_items: List[Any] = [value]
    elif isinstance(value, (list, tuple)):
        raw_items = list(value)
    else:
        raw_items = []
    out: List[str] = []
    seen = set()
    for raw in raw_items:
        if not isinstance(raw, str):
            continue
        t = raw.strip()
        if not t or t == req_id or t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out


def _clean_line(value: Any, limit: int = 240) -> str:
    """1줄 정화 — 줄바꿈·과한 공백 접기, IP·비밀값 가리기, 길이 제한."""
    s = _WS_RE.sub(" ", str(value or "")).strip()
    s = _IP_RE.sub("[ip]", s)
    s = _SECRET_RE.sub("[secret]", s)
    s = _WS_RE.sub(" ", s).strip()
    if len(s) > limit:
        s = s[: max(1, limit - 1)].rstrip() + "…"
    return s


def _dedup(items: List[str]) -> List[str]:
    out: List[str] = []
    for it in items:
        if it not in out:
            out.append(it)
    return out


def _int_rc_zero(value: Any) -> bool:
    """엄격한 정수 0 만 통과 (bool 은 int 하위형이라 type() 로 거른다)."""
    return type(value) is int and value == 0


# ---------------------------------------------------------------------------
# 작업카드 1장 만들기 (시작 자동 준비 단계가 넘겨주는 모양)
# ---------------------------------------------------------------------------

def make_card(
    req_id: str,
    input_sha: str,
    *,
    downstream_tickets: Optional[List[str]] = None,
    title: str = "",
    target: str = "",
    lesson_line: str = "",
    notify_channel: str = "",
    **extra: Any,
) -> Dict[str, Any]:
    """(req_id, input_sha) 이름표가 붙은 작업카드 1장을 순수하게 만든다."""
    card: Dict[str, Any] = {
        "req_id": _text(req_id),
        "input_sha": _norm_sha(input_sha),
    }
    if downstream_tickets is not None:
        card["downstream_tickets"] = list(downstream_tickets)
    if title:
        card["title"] = _text(title)
    if target:
        card["target"] = _text(target)
    if lesson_line:
        card["lesson_line"] = _text(lesson_line)
    if notify_channel:
        card["notify_channel"] = _text(notify_channel)
    for key, val in extra.items():
        if val is not None:
            card[key] = val
    return card


# ---------------------------------------------------------------------------
# 핵심 — build_chain_plan(card, verify_result)
# ---------------------------------------------------------------------------

def build_chain_plan(card: Any, verify_result: Any, *, now: str = "") -> Dict[str, Any]:
    """작업카드 1장 + 검증 결과 1장 → {ok, actions, blocked_reasons}.

    통과 조건(모두 만족해야 actions 생성):
      - verify_rc == 0 (엄격한 int 0)
      - card.input_sha == verify_result.input_sha (둘 다 비어 있지 않음)
      - len(artifact_sha) > 0 (비어 있지 않은 문자열 1개 이상)
    하나라도 어긋나면 ok=False · actions=[] · blocked_reasons 항목 나열(후행 정지).
    """
    if not _enabled():
        return {
            "ok": False,
            "actions": [],
            "blocked_reasons": ["rollback_flag_off"],
            "chain_stopped": True,
            "enabled": False,
            "version": VERSION,
            "req_id": "",
            "input_sha": "",
        }

    reasons: List[str] = []

    if not isinstance(card, dict):
        reasons.append("invalid_card")
        card = {}
    if not isinstance(verify_result, dict):
        reasons.append("invalid_verify_result")
        verify_result = {}

    # --- 0) 이름표: req_id ------------------------------------------------
    req_id = _text(card.get("req_id")) or _text(card.get("ticket_id"))
    if not req_id:
        reasons.append("missing_req_id")

    verify_req = _text(verify_result.get("req_id")) or _text(verify_result.get("ticket_id"))
    if req_id and verify_req and verify_req != req_id:
        reasons.append("req_id_mismatch")

    # --- 1) input_sha 일치 -------------------------------------------------
    card_sha = _norm_sha(card.get("input_sha"))
    verify_sha = _norm_sha(verify_result.get("input_sha"))
    if not card_sha or not verify_sha:
        reasons.append("missing_input_sha")
    elif card_sha != verify_sha:
        reasons.append("input_sha_mismatch")

    # --- 2) verify_rc == 0 (엄격) -----------------------------------------
    if "verify_rc" in verify_result:
        rc_value = verify_result.get("verify_rc")
    elif "rc" in verify_result:
        rc_value = verify_result.get("rc")
    else:
        rc_value = None
    if not _int_rc_zero(rc_value):
        reasons.append("verify_rc_not_zero")

    # --- 3) artifact_sha 존재 (verify 우선, 없으면 card) ------------------
    art_source = verify_result.get("artifact_sha")
    if art_source is None:
        art_source = card.get("artifact_sha")
    artifacts = _artifact_list(art_source)
    if not artifacts:
        reasons.append("empty_artifact_sha")

    # --- 후행 티켓 목록 (정지 조건 아님 · 있으면 ③에 담는다) --------------
    ds_source: Any = None
    for src in (card, verify_result):
        for key in ("downstream_tickets", "next_tickets"):
            if src.get(key) is not None:
                ds_source = src.get(key)
                break
        if ds_source is not None:
            break
    targets = _ticket_list(ds_source, req_id)

    plan_sha = card_sha or verify_sha

    # --- 정지: 차단 사유가 하나라도 있으면 actions 없음 -------------------
    if reasons:
        out: Dict[str, Any] = {
            "ok": False,
            "actions": [],
            "blocked_reasons": _dedup(reasons),
            "chain_stopped": True,
            "withheld": list(ACTION_ORDER),
            "enabled": True,
            "version": VERSION,
            "req_id": req_id,
            "input_sha": plan_sha,
            "verify_rc": rc_value if type(rc_value) is int else None,
        }
        if now:
            out["at"] = _text(now)
        return out

    # --- 통과: 4단 묶음 생성 ----------------------------------------------
    state_from = _text(card.get("state_on_start")) or "RUNNING"
    state_to = _text(card.get("state_on_pass")) or "CANDIDATE_DONE"

    # ① 상태 갱신
    action_state: Dict[str, Any] = {
        "step": 1,
        "type": "state_update",
        "req_id": req_id,
        "input_sha": plan_sha,
        "from_state": state_from,
        "to_state": state_to,
        "verify_rc": 0,
        "artifact_count": len(artifacts),
        "artifact_sha": list(artifacts),
        "source": "jobcard_chain_hook",
        "version": VERSION,
    }
    if now:
        action_state["at"] = _text(now)

    # ② 검증 교훈 1줄 (직접 준 lesson_line 우선, 없으면 자동 생성)
    lesson_src = _text(verify_result.get("lesson_line")) or _text(card.get("lesson_line"))
    if lesson_src:
        lesson_text = _clean_line(lesson_src, 240)
    else:
        target = _clean_line(_text(card.get("target")) or _text(card.get("title")), 80)
        lesson_text = (
            f"[검증완료] {_clean_line(req_id, 60)} | rc=0 | "
            f"산출물 {len(artifacts)}개 해시 확인 | input_sha {plan_sha[:12]}"
        )
        if target:
            lesson_text += f" | target={target}"
        lesson_text = _clean_line(lesson_text, 240)
    if not lesson_text:
        lesson_text = f"[검증완료] {_clean_line(req_id, 60)} | rc=0"

    action_lesson: Dict[str, Any] = {
        "step": 2,
        "type": "lesson_line",
        "req_id": req_id,
        "input_sha": plan_sha,
        "kind": _text(card.get("lesson_kind")) or "lesson",
        "line": lesson_text,
    }

    # ③ 후행 티켓 승격
    promote_from = _text(card.get("promote_from_state")) or "WAITING_PREDECESSOR"
    promote_to = _text(card.get("promote_to_state")) or "READY"
    action_promote: Dict[str, Any] = {
        "step": 3,
        "type": "promote_tickets",
        "req_id": req_id,
        "input_sha": plan_sha,
        "from_state": promote_from,
        "to_state": promote_to,
        "target_tickets": list(targets),
        "count": len(targets),
        "unblocked_by": req_id,
    }

    # ④ 알림 페이로드 (사내연락망 = 결과 알림 전용)
    channel = _text(card.get("notify_channel")) or "사내연락망"
    notify_text = (
        f"[연쇄마감] {req_id} 검증 통과(rc=0) · 산출물 {len(artifacts)}개 · "
        f"후행 {len(targets)}건 승격"
    )
    if now:
        notify_text += f" · {_text(now)}"
    payload: Dict[str, Any] = {
        "kind": "jobcard_chain_done",
        "req_id": req_id,
        "input_sha12": plan_sha[:12],
        "state": state_to,
        "artifact_count": len(artifacts),
        "promoted_tickets": list(targets),
        "lesson": lesson_text,
        "text": _clean_line(notify_text, 240),
    }
    if now:
        payload["at"] = _text(now)
    action_notify: Dict[str, Any] = {
        "step": 4,
        "type": "notify",
        "channel": channel,
        "req_id": req_id,
        "input_sha": plan_sha,
        "payload": payload,
    }

    result: Dict[str, Any] = {
        "ok": True,
        "actions": [action_state, action_lesson, action_promote, action_notify],
        "blocked_reasons": [],
        "chain_stopped": False,
        "enabled": True,
        "version": VERSION,
        "req_id": req_id,
        "input_sha": plan_sha,
        "verify_rc": 0,
        "artifact_count": len(artifacts),
    }
    if now:
        result["at"] = _text(now)
    return result


# ---------------------------------------------------------------------------
# CLI 보조
# ---------------------------------------------------------------------------

def _load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tf:
            json.dump(payload, tf, ensure_ascii=False, indent=2)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------------------
# --selftest : 긍정 · 반례 · 롤백
# ---------------------------------------------------------------------------

def _selftest() -> int:
    passed = 0

    def check(cond: Any, name: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"SELFTEST_FAIL: {name}")
        passed += 1

    sha_a = "a" * 64
    sha_b = "b" * 64
    art1 = "1" * 64
    art2 = "2" * 64

    def good_card(**over: Any) -> Dict[str, Any]:
        c: Dict[str, Any] = {
            "req_id": "261228-NEXT3-1",
            "input_sha": sha_a,
            "downstream_tickets": ["261228-NEXT3-2", "261228-NEXT3-3"],
            "target": "jobcard_chain_hook.py",
        }
        c.update(over)
        return c

    def good_verify(**over: Any) -> Dict[str, Any]:
        v: Dict[str, Any] = {
            "req_id": "261228-NEXT3-1",
            "input_sha": sha_a,
            "verify_rc": 0,
            "artifact_sha": [art1, art2],
        }
        v.update(over)
        return v

    # 1) 정상 — 4단 묶음 생성
    p1 = build_chain_plan(good_card(), good_verify())
    check(p1["ok"] is True and p1["chain_stopped"] is False, "normal_ok")
    check(p1["blocked_reasons"] == [], "normal_no_blocked_reasons")
    check(len(p1["actions"]) == 4, "normal_four_actions")
    check([a["type"] for a in p1["actions"]] == ACTION_ORDER, "normal_action_order")
    check([a["step"] for a in p1["actions"]] == [1, 2, 3, 4], "normal_action_steps")

    a1, a2, a3, a4 = p1["actions"]
    check(a1["to_state"] == "CANDIDATE_DONE" and a1["verify_rc"] == 0, "state_update_fields")
    check(a1["artifact_count"] == 2 and a1["artifact_sha"] == [art1, art2], "state_update_artifacts")
    check(isinstance(a2["line"], str) and "\n" not in a2["line"] and len(a2["line"]) > 0, "lesson_one_line")
    check("261228-NEXT3-1" in a2["line"] and "rc=0" in a2["line"], "lesson_mentions_req_and_rc")
    check("jobcard_chain_hook.py" in a2["line"], "lesson_has_target")
    check(a3["target_tickets"] == ["261228-NEXT3-2", "261228-NEXT3-3"] and a3["count"] == 2, "promote_targets")
    check(a3["unblocked_by"] == "261228-NEXT3-1", "promote_unblocked_by")
    check(a4["channel"] == "사내연락망", "notify_default_channel")
    check(a4["payload"]["kind"] == "jobcard_chain_done", "notify_payload_kind")
    check(a4["payload"]["promoted_tickets"] == ["261228-NEXT3-2", "261228-NEXT3-3"], "notify_payload_promoted")
    check(a4["payload"]["lesson"] == a2["line"], "notify_lesson_matches")
    check("261228-NEXT3-1" in a4["payload"]["text"] and "통과" in a4["payload"]["text"], "notify_text_ko")

    # 2) 정상 변형 — rc 키 이름(폴백), artifact_sha 단일 문자열
    p2 = build_chain_plan(good_card(), {"input_sha": sha_a, "rc": 0, "artifact_sha": art1})
    check(p2["ok"] is True and len(p2["actions"]) == 4, "rc_key_fallback_ok")
    check(p2["actions"][0]["artifact_count"] == 1, "single_string_artifact_ok")

    # 3) 정상 변형 — lesson_line 직접 지정 + 정화(IP/비밀값)
    p3 = build_chain_plan(
        good_card(),
        good_verify(lesson_line="api_key=TOPSECRET host=10.20.30.40\n다음줄"),
    )
    check(p3["ok"] is True, "custom_lesson_ok")
    check("TOPSECRET" not in p3["actions"][1]["line"], "lesson_secret_scrubbed")
    check("10.20.30.40" not in p3["actions"][1]["line"], "lesson_ip_scrubbed")
    check("\n" not in p3["actions"][1]["line"], "lesson_newline_collapsed")

    # 4) 긴 lesson_line 240자 상한
    p4 = build_chain_plan(good_card(), good_verify(lesson_line="가" * 400))
    check(len(p4["actions"][1]["line"]) <= 240, "lesson_length_capped")

    # 5) 후행 티켓 자기참조·중복·공백 제거 / 없어도 4단 유지
    p5 = build_chain_plan(
        good_card(downstream_tickets=["261228-NEXT3-1", "T2", "T2", "  ", "T3"]),
        good_verify(),
    )
    check(p5["actions"][2]["target_tickets"] == ["T2", "T3"], "downstream_self_dup_filtered")
    p6 = build_chain_plan(good_card(downstream_tickets=[]), good_verify())
    check(p6["ok"] is True and p6["actions"][2]["count"] == 0, "no_downstream_still_ok")
    p6b = build_chain_plan(good_card(downstream_tickets="T9"), good_verify())
    check(p6b["actions"][2]["target_tickets"] == ["T9"], "downstream_single_string")

    # 6) 반례 — rc != 0 → 후행 정지
    for bad_rc in (1, 2, -1, 127):
        r = build_chain_plan(good_card(), good_verify(verify_rc=bad_rc))
        check(r["ok"] is False and r["actions"] == [], f"rc_{bad_rc}_stopped")
        check("verify_rc_not_zero" in r["blocked_reasons"], f"rc_{bad_rc}_reason")
        check(r["chain_stopped"] is True, f"rc_{bad_rc}_chain_stopped")
        check(len(r.get("withheld", [])) == 4, f"rc_{bad_rc}_withheld")

    # 7) 반례 — bool / str / float / None / 누락 rc (엄격 정수 0 만)
    for bad_rc in (False, True, "0", "1", 0.0, None, [], {}):
        r = build_chain_plan(good_card(), good_verify(verify_rc=bad_rc))
        check(r["ok"] is False and r["actions"] == [], f"strict_rc_reject_{bad_rc!r}")
    r_missing = build_chain_plan(good_card(), {"input_sha": sha_a, "artifact_sha": [art1]})
    check(r_missing["ok"] is False and "verify_rc_not_zero" in r_missing["blocked_reasons"], "missing_rc_stopped")

    # 8) 반례 — input_sha 불일치 → 차단
    r_sha = build_chain_plan(good_card(), good_verify(input_sha=sha_b))
    check(r_sha["ok"] is False and r_sha["actions"] == [], "sha_mismatch_stopped")
    check("input_sha_mismatch" in r_sha["blocked_reasons"], "sha_mismatch_reason")

    # 9) 반례 — input_sha 누락(양쪽 또는 한쪽)
    r_m1 = build_chain_plan(good_card(input_sha=""), good_verify())
    check(r_m1["ok"] is False and "missing_input_sha" in r_m1["blocked_reasons"], "card_sha_missing")
    r_m2 = build_chain_plan(good_card(), good_verify(input_sha=""))
    check(r_m2["ok"] is False and "missing_input_sha" in r_m2["blocked_reasons"], "verify_sha_missing")
    r_m3 = build_chain_plan(good_card(input_sha="   "), good_verify(input_sha="  "))
    check(r_m3["ok"] is False and "missing_input_sha" in r_m3["blocked_reasons"], "whitespace_sha_missing")

    # 10) 반례 — 빈 artifact_sha → 차단
    for bad_art in ("", "   ", [], [""], [123], None, 0):
        v = good_verify(artifact_sha=bad_art)
        r = build_chain_plan(good_card(), v)
        check(r["ok"] is False and r["actions"] == [], f"empty_artifact_stop_{bad_art!r}")
        check("empty_artifact_sha" in r["blocked_reasons"], f"empty_artifact_reason_{bad_art!r}")

    # 11) card 쪽 artifact_sha 폴백 (verify 에 없을 때)
    v_no_art = good_verify()
    v_no_art.pop("artifact_sha")
    r_fb = build_chain_plan(good_card(artifact_sha=art1), v_no_art)
    check(r_fb["ok"] is True and r_fb["actions"][0]["artifact_count"] == 1, "card_artifact_fallback")
    r_no_both = build_chain_plan(good_card(), v_no_art)
    check(r_no_both["ok"] is False and "empty_artifact_sha" in r_no_both["blocked_reasons"], "no_artifact_anywhere")

    # 12) 반례 — req_id 누락 / 불일치
    r_noreq = build_chain_plan(good_card(req_id=""), good_verify())
    check(r_noreq["ok"] is False and "missing_req_id" in r_noreq["blocked_reasons"], "missing_req_id")
    r_reqmis = build_chain_plan(good_card(), good_verify(req_id="261228-OTHER"))
    check(r_reqmis["ok"] is False and "req_id_mismatch" in r_reqmis["blocked_reasons"], "req_id_mismatch")

    # 13) 반례 — 여러 사유 동시 누적 (rc=1 + sha 불일치 + 빈 artifact)
    r_multi = build_chain_plan(
        good_card(input_sha=sha_a),
        {"input_sha": sha_b, "verify_rc": 1, "artifact_sha": []},
    )
    check(
        set(r_multi["blocked_reasons"]) == {"verify_rc_not_zero", "input_sha_mismatch", "empty_artifact_sha"},
        "multi_reasons_accumulated",
    )
    check(r_multi["actions"] == [] and r_multi["chain_stopped"] is True, "multi_actions_empty")

    # 14) 이상 입력 타입 — 예외 없이 차단
    for bad_card, bad_verify in ((None, good_verify()), ([], good_verify()), ("x", good_verify()),
                                 (good_card(), None), (good_card(), []), (good_card(), "x")):
        r = build_chain_plan(bad_card, bad_verify)
        check(r["ok"] is False and r["actions"] == [], "bad_type_blocked")
    r_both_none = build_chain_plan(None, None)
    check("invalid_card" in r_both_none["blocked_reasons"] and "invalid_verify_result" in r_both_none["blocked_reasons"], "both_invalid_reasons")

    # 15) 순수성 — 입력 불변 + 같은 입력 같은 출력
    c_in = good_card()
    v_in = good_verify()
    c_snap, v_snap = copy.deepcopy(c_in), copy.deepcopy(v_in)
    pa = build_chain_plan(c_in, v_in)
    pb = build_chain_plan(c_in, v_in)
    check(c_in == c_snap and v_in == v_snap, "inputs_not_mutated")
    check(pa == pb, "deterministic_output")
    check(pa is not pb, "fresh_output_object")

    # 16) now 옵션은 주면 담기고, 안 주면 안 담긴다
    check("at" not in pa, "no_wallclock_by_default")
    pn = build_chain_plan(good_card(), good_verify(), now="2026-12-28T11:40:00+09:00")
    check(pn["actions"][0]["at"] == "2026-12-28T11:40:00+09:00" and pn["actions"][3]["payload"]["at"] == "2026-12-28T11:40:00+09:00", "now_threaded")

    # 17) card 오버라이드 (상태 이름 · 알림 채널 · 교훈 종류)
    p_ov = build_chain_plan(
        good_card(state_on_pass="DONE", state_on_start="QUEUED", notify_channel="팀버스", lesson_kind="lesson"),
        good_verify(),
    )
    check(p_ov["actions"][0]["to_state"] == "DONE" and p_ov["actions"][0]["from_state"] == "QUEUED", "state_override")
    check(p_ov["actions"][3]["channel"] == "팀버스", "channel_override")
    check(p_ov["actions"][1]["kind"] == "lesson", "lesson_kind_field")

    # 18) make_card — 1장 카드 생성기
    mc = make_card("261228-X", sha_a.upper(), downstream_tickets=["T2"], title="t", target="f.py")
    check(mc["req_id"] == "261228-X" and mc["input_sha"] == sha_a, "make_card_normalizes_sha")
    check(build_chain_plan(mc, good_verify(req_id="261228-X"))["ok"] is True, "make_card_plan_ok")

    # 19) 롤백 — JOBCARD_CHAIN_V1=0 / false / off / no → 아무것도 생성 안 함
    prev = os.environ.get(ENV_FLAG)
    try:
        for off_val in ("0", "0", "false", "off", "no"):
            os.environ[ENV_FLAG] = off_val
            r0 = build_chain_plan(good_card(), good_verify())
            check(r0["ok"] is False and r0["actions"] == [], f"rollback_{off_val}_no_actions")
            check(r0["blocked_reasons"] == ["rollback_flag_off"], f"rollback_{off_val}_reason")
            check(r0["enabled"] is False and r0["chain_stopped"] is True, f"rollback_{off_val}_flags")
        os.environ[ENV_FLAG] = "1"
        check(build_chain_plan(good_card(), good_verify())["ok"] is True, "flag_on_restores")
    finally:
        if prev is None:
            os.environ.pop(ENV_FLAG, None)
        else:
            os.environ[ENV_FLAG] = prev

    # 20) CLI — --card/--verify (통과 0 · 차단 1) · --input · --out · 롤백 0
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        card_p = tdp / "card.json"
        verify_p = tdp / "verify.json"
        combo_p = tdp / "combo.json"
        out_p = tdp / "out.json"
        card_p.write_text(json.dumps(good_card(), ensure_ascii=False), encoding="utf-8")
        verify_p.write_text(json.dumps(good_verify(), ensure_ascii=False), encoding="utf-8")
        combo_p.write_text(json.dumps({"card": good_card(), "verify_result": good_verify()}, ensure_ascii=False), encoding="utf-8")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_ok = main(["--card", str(card_p), "--verify", str(verify_p), "--out", str(out_p)])
        check(rc_ok == 0 and json.loads(buf.getvalue())["ok"] is True, "cli_pass_rc0")
        check(out_p.exists() and json.loads(out_p.read_text(encoding="utf-8"))["ok"] is True, "cli_out_written")

        bad_v = tdp / "verify_bad.json"
        bad_v.write_text(json.dumps(good_verify(verify_rc=1), ensure_ascii=False), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_block = main(["--card", str(card_p), "--verify", str(bad_v)])
        check(rc_block == 1 and json.loads(buf.getvalue())["ok"] is False, "cli_blocked_rc1")

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_combo = main(["--input", str(combo_p)])
        check(rc_combo == 0 and json.loads(buf.getvalue())["ok"] is True, "cli_input_combo_rc0")

        # 롤백 — 파일을 읽기 전에 no-op (없는 경로여도 rc 0)
        saved = os.environ.get(ENV_FLAG)
        try:
            os.environ[ENV_FLAG] = "0"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_off = main(["--card", "/nonexistent/card.json", "--verify", "/nonexistent/v.json"])
            off_json = json.loads(buf.getvalue())
            check(rc_off == 0 and off_json["enabled"] is False and off_json["actions"] == [], "cli_rollback_rc0_no_read")
            check(off_json["blocked_reasons"] == ["rollback_flag_off"], "cli_rollback_reason")
        finally:
            if saved is None:
                os.environ.pop(ENV_FLAG, None)
            else:
                os.environ[ENV_FLAG] = saved

        # 인자 없음 → argparse 사용법 오류(SystemExit 2)
        err = io.StringIO()
        got_exit = None
        try:
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                main([])
        except SystemExit as e:
            got_exit = e.code
        check(got_exit == 2, "cli_no_args_usage_error")

    print(f"JOBCARD_CHAIN_SELFTEST PASS count={passed}")
    return 0


# ---------------------------------------------------------------------------
# CLI 진입점
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="jobcard_chain_hook.py",
        description="「작업카드 1장」 3단계 연쇄 마감 어댑터 — (req_id, input_sha) · rc=0 일 때만 4단 생성",
    )
    ap.add_argument("--selftest", action="store_true", help="긍정·반례·롤백 자체 시험")
    ap.add_argument("--card", help="작업카드 JSON 파일 경로")
    ap.add_argument("--verify", help="검증 결과 JSON 파일 경로")
    ap.add_argument("--input", help='한 파일에 {"card": {...}, "verify_result": {...}}')
    ap.add_argument("--out", help="결과 JSON 출력 파일(선택 · 안 주면 파일 쓰기 0)")
    ap.add_argument("--now", default="", help="시각 문자열(선택 · 안 주면 순수 결정적 출력)")
    args = ap.parse_args(argv)

    if args.selftest:
        return _selftest()

    if not _enabled():
        # 롤백: 파일을 읽지도 쓰지도 않고 no-op
        print(json.dumps(build_chain_plan(None, None), ensure_ascii=False, indent=2))
        return 0

    card: Any = None
    verify: Any = None
    if args.input:
        try:
            data = _load_json(args.input)
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": f"bad_input_json: {exc}"}, ensure_ascii=False))
            return 2
        if not isinstance(data, dict):
            print(json.dumps({"ok": False, "error": "input_json_not_object"}, ensure_ascii=False))
            return 2
        card = data.get("card")
        verify = data.get("verify_result", data.get("verify"))
    elif args.card and args.verify:
        try:
            card = _load_json(args.card)
            verify = _load_json(args.verify)
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": f"bad_json: {exc}"}, ensure_ascii=False))
            return 2
    else:
        ap.error("--selftest 또는 --card+--verify 또는 --input 이 필요합니다")

    plan = build_chain_plan(card, verify, now=args.now)
    if args.out:
        _atomic_write_json(Path(args.out), plan)
    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0 if plan.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
