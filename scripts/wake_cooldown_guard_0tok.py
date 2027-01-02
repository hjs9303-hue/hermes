#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""0토큰 깨우기 쿨다운 가드 (wake_cooldown_guard_0tok.py)

N100 깨우기(wake) 실패 반복(wake_fail_candidate 30건 / 누적 5,188회)을 토큰 0으로 막는
단일 파일 가드. 새 서버·DB·타이머 없이 이 스크립트 1개 + state JSON 1개만 쓴다.

롤백(즉시 1초):
    WAKE_GUARD_0TOK=0  -> 모든 함수가 상태 파일을 읽지도 쓰지도 않고 기존 방식
                          (pass-through, allow=True)으로 즉시 반환한다.

상태 파일(1개):
    ~/.hermes/state/wake_cooldown_guard_0tok.json

기능:
    1) 실패 원인 분류: 일시적 지연 / 쿨다운 대기 / 한도 부족 / 영구 설정 오류
    2) 동일 대상 재시도 차단(쿨다운 창 안의 중복 깨우기 0건)
    3) 쿨다운 만료 후 딱 1회만 재시도 허용(그 1회의 결과가 기록되기 전까지 중복 차단)
    4) 영구 설정 오류는 시간이 지나도 재시도하지 않음(수리 후 --reset 또는 성공 기록으로 해제)

사용 예(다른 스크립트에서 import):
    from wake_cooldown_guard_0tok import before_wake, record_failure, record_success

    d = before_wake(who)
    if not d["allow"]:
        ...  # 쿨다운 중복 재시도 차단(0토큰)
    else:
        ...  # 실제 깨우기 1회
        record_success(who)          # 성공 시 상태 초기화
        # 또는
        record_failure(who, reason)  # 실패 시 원인 분류 + 쿨다운 설정

CLI:
    --self-test        격리(tempdir) 자체 시험
    --smoke-kgdb [DB]  실제 kg.db hive_lessons(wake_fail_candidate 30건) 읽기 전용 분류 스모크
    --classify REASON  실패 원인 문자열 1건 분류
    --status [TARGET]  상태 읽기 전용 조회
    --reset TARGET     대상 1건 상태 초기화(영구 설정 오류 수리 후 수동 해제용)
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

ENV_SWITCH = "WAKE_GUARD_0TOK"
STATE_VERSION = 1
STATE_PATH = Path(os.path.expanduser("~/.hermes/state/wake_cooldown_guard_0tok.json"))
MAX_TARGETS = 200

CAT_TRANSIENT = "transient_delay"
CAT_COOLDOWN = "cooldown_wait"
CAT_LIMIT = "limit_shortage"
CAT_CONFIG = "permanent_config_error"

CATEGORY_KO = {
    CAT_TRANSIENT: "일시적 지연",
    CAT_COOLDOWN: "쿨다운 대기",
    CAT_LIMIT: "한도 부족",
    CAT_CONFIG: "영구 설정 오류",
}

# 쿨다운(초). wake_subscriber.py 기본 COOLDOWN=300 과 같은 값.
# 영구 설정 오류(CAT_CONFIG)는 시간 만료 없이 계속 차단한다.
COOLDOWN_SECONDS = {
    CAT_TRANSIENT: 60,
    CAT_COOLDOWN: 300,
    CAT_LIMIT: 600,
}

# 순서 중요: 영구 설정 -> 쿨다운 -> 한도 -> 일시 지연
_CATEGORY_KEYWORDS = (
    (CAT_CONFIG, (
        "config", "registry", "unknown_target", "unknown_worker", "not_found", "no_such",
        "invalid", "missing", "permission", "forbidden", "unauthorized", "enoent", "syntax",
        "misconfig", "typo", "no such file", "bad_target", "설정", "권한", "대상 없음",
    )),
    (CAT_COOLDOWN, ("cooldown", "쿨다운")),
    (CAT_LIMIT, (
        "load_gate", "night_io_window", "surge_threshold", "surge_hysteresis", "hourly_cap",
        "deferred_cap", "rate_limit", "ratelimit", "quota", "limit", "cap_reached",
        "budget", "429", "한도", "부하 게이트",
    )),
    (CAT_TRANSIENT, (
        "lock_held", "lock held", "timeout", "time_out", "spawn_error", "delay", "busy",
        "temporar", "unavailable", "503", "flock", "nerve_lock", "transient", "retry",
        "잠금", "지연", "일시",
    )),
)

