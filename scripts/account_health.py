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
import time
import urllib.error
import urllib.parse
import urllib.request

HEALTH_PATH = "/dev/shm/account_health.json"
LOCK_PATH = "/dev/shm/account_health.lock"
TEAM_BUS_PY = "/home/fred9303/.hermes/scripts/team_bus.py"
# 261227-156: 8088 직접 게시는 queue_board_notify.post_event 정본으로 교체 (실패 시 Redis 폴백)
NOTIFY_COOLDOWN_SEC = int(os.getenv("ACCOUNT_HEALTH_NOTIFY_COOLDOWN", "3600"))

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


if __name__ == "__main__":
    import sys
    if "--summary" in sys.argv:
        print(json.dumps(get_health_summary(), ensure_ascii=False))
    elif "--check-oauth" in sys.argv:
        print(json.dumps(check_oauth_tokens(apply=("--apply" in sys.argv), dry_run=("--dry-run" in sys.argv)), ensure_ascii=False))
    else:
        print(json.dumps(get_health_summary(), ensure_ascii=False))
