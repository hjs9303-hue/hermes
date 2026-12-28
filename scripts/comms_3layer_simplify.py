#!/usr/bin/env python3
"""3-layer internal comms simplification helper (keep 1, shrink 2).


Pure Python stdlib only. Zero daemons, zero DBs, zero network calls, zero deletes.
Default OFF (pipeline safety, 2026-12-28): set COMMS_SIMPLIFY_V1=1 to enable.
Rollback switch: COMMS_SIMPLIFY_V1=0 (instant pass-through, zero state writes).


Roles:
  1) team_bus (keep canonical): emit_bus_event() — short notifications only,
     rejects lease/claim/decision verbs, deduplicates by (req_id, kind, target).
  2) HiveRing (shrink to 1 watchdog): watchdog_idle_only() — wakes strictly on
     >=10 min idle or stale heartbeat, prevents ping-pong storms via cooldown.
  3) HiveMind (shrink to read-only): lessons_readonly_query() — returns only
     verified_rc == 0 entries and blocks writes from chat.
"""
from __future__ import annotations


import argparse
import datetime as dt
import fcntl
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


KST = dt.timezone(dt.timedelta(hours=9))


ALLOWED_BUS_KINDS = frozenset({"START", "DONE", "FAIL", "CONFLICT", "WAKE", "ALERT"})
FORBIDDEN_BUS_KINDS = frozenset(
    {
        "CLAIM",
        "LEASE",
        "LOCK",
        "UNLOCK",
        "ACQUIRE",
        "RELEASE",
        "GRANT",
        "ASSIGN",
        "APPROVE",
        "DECIDE",
        "TAKEOVER",
    }
)
FORBIDDEN_BUS_VERB_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(claim|lease|acquire|takeover|assign|grant_lease|issue_decision|approve_ticket|"
    r"lock_acquire|lock_release)"
    r"(?![A-Za-z0-9_])"
    r"|(선점|임대\s*발급|작업권\s*발급|작업권\s*배정|결정\s*발급|강제\s*배정|승인\s*발급)",
    re.IGNORECASE,
)
REQ_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
ID_TOKEN_RE = re.compile(r"^[A-Za-z0-9#가-힣][A-Za-z0-9#._:/가-힣-]{0,95}$")


DEFAULT_STATE_DIR = Path.home() / ".hermes" / "state"
DEFAULT_BUS_DEDUP_FILE = DEFAULT_STATE_DIR / "comms_bus_dedup.json"
DEFAULT_WATCHDOG_STATE_FILE = DEFAULT_STATE_DIR / "comms_watchdog_state.json"
DEFAULT_IDLE_THRESHOLD_S = 600
DEFAULT_HEARTBEAT_THRESHOLD_S = 600
DEFAULT_COOLDOWN_S = 600
MAX_SUMMARY_LEN = 240




def is_enabled() -> bool:
    return os.environ.get("COMMS_SIMPLIFY_V1", "0").strip() != "0"




def now_kst_iso() -> str:
    return dt.datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")




def _clean_text(value: str) -> str:
    return " ".join(str(value or "").replace("\t", " ").split())