KGDB_CANDIDATES = (
    "~/.hermes/data/kg.db",
    "~/data/kg.db",
    "data/kg.db",
)


def guard_enabled() -> bool:
    """WAKE_GUARD_0TOK=0/false/off/no 이면 즉시 pass-through 롤백."""
    raw = os.environ.get(ENV_SWITCH, "1")
    return str(raw).strip().lower() not in ("0", "false", "off", "no")


def _norm_target(target) -> str:
    return str(target or "").strip().lower()


def _iso(ts: float) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(float(ts)))
    except Exception:
        return ""


def classify_failure(reason) -> dict:
    """실패 원인 문자열을 4분류 중 하나로 분류한다(토큰 0, 규칙 기반)."""
    raw = str(reason if reason is not None else "").strip()
    low = raw.lower()
    for cat, kws in _CATEGORY_KEYWORDS:
        for kw in kws:
            if kw in low:
                return {
                    "category": cat,
                    "label_ko": CATEGORY_KO[cat],
                    "matched": kw,
                    "fallback": False,
                    "reason": raw,
                }
    # 모르는 원인은 보수적으로 '일시적 지연'으로 다룬다(쿨다운 차단은 하되 영구 차단은 안 함).
    return {
        "category": CAT_TRANSIENT,
        "label_ko": CATEGORY_KO[CAT_TRANSIENT],
        "matched": None,
        "fallback": True,
        "reason": raw,
    }


def _load_state(path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("targets"), dict):
            return d
    except FileNotFoundError:
        pass
    except Exception:
        pass
    return {"version": STATE_VERSION, "updated_at": "", "targets": {}}


def _save_state(path, state: dict, now: float) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    targets = state.get("targets")
    if isinstance(targets, dict) and len(targets) > MAX_TARGETS:
        keep = sorted(
            targets.items(),
            key=lambda kv: float((kv[1] or {}).get("last_failure_at") or 0),
            reverse=True,
        )[:MAX_TARGETS]
        state["targets"] = dict(keep)
    state["version"] = STATE_VERSION
    state["updated_at"] = _iso(now)
    tmp = p.with_name(".%s.tmp.%d" % (p.name, os.getpid()))
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
        try:
            os.chmod(tmp, 0o664)
        except OSError:
            pass
        os.replace(tmp, p)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def before_wake(target, now=None, state_path=None) -> dict:
    """깨우기 직전 호출.

    allow=True 이면 실제 깨우기를 1회 진행한다.
    - 실패 이력 없음: allow_fresh
    - 쿨다운 중: block_cooldown (중복 재시도 0)
    - 쿨다운 만료 직후 첫 요청: allow_retry_once (정확히 1회만)
    - 이미 재시도 1회를 내줬는데 결과 미기록: block_retry_in_flight
    - 영구 설정 오류: block_permanent_config (만료 없음)
    """
    key = _norm_target(target)
    if not guard_enabled():
        return {
            "allow": True, "action": "pass_through", "mode": "pass_through", "disabled": True,
            "target": key, "category": None, "next_allowed_at": None, "retry_after_s": None,
            "reason": "%s=0 pass-through" % ENV_SWITCH,
        }
    now = time.time() if now is None else float(now)
    sp = Path(state_path) if state_path else STATE_PATH
    state = _load_state(sp)
    e = (state.get("targets") or {}).get(key)
    if not isinstance(e, dict):
        return {
            "allow": True, "action": "allow_fresh", "mode": "guard", "disabled": False,
            "target": key, "category": None, "next_allowed_at": None, "retry_after_s": None,
            "fail_count": 0,
        }
    cat = e.get("category")
    fail_count = int(e.get("fail_count") or 0)
    if e.get("permanent"):
        return {
            "allow": False, "action": "block_permanent_config", "mode": "guard", "disabled": False,
            "target": key, "category": CAT_CONFIG, "next_allowed_at": None, "retry_after_s": None,
            "fail_count": fail_count, "last_reason": e.get("last_reason"),
        }
    na = e.get("next_allowed_at")
    if na is None or now < float(na):
        e["blocked_duplicates"] = int(e.get("blocked_duplicates") or 0) + 1
        _save_state(sp, state, now)
        return {
            "allow": False, "action": "block_cooldown", "mode": "guard", "disabled": False,
            "target": key, "category": cat, "next_allowed_at": na,
            "retry_after_s": round(float(na) - now, 3) if na is not None else None,
            "fail_count": fail_count,
        }
    _ttl_on = os.environ.get("WAKE_GUARD_INFLIGHT_TTL_V1", "1").strip().lower() not in ("0", "false", "off", "no")
    _ttl_sec = int(os.environ.get("WAKE_GUARD_INFLIGHT_TTL_SEC", "1800"))
    _rg_at = float(e.get("retry_granted_at") or 0.0)
    if (not e.get("retry_granted")) or (_ttl_on and (now - _rg_at) >= _ttl_sec):
        _was_ttl = bool(e.get("retry_granted"))
        e["retry_granted"] = True
        e["retry_granted_at"] = now
        _save_state(sp, state, now)
        return {
            "allow": True, "action": "allow_retry_ttl_expired" if _was_ttl else "allow_retry_once", "mode": "guard", "disabled": False,
            "target": key, "category": cat, "next_allowed_at": na, "retry_after_s": 0.0,
            "retry": True, "fail_count": fail_count,
        }
    e["blocked_duplicates"] = int(e.get("blocked_duplicates") or 0) + 1
    _save_state(sp, state, now)
    return {
        "allow": False, "action": "block_retry_in_flight", "mode": "guard", "disabled": False,
        "target": key, "category": cat, "next_allowed_at": na, "retry_after_s": 0.0,
        "fail_count": fail_count,
    }


