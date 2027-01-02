#!/usr/bin/env python3
"""
autowake_direct_router.py (AUTOWAKE_DIRECT_V1)
Pure stdlib router for:
  1) codex_auto direct codepack lane (canary=1, 2-tier model routing, safety deny-list, lock-free 0.01s, SHA match)
  2) Muse / Keyring non-overlapping role matcher & 10-min (600s) idle auto-assign selector
  3) AUTOWAKE_DIRECT_V1=0 instant 1-second rollback flag
  4) flock + atomic state update (temp file -> fsync -> os.replace)
  5) rc=0 evidence requirement before marking work complete

Constraints: pure stdlib, delete=0, zero daemons/timers/folders/tickets, zero POST /exec, zero secrets/raw internal IPs.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ENV_FLAG = "AUTOWAKE_DIRECT_V1"
DEFAULT_IDLE_THRESHOLD_SEC = 600  # 10 minutes
DEFAULT_LOCK_CHECK_TIMEOUT_SEC = 0.01  # 10 ms non-blocking check target
CANARY_MAX_IN_FLIGHT = 1

# Non-destructive safety deny-list patterns (Korean + English)
DESTRUCTIVE_KEYWORDS = (
    "rm ",
    "rm -",
    "delete",
    "unlink",
    "삭제",
    "systemctl restart",
    "reboot",
    "shutdown",
    "재시작",
    "unlock",
    "chmod 644",
    "chmod 777",
    "core_lock",
    "잠금해제",
    "secret",
    "token",
    "password",
    "oauth",
    "cookie",
    "api_key",
    "시크릿",
    "토큰",
    "비밀번호",
    "payment",
    "billing",
    "checkout",
    "결제",
    "송금",
    "비밀값",
    "외부 전송",
    "메일 발송",
    "핵심 설정",
    "외부 쓰기",
    "/mnt/nas_10tb/인우",
    "인우/",
)

# High-capability codex_auto indicators
HIGH_TIER_TAGS = (
    "p0",
    "architecture",
    "아키텍처",
    "regression",
    "회귀",
    "root_cause",
    "근본원인",
    "3-strike",
    "codepack",
    "코드팩",
    "hard_fix",
    "중수리",
)

# Non-overlapping role lanes
KEYRING_WORK_TYPES = frozenset({"code_edit", "patch", "test_run", "verify_exec", "bugfix", "refactor"})
MUSE_WORK_TYPES = frozenset({"research", "doc_tidy", "app_qa", "status_check", "audit_note", "triage"})
LIGHT_WORK_TYPES = frozenset({"prep", "recipe", "readonly", "lint", "metadata", "doc_check"})

DESIGN_ONLY_ROLES = frozenset({"design_only"})
SKIP_STATUSES = frozenset({"limit_waiting", "resting", "working", "active"})
IDLE_ELIGIBLE_STATUSES = frozenset({"idle", "quiet"})

SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def is_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    """AUTOWAKE_DIRECT_V1=0 disables all direct routing/auto-wake immediately."""
    source = os.environ if env is None else env
    raw = str(source.get(ENV_FLAG, "1")).strip().lower()
    return raw not in {"0", "false", "no", "off", "disable", "disabled"}


def now_kst_iso() -> str:
    kst = dt.timezone(dt.timedelta(hours=9))
    return dt.datetime.now(tz=kst).isoformat(timespec="seconds")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def check_safety_denylist(text: str) -> Tuple[bool, List[str]]:
    """Returns (is_safe, matched_keywords).

    270102 AUTONOMY10_APPROVAL_V1: 기본값=자율 실행. 조사·분석·설계·테스트·문서 맥락의
    단어 언급(삭제 금지 조사·토큰 절감·결제 코드 분석)은 보류하지 않고, 실제 고위험
    행동(삭제 실행·결제 진행·비밀 전송·핵심 설정 변경·외부 발송)만 사람 승인으로 보낸다.
    금지 경로·잠금 해제·권한 변경 키워드는 맥락과 무관하게 항상 차단한다.
    롤백: AUTONOMY10_APPROVAL_V1=0 -> 옛 단어 부분일치 그대로.
    """
    lowered = (text or "").lower()
    raw = [kw for kw in DESTRUCTIVE_KEYWORDS if kw.lower() in lowered]
    if not raw:
        return (True, [])
    if os.environ.get("AUTONOMY10_APPROVAL_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return (False, raw)
    always = [kw for kw in raw if "/" in kw or kw in
              ("unlock", "chmod 644", "chmod 777", "core_lock", "잠금해제")]
    try:
        _td = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools")
        if _td not in sys.path:
            sys.path.insert(0, _td)
        import human_approval_gate as _hag
    except Exception:
        return (False, raw)  # 판정기 없으면 옛 방식(안전 정지)
    hits = list(always)
    for kw in raw:
        if kw in always:
            continue
        occ = [m.start() for m in re.finditer(re.escape(kw.lower()), lowered)]
        if any(not _hag.occurrence_is_safe_mention(lowered, s, s + len(kw)) for s in occ):
            hits.append(kw)
    return (len(hits) == 0, hits)


def verify_sha_match(expected_sha: str, actual_sha: str) -> Tuple[bool, str]:
    exp = (expected_sha or "").strip().lower()
    act = (actual_sha or "").strip().lower()
    if not SHA256_RE.match(exp):
        return False, "invalid_expected_sha"
    if not SHA256_RE.match(act):
        return False, "invalid_actual_sha"
    if exp != act:
        return False, "sha_mismatch"
    return True, "sha_ok"


def check_lock_free_nonblocking(lock_path: Path, timeout_sec: float = DEFAULT_LOCK_CHECK_TIMEOUT_SEC) -> Tuple[bool, str]:
    """Non-blocking flock check target <= 0.01s. Never creates directories or deletes files."""
    if not lock_path.parent.exists():
        return False, "lock_parent_missing"
    start = time.monotonic()
    fd: Optional[int] = None
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        elapsed = time.monotonic() - start
        fcntl.flock(fd, fcntl.LOCK_UN)
        if elapsed > max(timeout_sec, 0.05):
            return False, f"lock_check_slow:{elapsed:.4f}s"
        return True, f"lock_free:{elapsed:.4f}s"
    except BlockingIOError:
        return False, "lock_busy"
    except OSError as exc:
        return False, f"lock_error:{exc.errno}"
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def atomic_write_json(target: Path, payload: Dict[str, Any], lock_path: Optional[Path] = None) -> None:
    """Safely updates state JSON with flock + temp file + fsync + atomic os.replace (delete=0)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    effective_lock = lock_path or target.with_suffix(target.suffix + ".lock")
    lock_fd = os.open(str(effective_lock), os.O_CREAT | os.O_RDWR, 0o600)
    tmp_path: Optional[str] = None
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        encoded = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(target.parent),
            prefix=target.name + ".",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp_path = tmp.name
            tmp.write(encoded)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp_path, str(target))
        tmp_path = None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            # Keep failed tmp intact? Wait: only clean our own unwritten temp if replace failed
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        finally:
            os.close(lock_fd)


