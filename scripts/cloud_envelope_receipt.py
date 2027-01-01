#!/usr/bin/env python3
"""Minimal 3-line envelope validator + idempotent flock receipt ledger.

Pure Python stdlib only. Zero daemons, zero DBs, zero network calls.
Rollback switch: CLOUD_ENVELOPE_V1=0 (instant pass-through, no ledger writes).

261228 N100 적용 확장(최소 델타): 코드팩 무인 컨베이어 도장용 READY_TO_PLUG 상태 1개 허용.
  - 원 설계 SHA-256 c4b7a591… 그대로 + format_status/상수/selftest 3곳만 추가.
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
from typing import Dict, List, Optional, Tuple

ALLOWED_KINDS = frozenset({"ASK", "REPLY", "CODEPACK", "PATCH"})
REQ_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
TERMINAL_APPLIED = "APPLIED(rc=0)"
TERMINAL_READY_TO_PLUG = "READY_TO_PLUG"
ALLOWED_STATUS_PREFIXES = ("RECEIVED", "APPLIED(rc=0)", "WAIT", "REJECTED", "READY_TO_PLUG")
PAYLOAD_SHA_RE = re.compile(r"^[0-9a-fA-F]{64}$")
COMMIT_SHA_RE = re.compile(r"^[0-9a-fA-F]{7,64}$")
APPLIED_EVIDENCE_KEYS = ("req_id", "payload_sha", "official_commit", "generation")

DEFAULT_LEDGER = Path.home() / ".hermes" / "state" / "cloud_comm_receipts.tsv"
ACTIVE_DROPBOX = "제미나이_함"
LEGACY_READONLY_BOXES = frozenset({"코덱스_함", "사내연락망_질문답변"})

KST = dt.timezone(dt.timedelta(hours=9))


def is_enabled() -> bool:
    return os.environ.get("CLOUD_ENVELOPE_V1", "1").strip() != "0"


def now_kst_iso() -> str:
    return dt.datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def _clean_field(value: str) -> str:
    return value.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()


def resolve_inbox_source(folder_name: str) -> str:
    """Logical routing shim without moving or deleting any Drive folders."""
    name = (folder_name or "").strip()
    if name == ACTIVE_DROPBOX:
        return "ACTIVE"
    if name in LEGACY_READONLY_BOXES:
        return "LEGACY_READONLY"
    return "UNKNOWN"


def _load_map10_gate():
    """261228 BUNDLE-C: 지연 import (기본 OFF — MAP10_ENVELOPE_GATE_V1=1 일 때만 호출)."""
    try:
        import map10_envelope_gate as _m10
        return _m10
    except Exception:
        _here = str(Path(__file__).resolve().parent)
        if _here not in sys.path:
            sys.path.insert(0, _here)
        import map10_envelope_gate as _m10
        return _m10


def verify_applied_evidence(evidence: Optional[Dict[str, object]],
                            req_id: str = "") -> Dict[str, object]:
    """261228 BUNDLE-C(22선 통신코어): APPLIED(rc=0) 기록 전 4요건 검증.

    요건: 요청 ID · payload SHA(64hex) · 공식 커밋 SHA(7~64hex) · 실행 세대(비어있지 않음).
    롤백: CLOUD_APPLIED_EVIDENCE_V1=0 → 종전처럼 증거 없이도 APPLIED 기록 허용.
    """
    if os.environ.get("CLOUD_APPLIED_EVIDENCE_V1", "1").strip() == "0":
        return {"ok": True, "reason": "applied_evidence_gate_off", "missing": []}
    if not isinstance(evidence, dict):
        return {"ok": False, "reason": "applied_evidence_missing",
                "missing": list(APPLIED_EVIDENCE_KEYS)}
    missing: List[str] = []
    ev_req = _clean_field(str(evidence.get("req_id") or ""))
    want_req = _clean_field(req_id)
    if (not ev_req or not REQ_ID_RE.match(ev_req) or ".." in ev_req
            or (want_req and ev_req != want_req)):
        missing.append("request_id")
    if not PAYLOAD_SHA_RE.match(_clean_field(str(evidence.get("payload_sha") or ""))):
        missing.append("payload_sha")
    if not COMMIT_SHA_RE.match(_clean_field(str(evidence.get("official_commit") or ""))):
        missing.append("official_commit")
    gen = _clean_field(str(evidence.get("generation") or ""))
    if not gen or len(gen) > 200:
        missing.append("generation")
    if missing:
        return {"ok": False,
                "reason": "applied_evidence_incomplete:" + ",".join(missing),
                "missing": missing}
    return {"ok": True, "reason": "applied_evidence_ok", "missing": []}


def parse_envelope(text: str) -> Dict[str, object]:
    """Parse and strictly validate the 3-line header (+ optional TARGET/ROLLBACK).

    Returns dict with keys:
      ok (bool), status ("GO"|"WAIT"|"REJECTED"), reason (str),
      req_id (str), base_sha (str), kind (str), target (str), rollback (str)
    """
    if not isinstance(text, str):
        return _reject("input_not_str")

    stripped = text.lstrip("\ufeff")
    raw_lines = [ln.rstrip("\r") for ln in stripped.splitlines()]
    non_empty = [ln.strip() for ln in raw_lines if ln.strip() != ""]

    if len(non_empty) < 3:
        return _reject("header_too_short")

    header: Dict[str, str] = {}
    required_order = ("REQ_ID", "BASE_SHA", "KIND")

    for idx, key in enumerate(required_order):
        line = non_empty[idx]
        prefix = f"{key}:"
        if not line.startswith(prefix):
            return _reject(f"missing_or_misplaced_{key.lower()}")
        header[key] = line[len(prefix):].strip()

    # Optional metadata lines directly after line 3
    for line in non_empty[3:6]:
        if line.startswith("TARGET:") and "TARGET" not in header:
            header["TARGET"] = line[len("TARGET:"):].strip()
        elif line.startswith("ROLLBACK:") and "ROLLBACK" not in header:
            header["ROLLBACK"] = line[len("ROLLBACK:"):].strip()
        else:
            break

    req_id = header["REQ_ID"]
    base_sha = header["BASE_SHA"]
    kind = header["KIND"].upper()

    if not req_id or ".." in req_id or not REQ_ID_RE.match(req_id):
        return _reject("invalid_req_id", req_id=req_id, base_sha=base_sha, kind=kind)

    if kind not in ALLOWED_KINDS:
        return _reject("invalid_kind", req_id=req_id, base_sha=base_sha, kind=kind)

    if base_sha == "UNVERIFIED":
        return {
            "ok": True,
            "status": "WAIT",
            "reason": "base_sha_unverified",
            "req_id": req_id,
            "base_sha": "UNVERIFIED",
            "kind": kind,
            "target": header.get("TARGET", ""),
            "rollback": header.get("ROLLBACK", ""),
        }

    if not SHA_RE.match(base_sha):
        return _reject("invalid_base_sha", req_id=req_id, base_sha=base_sha, kind=kind)

    return {
        "ok": True,
        "status": "GO",
        "reason": "envelope_valid",
        "req_id": req_id,
        "base_sha": base_sha.lower(),
        "kind": kind,
        "target": header.get("TARGET", ""),
        "rollback": header.get("ROLLBACK", ""),
    }


def _reject(
    reason: str,
    req_id: str = "",
    base_sha: str = "",
    kind: str = "",
) -> Dict[str, object]:
    return {
        "ok": False,
        "status": "REJECTED",
        "reason": reason,
        "req_id": _clean_field(req_id),
        "base_sha": _clean_field(base_sha),
        "kind": _clean_field(kind),
        "target": "",
        "rollback": "",
    }


def format_status(status: str, reason: str = "") -> str:
    st = _clean_field(status)
    rs = _clean_field(reason)
    if st == TERMINAL_APPLIED:
        return TERMINAL_APPLIED
    if st == TERMINAL_READY_TO_PLUG:
        return TERMINAL_READY_TO_PLUG
    if st == "RECEIVED":
        return "RECEIVED"
    if st in ("WAIT", "REJECTED"):
        return f"{st}({rs})" if rs else f"{st}(unspecified)"
    if st.startswith("WAIT(") or st.startswith("REJECTED("):
        return st
    raise ValueError(f"unsupported receipt status: {status}")


def _parse_ledger_lines(text: str) -> Tuple[List[str], Dict[str, int]]:
    lines = [ln for ln in text.splitlines() if ln.strip() != ""]
    index: Dict[str, int] = {}
    for i, ln in enumerate(lines):
        parts = ln.split("\t")
        if len(parts) >= 5:
            index[parts[1]] = i
    return lines, index


def consensus_on():
    return os.getenv("ASTRA_CROSS_PICKLE") == "1" and os.getenv("ENV") != "0"


def _save_lines(ledger_path, lines):
    payload = "\n".join(lines) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        dir=str(ledger_path.parent), prefix=".receipt_", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_fh:
            tmp_fh.write(payload)
            tmp_fh.flush()
            os.fsync(tmp_fh.fileno())
        os.replace(tmp_name, ledger_path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def patch_once(meta, check, install):
    """동일 TSV 잠금 안에서 의도 저장 → 단일 파일 교체 → 종결."""
    req, base = meta["req_id"], meta["base"]
    if (not consensus_on() or not is_enabled() or
            os.getenv("CLOUD_APPLIED_EVIDENCE_V1", "1").strip() == "0" or
            not verify_applied_evidence(meta, req)["ok"] or not REQ_ID_RE.fullmatch(req)
            or not PAYLOAD_SHA_RE.fullmatch(base) or base == meta["payload_sha"]):
        raise ValueError("invalid evidence or disabled")
    ledger = DEFAULT_LEDGER
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with open(str(ledger) + ".lock", "a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lines, index = _parse_ledger_lines(ledger.read_text("utf-8") if ledger.exists() else "")
        if len(lines) != len(index):
            raise ValueError("ambiguous ledger")
        resume = False
        applied = None
        for line in lines:
            _, rid, kind, oldbase, status, source, reason = line.split("\t")
            if source != "ASTRA1":
                if rid == req and (kind != "PATCH" or oldbase != base or status != "RECEIVED"):
                    raise ValueError("legacy conflict")
                continue
            old = json.loads(reason)
            if rid != old["req_id"] or oldbase != old["base"] or kind != "PATCH":
                raise ValueError("broken receipt")
            same = old["target"] == meta["target"]
            duplicate = same and old["payload_sha"] == meta["payload_sha"]
            if rid == req and not duplicate:
                raise ValueError("request conflict")
            if status == TERMINAL_APPLIED:
                if duplicate:
                    applied = rid
            elif status != "WAIT(ASTRA1)" or (same and old != meta):
                raise ValueError("pending conflict")
            elif same:
                resume = True

        if applied:
            return {"ok": True, "action": "NOOP", "req_id": applied}

        def persist(state):
            row = "\t".join([now_kst_iso(), req, "PATCH", base, state, "ASTRA1",
                             json.dumps(meta, sort_keys=True)])
            if req in index:
                lines[index[req]] = row
            else:
                index[req] = len(lines)
                lines.append(row)
            _save_lines(ledger, lines)
            dir_fd = os.open(ledger.parent, os.O_DIRECTORY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)

        check(resume)
        if not resume:
            persist("WAIT(ASTRA1)")
        install()
        persist(TERMINAL_APPLIED)
        return {"ok": True, "action": "APPLIED", "req_id": req}


def upsert_receipt(
    ledger_path: Path,
    req_id: str,
    kind: str,
    base_sha: str,
    status: str,
    source: str = ACTIVE_DROPBOX,
    reason: str = "",
    ts: Optional[str] = None,
    evidence: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    """Idempotent atomic flock-protected 1-line receipt ledger update.

    Invariant: an existing APPLIED(rc=0) entry is NEVER downgraded on replay.
    """
    if not is_enabled():
        return {
            "ok": True,
            "action": "DISABLED",
            "reason": "CLOUD_ENVELOPE_V1=0",
            "req_id": req_id,
            "kept_existing": False,
        }

    clean_req = _clean_field(req_id)
    if not REQ_ID_RE.match(clean_req) or ".." in clean_req:
        return {
            "ok": False,
            "action": "REJECTED",
            "reason": "invalid_req_id",
            "req_id": clean_req,
            "kept_existing": False,
        }

    clean_kind = _clean_field(kind).upper()
    if clean_kind not in ALLOWED_KINDS:
        return {
            "ok": False,
            "action": "REJECTED",
            "reason": "invalid_kind",
            "req_id": clean_req,
            "kept_existing": False,
        }

    # 261228 BUNDLE-C(22선 통신코어): APPLIED(rc=0) 는 4요건 증거를 모두 통과해야 기록한다.
    if _clean_field(status) == TERMINAL_APPLIED:
        _ev = verify_applied_evidence(evidence, clean_req)
        if not _ev.get("ok"):
            return {
                "ok": False,
                "action": "REJECTED",
                "reason": str(_ev.get("reason") or "applied_evidence_invalid"),
                "req_id": clean_req,
                "kept_existing": False,
                "missing": _ev.get("missing", []),
            }

    clean_sha = _clean_field(base_sha)
    if clean_sha != "UNVERIFIED":
        clean_sha = clean_sha.lower()
    # 261228 BUNDLE-C: MAP10 typed event envelope 얇은 연결(기본 OFF: MAP10_ENVELOPE_GATE_V1=1).
    #   같은 REQ_ID + 다른 payload(kind/base_sha) → CONFLICT/HOLD 차단, 같은 payload 재수신은 통과.
    # DO_NOT_ENABLE_WITHOUT_APPROVAL: 차단 문 — 켜면 수신 원장이 CONFLICT/HOLD 로 막혀 정상 수신까지 거부될 수 있음
    if os.environ.get("MAP10_ENVELOPE_GATE_V1", "0").strip() == "1":
        try:
            _m10 = _load_map10_gate()
            _m10_res = _m10.record_idempotent_event(
                clean_req, 0,
                {"req_id": clean_req, "kind": clean_kind, "base_sha": clean_sha},
            )
            if _m10_res.get("status") in ("CONFLICT", "HOLD"):
                return {
                    "ok": False,
                    "action": str(_m10_res.get("status")),
                    "reason": "map10_" + str(_m10_res.get("reason") or ""),
                    "req_id": clean_req,
                    "kept_existing": True,
                }
        except Exception:  # noqa: BLE001
            pass
    clean_source = _clean_field(source)
    if consensus_on() and clean_source == "ASTRA1":
        return {"ok": False, "action": "HOLD", "reason": "reserved_source"}
    clean_reason = _clean_field(reason)
    formatted_status = format_status(status, clean_reason)
    stamp = ts or now_kst_iso()

    ledger_path = Path(ledger_path)
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = ledger_path.with_suffix(ledger_path.suffix + ".lock")

    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            existing_text = (
                ledger_path.read_text(encoding="utf-8") if ledger_path.exists() else ""
            )
            lines, index = _parse_ledger_lines(existing_text)

            new_line = "\t".join(
                [stamp, clean_req, clean_kind, clean_sha, formatted_status, clean_source, clean_reason]
            )

            if clean_req in index:
                pos = index[clean_req]
                old_parts = lines[pos].split("\t")
                old_status = old_parts[4] if len(old_parts) >= 5 else ""

                if consensus_on() and old_parts[5:6] == ["ASTRA1"]:
                    return {"ok": False, "action": "HOLD", "reason": "reserved_receipt"}

                # Never downgrade a verified APPLIED(rc=0) entry on replay.
                if old_status == TERMINAL_APPLIED:
                    return {
                        "ok": True,
                        "action": "NOOP_KEEP_APPLIED",
                        "reason": "applied_terminal_immutable",
                        "req_id": clean_req,
                        "status": old_status,
                        "kept_existing": True,
                    }

                # Exact duplicate line -> idempotent no-op.
                if (
                    old_status == formatted_status
                    and len(old_parts) >= 4
                    and old_parts[3] == clean_sha
                ):
                    return {
                        "ok": True,
                        "action": "NOOP_DUPLICATE",
                        "reason": "already_recorded",
                        "req_id": clean_req,
                        "status": old_status,
                        "kept_existing": True,
                    }

                lines[pos] = new_line
                action = "UPDATED"
            else:
                lines.append(new_line)
                action = "APPENDED"

            _save_lines(ledger_path, lines)
            return {
                "ok": True,
                "action": action,
                "reason": clean_reason,
                "req_id": clean_req,
                "status": formatted_status,
                "kept_existing": False,
            }
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def process_file(
    file_path: Path,
    ledger_path: Path = DEFAULT_LEDGER,
    source_box: str = ACTIVE_DROPBOX,
) -> Dict[str, object]:
    """Read file, validate 3-line envelope, record 1-line receipt."""
    if not is_enabled():
        return {"ok": True, "status": "DISABLED", "reason": "CLOUD_ENVELOPE_V1=0"}

    route = resolve_inbox_source(source_box)
    text = Path(file_path).read_text(encoding="utf-8")
    parsed = parse_envelope(text)

    if not parsed["ok"]:
        return {
            "ok": False,
            "route": route,
            "envelope": parsed,
            "receipt": None,
        }

    target_status = "WAIT" if parsed["status"] == "WAIT" else "RECEIVED"
    receipt = upsert_receipt(
        ledger_path=ledger_path,
        req_id=str(parsed["req_id"]),
        kind=str(parsed["kind"]),
        base_sha=str(parsed["base_sha"]),
        status=target_status,
        source=f"{route}:{source_box}",
        reason=str(parsed["reason"]),
    )
    return {
        "ok": True,
        "route": route,
        "envelope": parsed,
        "receipt": receipt,
    }


def run_selftest() -> int:
    passed = 0
    failed = 0

    def check(name: str, cond: bool, detail: str = "") -> None:
        nonlocal passed, failed
        if cond:
            passed += 1
            print(f"[PASS] {name}")
        else:
            failed += 1
            print(f"[FAIL] {name} :: {detail}")

    # 1. Positive: valid CODEPACK with optional TARGET/ROLLBACK
    env_ok = parse_envelope(
        "REQ_ID: 261228-COMM-001\n"
        "BASE_SHA: ed642c80abcdef12\n"
        "KIND: CODEPACK\n"
        "TARGET: drive_box_0token_sync.sh\n"
        "ROLLBACK: CLOUD_ENVELOPE_V1=0\n\n"
        "본문 설명...\n"
    )
    check(
        "pos_valid_codepack",
        env_ok["ok"] is True
        and env_ok["status"] == "GO"
        and env_ok["target"] == "drive_box_0token_sync.sh"
        and env_ok["rollback"] == "CLOUD_ENVELOPE_V1=0",
        str(env_ok),
    )

    # 2. Positive (graceful WAIT): BASE_SHA=UNVERIFIED must NOT become fake GO
    env_wait = parse_envelope(
        "\ufeffREQ_ID: 261228-ASK-002\n"
        "BASE_SHA: UNVERIFIED\n"
        "KIND: ASK\n"
    )
    check(
        "pos_unverified_is_wait_not_go",
        env_wait["ok"] is True
        and env_wait["status"] == "WAIT"
        and env_wait["reason"] == "base_sha_unverified",
        str(env_wait),
    )

    # 3. Negative: missing REQ_ID
    env_bad1 = parse_envelope("BASE_SHA: UNVERIFIED\nKIND: ASK\nextra\n")
    check(
        "neg_missing_req_id",
        env_bad1["ok"] is False and env_bad1["status"] == "REJECTED",
        str(env_bad1),
    )

    # 4. Negative: path traversal in REQ_ID
    env_bad2 = parse_envelope("REQ_ID: ../evil\nBASE_SHA: UNVERIFIED\nKIND: PATCH\n")
    check(
        "neg_traversal_req_id",
        env_bad2["ok"] is False and env_bad2["reason"] == "invalid_req_id",
        str(env_bad2),
    )

    # 5. Negative: invalid KIND
    env_bad3 = parse_envelope("REQ_ID: 261228-BAD-003\nBASE_SHA: deadbeef\nKIND: EXEC\n")
    check(
        "neg_invalid_kind",
        env_bad3["ok"] is False and env_bad3["reason"] == "invalid_kind",
        str(env_bad3),
    )

    # 6. Negative: malformed BASE_SHA
    env_bad4 = parse_envelope("REQ_ID: 261228-BAD-004\nBASE_SHA: not-a-sha!\nKIND: PATCH\n")
    check(
        "neg_invalid_base_sha",
        env_bad4["ok"] is False and env_bad4["reason"] == "invalid_base_sha",
        str(env_bad4),
    )

    # 7. Compat routing shim
    check("pos_route_active", resolve_inbox_source("제미나이_함") == "ACTIVE")
    check("pos_route_legacy_codex", resolve_inbox_source("코덱스_함") == "LEGACY_READONLY")
    check(
        "pos_route_legacy_comm",
        resolve_inbox_source("사내연락망_질문답변") == "LEGACY_READONLY",
    )
    check("neg_route_unknown", resolve_inbox_source("임의폴더") == "UNKNOWN")

    # 8. Idempotent receipt ledger + no downgrade from APPLIED(rc=0)
    with tempfile.TemporaryDirectory() as td:
        ledger = Path(td) / "cloud_comm_receipts.tsv"
        r1 = upsert_receipt(ledger, "261228-T-1", "CODEPACK", "abcdef12", "RECEIVED")
        r2 = upsert_receipt(ledger, "261228-T-1", "CODEPACK", "abcdef12", "RECEIVED")
        _ev_ok = {
            "req_id": "261228-T-1",
            "payload_sha": "a" * 64,
            "official_commit": "deadbeef01",
            "generation": "lease_token:keyring_2:1234:abcd",
        }
        r_noev = upsert_receipt(ledger, "261228-T-1", "CODEPACK", "abcdef12", "APPLIED(rc=0)")
        r_part = upsert_receipt(ledger, "261228-T-1", "CODEPACK", "abcdef12", "APPLIED(rc=0)",
                                evidence={"req_id": "261228-T-1"})
        r3 = upsert_receipt(ledger, "261228-T-1", "CODEPACK", "abcdef12", "APPLIED(rc=0)",
                            evidence=_ev_ok)
        r4 = upsert_receipt(
            ledger, "261228-T-1", "CODEPACK", "abcdef12", "WAIT", reason="replay"
        )
        r5 = upsert_receipt(
            ledger, "261228-T-1", "CODEPACK", "abcdef12", "REJECTED", reason="stale"
        )
        lines = [ln for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]

        check("pos_ledger_append", r1["action"] == "APPENDED", str(r1))
        check("pos_ledger_dup_noop", r2["action"] == "NOOP_DUPLICATE", str(r2))
        check("neg_applied_requires_evidence",
              r_noev["ok"] is False and r_noev["action"] == "REJECTED"
              and "applied_evidence" in str(r_noev["reason"]), str(r_noev))
        check("neg_applied_requires_4keys",
              r_part["ok"] is False and "payload_sha" in str(r_part.get("missing")), str(r_part))
        check("pos_ledger_upgrade_applied", r3["action"] == "UPDATED", str(r3))
        check(
            "neg_no_downgrade_to_wait",
            r4["action"] == "NOOP_KEEP_APPLIED" and r4["kept_existing"] is True,
            str(r4),
        )
        check(
            "neg_no_downgrade_to_rejected",
            r5["action"] == "NOOP_KEEP_APPLIED" and r5["kept_existing"] is True,
            str(r5),
        )
        check("pos_ledger_single_line", len(lines) == 1 and "APPLIED(rc=0)" in lines[0], str(lines))

        # 9. Rollback flag CLOUD_ENVELOPE_V1=0
        old_flag = os.environ.get("CLOUD_ENVELOPE_V1")
        os.environ["CLOUD_ENVELOPE_V1"] = "0"
        try:
            r_off = upsert_receipt(ledger, "261228-OFF-1", "ASK", "UNVERIFIED", "RECEIVED")
            lines_after = [
                ln for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()
            ]
            check(
                "pos_rollback_env_zero",
                r_off["action"] == "DISABLED" and len(lines_after) == 1,
                str(r_off),
            )
        finally:
            if old_flag is None:
                os.environ.pop("CLOUD_ENVELOPE_V1", None)
            else:
                os.environ["CLOUD_ENVELOPE_V1"] = old_flag

        # BUNDLE-C: APPLIED 증거 계약 자체의 롤백 env
        old_ev_flag = os.environ.get("CLOUD_APPLIED_EVIDENCE_V1")
        os.environ["CLOUD_APPLIED_EVIDENCE_V1"] = "0"
        try:
            r_evoff = upsert_receipt(ledger, "261228-T-4", "CODEPACK", "abcdef12", "APPLIED(rc=0)")
            check("pos_applied_evidence_rollback_env_zero",
                  r_evoff["ok"] is True and r_evoff["status"] == "APPLIED(rc=0)", str(r_evoff))
        finally:
            if old_ev_flag is None:
                os.environ.pop("CLOUD_APPLIED_EVIDENCE_V1", None)
            else:
                os.environ["CLOUD_APPLIED_EVIDENCE_V1"] = old_ev_flag

        # BUNDLE-C: MAP10 얇은 연결 — 기본 OFF 에서는 호출 0, env=1 이면 CONFLICT 차단
        class _FakeM10:
            def __init__(self, status):
                self.status = status
                self.calls = []

            def record_idempotent_event(self, req_id, lease_epoch, body):
                self.calls.append((req_id, lease_epoch, body))
                return {"status": self.status, "reason": "test_" + self.status.lower()}

        old_m10_env = os.environ.get("MAP10_ENVELOPE_GATE_V1")
        old_loader = globals().get("_load_map10_gate")
        try:
            os.environ.pop("MAP10_ENVELOPE_GATE_V1", None)
            _fake0 = _FakeM10("CONFLICT")
            globals()["_load_map10_gate"] = lambda: _fake0
            r_offw = upsert_receipt(ledger, "261228-T-5", "CODEPACK", "abcdef12", "WAIT", reason="x")
            check("pos_map10_default_off_no_call",
                  _fake0.calls == [] and r_offw["ok"] is True, str((_fake0.calls, r_offw)))
            os.environ["MAP10_ENVELOPE_GATE_V1"] = "1"
            _fake1 = _FakeM10("CONFLICT")
            globals()["_load_map10_gate"] = lambda: _fake1
            r_cf = upsert_receipt(ledger, "261228-T-6", "CODEPACK", "abcdef12", "RECEIVED")
            check("neg_map10_conflict_blocks",
                  r_cf["ok"] is False and r_cf["action"] == "CONFLICT" and len(_fake1.calls) == 1,
                  str(r_cf))
            _fake2 = _FakeM10("COMMITTED")
            globals()["_load_map10_gate"] = lambda: _fake2
            r_okw = upsert_receipt(ledger, "261228-T-7", "CODEPACK", "abcdef12", "RECEIVED")
            check("pos_map10_committed_passes",
                  r_okw["ok"] is True and r_okw["action"] == "APPENDED", str(r_okw))
        finally:
            if old_m10_env is None:
                os.environ.pop("MAP10_ENVELOPE_GATE_V1", None)
            else:
                os.environ["MAP10_ENVELOPE_GATE_V1"] = old_m10_env
            if old_loader is not None:
                globals()["_load_map10_gate"] = old_loader

    # 10. 261228 컨베이어 도장: READY_TO_PLUG 상태 허용 + 중복 기록 noop
    with tempfile.TemporaryDirectory() as td:
        ledger = Path(td) / "cloud_comm_receipts.tsv"
        rp1 = upsert_receipt(ledger, "CODEPACK_T.12345678", "CODEPACK", "ab" * 32,
                             "READY_TO_PLUG", source="NAS:총괄_함", reason="ok")
        rp2 = upsert_receipt(ledger, "CODEPACK_T.12345678", "CODEPACK", "ab" * 32,
                             "READY_TO_PLUG", source="NAS:총괄_함", reason="ok")
        lines = [ln for ln in ledger.read_text(encoding="utf-8").splitlines() if ln.strip()]
        check("pos_ready_to_plug_stamp",
              rp1["action"] == "APPENDED" and rp1["status"] == "READY_TO_PLUG", str(rp1))
        check("pos_ready_to_plug_dup_noop", rp2["action"] == "NOOP_DUPLICATE", str(rp2))
        check("pos_ready_to_plug_single_line", len(lines) == 1 and "READY_TO_PLUG" in lines[0], str(lines))

    print(f"\nSELFTEST_SUMMARY: pass={passed} fail={failed} rc={0 if failed == 0 else 1}")
    return 0 if failed == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="3-line cloud envelope & receipt helper")
    parser.add_argument("--selftest", action="store_true", help="Run built-in test suite")
    parser.add_argument("--parse", type=str, help="Validate a single envelope file")
    parser.add_argument("--record", action="store_true", help="Record a receipt line")
    parser.add_argument("--file", type=str, help="Envelope file path for --record")
    parser.add_argument("--ledger", type=str, default=str(DEFAULT_LEDGER))
    parser.add_argument("--source", type=str, default=ACTIVE_DROPBOX)
    parser.add_argument("--status", type=str, default="RECEIVED")
    parser.add_argument("--reason", type=str, default="")
    args = parser.parse_args()

    if args.selftest:
        return run_selftest()

    if args.parse:
        res = parse_envelope(Path(args.parse).read_text(encoding="utf-8"))
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1

    if args.record:
        if not args.file:
            print(json.dumps({"ok": False, "reason": "missing_file"}))
            return 1
        res = process_file(Path(args.file), Path(args.ledger), args.source)
        if res["ok"] and args.status not in ("RECEIVED", "WAIT"):
            env = res["envelope"]
            res["receipt"] = upsert_receipt(
                ledger_path=Path(args.ledger),
                req_id=str(env["req_id"]),
                kind=str(env["kind"]),
                base_sha=str(env["base_sha"]),
                status=args.status,
                source=f"{res['route']}:{args.source}",
                reason=args.reason or str(env["reason"]),
            )
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1

    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