def record_failure(target, reason, now=None, state_path=None) -> dict:
    """깨우기 실패 1건 기록: 원인 분류 + 쿨다운 설정(다음 1회 재시도만 허용)."""
    key = _norm_target(target)
    if not guard_enabled():
        return {
            "recorded": False, "action": "pass_through", "mode": "pass_through", "disabled": True,
            "target": key, "reason": "%s=0 pass-through" % ENV_SWITCH,
        }
    now = time.time() if now is None else float(now)
    sp = Path(state_path) if state_path else STATE_PATH
    cls = classify_failure(reason)
    state = _load_state(sp)
    targets = state.setdefault("targets", {})
    old = targets.get(key)
    e = dict(old) if isinstance(old, dict) else {}
    permanent = bool(e.get("permanent")) or cls["category"] == CAT_CONFIG
    cat = CAT_CONFIG if permanent else cls["category"]
    e["category"] = cat
    e["last_reason"] = str(reason)[:160]
    e["fail_count"] = int(e.get("fail_count") or 0) + 1
    e["total_failures"] = int(e.get("total_failures") or 0) + 1
    e["first_failure_at"] = e.get("first_failure_at") or now
    e["last_failure_at"] = now
    e["blocked_duplicates"] = int(e.get("blocked_duplicates") or 0)
    e["retry_granted"] = False
    e["retry_granted_at"] = None
    e["permanent"] = bool(permanent)
    if permanent:
        e["cooldown_s"] = None
        e["next_allowed_at"] = None
    else:
        cd = COOLDOWN_SECONDS[cat]
        e["cooldown_s"] = cd
        e["next_allowed_at"] = now + cd
    targets[key] = e
    _save_state(sp, state, now)
    return {
        "recorded": True, "mode": "guard", "disabled": False, "target": key,
        "category": cat, "category_ko": CATEGORY_KO[cat], "fallback": cls["fallback"],
        "matched": cls["matched"], "cooldown_s": e["cooldown_s"],
        "next_allowed_at": e["next_allowed_at"], "fail_count": e["fail_count"],
        "permanent": bool(permanent),
    }


def record_success(target, now=None, state_path=None) -> dict:
    """깨우기 성공 1건: 대상 상태를 지워 다음 실패는 새 사이클로 시작한다."""
    key = _norm_target(target)
    if not guard_enabled():
        return {
            "cleared": False, "action": "pass_through", "mode": "pass_through", "disabled": True,
            "target": key, "reason": "%s=0 pass-through" % ENV_SWITCH,
        }
    now = time.time() if now is None else float(now)
    sp = Path(state_path) if state_path else STATE_PATH
    state = _load_state(sp)
    targets = state.get("targets") or {}
    had = key in targets
    if had:
        targets.pop(key, None)
        state["targets"] = targets
        _save_state(sp, state, now)
    return {"cleared": had, "mode": "guard", "disabled": False, "target": key}


def peek_status(target=None, state_path=None) -> dict:
    """상태 읽기 전용 조회(파일 쓰지 않음)."""
    sp = Path(state_path) if state_path else STATE_PATH
    state = _load_state(sp)
    targets = state.get("targets") or {}
    base = {
        "guard_enabled": guard_enabled(),
        "env": "%s=%s" % (ENV_SWITCH, os.environ.get(ENV_SWITCH, "1")),
        "state_path": str(sp),
        "state_exists": sp.exists(),
        "target_count": len(targets),
    }
    if target is None:
        base["targets"] = targets
        return base
    key = _norm_target(target)
    base["target"] = key
    base["entry"] = targets.get(key)
    return base


