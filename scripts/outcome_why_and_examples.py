#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""결과 중심 재검증 + 변경 이유 원장 + 규칙·예시 묶음 (기가팩토리 50선 흡수 2·32·37번).

- 2번  결과 중심 재검증 : verify_outcome(spec)  — rc=0 만으로 PASS 금지, 실제 결과 확인
- 32번 변경 이유 원장   : format_why_entry(change) — {ts,target,what,why,who,rollback_key} 1줄 검증·포맷
- 37번 규칙+예시 묶음   : get_rule_with_example(rule_key) — 규칙 6종 + 좋은 예/나쁜 예 1쌍

순수 Python stdlib · 읽기 전용(운영 상태 쓰기 0) · LLM 0 · 네트워크 0.
롤백: 환경변수 OUTCOME_WHY_EX_V1=0 → 아무것도 읽지 않고 ROLLBACK_SAFE_STOP (rc 0).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCHEMA = "outcome_why_ex_v1"
VERSION = "1.0"
FLAG = "OUTCOME_WHY_EX_V1"
CAUSAL_FLAG = "CAUSAL_TRACE_V1"
CAUSAL_SCHEMA = "outcome_causal_trace_v1"
CAUSAL_FIELDS: Tuple[str, ...] = ("causal_id", "source", "prev_sha", "cur_sha", "stale_docs", "stale_tickets", "event_at", "observed_at", "stage", "mode")
CAUSAL_LEGACY_FIELDS: Tuple[str, ...] = ("source", "prev_sha", "cur_sha", "stale_docs", "stale_tickets", "event_at", "observed_at")
CAUSAL_STAGES: Tuple[str, ...] = ("ticket", "exec", "check", "receipt")
CAUSAL_MODES: Tuple[str, ...] = ("live", "mock")
KST = timezone(timedelta(hours=9))

MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_FIELD_LEN = 400
MAX_ROLLBACK_LEN = 120

WHY_FIELDS: Tuple[str, ...] = ("ts", "target", "what", "why", "who", "rollback_key")
RULE_KEYS: Tuple[str, ...] = (
    "waste_guard",
    "core_lock",
    "app_isolation",
    "outcome_first",
    "alarmed_bridge",
    "single_intake",
)

VERDICT_OK = "OUTCOME_OK"
VERDICT_FAKE = "FAKE_SUCCESS"
VERDICT_FAILED = "OUTCOME_FAILED"
VERDICT_INVALID = "INVALID_SPEC"
VERDICT_ROLLBACK = "ROLLBACK_SAFE_STOP"

_ROLLBACK_VALUES = {"0", "false", "off", "no", "disable", "disabled"}


# ---------------------------------------------------------------------------
# 공통: 플래그·롤백·유틸
# ---------------------------------------------------------------------------
def flag_on(env: Optional[Dict[str, str]] = None) -> bool:
    """OUTCOME_WHY_EX_V1 기본 1. 0/false/off/no면 비활성(롤백)."""
    src = os.environ if env is None else env
    raw = str(src.get(FLAG, "1")).strip().lower()
    if raw in _ROLLBACK_VALUES:
        return False
    return True


def causal_flag_on(env: Optional[Dict[str, str]] = None) -> bool:
    """CAUSAL_TRACE_V1 기본 1. 0/false/off/no면 기존 6칸 원장 포맷 그대로 유지."""
    src = os.environ if env is None else env
    raw = str(src.get(CAUSAL_FLAG, "1")).strip().lower()
    return raw not in _ROLLBACK_VALUES