def _atomic_read_modify_write_json(
    path: Path,
    default_factory,
    updater,
) -> Tuple[object, object]:
    """Read-modify-write a JSON state file with flock(LOCK_EX) and os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            if path.exists():
                raw = path.read_text(encoding="utf-8").strip()
                data = json.loads(raw) if raw else default_factory()
            else:
                data = default_factory()
            new_data, result = updater(data)
            if new_data is not None:
                payload = json.dumps(new_data, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
                fd, tmp_name = tempfile.mkstemp(
                    dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
                )
                try:
                    with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
                        tmp_fh.write(payload)
                        tmp_fh.flush()
                        os.fsync(tmp_fh.fileno())
                    os.replace(tmp_name, path)
                except Exception:
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
                    raise
            return new_data, result
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)




def emit_bus_event(
    req_id: str,
    kind: str,
    sender: str,
    target: str,
    summary: str,
    dedup_path: Path = DEFAULT_BUS_DEDUP_FILE,
    now_epoch: Optional[float] = None,
    ttl_s: int = 3600,
) -> Dict[str, object]:
    """Validate and deduplicate a short team_bus event notification.


    Strictly forbids lease/claim/decision verbs on the bus.
    Idempotency key: (req_id, kind, target).
    """
    if not is_enabled():
        return {"ok": True, "action": "DISABLED", "reason": "COMMS_SIMPLIFY_V1=0"}


    clean_req = _clean_text(req_id)
    clean_kind = _clean_text(kind).upper()
    clean_sender = _clean_text(sender)
    clean_target = _clean_text(target)
    clean_summary = _clean_text(summary)


    if not clean_req or ".." in clean_req or not REQ_ID_RE.match(clean_req):
        return {"ok": False, "action": "REJECTED", "reason": "invalid_req_id"}


    if clean_kind in FORBIDDEN_BUS_KINDS:
        return {
            "ok": False,
            "action": "REJECTED",
            "reason": f"forbidden_bus_kind:{clean_kind}",
        }


    if clean_kind not in ALLOWED_BUS_KINDS:
        return {"ok": False, "action": "REJECTED", "reason": f"unsupported_bus_kind:{clean_kind}"}


    if not clean_sender or not ID_TOKEN_RE.match(clean_sender):
        return {"ok": False, "action": "REJECTED", "reason": "invalid_sender"}


    if not clean_target or not ID_TOKEN_RE.match(clean_target):
        return {"ok": False, "action": "REJECTED", "reason": "invalid_target"}


    if not clean_summary:
        return {"ok": False, "action": "REJECTED", "reason": "empty_summary"}


    if len(clean_summary) > MAX_SUMMARY_LEN:
        return {
            "ok": False,
            "action": "REJECTED",
            "reason": f"summary_too_long:{len(clean_summary)}>{MAX_SUMMARY_LEN}",
        }


    verb_hit = FORBIDDEN_BUS_VERB_RE.search(clean_summary)
    if verb_hit:
        return {
            "ok": False,
            "action": "REJECTED",
            "reason": f"forbidden_bus_verb:{verb_hit.group(0)}",
        }


    ts = float(now_epoch if now_epoch is not None else dt.datetime.now(KST).timestamp())
    idem_key = f"{clean_req}|{clean_kind}|{clean_target}"


    def _update(state: Dict[str, object]):
        if not isinstance(state, dict):
            state = {}
        entries = state.get("entries")
        if not isinstance(entries, dict):
            entries = {}
        active = {
            k: v
            for k, v in entries.items()
            if isinstance(v, (int, float)) and (ts - float(v)) < ttl_s
        }
        if idem_key in active:
            return None, {
                "ok": True,
                "action": "NOOP_DUPLICATE",
                "reason": "idempotency_key_seen",
                "idempotency_key": idem_key,
            }
        active[idem_key] = ts
        new_state = {"version": 1, "updated_at": now_kst_iso(), "entries": active}
        event = {
            "req_id": clean_req,
            "kind": clean_kind,
            "from": clean_sender,
            "to": clean_target,
            "summary": clean_summary,
            "at": now_kst_iso(),
            "idempotency_key": idem_key,
        }
        return new_state, {
            "ok": True,
            "action": "EMITTED",
            "reason": "bus_event_valid",
            "idempotency_key": idem_key,
            "event": event,
        }


    _, res = _atomic_read_modify_write_json(dedup_path, dict, _update)
    return res  # type: ignore[return-value]




def watchdog_idle_only(
    worker: str,
    ticket_id: str,
    idle_sec: float,
    heartbeat_age_sec: float,
    state_path: Path = DEFAULT_WATCHDOG_STATE_FILE,
    idle_threshold_s: float = DEFAULT_IDLE_THRESHOLD_S,
    heartbeat_threshold_s: float = DEFAULT_HEARTBEAT_THRESHOLD_S,
    cooldown_s: float = DEFAULT_COOLDOWN_S,
    now_epoch: Optional[float] = None,
) -> Dict[str, object]:
    """Single HiveRing function retained: wake strictly on >=10m idle or stale heartbeat.


    Suppresses repeated wakes inside cooldown_s to stop ping-pong storms.
    """
    if not is_enabled():
        return {"ok": True, "action": "DISABLED", "wake": False, "reason": "COMMS_SIMPLIFY_V1=0"}


    clean_worker = _clean_text(worker)
    clean_ticket = _clean_text(ticket_id) or "none"
    if not clean_worker or not ID_TOKEN_RE.match(clean_worker):
        return {"ok": False, "action": "REJECTED", "wake": False, "reason": "invalid_worker"}


    if idle_sec < 0 or heartbeat_age_sec < 0:
        return {"ok": False, "action": "REJECTED", "wake": False, "reason": "negative_duration"}


    is_idle = idle_sec >= idle_threshold_s
    is_stale_hb = heartbeat_age_sec >= heartbeat_threshold_s
    if not is_idle and not is_stale_hb:
        return {
            "ok": True,
            "action": "NOOP_HEALTHY",
            "wake": False,
            "reason": "below_idle_and_heartbeat_threshold",
        }


    trigger = "idle_and_stale_hb" if (is_idle and is_stale_hb) else ("idle" if is_idle else "stale_heartbeat")
    ts = float(now_epoch if now_epoch is not None else dt.datetime.now(KST).timestamp())
    watch_key = f"{clean_worker}|{clean_ticket}"


    def _update(state: Dict[str, object]):
        if not isinstance(state, dict):
            state = {}
        last_wakes = state.get("last_wakes")
        if not isinstance(last_wakes, dict):
            last_wakes = {}
        prev = last_wakes.get(watch_key)
        if isinstance(prev, (int, float)) and (ts - float(prev)) < cooldown_s:
            remaining = round(cooldown_s - (ts - float(prev)), 1)
            return None, {
                "ok": True,
                "action": "SUPPRESSED_COOLDOWN",
                "wake": False,
                "reason": f"cooldown_active:{remaining}s",
                "watch_key": watch_key,
            }
        last_wakes[watch_key] = ts
        new_state = {"version": 1, "updated_at": now_kst_iso(), "last_wakes": last_wakes}
        return new_state, {
            "ok": True,
            "action": "WAKE",
            "wake": True,
            "reason": trigger,
            "watch_key": watch_key,
            "worker": clean_worker,
            "ticket_id": clean_ticket,
        }


    _, res = _atomic_read_modify_write_json(state_path, dict, _update)
    return res  # type: ignore[return-value]




def reject_chat_write(source: str = "chat") -> Dict[str, object]:
    """Explicit write blocker for HiveMind read-only knowledge store."""
    return {
        "ok": False,
        "action": "REJECTED",
        "reason": f"readonly_knowledge_store_blocks_write:{_clean_text(source) or 'unknown'}",
    }




def lessons_readonly_query(
    records: Sequence[Dict[str, object]],
    query: str = "",
    tag: str = "",
    limit: int = 10,
    mode: str = "read",
) -> Dict[str, object]:
    """Shrink HiveMind to a read-only verified knowledge store (verified_rc == 0 only)."""
    if not is_enabled():
        return {"ok": True, "action": "DISABLED", "items": [], "reason": "COMMS_SIMPLIFY_V1=0"}


    if _clean_text(mode).lower() != "read":
        return {
            "ok": False,
            "action": "REJECTED",
            "items": [],
            "reason": "readonly_knowledge_store_blocks_write",
        }


    safe_limit = max(0, min(int(limit), 100))
    q_norm = _clean_text(query).lower()
    t_norm = _clean_text(tag).lower()


    matched: List[Dict[str, object]] = []
    skipped_unverified = 0


    for rec in records:
        if not isinstance(rec, dict):
            skipped_unverified += 1
            continue
        rc = rec.get("verified_rc")
        if type(rc) is not int or rc != 0:
            skipped_unverified += 1
            continue
        if t_norm:
            tags = [str(x).lower() for x in (rec.get("tags") or [])]
            if t_norm not in tags:
                continue
        if q_norm:
            haystack = " ".join(
                [
                    str(rec.get("title", "")),
                    str(rec.get("lesson", "")),
                    str(rec.get("req_id", "")),
                ]
            ).lower()
            if q_norm not in haystack:
                continue
        matched.append(
            {
                "req_id": str(rec.get("req_id", "")),
                "title": str(rec.get("title", "")),
                "lesson": str(rec.get("lesson", "")),
                "verified_rc": 0,
                "tags": list(rec.get("tags") or []),
            }
        )
        if len(matched) >= safe_limit:
            break


    return {
        "ok": True,
        "action": "READ_OK",
        "mode": "readonly",
        "count": len(matched),
        "skipped_unverified": skipped_unverified,
        "items": matched,
    }




def run_selftest() -> int:
    passed = 0
    failed = 0
    _prev_selftest_env = os.environ.get("COMMS_SIMPLIFY_V1")
    os.environ["COMMS_SIMPLIFY_V1"] = "1"


    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed, failed
        if cond:
            passed += 1
            print(f"[PASS] {name}")
        else:
            failed += 1
            print(f"[FAIL] {name} :: {detail}")


    with tempfile.TemporaryDirectory() as td:
        dedup_file = Path(td) / "bus_dedup.json"
        wd_file = Path(td) / "watchdog.json"


        r1 = emit_bus_event(
            "261228-COMM-001", "START", "keyring_2", "#총괄", "작업 시작 알림", dedup_file, now_epoch=1000.0
        )
        r2 = emit_bus_event(
            "261228-COMM-001", "START", "keyring_2", "#총괄", "중복 시작 알림", dedup_file, now_epoch=1010.0
        )
        r3 = emit_bus_event(
            "261228-COMM-001", "DONE", "keyring_2", "#총괄", "완료 알림 rc=0", dedup_file, now_epoch=1020.0
        )
        check("pos_bus_emit_start", r1["ok"] and r1["action"] == "EMITTED", str(r1))
        check("pos_bus_dedup_same_key", r2["ok"] and r2["action"] == "NOOP_DUPLICATE", str(r2))
        check("pos_bus_emit_different_kind", r3["ok"] and r3["action"] == "EMITTED", str(r3))


        b1 = emit_bus_event(
            "261228-COMM-002", "CLAIM", "muse", "#총괄", "티켓 가져감", dedup_file, now_epoch=1030.0
        )
        b2 = emit_bus_event(
            "261228-COMM-003", "START", "muse", "#총괄", "lease token issued", dedup_file, now_epoch=1030.0
        )
        b3 = emit_bus_event(
            "261228-COMM-004", "DONE", "muse", "#총괄", "작업권 발급 완료", dedup_file, now_epoch=1030.0
        )
        b4 = emit_bus_event(
            "261228-COMM-005", "DONE", "muse", "#총괄", "a" * (MAX_SUMMARY_LEN + 1), dedup_file, now_epoch=1030.0
        )
        b5 = emit_bus_event(
            "../evil", "START", "muse", "#총괄", "bad id", dedup_file, now_epoch=1030.0
        )
        check("neg_bus_reject_claim_kind", not b1["ok"] and "forbidden_bus_kind" in str(b1["reason"]), str(b1))
        check("neg_bus_reject_lease_verb", not b2["ok"] and "forbidden_bus_verb" in str(b2["reason"]), str(b2))
        check("neg_bus_reject_korean_verb", not b3["ok"] and "forbidden_bus_verb" in str(b3["reason"]), str(b3))
        check("neg_bus_reject_long_summary", not b4["ok"] and "summary_too_long" in str(b4["reason"]), str(b4))
        check("neg_bus_reject_traversal_req", not b5["ok"] and b5["reason"] == "invalid_req_id", str(b5))


        w0 = watchdog_idle_only("muse_2", "261227-372", idle_sec=120, heartbeat_age_sec=90, state_path=wd_file, now_epoch=2000.0)
        w1 = watchdog_idle_only("muse_2", "261227-372", idle_sec=600, heartbeat_age_sec=120, state_path=wd_file, now_epoch=2000.0)
        w2 = watchdog_idle_only("muse_2", "261227-372", idle_sec=650, heartbeat_age_sec=170, state_path=wd_file, now_epoch=2050.0)
        w3 = watchdog_idle_only("muse_2", "261227-372", idle_sec=1250, heartbeat_age_sec=770, state_path=wd_file, now_epoch=2650.0)
        w4 = watchdog_idle_only("keyring_3", "261227-469", idle_sec=10, heartbeat_age_sec=610, state_path=wd_file, now_epoch=2000.0)
        w_bad = watchdog_idle_only("keyring_3", "261227-469", idle_sec=-5, heartbeat_age_sec=10, state_path=wd_file, now_epoch=2000.0)
        check("pos_wd_healthy_noop", w0["action"] == "NOOP_HEALTHY" and w0["wake"] is False, str(w0))
        check("pos_wd_wake_10m_idle", w1["action"] == "WAKE" and w1["wake"] is True and w1["reason"] == "idle", str(w1))
        check("pos_wd_suppress_cooldown", w2["action"] == "SUPPRESSED_COOLDOWN" and w2["wake"] is False, str(w2))
        check("pos_wd_wake_after_cooldown", w3["action"] == "WAKE" and w3["wake"] is True, str(w3))
        check("pos_wd_wake_stale_hb", w4["action"] == "WAKE" and w4["reason"] == "stale_heartbeat", str(w4))
        check("neg_wd_negative_duration", not w_bad["ok"] and w_bad["reason"] == "negative_duration", str(w_bad))


        sample_lessons = [
            {"req_id": "L-001", "title": "team_bus 중복 차단", "lesson": "idempotency key 적용", "verified_rc": 0, "tags": ["bus"]},
            {"req_id": "L-002", "title": "미검증 실패", "lesson": "아직 실패", "verified_rc": 1, "tags": ["bus"]},
            {"req_id": "L-003", "title": "문자열 rc 차단", "lesson": "fake zero", "verified_rc": "0", "tags": ["bus"]},
            {"req_id": "L-004", "title": "불리언 False 차단", "lesson": "bool trap", "verified_rc": False, "tags": ["bus"]},
            {"req_id": "L-005", "title": "flock 원자 쓰기", "lesson": "tmp+fsync+replace", "verified_rc": 0, "tags": ["io"]},
        ]
        q_ok = lessons_readonly_query(sample_lessons, tag="bus", limit=10)
        q_kw = lessons_readonly_query(sample_lessons, query="fsync", limit=10)
        q_wr = lessons_readonly_query(sample_lessons, mode="write")
        q_rw = reject_chat_write("hivemind_chat")
        check(
            "pos_lessons_only_int_rc0",
            q_ok["ok"] and q_ok["count"] == 1 and q_ok["items"][0]["req_id"] == "L-001" and q_ok["skipped_unverified"] == 3,
            str(q_ok),
        )
        check("pos_lessons_keyword_filter", q_kw["count"] == 1 and q_kw["items"][0]["req_id"] == "L-005", str(q_kw))
        check("neg_lessons_block_write_mode", not q_wr["ok"] and "readonly" in str(q_wr["reason"]), str(q_wr))
        check("neg_lessons_block_chat_write", not q_rw["ok"] and "readonly" in str(q_rw["reason"]), str(q_rw))


        prev = os.environ.get("COMMS_SIMPLIFY_V1")
        os.environ["COMMS_SIMPLIFY_V1"] = "0"
        try:
            off_bus = emit_bus_event("261228-OFF-1", "START", "muse", "#총괄", "off test", dedup_file)
            off_wd = watchdog_idle_only("muse", "t1", idle_sec=9999, heartbeat_age_sec=9999, state_path=wd_file)
            off_ls = lessons_readonly_query(sample_lessons)
            check(
                "pos_rollback_env_zero",
                off_bus["action"] == "DISABLED" and off_wd["action"] == "DISABLED" and off_ls["action"] == "DISABLED",
                str((off_bus, off_wd, off_ls)),
            )
        finally:
            if prev is None:
                os.environ.pop("COMMS_SIMPLIFY_V1", None)
            else:
                os.environ["COMMS_SIMPLIFY_V1"] = prev


    if _prev_selftest_env is None:
        os.environ.pop("COMMS_SIMPLIFY_V1", None)
    else:
        os.environ["COMMS_SIMPLIFY_V1"] = _prev_selftest_env


    print(f"\nSELFTEST_SUMMARY: pass={passed} fail={failed} rc={0 if failed == 0 else 1}")
    return 0 if failed == 0 else 1




def main() -> int:
    parser = argparse.ArgumentParser(description="3-layer internal comms simplification helper")
    parser.add_argument("--selftest", action="store_true", help="Run built-in positive/negative tests")
    parser.add_argument("--emit", action="store_true", help="Validate and deduplicate a bus event")
    parser.add_argument("--req-id", default="")
    parser.add_argument("--kind", default="")
    parser.add_argument("--sender", default="")
    parser.add_argument("--target", default="")
    parser.add_argument("--summary", default="")
    parser.add_argument("--dedup-path", default=str(DEFAULT_BUS_DEDUP_FILE))
    parser.add_argument("--watchdog", action="store_true", help="Check >=10m idle/stale heartbeat")
    parser.add_argument("--worker", default="")
    parser.add_argument("--ticket-id", default="")
    parser.add_argument("--idle-sec", type=float, default=0.0)
    parser.add_argument("--heartbeat-age-sec", type=float, default=0.0)
    parser.add_argument("--watchdog-state", default=str(DEFAULT_WATCHDOG_STATE_FILE))
    parser.add_argument("--lessons", action="store_true", help="Read-only verified_rc==0 query")
    parser.add_argument("--lessons-file", default="")
    parser.add_argument("--query", default="")
    parser.add_argument("--tag", default="")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--mode", default="read")
    args = parser.parse_args()


    if args.selftest:
        return run_selftest()


    if args.emit:
        res = emit_bus_event(
            req_id=args.req_id,
            kind=args.kind,
            sender=args.sender,
            target=args.target,
            summary=args.summary,
            dedup_path=Path(args.dedup_path),
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1


    if args.watchdog:
        res = watchdog_idle_only(
            worker=args.worker,
            ticket_id=args.ticket_id,
            idle_sec=args.idle_sec,
            heartbeat_age_sec=args.heartbeat_age_sec,
            state_path=Path(args.watchdog_state),
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1


    if args.lessons:
        if not args.lessons_file:
            print(json.dumps({"ok": False, "action": "REJECTED", "reason": "missing_lessons_file"}))
            return 1
        data = json.loads(Path(args.lessons_file).read_text(encoding="utf-8"))
        records = data if isinstance(data, list) else data.get("items", [])
        res = lessons_readonly_query(records, query=args.query, tag=args.tag, limit=args.limit, mode=args.mode)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1


    parser.print_help()
    return 0




if __name__ == "__main__":
    sys.exit(main())