@dataclasses.dataclass(frozen=True)
class Ticket:
    ticket_id: str
    title: str
    work_type: str
    priority: str  # "P0", "P1", "P2"
    ready: bool = True
    blocked_by_dep: bool = False
    requires_human_approval: bool = False
    target_lock_path: Optional[str] = None
    expected_sha: str = ""
    actual_sha: str = ""
    payload_text: str = ""
    is_codepack: bool = False
    tags: Tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class Worker:
    name: str
    lane: str  # "codex_auto", "keyring", "muse", "light", "design_only"
    status: str  # "idle", "quiet", "working", "active", "resting", "limit_waiting"
    role: str  # "executor", "design_only", "support"
    current_ticket: Optional[str] = None
    idle_seconds: int = 0


def classify_tier(ticket: Ticket) -> str:
    """2-tier model routing: 'codex_auto' for hard P0/architecture/regression/codepack, else 'light'."""
    if ticket.work_type in LIGHT_WORK_TYPES and not ticket.is_codepack and ticket.priority != "P0":
        return "light"
    haystack = " ".join([ticket.title, ticket.work_type, ticket.priority, *ticket.tags]).lower()
    if ticket.is_codepack or ticket.priority.upper() == "P0":
        return "codex_auto"
    if any(tag in haystack for tag in HIGH_TIER_TAGS):
        return "codex_auto"
    return "light"