def _now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _rollback_result(api: str) -> Dict[str, Any]:
    return {
        "ok": False,
        "status": VERDICT_ROLLBACK,
        "verdict": VERDICT_ROLLBACK,
        "rollback": True,
        "api": api,
        "flag": FLAG,
        "fake_success": False,
        "reasons": [VERDICT_ROLLBACK],
        "errors": [],
        "line": "",
        "checked": 0,
        "passed": 0,
        "total": 0,
        "checks": [],
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _load_json_limited(path: Path, max_bytes: int = MAX_JSON_BYTES) -> Tuple[Any, str]:
    """JSON 파일을 크기 제한·OSError 안전하게 읽는다. (값, 오류코드)."""
    try:
        if not path.exists():
            return None, "missing"
        if not path.is_file():
            return None, "not_file"
        size = path.stat().st_size
        if size > max_bytes:
            return None, "too_large"
        with path.open("r", encoding="utf-8") as f:
            return json.load(f), ""
    except OSError as e:
        return None, "os_error:" + type(e).__name__
    except (ValueError, UnicodeDecodeError):
        return None, "json_error"


def _dig(obj: Any, key: str) -> Tuple[bool, Any]:
    """점(.) 구분 키로 중첩 dict/list 탐색. (found, value)."""
    cur = obj
    for part in key.split("."):
        if isinstance(cur, dict):
            if part not in cur:
                return False, None
            cur = cur[part]
        elif isinstance(cur, list):
            if not part.isdigit():
                return False, None
            idx = int(part)
            if idx < 0 or idx >= len(cur):
                return False, None
            cur = cur[idx]
        else:
            return False, None
    return True, cur


# ---------------------------------------------------------------------------
# 2번 — 결과 중심 재검증
# ---------------------------------------------------------------------------
def _eval_check(c: Dict[str, Any]) -> Dict[str, Any]:
    """결과 조건 1개 평가. 예외로 죽지 않고 ok=False + detail 로 돌려준다."""
    ctype = str(c.get("type", "")).strip() if isinstance(c, dict) else ""
    out: Dict[str, Any] = {"type": ctype or "unknown", "ok": False, "detail": ""}
    if not isinstance(c, dict):
        out["detail"] = "check_not_dict"
        return out

    if ctype == "file_exists":
        raw = c.get("path")
        if not isinstance(raw, str) or not raw.strip():
            out["detail"] = "missing_path"
            return out
        p = Path(raw).expanduser()
        try:
            exists = p.is_file()
            size = p.stat().st_size if exists else -1
        except OSError as e:
            exists, size = False, -1
            out["detail"] = "os_error:" + type(e).__name__
            return out
        min_bytes = c.get("min_bytes")
        if min_bytes is not None and not _is_int(min_bytes):
            out["detail"] = "invalid_min_bytes"
            return out
        ok = exists and (min_bytes is None or size >= min_bytes)
        out["ok"] = bool(ok)
        out["detail"] = "exists=%s size=%d%s" % (
            exists,
            size if exists else -1,
            "" if min_bytes is None else " min_bytes=%d" % min_bytes,
        )
        return out

    if ctype == "hash_changed":
        raw = c.get("path")
        before = c.get("before_sha")
        after = c.get("after_sha")
        if not isinstance(raw, str) or not raw.strip():
            out["detail"] = "missing_path"
            return out
        if not isinstance(before, str) or not before.strip():
            out["detail"] = "missing_before_sha"
            return out
        p = Path(raw).expanduser()
        try:
            if not p.is_file():
                out["detail"] = "missing_or_not_file"
                return out
            cur = _sha256_file(p)
        except OSError as e:
            out["detail"] = "os_error:" + type(e).__name__
            return out
        b = before.strip().lower()
        cur_l = cur.lower()
        if b in ("absent", "none", "-", ""):
            ok = bool(cur)
        else:
            ok = cur_l != b
        if ok and isinstance(after, str) and after.strip():
            ok = cur_l == after.strip().lower()
        out["ok"] = bool(ok)
        out["detail"] = "now=%s before=%s" % (cur[:16] + "…", b[:16] + "…")
        return out

    if ctype == "key_exists":
        raw = c.get("path")
        key = c.get("key")
        if not isinstance(raw, str) or not raw.strip():
            out["detail"] = "missing_path"
            return out
        if not isinstance(key, str) or not key.strip():
            out["detail"] = "missing_key"
            return out
        data, err = _load_json_limited(Path(raw).expanduser())
        if err:
            out["detail"] = "json_" + err
            return out
        found, val = _dig(data, key.strip())
        ok = found
        if ok and "expect" in c:
            ok = val == c.get("expect")
            if not ok:
                out["detail"] = "key=%s expect_mismatch" % key
            else:
                out["detail"] = "key=%s found=true expect_match" % key
        elif ok:
            out["detail"] = "key=%s found=true" % key
        if not found:
            out["detail"] = "key=%s found=false" % key
        out["ok"] = bool(ok)
        return out

    if ctype == "count":
        raw = c.get("path")
        what = c.get("what", "file_lines")
        if not isinstance(raw, str) or not raw.strip():
            out["detail"] = "missing_path"
            return out
        cond_keys = [k for k in ("eq", "min", "max") if k in c]
        if not cond_keys:
            out["detail"] = "missing_count_condition"
            return out
        for k in cond_keys:
            if not _is_int(c.get(k)):
                out["detail"] = "invalid_%s" % k
                return out
        p = Path(raw).expanduser()
        n: Optional[int] = None
        try:
            if what == "file_lines":
                if not p.is_file():
                    out["detail"] = "missing_or_not_file"
                    return out
                with p.open("rb") as f:
                    n = sum(1 for _ in f)
            elif what == "dir_entries":
                if not p.is_dir():
                    out["detail"] = "missing_or_not_dir"
                    return out
                n = len(list(p.iterdir()))
            elif what == "json_list":
                data, err = _load_json_limited(p)
                if err:
                    out["detail"] = "json_" + err
                    return out
                key = c.get("key")
                if isinstance(key, str) and key.strip():
                    found, val = _dig(data, key.strip())
                    if not found:
                        out["detail"] = "key_not_found"
                        return out
                    data = val
                if not isinstance(data, list):
                    out["detail"] = "not_a_list"
                    return out
                n = len(data)
            else:
                out["detail"] = "unknown_what:%s" % what
                return out
        except OSError as e:
            out["detail"] = "os_error:" + type(e).__name__
            return out
        ok = True
        if "eq" in c and n != c["eq"]:
            ok = False
        if "min" in c and n < c["min"]:
            ok = False
        if "max" in c and n > c["max"]:
            ok = False
        out["ok"] = bool(ok)
        out["detail"] = "what=%s n=%d %s" % (what, n, "cond=" + ",".join(cond_keys))
        return out

    out["detail"] = "unknown_check_type:%s" % (ctype or "empty")
    return out


def verify_outcome(spec: Dict[str, Any]) -> Dict[str, Any]:
    """rc=0 만으로 PASS 주지 않는다. 실제 결과(파일·해시·키·건수)까지 확인해 판정.

    spec = {
      "rc": int,                       # 실행 종료코드
      "label": str(선택),
      "checks": [                      # 최소 1개 필수 — 없으면 rc=0 이어도 FAKE_SUCCESS
        {"type": "file_exists", "path": "...", "min_bytes": 1(선택)},
        {"type": "hash_changed", "path": "...", "before_sha": "<hex|absent>", "after_sha": "(선택)"},
        {"type": "key_exists", "path": "<json>", "key": "a.b", "expect": (선택)},
        {"type": "count", "path": "...", "what": "file_lines|dir_entries|json_list",
         "key": "(json_list 선택)", "eq"|"min"|"max": int},
      ]
    }
    판정:
      OUTCOME_OK    : rc==0 이고 결과 조건이 1개 이상 있으며 전부 통과
      FAKE_SUCCESS  : rc==0 인데 결과 조건이 없거나 하나라도 실패 (가짜 성공 차단)
      OUTCOME_FAILED: rc!=0 (결과 조건과 무관하게 실패)
      INVALID_SPEC  : spec 형식 오류 (판정 불가)
    """
    if not flag_on():
        return _rollback_result("verify_outcome")

    errors: List[str] = []
    if not isinstance(spec, dict):
        return {
            "ok": False,
            "verdict": VERDICT_INVALID,
            "fake_success": False,
            "rc": None,
            "checked": 0,
            "passed": 0,
            "total": 0,
            "checks": [],
            "reasons": ["SPEC_NOT_DICT"],
            "errors": ["SPEC_NOT_DICT"],
            "checked_at": _now_iso(),
            "schema": SCHEMA,
        }

    rc = spec.get("rc")
    if not _is_int(rc):
        errors.append("RC_NOT_INT")
    checks = spec.get("checks")
    if checks is None:
        checks = []
    if not isinstance(checks, list):
        errors.append("CHECKS_NOT_LIST")
        checks = []
    for i, c in enumerate(checks):
        if not isinstance(c, dict):
            errors.append("CHECK_NOT_DICT:%d" % i)

    if errors:
        return {
            "ok": False,
            "verdict": VERDICT_INVALID,
            "fake_success": False,
            "rc": rc if _is_int(rc) else None,
            "checked": 0,
            "passed": 0,
            "total": 0,
            "checks": [],
            "reasons": list(errors),
            "errors": errors,
            "checked_at": _now_iso(),
            "schema": SCHEMA,
        }

    evaluated: List[Dict[str, Any]] = []
    reasons: List[str] = []
    for i, c in enumerate(checks):
        r = _eval_check(c)
        r["index"] = i
        evaluated.append(r)
        if not r["ok"]:
            reasons.append("check[%d] %s 실패: %s" % (i, r["type"], r["detail"]))

    total = len(evaluated)
    passed = sum(1 for r in evaluated if r["ok"])

    if rc != 0:
        verdict = VERDICT_FAILED
        ok = False
        fake = False
        if not reasons:
            reasons = ["rc=%d (실행 실패)" % rc]
        else:
            reasons.insert(0, "rc=%d (실행 실패)" % rc)
    elif total == 0:
        verdict = VERDICT_FAKE
        ok = False
        fake = True
        reasons = ["rc=0 이지만 결과 조건이 없음 (NO_OUTCOME_CHECK)"]
    elif passed == total:
        verdict = VERDICT_OK
        ok = True
        fake = False
    else:
        verdict = VERDICT_FAKE
        ok = False
        fake = True

    result: Dict[str, Any] = {
        "ok": ok,
        "verdict": verdict,
        "fake_success": fake,
        "rc": rc,
        "checked": total,
        "passed": passed,
        "total": total,
        "checks": evaluated,
        "reasons": reasons,
        "errors": [],
        "checked_at": _now_iso(),
        "schema": SCHEMA,
    }
    if isinstance(spec.get("label"), str) and spec["label"].strip():
        result["label"] = spec["label"].strip()
    return result


# ---------------------------------------------------------------------------
# 32번 — 변경 이유 원장 1줄
# ---------------------------------------------------------------------------
def _norm_ts(v: str) -> Optional[str]:
    s = v.strip()
    if not s:
        return None
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.isoformat(timespec="seconds")


def format_why_entry(change: Dict[str, Any]) -> Dict[str, Any]:
    """핵심 파일 변경 이유를 {ts,target,what,why,who,rollback_key} 표준 1줄로 검증·포맷.

    반환: {"ok": bool, "line": "ts=… | target=… | what=… | why=… | who=… | rollback_key=…",
           "errors": [...], "missing": [...], "fields": {...}}
    - 6칸 모두 필수(누락·빈 값 반려)
    - 개행은 공백 1칸으로 접어 항상 1줄 보장, 구분자 `|` 는 값 안에서 `/` 로 치환
    - ts 는 ISO 8601 로 정규화(시간대 없으면 KST), rollback_key 는 공백 없는 `X=0`/경로/키 형식
    """
    if not flag_on():
        return _rollback_result("format_why_entry")

    if not isinstance(change, dict):
        return {
            "ok": False,
            "line": "",
            "errors": ["NOT_DICT"],
            "missing": list(WHY_FIELDS),
            "fields": {},
            "field_order": list(WHY_FIELDS),
        }

    missing = [
        f
        for f in WHY_FIELDS
        if f not in change
        or change[f] is None
        or (isinstance(change[f], str) and not change[f].strip())
    ]
    errors: List[str] = []
    if missing:
        errors.append("MISSING_FIELDS:" + ",".join(missing))

    vals: Dict[str, str] = {}
    for f in WHY_FIELDS:
        if f in missing:
            continue
        v = change[f]
        if not isinstance(v, str):
            errors.append("TYPE_%s" % f.upper())
            continue
        s = " ".join(v.replace("\r", " ").replace("\n", " ").replace("\t", " ").split())
        if "|" in s:
            s = s.replace("|", "/")
        if len(s) > MAX_FIELD_LEN:
            errors.append("TOO_LONG_%s" % f.upper())
            s = s[:MAX_FIELD_LEN]
        vals[f] = s

    if "ts" in vals:
        ts_norm = _norm_ts(vals["ts"])
        if ts_norm is None:
            errors.append("TS_FORMAT")
        else:
            vals["ts"] = ts_norm

    if "rollback_key" in vals:
        rk = vals["rollback_key"]
        if " " in rk or len(rk) > MAX_ROLLBACK_LEN or not any(ch in rk for ch in "=/:@"):
            errors.append("ROLLBACK_KEY_FORMAT")
        if "=" in rk:
            k, _, v = rk.partition("=")
            if not k.strip() or not v.strip():
                errors.append("ROLLBACK_KEY_FORMAT")

    if "who" in vals and len(vals["who"]) > 64:
        errors.append("WHO_TOO_LONG")

    ok = not errors
    line = " | ".join("%s=%s" % (f, vals.get(f, "")) for f in WHY_FIELDS) if ok else ""
    return {
        "ok": ok,
        "line": line,
        "errors": errors,
        "missing": missing,
        "fields": vals if ok else {},
        "field_order": list(WHY_FIELDS),
    }


def parse_why_entry(line: str) -> Optional[Dict[str, str]]:
    """format_why_entry 가 만든 1줄을 6칸 dict 로 되돌린다(왕복 검증용)."""
    if not isinstance(line, str) or "\n" in line or "\r" in line:
        return None
    parts = line.split(" | ")
    if len(parts) != len(WHY_FIELDS):
        return None
    out: Dict[str, str] = {}
    for part in parts:
        if "=" not in part:
            return None
        k, v = part.split("=", 1)
        if k in out:
            return None
        out[k] = v
    if tuple(out.keys()) != WHY_FIELDS:
        return None
    return out


def _clean_causal_token(v: Any) -> str:
    s = " ".join(str(v or "").replace("\r", " ").replace("\n", " ").replace("\t", " ").split())
    return s.replace("|", "/")[:MAX_FIELD_LEN]


def derive_causal_id(causal: Dict[str, Any]) -> str:
    """261231-700: 티켓->실행->검사->영수증 공통 추적번호. 명시 causal_id/trace_id 우선,
    없으면 source|prev|cur|event_at 결정적 해시라 단계가 달라도 같은 번호가 나온다."""
    explicit = _clean_causal_token(causal.get("causal_id") or causal.get("trace_id"))
    if explicit:
        return explicit.replace(" ", "_").replace("=", "_").replace(",", "_")
    seed = "|".join(_clean_causal_token(causal.get(k)) for k in ("source", "prev_sha", "cur_sha", "event_at"))
    return "ct-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def format_causal_trace(
    change: Dict[str, Any],
    causal: Optional[Dict[str, Any]] = None,
    env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """기존 6칸 원장(format_why_entry)을 100% 유지하면서 STALE 인과 추적(SHA→문서→열린 티켓)을 결합한다."""
    base = format_why_entry(change)
    if not causal_flag_on(env):
        out = dict(base)
        out["causal_status"] = "CAUSAL_TRACE_DISABLED"
        out["causal_flag"] = "%s=0" % CAUSAL_FLAG
        out["causal_line"] = ""
        out["causal"] = None
        return out
    if not base.get("ok"):
        out = dict(base)
        out["causal_status"] = "BASE_WHY_INVALID"
        out["causal_flag"] = "%s=1" % CAUSAL_FLAG
        out["causal_line"] = ""
        out["causal"] = None
        return out
    if not isinstance(causal, dict):
        out = dict(base)
        out["ok"] = False
        out["causal_status"] = "CAUSAL_CHAIN_BROKEN"
        out["causal_flag"] = "%s=1" % CAUSAL_FLAG
        out["errors"] = list(base.get("errors") or []) + ["CAUSAL_NOT_DICT"]
        out["causal_line"] = ""
        out["causal"] = None
        return out
    causal_id = derive_causal_id(causal)
    stage = _clean_causal_token(causal.get("stage") or "exec").lower()
    mode = _clean_causal_token(causal.get("mode") or "live").lower()
    source = _clean_causal_token(causal.get("source"))
    prev_sha = _clean_causal_token(causal.get("prev_sha"))
    cur_sha = _clean_causal_token(causal.get("cur_sha"))
    ev_at = _norm_ts(str(causal.get("event_at") or ""))
    obs_at = _norm_ts(str(causal.get("observed_at") or ""))
    raw_docs = causal.get("stale_docs") if isinstance(causal.get("stale_docs"), list) else []
    raw_tix = causal.get("stale_tickets") if isinstance(causal.get("stale_tickets"), list) else []
    docs = [_clean_causal_token(x).replace(",", ";") for x in raw_docs if _clean_causal_token(x)]
    tix = [_clean_causal_token(x).replace(",", ";") for x in raw_tix if _clean_causal_token(x)]
    c_errs: List[str] = []
    if not source:
        c_errs.append("CAUSAL_MISSING_SOURCE")
    if not prev_sha or not cur_sha or prev_sha == cur_sha:
        c_errs.append("CAUSAL_SHA_UNCHANGED_OR_MISSING")
    if not ev_at or not obs_at:
        c_errs.append("CAUSAL_MISSING_DUAL_TIMES")
    if stage not in CAUSAL_STAGES:
        c_errs.append("CAUSAL_BAD_STAGE")
    if mode not in CAUSAL_MODES:
        c_errs.append("CAUSAL_BAD_MODE")
    if c_errs:
        out = dict(base)
        out["ok"] = False
        out["causal_status"] = "CAUSAL_CHAIN_BROKEN"
        out["causal_flag"] = "%s=1" % CAUSAL_FLAG
        out["errors"] = list(base.get("errors") or []) + c_errs
        out["causal_line"] = ""
        out["causal"] = None
        return out
    c_rec = {
        "schema": CAUSAL_SCHEMA,
        "causal_id": causal_id,
        "trace_id": causal_id,
        "source": source,
        "prev_sha": prev_sha,
        "cur_sha": cur_sha,
        "stale_docs": docs,
        "stale_tickets": tix,
        "event_at": ev_at,
        "observed_at": obs_at,
        "stage": stage,
        "mode": mode,
    }
    c_line = " | ".join([
        "causal_id=%s" % causal_id,
        "source=%s" % source,
        "prev_sha=%s" % prev_sha,
        "cur_sha=%s" % cur_sha,
        "stale_docs=%s" % ",".join(docs),
        "stale_tickets=%s" % ",".join(tix),
        "event_at=%s" % ev_at,
        "observed_at=%s" % obs_at,
        "stage=%s" % stage,
        "mode=%s" % mode,
    ])
    out = dict(base)
    out["causal_status"] = "CAUSAL_OK"
    out["causal_flag"] = "%s=1" % CAUSAL_FLAG
    out["causal_line"] = c_line
    out["causal"] = c_rec
    out["causal_id"] = causal_id
    out["trace_id"] = causal_id
    return out


def parse_causal_trace(line: str) -> Optional[Dict[str, Any]]:
    """format_causal_trace 가 만든 1줄 인과 추적을 dict 로 되돌린다(왕복 검증용)."""
    if not isinstance(line, str) or "\n" in line or "\r" in line:
        return None
    parts = line.split(" | ")
    if len(parts) not in (len(CAUSAL_FIELDS), len(CAUSAL_LEGACY_FIELDS)):
        return None
    raw: Dict[str, str] = {}
    for part in parts:
        if "=" not in part:
            return None
        k, v = part.split("=", 1)
        if k in raw:
            return None
        raw[k] = v
    if tuple(raw.keys()) not in (CAUSAL_FIELDS, CAUSAL_LEGACY_FIELDS):
        return None
    return {
        "causal_id": raw.get("causal_id", ""),
        "trace_id": raw.get("causal_id", ""),
        "source": raw["source"],
        "prev_sha": raw["prev_sha"],
        "cur_sha": raw["cur_sha"],
        "stale_docs": [x for x in raw["stale_docs"].split(",") if x],
        "stale_tickets": [x for x in raw["stale_tickets"].split(",") if x],
        "event_at": raw["event_at"],
        "observed_at": raw["observed_at"],
        "stage": raw.get("stage", ""),
        "mode": raw.get("mode", ""),
    }


# ---------------------------------------------------------------------------
# 37번 — 규칙 + 좋은 예/나쁜 예 1쌍
# ---------------------------------------------------------------------------
RULES: Dict[str, Dict[str, str]] = {
    "waste_guard": {
        "title": "낭비 금지 3원칙 (잠금 2회·반복 읽기 금지·무거운 실험 금지)",
        "rule": (
            "잠금 충돌은 최대 2회(30초)만 확인하고 바로 HOLD로 반납한다. 같은 파일·폴더는 한 실행에서 한 번만 "
            "읽고 재사용하며, 무거운 A/B 벤치마크 반복 대신 최소 델타 + 문법/단위검사로 끝낸다."
        ),
        "good_example": (
            "`core_lock.py status` 1회 확인 → 겹침 → 30초 뒤 1회 더 확인 → 그래도 겹치면 "
            "HOLD 3줄(사유/선행 ID/해제 조건)로 반납하고 다음 일로 이동."
        ),
        "bad_example": (
            "`core_lock.py status`를 20회 폴링하며 5분 대기 → 같은 파일을 3번 통째로 다시 읽고 → "
            "대용량 A/B 벤치를 10회 반복해 CPU를 태운 뒤 보고."
        ),
        "source": "waste_guard_3rules.txt (전 에이전트 공통 규칙)",
    },
    "core_lock": {
        "title": "핵심 파일 잠금·백업·롤백 가드 순서",
        "rule": (
            "보호 핵심 파일(queue_board.py·work_core.py·server.py·shift.html·0444 파일)은 수정 전 "
            "`core_lock.py unlock --who <ID> --minutes N` → `.bak_<ID>` 백업 → `=0` 롤백 가드 → "
            "`py_compile` → `relock` 순서만. 잠금 확인 없는 편집·chmod 강제 수정·강제 해제는 금지."
        ),
        "good_example": (
            "`core_lock.py unlock --who slot3 --minutes 25` → `cp -p queue_board.py queue_board.py.bak_slot3` "
            "→ 수정 → `python3 -m py_compile queue_board.py` → `core_lock.py relock queue_board.py` → "
            "`ok:true`, `chmod:444` 확인."
        ),
        "bad_example": (
            "`chmod 644 queue_board.py` 후 잠금 확인 없이 바로 저장하고, `relock` 없이 '수정 완료'라고 보고 "
            "(다른 슬롯이 같은 파일을 동시에 고쳐 충돌)."
        ),
        "source": "BOOT.md 2항 · N100_MAP.md 3항",
    },
    "app_isolation": {
        "title": "앱 경계 격리 (남의 앱 파일·DB·계정 침범 금지)",
        "rule": (
            "교번표·공부앱·음악앱·투자·대시보드는 자기 파일·자기 state·자기 계정 경계 안에서만 고친다. "
            "다른 앱 DB·설정·개인문서 열람과 공부앱에 투자 내용 혼입은 금지, 공용 모듈은 계약(인터페이스)으로만 "
            "호출하고 내부를 직접 바꾸지 않는다."
        ),
        "good_example": (
            "공부앱 화면 수정은 study-app 파일과 전용 state만 바꾸고, 공용 테마 토큰은 theme_tokens 계약 함수로 "
            "읽어 쓴다. 투자·교번표 DB는 열지 않는다."
        ),
        "bad_example": (
            "교번표 앱 작업하면서 투자 state.db를 직접 열어 테이블을 추가하고, 공부앱에 '주식 타점' 메뉴를 넣고, "
            "공용 queue_board.py를 import해 내부 변수를 직접 바꾼다."
        ),
        "source": "공부앱 투자 내용 금지 · 개인문서 열람 금지 · 앱 모듈 경계",
    },
    "outcome_first": {
        "title": "결과 중심 재검증 — rc=0 이어도 결과를 따로 확인",
        "rule": (
            "완료는 rc=0 로그가 아니라 실제 결과로 판정한다. 파일 존재·해시 변경·키 존재·건수 조건 중 최소 1개를 "
            "확인해 전부 통과했을 때만 OUTCOME_OK, rc=0인데 결과가 그대로면 FAKE_SUCCESS로 차단한다."
        ),
        "good_example": (
            "스크립트가 rc=0을 내면 대상 파일 sha256 전후 비교 + JSON 키 존재 + 건수 조건을 verify_outcome(spec)에 "
            "넣어 전부 통과했을 때만 완료 보고."
        ),
        "bad_example": (
            "rc=0만 보고 '완료했습니다'라고 적었는데, 대상 파일 해시는 실행 전과 똑같고 산출물이 하나도 안 생김 "
            "(FAKE_SUCCESS로 차단돼야 할 상황)."
        ),
        "source": "기가팩토리 흡수 2번 · rc_ok_false_artifact",
    },
    "alarmed_bridge": {
        "title": "경보기 달린 호환 다리 — 옛 입구는 기록하며 위임",
        "rule": (
            "옛 입구는 지우지 말고 새 구조로 위임하는 래퍼(alarmed_bridge.py, 롤백 ALARMED_BRIDGE_V1=0)로 감싼다. "
            "래퍼는 호출자(file:line·caller)와 시각을 1줄 JSONL로 남기고, zero_hit_days>=N일 때만 퇴장 판정한다."
        ),
        "good_example": (
            "옛 함수 호출이 래퍼를 거쳐 새 구현으로 위임되고, 호출자 worker.py:12가 1줄 JSONL로 기록됨 → "
            "7일 0호출 → '퇴장 가능' 판정."
        ),
        "bad_example": (
            "옛 함수를 호출 기록 없이 삭제하거나 `= new_func` 한 줄 별칭만 붙여, 누가 아직 쓰는지 알 수 없게 만든다."
        ),
        "source": "REPORT_NEXT2_ALARMED_BRIDGE.md · 흡수 24번",
    },
    "single_intake": {
        "title": "단일 접수 — 큐 정본 한 곳, 중복 티켓 금지",
        "rule": (
            "작업 접수는 큐 정본(queue.db) 한 곳으로만 한다. 같은 요청은 지문 비교 후 기존 티켓에 댓글 1줄로 붙이고"
            "(중복 티켓 금지), 상태 변경은 파일 수동 편집이 아니라 queue_board.py 정식 경로로만 한다."
        ),
        "good_example": (
            "주문서 1건 도착 → 지문 비교 → 같은 요청이면 기존 티켓에 request_id=… 댓글 1줄 → queue.db 행 확인 뒤 "
            "MERGED 보고. 새 요청이면 티켓 1장 CREATED 확인."
        ),
        "bad_example": (
            "같은 요청을 파일 복사로 티켓 2장 만들고, queue.db·색인 갱신 없이 '완료'로 적고, queue_board.py를 "
            "건너뛰고 폴더의 .md만 손으로 고친다."
        ),
        "source": "REPORT_NEXT_INTAKE_5FIELDS_WIRE.md · 흡수 17번",
    },
}


def get_rule_with_example(rule_key: str) -> Dict[str, Any]:
    """규칙 문장 + 좋은 예/나쁜 예 1쌍을 함께 반환한다(37번)."""
    if not flag_on():
        return _rollback_result("get_rule_with_example")
    if not isinstance(rule_key, str) or rule_key.strip() not in RULES:
        return {
            "ok": False,
            "error": "UNKNOWN_RULE_KEY",
            "rule_key": rule_key if isinstance(rule_key, str) else None,
            "available": list(RULE_KEYS),
        }
    key = rule_key.strip()
    r = RULES[key]
    return {
        "ok": True,
        "rule_key": key,
        "title": r["title"],
        "rule": r["rule"],
        "good_example": r["good_example"],
        "bad_example": r["bad_example"],
        "examples": 1,
        "source": r["source"],
    }


def list_rules() -> List[str]:
    return list(RULE_KEYS)


# ---------------------------------------------------------------------------
# 실측 1회 (verify) — 임시 폴더에서만 파일을 만들고 운영 상태는 안 건드림
# ---------------------------------------------------------------------------
def run_verify() -> Dict[str, Any]:
    t0 = time.time()
    if not flag_on():
        return {"ok": False, "status": VERDICT_ROLLBACK, "flag": FLAG, "checked_at": _now_iso()}

    with tempfile.TemporaryDirectory(prefix="outcome_why_ex_") as td:
        base = Path(td)
        target = base / "artifact.txt"
        target.write_text("V1 초기 내용\n", encoding="utf-8")
        before_sha = _sha256_file(target)
        out_json = base / "result.json"
        out_json.write_text(json.dumps({"status": "pending", "items": []}), encoding="utf-8")

        fake_spec = {
            "rc": 0,
            "label": "가짜 성공: rc=0 인데 파일 미변경",
            "checks": [
                {"type": "hash_changed", "path": str(target), "before_sha": before_sha},
                {"type": "file_exists", "path": str(target), "min_bytes": 1},
            ],
        }
        fake = verify_outcome(fake_spec)

        # 이제 실제로 결과가 바뀐 상황을 만든다
        target.write_text("V2 결과물\n둘째 줄\n셋째 줄\n", encoding="utf-8")
        out_json.write_text(
            json.dumps({"status": "done", "items": [1, 2, 3]}), encoding="utf-8"
        )
        real_spec = {
            "rc": 0,
            "label": "실제 통과: rc=0 + 결과 4종 전부 확인",
            "checks": [
                {"type": "hash_changed", "path": str(target), "before_sha": before_sha},
                {"type": "file_exists", "path": str(target), "min_bytes": 1},
                {"type": "key_exists", "path": str(out_json), "key": "status", "expect": "done"},
                {"type": "count", "path": str(out_json), "what": "json_list", "key": "items", "eq": 3},
            ],
        }
        real = verify_outcome(real_spec)

        rules_out: List[Dict[str, Any]] = []
        for k in RULE_KEYS:
            r = get_rule_with_example(k)
            rules_out.append(
                {
                    "rule_key": k,
                    "ok": r.get("ok", False),
                    "title": r.get("title", ""),
                    "rule": r.get("rule", ""),
                    "good_example": r.get("good_example", ""),
                    "bad_example": r.get("bad_example", ""),
                }
            )

    rules_ok = sum(1 for r in rules_out if r["ok"] and r["good_example"] and r["bad_example"])
    all_expected = (
        fake.get("verdict") == VERDICT_FAKE
        and fake.get("fake_success") is True
        and fake.get("ok") is False
        and real.get("verdict") == VERDICT_OK
        and real.get("ok") is True
        and real.get("passed") == 4
        and rules_ok == len(RULE_KEYS)
    )
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "flag": FLAG,
        "flag_on": True,
        "checked_at": _now_iso(),
        "elapsed_ms": int((time.time() - t0) * 1000),
        "fake_success_demo": fake,
        "real_pass_demo": real,
        "rules_total": len(RULE_KEYS),
        "rules_ok": rules_ok,
        "rules": rules_out,
        "all_expected": bool(all_expected),
        "ok": bool(all_expected),
    }