def reset_target(target, state_path=None) -> dict:
    """대상 1건 상태 초기화(영구 설정 오류 수리 후 수동 해제용)."""
    key = _norm_target(target)
    sp = Path(state_path) if state_path else STATE_PATH
    state = _load_state(sp)
    targets = state.get("targets") or {}
    had = key in targets
    if had:
        targets.pop(key, None)
        state["targets"] = targets
        _save_state(sp, state, time.time())
    return {"reset": had, "target": key, "state_path": str(sp)}


# ---------------------------------------------------------------------------
# 격리 자체 시험
# ---------------------------------------------------------------------------
def run_self_test() -> dict:
    checks = []
    ok = True

    def check(name, cond, detail=None):
        nonlocal ok
        passed = bool(cond)
        if not passed:
            ok = False
        item = {"name": name, "pass": passed}
        if detail is not None:
            item["detail"] = detail
        checks.append(item)

    old_env = os.environ.get(ENV_SWITCH)
    try:
        os.environ[ENV_SWITCH] = "1"
        with tempfile.TemporaryDirectory(prefix="wake_guard_selftest_") as td:
            sp = Path(td) / "state.json"

            # 1) 원인 분류 4종
            samples = {
                "cooldown_skip": CAT_COOLDOWN,
                "load_gate_skip:night_io_window": CAT_LIMIT,
                "load_gate_skip:surge_threshold": CAT_LIMIT,
                "load_gate_skip:surge_hysteresis": CAT_LIMIT,
                "lock_held": CAT_TRANSIENT,
                "nerve_lock_held": CAT_TRANSIENT,
                "config_missing_registry": CAT_CONFIG,
                "unknown_target": CAT_CONFIG,
            }
            mis = []
            for reason, expect in samples.items():
                got = classify_failure(reason)
                if got["category"] != expect or got["fallback"]:
                    mis.append({"reason": reason, "expect": expect, "got": got})
            check("classify_4_categories", len(mis) == 0, {"samples": len(samples), "mismatch": mis})

            # 2) 연속 실패 100회 시뮬레이션: 중복 재시도 0건
            t0 = 1_700_000_000.0
            target = "keyring_N"
            first = before_wake(target, now=t0, state_path=sp)
            allowed_total = 1 if first["allow"] else 0
            dup_retries = 0
            blocked = 0
            failures = 0
            if first["allow"]:
                record_failure(target, "cooldown_skip", now=t0, state_path=sp)
                failures += 1
            for i in range(1, 100):
                now_i = t0 + 0.1 * i  # 100회 모두 300초 쿨다운 창 안
                d = before_wake(target, now=now_i, state_path=sp)
                if d["allow"]:
                    dup_retries += 1
                    allowed_total += 1
                else:
                    blocked += 1
                record_failure(target, "cooldown_skip", now=now_i, state_path=sp)
                failures += 1
            check(
                "100_consecutive_failures_dup_retry_zero",
                dup_retries == 0 and blocked == 99 and failures == 100 and allowed_total == 1,
                {"failures": failures, "allowed_total": allowed_total,
                 "duplicate_retries": dup_retries, "blocked": blocked},
            )
            st = json.loads(sp.read_text(encoding="utf-8"))
            e = st["targets"][_norm_target(target)]
            check(
                "state_after_100_failures",
                e["fail_count"] == 100 and e["category"] == CAT_COOLDOWN and e["retry_granted"] is False,
                {"fail_count": e["fail_count"], "blocked_duplicates": e.get("blocked_duplicates")},
            )

            # 3) 쿨다운 만료 후 딱 1회만 허용
            expiry = float(e["next_allowed_at"])
            d_before = before_wake(target, now=expiry - 0.001, state_path=sp)
            d_exp1 = before_wake(target, now=expiry, state_path=sp)
            d_exp2 = before_wake(target, now=expiry + 0.001, state_path=sp)
            check(
                "expiry_allows_exactly_one_retry",
                (not d_before["allow"]) and d_exp1["allow"] is True
                and d_exp1["action"] == "allow_retry_once"
                and d_exp2["allow"] is False and d_exp2["action"] == "block_retry_in_flight",
                {"before": d_before["action"], "first_after_expiry": d_exp1["action"],
                 "second_after_expiry": d_exp2["action"]},
            )

            # 4) 그 1회가 실패하면 새 쿨다운(한도 부족 600초) 뒤 다시 딱 1회
            rf = record_failure(target, "load_gate_skip:surge_threshold", now=expiry + 1, state_path=sp)
            d_new_cd = before_wake(target, now=expiry + 2, state_path=sp)
            st2 = json.loads(sp.read_text(encoding="utf-8"))
            expiry2 = float(st2["targets"][_norm_target(target)]["next_allowed_at"])
            d_exp2_1 = before_wake(target, now=expiry2, state_path=sp)
            d_exp2_2 = before_wake(target, now=expiry2 + 0.001, state_path=sp)
            check(
                "retry_fail_resets_cooldown_then_one_more",
                rf["category"] == CAT_LIMIT and rf["cooldown_s"] == 600
                and (not d_new_cd["allow"])
                and d_exp2_1["allow"] is True and d_exp2_1["action"] == "allow_retry_once"
                and d_exp2_2["allow"] is False,
                {"category": rf["category"], "cooldown_s": rf["cooldown_s"],
                 "after_new_cooldown": d_exp2_1["action"], "second": d_exp2_2["action"]},
            )

            # 5) 성공 기록 시 초기화
            rs = record_success(target, now=expiry2 + 2, state_path=sp)
            d_after_ok = before_wake(target, now=expiry2 + 3, state_path=sp)
            check(
                "success_clears_state",
                rs["cleared"] is True and d_after_ok["allow"] is True and d_after_ok["action"] == "allow_fresh",
                {"cleared": rs["cleared"], "next_action": d_after_ok["action"]},
            )

            # 6) 영구 설정 오류는 시간이 아무리 지나도 재시도 차단
            record_failure("bad_cfg_worker", "config_missing_registry", now=t0, state_path=sp)
            d_perm = before_wake("bad_cfg_worker", now=t0 + 10_000_000, state_path=sp)
            check(
                "permanent_config_never_retries",
                d_perm["allow"] is False and d_perm["action"] == "block_permanent_config",
                {"action": d_perm["action"]},
            )

            # 7) 일시적 지연은 짧은 쿨다운(60초) 뒤 1회
            rtr = record_failure("locky", "lock_held", now=100.0, state_path=sp)
            d_t1 = before_wake("locky", now=159.9, state_path=sp)
            d_t2 = before_wake("locky", now=160.0, state_path=sp)
            check(
                "transient_short_cooldown",
                rtr["category"] == CAT_TRANSIENT and rtr["cooldown_s"] == 60
                and d_t1["allow"] is False and d_t2["allow"] is True
                and d_t2["action"] == "allow_retry_once",
                {"cooldown_s": rtr["cooldown_s"], "t1": d_t1["action"], "t2": d_t2["action"]},
            )

            # 8) 상태 JSON 크기(작음)
            size = sp.stat().st_size
            check("state_json_small", size < 4096, {"bytes": size})

            # 9) 롤백 스위치 WAKE_GUARD_0TOK=0 pass-through (상태 읽기/쓰기 없음)
            sp_rb = Path(td) / "rollback_state.json"
            record_failure("rb_target", "cooldown_skip", now=5000.0, state_path=sp_rb)
            raw_before = sp_rb.read_bytes()
            os.environ[ENV_SWITCH] = "0"
            d_rb = before_wake("rb_target", now=5001.0, state_path=sp_rb)
            r_rb = record_failure("rb_target", "config_missing", now=5001.0, state_path=sp_rb)
            s_rb = record_success("rb_target", now=5001.0, state_path=sp_rb)
            raw_after = sp_rb.read_bytes()
            sp_new = Path(td) / "rollback_new.json"
            d_new = before_wake("brand_new", now=5001.0, state_path=sp_new)
            check(
                "rollback_env_pass_through",
                d_rb["allow"] is True and d_rb["mode"] == "pass_through" and d_rb["disabled"] is True
                and r_rb["recorded"] is False and r_rb["mode"] == "pass_through"
                and s_rb["mode"] == "pass_through"
                and raw_before == raw_after and not sp_new.exists()
                and d_new["allow"] is True and d_new["mode"] == "pass_through",
                {"before_wake": d_rb["action"], "record_failure": r_rb.get("recorded"),
                 "state_unchanged": raw_before == raw_after, "new_state_created": sp_new.exists()},
            )
            os.environ[ENV_SWITCH] = "1"
    finally:
        if old_env is None:
            os.environ.pop(ENV_SWITCH, None)
        else:
            os.environ[ENV_SWITCH] = old_env

    passed = sum(1 for c in checks if c["pass"])
    return {"ok": ok, "passed": passed, "total": len(checks), "checks": checks}


