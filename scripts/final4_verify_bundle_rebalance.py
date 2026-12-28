#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""final4_verify_bundle_rebalance.py — 50선 마지막 복합 4기능 (0원 · 순수 stdlib · 읽기 전용 기본).

기존 부품을 재사용해 얇게 얹은 4가지 판정/권고 함수 (새 시스템·새 데몬·새 타이머·새 DB 0):

  #26 cross_check_outcome(claim, evidence)
      실행자 주장("완료")과 독립 증거(실물 파일 SHA·크기·rc=0·테스트 영수증)를 교차 대조.
      불일치 → MISMATCH · 무증거/검증불가 → UNVERIFIED 로 차단(allow=False).
      재사용: exit_sha_guard.verify_receipt_file_shas / sha256_file + jobcard_chain_hook.build_chain_plan

  #33 plan_atomic_bundle_release(manifest)
      함께 바뀌어야 하는 관련 파일 묶음(manifest)이 전부 준비·SHA 통과일 때만 원자 출고 승인.
      하나라도 빠지거나 어긋나면 전체 HOLD (allow=False).
      재사용: exit_sha_guard.sha256_file + jobcard_chain_hook.build_chain_plan

  #46 estimate_batch_savings(commands, sample=False)
      단기 반복 CLI 명령 목록 → 1회 배치 세션 실행 계획 + 예상 기동비 절감 계산.
      안전한 읽기 전용 명령만 추천. 대상 명령 실행 0 (샘플 1회는 python3 -c pass 기동만 측정).
      재사용: timer_hub_core038.ITEMS/GROUPS (commands_from_timer_hub)

  #50 recommend_rebalance_plan(scorecard, queue_summary)
      autonomy_7day_scorecard.json + queue.db 요약에서 미달/병목 지표 TOP 1을 뽑아
      슬롯 우선순위 재배치안을 반환. 자동 변경 0(권고안만).
      재사용: shift_codex_day_router.evaluate_gates (무거운 관문 개방 여부)

롤백(1초): FINAL4_CONTRACT_V1=0 → 네 함수 모두 아무것도 막지/바꾸지 않고 rollback_flag_off 반환.
금지: delete 0 · move 0 · 새 데몬/타이머/DB 0 · 기존 파일 수정 0 · queue.db 읽기 전용(mode=ro).
CLI:
  python3 final4_verify_bundle_rebalance.py --selftest
  python3 final4_verify_bundle_rebalance.py --meta
  python3 final4_verify_bundle_rebalance.py cross-check --claim c.json --evidence e.json [--json]
  python3 final4_verify_bundle_rebalance.py bundle --manifest m.json [--json]
  python3 final4_verify_bundle_rebalance.py batch --commands cmds.json [--sample] [--json]
  python3 final4_verify_bundle_rebalance.py batch --from-timer-hub [--json]
  python3 final4_verify_bundle_rebalance.py rebalance [--scorecard PATH] [--queue-db PATH] [--json]
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

VERSION = "1.0.0"
ENV_FLAG = "FINAL4_CONTRACT_V1"
_FLAG_OFF_VALUES = {"0", "false", "off", "no", ""}

DEFAULT_SCORECARD = "/home/fred9303/.hermes/state/autonomy_7day_scorecard.json"
DEFAULT_QUEUE_DB = "/home/fred9303/.hermes/queue.db"

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

# ---- 기존 부품 재사용(무수정 import) ---------------------------------------
try:
    import exit_sha_guard as _exit_sha_guard  # type: ignore
except Exception as _exc:  # pragma: no cover
    _exit_sha_guard = None
    _EXIT_SHA_IMPORT_ERR = "%s:%s" % (type(_exc).__name__, _exc)

try:
    import jobcard_chain_hook as _jobcard  # type: ignore
except Exception as _exc:  # pragma: no cover
    _jobcard = None
    _JOBCARD_IMPORT_ERR = "%s:%s" % (type(_exc).__name__, _exc)

try:
    import shift_codex_day_router as _router  # type: ignore
except Exception as _exc:  # pragma: no cover
    _router = None
    _ROUTER_IMPORT_ERR = "%s:%s" % (type(_exc).__name__, _exc)

try:
    import timer_hub_core038 as _timer_hub  # type: ignore
except Exception as _exc:  # pragma: no cover
    _timer_hub = None
    _TIMER_HUB_IMPORT_ERR = "%s:%s" % (type(_exc).__name__, _exc)


# ---------------------------------------------------------------------------
# 공통 도우미
# ---------------------------------------------------------------------------

def _enabled() -> bool:
    raw = os.environ.get(ENV_FLAG, "1")
    return str(raw).strip().lower() not in _FLAG_OFF_VALUES


def _rollback(kind: str) -> Dict[str, Any]:
    """FINAL4_CONTRACT_V1=0 → 옛 동작 그대로(막지 않음·바꾸지 않음)."""
    return {
        "ok": True,
        "allow": True,
        "enabled": False,
        "read_only": True,
        "auto_change": False,
        "version": VERSION,
        "kind": kind,
        "verdict": "ROLLBACK",
        "decision": "ROLLBACK",
        "status": "ROLLBACK",
        "reasons": ["rollback_flag_off"],
        "reason": "rollback_flag_off",
        "note": "FINAL4_CONTRACT_V1=0 → %s 판정 비활성(옛 동작)" % kind,
    }


def _strict_int_zero(v: Any) -> bool:
    return type(v) is int and v == 0


def _norm_sha(v: Any) -> str:
    s = str(v or "").strip().lower()
    if s.startswith("sha256:"):
        s = s[7:]
    return s


def _is_hex64(s: str) -> bool:
    return len(s) == 64 and all(c in "0123456789abcdef" for c in s)