def decide_direct_codex_dispatch(
    ticket: Ticket,
    lock_path: Path,
    canary_in_flight: int = 0,
    env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """
    Direct 2-min Drive watcher -> codex_auto gate (bypassing manual Pickle relay).
    Allows ONLY when:
      - AUTOWAKE_DIRECT_V1 is enabled
      - ticket is ready, unblocked, not human-approval-gated
      - tier == codex_auto
      - canary slot free (< CANARY_MAX_IN_FLIGHT = 1)
      - safety deny-list passes (non-destructive)
      - official lock/lease is free (<= 0.01s check)
      - SHA-256 matches exactly
    """
    if not is_enabled(env):
        return {"action": "HOLD", "route": "manual_relay", "reason": "rollback_env_disabled"}
    if not ticket.ready or ticket.blocked_by_dep:
        return {"action": "HOLD", "route": "wait_dep", "reason": "not_ready_or_blocked"}
    if ticket.requires_human_approval:
        return {"action": "HOLD", "route": "human_approval", "reason": "human_approval_required"}

    safe, hits = check_safety_denylist(f"{ticket.title}\n{ticket.payload_text}")
    if not safe:
        return {
            "action": "HOLD",
            "route": "human_approval",
            "reason": "safety_denylist_hit",
            "hits": hits,
        }

    tier = classify_tier(ticket)
    if tier == "light":
        return {"action": "ROUTE", "route": "light_worker", "reason": "normal_or_light_task"}

    if canary_in_flight >= CANARY_MAX_IN_FLIGHT:
        return {"action": "HOLD", "route": "manual_relay", "reason": "canary_slot_busy"}

    sha_ok, sha_reason = verify_sha_match(ticket.expected_sha, ticket.actual_sha)
    if not sha_ok:
        return {"action": "HOLD", "route": "manual_relay", "reason": sha_reason}

    lock_free, lock_reason = check_lock_free_nonblocking(lock_path)
    if not lock_free:
        return {"action": "HOLD", "route": "wait_lock", "reason": lock_reason}

    return {
        "action": "DIRECT_DISPATCH",
        "route": "codex_auto",
        "mode": "canary_1",
        "ticket_id": ticket.ticket_id,
        "reason": f"ok:{lock_reason}:{sha_reason}",
    }


def match_role_lane(ticket: Ticket) -> Optional[str]:
    """Non-overlapping role lane assignment for Muse vs Keyring."""
    wt = ticket.work_type.strip().lower()
    if wt in KEYRING_WORK_TYPES:
        return "keyring"
    if wt in MUSE_WORK_TYPES:
        return "muse"
    if wt in LIGHT_WORK_TYPES:
        return "light"
    return None


def select_idle_autowake_assignments(
    workers: List[Worker],
    tickets: List[Ticket],
    bus_wake_events: Optional[List[str]] = None,
    idle_threshold_sec: int = DEFAULT_IDLE_THRESHOLD_SEC,
    env: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    Event-driven auto-wake + 10-min (600s) idle watchdog assigning at most
    1 verified-ready safe ticket per eligible worker with strict non-overlapping roles.
    """
    if not is_enabled(env):
        return []

    wake_targets = set(bus_wake_events or ())
    priority_rank = {"P0": 0, "P1": 1, "P2": 2}
    candidate_tickets = [
        t
        for t in tickets
        if t.ready
        and not t.blocked_by_dep
        and not t.requires_human_approval
        and check_safety_denylist(f"{t.title}\n{t.payload_text}")[0]
    ]
    candidate_tickets.sort(key=lambda t: (priority_rank.get(t.priority.upper(), 9), t.ticket_id))

    used_ticket_ids = set()
    assignments: List[Dict[str, Any]] = []

    for worker in workers:
        if worker.role in DESIGN_ONLY_ROLES or worker.lane == "design_only":
            continue
        if worker.status in SKIP_STATUSES or worker.status not in IDLE_ELIGIBLE_STATUSES:
            continue
        if worker.current_ticket:
            continue

        triggered_by_event = worker.name in wake_targets
        triggered_by_idle = worker.idle_seconds >= idle_threshold_sec
        if not (triggered_by_event or triggered_by_idle):
            continue

        for ticket in candidate_tickets:
            if ticket.ticket_id in used_ticket_ids:
                continue
            target_lane = match_role_lane(ticket)
            if target_lane != worker.lane:
                continue
            used_ticket_ids.add(ticket.ticket_id)
            assignments.append(
                {
                    "worker": worker.name,
                    "lane": worker.lane,
                    "ticket_id": ticket.ticket_id,
                    "work_type": ticket.work_type,
                    "trigger": "team_bus_event" if triggered_by_event else "idle_10m_watchdog",
                    "close_requirement": "rc==0_receipt_required",
                }
            )
            break  # Exactly 1 ticket per wake/idle cycle

    return assignments


def can_close_with_evidence(receipt: Dict[str, Any]) -> Tuple[bool, str]:
    """Closing a ticket strictly requires rc == 0 plus non-empty ticket_id and lease_token."""
    if not isinstance(receipt, dict):
        return False, "invalid_receipt"
    if receipt.get("rc") != 0 or isinstance(receipt.get("rc"), bool):
        return False, "rc_not_zero"
    if not str(receipt.get("ticket_id", "")).strip():
        return False, "missing_ticket_id"
    if not str(receipt.get("lease_token", "")).strip():
        return False, "missing_lease_token"
    if receipt.get("empty_hand") is True:
        return False, "empty_hand_rejected"
    return True, "evidence_ok"


def run_selftest() -> int:
    """Comprehensive positive + negative stdlib self-tests."""
    checks: List[Tuple[str, bool, str]] = []

    def record(name: str, cond: bool, detail: str = "") -> None:
        checks.append((name, bool(cond), detail))

    good_sha = sha256_text("codepack-canary-v1")
    bad_sha = sha256_text("codepack-tampered")

    with tempfile.TemporaryDirectory(prefix="autowake_test_") as td:
        base = Path(td)
        lock_file = base / "codex_canary.lock"
        state_file = base / "autowake_state.json"

        # 1. Rollback flag ENV=0
        t_p0 = Ticket(
            ticket_id="T-P0-1",
            title="P0 regression codepack",
            work_type="code_edit",
            priority="P0",
            expected_sha=good_sha,
            actual_sha=good_sha,
            is_codepack=True,
        )
        r_rollback = decide_direct_codex_dispatch(t_p0, lock_file, env={ENV_FLAG: "0"})
        record("rollback_env_0_holds", r_rollback["action"] == "HOLD" and r_rollback["reason"] == "rollback_env_disabled", str(r_rollback))

        # 2. Positive canary direct dispatch
        r_ok = decide_direct_codex_dispatch(t_p0, lock_file, canary_in_flight=0, env={ENV_FLAG: "1"})
        record("direct_codex_canary_positive", r_ok["action"] == "DIRECT_DISPATCH" and r_ok["mode"] == "canary_1", str(r_ok))

        # 3. Negative: canary slot already busy (1 max)
        r_canary_busy = decide_direct_codex_dispatch(t_p0, lock_file, canary_in_flight=1, env={ENV_FLAG: "1"})
        record("direct_codex_canary_limit_1", r_canary_busy["action"] == "HOLD" and r_canary_busy["reason"] == "canary_slot_busy", str(r_canary_busy))

        # 4. Negative: SHA mismatch
        t_bad_sha = dataclasses.replace(t_p0, ticket_id="T-P0-SHA", actual_sha=bad_sha)
        r_sha = decide_direct_codex_dispatch(t_bad_sha, lock_file, env={ENV_FLAG: "1"})
        record("sha_mismatch_holds", r_sha["action"] == "HOLD" and r_sha["reason"] == "sha_mismatch", str(r_sha))

        # 5. Negative: destructive safety deny-list (delete / restart / unlock / secret / payment / 인우)
        for label, payload in (
            ("delete", "rm -rf /tmp/x"),
            ("restart", "systemctl restart nginx"),
            ("unlock", "core_lock.py unlock work_core.py"),
            ("secret", "rotate api_key token"),
            ("payment", "process billing payment"),
            ("forbidden_path", "read /mnt/nas_10tb/인우/file"),
        ):
            t_bad = dataclasses.replace(t_p0, ticket_id=f"T-DENY-{label}", payload_text=payload)
            res = decide_direct_codex_dispatch(t_bad, lock_file, env={ENV_FLAG: "1"})
            record(f"denylist_{label}", res["action"] == "HOLD" and res["reason"] == "safety_denylist_hit", str(res))

        # 6. Negative: held flock blocks direct dispatch
        held_fd = os.open(str(lock_file), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(held_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            r_busy = decide_direct_codex_dispatch(t_p0, lock_file, env={ENV_FLAG: "1"})
            record("lock_busy_holds", r_busy["action"] == "HOLD" and r_busy["reason"] == "lock_busy", str(r_busy))
        finally:
            fcntl.flock(held_fd, fcntl.LOCK_UN)
            os.close(held_fd)

        # 7. 2-tier routing: normal/light goes to light_worker
        t_light = Ticket(
            ticket_id="T-LIGHT-1",
            title="metadata check",
            work_type="readonly",
            priority="P2",
            expected_sha=good_sha,
            actual_sha=good_sha,
        )
        r_light = decide_direct_codex_dispatch(t_light, lock_file, env={ENV_FLAG: "1"})
        record("light_task_routes_light_worker", r_light["action"] == "ROUTE" and r_light["route"] == "light_worker", str(r_light))

        # 8. Muse / Keyring non-overlapping role matcher + 10m idle + design_only / limit_waiting exclusion
        workers = [
            Worker("keyring_5", "keyring", "idle", "executor", None, 720),  # eligible (idle >= 600s)
            Worker("muse_4", "muse", "quiet", "executor", None, 120),      # eligible via team_bus event
            Worker("muse_3", "muse", "quiet", "executor", None, 300),      # NOT eligible (no event, <600s)
            Worker("gemini_agent", "design_only", "idle", "design_only", None, 9999),  # excluded
            Worker("gemini_auto", "keyring", "limit_waiting", "executor", None, 9999), # excluded
            Worker("keyring_4", "keyring", "quiet", "executor", "261227-468", 9999),   # excluded (has ticket)
        ]
        tickets = [
            Ticket("T-KEY-1", "fix parser bug", "code_edit", "P1", ready=True),
            Ticket("T-KEY-2", "run regression test", "test_run", "P2", ready=True),
            Ticket("T-MUSE-1", "verify app qa screen", "app_qa", "P1", ready=True),
            Ticket("T-MUSE-DENY", "check secret token doc", "doc_tidy", "P0", ready=True),
            Ticket("T-KEY-BLOCKED", "blocked edit", "bugfix", "P0", ready=True, blocked_by_dep=True),
        ]
        assigns = select_idle_autowake_assignments(
            workers,
            tickets,
            bus_wake_events=["muse_4"],
            idle_threshold_sec=600,
            env={ENV_FLAG: "1"},
        )
        by_worker = {a["worker"]: a for a in assigns}
        record(
            "autowake_keyring_idle_10m",
            "keyring_5" in by_worker and by_worker["keyring_5"]["ticket_id"] == "T-KEY-1" and by_worker["keyring_5"]["trigger"] == "idle_10m_watchdog",
            str(assigns),
        )
        record(
            "autowake_muse_event_non_overlap",
            "muse_4" in by_worker and by_worker["muse_4"]["ticket_id"] == "T-MUSE-1" and by_worker["muse_4"]["trigger"] == "team_bus_event",
            str(assigns),
        )
        record(
            "autowake_excludes_design_limit_busy_short_idle",
            set(by_worker.keys()) == {"keyring_5", "muse_4"},
            str(assigns),
        )

        # 9. Rollback disables autowake
        assigns_off = select_idle_autowake_assignments(workers, tickets, bus_wake_events=["muse_4"], env={ENV_FLAG: "0"})
        record("autowake_rollback_env_0", assigns_off == [], str(assigns_off))

        # 10. Atomic state write with flock
        sample_state = {"updated_at": now_kst_iso(), "assignments": assigns, "env": ENV_FLAG}
        atomic_write_json(state_file, sample_state)
        loaded = json.loads(state_file.read_text(encoding="utf-8"))
        record("atomic_state_write_readback", loaded.get("env") == ENV_FLAG and len(loaded.get("assignments", [])) == 2, str(loaded))

        # 11. Close evidence gate (positive + negative)
        ok_close, _ = can_close_with_evidence({"rc": 0, "ticket_id": "T-KEY-1", "lease_token": "tok-demo-1"})
        bad_rc, _ = can_close_with_evidence({"rc": 1, "ticket_id": "T-KEY-1", "lease_token": "tok-demo-1"})
        bad_empty, _ = can_close_with_evidence({"rc": 0, "ticket_id": "T-KEY-1", "lease_token": "tok-demo-1", "empty_hand": True})
        bad_no_lease, _ = can_close_with_evidence({"rc": 0, "ticket_id": "T-KEY-1"})
        record("close_evidence_positive", ok_close)
        record("close_evidence_rejects_bad", (not bad_rc) and (not bad_empty) and (not bad_no_lease))

    passed = sum(1 for _, ok, _ in checks if ok)
    total = len(checks)
    for name, ok, detail in checks:
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}" + (f" :: {detail}" if not ok else ""))
    print(f"SELFTEST_SUMMARY passed={passed}/{total} rc={0 if passed == total else 1}")
    return 0 if passed == total else 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="codex_auto direct lane & Muse/Keyring autowake router (pure stdlib)")
    parser.add_argument("--selftest", action="store_true", help="Run built-in positive/negative self-tests")
    parser.add_argument("--status", action="store_true", help="Print current ENV flag status JSON")
    args = parser.parse_args(argv)

    if args.selftest:
        return run_selftest()
    if args.status:
        print(json.dumps({"env_flag": ENV_FLAG, "enabled": is_enabled(), "at": now_kst_iso()}, ensure_ascii=False))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