# ---------------------------------------------------------------------------
# 실제 kg.db 읽기 전용 분류 스모크
# ---------------------------------------------------------------------------
def _resolve_kgdb(db_path=None) -> Path:
    if db_path:
        return Path(db_path).expanduser()
    for c in KGDB_CANDIDATES:
        p = Path(os.path.expanduser(c))
        if p.exists():
            return p
    return Path(os.path.expanduser(KGDB_CANDIDATES[0]))


def run_kgdb_smoke(db_path=None, expected_rows: int = 30) -> dict:
    path = _resolve_kgdb(db_path)

    def _stat_sig(p: Path):
        st = p.stat()
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        return {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": h.hexdigest()}

    if not path.exists():
        return {"ok": False, "error": "kg.db not found", "db_path": str(path)}
    before = _stat_sig(path)
    con = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=5)
    try:
        con.execute("PRAGMA query_only = ON")
        rows = con.execute(
            "SELECT id, symptom, hits, state FROM hive_lessons "
            "WHERE scope = 'wake_fail_candidate' ORDER BY id"
        ).fetchall()
    finally:
        con.close()
    after = _stat_sig(path)

    dist = collections.Counter()
    dist_ko = collections.Counter()
    fallback = []
    hits_sum = 0
    out_rows = []
    for rid, symptom, hits, st in rows:
        parts = str(symptom or "").split("\t")
        who = parts[0].strip() if len(parts) > 1 else ""
        reason = parts[-1].strip() if parts else ""
        cls = classify_failure(reason)
        dist[cls["category"]] += 1
        dist_ko[cls["label_ko"]] += 1
        hits_sum += int(hits or 0)
        if cls["fallback"]:
            fallback.append({"id": rid, "symptom": symptom})
        out_rows.append({
            "id": rid, "who": who, "reason": reason,
            "category": cls["category"], "category_ko": cls["label_ko"], "hits": int(hits or 0),
        })

    unchanged = before == after
    ok = (
        len(rows) == expected_rows
        and len(fallback) == 0
        and unchanged
        and all(r["category"] in CATEGORY_KO for r in out_rows)
    )
    return {
        "ok": ok,
        "db_path": str(path),
        "read_only": True,
        "rows": len(rows),
        "expected_rows": expected_rows,
        "hits_sum": hits_sum,
        "distribution": dict(dist),
        "distribution_ko": dict(dist_ko),
        "fallback_count": len(fallback),
        "fallback_rows": fallback,
        "db_unchanged": unchanged,
        "db_sha256_before": before["sha256"],
        "db_sha256_after": after["sha256"],
        "db_size": before["size"],
        "classifications": out_rows,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="0토큰 깨우기 쿨다운 가드 (롤백: WAKE_GUARD_0TOK=0)"
    )
    ap.add_argument("--self-test", "--selftest", dest="self_test", action="store_true",
                    help="격리(tempdir) 자체 시험")
    ap.add_argument("--smoke-kgdb", nargs="?", const="", metavar="DB_PATH", default=None,
                    help="실제 kg.db wake_fail_candidate 읽기 전용 분류 스모크")
    ap.add_argument("--expect-rows", type=int, default=30, help="스모크 기대 행 수(기본 30)")
    ap.add_argument("--classify", metavar="REASON", help="실패 원인 문자열 1건 분류")
    ap.add_argument("--status", nargs="?", const="*", metavar="TARGET", help="상태 읽기 전용 조회")
    ap.add_argument("--reset", metavar="TARGET", help="대상 1건 상태 초기화")
    args = ap.parse_args(argv)

    if args.self_test:
        res = run_self_test()
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1
    if args.smoke_kgdb is not None:
        res = run_kgdb_smoke(args.smoke_kgdb or None, expected_rows=args.expect_rows)
        # 30건 전체 분류 목록은 요약 뒤에 담는다.
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1
    if args.classify is not None:
        print(json.dumps(classify_failure(args.classify), ensure_ascii=False))
        return 0
    if args.status is not None:
        print(json.dumps(peek_status(None if args.status == "*" else args.status), ensure_ascii=False))
        return 0
    if args.reset is not None:
        print(json.dumps(reset_target(args.reset), ensure_ascii=False))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