def _truthy(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v != 0
    return str(v).strip().lower() in {"1", "true", "yes", "y", "on", "ok", "ready", "prepared", "done"}


def _dedup(items: List[str]) -> List[str]:
    out: List[str] = []
    for it in items:
        if it not in out:
            out.append(it)
    return out


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _file_size(path: str) -> Optional[int]:
    try:
        return os.path.getsize(path)
    except OSError:
        return None


def _existing_sha(path: str) -> str:
    """exit_sha_guard.sha256_file 재사용(무수정)."""
    if _exit_sha_guard is not None:
        return _exit_sha_guard.sha256_file(path)
    try:
        ep = os.path.expanduser(str(path).strip())
        if not ep or not os.path.isfile(ep):
            return "missing"
        h = hashlib.sha256()
        with open(ep, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception as exc:  # noqa: BLE001
        return "error:" + type(exc).__name__


# ===========================================================================
# #26 cross_check_outcome — 결과 독립 대조기
# ===========================================================================

_DONE_VALUES = {
    "완료", "완료됨", "done", "complete", "completed", "success", "succeeded",
    "candidate_done", "candidate-done", "pass", "passed", "ok", "true",
}


def _claim_status(claim: Dict[str, Any]) -> str:
    for key in ("status", "claim", "outcome", "verdict", "state"):
        if key in claim and claim.get(key) is not None:
            return str(claim.get(key)).strip().lower()
    return ""


def _claim_ticket(d: Dict[str, Any]) -> str:
    for key in ("ticket", "ticket_id", "req_id", "id"):
        v = d.get(key)
        if v is not None and str(v).strip():
            return str(v).strip()
    return ""


def _extract_claim_artifacts(claim: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """claim의 산출물 목록을 {path: 기대sha or None}로 정규화."""
    out: Dict[str, Optional[str]] = {}
    for key in ("artifacts", "artifact_paths", "files", "target_files", "files_sha256"):
        if key not in claim:
            continue
        src = claim.get(key)
        if isinstance(src, dict):
            for k, v in src.items():
                p = str(k).strip()
                if p:
                    out.setdefault(p, _norm_sha(v) if v else None)
        elif isinstance(src, (list, tuple)):
            for it in src:
                if isinstance(it, str) and it.strip():
                    out.setdefault(it.strip(), None)
                elif isinstance(it, dict):
                    p = str(it.get("path") or it.get("file") or it.get("target") or "").strip()
                    if p:
                        sha = it.get("sha256") or it.get("sha") or it.get("hash")
                        out.setdefault(p, _norm_sha(sha) if sha else None)
        elif isinstance(src, str) and src.strip():
            out.setdefault(src.strip(), None)
    return out


def _extract_receipt(evidence: Dict[str, Any]) -> Dict[str, Any]:
    r = evidence.get("receipt")
    if isinstance(r, dict):
        return r
    if "verify" in evidence or "files_sha256" in evidence:
        return evidence
    return {}


def _extract_rc(evidence: Dict[str, Any], receipt: Dict[str, Any]) -> Tuple[Any, str, bool]:
    if "rc" in evidence and evidence.get("rc") is not None:
        return evidence.get("rc"), "evidence.rc", True
    verify = receipt.get("verify") if isinstance(receipt.get("verify"), dict) else {}
    if "rc" in verify and verify.get("rc") is not None:
        return verify.get("rc"), "receipt.verify.rc", True
    if "rc" in receipt and receipt.get("rc") is not None:
        return receipt.get("rc"), "receipt.rc", True
    return None, "", False


def _extract_input_sha(evidence: Dict[str, Any], receipt: Dict[str, Any]) -> Tuple[str, str]:
    for src_name, src in (("evidence", evidence), ("receipt", receipt)):
        if not isinstance(src, dict):
            continue
        for key in ("input_sha", "input_rev"):
            if src.get(key):
                return _norm_sha(src.get(key)), "%s.%s" % (src_name, key)
        verify = src.get("verify") if isinstance(src.get("verify"), dict) else {}
        for key in ("input_sha", "input_rev"):
            if verify.get(key):
                return _norm_sha(verify.get(key)), "%s.verify.%s" % (src_name, key)
    return "", ""


def _norm_tests(evidence: Dict[str, Any], receipt: Dict[str, Any]) -> List[Any]:
    for src in (evidence, receipt):
        if not isinstance(src, dict):
            continue
        for key in ("tests", "test_receipt", "test_receipts", "test_results"):
            if key in src and src.get(key) is not None:
                v = src.get(key)
                if isinstance(v, dict):
                    inner = v.get("receipts") or v.get("tests") or v.get("cases")
                    if isinstance(inner, list):
                        return inner
                    return [v]
                if isinstance(v, list):
                    return v
                return [v]
    return []


def _parse_tests(raw_tests: List[Any]) -> Dict[str, Any]:
    """테스트 영수증 목록 → {count, ok_count, bad, unverifiable, cases_zero, bad_rc, failed}."""
    out = {"count": len(raw_tests), "ok_count": 0, "bad": 0, "unverifiable": 0,
           "cases_zero": 0, "bad_rc": 0, "failed_positive": 0}
    for item in raw_tests:
        if not isinstance(item, dict):
            out["unverifiable"] += 1
            continue
        ok_val: Optional[bool] = None
        if "ok" in item:
            ov = item.get("ok")
            if isinstance(ov, bool):
                ok_val = ov
            elif str(ov).strip().lower() in {"1", "true", "yes", "pass", "passed", "ok"}:
                ok_val = True
            elif str(ov).strip().lower() in {"0", "false", "no", "fail", "failed"}:
                ok_val = False
        elif "status" in item:
            st = str(item.get("status")).strip().lower()
            if st in {"pass", "passed", "ok", "success"}:
                ok_val = True
            elif st in {"fail", "failed", "error"}:
                ok_val = False
        elif "rc" in item:
            ok_val = _strict_int_zero(item.get("rc"))
        elif "passed" in item and "failed" in item:
            try:
                ok_val = int(item.get("failed") or 0) == 0 and int(item.get("passed") or 0) > 0
            except (TypeError, ValueError):
                ok_val = None
        if "rc" in item and not _strict_int_zero(item.get("rc")):
            out["bad_rc"] += 1
            ok_val = False
        try:
            if int(item.get("failed") or 0) > 0:
                out["failed_positive"] += 1
                ok_val = False
        except (TypeError, ValueError):
            pass
        total = item.get("total", item.get("cases"))
        if total is not None:
            try:
                if int(total) <= 0:
                    out["cases_zero"] += 1
            except (TypeError, ValueError):
                pass
        if "passed" in item and "failed" in item:
            try:
                if int(item.get("passed") or 0) + int(item.get("failed") or 0) <= 0:
                    out["cases_zero"] += 1
            except (TypeError, ValueError):
                pass
        if ok_val is True:
            out["ok_count"] += 1
        elif ok_val is False:
            out["bad"] += 1
        else:
            out["unverifiable"] += 1
    return out


def cross_check_outcome(claim: Any, evidence: Any, *, now: str = "") -> Dict[str, Any]:
    """#26 결과 독립 대조기 — 주장(완료) ↔ 독립 증거(실물 SHA·크기·rc=0·테스트 영수증).

    반환 verdict:
      MATCH       주장과 독립 증거가 모두 일치(allow=True)
      MISMATCH    구체적 모순(파일 변경/누락/크기·rc·테스트 실패/티켓·증거 불일치) → 차단
      UNVERIFIED  독립 증거 없음/검증 불가 → 차단
      NO_CLAIM    완료 주장이 아님(검사 대상 아님, 통과)
      ROLLBACK    FINAL4_CONTRACT_V1=0
    """
    if not _enabled():
        return _rollback("cross_check_outcome")

    mismatch: List[str] = []
    unverified: List[str] = []

    if not isinstance(claim, dict) or not isinstance(evidence, dict):
        return {
            "ok": False, "allow": False, "verdict": "UNVERIFIED", "enabled": True,
            "read_only": True, "version": VERSION, "reasons": ["invalid_input"],
            "mismatches": [], "unverified": ["invalid_input"], "checks": {},
            "ticket": "", "note": "claim/evidence 는 dict 여야 함",
        }

    status = _claim_status(claim)
    ticket = _claim_ticket(claim) or _claim_ticket(evidence)
    base = {
        "enabled": True, "read_only": True, "version": VERSION, "ticket": ticket,
        "claim_status": status, "checked_at": now or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }

    if status not in _DONE_VALUES:
        return {**base, "ok": True, "allow": True, "verdict": "NO_CLAIM",
                "reasons": ["claim_not_done"], "mismatches": [], "unverified": [],
                "checks": {"claim_done": False}}

    if not ticket:
        unverified.append("missing_ticket")

    receipt = _extract_receipt(evidence)
    receipt_ticket = _claim_ticket(receipt) or _claim_ticket(receipt.get("verify") if isinstance(receipt.get("verify"), dict) else {})
    if ticket and receipt_ticket and ticket != receipt_ticket:
        mismatch.append("ticket_mismatch")

    # --- 1) 실물 파일 SHA (exit_sha_guard 재사용) ----------------------------
    sha_res: Dict[str, Any]
    expect: Dict[str, str] = {}
    if _exit_sha_guard is None:
        sha_res = {"ok": False, "reason": "exit_sha_guard_unavailable", "mismatches": [], "checked": 0, "source": ""}
        unverified.append("exit_sha_guard_unavailable")
    elif not receipt:
        sha_res = {"ok": False, "reason": "no_file_sha_evidence", "mismatches": ["<none>"], "checked": 0, "source": ""}
        unverified.append("no_file_sha_evidence")
    else:
        try:
            expect, sha_src = _exit_sha_guard.receipt_file_sha_evidence(receipt)
            sha_res = _exit_sha_guard.verify_receipt_file_shas(receipt)
        except Exception as exc:  # noqa: BLE001
            expect, sha_src = {}, ""
            sha_res = {"ok": False, "reason": "exit_sha_guard_error:" + type(exc).__name__,
                       "mismatches": [], "checked": 0, "source": ""}
        if sha_res.get("source") == "flag_off" or str(sha_res.get("reason", "")).startswith("flag_off"):
            unverified.append("exit_sha_guard_rollback")
        elif sha_res.get("ok"):
            if int(sha_res.get("checked") or 0) <= 0:
                unverified.append("no_file_sha_evidence")
        else:
            ms = [str(m) for m in (sha_res.get("mismatches") or [])]
            if sha_res.get("reason") == "no_file_sha_evidence":
                unverified.append("no_file_sha_evidence")
            else:
                changed = [m for m in ms if m.startswith("CHANGED:")]
                missing = [m for m in ms if m.startswith("MISSING:")]
                other = [m for m in ms if not m.startswith(("CHANGED:", "MISSING:"))]
                if changed:
                    mismatch.append("sha_mismatch_after_verify")
                if missing:
                    mismatch.append("evidenced_file_missing")
                if other:
                    unverified.append("sha_unverifiable")

    # --- 2) 실물 크기 대조 ----------------------------------------------------
    size_checked = 0
    size_mismatches: List[str] = []
    size_expect: Dict[str, Any] = {}
    for src in (claim.get("sizes"), evidence.get("sizes"),
                (receipt.get("verify") or {}).get("target_sizes") if isinstance(receipt.get("verify"), dict) else None,
                receipt.get("files_size"), receipt.get("sizes")):
        if isinstance(src, dict):
            for k, v in src.items():
                if k not in size_expect:
                    size_expect[str(k)] = v
    norm_expect = {os.path.normpath(os.path.expanduser(k)): v for k, v in expect.items()}
    norm_size = {os.path.normpath(os.path.expanduser(str(k))): v for k, v in size_expect.items()}
    for raw_path in norm_expect:
        if not os.path.isfile(raw_path):
            continue  # 누락은 SHA 단계에서 이미 차단
        actual_size = _file_size(raw_path)
        if actual_size is None:
            continue
        size_checked += 1
        if actual_size <= 0:
            size_mismatches.append("zero_size_artifact:" + raw_path)
        if raw_path in norm_size:
            try:
                if int(norm_size[raw_path]) != actual_size:
                    size_mismatches.append("size_mismatch:%s:%s!=%s" % (raw_path, norm_size[raw_path], actual_size))
            except (TypeError, ValueError):
                size_mismatches.append("size_unparseable:" + raw_path)
    if any(m.startswith("zero_size_artifact") for m in size_mismatches):
        mismatch.append("zero_size_artifact")
    if any(m.startswith("size_mismatch") for m in size_mismatches):
        mismatch.append("size_mismatch")
    if any(m.startswith("size_unparseable") for m in size_mismatches):
        unverified.append("size_unparseable")

    # --- 3) 주장 산출물 ↔ 영수증 증거 범위 대조 -----------------------------
    claim_artifacts = _extract_claim_artifacts(claim)
    for raw_p, claimed_sha in claim_artifacts.items():
        np = os.path.normpath(os.path.expanduser(raw_p))
        if norm_expect and np not in norm_expect:
            mismatch.append("artifact_not_evidenced")
        if claimed_sha and np in norm_expect and _norm_sha(claimed_sha) != _norm_sha(norm_expect[np]):
            mismatch.append("claim_sha_mismatch")

    # --- 4) 독립 rc=0 (엄격한 int 0) -----------------------------------------
    rc_val, rc_source, rc_found = _extract_rc(evidence, receipt)
    if not rc_found:
        unverified.append("missing_rc")
    elif not _strict_int_zero(rc_val):
        mismatch.append("rc_not_zero")

    # --- 5) 테스트 영수증 -----------------------------------------------------
    raw_tests = _norm_tests(evidence, receipt)
    tstat = _parse_tests(raw_tests)
    if tstat["count"] == 0:
        unverified.append("missing_test_receipt")
    else:
        if tstat["bad"] > 0:
            mismatch.append("test_receipt_not_ok")
        if tstat["bad_rc"] > 0:
            mismatch.append("test_rc_not_zero")
        if tstat["failed_positive"] > 0:
            mismatch.append("test_failed")
        if tstat["cases_zero"] > 0:
            unverified.append("no_test_cases")
        if tstat["unverifiable"] > 0 and tstat["ok_count"] == 0 and tstat["bad"] == 0:
            unverified.append("test_receipt_unverifiable")
        if tstat["ok_count"] == 0 and tstat["bad"] == 0 and tstat["unverifiable"] == 0:
            unverified.append("missing_test_receipt")

    # --- 6) jobcard_chain_hook.build_chain_plan 재사용 ------------------------
    chain: Dict[str, Any] = {"ok": False, "blocked_reasons": ["jobcard_unavailable"]}
    claim_input_sha = _norm_sha(claim.get("input_sha") or claim.get("input_rev"))
    ev_input_sha, ev_input_src = _extract_input_sha(evidence, receipt)
    if _jobcard is None:
        unverified.append("jobcard_chain_unavailable")
    else:
        artifacts_for_chain = [v for v in norm_expect.values() if v] or sorted(claim_artifacts.keys())
        card = _jobcard.make_card(
            ticket,
            claim_input_sha,
            downstream_tickets=claim.get("downstream_tickets") or claim.get("next_tickets"),
            title=str(claim.get("title") or ""),
            artifact_sha=sorted(claim_artifacts.keys()) or None,
        )
        verify_for_chain = {
            "req_id": ticket,
            "input_sha": ev_input_sha,
            "verify_rc": rc_val,
            "artifact_sha": artifacts_for_chain,
        }
        try:
            chain = _jobcard.build_chain_plan(card, verify_for_chain, now=now)
        except Exception as exc:  # noqa: BLE001
            chain = {"ok": False, "blocked_reasons": ["jobcard_error:" + type(exc).__name__]}
            unverified.append("jobcard_chain_error")
        if not chain.get("ok"):
            for reason in chain.get("blocked_reasons") or []:
                if reason == "verify_rc_not_zero":
                    if rc_found:  # rc 자체가 없으면 missing_rc 로 이미 UNVERIFIED
                        mismatch.append("chain_verify_rc_not_zero")
                elif reason in ("input_sha_mismatch", "req_id_mismatch"):
                    mismatch.append("chain_" + reason)
                elif reason == "rollback_flag_off":
                    unverified.append("jobcard_chain_rollback")
                else:
                    unverified.append("chain_" + str(reason))

    reasons = _dedup(mismatch + unverified)
    if mismatch:
        verdict = "MISMATCH"
    elif unverified:
        verdict = "UNVERIFIED"
    else:
        verdict = "MATCH"
    allow = verdict == "MATCH"

    checks = {
        "claim_done": True,
        "ticket_match": (None if not receipt_ticket else ticket == receipt_ticket),
        "sha": sha_res,
        "sha_evidence_source": sha_res.get("source", ""),
        "size_checked": size_checked,
        "size_mismatches": size_mismatches,
        "rc": {"found": rc_found, "value": rc_val if rc_found else None, "source": rc_source,
               "strict_zero": bool(rc_found and _strict_int_zero(rc_val))},
        "tests": tstat,
        "chain_ok": bool(chain.get("ok")),
        "chain_blocked": chain.get("blocked_reasons") or [],
        "input_sha": {"claim": claim_input_sha, "evidence": ev_input_sha, "evidence_source": ev_input_src},
    }
    return {
        **base,
        "ok": allow,
        "allow": allow,
        "verdict": verdict,
        "reasons": reasons,
        "mismatches": _dedup(mismatch),
        "unverified": _dedup(unverified),
        "checks": checks,
        "chain_actions": len(chain.get("actions") or []) if chain.get("ok") else 0,
    }


# ===========================================================================
# #33 plan_atomic_bundle_release — 변경 묶음 동시 출고
# ===========================================================================

_SHA_KEYS = ("expected_sha", "prepared_sha", "new_sha", "target_sha", "after_sha", "sha256", "sha")
_OLD_SHA_KEYS = ("before_sha", "old_sha", "current_sha", "previous_sha")
_SIZE_KEYS = ("expected_size", "size", "bytes", "size_bytes")
_PREP_KEYS = ("prepared", "ready", "staged")


def _norm_manifest(manifest: Any) -> Tuple[str, List[Dict[str, Any]], List[str]]:
    bundle_id = ""
    downstream: List[str] = []
    raw: Any = []
    if isinstance(manifest, list):
        raw = manifest
    elif isinstance(manifest, dict):
        bundle_id = str(manifest.get("bundle_id") or manifest.get("id") or manifest.get("ticket")
                       or manifest.get("req_id") or "").strip()
        ds = manifest.get("downstream_tickets") or manifest.get("next_tickets") or []
        if isinstance(ds, (list, tuple)):
            downstream = [str(x) for x in ds if str(x).strip()]
        for key in ("files", "entries", "bundle", "items", "manifests"):
            if manifest.get(key) is not None:
                raw = manifest.get(key)
                break
    entries: List[Dict[str, Any]] = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            p = str(k).strip()
            if isinstance(v, dict):
                e = dict(v)
                e.setdefault("path", p)
                entries.append(e)
            else:
                entries.append({"path": p, "expected_sha": v})
    elif isinstance(raw, (list, tuple)):
        for it in raw:
            if isinstance(it, str) and it.strip():
                entries.append({"path": it.strip()})
            elif isinstance(it, dict):
                e = dict(it)
                p = e.get("path") or e.get("file") or e.get("target")
                e["path"] = str(p).strip() if p else ""
                entries.append(e)
    return bundle_id, entries, downstream


def _entry_expected_sha(e: Dict[str, Any]) -> str:
    for k in _SHA_KEYS:
        if k in e and e.get(k) is not None:
            return _norm_sha(e.get(k))
    return ""


def _entry_old_sha(e: Dict[str, Any]) -> Optional[str]:
    for k in _OLD_SHA_KEYS:
        if k in e and e.get(k) is not None:
            return _norm_sha(e.get(k))
    return None


def _entry_expected_size(e: Dict[str, Any]) -> Optional[int]:
    for k in _SIZE_KEYS:
        if k in e and e.get(k) is not None:
            try:
                return int(e.get(k))
            except (TypeError, ValueError):
                return None
    return None


def plan_atomic_bundle_release(manifest: Any, *, now: str = "") -> Dict[str, Any]:
    """#33 변경 묶음 동시 출고 — manifest 전부 준비·SHA 통과 시에만 ALLOW, 1개라도 어긋나면 전체 HOLD."""
    if not _enabled():
        return _rollback("plan_atomic_bundle_release")

    bundle_id, entries, downstream = _norm_manifest(manifest)
    if not entries:
        return {
            "ok": False, "allow": False, "decision": "HOLD", "bundle_id": bundle_id,
            "enabled": True, "read_only": True, "version": VERSION, "total": 0, "ok_count": 0,
            "files": [], "blocked": [{"path": "", "reasons": ["empty_manifest"]}],
            "reasons": ["empty_manifest"], "halt_reason": "empty_manifest",
            "manifest_sha": "", "atomic_plan": {"all_or_nothing": True, "steps": []},
            "chain_ok": False, "checked_at": now or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        }

    seen: Dict[str, int] = {}
    file_results: List[Dict[str, Any]] = []
    blocked_entries: List[Dict[str, Any]] = []
    canon: List[Dict[str, str]] = []

    for idx, e in enumerate(entries):
        path = str(e.get("path") or "").strip()
        exp_sha = _entry_expected_sha(e)
        old_sha = _entry_old_sha(e)
        exp_size = _entry_expected_size(e)
        prep_val: Optional[Any] = None
        for k in _PREP_KEYS:
            if k in e:
                prep_val = e.get(k)
                break
        check_path = str(e.get("staged_path") or e.get("source_path") or path).strip()
        entry_reasons: List[str] = []
        detail: Dict[str, Any] = {"index": idx, "path": path, "expected_sha": exp_sha,
                                  "check_path": check_path, "status": "OK"}

        if not path:
            entry_reasons.append("missing_path")
        elif not os.path.isabs(os.path.expanduser(path)):
            entry_reasons.append("relative_path")
        else:
            norm_p = os.path.normpath(os.path.expanduser(path))
            if norm_p in seen:
                entry_reasons.append("duplicate_path")
            seen[norm_p] = idx

        if prep_val is not None and not _truthy(prep_val):
            entry_reasons.append("not_prepared")

        if not exp_sha:
            entry_reasons.append("missing_expected_sha")
        elif not _is_hex64(exp_sha):
            entry_reasons.append("invalid_sha")

        actual_sha = ""
        actual_size: Optional[int] = None
        if path and check_path:
            actual_sha = _existing_sha(check_path)
            if actual_sha == "missing":
                entry_reasons.append("missing_file" if check_path == path else "missing_staged_file")
            elif actual_sha == "too_large":
                entry_reasons.append("too_large")
            elif str(actual_sha).startswith("error:"):
                entry_reasons.append("read_error")
            else:
                actual_size = _file_size(check_path)
                if actual_size is not None and actual_size <= 0:
                    entry_reasons.append("empty_file")
                if exp_sha and _is_hex64(exp_sha) and actual_sha != exp_sha:
                    entry_reasons.append("sha_mismatch")
                if exp_size is not None and actual_size is not None and actual_size != exp_size:
                    entry_reasons.append("size_mismatch")
                if old_sha is not None:
                    tgt_path = os.path.normpath(os.path.expanduser(path))
                    tgt_sha = actual_sha if tgt_path == os.path.normpath(os.path.expanduser(check_path)) else _existing_sha(tgt_path)
                    if tgt_sha != old_sha:
                        entry_reasons.append("drift")

        detail["actual_sha"] = actual_sha
        detail["actual_size"] = actual_size
        detail["prepared"] = None if prep_val is None else _truthy(prep_val)
        entry_reasons = _dedup(entry_reasons)
        if entry_reasons:
            detail["status"] = "BLOCKED"
            detail["reasons"] = entry_reasons
            blocked_entries.append({"path": path, "reasons": entry_reasons})
        file_results.append(detail)
        canon.append({"path": path, "expected_sha": exp_sha})

    canon_payload = json.dumps({"bundle_id": bundle_id, "files": sorted(canon, key=lambda x: (x["path"], x["expected_sha"]))},
                               ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    manifest_sha = _sha256_text(canon_payload)
    if not bundle_id:
        bundle_id = "bundle-" + manifest_sha[:12]

    all_files_ok = len(blocked_entries) == 0
    artifacts = [f["expected_sha"] for f in file_results if f.get("expected_sha")] or [f["path"] for f in file_results]

    # --- jobcard_chain_hook.build_chain_plan 재사용: 묶음 승인 도장 ----------
    chain: Dict[str, Any] = {"ok": False, "blocked_reasons": ["jobcard_unavailable"]}
    if _jobcard is not None:
        card = _jobcard.make_card(
            bundle_id,
            manifest_sha,
            downstream_tickets=downstream,
            title="atomic bundle release: " + bundle_id,
            artifact_sha=artifacts,
        )
        verify_for_chain = {
            "req_id": bundle_id,
            "input_sha": manifest_sha,
            "verify_rc": 0 if all_files_ok else 1,
            "artifact_sha": artifacts,
        }
        try:
            chain = _jobcard.build_chain_plan(card, verify_for_chain, now=now)
        except Exception as exc:  # noqa: BLE001
            chain = {"ok": False, "blocked_reasons": ["jobcard_error:" + type(exc).__name__]}

    chain_ok = bool(chain.get("ok"))
    reasons: List[str] = []
    if blocked_entries:
        reasons.append("bundle_file_blocked")
        for b in blocked_entries:
            for r in b["reasons"]:
                reasons.append(r)
    if not chain_ok:
        for r in chain.get("blocked_reasons") or []:
            reasons.append("chain_" + str(r))
    reasons = _dedup(reasons)
    allow = bool(all_files_ok and chain_ok)
    decision = "ALLOW" if allow else "HOLD"

    steps = []
    for i, f in enumerate(file_results, 1):
        e = entries[f["index"]]
        steps.append({
            "step": i,
            "action": "replace_all_or_nothing",
            "target": f["path"],
            "staged_path": f["check_path"],
            "expected_sha": f["expected_sha"],
            "actual_sha": f.get("actual_sha", ""),
        })

    return {
        "ok": allow,
        "allow": allow,
        "decision": decision,
        "bundle_id": bundle_id,
        "enabled": True,
        "read_only": True,
        "version": VERSION,
        "checked_at": now or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "manifest_sha": manifest_sha,
        "total": len(file_results),
        "ok_count": len(file_results) - len(blocked_entries),
        "files": file_results,
        "blocked": blocked_entries,
        "reasons": reasons,
        "halt_reason": reasons[0] if reasons else "",
        "chain_ok": chain_ok,
        "chain_blocked": chain.get("blocked_reasons") or [],
        "atomic_plan": {
            "all_or_nothing": True,
            "executed": False,
            "steps": steps,
            "note": "승인 계획만 반환 — 파일 쓰기/이동/삭제 0",
        },
    }


# ===========================================================================
# #46 estimate_batch_savings — CPU 기동비 절감
# ===========================================================================

DEFAULT_STARTUP_MS: Dict[str, float] = {"python": 150.0, "bash": 4.0, "node": 80.0, "other": 3.0}
_MAX_REPEAT = 1_000_000

_MUTATING_FLAG_RE = re.compile(
    r"(?i)(?:^|\s)(--apply|--fix|--write|--force|--commit|--push|--delete|--clean|--reset|"
    r"--enable|--disable|--purge|--remove|--save|--install|--heal|--overwrite|--truncate|--drop|"
    r"--out(?:=|\s)|-o)(?:\s|=|$)"
)
_MUTATING_BIN_RE = re.compile(
    r"(?i)(?:^|[\s;|&(/])(rm|mv|cp|chmod|chown|kill|pkill|reboot|shutdown|truncate|dd|mkfs|"
    r"systemctl|apt|apt-get|pip|pip3|npm|yarn|tee|curl|wget)(?:\s|$)"
)
_REDIRECT_RE = re.compile(r"(?:^|[^-\w])>{1,2}")
_READONLY_FLAG_RE = re.compile(
    r"(?i)(?:^|\s)(--scan|--check|--verify|--list|--status|--report|--dry-run|--json|--print-rule|"
    r"--meta|--explain|--diagnose|--selftest|--score|--summary|--audit|--stat|--stats|--preview|"
    r"--count|--top|--inspect|--probe)(?:\s|=|$)"
)
_READONLY_NAME_RE = re.compile(
    r"(?i)[\w./-]*(guard|check|verify|scan|status|report|lint|audit|watchdog|watch|diag|doctor|"
    r"probe|snapshot|inspect|summary|health|monitor|preflight|preview|stats?)[\w./-]*\.(?:py|sh)\b"
)


def _split_cmd(cmd: Any) -> List[str]:
    if isinstance(cmd, (list, tuple)):
        return [str(x) for x in cmd]
    s = str(cmd or "").strip()
    if not s:
        return []
    try:
        return shlex.split(s)
    except ValueError:
        return s.split()


def _resolve_family(argv: List[str]) -> Tuple[str, str]:
    """명령 목록에서 인터프리터 계열(python/bash/node/other)과 실행 이름을 찾는다."""
    if not argv:
        return "other", ""
    toks = list(argv)
    i = 0
    while i < len(toks):
        b = os.path.basename(str(toks[i]))
        if b == "env" or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=.*", str(toks[i])):
            i += 1
            continue
        break
    while i < len(toks) and os.path.basename(str(toks[i])) == "flock":
        j = i + 1
        while j < len(toks) and str(toks[j]).startswith("-"):
            if str(toks[j]) in ("-w", "--timeout", "-E") and j + 1 < len(toks):
                j += 2
            else:
                j += 1
        j += 1  # lock path
        while j < len(toks) and (os.path.basename(str(toks[j])) == "env"
                                 or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=.*", str(toks[j]))):
            j += 1
        i = j
    if i >= len(toks):
        return "other", ""
    base = os.path.basename(str(toks[i])).lower()
    if base.startswith(("python", "pypy")):
        return "python", base
    if base in ("bash", "sh", "zsh", "dash", "ksh"):
        return "bash", base
    if base in ("node", "nodejs", "deno", "bun"):
        return "node", base
    return "other", base


def _classify_read_only(cmd_text: str, explicit: Optional[bool]) -> Tuple[bool, str]:
    """안전한 읽기 전용 명령만 True. fail-closed(표시 없으면 unsafe)."""
    if explicit is True:
        return True, "explicit_read_only"
    if explicit is False:
        return False, "explicit_not_read_only"
    if _REDIRECT_RE.search(cmd_text):
        return False, "redirect_or_write_operator"
    m = _MUTATING_FLAG_RE.search(cmd_text)
    if m:
        return False, "mutating_flag:" + m.group(1)
    m = _MUTATING_BIN_RE.search(cmd_text)
    if m:
        return False, "mutating_binary:" + m.group(1)
    m = _READONLY_FLAG_RE.search(cmd_text)
    if m:
        return True, "readonly_flag:" + m.group(1)
    m = _READONLY_NAME_RE.search(cmd_text)
    if m:
        return True, "readonly_script_name"
    return False, "no_readonly_marker"


def measure_startup_sample(family: str = "python") -> Dict[str, Any]:
    """샘플 1회 — 대상 명령이 아니라 빈 인터프리터 기동만 측정(안전)."""
    import subprocess
    if family == "python":
        cmd = [sys.executable, "-c", "pass"]
    elif family == "bash":
        cmd = ["/bin/bash", "-c", "true"]
    else:
        return {"family": family, "measured_ms": 0.0, "rc": 2, "error": "unsupported_sample_family"}
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        rc = p.returncode
    except Exception as exc:  # noqa: BLE001
        return {"family": family, "measured_ms": 0.0, "rc": 1, "error": type(exc).__name__}
    ms = (time.perf_counter() - t0) * 1000.0
    return {"family": family, "cmd": "%s -c pass" % os.path.basename(cmd[0]),
            "measured_ms": round(ms, 1), "rc": rc, "runs": 1}


def estimate_batch_savings(commands: Any, *, sample: bool = False) -> Dict[str, Any]:
    """#46 CPU 기동비 절감 — 단기 반복 CLI 목록 → 1회 배치 세션 계획·기동비 절감(대상 실행 0)."""
    if not _enabled():
        return _rollback("estimate_batch_savings")

    if isinstance(commands, dict) and "commands" in commands:
        commands = commands.get("commands")
    if not isinstance(commands, (list, tuple)) or len(commands) == 0:
        return {
            "ok": False, "enabled": True, "read_only": True, "dry_run": True, "version": VERSION,
            "total_commands": 0, "total_invocations": 0, "safe_commands": 0,
            "separate_startup_ms": 0.0, "batched_startup_ms": 0.0, "saved_startup_ms": 0.0,
            "saved_pct": 0.0, "recommended": [], "excluded": [], "batch_sessions": [],
            "executed_target_commands": 0, "reasons": ["empty_command_list"],
        }

    warnings: List[str] = []
    parsed: List[Dict[str, Any]] = []
    for idx, item in enumerate(commands):
        if isinstance(item, str):
            cmd_val: Any = item
            repeat_raw: Any = 1
            explicit: Optional[bool] = None
            unit_override: Any = None
            name = ""
        elif isinstance(item, dict):
            cmd_val = item.get("cmd", item.get("argv", item.get("command", "")))
            repeat_raw = item.get("repeat", item.get("count", item.get("runs_per_day", 1)))
            if "read_only" in item:
                explicit = item.get("read_only")
            elif "readonly" in item:
                explicit = item.get("readonly")
            elif "safe" in item:
                explicit = item.get("safe")
            else:
                explicit = None
            unit_override = item.get("startup_ms")
            name = str(item.get("name") or "")
        else:
            warnings.append("invalid_item:%d" % idx)
            continue
        argv = _split_cmd(cmd_val)
        if not argv:
            warnings.append("empty_command:%d" % idx)
            continue
        cmd_text = " ".join(str(x) for x in argv) if isinstance(cmd_val, (list, tuple)) else str(cmd_val).strip()
        try:
            repeat = int(repeat_raw)
        except (TypeError, ValueError):
            repeat = 1
            warnings.append("repeat_unparseable:%d→1" % idx)
        if repeat < 1:
            warnings.append("repeat_lt1:%d→1" % idx)
            repeat = 1
        if repeat > _MAX_REPEAT:
            warnings.append("repeat_capped:%d→%d" % (idx, _MAX_REPEAT))
            repeat = _MAX_REPEAT
        family, exe = _resolve_family(argv)
        unit = DEFAULT_STARTUP_MS.get(family, DEFAULT_STARTUP_MS["other"])
        if unit_override is not None:
            try:
                u = float(unit_override)
                if u > 0:
                    unit = u
            except (TypeError, ValueError):
                pass
        safe, ro_reason = _classify_read_only(cmd_text, explicit)
        parsed.append({
            "index": idx, "name": name, "cmd": cmd_text, "argv": argv, "family": family,
            "executable": exe, "repeat": repeat, "unit_startup_ms": round(unit, 1),
            "safe": safe, "readonly_reason": ro_reason,
        })

    if not parsed:
        return {
            "ok": False, "enabled": True, "read_only": True, "dry_run": True, "version": VERSION,
            "total_commands": 0, "total_invocations": 0, "safe_commands": 0,
            "separate_startup_ms": 0.0, "batched_startup_ms": 0.0, "saved_startup_ms": 0.0,
            "saved_pct": 0.0, "recommended": [], "excluded": [], "batch_sessions": [],
            "executed_target_commands": 0, "reasons": _dedup(["no_valid_commands"] + warnings),
            "warnings": warnings,
        }

    safe_items = [p for p in parsed if p["safe"]]
    excluded = [{"index": p["index"], "cmd": p["cmd"], "reason": p["readonly_reason"]}
                for p in parsed if not p["safe"]]

    fam_stats: Dict[str, Dict[str, Any]] = {}
    total_inv = sum(p["repeat"] for p in safe_items)
    separate_ms = sum(p["repeat"] * p["unit_startup_ms"] for p in safe_items)

    for p in safe_items:
        fam = p["family"]
        st = fam_stats.setdefault(fam, {
            "family": fam, "session_id": "batch-session-%s-1" % fam,
            "batch_startup_ms": p["unit_startup_ms"],
            "separate_startup_ms": 0.0, "invocations": 0, "steps": [],
        })
        st["separate_startup_ms"] += p["repeat"] * p["unit_startup_ms"]
        st["invocations"] += p["repeat"]
        st["steps"].append({
            "step": len(st["steps"]) + 1, "cmd": p["cmd"], "name": p["name"],
            "repeat": p["repeat"], "est_startup_ms_each": p["unit_startup_ms"],
        })

    batch_sessions: List[Dict[str, Any]] = []
    batched_ms = 0.0
    for fam in sorted(fam_stats):
        st = fam_stats[fam]
        b = float(st["batch_startup_ms"])
        # 명령이 1회뿐이면 세션 1개도 기동 1회 → 절감 0(음수 금지)
        saved = max(0.0, float(st["separate_startup_ms"]) - b)
        batched_ms += b
        batch_sessions.append({
            "session_id": st["session_id"],
            "family": fam,
            "mode": "single_session_reuse",
            "invocations": st["invocations"],
            "est_batch_startup_ms": round(b, 1),
            "est_separate_startup_ms": round(st["separate_startup_ms"], 1),
            "est_saved_startup_ms": round(saved, 1),
            "steps": st["steps"],
        })

    saved_ms = max(0.0, separate_ms - batched_ms)
    saved_pct = round(saved_ms / separate_ms * 100.0, 1) if separate_ms > 0 else 0.0

    reasons: List[str] = []
    if not safe_items:
        reasons.append("no_safe_commands")
    if saved_ms <= 0:
        reasons.append("no_startup_savings")

    result: Dict[str, Any] = {
        "ok": True,
        "enabled": True,
        "read_only": True,
        "dry_run": True,
        "version": VERSION,
        "total_commands": len(parsed),
        "total_invocations": total_inv,
        "safe_commands": len(safe_items),
        "excluded_commands": len(excluded),
        "separate_startup_ms": round(separate_ms, 1),
        "batched_startup_ms": round(batched_ms, 1),
        "saved_startup_ms": round(saved_ms, 1),
        "saved_pct": saved_pct,
        "default_startup_ms": dict(DEFAULT_STARTUP_MS),
        "recommended": [{"name": p["name"], "cmd": p["cmd"], "family": p["family"],
                         "repeat": p["repeat"], "est_startup_ms_each": p["unit_startup_ms"],
                         "readonly_reason": p["readonly_reason"]} for p in safe_items],
        "excluded": excluded,
        "batch_sessions": batch_sessions,
        "executed_target_commands": 0,
        "reasons": _dedup(reasons + warnings),
        "warnings": warnings,
        "note": "기동비 절감만 계산(명령 실행 시간 제외) · 추천은 읽기 전용 명령만 · 실제 실행 0",
    }

    if sample:
        sv = measure_startup_sample("python")
        default_ms = DEFAULT_STARTUP_MS["python"]
        measured = float(sv.get("measured_ms") or 0.0)
        ratio = (measured / default_ms) if measured > 0 else 0.0
        result["sample_verification"] = {
            **sv,
            "default_ms": default_ms,
            "ratio": round(ratio, 2),
            "within_tolerance": bool(sv.get("rc") == 0 and 0.03 <= ratio <= 10.0),
            "target_commands_executed": 0,
            "note": "python3 -c pass 기동 1회만 실측(대상 명령 실행 아님) · 부하 높으면 수백 ms까지 가능",
        }
    return result


def commands_from_timer_hub() -> List[Dict[str, Any]]:
    """timer_hub_core038.ITEMS/GROUPS 재사용 — 반복 CLI 명령과 하루 실행 횟수."""
    if _timer_hub is None:
        return []
    groups = getattr(_timer_hub, "GROUPS", {}) or {}
    items = getattr(_timer_hub, "ITEMS", {}) or {}
    cadence_sec = {"3m": 180, "15m": 900, "1h": 3600, "daily": 86400}
    out: List[Dict[str, Any]] = []
    seen: set = set()
    for group, names in groups.items():
        sec = cadence_sec.get(str(group), 3600)
        for name in names or []:
            if name in seen:
                continue
            cfg = items.get(name)
            if not isinstance(cfg, dict) or "cmd" not in cfg:
                continue
            seen.add(name)
            try:
                throttle = int(cfg.get("throttle", 0) or 0)
            except (TypeError, ValueError):
                throttle = 0
            interval = max(sec, throttle)
            per_day = max(1, 86400 // max(1, interval))
            cmd = cfg.get("cmd")
            if isinstance(cmd, (list, tuple)):
                cmd_val: Any = [str(x) for x in cmd]
            else:
                cmd_val = str(cmd)
            out.append({"name": name, "group": group, "cmd": cmd_val, "repeat": per_day})
    return out


# ===========================================================================
# #50 recommend_rebalance_plan — 공장 병목 자동 재배치 (권고안만)
# ===========================================================================

def load_scorecard(path: str = DEFAULT_SCORECARD) -> Tuple[Optional[Dict[str, Any]], str]:
    try:
        with open(os.path.expanduser(path), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return None, "scorecard_not_dict"
        return data, ""
    except FileNotFoundError:
        return None, "scorecard_missing"
    except Exception as exc:  # noqa: BLE001
        return None, "scorecard_unreadable:" + type(exc).__name__


def summarize_queue_db(path: str = DEFAULT_QUEUE_DB) -> Dict[str, Any]:
    """queue.db 요약 — 읽기 전용(mode=ro + PRAGMA query_only=ON), 쓰기 0."""
    base: Dict[str, Any] = {"available": False, "read_only": True, "path": str(path),
                            "status_counts": {}, "total": 0, "waiting": 0, "in_progress": 0,
                            "hold": 0, "done": 0, "proposed": 0, "cancelled": 0,
                            "active_by_priority": {}, "waiting_by_priority": {},
                            "in_progress_by_owner": {}, "shared_pool_in_progress": 0}
    p = os.path.expanduser(str(path))
    if not os.path.isfile(p):
        base["error"] = "queue_db_missing"
        return base
    con = None
    try:
        uri = "file:%s?mode=ro" % quote(p, safe="/")
        con = sqlite3.connect(uri, uri=True, timeout=2.0)
        con.execute("PRAGMA query_only=ON")
        cur = con.cursor()
        cur.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status")
        counts = {str(r[0]): int(r[1]) for r in cur.fetchall() if r and r[0] is not None}
        base["status_counts"] = counts
        base["total"] = sum(counts.values())
        base["waiting"] = counts.get("대기", 0)
        base["in_progress"] = counts.get("진행중", 0)
        base["hold"] = counts.get("보류", 0)
        base["done"] = counts.get("완료", 0)
        base["proposed"] = counts.get("제안함", 0)
        base["cancelled"] = counts.get("취소", 0)
        cur.execute("SELECT priority, COUNT(*) FROM tickets WHERE status IN ('대기','진행중') GROUP BY priority ORDER BY COUNT(*) DESC")
        base["active_by_priority"] = {str(r[0] if r[0] is not None else ""): int(r[1]) for r in cur.fetchall()}
        cur.execute("SELECT priority, COUNT(*) FROM tickets WHERE status='대기' GROUP BY priority ORDER BY COUNT(*) DESC")
        base["waiting_by_priority"] = {str(r[0] if r[0] is not None else ""): int(r[1]) for r in cur.fetchall()}
        cur.execute("SELECT COALESCE(owner,''), COUNT(*) FROM tickets WHERE status='진행중' GROUP BY owner ORDER BY COUNT(*) DESC LIMIT 12")
        owners = {str(r[0] if r[0] is not None else ""): int(r[1]) for r in cur.fetchall()}
        base["in_progress_by_owner"] = owners
        base["shared_pool_in_progress"] = int(owners.get("any", 0) + owners.get("", 0))
        base["available"] = True
        base["error"] = ""
    except sqlite3.Error as exc:
        base["error"] = "sqlite_error:" + type(exc).__name__ + ":" + str(exc)[:120]
    except Exception as exc:  # noqa: BLE001
        base["error"] = "queue_db_error:" + type(exc).__name__
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:  # noqa: BLE001
                pass
    return base


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def _gap_ratio(cur: float, tgt: float, op: str) -> float:
    if op in (">=", ">"):
        if cur >= tgt:
            return 0.0
        return min(1.0, abs(tgt - cur) / max(abs(tgt), 1e-9)) if tgt != 0 else 1.0
    if op in ("<=", "<"):
        if cur <= tgt:
            return 0.0
        return min(1.0, abs(cur - tgt) / max(abs(tgt), 1e-9)) if tgt != 0 else 1.0
    if op == "==":
        if cur == tgt:
            return 0.0
        if tgt == 0:
            return 1.0
        return min(1.0, abs(cur - tgt) / max(abs(tgt), 1e-9))
    # op 불명: 수치가 목표에서 얼마나 떨어졌는지 보수적으로
    if tgt == 0:
        return 1.0 if cur != 0 else 0.0
    return min(1.0, abs(cur - tgt) / max(abs(tgt), 1e-9))


def _criterion_volume(key: str, scorecard: Dict[str, Any], cur: float, tgt: float) -> Tuple[float, float, str]:
    metrics = scorecard.get("metrics") or {}
    consistency = metrics.get("consistency") or {}
    am = metrics.get("autonomy_maintenance") or {}
    lock = am.get("board_lock") or {}
    ops = am.get("ops_state") or {}
    runs = max(int(consistency.get("runs") or 0), 1)
    if "strict" in key:
        failed = int(consistency.get("failed") or 0)
        return float(failed), float(runs), "consistency.failed %d / runs %d" % (failed, runs)
    if "ops" in key:
        alerts = int(ops.get("alerts_total") or 0)
        return float(alerts), float(runs), "ops_state.alerts_total %d / runs %d" % (alerts, runs)
    if "lock" in key:
        events = max(int(lock.get("events_24h") or 0), 1)
        wait_max_s = _num(lock.get("wait_ms_max")) / 1000.0
        affected = 1.0 if wait_max_s > tgt else 0.0
        return affected, float(events), "lock 최대 대기 %.1fs > 목표 %.1fs (기록된 최대값 1건 기준·보수적) / events %d" % (wait_max_s, tgt, events)
    if "orphan" in key:
        return max(cur, 0.0), float(runs), "현재 %s건 / runs %d" % (cur, runs)
    if "load" in key:
        return 1.0, float(runs), "임계 초과 상태 / runs %d" % runs
    if "done" in key:
        short = max(0.0, tgt - cur)
        return short, max(tgt, 1.0), "부족 %.0f건 / 목표 %.0f건" % (short, max(tgt, 1.0))
    return 1.0, float(runs), "단일 지표 / runs %d" % runs


def _gate_context(load1: float, codex_in_flight: int) -> Dict[str, Any]:
    if _router is None:
        return {"available": False, "reason": "shift_codex_day_router_unavailable"}
    try:
        meta = {
            "id": "rebalance-probe", "title": "일관성 strict 게이트 수리", "priority": "P1",
            "ready": "true", "files": "rebalance_probe_no_such_file.txt",
        }
        ev = _router.evaluate_gates(meta, active_metas=[], codex_in_flight=int(codex_in_flight or 0), load1=float(load1))
        g1 = ev.get("gate1_load") or {}
        g2 = ev.get("gate2_codex_empty") or {}
        g3 = ev.get("gate3_file_collision") or {}
        g4 = ev.get("gate4_stop") or {}
        return {
            "available": True, "source": "shift_codex_day_router.evaluate_gates",
            "all_pass": bool(ev.get("all_ok")), "heavy_gate_open": bool(ev.get("all_ok")),
            "load_ok": bool(g1.get("ok")), "load1": g1.get("load1"), "load1_threshold": g1.get("threshold"),
            "codex_empty_ok": bool(g2.get("ok")), "codex_auto_active": g2.get("codex_auto_active"),
            "files_ok": bool(g3.get("ok")), "stop_ok": bool(g4.get("ok")),
        }
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": "router_probe_error:" + type(exc).__name__}


def _build_slot_plan(top_key: str, scorecard: Dict[str, Any], queue_summary: Optional[Dict[str, Any]],
                     gate_ctx: Dict[str, Any]) -> Dict[str, Any]:
    metrics = scorecard.get("metrics") or {}
    consistency = metrics.get("consistency") or {}
    reasons = [r for r in (consistency.get("fail_reasons") or []) if isinstance(r, dict)]
    total_failed = sum(int(r.get("count") or 0) for r in reasons) or int(consistency.get("failed") or 0)
    heavy_open = bool((gate_ctx or {}).get("heavy_gate_open"))
    mode = "mixed_heavy_candidate" if heavy_open else "zero_token_light"
    slots: List[Dict[str, Any]] = []

    def add(focus: str, action: str, cnt: int = 0, target_reasons: Optional[List[str]] = None) -> None:
        share = round(cnt / total_failed * 100.0, 1) if total_failed else 0.0
        slots.append({
            "priority": len(slots) + 1, "slot": "slot-%d" % (len(slots) + 1),
            "focus": focus, "action": action, "mode": mode,
            "target_reasons": target_reasons or [], "failed_runs": cnt, "share_pct": share,
            "auto_change": False,
        })

    if top_key == "strict_pct":
        buckets: Dict[str, List[Tuple[str, int]]] = {"ui": [], "done": [], "verify": [], "other": []}
        for r in reasons:
            reason = str(r.get("reason") or "")
            cnt = int(r.get("count") or 0)
            has_ui = "ui_dynamic_gate" in reason
            has_done = "done_check_gate" in reason
            has_evidence = ("missing_verify_target" in reason or "artifact_check" in reason)
            if has_ui and not has_done:
                buckets["ui"].append((reason, cnt))
            elif has_done and not has_ui and not has_evidence:
                buckets["done"].append((reason, cnt))
            elif has_evidence and not has_ui:
                buckets["verify"].append((reason, cnt))
            else:
                buckets["other"].append((reason, cnt))
        if reasons:
            specs = [
                ("fail:ui_dynamic_gate", buckets["ui"], "UI 동적 게이트(ui_dynamic_gate) 실패 원인 수리 — 오탐/실패 반복 제거"),
                ("fail:done_check_gate", buckets["done"], "done_check_gate 영수증·증거 형식 맞춤 — 완료 출구 통과율 올리기"),
                ("verify_target+artifact_check", buckets["verify"], "verify.target_hashes·산출물 실물 SHA 고정 — #26 cross_check_outcome 배선"),
                ("combo+gitleaks", buckets["other"], "복합 실패(ui+done)·gitleaks 원인 분리 + 상위 재선점 티켓 고정"),
            ]
            for focus, items, action in specs[:4]:
                add(focus, action, sum(c for _, c in items), [r for r, _ in items])
        else:
            for focus, action in [
                ("strict_fail_diagnose", "일관성 strict 미달 원인 분류(0원 진단)"),
                ("top_gate_fix", "상위 실패 게이트 1개 집중 수리"),
                ("verify_evidence", "verify 영수증 실물 SHA 대조(#26 cross_check_outcome) 배선"),
                ("regression", "재발 방지 회귀 시험 1건 추가"),
            ]:
                add(focus, action)
    elif top_key == "ops_alerts":
        for focus, action in [
            ("timer_hub_ops:working", "가짜 working·임대 불일치 원인 정리"),
            ("ops_state_freshness", "ops_state 신선도 가드(15분 틱+1분)로 묵은 경고 차단"),
            ("lock_and_reclaim", "board.lock·재선점 정리로 경고 재발 차단"),
            ("zero_token_keep", "0원 경량 검증 슬롯 유지"),
        ]:
            add(focus, action)
    elif top_key == "lock_max_s":
        for focus, action in [
            ("board_lock_max_trace", "board.lock 최대 대기 60s→≤30s 원인(장기 점유) 추적"),
            ("lock_hold_cap", "락 보유 상한·양보(30초 초과 회수) 규칙 점검"),
            ("waiting_p1_first", "대기 P1 우선 배치로 대기열 소진"),
            ("daily_watch", "하루 1회 재발 감시"),
        ]:
            add(focus, action)
    elif top_key == "reclaim_bounce":
        top_reclaim = consistency.get("top_reclaim") or []
        for i, tr in enumerate(top_reclaim[:4]):
            tid = str(tr.get("ticket") or "")
            claims = tr.get("claims")
            add("pin_ticket:%s" % tid if tid else "pin_top_reclaim_%d" % (i + 1),
                "재선점 상위 티켓을 고정 슬롯 소유자로 묶어 공용 풀 핑퐁 차단 (claims %s)" % claims)
        while len(slots) < 4:
            add("reclaim_watch_%d" % (len(slots) + 1), "재선점·반송 추이 감시")
    elif top_key == "queue_backlog":
        for focus, action in [
            ("drain_waiting_p0_p1", "대기 상위 P0·P1 우선 소진"),
            ("pin_shared_pool", "진행중 공용(any)·무소유 표기 고정 소유자 배정"),
            ("hold_reentry_check", "보류 재유입·오래된 대기 점검"),
            ("keep_slots_full", "빈 슬롯 0 유지"),
        ]:
            add(focus, action)
    elif top_key == "load1":
        for focus, action in [
            ("cpu_heavy_trace", "load1 상위 원인 추적(백업·타이머·크롤러)"),
            ("cpu_priority", "우선순위 nice·CPUWeight·pigz -p 1 적용 점검"),
            ("defer_heavy", "무거운 코드팩·백업 시간대 분산"),
            ("watch_load", "load1 재측정"),
        ]:
            add(focus, action)
    elif top_key.startswith("fail:"):
        reason = top_key[5:]
        for focus, action in [
            ("fix:" + reason, "최다 실패 원인(%s) 직접 수리" % reason),
            ("regression:" + reason, "실패 회귀 시험 1건으로 재발 방지"),
            ("verify_evidence", "verify 영수증 실물 SHA 대조(#26) 배선"),
            ("daily_watch", "하루 1회 재발 감시"),
        ]:
            add(focus, action)
    else:
        for focus, action in [
            ("generic_top", "선정 병목 %s 원인 확인" % top_key),
            ("small_fix", "0원 경량 수리 1건"),
            ("verify", "실물 증거 1건으로 확인"),
            ("watch", "재발 감시"),
        ]:
            add(focus, action)

    queue_notes: List[str] = []
    if isinstance(queue_summary, dict) and queue_summary.get("available"):
        q = queue_summary
        if q.get("in_progress", 0) > 0 and q.get("shared_pool_in_progress", 0) > q.get("in_progress", 0) / 2:
            queue_notes.append("진행중 %d건 중 %d건이 공용(any)·무소유 표기 — 고정 소유자 배정으로 재선점 줄임" % (
                q.get("in_progress", 0), q.get("shared_pool_in_progress", 0)))
        if q.get("hold", 0) > q.get("waiting", 0):
            queue_notes.append("보류 %d건이 대기 %d건보다 많음 — 보류 재유입 점검 필요" % (q.get("hold", 0), q.get("waiting", 0)))
    if top_key == "strict_pct" and reasons:
        top = sorted(reasons, key=lambda r: -int(r.get("count") or 0))[:1]
        if top:
            queue_notes.append("strict 미달 최다 원인: %s %s건 → S1 우선 배치" % (top[0].get("reason"), top[0].get("count")))
    return {
        "strategy": "TOP1(%s) 기준 슬롯 우선순위 재배치 — 권고안만, 자동 변경 0" % top_key,
        "slots": slots,
        "queue_notes": queue_notes,
        "auto_change": False,
        "rollback": ENV_FLAG + "=0",
    }


def recommend_rebalance_plan(scorecard: Any, queue_summary: Optional[Dict[str, Any]] = None,
                             *, now: str = "") -> Dict[str, Any]:
    """#50 공장 병목 자동 재배치 — 스코어카드+큐 요약에서 미달/병목 TOP 1 → 슬롯 재배치 권고안(변경 0)."""
    if not _enabled():
        return _rollback("recommend_rebalance_plan")
    if not isinstance(scorecard, dict):
        return {
            "ok": False, "enabled": True, "read_only": True, "auto_change": False, "version": VERSION,
            "reasons": ["invalid_scorecard"], "top_bottleneck": None, "ranked": [],
            "rebalance_plan": {"slots": []}, "queue_context": queue_summary or {},
            "gate_context": {}, "warnings": ["invalid_scorecard"],
        }

    warnings: List[str] = []
    metrics = scorecard.get("metrics") or {}
    consistency = metrics.get("consistency") or {}
    am = metrics.get("autonomy_maintenance") or {}
    lock = am.get("board_lock") or {}
    ops = am.get("ops_state") or {}
    runs = max(int(consistency.get("runs") or 0), 1)
    load1 = _num(am.get("load1"))

    if queue_summary is None:
        warnings.append("queue_summary_missing")
        queue_summary = {"available": False, "reason": "queue_summary_missing"}
    elif not queue_summary.get("available"):
        warnings.append("queue_summary_unavailable")

    candidates: List[Dict[str, Any]] = []
    for c in ((scorecard.get("pass_criteria") or {}).get("criteria") or []):
        if not isinstance(c, dict) or c.get("pass") is not False:
            continue
        key = str(c.get("key") or "")
        cur = _num(c.get("current"))
        tgt = _num(c.get("target_value"))
        op = str(c.get("op") or "")
        gap = _gap_ratio(cur, tgt, op)
        affected, total, evidence = _criterion_volume(key, scorecard, cur, tgt)
        vol = (affected / total) if total > 0 else 0.0
        score = gap * vol
        candidates.append({
            "key": key, "label": str(c.get("label") or key), "current": cur,
            "target_value": tgt, "target": str(c.get("target") or ""), "unit": str(c.get("unit") or ""),
            "op": op, "line": str(c.get("line") or ""), "gap_ratio": round(gap, 4),
            "affected": affected, "total": total, "volume_ratio": round(vol, 4),
            "score": round(score, 6), "evidence": evidence, "source": "pass_criteria",
        })

    if not candidates:
        # 미달 기준이 없으면 운영 병목 지표로 폴백
        for r in sorted([x for x in (consistency.get("fail_reasons") or []) if isinstance(x, dict)],
                        key=lambda x: -int(x.get("count") or 0))[:3]:
            cnt = int(r.get("count") or 0)
            if cnt > 0:
                candidates.append({
                    "key": "fail:" + str(r.get("reason")), "label": "실패 원인 " + str(r.get("reason")),
                    "current": cnt, "target_value": 0, "target": "0건", "unit": "건", "op": "==",
                    "line": "", "gap_ratio": 1.0, "affected": cnt, "total": runs,
                    "volume_ratio": round(cnt / runs, 4), "score": round(cnt / runs, 6),
                    "evidence": "consistency.fail_reasons %d / runs %d" % (cnt, runs), "source": "fail_reasons",
                })
        bounce = int(consistency.get("reclaim_bounce_real_24h") or 0)
        tickets = int(consistency.get("tickets_24h") or 0)
        if bounce > 0 and tickets > 0 and bounce > tickets:
            ratio = bounce / tickets
            candidates.append({
                "key": "reclaim_bounce", "label": "재선점+반송", "current": bounce,
                "target_value": tickets, "target": "티켓 수 이하", "unit": "건", "op": "<=",
                "line": "", "gap_ratio": round(min(1.0, (bounce - tickets) / tickets), 4),
                "affected": bounce, "total": max(bounce, 1), "volume_ratio": 1.0,
                "score": round(min(1.0, ratio / 10.0), 6),
                "evidence": "reclaim_bounce_real_24h %d / tickets_24h %d (%.2f배)" % (bounce, tickets, ratio),
                "source": "consistency",
            })
        waiting = int((queue_summary or {}).get("waiting") or 0)
        in_prog = int((queue_summary or {}).get("in_progress") or 0)
        if waiting > 0:
            sc = min(1.0, waiting / max(4, in_prog * 4)) if in_prog > 0 else min(1.0, waiting / 10.0)
            candidates.append({
                "key": "queue_backlog", "label": "대기열 적체", "current": waiting,
                "target_value": max(4, in_prog * 4), "target": "진행중×4 이하", "unit": "건", "op": "<=",
                "line": "", "gap_ratio": round(sc, 4), "affected": waiting, "total": max(waiting, 1),
                "volume_ratio": round(min(1.0, waiting / max(waiting + in_prog, 1)), 4),
                "score": round(sc, 6),
                "evidence": "queue.db 대기 %d · 진행중 %d" % (waiting, in_prog), "source": "queue_summary",
            })
        if load1 > 0:
            thr = 10.0
            if _router is not None:
                try:
                    thr = float(_router.load1_max())
                except Exception:  # noqa: BLE001
                    thr = 10.0
            if load1 >= thr:
                candidates.append({
                    "key": "load1", "label": "load1", "current": load1, "target_value": thr,
                    "target": "<%.1f" % thr, "unit": "", "op": "<",
                    "line": "", "gap_ratio": round(min(1.0, (load1 - thr) / thr), 4),
                    "affected": 1, "total": runs, "volume_ratio": round(1.0 / runs, 4),
                    "score": round(min(1.0, (load1 - thr) / thr), 6),
                    "evidence": "load1 %.2f vs 임계 %.1f" % (load1, thr), "source": "autonomy_maintenance",
                })

    candidates.sort(key=lambda x: (-x["score"], -x["gap_ratio"], str(x["key"])))
    top = candidates[0] if candidates else None

    codex_in_flight = 0
    if isinstance(queue_summary, dict) and queue_summary.get("available"):
        owners = queue_summary.get("in_progress_by_owner") or {}
        codex_in_flight = sum(v for k, v in owners.items() if str(k).startswith("codex_auto"))

    gate_ctx = _gate_context(load1, codex_in_flight)
    if gate_ctx.get("available") and not gate_ctx.get("heavy_gate_open"):
        warnings.append("heavy_gate_closed_load1_or_gates")

    top_key = str(top["key"]) if top else ""
    plan = _build_slot_plan(top_key, scorecard, queue_summary, gate_ctx) if top else {
        "strategy": "미달·병목 지표 없음 — 재배치 불필요", "slots": [], "queue_notes": [], "auto_change": False,
    }

    # 보조 신호(참고용, TOP1 산정에는 미달 기준만 사용)
    secondary: List[Dict[str, Any]] = []
    bounce = int(consistency.get("reclaim_bounce_real_24h") or 0)
    if bounce:
        secondary.append({"key": "reclaim_bounce", "value": bounce, "note": "24h 재선점+반송(실제)"})
    if consistency.get("reclaim_extra_real_24h"):
        secondary.append({"key": "reclaim_extra", "value": consistency.get("reclaim_extra_real_24h"), "note": "24h 재선점(실제)"})
    if lock.get("wait_ms_max") is not None:
        secondary.append({"key": "board_lock_max_ms", "value": lock.get("wait_ms_max"),
                          "note": "board.lock 최대 대기 %.1fs (p95 %.1fs, median %.1fs)" % (
                              _num(lock.get("wait_ms_max")) / 1000.0,
                              _num((lock.get("wait_ms") or {}).get("p95")) / 1000.0,
                              _num((lock.get("wait_ms") or {}).get("median")) / 1000.0)})
    if ops.get("alerts_total"):
        secondary.append({"key": "ops_alerts", "value": ops.get("alerts_total"),
                          "note": "ops_state %s · %s" % (ops.get("overall"), ",".join(ops.get("alert_keys") or []))})

    reason_codes: List[str] = []
    if not top:
        reason_codes.append("no_bottleneck_detected")
    if top and top.get("source") != "pass_criteria":
        reason_codes.append("fallback_operational_bottleneck")

    return {
        "ok": True,
        "enabled": True,
        "read_only": True,
        "auto_change": False,
        "version": VERSION,
        "generated_for": scorecard.get("generated_at"),
        "scorecard_generated_at": scorecard.get("generated_at"),
        "checked_at": now or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "window": scorecard.get("window"),
        "top_bottleneck": top,
        "ranked": candidates,
        "secondary_signals": secondary,
        "fail_reasons": consistency.get("fail_reasons") or [],
        "rebalance_plan": plan,
        "gate_context": gate_ctx,
        "queue_context": queue_summary,
        "warnings": _dedup(warnings),
        "reasons": reason_codes,
        "note": "읽기 전용 권고안 · queue.db/티켓/설정 쓰기 0 · TOP1은 공식 pass_criteria 미달 기준(없으면 운영 병목 폴백)",
    }


# ===========================================================================
# 셀프테스트
# ===========================================================================

class _T:
    def __init__(self) -> None:
        self.passed = 0
        self.failed: List[Tuple[str, str]] = []

    def check(self, name: str, cond: Any, detail: str = "") -> None:
        if cond:
            self.passed += 1
        else:
            self.failed.append((name, detail))

    def eq(self, name: str, got: Any, want: Any) -> None:
        self.check(name, got == want, "got=%r want=%r" % (got, want))


def _selftest() -> int:
    import tempfile
    t = _T()
    section_start = {}

    # ---------------- #26 cross_check_outcome ----------------
    section_start["26"] = t.passed
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "artifact.py"
        f.write_text("ok = True\n", encoding="utf-8")
        sha = _existing_sha(str(f))
        size = os.path.getsize(str(f))
        input_sha = "a" * 64
        claim_ok = {
            "ticket": "T-26", "status": "완료", "input_sha": input_sha,
            "artifacts": [str(f)], "sizes": {str(f): size}, "downstream_tickets": ["T-NEXT"],
        }
        ev_ok = {
            "rc": 0,
            "input_sha": input_sha,
            "tests": [{"name": "selftest", "ok": True, "rc": 0, "total": 5, "passed": 5, "failed": 0}],
            "receipt": {"ticket": "T-26", "verify": {"rc": 0, "target_hashes": {str(f): sha},
                                                     "target_sizes": {str(f): size}}},
        }
        r = cross_check_outcome(claim_ok, ev_ok, now="2026-12-28T14:30:00+09:00")
        t.eq("26.match_verdict", r["verdict"], "MATCH")
        t.eq("26.match_allow", r["allow"], True)
        t.eq("26.match_chain_ok", r["checks"]["chain_ok"], True)
        t.check("26.match_actions4", r.get("chain_actions") == 4, str(r.get("chain_actions")))
        t.eq("26.match_size_checked", r["checks"]["size_checked"], 1)

        # 파일이 바뀐 뒤 → MISMATCH
        f.write_text("ok = False\n", encoding="utf-8")
        r = cross_check_outcome(claim_ok, ev_ok)
        t.eq("26.changed_verdict", r["verdict"], "MISMATCH")
        t.check("26.changed_reason", "sha_mismatch_after_verify" in r["mismatches"], str(r["reasons"]))
        t.eq("26.changed_allow", r["allow"], False)

        # 복구 후 rc=1 → MISMATCH
        f.write_text("ok = True\n", encoding="utf-8")
        ev = json.loads(json.dumps(ev_ok)); ev["rc"] = 1
        r = cross_check_outcome(claim_ok, ev)
        t.eq("26.rc1_verdict", r["verdict"], "MISMATCH")
        t.check("26.rc1_reason", "rc_not_zero" in r["mismatches"], str(r["mismatches"]))

        # rc=True(bool) 경계 → MISMATCH (엄격 int 0 거부)
        ev = json.loads(json.dumps(ev_ok)); ev["rc"] = True
        r = cross_check_outcome(claim_ok, ev)
        t.eq("26.rc_bool_verdict", r["verdict"], "MISMATCH")

        # rc 누락 → UNVERIFIED (영수증 verify.rc 까지 없을 때)
        ev = json.loads(json.dumps(ev_ok)); ev.pop("rc", None); ev["receipt"]["verify"].pop("rc", None)
        r = cross_check_outcome(claim_ok, ev)
        t.eq("26.rc_missing_verdict", r["verdict"], "UNVERIFIED")
        t.check("26.rc_missing_reason", "missing_rc" in r["unverified"], str(r["reasons"]))

        # 테스트 실패 → MISMATCH
        ev = json.loads(json.dumps(ev_ok)); ev["tests"] = [{"name": "t", "ok": False, "rc": 0, "failed": 1}]
        r = cross_check_outcome(claim_ok, ev)
        t.eq("26.test_fail_verdict", r["verdict"], "MISMATCH")
        t.check("26.test_fail_reason", "test_receipt_not_ok" in r["mismatches"], str(r["mismatches"]))

        # 테스트 누락 → UNVERIFIED
        ev = json.loads(json.dumps(ev_ok)); ev.pop("tests", None)
        r = cross_check_outcome(claim_ok, ev)
        t.eq("26.test_missing_verdict", r["verdict"], "UNVERIFIED")
        t.check("26.test_missing_reason", "missing_test_receipt" in r["unverified"], str(r["reasons"]))

        # 테스트 0건(total=0) → UNVERIFIED
        ev = json.loads(json.dumps(ev_ok)); ev["tests"] = [{"ok": True, "rc": 0, "total": 0, "passed": 0, "failed": 0}]
        r = cross_check_outcome(claim_ok, ev)
        t.eq("26.test_zero_verdict", r["verdict"], "UNVERIFIED")

        # 증거 없음(receipt 없음) → UNVERIFIED
        r = cross_check_outcome(claim_ok, {"rc": 0, "tests": ev_ok["tests"], "input_sha": input_sha})
        t.eq("26.no_sha_verdict", r["verdict"], "UNVERIFIED")
        t.check("26.no_sha_reason", "no_file_sha_evidence" in r["reasons"], str(r["reasons"]))

        # 티켓 불일치 → MISMATCH
        ev = json.loads(json.dumps(ev_ok)); ev["receipt"]["ticket"] = "OTHER"
        r = cross_check_outcome(claim_ok, ev)
        t.eq("26.ticket_mismatch_verdict", r["verdict"], "MISMATCH")

        # 산출물 크기 불일치 → MISMATCH
        claim_bad_size = dict(claim_ok); claim_bad_size["sizes"] = {str(f): size + 1}
        r = cross_check_outcome(claim_bad_size, ev_ok)
        t.eq("26.size_mismatch_verdict", r["verdict"], "MISMATCH")
        t.check("26.size_mismatch_reason", "size_mismatch" in r["mismatches"], str(r["mismatches"]))

        # 0바이트 파일 경계 → MISMATCH(zero_size_artifact)
        z = Path(td) / "zero.txt"; z.write_text("", encoding="utf-8")
        zsha = _existing_sha(str(z))
        claim_z = {"ticket": "T-Z", "status": "완료", "input_sha": input_sha, "artifacts": [str(z)]}
        ev_z = {"rc": 0, "input_sha": input_sha,
                "tests": [{"ok": True, "rc": 0}],
                "receipt": {"ticket": "T-Z", "verify": {"rc": 0, "target_hashes": {str(z): zsha}}}}
        r = cross_check_outcome(claim_z, ev_z)
        t.eq("26.zero_size_verdict", r["verdict"], "MISMATCH")
        t.check("26.zero_size_reason", "zero_size_artifact" in r["mismatches"], str(r["mismatches"]))

        # 영수증에 없는 산출물 주장 → MISMATCH
        g = Path(td) / "other.py"; g.write_text("x=1\n", encoding="utf-8")
        claim_extra = dict(claim_ok); claim_extra["artifacts"] = [str(f), str(g)]
        r = cross_check_outcome(claim_extra, ev_ok)
        t.check("26.artifact_not_evidenced", "artifact_not_evidenced" in r["mismatches"], str(r["mismatches"]))

        # 상대경로 증거 → UNVERIFIED(검증 불가)
        ev_rel = json.loads(json.dumps(ev_ok))
        ev_rel["receipt"]["verify"]["target_hashes"] = {"rel.py": sha}
        claim_rel = {"ticket": "T-26", "status": "완료", "input_sha": input_sha}
        r = cross_check_outcome(claim_rel, ev_rel)
        t.eq("26.relative_verdict", r["verdict"], "UNVERIFIED")

        # NO_CLAIM (완료 주장 아님)
        claim_nc = dict(claim_ok); claim_nc["status"] = "진행중"
        r = cross_check_outcome(claim_nc, ev_ok)
        t.eq("26.no_claim_verdict", r["verdict"], "NO_CLAIM")
        t.eq("26.no_claim_allow", r["allow"], True)

        # 잘못된 입력 경계
        r = cross_check_outcome("bad", ev_ok)
        t.eq("26.invalid_input", r["verdict"], "UNVERIFIED")

    os.environ[ENV_FLAG] = "0"
    try:
        r = cross_check_outcome({"ticket": "T", "status": "완료"}, {})
        t.eq("26.rollback", r["verdict"], "ROLLBACK")
        t.eq("26.rollback_allow", r["allow"], True)
        t.check("26.rollback_reason", "rollback_flag_off" in r["reasons"], str(r["reasons"]))
    finally:
        os.environ.pop(ENV_FLAG, None)

    # ---------------- #33 plan_atomic_bundle_release ----------------
    section_start["33"] = t.passed
    with tempfile.TemporaryDirectory() as td:
        a = Path(td) / "a.py"; b = Path(td) / "b.py"
        a.write_text("a = 1\n", encoding="utf-8")
        b.write_text("b = 2\n", encoding="utf-8")
        sha_a, sha_b = _existing_sha(str(a)), _existing_sha(str(b))
        size_a, size_b = os.path.getsize(str(a)), os.path.getsize(str(b))
        manifest_ok = {
            "bundle_id": "BUNDLE-33", "downstream_tickets": ["T-AFTER"],
            "files": [
                {"path": str(a), "expected_sha": sha_a, "prepared": True, "size": size_a},
                {"path": str(b), "expected_sha": sha_b, "prepared": True, "size": size_b},
            ],
        }
        r = plan_atomic_bundle_release(manifest_ok, now="2026-12-28T14:30:00+09:00")
        t.eq("33.allow_decision", r["decision"], "ALLOW")
        t.eq("33.allow_ok", r["ok"], True)
        t.eq("33.allow_count", r["ok_count"], 2)
        t.eq("33.allow_chain", r["chain_ok"], True)
        t.check("33.allow_steps2", len(r["atomic_plan"]["steps"]) == 2, str(r["atomic_plan"]))
        t.check("33.allow_all_or_nothing", r["atomic_plan"]["all_or_nothing"] is True and r["atomic_plan"]["executed"] is False, "")
        t.check("33.manifest_sha_len64", _is_hex64(r["manifest_sha"]), r["manifest_sha"])

        # dict 형식 manifest + prepared 생략(파일 존재+SHA로 충분)
        r = plan_atomic_bundle_release({"bundle_id": "B2", "files": {str(a): sha_a, str(b): sha_b}})
        t.eq("33.dict_manifest_allow", r["decision"], "ALLOW")

        # 1개 sha 불일치 → 전체 HOLD
        m = json.loads(json.dumps(manifest_ok)); m["files"][1]["expected_sha"] = "0" * 64
        r = plan_atomic_bundle_release(m)
        t.eq("33.sha_mismatch_hold", r["decision"], "HOLD")
        t.eq("33.sha_mismatch_ok_count", r["ok_count"], 1)
        t.check("33.sha_mismatch_reason", "sha_mismatch" in r["reasons"], str(r["reasons"]))
        t.eq("33.sha_mismatch_allow", r["allow"], False)

        # 1개 파일 누락 → 전체 HOLD
        m = json.loads(json.dumps(manifest_ok)); m["files"].append({"path": str(Path(td) / "missing.py"), "expected_sha": "1" * 64, "prepared": True})
        r = plan_atomic_bundle_release(m)
        t.eq("33.missing_hold", r["decision"], "HOLD")
        t.check("33.missing_reason", "missing_file" in r["reasons"], str(r["reasons"]))

        # prepared False → HOLD not_prepared
        m = json.loads(json.dumps(manifest_ok)); m["files"][0]["prepared"] = False
        r = plan_atomic_bundle_release(m)
        t.eq("33.not_prepared_hold", r["decision"], "HOLD")
        t.check("33.not_prepared_reason", "not_prepared" in r["reasons"], str(r["reasons"]))

        # drift (before_sha 불일치) → HOLD
        m = json.loads(json.dumps(manifest_ok)); m["files"][0]["before_sha"] = "f" * 64
        r = plan_atomic_bundle_release(m)
        t.eq("33.drift_hold", r["decision"], "HOLD")
        t.check("33.drift_reason", "drift" in r["reasons"], str(r["reasons"]))

        # before_sha 일치 → ALLOW
        m = json.loads(json.dumps(manifest_ok)); m["files"][0]["before_sha"] = sha_a
        r = plan_atomic_bundle_release(m)
        t.eq("33.before_sha_match_allow", r["decision"], "ALLOW")

        # 빈 manifest → HOLD
        r = plan_atomic_bundle_release({"bundle_id": "E", "files": []})
        t.eq("33.empty_hold", r["decision"], "HOLD")
        t.check("33.empty_reason", "empty_manifest" in r["reasons"], str(r["reasons"]))

        # 중복 경로 → HOLD
        m = json.loads(json.dumps(manifest_ok)); m["files"].append(dict(m["files"][0]))
        r = plan_atomic_bundle_release(m)
        t.check("33.duplicate_reason", "duplicate_path" in r["reasons"], str(r["reasons"]))

        # 상대경로 → HOLD
        r = plan_atomic_bundle_release([{"path": "rel.py", "expected_sha": "a" * 64}])
        t.check("33.relative_reason", "relative_path" in r["reasons"], str(r["reasons"]))

        # 잘못된 SHA → HOLD invalid_sha
        r = plan_atomic_bundle_release([{"path": str(a), "expected_sha": "xyz"}])
        t.check("33.invalid_sha_reason", "invalid_sha" in r["reasons"], str(r["reasons"]))

        # 크기 불일치 → HOLD
        m = json.loads(json.dumps(manifest_ok)); m["files"][0]["size"] = size_a + 5
        r = plan_atomic_bundle_release(m)
        t.check("33.size_reason", "size_mismatch" in r["reasons"], str(r["reasons"]))

        # 0바이트 → HOLD empty_file
        z = Path(td) / "z.py"; z.write_text("", encoding="utf-8")
        r = plan_atomic_bundle_release([{"path": str(z), "expected_sha": _existing_sha(str(z))}])
        t.check("33.empty_file_reason", "empty_file" in r["reasons"], str(r["reasons"]))

        # staged_path(준비본)가 따로 있고 대상은 아직 before 상태 → ALLOW
        st = Path(td) / "a.staged"; st.write_text("a = 9\n", encoding="utf-8")
        r = plan_atomic_bundle_release([{"path": str(a), "staged_path": str(st),
                                          "expected_sha": _existing_sha(str(st)), "before_sha": sha_a}])
        t.eq("33.staged_allow", r["decision"], "ALLOW")

    os.environ[ENV_FLAG] = "0"
    try:
        r = plan_atomic_bundle_release({"files": []})
        t.eq("33.rollback", r["decision"], "ROLLBACK")
        t.eq("33.rollback_allow", r["allow"], True)
    finally:
        os.environ.pop(ENV_FLAG, None)

    # ---------------- #46 estimate_batch_savings ----------------
    section_start["46"] = t.passed
    cmds = [
        {"cmd": "python3 ticket_wake.py --scan", "repeat": 10},
        {"cmd": "python3 wait_cap_guard.py", "repeat": 10},
        {"cmd": "/bin/bash -c 'true'", "repeat": 20},  # 무표시 bash → unsafe(no marker)
        {"cmd": "python3 state_heal.py --apply", "repeat": 5},  # mutating flag → unsafe
        {"cmd": "python3 funnel_watchdog.py", "repeat": 4},  # 이름 watch → safe(다른 family python)
    ]
    r = estimate_batch_savings(cmds)
    t.eq("46.ok", r["ok"], True)
    t.eq("46.total_commands", r["total_commands"], 5)
    t.eq("46.safe_commands", r["safe_commands"], 3)
    t.eq("46.excluded_commands", r["excluded_commands"], 2)
    t.eq("46.executed", r["executed_target_commands"], 0)
    t.check("46.sessions1_python", len(r["batch_sessions"]) == 1 and r["batch_sessions"][0]["family"] == "python", str(r["batch_sessions"]))
    t.eq("46.invocations", r["total_invocations"], 24)  # 10+10+4
    # separate = 24*150 = 3600 / batch = 150 → saved 3450
    t.eq("46.separate_ms", r["separate_startup_ms"], 3600.0)
    t.eq("46.batched_ms", r["batched_startup_ms"], 150.0)
    t.eq("46.saved_ms", r["saved_startup_ms"], 3450.0)
    t.check("46.saved_pct", abs(r["saved_pct"] - 95.8) < 0.2, str(r["saved_pct"]))
    t.check("46.excluded_reasons", {e["reason"] for e in r["excluded"]} >= {"mutating_flag:--apply", "no_readonly_marker"}, str(r["excluded"]))
    t.check("46.recommended_only_safe", all("--apply" not in x["cmd"] for x in r["recommended"]), str(r["recommended"]))

    # 단일 명령 1회 경계 → 절감 0
    r = estimate_batch_savings([{"cmd": "python3 check_one.py --scan", "repeat": 1}])
    t.eq("46.single_zero_saved", r["saved_startup_ms"], 0.0)
    t.check("46.single_reason", "no_startup_savings" in r["reasons"], str(r["reasons"]))

    # 빈 목록 경계
    r = estimate_batch_savings([])
    t.eq("46.empty_ok_false", r["ok"], False)
    t.check("46.empty_reason", "empty_command_list" in r["reasons"], str(r["reasons"]))

    # 전부 unsafe → 추천 0, 절감 0
    r = estimate_batch_savings([{"cmd": "rm -rf /tmp/nonexistent_test_dir", "repeat": 5}])
    t.eq("46.all_unsafe_safe0", r["safe_commands"], 0)
    t.eq("46.all_unsafe_saved0", r["saved_startup_ms"], 0.0)
    t.check("46.all_unsafe_reason", "no_safe_commands" in r["reasons"], str(r["reasons"]))

    # 명시 read_only=True / False 경계
    r = estimate_batch_savings([
        {"cmd": "python3 custom_job.py", "repeat": 5, "read_only": True},
        {"cmd": "python3 some_check.py --scan", "repeat": 5, "read_only": False},
    ])
    t.eq("46.explicit_safe_count", r["safe_commands"], 1)
    t.eq("46.explicit_safe_reason", r["recommended"][0]["readonly_reason"], "explicit_read_only")
    t.eq("46.explicit_excluded_reason", r["excluded"][0]["reason"], "explicit_not_read_only")

    # repeat 경계(0/-3/문자 → 1)
    r = estimate_batch_savings([{"cmd": "python3 check_a.py --scan", "repeat": 0},
                                {"cmd": "python3 check_b.py --scan", "repeat": -3},
                                {"cmd": "python3 check_c.py --scan", "repeat": "abc"}])
    t.eq("46.repeat_coerced_1", r["total_invocations"], 3)
    t.check("46.repeat_warnings", len(r["warnings"]) == 3, str(r["warnings"]))

    # 리다이렉션 쓰기 → unsafe
    r = estimate_batch_savings([{"cmd": "python3 check_x.py --scan > /tmp/out.txt", "repeat": 3}])
    t.eq("46.redirect_unsafe", r["safe_commands"], 0)

    # flock+python → python family 인식
    r = estimate_batch_savings([{"cmd": "/usr/bin/flock -n /tmp/x.lock /usr/bin/python3 wait_cap_guard.py", "repeat": 12}])
    t.eq("46.flock_python_family", r["recommended"][0]["family"] if r["recommended"] else "", "python")

    # 샘플 1회 검증(python3 -c pass 기동만 측정, 대상 명령 0)
    r = estimate_batch_savings(cmds, sample=True)
    sv = r.get("sample_verification") or {}
    t.check("46.sample_present", isinstance(sv, dict) and sv.get("runs") == 1, str(sv))
    t.check("46.sample_ms_positive", float(sv.get("measured_ms") or 0) > 0.0, str(sv))
    t.eq("46.sample_target_executed0", sv.get("target_commands_executed"), 0)
    t.eq("46.sample_rc0", sv.get("rc"), 0)
    t.check("46.sample_within_tolerance", sv.get("within_tolerance") is True, str(sv))

    # timer_hub 재사용 목록
    th_cmds = commands_from_timer_hub()
    t.check("46.timer_hub_loaded", len(th_cmds) > 10, str(len(th_cmds)))
    if th_cmds:
        r = estimate_batch_savings(th_cmds)
        t.check("46.timer_hub_estimate", r["ok"] is True and r["safe_commands"] > 0, "safe=%s" % r.get("safe_commands"))
        t.check("46.timer_hub_no_exec", r["executed_target_commands"] == 0, "")

    os.environ[ENV_FLAG] = "0"
    try:
        r = estimate_batch_savings(cmds)
        t.eq("46.rollback", r["verdict"], "ROLLBACK")
        t.eq("46.rollback_enabled", r["enabled"], False)
    finally:
        os.environ.pop(ENV_FLAG, None)

    # ---------------- #50 recommend_rebalance_plan ----------------
    section_start["50"] = t.passed
    scorecard_live_like = {
        "generated_at": "2026-12-28T13:16:36+09:00",
        "window": {"day_n": 1, "days_total": 7, "days_left": 6},
        "metrics": {
            "consistency": {
                "runs": 244, "failed": 37, "strict_pass_pct": 84.8,
                "fail_reasons": [
                    {"reason": "fail:ui_dynamic_gate", "count": 13},
                    {"reason": "fail:done_check_gate", "count": 11},
                    {"reason": "missing_verify_target", "count": 5},
                    {"reason": "fail:artifact_check,done_check_gate", "count": 3},
                    {"reason": "fail:done_check_gate,ui_dynamic_gate", "count": 3},
                    {"reason": "fail:gitleaks", "count": 2},
                ],
                "reclaim_bounce_real_24h": 943, "tickets_24h": 301,
                "top_reclaim": [{"ticket": "261225-STUDY-STAGE2-PARENT", "claims": 25}],
            },
            "compounding": {"done_24h": 74},
            "autonomy_maintenance": {
                "board_lock": {"available": True, "events_24h": 1463, "waited_24h": 1078,
                               "wait_ms": {"median": 4814.0, "p95": 15044.0}, "wait_ms_max": 60049},
                "ops_state": {"available": True, "overall": "warn", "alerts_total": 1,
                              "alert_keys": ["timer_hub_ops:working:warn"]},
                "load1": 12.04,
            },
        },
        "pass_criteria": {
            "criteria": [
                {"key": "strict_pct", "label": "일관성 strict", "target": "≥95%", "target_value": 95.0,
                 "op": ">=", "current": 84.8, "unit": "%", "pass": False, "line": "일관성 strict 84.8% (목표 ≥95%) — 미달"},
                {"key": "ops_alerts", "label": "ops 경고", "target": "0건", "target_value": 0,
                 "op": "==", "current": 1, "unit": "건", "pass": False, "line": "ops 경고 1건 (목표 0건) — 미달"},
                {"key": "orphans", "label": "숨은 고아 프로세스", "target": "0건", "target_value": 0,
                 "op": "==", "current": 0, "unit": "건", "pass": True, "line": "통과"},
                {"key": "load1", "label": "load1", "target": "<15", "target_value": 15.0,
                 "op": "<", "current": 12.04, "unit": "", "pass": True, "line": "통과"},
                {"key": "lock_max_s", "label": "board.lock 최대 대기", "target": "≤30s", "target_value": 30.0,
                 "op": "<=", "current": 60.0, "unit": "s", "pass": False, "line": "board.lock 최대 대기 60.0s (목표 ≤30s) — 미달"},
                {"key": "done_24h", "label": "24h 완료", "target": "≥70건", "target_value": 70,
                 "op": ">=", "current": 74, "unit": "건", "pass": True, "line": "통과"},
            ]
        },
    }

    with tempfile.TemporaryDirectory() as td:
        dbp = str(Path(td) / "queue.db")
        con = sqlite3.connect(dbp)
        con.execute("CREATE TABLE tickets (filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT, owner TEXT, "
                    "claimed_by TEXT, priority TEXT, title TEXT, stage TEXT, tier TEXT, lease_until TEXT, "
                    "resume_after TEXT, updated_at REAL)")
        rows = []
        for i in range(29):
            rows.append(("wait%d" % i, "W%d" % i, "대기", "대기", "", "", "P1", "t", "", "", "", "", 1.0))
        for i in range(16):
            rows.append(("prog%d" % i, "P%d" % i, "진행중", "진행중", "any" if i < 10 else "keyring", "", "P1", "t", "", "", "", "", 1.0))
        for i in range(53):
            rows.append(("hold%d" % i, "H%d" % i, "보류", "보류", "", "", "P2", "t", "", "", "", "", 1.0))
        for i in range(10):
            rows.append(("done%d" % i, "D%d" % i, "완료", "완료", "", "", "P1", "t", "", "", "", "", 1.0))
        con.executemany("INSERT INTO tickets (filename,id,folder,status,owner,claimed_by,priority,title,stage,tier,lease_until,resume_after,updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        con.commit()
        con.close()
        before_sha = _existing_sha(dbp)
        qs = summarize_queue_db(dbp)
        after_sha = _existing_sha(dbp)
        t.eq("50.queue_available", qs["available"], True)
        t.eq("50.queue_waiting", qs["waiting"], 29)
        t.eq("50.queue_in_progress", qs["in_progress"], 16)
        t.eq("50.queue_hold", qs["hold"], 53)
        t.eq("50.queue_done", qs["done"], 10)
        t.eq("50.queue_shared_pool", qs["shared_pool_in_progress"], 10)
        t.eq("50.queue_readonly_file_unchanged", before_sha, after_sha)

        r = recommend_rebalance_plan(scorecard_live_like, qs)
        t.eq("50.ok", r["ok"], True)
        t.eq("50.auto_change_false", r["auto_change"], False)
        t.eq("50.read_only", r["read_only"], True)
        t.eq("50.top_key", (r["top_bottleneck"] or {}).get("key"), "strict_pct")
        t.eq("50.ranked_order", [x["key"] for x in r["ranked"]], ["strict_pct", "ops_alerts", "lock_max_s"])
        t.check("50.strict_score_gt", r["ranked"][0]["score"] > r["ranked"][1]["score"], str(r["ranked"][0]))
        plan = r["rebalance_plan"]
        t.eq("50.slots4", len(plan["slots"]), 4)
        t.check("50.slot1_ui", "ui_dynamic_gate" in plan["slots"][0]["focus"], str(plan["slots"][0]))
        t.eq("50.slot1_failed", plan["slots"][0]["failed_runs"], 13)
        t.eq("50.slot2_failed", plan["slots"][1]["failed_runs"], 11)
        t.eq("50.slot3_failed", plan["slots"][2]["failed_runs"], 8)
        t.eq("50.slot4_failed", plan["slots"][3]["failed_runs"], 5)
        t.eq("50.slot_sum_is_37", sum(s["failed_runs"] for s in plan["slots"]), 37)
        t.check("50.mode_zero_token_when_load_high", plan["slots"][0]["mode"] == "zero_token_light", plan["slots"][0]["mode"])
        gc = r["gate_context"]
        t.check("50.gate_available", gc.get("available") is True and gc.get("load_ok") is False, str(gc))
        t.check("50.queue_notes_shared", any("공용" in n for n in plan["queue_notes"]), str(plan["queue_notes"]))
        t.check("50.secondary_signals", any(s["key"] == "reclaim_bounce" for s in r["secondary_signals"]), str(r["secondary_signals"]))

        # 모든 기준 통과 → 운영 병목 폴백(queue_backlog)
        sc_pass = json.loads(json.dumps(scorecard_live_like))
        for c in sc_pass["pass_criteria"]["criteria"]:
            c["pass"] = True
        sc_pass["metrics"]["consistency"]["fail_reasons"] = []
        sc_pass["metrics"]["consistency"]["reclaim_bounce_real_24h"] = 0
        qs2 = dict(qs); qs2["waiting"] = 100; qs2["in_progress"] = 1
        r = recommend_rebalance_plan(sc_pass, qs2)
        t.eq("50.fallback_top", (r["top_bottleneck"] or {}).get("key"), "queue_backlog")
        t.check("50.fallback_reason", "fallback_operational_bottleneck" in r["reasons"], str(r["reasons"]))
        t.check("50.fallback_plan", len(r["rebalance_plan"]["slots"]) == 4, str(r["rebalance_plan"]))

        # 미달·병목 전혀 없음 경계
        sc_empty = {"metrics": {"consistency": {"runs": 10, "failed": 0}, "autonomy_maintenance": {"load1": 1.0}},
                    "pass_criteria": {"criteria": []}}
        r = recommend_rebalance_plan(sc_empty, {"available": True, "waiting": 0, "in_progress": 0})
        t.eq("50.no_bottleneck", r["top_bottleneck"], None)
        t.check("50.no_bottleneck_reason", "no_bottleneck_detected" in r["reasons"], str(r["reasons"]))

        # queue summary 없음 → 경고만, 동작 지속
        r = recommend_rebalance_plan(scorecard_live_like, None)
        t.eq("50.no_queue_ok", r["ok"], True)
        t.check("50.no_queue_warning", "queue_summary_missing" in r["warnings"], str(r["warnings"]))

        # 잘못된 scorecard 경계
        r = recommend_rebalance_plan("bad", {"available": True})
        t.eq("50.invalid_scorecard", r["ok"], False)
        t.check("50.invalid_reason", "invalid_scorecard" in r["reasons"], str(r["reasons"]))

        # 없는 queue.db → available False
        qs_missing = summarize_queue_db(str(Path(td) / "no_such.db"))
        t.eq("50.queue_missing", qs_missing["available"], False)

        # ops_alerts가 TOP1일 때(경계: 나머지 통과+ops만 미달, 1건/244 = 0.0041 vs lock? lock 통과시키면)
        sc_ops = json.loads(json.dumps(scorecard_live_like))
        for c in sc_ops["pass_criteria"]["criteria"]:
            c["pass"] = (c["key"] != "ops_alerts")
        r = recommend_rebalance_plan(sc_ops, qs)
        t.eq("50.ops_top_when_only_fail", (r["top_bottleneck"] or {}).get("key"), "ops_alerts")
        t.check("50.ops_slot_timer_hub", "timer_hub_ops" in r["rebalance_plan"]["slots"][0]["focus"], str(r["rebalance_plan"]["slots"][0]))

    os.environ[ENV_FLAG] = "0"
    try:
        r = recommend_rebalance_plan(scorecard_live_like, {"available": True})
        t.eq("50.rollback", r["verdict"], "ROLLBACK")
        t.eq("50.rollback_auto_change_false", r["auto_change"], False)
        r = estimate_batch_savings([])
        t.eq("rollback_all_same_reason", r["reasons"], ["rollback_flag_off"])
    finally:
        os.environ.pop(ENV_FLAG, None)

    # ---------------- 결과 ----------------
    total = t.passed + len(t.failed)
    if t.failed:
        print("SELFTEST_FAIL final4_verify_bundle_rebalance failed=%d/%d" % (len(t.failed), total))
        for name, detail in t.failed[:20]:
            print("  FAIL %s %s" % (name, detail))
        return 1
    print("SELFTEST_OK final4_verify_bundle_rebalance checks=%d/%d PASS" % (t.passed, total))
    print("  #26=%d  #33=%d  #46=%d  #50=%d" % (
        section_start["33"] - section_start["26"],
        section_start["46"] - section_start["33"],
        section_start["50"] - section_start["46"],
        t.passed - section_start["50"],
    ))
    return 0


# ===========================================================================
# CLI
# ===========================================================================

_USAGE = """사용법:
  final4_verify_bundle_rebalance.py --selftest
  final4_verify_bundle_rebalance.py --meta
  final4_verify_bundle_rebalance.py cross-check --claim c.json --evidence e.json [--json]
  final4_verify_bundle_rebalance.py bundle --manifest m.json [--json]
  final4_verify_bundle_rebalance.py batch --commands cmds.json [--sample] [--json]
  final4_verify_bundle_rebalance.py batch --from-timer-hub [--json]
  final4_verify_bundle_rebalance.py rebalance [--scorecard PATH] [--queue-db PATH] [--json]
"""


def _meta() -> Dict[str, Any]:
    return {
        "name": "final4_verify_bundle_rebalance",
        "version": VERSION,
        "rollback_env": ENV_FLAG + "=0",
        "read_only_default": True,
        "stdlib_only": True,
        "delete": 0, "move": 0, "new_daemon": 0, "new_timer": 0, "new_db": 0,
        "functions": ["cross_check_outcome", "plan_atomic_bundle_release",
                      "estimate_batch_savings", "recommend_rebalance_plan"],
        "reused_parts": {
            "exit_sha_guard": _exit_sha_guard is not None,
            "jobcard_chain_hook": _jobcard is not None,
            "shift_codex_day_router": _router is not None,
            "timer_hub_core038": _timer_hub is not None,
            "autonomy_7day_scorecard": os.path.isfile(DEFAULT_SCORECARD),
            "queue_db": os.path.isfile(DEFAULT_QUEUE_DB),
        },
        "issues": ["#26 결과 독립 대조기", "#33 변경 묶음 동시 출고", "#46 CPU 기동비 절감", "#50 공장 병목 자동 재배치"],
    }


def _load_json_arg(path: str) -> Tuple[Any, str]:
    try:
        with open(os.path.expanduser(path), "r", encoding="utf-8") as fh:
            return json.load(fh), ""
    except Exception as exc:  # noqa: BLE001
        return None, "%s:%s" % (type(exc).__name__, exc)


def _arg_val(args: List[str], flag: str, default: str = "") -> str:
    if flag in args:
        i = args.index(flag)
        if i + 1 < len(args):
            return args[i + 1]
    for a in args:
        if a.startswith(flag + "="):
            return a.split("=", 1)[1]
    return default


def _fmt_num(v: Any) -> str:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    if abs(f - round(f)) < 1e-9:
        return str(int(round(f)))
    return ("%.2f" % f).rstrip("0").rstrip(".")


def _fmt_val(cur: Any, unit: str) -> str:
    s = _fmt_num(cur)
    if unit == "%":
        return s + "%"
    return s + unit


def _rebalance_lines(res: Dict[str, Any]) -> List[str]:
    tb = res.get("top_bottleneck")
    if tb:
        line1 = "[rebalance] TOP1=%s(%s) %s → 목표 %s · 미달폭 %.1f%% × 영향 %s/%s=%.1f%% → score %.4f" % (
            tb.get("key"), tb.get("label"), _fmt_val(tb.get("current"), str(tb.get("unit") or "")),
            tb.get("target", ""), float(tb.get("gap_ratio") or 0) * 100.0,
            _fmt_num(tb.get("affected")), _fmt_num(tb.get("total")),
            float(tb.get("volume_ratio") or 0) * 100.0, float(tb.get("score") or 0),
        )
    else:
        line1 = "[rebalance] TOP1 없음 — 미달·병목 지표 없음"
    slots = (res.get("rebalance_plan") or {}).get("slots") or []
    parts = []
    for s in slots[:4]:
        cnt = s.get("failed_runs")
        parts.append("S%d %s%s" % (s.get("priority"), s.get("focus"), ("(%d건)" % cnt) if cnt else ""))
    line2 = "[rebalance] 슬롯 재배치: " + (" · ".join(parts) if parts else "없음")
    q = res.get("queue_context") or {}
    g = res.get("gate_context") or {}
    if g.get("available"):
        gate_txt = "무거운 관문 %s(load1 %s vs %s)" % (
            "열림" if g.get("heavy_gate_open") else "닫힘", g.get("load1"), g.get("load1_threshold"))
    else:
        gate_txt = "관문 확인 불가"
    line3 = "[rebalance] 상태: 대기 %s · 진행중 %s · 보류 %s · %s · 자동변경 0 · 읽기전용" % (
        q.get("waiting", "?"), q.get("in_progress", "?"), q.get("hold", "?"), gate_txt)
    return [line1, line2, line3]


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or "--help" in args or "-h" in args:
        print(_USAGE)
        return 0
    if "--meta" in args:
        print(json.dumps(_meta(), ensure_ascii=False, indent=1))
        return 0
    if "--selftest" in args:
        return _selftest()

    cmd = args[0]
    rest = args[1:]
    as_json = "--json" in rest

    if cmd == "cross-check":
        claim_path = _arg_val(rest, "--claim")
        ev_path = _arg_val(rest, "--evidence")
        if not claim_path or not ev_path:
            print(_USAGE)
            return 2
        claim, e1 = _load_json_arg(claim_path)
        evidence, e2 = _load_json_arg(ev_path)
        if e1 or e2:
            print("입력 JSON 오류: %s %s" % (e1, e2))
            return 2
        res = cross_check_outcome(claim, evidence)
        if as_json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            ch = res.get("checks") or {}
            print("[cross-check %s] ticket=%s · sha=%s · size=%s(%s) · rc=%s · tests=%s · chain=%s · reasons=%s" % (
                res.get("verdict"), res.get("ticket") or "-",
                "OK" if (ch.get("sha") or {}).get("ok") else "BAD",
                "OK" if not ch.get("size_mismatches") else "BAD", ch.get("size_checked", 0),
                ch.get("rc", {}).get("value"), ch.get("tests", {}).get("ok_count"),
                "OK" if ch.get("chain_ok") else "BAD", ",".join(res.get("reasons") or []) or "-",
            ))
        return 0 if res.get("allow") else 1

    if cmd == "bundle":
        mpath = _arg_val(rest, "--manifest")
        if not mpath:
            print(_USAGE)
            return 2
        manifest, err = _load_json_arg(mpath)
        if err:
            print("manifest JSON 오류: " + err)
            return 2
        res = plan_atomic_bundle_release(manifest)
        if as_json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("[bundle %s] bundle=%s · files %d/%d OK · manifest_sha=%s · reasons=%s" % (
                res.get("decision"), res.get("bundle_id") or "-", res.get("ok_count", 0),
                res.get("total", 0), (res.get("manifest_sha") or "")[:16],
                ",".join(res.get("reasons") or []) or "-",
            ))
        return 0 if res.get("allow") else 1

    if cmd == "batch":
        if "--from-timer-hub" in rest:
            items = commands_from_timer_hub()
            if not items:
                print("timer_hub_core038 에서 명령을 읽지 못했습니다.")
                return 1
        else:
            cpath = _arg_val(rest, "--commands")
            if not cpath:
                print(_USAGE)
                return 2
            data, err = _load_json_arg(cpath)
            if err:
                print("commands JSON 오류: " + err)
                return 2
            items = data.get("commands") if isinstance(data, dict) else data
        res = estimate_batch_savings(items, sample=("--sample" in rest))
        if as_json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("[batch 추천 %d/%d 명령] 반복 %d회 · 단독 기동 %.1fms → 배치 %.1fms · 절감 %.1fms (%.1f%%) · 세션 %d개 · 실행 %d회" % (
                res.get("safe_commands", 0), res.get("total_commands", 0), res.get("total_invocations", 0),
                res.get("separate_startup_ms", 0.0), res.get("batched_startup_ms", 0.0),
                res.get("saved_startup_ms", 0.0), res.get("saved_pct", 0.0),
                len(res.get("batch_sessions") or []), res.get("executed_target_commands", 0),
            ))
            for s in res.get("batch_sessions") or []:
                print("  - %s (%s) %d회 → 배치 기동 %.1fms · 절감 %.1fms" % (
                    s["session_id"], s["family"], s["invocations"], s["est_batch_startup_ms"], s["est_saved_startup_ms"]))
            for e in (res.get("excluded") or [])[:5]:
                print("  제외: %s (%s)" % (e["cmd"][:70], e["reason"]))
            sv = res.get("sample_verification")
            if sv:
                print("  샘플 검증: %s 실측 %.1fms / 기본 %.0fms (%.2f배, 허용=%s) · 대상 명령 실행 %d" % (
                    sv.get("cmd"), sv.get("measured_ms", 0.0), sv.get("default_ms", 0.0),
                    sv.get("ratio", 0.0), sv.get("within_tolerance"), sv.get("target_commands_executed", 0)))
            if res.get("reasons"):
                print("  사유: " + ",".join(str(x) for x in res["reasons"]))
        return 0 if res.get("ok") else 1

    if cmd == "rebalance":
        sc_path = _arg_val(rest, "--scorecard", DEFAULT_SCORECARD)
        qd_path = _arg_val(rest, "--queue-db", DEFAULT_QUEUE_DB)
        scorecard, sc_err = load_scorecard(sc_path)
        if scorecard is None:
            print("스코어카드 읽기 실패: %s (%s)" % (sc_path, sc_err))
            return 2
        qs = summarize_queue_db(qd_path)
        res = recommend_rebalance_plan(scorecard, qs)
        if as_json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            for line in _rebalance_lines(res):
                print(line)
        return 0 if res.get("ok") else 1

    print("알 수 없는 명령: %s" % cmd)
    print(_USAGE)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
