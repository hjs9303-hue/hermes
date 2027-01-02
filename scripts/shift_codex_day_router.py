#!/usr/bin/env python3
"""shift_codex_day_router.py — 「실시간 상태 기반 4관문 라우터」 결정 헬퍼 (읽기 전용, v2)

    한 줄 요약: 밤/낮 시계를 폐지하고, 무거운 완성품은 지금 서버·큐 상태가 안전할 때만
    codex_auto로 1건씩 직접 투입한다. 경량·검증·반영·조회는 언제든 0원 레인.

    [규칙 — 상태 기반 4관문, 시간 무관]
      · 경량·검증·반영·조회 → 언제든 ROUTE zero_token (lane: keyring/muse/light)
      · 무거운 완성품(P0·아키텍처·회귀·코드팩) → 아래 4관문 전부 PASS 시 DIRECT_DISPATCH (동시 1건 카나리)
        1) 서버 안 바쁨   : load1 < STATE_ROUTER_LOAD1_MAX(기본 10.0) — load_gate 경유 실측, 읽기 전용
        2) codex_auto 빈손 : 진행중 codex_auto* 티켓 0건 (진행중/*.md + 진행중/<일꾼>/*.md 모두 포함)
        3) 파일 충돌 0     : 후보 files/target_file/target_files ↔ 진행중 티켓 겹침 없음·목록 불명은 보수적 HOLD
        4) STOP 0         : 삭제·재시작·잠금해제·비밀키·결제·금지경로(/mnt/nas_10tb/인우) 히트 없음
      · 피클 → decision_owner·wait_human·requires_human_approval 또는 STOP 히트만 HOLD pickle_approval.
      · 보류 이유 우선순위(여러 관문이 막혔을 때): STOP → 파일 충돌/미확인 → 준비 미달(ready) → codex_auto 바쁨 → 부하 높음.
      · 4관문을 모두 통과하면 autowake_direct_router.decide_direct_codex_dispatch()를 한 번 더 통과해야
        DIRECT_DISPATCH(동시 1건 카나리 · SHA-256 일치 · 비차단 flock 0.01초 · ready/blocked · AUTOWAKE_DIRECT_V1).

    [롤백 — 1초 즉시 복귀]
      · STATE_BASED_ROUTER_V1=0 → 이 헬퍼의 모든 판정 HOLD(manual_relay, rollback_env_disabled).
      · SHIFT_CODEX_DAY_V1=0(구 v1 플래그) → 같은 HOLD(하위 호환).
      · AUTOWAKE_DIRECT_V1=0 → codex_auto 직통 HOLD(rollback_env_disabled).
      · 완전 원복: 같은 폴더의 백업 shift_codex_day_router.py.bak_idea3v2_* 를 되돌린다.

    [기본 안전]
      · 읽기 전용 결정 헬퍼: 티켓 배정·claim·파일 이동·외부 호출·파일 쓰기 0건.
      · 새 데몬/타이머/DB 0. 어떤 라이브 러너에도 자동 연결되어 있지 않다(수동 --scan/--precheck 전용).
      · 실제 무인 해제는 지우님 결재 뒤에만: 4관문 PASS + STATE_BASED_ROUTER_V1=1 + AUTOWAKE_DIRECT_V1=1 + 카나리 1건.

    CLI:
      python3 shift_codex_day_router.py --selftest
      python3 shift_codex_day_router.py --print-rule
      python3 shift_codex_day_router.py --scan [--limit 120] [--queue-root PATH] [--load1 3.2]
      python3 shift_codex_day_router.py --precheck <티켓.md> [--load1 3.2]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ENV_FLAG = "STATE_BASED_ROUTER_V1"
LEGACY_ENV_FLAG = "SHIFT_CODEX_DAY_V1"
LOAD1_ENV = "STATE_ROUTER_LOAD1_MAX"
DEFAULT_LOAD1_MAX = 10.0
KST = dt.timezone(dt.timedelta(hours=9))
DEFAULT_QUEUE_ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
try:
    import autowake_direct_router as _aw
except Exception as _exc:  # pragma: no cover - fail-closed below
    _aw = None
    _AW_IMPORT_ERR = f"{type(_exc).__name__}:{_exc}"

_PLACEHOLDERS = {"", "-", "none", "null", "[]", "n/a", "미정", "any", "없음"}
_META_RE = re.compile(r"^([A-Za-z0-9_가-힣]+):\s*(.*)$")


# ---------------------------------------------------------------- rule / env
def _flag_enabled(src: Dict[str, str], name: str) -> bool:
    raw = str(src.get(name, "1")).strip().lower()
    return raw not in {"0", "false", "no", "off", "disable", "disabled"}


def is_rule_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    """STATE_BASED_ROUTER_V1=0(또는 구 SHIFT_CODEX_DAY_V1=0)이면 모든 라우팅 HOLD."""
    src = os.environ if env is None else env
    return _flag_enabled(src, ENV_FLAG) and _flag_enabled(src, LEGACY_ENV_FLAG)


def _aw_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    if _aw is None:
        return False
    return bool(_aw.is_enabled(env))


def load1_max(env: Optional[Dict[str, str]] = None) -> float:
    """관문1 부하 상한(기본 10.0). STATE_ROUTER_LOAD1_MAX로 조정."""
    src = os.environ if env is None else env
    try:
        v = float(str(src.get(LOAD1_ENV, DEFAULT_LOAD1_MAX)).strip())
        if v != v or v <= 0:
            return DEFAULT_LOAD1_MAX
        return v
    except Exception:
        return DEFAULT_LOAD1_MAX


def read_load1() -> float:
    """1분 부하 실측(읽기 전용, load_gate 경유). 읽지 못하면 보수적으로 999.0(→ HOLD)."""
    try:
        import load_gate as _load_gate
        return float(_load_gate.raw_loads()[0])
    except Exception:
        return 999.0


# ---------------------------------------------------------------- meta parse
def parse_ticket_meta_text(text: str) -> Dict[str, str]:
    head = text[:6000]
    if head.startswith("---"):
        parts = head.split("---", 2)
        if len(parts) >= 3:
            head = parts[1]
    meta: Dict[str, str] = {}
    for line in head.splitlines():
        m = _META_RE.match(line.strip())
        if not m:
            continue
        k, v = m.group(1).strip(), m.group(2).strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1].strip()
        meta[k] = v
    return meta


def read_ticket_meta(path: Path) -> Dict[str, str]:
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return parse_ticket_meta_text(f.read(6000))
    except OSError:
        return {}


def _truthy(v: Any) -> bool:
    return str(v or "").strip().lower() in {"1", "true", "yes", "y", "on"}


def _meaningful(v: Any) -> bool:
    return str(v or "").strip().strip('"').strip("'").lower() not in _PLACEHOLDERS


def _norm_priority(meta: Dict[str, Any]) -> str:
    raw = str(meta.get("priority") or meta.get("prio") or "").strip().upper()
    m = re.search(r"([0-4])", raw)
    return f"P{m.group(1)}" if m else "P2"


def _infer_work_type(meta: Dict[str, Any]) -> str:
    wt = str(meta.get("work_type") or "").strip().lower()
    if wt:
        return wt
    hay = f"{meta.get('title', '')} {meta.get('tags', '')}".lower()
    for kw in ("bugfix", "refactor", "patch", "test_run", "verify_exec", "code_edit", "코드 수정", "버그"):
        if kw in hay:
            return "code_edit"
    for kw in ("research", "doc_tidy", "app_qa", "status_check", "audit_note", "triage", "조사", "문서", "검수", "qa"):
        if kw in hay:
            return "research"
    for kw in ("prep", "recipe", "readonly", "lint", "metadata", "doc_check", "조회", "점검"):
        if kw in hay:
            return "readonly"
    return ""


def extract_files(meta: Dict[str, Any]) -> List[str]:
    """ticket meta의 files · target_file · target_files에서 파일 경로 목록을 뽑는다."""
    out: List[str] = []
    for key in ("files", "target_file", "target_files"):
        raw = str(meta.get(key) or "").strip()
        if not _meaningful(raw):
            continue
        items: List[str] = []
        s = raw.strip()
        if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
            s = s[1:-1].strip()
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    items = [str(x) for x in parsed]
            except Exception:
                items = []
        if not items:
            items = re.split(r"[,;]+", s)
        for it in items:
            p = it.strip().strip('"').strip("'").strip()
            if not _meaningful(p):
                continue
            p = p.replace("\\", "/")
            while p.startswith("./"):
                p = p[2:]
            if p not in out:
                out.append(p)
    return out


def _same_file(a: str, b: str) -> bool:
    na, nb = a.strip().lower(), b.strip().lower()
    if na == nb:
        return True
    ba, bb = na.rsplit("/", 1)[-1], nb.rsplit("/", 1)[-1]
    return bool(ba) and ba == bb


# ---------------------------------------------------------------- safety pins (reused by gate 3 / gate 4)
def check_pin1_file_collision(meta: Dict[str, Any], active_metas: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """파일 충돌 체크 — 후보 파일이 진행중 티켓의 파일과 겹치면 HOLD. 파일 목록이 비면 미확인으로 HOLD."""
    cand_files = extract_files(meta)
    if not cand_files:
        return {"ok": False, "reason": "pin1_files_unknown", "files": [], "collisions": []}
    collisions: List[Dict[str, str]] = []
    for am in active_metas:
        afiles = extract_files(am)
        for af in afiles:
            for cf in cand_files:
                if _same_file(cf, af):
                    collisions.append({
                        "candidate_file": cf,
                        "active_file": af,
                        "active_ticket": str(am.get("id") or ""),
                    })
    if collisions:
        return {"ok": False, "reason": "pin1_file_collision", "files": cand_files, "collisions": collisions}
    return {"ok": True, "reason": "pin1_ok", "files": cand_files, "collisions": []}


def check_pin2_stop(meta: Dict[str, Any]) -> Dict[str, Any]:
    """STOP 확인 — 삭제/재시작/잠금해제/비밀키/결제/금지경로 STOP. denylist는 autowake_direct_router 재사용."""
    if _aw is None:
        return {"ok": False, "reason": "router_unavailable", "hits": []}
    text = "\n".join(
        str(meta.get(k) or "")
        for k in ("title", "payload_text", "root_cause", "dod", "verify_cmd", "verify_source", "tags")
    )
    safe, hits = _aw.check_safety_denylist(text)
    return {"ok": bool(safe), "reason": "pin2_ok" if safe else "pin2_stop_hit", "hits": hits}


def check_safety_pins(meta: Dict[str, Any], active_metas: Iterable[Dict[str, Any]] = ()) -> Dict[str, Any]:
    pin2 = check_pin2_stop(meta)
    pin1 = check_pin1_file_collision(meta, active_metas)
    return {"all_ok": bool(pin1["ok"] and pin2["ok"]), "pin1_file_collision": pin1, "pin2_stop": pin2}


# ---------------------------------------------------------------- 4 gates (real-time state, no clock)
def check_gate1_load(load1: Optional[float] = None, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """관문1 — 서버 안 바쁨: load1 < threshold(기본 10.0). 실측은 load_gate 경유."""
    val = read_load1() if load1 is None else float(load1)
    limit = load1_max(env)
    ok = val < limit
    return {"gate": 1, "name": "load", "ok": ok, "load1": round(val, 2), "threshold": limit,
            "reason": "gate1_load_ok" if ok else "gate1_load_high"}


def _is_codex_auto_meta(m: Dict[str, Any]) -> bool:
    for key in ("claimed_by", "owner", "_worker"):
        if str(m.get(key) or "").strip().startswith("codex_auto"):
            return True
    return str(m.get("_name") or "").strip().startswith("codex_auto")


def count_codex_auto_active(active_metas: Iterable[Dict[str, Any]]) -> int:
    return sum(1 for m in active_metas if _is_codex_auto_meta(m))


def check_gate2_codex_empty(codex_in_flight: Optional[int] = None,
                            active_metas: Iterable[Dict[str, Any]] = ()) -> Dict[str, Any]:
    """관문2 — codex_auto 빈손: 진행중 codex_auto* 티켓 0건."""
    if codex_in_flight is None:
        n = count_codex_auto_active(active_metas)
    else:
        n = int(codex_in_flight)
    ok = n == 0
    return {"gate": 2, "name": "codex_auto_empty", "ok": ok, "codex_auto_active": n,
            "reason": "gate2_codex_empty_ok" if ok else "gate2_codex_busy"}


def check_gate3_file_collision(meta: Dict[str, Any], active_metas: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """관문3 — 파일 충돌 0 (후보 files ↔ 진행중 티켓). 목록 불명이면 보수적 HOLD."""
    p1 = check_pin1_file_collision(meta, active_metas)
    known = p1["reason"] != "pin1_files_unknown"
    ok = bool(p1["ok"])
    if ok:
        reason = "gate3_files_ok"
    elif p1["reason"] == "pin1_file_collision":
        reason = "gate3_file_collision"
    else:
        reason = "gate3_files_unknown"
    return {"gate": 3, "name": "file_collision", "ok": ok, "files_known": known,
            "files": p1["files"], "collisions": p1["collisions"], "reason": reason,
            "pin_reason": p1["reason"]}


def check_gate4_stop(meta: Dict[str, Any]) -> Dict[str, Any]:
    """관문4 — STOP 0: 삭제·재시작·잠금해제·비밀키·결제·금지경로(/mnt/nas_10tb/인우) 히트 없음."""
    p2 = check_pin2_stop(meta)
    ok = bool(p2["ok"])
    return {"gate": 4, "name": "stop", "ok": ok, "hits": p2["hits"],
            "reason": "gate4_stop_ok" if ok else "gate4_stop_hit", "pin_reason": p2["reason"]}


def evaluate_gates(meta: Dict[str, Any], active_metas: Iterable[Dict[str, Any]] = (),
                   codex_in_flight: Optional[int] = None, load1: Optional[float] = None,
                   env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    active_list = list(active_metas)
    g1 = check_gate1_load(load1, env)
    g2 = check_gate2_codex_empty(codex_in_flight, active_list)
    g3 = check_gate3_file_collision(meta, active_list)
    g4 = check_gate4_stop(meta)
    return {
        "gate1_load": g1,
        "gate2_codex_empty": g2,
        "gate3_file_collision": g3,
        "gate4_stop": g4,
        "all_ok": bool(g1["ok"] and g2["ok"] and g3["ok"] and g4["ok"]),
    }


# ---------------------------------------------------------------- ticket build / route
def _ticket_from_meta(meta: Dict[str, Any]) -> Any:
    """autowake_direct_router.Ticket으로 변환(중복 정의 0)."""
    tags_raw = str(meta.get("tags") or "")
    tags = tuple(t.strip().strip('"').strip("'") for t in re.split(r"[,\s]+", tags_raw) if t.strip())
    title = str(meta.get("title") or "")
    is_codepack = _truthy(meta.get("is_codepack")) or ("codepack" in title.lower() or "코드팩" in title)
    boundary = any(_meaningful(meta.get(k)) for k in ("depends_on", "blocked_by", "blocked_reason", "hold_reason", "gate_reason"))
    # 2027-01-02 자율 실행 기본값: decision_owner 가 사람(지우님·사용자 등)일 때만 사람 승인 대기.
    # 에이전트(총괄팀 등) 결정은 승인이 아니라 배정·조율 문제다. 롤백: AUTONOMY_OWNER_V1=0
    _do_raw = str(meta.get("decision_owner") or "").strip().strip('"').strip("'")
    _do_human = _do_raw.lower() in ("사용자", "지우", "지우님", "user", "jiwoo", "사람", "사장님")
    if os.environ.get("AUTONOMY_OWNER_V1", "1").strip() == "0":
        _do_human = _meaningful(meta.get("decision_owner"))
    human = (
        _truthy(meta.get("requires_human_approval"))
        or _truthy(meta.get("wait_human"))
        or _do_human
    )
    return _aw.Ticket(
        ticket_id=str(meta.get("id") or meta.get("ticket_id") or ""),
        title=title,
        work_type=_infer_work_type(meta),
        priority=_norm_priority(meta),
        ready=_truthy(meta.get("ready")),
        blocked_by_dep=boundary,
        requires_human_approval=human,
        target_lock_path=str(meta.get("lock_path") or "") or None,
        expected_sha=str(meta.get("expected_sha") or ""),
        actual_sha=str(meta.get("actual_sha") or ""),
        payload_text=str(meta.get("payload_text") or ""),
        is_codepack=is_codepack,
        tags=tags,
    )


def _default_lock_path() -> Path:
    return Path(str(os.environ.get("SHIFT_CODEX_LOCK_PATH", "/tmp/codex_auto_slot.lock")))


def route_ticket(
    meta: Dict[str, Any],
    active_metas: Iterable[Dict[str, Any]] = (),
    codex_in_flight: Optional[int] = None,
    now: Optional[dt.datetime] = None,
    env: Optional[Dict[str, str]] = None,
    lock_path: Optional[Path] = None,
    load1: Optional[float] = None,
    canary_in_flight: Optional[int] = None,
) -> Dict[str, Any]:
    """한 티켓의 상태 기반 4관문 라우팅 결정(읽기 전용). now는 표시용이며 판정에 쓰지 않는다."""
    active_list = list(active_metas)
    if codex_in_flight is None and canary_in_flight is not None:
        codex_in_flight = canary_in_flight
    base: Dict[str, Any] = {
        "ticket_id": str(meta.get("id") or meta.get("ticket_id") or ""),
        "title": str(meta.get("title") or "")[:120],
        "read_only": True,
        "mode": "state_based_4gate",
        "now": (now or dt.datetime.now(tz=KST)).astimezone(KST).isoformat(timespec="seconds"),
    }
    if not is_rule_enabled(env):
        return {**base, "action": "HOLD", "route": "manual_relay", "reason": "rollback_env_disabled"}

    if _aw is None:
        return {**base, "action": "HOLD", "route": "manual_relay", "reason": "router_unavailable"}

    ticket = _ticket_from_meta(meta)
    base["priority"] = ticket.priority
    base["work_type"] = ticket.work_type
    tier = _aw.classify_tier(ticket)
    base["tier"] = tier

    # 피클은 결재만 — 사람 승인 대기 건은 언제나 피클 결재로
    if ticket.requires_human_approval:
        return {**base, "action": "HOLD", "route": "pickle_approval", "reason": "human_approval_required"}

    if tier == "light":
        lane = _aw.match_role_lane(ticket) or "light"
        return {**base, "action": "ROUTE", "route": "zero_token", "lane": lane,
                "reason": "light_or_zero_token_task", "canary": False}

    # 무거운 완성품 — 밤/낮 시계 없이 실시간 상태 4관문
    ev = evaluate_gates(meta, active_list, codex_in_flight=codex_in_flight, load1=load1, env=env)
    g1, g2, g3, g4 = ev["gate1_load"], ev["gate2_codex_empty"], ev["gate3_file_collision"], ev["gate4_stop"]
    base["gates"] = {
        "load_ok": g1["ok"], "load1": g1["load1"], "load1_threshold": g1["threshold"],
        "codex_empty_ok": g2["ok"], "codex_auto_active": g2["codex_auto_active"],
        "files_ok": g3["ok"], "files_known": g3["files_known"], "file_collisions": len(g3["collisions"]),
        "stop_ok": g4["ok"], "stop_hits": g4["hits"],
        "all_pass": ev["all_ok"],
    }

    # 보류 이유 우선순위: STOP → 파일 충돌/미확인 → 준비 미달 → codex_auto 바쁨 → 부하 높음
    if not g4["ok"]:
        return {**base, "action": "HOLD", "route": "pickle_approval", "reason": "gate4_stop_hit",
                "stop_hits": g4["hits"]}
    if not g3["ok"]:
        if g3["reason"] == "gate3_file_collision":
            return {**base, "action": "HOLD", "route": "wait_collision", "reason": "gate3_file_collision",
                    "collisions": g3["collisions"][:5], "files": g3["files"][:8]}
        return {**base, "action": "HOLD", "route": "wait_files_unknown", "reason": "gate3_files_unknown"}
    if not ticket.ready or ticket.blocked_by_dep:
        return {**base, "action": "HOLD", "route": "wait_dep", "reason": "not_ready_or_blocked"}
    if not g2["ok"]:
        return {**base, "action": "HOLD", "route": "wait_codex_busy", "reason": "gate2_codex_busy",
                "codex_auto_active": g2["codex_auto_active"]}
    if not g1["ok"]:
        return {**base, "action": "HOLD", "route": "wait_load", "reason": "gate1_load_high",
                "load1": g1["load1"], "load1_threshold": g1["threshold"]}

    # 4관문 전부 PASS → 기존 직통 가드(카나리 1·SHA·잠금·AUTOWAKE_DIRECT_V1) 한 번 더 통과
    lp = lock_path or (Path(ticket.target_lock_path) if ticket.target_lock_path else _default_lock_path())
    res = _aw.decide_direct_codex_dispatch(ticket, lp, canary_in_flight=g2["codex_auto_active"], env=env)
    out = {**base, **res, "canary_max_in_flight": 1,
           "gate_passed": 4 if res.get("action") == "DIRECT_DISPATCH" else 0}
    out["read_only"] = True
    return out


# ---------------------------------------------------------------- live queue scan (read-only)
def _active_ticket_paths(prog_dir: Path, cap: int = 400) -> List[Path]:
    """진행중/*.md(최상위)와 진행중/<일꾼>/*.md(하위) 모두 1회 rglob 스냅샷."""
    if not prog_dir.exists():
        return []
    out: List[Path] = []
    for p in sorted(prog_dir.rglob("*.md")):
        rel = p.relative_to(prog_dir)
        if any(part.startswith(".") for part in rel.parts):
            continue
        out.append(p)
        if len(out) >= cap:
            break
    return out


def _load_active_metas(prog_dir: Path, cap: int = 400) -> List[Dict[str, Any]]:
    metas: List[Dict[str, Any]] = []
    for p in _active_ticket_paths(prog_dir, cap):
        m: Dict[str, Any] = dict(read_ticket_meta(p))
        rel = p.relative_to(prog_dir)
        m["_worker"] = rel.parts[0] if len(rel.parts) > 1 else ""
        m["_name"] = p.name
        metas.append(m)
    return metas


def scan_queue(
    queue_root: Optional[Path] = None,
    now: Optional[dt.datetime] = None,
    env: Optional[Dict[str, str]] = None,
    limit: int = 120,
    load1: Optional[float] = None,
    lock_path: Optional[Path] = None,
) -> Dict[str, Any]:
    root = Path(queue_root or os.environ.get("BACKLOG_Q_ROOT") or DEFAULT_QUEUE_ROOT)
    wait_dir, prog_dir = root / "대기", root / "진행중"
    active_metas = _load_active_metas(prog_dir)
    top_level = sum(1 for m in active_metas if not m.get("_worker"))
    codex_ids = [str(m.get("id") or m.get("_name") or "") for m in active_metas if _is_codex_auto_meta(m)]
    codex_in_flight = len(codex_ids)
    load_val = read_load1() if load1 is None else float(load1)
    threshold = load1_max(env)
    decisions: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}
    wait_files = sorted(wait_dir.glob("*.md"))[:limit] if wait_dir.exists() else []
    for p in wait_files:
        meta = read_ticket_meta(p)
        d = route_ticket(meta, active_metas, codex_in_flight=codex_in_flight, now=now, env=env,
                         lock_path=lock_path, load1=load_val)
        decisions.append(d)
        key = f"{d.get('action')}:{d.get('route')}"
        counts[key] = counts.get(key, 0) + 1
    heavy = [
        {k: d.get(k) for k in ("ticket_id", "action", "route", "reason", "tier", "gates", "stop_hits", "collisions", "files")}
        for d in decisions if d.get("tier") == "codex_auto"
    ]
    return {
        "read_only": True,
        "mode": "state_based_4gate",
        "now": (now or dt.datetime.now(tz=KST)).astimezone(KST).isoformat(timespec="seconds"),
        "enabled": is_rule_enabled(env),
        "autowake_direct_enabled": _aw_enabled(env),
        "queue_root": str(root),
        "waiting_scanned": len(wait_files),
        "active_count": len(active_metas),
        "active_top_level": top_level,
        "codex_auto_active": codex_in_flight,
        "codex_auto_active_ids": codex_ids,
        "load1": round(load_val, 2),
        "load1_threshold": threshold,
        "state_gates": {
            "load_ok": load_val < threshold,
            "codex_empty_ok": codex_in_flight == 0,
            "files_scope": "진행중/*.md + 진행중/<일꾼>/*.md",
            "stopped_by": "per-ticket gate4 (STOP)",
        },
        "counts": dict(sorted(counts.items())),
        "heavy_decisions": heavy,
        "samples": decisions[:15],
    }


# ---------------------------------------------------------------- rule text / selftest
def rule_text() -> str:
    return "\n".join([
        "「실시간 상태 기반 4관문 라우터」 규칙 (STATE_BASED_ROUTER_V1) — 밤/낮 시계 폐지",
        "  · 경량·검증·반영·조회 → 언제든 ROUTE zero_token",
        "  · 무거운 완성품(P0·아키텍처·회귀·코드팩) → 시간 무관, 아래 4관문 전부 PASS 시 DIRECT_DISPATCH (동시 1건 카나리)",
        "    1) 서버 안 바쁨: load1 < STATE_ROUTER_LOAD1_MAX(기본 10.0) 실측",
        "    2) codex_auto 빈손: 진행중 codex_auto* 티켓 0건",
        "    3) 파일 충돌 0: 후보 files ↔ 진행중 티켓 겹침 없음 (목록 불명 시 보수적 HOLD)",
        "    4) STOP 0: 삭제·재시작·잠금해제·비밀키·결제·금지경로(/mnt/nas_10tb/인우) 히트 없음",
        "  · 피클: decision_owner·wait_human·requires_human_approval 또는 STOP 히트만 HOLD pickle_approval",
        "  · 보류 이유 우선순위: STOP → 파일 충돌/미확인 → ready 미달 → codex_auto 바쁨 → 부하 높음",
        "  · 키링(코드·검증) / 뮤즈(조사·문서·QA) 비겹침 레인 · design_only·limit_waiting 제외 (autowake_direct_router 재사용)",
        "  · 롤백: STATE_BASED_ROUTER_V1=0 (또는 구 SHIFT_CODEX_DAY_V1=0) → HOLD · AUTOWAKE_DIRECT_V1=0 → codex 직통 HOLD",
        "  · 상태: 읽기 전용 결정 헬퍼 — 배정/claim/파일 쓰기/외부 호출 0, 자동 연결 0 (기본 안전)",
    ])


def run_selftest() -> int:
    import tempfile

    checks: List[Tuple[str, bool, str]] = []

    def rec(name: str, cond: bool, detail: str = "") -> None:
        checks.append((name, bool(cond), detail))

    if _aw is None:
        print("[FAIL] autowake_direct_router import failed:", _AW_IMPORT_ERR)
        return 1

    good_sha = _aw.sha256_text("codepack-canary-state-v2")
    bad_sha = _aw.sha256_text("codepack-tampered-v2")
    day14 = dt.datetime(2026, 12, 28, 14, 0, tzinfo=KST)   # 낮 14시
    night02 = dt.datetime(2026, 12, 28, 2, 0, tzinfo=KST)   # 밤 2시
    ok_env = {ENV_FLAG: "1", "AUTOWAKE_DIRECT_V1": "1"}

    heavy = {
        "id": "S-P0-1", "title": "P0 regression codepack", "work_type": "code_edit",
        "priority": "P0", "ready": "true", "is_codepack": "true",
        "files": "scripts/target.py", "expected_sha": good_sha, "actual_sha": good_sha,
    }
    light = {
        "id": "S-LIGHT-1", "title": "metadata check", "work_type": "readonly",
        "priority": "P2", "ready": "true", "files": "docs/readme.md",
    }

    with tempfile.TemporaryDirectory(prefix="state_route_test_") as td:
        lp = Path(td) / "codex_canary.lock"

        # 1. 롤백 3종
        r = route_ticket(heavy, now=day14, env={ENV_FLAG: "0", "AUTOWAKE_DIRECT_V1": "1"}, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("rollback_state_router_env_0_holds", r["action"] == "HOLD" and r["reason"] == "rollback_env_disabled", str(r))
        r = route_ticket(heavy, now=day14, env={ENV_FLAG: "1", LEGACY_ENV_FLAG: "0", "AUTOWAKE_DIRECT_V1": "1"}, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("rollback_legacy_shift_env_0_holds", r["action"] == "HOLD" and r["reason"] == "rollback_env_disabled", str(r))
        r = route_ticket(heavy, now=day14, env={ENV_FLAG: "1", "AUTOWAKE_DIRECT_V1": "0"}, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("rollback_autowake_env_0_holds", r["action"] == "HOLD" and r["reason"] == "rollback_env_disabled", str(r))

        # 2. 시계 폐지 — 낮 14시에도 4관문 PASS면 DIRECT_DISPATCH (기존 v1은 밤까지 보류였음)
        r = route_ticket(heavy, now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("day_14h_4gates_pass_direct", r["action"] == "DIRECT_DISPATCH" and r.get("mode") == "canary_1" and r.get("gate_passed") == 4, str(r))

        # 3. 시간 무관 — 밤 2시와 낮 14시 결과 동일
        r_n = route_ticket(heavy, now=night02, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("night_02h_same_as_day_14h", r_n["action"] == "DIRECT_DISPATCH" and r_n.get("mode") == "canary_1", str(r_n))

        # 4. 관문1 부하
        r = route_ticket(heavy, now=day14, env=ok_env, lock_path=lp, load1=16.75, codex_in_flight=0)
        rec("gate1_high_load_holds", r["action"] == "HOLD" and r["route"] == "wait_load" and r["reason"] == "gate1_load_high", str(r))
        r = route_ticket(heavy, now=day14, env=ok_env, lock_path=lp, load1=10.0, codex_in_flight=0)
        rec("gate1_threshold_equal_holds", r["action"] == "HOLD" and r["reason"] == "gate1_load_high", str(r))
        r = route_ticket(heavy, now=day14, env={**ok_env, LOAD1_ENV: "20.0"}, lock_path=lp, load1=16.75, codex_in_flight=0)
        rec("gate1_threshold_env_override_passes", r["action"] == "DIRECT_DISPATCH", str(r))

        # 5. 관문2 codex_auto 빈손
        r = route_ticket(heavy, now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=1)
        rec("gate2_codex_busy_holds", r["action"] == "HOLD" and r["route"] == "wait_codex_busy" and r["reason"] == "gate2_codex_busy", str(r))
        busy_active = [{"id": "A-CX", "claimed_by": "codex_auto_2", "files": "scripts/other.py"}]
        r = route_ticket(heavy, active_metas=busy_active, now=day14, env=ok_env, lock_path=lp, load1=1.0)
        rec("gate2_codex_busy_from_active_meta", r["action"] == "HOLD" and r["reason"] == "gate2_codex_busy", str(r))

        # 6. 관문3 파일 충돌 / 목록 불명
        active = [{"id": "A-1", "files": "dashboard/health.html", "claimed_by": "keyring"}]
        cand = dict(heavy, files="/home/fred9303/.hermes/services/runtime/dashboard/health.html")
        r = route_ticket(cand, active_metas=active, now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("gate3_file_collision_holds", r["action"] == "HOLD" and r["route"] == "wait_collision" and r["reason"] == "gate3_file_collision", str(r))
        cand2 = {k: v for k, v in heavy.items() if k != "files"}
        r = route_ticket(cand2, active_metas=[], now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("gate3_files_unknown_holds", r["action"] == "HOLD" and r["route"] == "wait_files_unknown" and r["reason"] == "gate3_files_unknown", str(r))

        # 7. 관문4 STOP 6종 → pickle_approval
        for label, payload in (
            ("delete", "rm -rf /tmp/x 삭제"),
            ("restart", "systemctl restart nginx 재시작"),
            ("lock", "core_lock.py unlock chmod 644"),
            ("secret", "rotate api_key secret token"),
            ("payment", "billing payment 결제"),
            ("forbidden_path", "read /mnt/nas_10tb/인우/file"),
        ):
            cand3 = dict(heavy, id=f"S-STOP-{label}", dod=payload)
            r = route_ticket(cand3, now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
            rec(f"gate4_stop_{label}", r["action"] == "HOLD" and r["reason"] == "gate4_stop_hit" and r["route"] == "pickle_approval", str(r))

        # 8. 피클 — 사람 승인 대기 3종
        for label, extra in (("decision_owner", {"decision_owner": "지우"}),
                             ("wait_human", {"wait_human": "true"}),
                             ("requires_human", {"requires_human_approval": "true"})):
            r = route_ticket(dict(heavy, **extra), now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
            rec(f"human_approval_{label}_pickle", r["action"] == "HOLD" and r["route"] == "pickle_approval" and r["reason"] == "human_approval_required", str(r))

        # 9. 경량·조회는 시간 무관 언제나 0원 레인 (부하·codex 바쁨과 무관)
        r = route_ticket(light, now=day14, env=ok_env, lock_path=lp, load1=99.0, codex_in_flight=5)
        rec("light_day14_zero_token", r["action"] == "ROUTE" and r["route"] == "zero_token", str(r))
        r = route_ticket(light, now=night02, env=ok_env, lock_path=lp, load1=99.0, codex_in_flight=5)
        rec("light_night02_zero_token", r["action"] == "ROUTE" and r["route"] == "zero_token", str(r))

        # 10. 4관문 PASS여도 기존 직통 가드(ready·SHA·잠금)는 그대로
        r = route_ticket(dict(heavy, ready="false"), now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("precondition_not_ready_holds", r["action"] == "HOLD" and r["reason"] == "not_ready_or_blocked", str(r))
        r = route_ticket(dict(heavy, actual_sha=bad_sha), now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
        rec("precondition_sha_mismatch_holds", r["action"] == "HOLD" and r["reason"] == "sha_mismatch", str(r))
        fd = os.open(str(lp), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            r = route_ticket(heavy, now=day14, env=ok_env, lock_path=lp, load1=1.0, codex_in_flight=0)
            rec("precondition_lock_busy_holds", r["action"] == "HOLD" and r["reason"] == "lock_busy", str(r))
        finally:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

        # 11. 비겹침 레인 (키링=코드 / 뮤즈=조사·문서·QA)
        t_key = _aw.Ticket("K", "fix", "code_edit", "P1")
        t_muse = _aw.Ticket("M", "qa doc", "app_qa", "P1")
        rec("role_lane_non_overlap",
            _aw.match_role_lane(t_key) == "keyring" and _aw.match_role_lane(t_muse) == "muse",
            f"{_aw.match_role_lane(t_key)},{_aw.match_role_lane(t_muse)}")

        # 12. 읽기 전용 스캔(격리 임시 큐): 최상위 + 하위 진행중 모두 포함, codex_auto 카운트
        q = Path(td) / "q"
        (q / "대기").mkdir(parents=True)
        (q / "진행중" / "keyring").mkdir(parents=True)
        (q / "대기" / "t1.md").write_text(
            "---\nid: \"W-1\"\ntitle: \"P0 regression codepack\"\npriority: P0\nwork_type: code_edit\nready: \"true\"\nis_codepack: \"true\"\nfiles: \"scripts/w1.py\"\n---\n", encoding="utf-8")
        (q / "대기" / "t2.md").write_text(
            "---\nid: \"W-2\"\ntitle: \"metadata check\"\npriority: P2\nwork_type: readonly\nready: \"true\"\n---\n", encoding="utf-8")
        (q / "대기" / "t3.md").write_text(
            f"---\nid: \"W-3\"\ntitle: \"P0 regression codepack\"\npriority: P0\nwork_type: code_edit\nready: \"true\"\nis_codepack: \"true\"\nfiles: \"scripts/w3.py\"\nexpected_sha: \"{good_sha}\"\nactual_sha: \"{good_sha}\"\n---\n", encoding="utf-8")
        (q / "진행중" / "a_top.md").write_text(
            "---\nid: \"A-TOP\"\nclaimed_by: \"keyring_3\"\nfiles: \"scripts/top_only.py\"\n---\n", encoding="utf-8")
        (q / "진행중" / "keyring" / "a1.md").write_text(
            "---\nid: \"A-1\"\nclaimed_by: \"keyring\"\nfiles: \"scripts/w1.py\"\n---\n", encoding="utf-8")
        sc = scan_queue(q, now=day14, env=ok_env, load1=1.0, lock_path=lp)
        rec("scan_read_only_4gate_isolated",
            sc["read_only"] is True and sc["waiting_scanned"] == 3 and sc["active_count"] == 2
            and sc["active_top_level"] == 1 and sc["codex_auto_active"] == 0
            and sc["counts"].get("ROUTE:zero_token") == 1
            and sc["counts"].get("HOLD:wait_collision") == 1
            and sc["counts"].get("DIRECT_DISPATCH:codex_auto") == 1,
            str({"counts": sc["counts"], "active": sc["active_count"], "top": sc["active_top_level"]}))

        (q / "진행중" / "codex_top.md").write_text(
            "---\nid: \"A-CX-TOP\"\nclaimed_by: \"codex_auto\"\nfiles: \"scripts/x.py\"\n---\n", encoding="utf-8")
        sc2 = scan_queue(q, now=day14, env=ok_env, load1=1.0, lock_path=lp)
        rec("scan_counts_top_level_codex_active",
            sc2["codex_auto_active"] == 1 and sc2["counts"].get("HOLD:wait_codex_busy") == 1
            and sc2["active_count"] == 3 and sc2["active_top_level"] == 2,
            str({"counts": sc2["counts"], "codex": sc2["codex_auto_active"], "active": sc2["active_count"], "top": sc2["active_top_level"]}))

    passed = sum(1 for _, ok, _ in checks if ok)
    for name, ok, detail in checks:
        print(("[PASS] " if ok else "[FAIL] ") + name + ("" if ok else " :: " + detail))
    print(f"SELFTEST_SUMMARY passed={passed}/{len(checks)} rc={0 if passed == len(checks) else 1}")
    return 0 if passed == len(checks) else 1


# ---------------------------------------------------------------- CLI
def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="실시간 상태 기반 4관문 라우팅 결정 헬퍼 (읽기 전용, stdlib)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--print-rule", action="store_true")
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--precheck", type=str, default="")
    ap.add_argument("--limit", type=int, default=120)
    ap.add_argument("--queue-root", type=str, default="")
    ap.add_argument("--load1", type=float, default=None, help="load1 실측값 대신 사용(미리보기·시험용)")
    ap.add_argument("--now", type=str, default="", help="표시용 시각(판정에는 쓰지 않음, 예: 2026-12-28T14:00:00+09:00)")
    args = ap.parse_args(argv)

    if args.selftest:
        return run_selftest()
    if args.print_rule:
        print(rule_text())
        print(json.dumps({"flag": ENV_FLAG, "legacy_flag": LEGACY_ENV_FLAG, "enabled": is_rule_enabled(),
                          "now": dt.datetime.now(tz=KST).isoformat(timespec="seconds"),
                          "load1": round(read_load1(), 2), "load1_threshold": load1_max()}, ensure_ascii=False))
        return 0
    now = dt.datetime.fromisoformat(args.now) if args.now else None
    if args.precheck:
        root = Path(args.queue_root or os.environ.get("BACKLOG_Q_ROOT") or DEFAULT_QUEUE_ROOT)
        actives = _load_active_metas(root / "진행중")
        meta = read_ticket_meta(Path(args.precheck))
        pins = check_safety_pins(meta, actives)
        load_val = read_load1() if args.load1 is None else float(args.load1)
        codex_n = count_codex_auto_active(actives)
        d = route_ticket(meta, actives, codex_in_flight=codex_n, load1=load_val, now=now)
        print(json.dumps({"pins": pins, "load1": round(load_val, 2), "codex_auto_active": codex_n,
                          "decision": d}, ensure_ascii=False, indent=2))
        return 0
    if args.scan:
        print(json.dumps(scan_queue(Path(args.queue_root) if args.queue_root else None, now=now,
                                    limit=args.limit, load1=args.load1), ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