def _print_verify_text(res: Dict[str, Any]) -> None:
    print("=== 결과 중심 재검증 실측 (2·32·37번 흡수) ===")
    if not res.get("flag_on", False):
        print("상태:", res.get("status", VERDICT_ROLLBACK), "(OUTCOME_WHY_EX_V1=0)")
        return
    f = res["fake_success_demo"]
    r = res["real_pass_demo"]
    print("1) 가짜 성공 차단 : verdict=%s ok=%s fake_success=%s (%d/%d 통과)" % (
        f["verdict"], f["ok"], f["fake_success"], f["passed"], f["total"]))
    for x in f["reasons"]:
        print("   -", x)
    print("2) 실제 통과      : verdict=%s ok=%s (%d/%d 통과)" % (
        r["verdict"], r["ok"], r["passed"], r["total"]))
    for c in r["checks"]:
        print("   -", c["type"], "ok=%s" % c["ok"], c["detail"])
    print("3) 규칙 6종 규칙+예시: %d/%d" % (res["rules_ok"], res["rules_total"]))
    for rr in res["rules"]:
        print("   [%s] %s" % (rr["rule_key"], rr["title"]))
        print("      규칙    :", rr["rule"])
        print("      좋은 예 :", rr["good_example"])
        print("      나쁜 예 :", rr["bad_example"])
    print("전체 기대 일치:", "PASS" if res["all_expected"] else "FAIL", "· elapsed_ms=%s" % res["elapsed_ms"])


