#!/usr/bin/env python3
"""MAP10 unified typed event envelope, semantic-RC, and promotion gate (pure stdlib).

Default OFF (pipeline safety, 2026-12-28): set MAP10_ENVELOPE_GATE_V1=1 to enable,
MAP10_ENVELOPE_GATE_V1=0 (or unset) = fail-closed hold / pass-through rollback.
"""
import fcntl
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional


ALLOWED_SEMANTIC = {"PASS", "ISSUES_FOUND", "BLOCKED", "UNKNOWN"}
ALLOWED_STATES = {"CANDIDATE", "VERIFIED", "LIVE", "BLOCKED", "STALE", "RETIRED"}
DEFAULT_LEDGER = Path.home() / ".hermes/state/map10_envelope_ledger.json"
DEFAULT_LOCK = Path.home() / ".hermes/state/map10_envelope_ledger.lock"




def canonical_digest(payload: Dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()




def check_semantic_closure(
    native_rc: Any,
    semantic_status: str,
    stdout_text: str,
    expected_sha: Optional[str],
    actual_sha: Optional[str],
    actor_id: str,
    reviewer_id: Optional[str],
) -> Dict[str, Any]:
    """Fail-closed semantic closure check (blocks rc=0+ISSUES_FOUND, bool rc, self-approval, stale SHA)."""
    # DO_NOT_ENABLE_WITHOUT_APPROVAL: 차단 문 — 켜면 원장 의미검사·승격이 fail-closed 로 바뀌어 정상 작업까지 막힘
    if os.environ.get("MAP10_ENVELOPE_GATE_V1", "0") != "1":
        return {"ok": True, "reason": "flag_off_rollback"}
    if isinstance(native_rc, bool) or not isinstance(native_rc, int):
        return {"ok": False, "reason": "invalid_rc_type"}
    if native_rc != 0:
        return {"ok": False, "reason": f"exec_error_rc_{native_rc}"}
    sem = str(semantic_status or "UNKNOWN").upper()
    if sem not in ALLOWED_SEMANTIC or sem != "PASS":
        return {"ok": False, "reason": f"semantic_not_pass_{sem}"}
    if not (stdout_text or "").strip():
        return {"ok": False, "reason": "empty_output_unknown"}
    if "ISSUES_FOUND" in stdout_text:
        return {"ok": False, "reason": "issues_found_in_output"}
    if not expected_sha or not actual_sha or expected_sha != actual_sha:
        return {"ok": False, "reason": "stale_or_missing_sha"}
    if not reviewer_id or reviewer_id == actor_id:
        return {"ok": False, "reason": "missing_or_self_review"}
    return {"ok": True, "reason": "verified_semantic_pass"}




def can_promote_state(
    current_state: str,
    target_state: str,
    natural_cycles_passed: int,
    has_independent_verdict: bool,
    has_actual_consume_receipt: bool,
) -> Dict[str, Any]:
    """Guardrail preventing premature CANDIDATE -> LIVE promotion."""
    # DO_NOT_ENABLE_WITHOUT_APPROVAL: 차단 문 — 켜면 원장 의미검사·승격이 fail-closed 로 바뀌어 정상 작업까지 막힘
    if os.environ.get("MAP10_ENVELOPE_GATE_V1", "0") != "1":
        return {"allow": False, "reason": "flag_off_hold"}
    cur = str(current_state).upper()
    tgt = str(target_state).upper()
    if cur not in ALLOWED_STATES or tgt not in ALLOWED_STATES:
        return {"allow": False, "reason": "invalid_state"}
    if tgt == "VERIFIED":
        if not has_independent_verdict:
            return {"allow": False, "reason": "independent_verdict_required"}
        return {"allow": True, "reason": "ok_verified"}
    if tgt == "LIVE":
        if cur != "VERIFIED":
            return {"allow": False, "reason": "must_be_verified_first"}
        if int(natural_cycles_passed) < 2:
            return {"allow": False, "reason": "need_2_natural_cycles"}
        if not has_independent_verdict or not has_actual_consume_receipt:
            return {"allow": False, "reason": "missing_verdict_or_consume_receipt"}
        return {"allow": True, "reason": "ok_live"}
    return {"allow": True, "reason": f"ok_transition_{cur}_to_{tgt}"}




def record_idempotent_event(
    request_id: str,
    lease_epoch: int,
    event_body: Dict[str, Any],
    ledger_path: Path = DEFAULT_LEDGER,
    lock_path: Path = DEFAULT_LOCK,
) -> Dict[str, Any]:
    """Atomic flock-protected event receipt: replay returns existing, different digest returns CONFLICT."""
    digest = canonical_digest(event_body)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            state = {"events": {}}
            if ledger_path.exists():
                try:
                    state = json.loads(ledger_path.read_text(encoding="utf-8"))
                except Exception:
                    return {"status": "HOLD", "reason": "ledger_corrupt_fail_closed"}
            events = state.setdefault("events", {})
            existing = events.get(request_id)
            if existing:
                if int(lease_epoch) < int(existing.get("lease_epoch", 0)):
                    return {"status": "HOLD", "reason": "stale_lease_epoch"}
                if existing.get("digest") == digest:
                    return {"status": "REPLAY", "reason": "idempotent_hit", "receipt": existing}
                return {"status": "CONFLICT", "reason": "same_request_id_diff_digest"}


            rec = {"request_id": request_id, "lease_epoch": int(lease_epoch), "digest": digest}
            events[request_id] = rec
            fd, tmp = tempfile.mkstemp(dir=str(ledger_path.parent), prefix="map10_env.", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tf:
                    json.dump(state, tf, ensure_ascii=False, indent=2, sort_keys=True)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.replace(tmp, ledger_path)
            except Exception:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
            return {"status": "COMMITTED", "reason": "ok", "receipt": rec}
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)




def _selftest() -> int:
    _prev_selftest_env = os.environ.get("MAP10_ENVELOPE_GATE_V1")
    os.environ["MAP10_ENVELOPE_GATE_V1"] = "1"
    assert check_semantic_closure(0, "PASS", "OK", "aaa", "aaa", "w1", "r1")["ok"] is True
    assert check_semantic_closure(True, "PASS", "OK", "aaa", "aaa", "w1", "r1")["reason"] == "invalid_rc_type"
    assert check_semantic_closure(0, "PASS", "ISSUES_FOUND", "aaa", "aaa", "w1", "r1")["reason"] == "issues_found_in_output"
    assert check_semantic_closure(0, "PASS", "OK", "aaa", "bbb", "w1", "r1")["reason"] == "stale_or_missing_sha"
    assert check_semantic_closure(0, "PASS", "OK", "aaa", "aaa", "w1", "w1")["reason"] == "missing_or_self_review"
    assert can_promote_state("CANDIDATE", "LIVE", 2, True, True)["reason"] == "must_be_verified_first"
    assert can_promote_state("VERIFIED", "LIVE", 1, True, True)["reason"] == "need_2_natural_cycles"
    assert can_promote_state("VERIFIED", "LIVE", 2, True, True)["allow"] is True


    with tempfile.TemporaryDirectory() as td:
        lp = Path(td) / "ledger.json"
        lk = Path(td) / "ledger.lock"
        assert record_idempotent_event("req1", 2, {"a": 1}, lp, lk)["status"] == "COMMITTED"
        assert record_idempotent_event("req1", 2, {"a": 1}, lp, lk)["status"] == "REPLAY"
        assert record_idempotent_event("req1", 2, {"a": 2}, lp, lk)["status"] == "CONFLICT"
        assert record_idempotent_event("req1", 1, {"a": 1}, lp, lk)["reason"] == "stale_lease_epoch"
    if _prev_selftest_env is None:
        os.environ.pop("MAP10_ENVELOPE_GATE_V1", None)
    else:
        os.environ["MAP10_ENVELOPE_GATE_V1"] = _prev_selftest_env
    print("SELFTEST_OK map10_envelope_gate")
    return 0




if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    raise SystemExit("Usage: map10_envelope_gate.py --selftest")
