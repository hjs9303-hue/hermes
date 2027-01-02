#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-AUTH1: 계정 토큰·429 휴면 실시간 감지기 및 OAuth 사전 점검 (0원).

- 상태 파일: /dev/shm/account_health.json (원자적 갱신 + fcntl 잠금)
- 상태 전이(active -> cooldown/expired) 최초 1회만 #경고 + pickle_bridge + n100-notify 통보
- OAuth expires_at 만료 30분 전 사전 체크 (비밀값은 절대 로그/출력하지 않음)
"""
from __future__ import annotations

import datetime as _dt
import fcntl
import glob
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HEALTH_PATH = "/dev/shm/account_health.json"
LOCK_PATH = "/dev/shm/account_health.lock"
TEAM_BUS_PY = "/home/fred9303/.hermes/scripts/team_bus.py"
# 261227-156: 8088 직접 게시는 queue_board_notify.post_event 정본으로 교체 (실패 시 Redis 폴백)
NOTIFY_COOLDOWN_SEC = int(os.getenv("ACCOUNT_HEALTH_NOTIFY_COOLDOWN", "3600"))
# 270102 TOP③: 장애 계정 반복 호출 감사(읽기 전용) — logs/llm-usage.jsonl + 상태 파일
LLM_USAGE_LOG = "/home/fred9303/.hermes/logs/llm-usage.jsonl"
AUDIT_WINDOW_HOURS = float(os.getenv("ACCOUNT_HEALTH_AUDIT_WINDOW_H", "24"))
AUDIT_MIN_FAILURES = int(os.getenv("ACCOUNT_HEALTH_AUDIT_MIN_FAIL", "3"))
AUDIT_COOLDOWN_SEC = float(os.getenv("ACCOUNT_HEALTH_AUDIT_COOLDOWN_SEC", "300"))
# 270102 SEC④: 실패 원인별 회복시간 기준(읽기 전용 추천 쿨다운 · 강제 차단 아님)
RECOVERY_COOLDOWN_POLICY = {
    "timeout": {"sec": 900.0, "basis": "600초 타임아웃(예: gemini_cli 9건) — 15분 회복 유예"},
    "rate_limit": {"sec": 300.0, "basis": "429/분당 한도 — 5분"},
    "quota_exhausted": {"sec": 3600.0, "basis": "일일 한도 소진 — 60분"},
    "auth": {"sec": 1800.0, "basis": "401/403 인증 실패 — 30분(재로그인 전 억제 권고)"},
    "error": {"sec": 300.0, "basis": "기타 오류 — 5분"},
}
RECOVERY_COOLDOWN_DEFAULT_SEC = 300.0

_KST = _dt.timezone(_dt.timedelta(hours=9))


def _now_iso(ts: float | None = None) -> str:
    dt = _dt.datetime.fromtimestamp(ts if ts is not None else time.time(), tz=_KST)
    return dt.isoformat(timespec="seconds")


def _parse_ts(val) -> float | None:
    if val is None or val == "":
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        return v / 1000.0 if v > 1e12 else v
    s = str(val).strip()
    if not s:
        return None
    try:
        v = float(s)
        return v / 1000.0 if v > 1e12 else v
    except ValueError:
        pass
    try:
        dt = _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_KST)
        return dt.timestamp()
    except Exception:
        return None


def _load_unlocked(path: str = HEALTH_PATH) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("accounts"), dict):
            return d
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return {"updated_at": _now_iso(), "accounts": {}}


def _save_atomic(data: dict, path: str = HEALTH_PATH) -> None:
    d = os.path.dirname(path) or "/dev/shm"
    os.makedirs(d, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _send_alert(line: str, account: str, state: str, source: str, dry_run: bool = False) -> dict:
    res = {"team_bus": False, "pickle_bridge": False, "jiwoo_alert": False}
    if dry_run:
        return res
    try:
        r = subprocess.run(
            ["python3", TEAM_BUS_PY, "send", "#경고", line, "--from", source or "account_health", "--kind", "info"],
            capture_output=True, text=True, timeout=4,
        )
        res["team_bus"] = (r.returncode == 0)
    except Exception:
        pass
    try:
        payload = {
            "type": "account_health",
            "account": account,
            "status": state,
            "source": source or "account_health",
            "summary": line,
            "ts": _now_iso(),
        }
        import sys as _sys  # 261227-156: 정본 post_event (실패 시 Redis 폴백)
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in _sys.path:
            _sys.path.insert(0, _d)
        from queue_board_notify import post_event
        res["pickle_bridge"] = post_event(payload, quiet=True) is not None
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        try:
            import ntfy_core_push as _ncp
        except ImportError:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
            import ntfy_core_push as _ncp
        _r = _ncp.push_notice(
            "account_health", f"계정경고:{state}", line,
            dedup_key=f"account_health:{account}:{state}", gap_min=0, again_hours=0, force_push=True,
        )
        res["jiwoo_alert"] = bool(_r.get("ok"))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return res


def record_account_event(
    account: str,
    status_code: int | None = None,
    state: str | None = None,
    retry_after_sec: float | None = None,
    reason: str = "",
    source: str = "",
    notify: bool = True,
    dry_run: bool = False,
    health_path: str = HEALTH_PATH,
) -> dict:
    """계정 상태(active/cooldown/expired)를 /dev/shm/account_health.json에 원자적으로 기록하고
    상태가 cooldown/expired로 처음 바뀔 때만 1줄 알림을 보낸다."""
    acct = (account or "unknown").strip()
    if not state:
        if status_code in (401, 403):
            state = "expired"
        elif status_code == 429:
            state = "cooldown"
        else:
            state = "active"
    now = time.time()
    reset_iso = ""
    if state == "cooldown":
        wait_s = float(retry_after_sec) if (retry_after_sec and retry_after_sec > 0) else 300.0
        reset_iso = _now_iso(now + wait_s)

    should_notify = False
    lock_p = health_path + ".lock"
    os.makedirs(os.path.dirname(lock_p) or "/dev/shm", exist_ok=True)
    with open(lock_p, "w", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        data = _load_unlocked(health_path)
        accounts = data.setdefault("accounts", {})
        prev = accounts.get(acct) or {}
        prev_status = prev.get("status")
        last_notified_at = float(prev.get("last_notified_at") or 0.0)
        last_notified_status = prev.get("last_notified_status") or ""

        if notify and state in ("cooldown", "expired"):
            if prev_status != state or (
                last_notified_status != state or (now - last_notified_at) >= NOTIFY_COOLDOWN_SEC
            ) and prev_status != state:
                should_notify = True
            elif prev_status == state and (now - last_notified_at) >= NOTIFY_COOLDOWN_SEC:
                should_notify = True

        entry = {
            "account": acct,
            "status": state,
            "status_code": status_code,
            "occurred_at": _now_iso(now),
            "reset_at": reset_iso if state == "cooldown" else "",
            "reason": (reason or "")[:160],
            "source": source or prev.get("source") or "",
            "last_notified_at": now if should_notify else last_notified_at,
            "last_notified_status": state if should_notify else last_notified_status,
        }
        accounts[acct] = entry
        data["updated_at"] = _now_iso(now)
        _save_atomic(data, health_path)

    alert_res = None
    if should_notify:
        st_ko = "만료/인증실패" if state == "expired" else "한도초과/휴면"
        until_txt = f" (해제예상 {reset_iso[11:16]})" if reset_iso else ""
        why_txt = f" · {reason[:60]}" if reason else ""
        line = f"[{st_ko}] {acct} ({status_code or state}){until_txt}{why_txt}"
        alert_res = _send_alert(line, acct, state, source, dry_run=dry_run)

    return {"account": acct, "status": state, "notified": should_notify, "alert": alert_res}


def mark_active_if_tracked(account: str, source: str = "", health_path: str = HEALTH_PATH) -> bool:
    """이미 비활성(cooldown/expired)으로 기록된 계정만 active로 복구한다(매 200 OK마다 쓰기 방지)."""
    if not os.path.exists(health_path):
        return False
    data = _load_unlocked(health_path)
    prev = (data.get("accounts") or {}).get(account)
    if not prev or prev.get("status") == "active":
        return False
    record_account_event(account, status_code=200, state="active", reason="recovered", source=source, notify=False, health_path=health_path)
    return True


def get_health_summary(health_path: str = HEALTH_PATH) -> dict:
    """상태요약_1장.json 노출용 요약(expired_accounts, cooldown_accounts)."""
    data = _load_unlocked(health_path)
    now = time.time()
    expired = []
    cooldown = []
    for acct, info in sorted((data.get("accounts") or {}).items()):
        st = info.get("status")
        if st == "expired":
            expired.append(acct)
        elif st == "cooldown":
            rst = _parse_ts(info.get("reset_at"))
            if rst is None or rst > now:
                cooldown.append(acct)
    return {
        "expired_accounts": expired,
        "cooldown_accounts": cooldown,
        "updated_at": data.get("updated_at"),
    }


def _iter_token_files() -> list[pathlib.Path]:
    home = pathlib.Path.home()
    candidates = [
        home / ".hermes/auth.json",
        home / ".codex/auth.json",
        home / ".hermes/resources/secrets/auth_jiwoo_hermes.json",
    ]
    for p in sorted(glob.glob(str(home / ".hermes/resources/secrets/auth/*_auth.json"))):
        candidates.append(pathlib.Path(p))
    out = []
    seen = set()
    for p in candidates:
        rp = str(p)
        if rp not in seen and p.is_file():
            seen.add(rp)
            out.append(p)
    return out


def _try_oauth_refresh(data: dict) -> tuple[bool, str]:
    """refresh_token과 token_url/client_id가 모두 있는 경우에만 0원 갱신 시도."""
    rt = data.get("refresh_token")
    token_url = data.get("token_url") or data.get("token_uri")
    client_id = data.get("client_id")
    if not (rt and token_url and client_id):
        return False, "no_refresh_endpoint"
    payload = {
        "grant_type": "refresh_token",
        "refresh_token": rt,
        "client_id": client_id,
    }
    if data.get("client_secret"):
        payload["client_secret"] = data["client_secret"]
    try:
        req = urllib.request.Request(
            token_url,
            data=urllib.parse.urlencode(payload).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if body.get("access_token") or body.get("expires_in"):
            return True, "refreshed"
        return False, "empty_token_response"
    except Exception as e:
        return False, f"refresh_err:{type(e).__name__}"


def _scan_expires_at(obj, prefix: str = "") -> list[tuple[str, float, dict]]:
    found = []
    if isinstance(obj, dict):
        if "expires_at" in obj:
            ts = _parse_ts(obj.get("expires_at"))
            if ts is not None:
                found.append((prefix or "default", ts, obj))
        for k, v in obj.items():
            if isinstance(v, dict):
                sub = f"{prefix}.{k}" if prefix else str(k)
                found.extend(_scan_expires_at(v, sub))
    return found


def check_oauth_tokens(refresh_within_sec: int = 1800, apply: bool = False, dry_run: bool = False) -> dict:
    """로컬 토큰 파일(expires_at 보유)을 스캔해 만료 30분 전 갱신 시도 및 실패 시 선알림."""
    now = time.time()
    checked = 0
    expiring = []
    refreshed = []
    failed = []
    for p in _iter_token_files():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        entries = _scan_expires_at(raw)
        for label, exp_ts, node in entries:
            checked += 1
            left = exp_ts - now
            acct = f"oauth:{p.stem}:{label}"
            if left <= refresh_within_sec:
                if os.environ.get("ACCOUNT_HEALTH_SPAM_FILTER_V1", "1") != "0":
                    if left < -604800 or "providers.nous" in acct:
                        continue
                expiring.append({"account": acct, "left_sec": int(left)})
                ok_ref = False
                why = "dry_run"
                if apply and not dry_run:
                    ok_ref, why = _try_oauth_refresh(node)
                    if ok_ref:
                        refreshed.append(acct)
                        mark_active_if_tracked(acct, source="oauth_precheck")
                        continue
                failed.append({"account": acct, "left_sec": int(left), "why": why})
                if apply:
                    record_account_event(
                        acct,
                        status_code=401,
                        state="expired",
                        reason=f"OAuth 만료임박/실패({int(left//60)}분 남음, {why})",
                        source="oauth_precheck",
                        notify=not dry_run,
                        dry_run=dry_run,
                    )
            else:
                if apply:
                    mark_active_if_tracked(acct, source="oauth_precheck")
    return {
        "checked": checked,
        "expiring": expiring,
        "refreshed": refreshed,
        "failed": failed,
    }


def account_health_audit_enabled(env=None) -> bool:
    """270102 TOP③ 스위치. ACCOUNT_HEALTH_AUDIT_V1=0 이면 감사 비활성(1초 롤백)."""
    _env = env if env is not None else os.environ
    return str(_env.get("ACCOUNT_HEALTH_AUDIT_V1", "1")).strip() != "0"


def recommended_cooldown(failure_kinds=None, last_failure_ts=None, now=None) -> dict:
    """실패 원인별 추천 쿨다운을 계산한다(읽기 전용 · 배정 참고용 · 강제 차단 아님).

    - failure_kinds: {"timeout": 9, ...} 또는 원인 문자열 하나.
    - 여러 원인이 있으면 가장 긴 회복시간을 추천한다.
    - 반환 키: recommended_cooldown_sec, recommended_cooldown_basis, recommended_cooldown_until,
      recommended_cooldown_remaining_sec, recommended_basis_text, assignment_hint(ok|recommend_wait).
    """
    kinds = []
    if isinstance(failure_kinds, dict):
        kinds = [k for k, v in failure_kinds.items() if v and int(v) > 0]
    elif isinstance(failure_kinds, str) and failure_kinds:
        kinds = [failure_kinds]
    sel = None
    for k in kinds:
        ent = RECOVERY_COOLDOWN_POLICY.get(k)
        if ent and (sel is None or float(ent["sec"]) > float(sel[1]["sec"])):
            sel = (k, ent)
    if not kinds:
        sec, basis, basis_text = 0.0, "no_failure", "실패 없음"
    elif sel is None:
        sec, basis, basis_text = RECOVERY_COOLDOWN_DEFAULT_SEC, "unknown_" + ",".join(kinds), "원인 미분류 — 기본 5분"
    else:
        sec, basis, basis_text = float(sel[1]["sec"]), sel[0], str(sel[1]["basis"])
    now_ts = time.time() if now is None else float(now)
    lf = _parse_ts(last_failure_ts)
    remaining = 0.0
    until = None
    if kinds and lf is not None:
        until_ts = lf + sec
        remaining = max(0.0, until_ts - now_ts)
        until = _now_iso(until_ts)
    return {
        "recommended_cooldown_sec": sec,
        "recommended_cooldown_basis": basis,
        "recommended_cooldown_until": until,
        "recommended_cooldown_remaining_sec": round(remaining, 1),
        "recommended_basis_text": basis_text,
        "assignment_hint": "recommend_wait" if remaining > 0 else "ok",
    }


def _classify_llm_failure(d: dict) -> str:
    """llm-usage.jsonl 실패 한 줄을 유형으로 나눈다(읽기 전용)."""
    err = str(d.get("error") or "").lower()
    if d.get("skipped") or "rpd_exhausted" in err or "quota" in err or "한도" in err:
        return "quota_exhausted"
    if "429" in err or "rate limit" in err or "too many requests" in err or "rpm" in err:
        return "rate_limit"
    if "401" in err or "403" in err or "auth" in err or "unauthorized" in err:
        return "auth"
    if "timeout" in err or "timed out" in err:
        return "timeout"
    try:
        if d.get("ms") is not None and float(d["ms"]) >= 590000:
            return "timeout"
    except (TypeError, ValueError):
        pass
    return "error"


def audit_retry_candidates(window_hours: float | None = None, *, usage_log: str = LLM_USAGE_LOG,
                           health_path: str = HEALTH_PATH, now: float | None = None,
                           min_failures: int | None = None, cooldown_sec: float | None = None) -> dict:
    """장애/오류/한도도달 계정의 반복 시도 후보를 읽기 전용으로 집계하고 회복 여부를 판정한다.

    - 입력: logs/llm-usage.jsonl 최근 window_hours + /dev/shm/account_health.json 상태.
    - 반복 시도: 성공 없이 연속 실패한 횟수(repeat_failures), 쿨다운 안에 또 시도한 횟수
      (attempts_during_cooldown). failures >= min_failures 이면서 반복이 있으면 candidate.
    - 회복 판정: 성공 이력(success_after_failure) 또는 쿨다운 경과(cooldown_elapsed /
      상태 파일 reset_at 경과). 상태 파일이 expired 이고 성공 이력이 없으면 미회복.
    - 로그·상태 파일을 쓰지 않는다(읽기 전용).
    - 롤백: ACCOUNT_HEALTH_AUDIT_V1=0 → enabled=False 반환.
    """
    if not account_health_audit_enabled():
        return {"enabled": False, "ok": False, "read_only": True,
                "reason": "ACCOUNT_HEALTH_AUDIT_V1=0 (롤백)",
                "candidates": [], "accounts": [], "state_accounts": []}
    now_ts = time.time() if now is None else float(now)
    win_h = float(AUDIT_WINDOW_HOURS if window_hours is None else window_hours)
    since_ts = now_ts - max(0.0, win_h) * 3600.0
    min_fail = int(AUDIT_MIN_FAILURES if min_failures is None else min_failures)
    cd_sec = float(AUDIT_COOLDOWN_SEC if cooldown_sec is None else cooldown_sec)

    per = {}
    lines_in_window = 0
    log_missing = False
    try:
        with open(usage_log, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                if not isinstance(d, dict):
                    continue
                ts = _parse_ts(d.get("ts") or d.get("started_at"))
                if ts is None or ts < since_ts or ts > now_ts + 60:
                    continue
                lines_in_window += 1
                acct = str(d.get("provider") or d.get("source") or "unknown")
                s = per.get(acct)
                if s is None:
                    s = per[acct] = {
                        "attempts": 0, "failures": 0, "successes": 0, "skipped": 0,
                        "kinds": {}, "last_failure_ts": 0.0, "last_success_ts": 0.0,
                        "repeat_failures": 0, "attempts_during_cooldown": 0,
                        "_streak": 0, "_last_fail_ts": 0.0, "models": set(),
                    }
                s["attempts"] += 1
                mdl = d.get("model_used") or d.get("model")
                if mdl:
                    s["models"].add(str(mdl))
                ok = d.get("ok")
                err = d.get("error")
                is_skipped = bool(d.get("skipped"))
                if ok is False or (err not in (None, "")):
                    if is_skipped:
                        s["skipped"] += 1
                    kind = _classify_llm_failure(d)
                    s["failures"] += 1
                    s["kinds"][kind] = s["kinds"].get(kind, 0) + 1
                    if ts > s["last_failure_ts"]:
                        s["last_failure_ts"] = ts
                    if s["_streak"] > 0:  # 직전에도 성공 없이 실패 → 반복 시도
                        s["repeat_failures"] += 1
                        if (ts - s["_last_fail_ts"]) <= cd_sec:
                            s["attempts_during_cooldown"] += 1
                    s["_streak"] += 1
                    s["_last_fail_ts"] = ts
                elif is_skipped:
                    s["skipped"] += 1
                else:
                    s["successes"] += 1
                    s["last_success_ts"] = max(s["last_success_ts"], ts)
                    s["_streak"] = 0
    except Exception:
        log_missing = True

    try:
        health = _load_unlocked(health_path)
    except Exception:
        health = {"accounts": {}}
    h_accounts = health.get("accounts") or {}

    rows = []
    for acct, s in per.items():
        h_state = None
        h_reason = ""
        reset_ts = None
        h_occ = 0.0
        for k, v in h_accounts.items():
            if not isinstance(v, dict):
                continue
            if not (k == acct or k.startswith(acct + ":")):
                continue
            occ = _parse_ts(v.get("occurred_at")) or 0.0
            if occ >= h_occ:
                h_occ = occ
                h_state = v.get("status")
                h_reason = str(v.get("reason") or "")
                reset_ts = _parse_ts(v.get("reset_at"))
        recovered = None
        basis = "no_failure"
        if s["failures"] > 0:
            if s["last_success_ts"] > s["last_failure_ts"]:
                recovered, basis = True, "success_after_failure"
            elif h_state == "cooldown" and reset_ts is not None and s["last_failure_ts"] <= reset_ts:
                if now_ts >= reset_ts:
                    recovered, basis = True, "cooldown_elapsed"
                else:
                    recovered, basis = False, "in_cooldown"
            elif h_state == "expired":
                recovered, basis = False, "expired_no_success"
            elif h_state == "active" and h_occ >= s["last_failure_ts"]:
                recovered, basis = True, "health_state_active"
            elif (now_ts - s["last_failure_ts"]) >= cd_sec:
                recovered, basis = True, "cooldown_elapsed"
            else:
                recovered, basis = False, "cooldown_active"
        is_candidate = bool(s["failures"] >= min_fail and
                            (s["repeat_failures"] > 0 or s["attempts_during_cooldown"] > 0))
        row = {
            "account": acct,
            "attempts": s["attempts"],
            "failures": s["failures"],
            "successes": s["successes"],
            "skipped": s["skipped"],
            "failure_kinds": s["kinds"],
            "repeat_failures": s["repeat_failures"],
            "attempts_during_cooldown": s["attempts_during_cooldown"],
            "last_failure_at": _now_iso(s["last_failure_ts"]) if s["last_failure_ts"] else None,
            "last_success_at": _now_iso(s["last_success_ts"]) if s["last_success_ts"] else None,
            "models": sorted(s["models"])[:5],
            "health_status": h_state,
            "health_reason": h_reason,
            "recovered": recovered,
            "recovery_basis": basis,
            "candidate": is_candidate,
        }
        # 270102 SEC④: 배정이 읽는 읽기 전용 추천 쿨다운 필드(강제 차단 아님 · 기존 키 불변)
        row.update(recommended_cooldown(s["kinds"], s["last_failure_ts"], now=now_ts))
        rows.append(row)
    rows.sort(key=lambda r: (not r["candidate"], -r["failures"], -r["attempts"], r["account"]))

    state_accounts = []
    for k, v in sorted(h_accounts.items()):
        if not isinstance(v, dict):
            continue
        st = v.get("status")
        if st not in ("cooldown", "expired"):
            continue
        occ = _parse_ts(v.get("occurred_at")) or 0.0
        rst = _parse_ts(v.get("reset_at"))
        if st == "cooldown":
            prefix = k.split(":", 1)[0]
            last_fail = max((s["last_failure_ts"] for a, s in per.items()
                             if a == prefix or a.startswith(prefix + ":")), default=0.0)
            rec = rst is not None and now_ts >= rst
            basis = "cooldown_elapsed" if rec else "in_cooldown"
            if rec and rst is not None and last_fail > rst:
                rec, basis = False, "cooldown_active"
        else:
            prefix = k.split(":", 1)[0]
            succ = max((s["last_success_ts"] for a, s in per.items()
                        if a == prefix or a.startswith(prefix + ":")), default=0.0)
            rec = bool(succ > occ)
            basis = "success_after_failure" if rec else "expired_no_success"
        if st == "cooldown" and rst is not None:
            rec_cd = max(0.0, rst - now_ts)
            rec_basis = "state_cooldown_reset_at"
            rec_until = v.get("reset_at")
        else:
            auth_sec = float(RECOVERY_COOLDOWN_POLICY["auth"]["sec"])
            rec_cd = max(0.0, (occ + auth_sec) - now_ts)
            rec_basis = "state_expired"
            rec_until = _now_iso(occ + auth_sec) if occ else None
        state_accounts.append({
            "account": k, "status": st, "reason": str(v.get("reason") or ""),
            "occurred_at": v.get("occurred_at"), "reset_at": v.get("reset_at"),
            "recovered": rec, "recovery_basis": basis,
            "recommended_cooldown_sec": round(rec_cd, 1),
            "recommended_cooldown_basis": rec_basis,
            "recommended_cooldown_until": rec_until,
            "assignment_hint": "recommend_wait" if rec_cd > 0 else "ok",
        })

    return {
        "enabled": True, "ok": True, "read_only": True,
        "window_hours": win_h, "now": _now_iso(now_ts),
        "usage_log": usage_log, "usage_log_missing": log_missing,
        "usage_log_lines_in_window": lines_in_window,
        "min_failures": min_fail, "cooldown_sec": cd_sec,
        "candidates": [r["account"] for r in rows if r["candidate"]],
        "accounts": rows,
        "state_accounts": state_accounts,
        "recovery_cooldown_policy": RECOVERY_COOLDOWN_POLICY,
        "recommended_cooldown_note": "읽기 전용 추천값(강제 차단 아님) — 배정은 recommended_cooldown_sec/assignment_hint 를 참고만 한다",
    }


if __name__ == "__main__":
    import sys
    if "--summary" in sys.argv:
        print(json.dumps(get_health_summary(), ensure_ascii=False))
    elif "--check-oauth" in sys.argv:
        print(json.dumps(check_oauth_tokens(apply=("--apply" in sys.argv), dry_run=("--dry-run" in sys.argv)), ensure_ascii=False))
    elif "--audit" in sys.argv:
        _win = None
        if "--window-hours" in sys.argv:
            try:
                _win = float(sys.argv[sys.argv.index("--window-hours") + 1])
            except (IndexError, ValueError):
                _win = None
        print(json.dumps(audit_retry_candidates(window_hours=_win), ensure_ascii=False))
    else:
        print(json.dumps(get_health_summary(), ensure_ascii=False))