# ---------------------------------------------------------------------------
# 격리 자체시험 (selftest)
# ---------------------------------------------------------------------------
def run_selftest() -> Dict[str, Any]:
    if not flag_on():
        return {"ok": False, "status": VERDICT_ROLLBACK, "flag": FLAG, "passed": 0, "total": 0, "tests": []}

    tests: List[Dict[str, Any]] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        tests.append({"name": name, "ok": bool(cond), "detail": detail})

    def _with_flag(value: str, fn):
        prev = os.environ.get(FLAG)
        os.environ[FLAG] = value
        try:
            return fn()
        finally:
            if prev is None:
                os.environ.pop(FLAG, None)
            else:
                os.environ[FLAG] = prev

    with tempfile.TemporaryDirectory(prefix="outcome_why_ex_test_") as td:
        base = Path(td)
        f_a = base / "a.txt"
        f_a.write_text("hello\nworld\n", encoding="utf-8")
        sha_a = _sha256_file(f_a)
        f_missing = base / "nope.txt"
        f_json = base / "meta.json"
        f_json.write_text(
            json.dumps({"status": "done", "nested": {"k": {"v": 7}}, "items": [1, 2, 3], "empty": []}),
            encoding="utf-8",
        )
        f_badjson = base / "bad.json"
        f_badjson.write_text("{broken", encoding="utf-8")
        d_dir = base / "dir"
        d_dir.mkdir()
        (d_dir / "1.txt").write_text("x", encoding="utf-8")
        (d_dir / "2.txt").write_text("y", encoding="utf-8")

        # ---- 2번: 가짜 성공 차단 / 실제 통과 ----
        res_fake = verify_outcome(
            {
                "rc": 0,
                "checks": [{"type": "hash_changed", "path": str(f_a), "before_sha": sha_a}],
            }
        )
        check(
            "fake_success_blocked_unchanged_hash",
            res_fake["verdict"] == VERDICT_FAKE and res_fake["fake_success"] and not res_fake["ok"],
            res_fake["verdict"],
        )

        f_a.write_text("hello\nworld\nchanged\n", encoding="utf-8")
        sha_a2 = _sha256_file(f_a)
        res_real = verify_outcome(
            {
                "rc": 0,
                "checks": [
                    {"type": "hash_changed", "path": str(f_a), "before_sha": sha_a},
                    {"type": "hash_changed", "path": str(f_a), "before_sha": sha_a, "after_sha": sha_a2},
                    {"type": "file_exists", "path": str(f_a), "min_bytes": 1},
                    {"type": "key_exists", "path": str(f_json), "key": "nested.k.v", "expect": 7},
                    {"type": "count", "path": str(f_json), "what": "json_list", "key": "items", "eq": 3},
                ],
            }
        )
        check(
            "real_success_pass",
            res_real["verdict"] == VERDICT_OK and res_real["ok"] and res_real["passed"] == 5,
            "%s %d/%d" % (res_real["verdict"], res_real["passed"], res_real["total"]),
        )

        res_absent = verify_outcome(
            {"rc": 0, "checks": [{"type": "hash_changed", "path": str(f_a), "before_sha": "absent"}]}
        )
        check("hash_changed_from_absent_pass", res_absent["verdict"] == VERDICT_OK, res_absent["verdict"])

        res_after_mismatch = verify_outcome(
            {
                "rc": 0,
                "checks": [
                    {"type": "hash_changed", "path": str(f_a), "before_sha": sha_a, "after_sha": "0" * 64}
                ],
            }
        )
        check(
            "hash_after_mismatch_blocked",
            res_after_mismatch["verdict"] == VERDICT_FAKE,
            res_after_mismatch["verdict"],
        )

        res_no_checks = verify_outcome({"rc": 0, "checks": []})
        check(
            "rc0_no_checks_is_fake",
            res_no_checks["verdict"] == VERDICT_FAKE and res_no_checks["fake_success"],
            res_no_checks["verdict"],
        )

        res_rc1 = verify_outcome(
            {"rc": 1, "checks": [{"type": "file_exists", "path": str(f_a)}]}
        )
        check(
            "rc_nonzero_failed_not_fake",
            res_rc1["verdict"] == VERDICT_FAILED and not res_rc1["fake_success"] and not res_rc1["ok"],
            res_rc1["verdict"],
        )

        res_invalid = [
            verify_outcome("not a dict"),
            verify_outcome({"rc": True, "checks": []}),
            verify_outcome({"rc": 0, "checks": "nope"}),
        ]
        check(
            "invalid_spec_handled",
            all(x["verdict"] == VERDICT_INVALID for x in res_invalid),
            ",".join(x["verdict"] for x in res_invalid),
        )

        # ---- 결과 조건 4종 세부 ----
        res_missing = verify_outcome(
            {
                "rc": 0,
                "checks": [
                    {"type": "file_exists", "path": str(f_missing)},
                    {"type": "key_exists", "path": str(f_missing), "key": "a"},
                    {"type": "count", "path": str(f_missing), "what": "file_lines", "min": 1},
                ],
            }
        )
        check(
            "missing_file_checks_fail_not_crash",
            res_missing["verdict"] == VERDICT_FAKE and res_missing["passed"] == 0 and len(res_missing["checks"]) == 3,
            "%s %d/%d" % (res_missing["verdict"], res_missing["passed"], res_missing["total"]),
        )

        res_minbytes = verify_outcome(
            {"rc": 0, "checks": [{"type": "file_exists", "path": str(f_a), "min_bytes": 10 ** 9}]}
        )
        check("file_exists_min_bytes_fail", res_minbytes["verdict"] == VERDICT_FAKE, res_minbytes["verdict"])

        res_key_missing = verify_outcome(
            {"rc": 0, "checks": [{"type": "key_exists", "path": str(f_json), "key": "nested.nope"}]}
        )
        res_key_expect = verify_outcome(
            {"rc": 0, "checks": [{"type": "key_exists", "path": str(f_json), "key": "status", "expect": "x"}]}
        )
        res_key_badjson = verify_outcome(
            {"rc": 0, "checks": [{"type": "key_exists", "path": str(f_badjson), "key": "a"}]}
        )
        check(
            "key_exists_fail_cases",
            res_key_missing["verdict"] == VERDICT_FAKE
            and res_key_expect["verdict"] == VERDICT_FAKE
            and res_key_badjson["verdict"] == VERDICT_FAKE,
            "missing=%s expect=%s badjson=%s" % (
                res_key_missing["verdict"], res_key_expect["verdict"], res_key_badjson["verdict"]),
        )

        res_lines = verify_outcome(
            {
                "rc": 0,
                "checks": [
                    {"type": "count", "path": str(f_a), "what": "file_lines", "min": 3, "max": 3},
                    {"type": "count", "path": str(d_dir), "what": "dir_entries", "eq": 2},
                    {"type": "count", "path": str(f_json), "what": "json_list", "key": "empty", "max": 0},
                ],
            }
        )
        res_count_fail = verify_outcome(
            {"rc": 0, "checks": [{"type": "count", "path": str(f_a), "what": "file_lines", "min": 100}]}
        )
        res_count_bad = verify_outcome(
            {"rc": 0, "checks": [{"type": "count", "path": str(f_a), "what": "nope", "eq": 1}]}
        )
        check(
            "count_conditions",
            res_lines["verdict"] == VERDICT_OK
            and res_count_fail["verdict"] == VERDICT_FAKE
            and res_count_bad["verdict"] == VERDICT_FAKE,
            "ok=%s fail=%s bad=%s" % (res_lines["verdict"], res_count_fail["verdict"], res_count_bad["verdict"]),
        )

        # ---- 경계값: 초대형 경로·디렉터리·알 수 없는 type — 크래시 0 ----
        long_path = str(base / ("a" * 100000))
        res_edge = verify_outcome(
            {
                "rc": 0,
                "checks": [
                    {"type": "file_exists", "path": long_path},
                    {"type": "hash_changed", "path": str(d_dir), "before_sha": sha_a},
                    {"type": "unknown_type", "path": str(f_a)},
                ],
            }
        )
        check(
            "edge_paths_no_crash",
            res_edge["verdict"] == VERDICT_FAKE and res_edge["passed"] == 0 and len(res_edge["checks"]) == 3,
            res_edge["verdict"],
        )

        # ---- 32번: 변경 이유 원장 ----
        good_change = {
            "ts": "2026-12-28T12:55:00+09:00",
            "target": "~/.hermes/scripts/outcome_why_and_examples.py",
            "what": "결과 재검증·이유 원장·규칙 예시 부품 신규",
            "why": "rc=0 만으로 완료 보고하던 가짜 성공을 차단",
            "who": "slot_2_32_37",
            "rollback_key": "OUTCOME_WHY_EX_V1=0",
        }
        res_why = format_why_entry(good_change)
        parsed = parse_why_entry(res_why["line"])
        check(
            "why_valid_format_and_roundtrip",
            res_why["ok"]
            and res_why["line"].count(" | ") == 5
            and "\n" not in res_why["line"]
            and parsed == res_why["fields"]
            and list(parsed.keys()) == list(WHY_FIELDS),
            res_why["line"],
        )

        missing_fail = True
        for fld in WHY_FIELDS:
            c2 = dict(good_change)
            c2.pop(fld)
            r2 = format_why_entry(c2)
            if r2["ok"] or fld not in r2["missing"] or r2["line"]:
                missing_fail = False
        check("why_each_required_field_rejected", missing_fail, "6개 필수 칸 하나씩 누락 검사")

        empty_fail = True
        for fld in WHY_FIELDS:
            c2 = dict(good_change)
            c2[fld] = "   "
            r2 = format_why_entry(c2)
            if r2["ok"]:
                empty_fail = False
        check("why_empty_value_rejected", empty_fail, "공백만 있는 값 6칸 반려")

        c_multi = dict(good_change)
        c_multi["why"] = "첫 줄\n둘째 줄 | 파이프"
        r_multi = format_why_entry(c_multi)
        check(
            "why_multiline_and_pipe_normalized",
            r_multi["ok"] and "\n" not in r_multi["line"] and "|" not in r_multi["fields"]["why"],
            r_multi["line"],
        )

        c_naive = dict(good_change)
        c_naive["ts"] = "2026-12-28 12:55:00"
        r_naive = format_why_entry(c_naive)
        c_badts = dict(good_change)
        c_badts["ts"] = "어제쯤"
        r_badts = format_why_entry(c_badts)
        c_badrk = dict(good_change)
        c_badrk["rollback_key"] = "그냥 되돌리면 됨"
        r_badrk = format_why_entry(c_badrk)
        c_long = dict(good_change)
        c_long["what"] = "가" * (MAX_FIELD_LEN + 10)
        r_long = format_why_entry(c_long)
        check(
            "why_ts_and_rollback_key_validation",
            r_naive["ok"]
            and r_naive["fields"]["ts"].endswith("+09:00")
            and not r_badts["ok"]
            and "TS_FORMAT" in r_badts["errors"]
            and not r_badrk["ok"]
            and "ROLLBACK_KEY_FORMAT" in r_badrk["errors"]
            and not r_long["ok"]
            and "TOO_LONG_WHAT" in r_long["errors"],
            "naive=%s badts=%s badrk=%s long=%s" % (
                r_naive["ok"], r_badts["errors"], r_badrk["errors"], r_long["errors"]),
        )

        r_notdict = format_why_entry("nope")
        r_none = format_why_entry(None)
        check(
            "why_invalid_input_safe",
            (not r_notdict["ok"]) and r_notdict["missing"] == list(WHY_FIELDS) and (not r_none["ok"]),
            "not_dict/none 반려",
        )

        # ---- 37번: 규칙 6종 + 예시 쌍 ----
        rules_res = [get_rule_with_example(k) for k in RULE_KEYS]
        check(
            "rules_six_all_with_good_bad_examples",
            len(RULE_KEYS) == 6
            and len(rules_res) == 6
            and all(
                r["ok"]
                and isinstance(r.get("rule"), str) and len(r["rule"]) >= 30
                and isinstance(r.get("good_example"), str) and len(r["good_example"]) >= 20
                and isinstance(r.get("bad_example"), str) and len(r["bad_example"]) >= 20
                and r["good_example"] != r["bad_example"]
                for r in rules_res
            ),
            ",".join(r["rule_key"] for r in rules_res if r["ok"]),
        )
        r_unknown = get_rule_with_example("no_such_rule")
        check(
            "rule_unknown_key_safe",
            (not r_unknown["ok"]) and r_unknown["error"] == "UNKNOWN_RULE_KEY" and len(r_unknown["available"]) == 6,
            str(r_unknown.get("error")),
        )
        r_blank = get_rule_with_example("")
        check("rule_empty_key_safe", not r_blank["ok"], str(r_blank.get("error")))

        # ---- 롤백: OUTCOME_WHY_EX_V1=0 → 아무것도 읽지 않고 안전 정지 ----
        rb_spec = {
            "rc": 0,
            "checks": [{"type": "file_exists", "path": str(f_a)}],
        }
        rb_verify = _with_flag("0", lambda: verify_outcome(rb_spec))
        rb_why = _with_flag("0", lambda: format_why_entry(good_change))
        rb_rule = _with_flag("0", lambda: get_rule_with_example("waste_guard"))
        rb_verify_false = _with_flag("false", lambda: verify_outcome(rb_spec))
        check(
            "rollback_flag_zero_all_apis",
            rb_verify["verdict"] == VERDICT_ROLLBACK
            and rb_verify["ok"] is False
            and rb_verify["rollback"] is True
            and rb_verify.get("checked") == 0
            and rb_why["status"] == VERDICT_ROLLBACK
            and rb_why["line"] == ""
            and rb_rule["status"] == VERDICT_ROLLBACK
            and rb_verify_false["verdict"] == VERDICT_ROLLBACK,
            "verify=%s why=%s rule=%s false=%s" % (
                rb_verify["verdict"], rb_why["status"], rb_rule["status"], rb_verify_false["verdict"]),
        )

        # ---- CLI: 정상 verify / 롤백 verify ----
        me = str(Path(__file__).resolve())
        p_ok = subprocess.run(
            [sys.executable, "-B", me, "verify", "--quiet"],
            capture_output=True, text=True, timeout=60,
        )
        prev = os.environ.get(FLAG)
        os.environ[FLAG] = "0"
        try:
            p_rb = subprocess.run(
                [sys.executable, "-B", me, "verify"],
                capture_output=True, text=True, timeout=60,
            )
        finally:
            if prev is None:
                os.environ.pop(FLAG, None)
            else:
                os.environ[FLAG] = prev
        check(
            "cli_verify_and_rollback_exit0",
            p_ok.returncode == 0
            and p_rb.returncode == 0
            and VERDICT_ROLLBACK in (p_rb.stdout + p_rb.stderr),
            "verify_rc=%s rollback_rc=%s" % (p_ok.returncode, p_rb.returncode),
        )

        # ---- --out 을 스크립트 폴더 안으로 주면 거부(읽기 전용 보호) ----
        here_out = Path(me).parent / "_should_not_exist.json"
        p_refuse = subprocess.run(
            [sys.executable, "-B", me, "verify", "--out", str(here_out), "--quiet"],
            capture_output=True, text=True, timeout=60,
        )
        check(
            "cli_out_inside_script_dir_refused",
            p_refuse.returncode == 2 and not here_out.exists(),
            "rc=%s exists=%s" % (p_refuse.returncode, here_out.exists()),
        )

    # ---- 261231-700 인과축 공통 추적번호 ----
    _chg = {"ts": "2027-01-01T03:30:00+09:00", "target": "x.py", "what": "w", "why": "y", "who": "muse_4", "rollback"+"_key": "CAUSAL_TRACE_V1"+"=0"}
    _cau = {"source": "261231-700", "prev_sha": "a" * 64, "cur_sha": "b" * 64, "stale_docs": [], "stale_tickets": ["261231-700"], "event_at": "2027-01-01T03:30:00+09:00", "observed_at": "2027-01-01T03:31:00+09:00"}
    _r1 = format_causal_trace(_chg, dict(_cau, stage="ticket", mode="live"))
    _r2 = format_causal_trace(_chg, dict(_cau, stage="receipt", mode="live"))
    _p1 = parse_causal_trace(_r1.get("causal_line", "")) or {}
    check("causal_id_same_across_stages_roundtrip",
          _r1.get("causal_status") == "CAUSAL_OK" and _r1.get("causal_id") == _r2.get("causal_id")
          and _p1.get("causal_id") == _r1.get("causal_id") and _p1.get("stage") == "ticket" and _p1.get("mode") == "live",
          str(_r1.get("causal_id")))
    _rm = format_causal_trace(_chg, dict(_cau, stage="check", mode="mock", causal_id="ct-fixed1"))
    _rb = format_causal_trace(_chg, dict(_cau, stage="bogus", mode="live"))
    _rd = format_causal_trace(_chg, dict(_cau), env={"CAUSAL_TRACE_V1": "0"})
    check("causal_mock_live_and_bad_stage_and_rollback",
          _rm.get("causal_id") == "ct-fixed1" and (_rm.get("causal") or {}).get("mode") == "mock"
          and _rb.get("causal_status") == "CAUSAL_CHAIN_BROKEN" and "CAUSAL_BAD_STAGE" in (_rb.get("errors") or [])
          and _rd.get("causal_status") == "CAUSAL_TRACE_DISABLED",
          "%s/%s" % (_rb.get("causal_status"), _rd.get("causal_status")))
    _legacy = "source=s | prev_sha=%s | cur_sha=%s | stale_docs= | stale_tickets= | event_at=2027-01-01T03:30:00+09:00 | observed_at=2027-01-01T03:31:00+09:00" % ("a" * 64, "b" * 64)
    _pl = parse_causal_trace(_legacy) or {}
    check("causal_legacy_line_still_parses", _pl.get("source") == "s" and _pl.get("causal_id") == "", str(_pl.get("source")))

    total = len(tests)
    passed = sum(1 for t in tests if t["ok"])
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "flag": FLAG,
        "checked_at": _now_iso(),
        "passed": passed,
        "total": total,
        "ok": passed == total,
        "failed": [t["name"] for t in tests if not t["ok"]],
        "tests": tests,
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except (ValueError, OSError):
        return False


def _write_out(path_str: str) -> int:
    out_path = Path(path_str).expanduser()
    script_dir = Path(__file__).resolve().parent
    if _is_inside(out_path, script_dir):
        sys.stderr.write("거부: --out 을 스크립트 폴더 안(%s)으로 지정할 수 없습니다(읽기 전용 보호).\n" % script_dir)
        return 2
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="결과 재검증·변경 이유 원장·규칙 예시 (2·32·37번 흡수)")
    ap.add_argument("cmd", choices=["verify", "selftest", "status", "rules"], nargs="?", default="status")
    ap.add_argument("--out", default=None, help="결과 JSON 저장 경로(스크립트 폴더 밖만)")
    ap.add_argument("--quiet", action="store_true", help="verify 텍스트 요약 생략")
    ap.add_argument("--rule", default=None, help="rules 명령에서 특정 규칙만 출력")
    args = ap.parse_args(argv)

    if args.out:
        rc = _write_out(args.out)
        if rc:
            return rc

    if not flag_on():
        print(VERDICT_ROLLBACK + " (" + FLAG + "=0) — 아무것도 읽지 않았습니다.")
        return 0

    if args.cmd == "verify":
        res = run_verify()
        if not args.quiet:
            _print_verify_text(res)
        if args.out:
            Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if res.get("all_expected") else 1

    if args.cmd == "selftest":
        res = run_selftest()
        if not args.quiet:
            for t in res["tests"]:
                print("[%s] %s — %s" % ("PASS" if t["ok"] else "FAIL", t["name"], t["detail"]))
            print("자체시험: %d/%d %s" % (res["passed"], res["total"], "PASS" if res["ok"] else "FAIL"))
        if args.out:
            Path(args.out).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if res["ok"] else 1

    if args.cmd == "rules":
        keys = [args.rule] if args.rule else list_rules()
        bad = 0
        for k in keys:
            r = get_rule_with_example(k)
            if not r.get("ok"):
                print("UNKNOWN:", k, "가능:", ", ".join(r.get("available", RULE_KEYS)))
                bad += 1
                continue
            print("[" + r["rule_key"] + "] " + r["title"])
            print("  규칙    : " + r["rule"])
            print("  좋은 예 : " + r["good_example"])
            print("  나쁜 예 : " + r["bad_example"])
        return 1 if bad else 0

    # status
    print(json.dumps({
        "schema": SCHEMA,
        "version": VERSION,
        "flag": FLAG,
        "flag_on": True,
        "read_only": True,
        "rule_count": len(RULE_KEYS),
        "rules": list(RULE_KEYS),
        "why_fields": list(WHY_FIELDS),
        "verdicts": [VERDICT_OK, VERDICT_FAKE, VERDICT_FAILED, VERDICT_INVALID, VERDICT_ROLLBACK],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
