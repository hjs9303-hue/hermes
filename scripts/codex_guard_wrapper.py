#!/usr/bin/env python3
"""codex_guard_wrapper.py — 1개월 한시 codex exec 안전 래퍼 (261226-213).

기능:
  1. CODEX_ENABLED=0 시 즉시 fallback_free 반환 (1초 롤백).
  2. 2027-01-26 이후 자동 만료 시 즉시 fallback_free 반환 (무손실 이탈).
  3. OPENAI_API_KEY 격리: 자식 프로세스 환경에서 OPENAI_API_KEY를 제거하고 값을 읽거나 출력하지 않음.
  4. 실패·타임아웃·바이너리 미존재 시에도 fallback_free로 안전 이탈.

CLI:
  python3 codex_guard_wrapper.py --status
  python3 codex_guard_wrapper.py --check-env
  python3 codex_guard_wrapper.py --exec "프롬프트"
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

WORKER_ID = "codex_verifier_01"
CODEX_AUTO_ID = "codex_auto"
DEFAULT_EXPIRES_AT = "2027-01-26"
DEFAULT_TIMEOUT_SEC = 120
DISABLED_VALUES = {"0", "false", "no", "off"}
ISOLATED_ENV_KEYS = ("OPENAI_API_KEY",)
_HERMES_ROOT = Path(__file__).resolve().parent.parent
if not (_HERMES_ROOT / "state").is_dir():
    _HERMES_ROOT = Path("/home/fred9303/.hermes")
RECEIPT_DIR = _HERMES_ROOT / "state" / "receipts"
CODEX_AUTO_LOCK_PATH = Path("/tmp/codex_auto_slot.lock")
CODEX_AUTO_WRITE_ALLOWLIST = (
    Path("/home/fred9303/work_staging/codex_auto"),
    Path("/home/fred9303/work_staging/gemini_2"),
)
# 261226: 실행팀 Codex Auto 3슬롯 분리 — 슬롯마다 계정(CODEX_HOME)·잠금·작업폴더·롤백 ENV를 따로 쓴다.
# codex_auto(1번)는 기존 그대로: ~/.codex(CODEX_HOME 미지정), 기존 잠금·허용목록·CODEX_AUTO_ENABLED.
CODEX_AUTO_SLOT_CONFIG: dict[str, dict[str, Any]] = {
    CODEX_AUTO_ID: {
        "codex_home": None,
        "lock_path": CODEX_AUTO_LOCK_PATH,
        "write_allowlist": CODEX_AUTO_WRITE_ALLOWLIST,
        "enabled_env": "CODEX_AUTO_ENABLED",
        "expires_env": "CODEX_AUTO_EXPIRES_AT",
    },
    "codex_auto_2": {
        "codex_home": "/home/fred9303/.codex_verifier_02",
        "lock_path": Path("/tmp/codex_auto_2_slot.lock"),
        "write_allowlist": (Path("/home/fred9303/work_staging/codex_auto_2"),),
        "enabled_env": "CODEX_AUTO_2_ENABLED",
        "expires_env": "CODEX_AUTO_2_EXPIRES_AT",
    },
    "codex_auto_3": {
        "codex_home": "/home/fred9303/.codex_verifier_03",
        "lock_path": Path("/tmp/codex_auto_3_slot.lock"),
        "write_allowlist": (Path("/home/fred9303/work_staging/codex_auto_3"),),
        "enabled_env": "CODEX_AUTO_3_ENABLED",
        "expires_env": "CODEX_AUTO_3_EXPIRES_AT",
    },
}


def _slot_config(worker_id: str) -> dict[str, Any] | None:
    """codex_auto* 슬롯 설정. 일반 감리 워커(codex_verifier_*)면 None."""
    return CODEX_AUTO_SLOT_CONFIG.get(worker_id)


def _is_codex_auto_worker(worker_id: str) -> bool:
    return worker_id in CODEX_AUTO_SLOT_CONFIG


LIMIT_PATTERNS = re.compile(
    r"(429|rate[_\s-]?limit|usage[_\s-]?limit|quota[_\s-]?(exceeded|reached|exhausted|limit)"
    r"|insufficient_quota|too many requests|hit your .*limit|한도\s*(초과|도달))",
    re.I,
)
# 261226 버그 1 수리: 정상 보고서 본문에 '429'·'한도'가 나와도 한도 도달로 오탐하지 않는다.
# 1초 롤백: CODEX_LIMIT_STRICT_V1=0 이면 예전처럼 stdout+stderr 전체에서 LIMIT_PATTERNS 를 찾는다.
LIMIT_STRICT_ENV = "CODEX_LIMIT_STRICT_V1"
LIMIT_ERROR_LINE = re.compile(
    r"^\s*(?:\[?(?:error|fatal)\]?\s*[:\-]|error\s*[:\-]|ERROR\b).*(?:429|rate[_ -]?limit|usage[_ -]?limit|quota|insufficient_quota|too many requests|한도\s*(?:초과|도달))"
    r"|^\s*(?:HTTP\s*)?429\s+Too\s+Many\s+Requests\b"
    r"|RESOURCE_EXHAUSTED",
    re.I | re.M,
)


def _limit_strict_enabled() -> bool:
    return os.environ.get(LIMIT_STRICT_ENV, "1").strip().lower() not in DISABLED_VALUES


def _detect_limit_reached(stdout: str, stderr: str, returncode: int) -> bool:
    """codex exec 결과가 '한도 도달'인지 판정한다.

    - CODEX_LIMIT_STRICT_V1=0 (롤백): 예전처럼 stdout+stderr 전체에서 LIMIT_PATTERNS 를 찾는다.
    - 기본(엄격): returncode==0 이고 정상 stdout 보고서가 있으면 본문 속 429/한도 문구는 무시한다.
      실패(returncode!=0)이거나 stdout 이 비었을 때만 한도 문구를 한도로 본다.
      returncode==0 이어도 stderr 에 명시적 API 오류 줄(ERROR ... 429 등)이 있으면 한도로 본다.
    """
    out = stdout or ""
    err = stderr or ""
    combined = f"{out}\n{err}"
    if not _limit_strict_enabled():
        return bool(LIMIT_PATTERNS.search(combined))
    if returncode == 0 and out.strip():
        return bool(LIMIT_ERROR_LINE.search(err))
    if returncode == 0:
        return bool(LIMIT_PATTERNS.search(err)) or bool(LIMIT_ERROR_LINE.search(err))
    return bool(LIMIT_PATTERNS.search(combined)) or bool(LIMIT_ERROR_LINE.search(combined))
REGISTRY_CANDIDATES = (
    _HERMES_ROOT / "state" / "workers_registry.json",
    _HERMES_ROOT / "registry" / "workers_registry.json",
    Path("/home/fred9303/.hermes/state/workers_registry.json"),
    Path("/home/fred9303/.hermes/registry/workers_registry.json"),
)


def _resolve_worker_id(worker_id: str | None = None) -> str:
    wid = (worker_id or os.environ.get("CODEX_WORKER_ID") or WORKER_ID).strip()
    return wid or WORKER_ID


def _worker_env_names(worker_id: str) -> tuple[str, str]:
    cfg = _slot_config(worker_id)
    if cfg:
        return cfg["enabled_env"], cfg["expires_env"]
    return "CODEX_ENABLED", "CODEX_EXPIRES_AT"


def _parse_expires_at(raw: str | None = None, worker_id: str = WORKER_ID) -> tuple[str, dt.date]:
    _, exp_env = _worker_env_names(worker_id)
    val = (raw or os.environ.get(exp_env) or DEFAULT_EXPIRES_AT).strip()
    try:
        parsed = dt.date.fromisoformat(val)
        return val, parsed
    except ValueError:
        return DEFAULT_EXPIRES_AT, dt.date.fromisoformat(DEFAULT_EXPIRES_AT)


def _is_enabled(worker_id: str = WORKER_ID) -> bool:
    en_env, _ = _worker_env_names(worker_id)
    raw = os.environ.get(en_env, "1").strip().lower()
    return raw not in DISABLED_VALUES


def _build_isolated_env(worker_id: str | None = None) -> dict[str, str]:
    """자식 프로세스용 격리 환경을 만든다. OPENAI_API_KEY는 무조건 제거한다.

    codex_auto_2·codex_auto_3은 자기 계정 폴더(CODEX_HOME)를 지정한다.
    codex_auto(1번)는 기존 그대로 환경을 건드리지 않는다(CODEX_HOME 미지정).
    """
    env = os.environ.copy()
    for key in ISOLATED_ENV_KEYS:
        env.pop(key, None)
    if Path("/home/fred9303/.codex").is_dir():
        env["HOME"] = "/home/fred9303"
    cfg = _slot_config(_resolve_worker_id(worker_id)) if worker_id else None
    if cfg and cfg.get("codex_home"):
        env["CODEX_HOME"] = str(cfg["codex_home"])
    return env


def _is_allowed_workspace_write(cwd: str | None, worker_id: str = CODEX_AUTO_ID) -> bool:
    if not cwd:
        return False
    try:
        resolved = Path(cwd).resolve()
    except Exception:
        return False
    _cfg = _slot_config(worker_id)
    _allowlist = tuple(_cfg["write_allowlist"]) if _cfg else CODEX_AUTO_WRITE_ALLOWLIST
    for allowed in _allowlist:
        try:
            a_res = allowed.resolve()
            if resolved == a_res or a_res in resolved.parents:
                return True
        except Exception:
            continue
    return False


def _registry_info(worker_id: str = WORKER_ID) -> dict[str, Any]:
    for path in REGISTRY_CANDIDATES:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        workers = data.get("workers") or {}
        if worker_id in workers:
            entry = workers[worker_id]
            return {
                "registered": True,
                "path": str(path),
                "team": entry.get("team", ""),
                "status": entry.get("status", "unknown"),
                "expires_at": entry.get("expires_at"),
                "dormant": bool(entry.get("dormant", False)),
            }
    return {"registered": False, "path": None}


def evaluate_guard(today: dt.date | None = None, worker_id: str | None = None) -> dict[str, Any]:
    """현재 가드 상태(활성/롤백/만료)를 평가해 공통 응답 딕셔너리를 반환한다."""
    wid = _resolve_worker_id(worker_id)
    en_env, _ = _worker_env_names(wid)
    now_date = today or dt.date.today()
    expires_str, expires_date = _parse_expires_at(worker_id=wid)
    days_remaining = (expires_date - now_date).days
    enabled = _is_enabled(wid)
    expired = now_date > expires_date
    _is_auto = _is_codex_auto_worker(wid)
    disabled_action = "disabled_stop" if _is_auto else "fallback_free"
    expired_action = "expired_stop" if _is_auto else "fallback_free"

    if not enabled:
        return {
            "ok": True,
            "worker_id": wid,
            "enabled": False,
            "expired": expired,
            "expires_at": expires_str,
            "days_remaining": days_remaining,
            "action": disabled_action,
            "reason": f"{en_env}=0",
            "api_key_isolated": True,
            "paid_fallback": False,
        }

    if expired:
        return {
            "ok": True,
            "worker_id": wid,
            "enabled": False,
            "expired": True,
            "expires_at": expires_str,
            "days_remaining": days_remaining,
            "action": expired_action,
            "reason": f"expired_after_{expires_str}",
            "api_key_isolated": True,
            "paid_fallback": False,
        }

    return {
        "ok": True,
        "worker_id": wid,
        "enabled": True,
        "expired": False,
        "expires_at": expires_str,
        "days_remaining": days_remaining,
        "action": "ready",
        "reason": "temporary_active",
        "api_key_isolated": True,
        "paid_fallback": False,
    }


def check_env_isolation(worker_id: str | None = None) -> dict[str, Any]:
    """실제 서브프로세스에서 OPENAI_API_KEY가 격리(제거)되는지 검증한다."""
    wid = _resolve_worker_id(worker_id)
    env = _build_isolated_env(wid)
    proc = subprocess.run(
        [sys.executable, "-c", "import os; print('OPENAI_API_KEY' in os.environ)"],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    leaked = proc.stdout.strip().lower() == "true"
    return {
        "ok": proc.returncode == 0 and not leaked,
        "worker_id": wid,
        "openai_api_key_present_in_child": leaked,
        "api_key_isolated": not leaked,
        "paid_fallback": False,
    }


def _write_receipt(payload: dict[str, Any], ticket_id: str = "", receipt_out: str = "") -> str | None:
    try:
        RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
        last_path = RECEIPT_DIR / f"{payload.get('worker_id', CODEX_AUTO_ID)}_last.json"
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        last_path.write_text(text, encoding="utf-8")
        if ticket_id:
            safe_tid = re.sub(r"[^A-Za-z0-9_.-]+", "_", ticket_id)
            (RECEIPT_DIR / f"{payload.get('worker_id', CODEX_AUTO_ID)}_{safe_tid}.json").write_text(text, encoding="utf-8")
        if receipt_out:
            rp = Path(receipt_out)
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(text, encoding="utf-8")
        return str(last_path)
    except Exception:
        return None


def run_codex_exec(
    prompt: str,
    sandbox: str = "read-only",
    model: str = "",
    cwd: str | None = None,
    timeout: int = DEFAULT_TIMEOUT_SEC,
    worker_id: str | None = None,
    ticket_id: str = "",
    lease_token: str = "",
    receipt_out: str = "",
) -> dict[str, Any]:
    """codex exec를 가드 조건 아래 실행한다. 비활성·만료·오류·한도 시 paid fallback 없이 안전 이탈."""
    wid = _resolve_worker_id(worker_id)
    guard = evaluate_guard(worker_id=wid)
    if guard["action"] != "ready":
        return {**guard, "ok": False, "limit_reached": False}

    is_auto = _is_codex_auto_worker(wid)
    slot_cfg = _slot_config(wid) if is_auto else None
    if is_auto:
        if sandbox == "danger-full-access":
            return {
                **guard,
                "ok": False,
                "action": "sandbox_blocked",
                "reason": f"danger_full_access_forbidden_for_{wid}",
                "limit_reached": False,
            }
        if sandbox == "workspace-write" and not _is_allowed_workspace_write(cwd, wid):
            return {
                **guard,
                "ok": False,
                "action": "sandbox_blocked",
                "reason": "workspace_write_outside_allowlist",
                "limit_reached": False,
            }

    codex_bin = shutil.which("codex") or (
        "/home/fred9303/.local/lib/node/bin/codex"
        if Path("/home/fred9303/.local/lib/node/bin/codex").is_file()
        else None
    )
    if not codex_bin:
        return {
            **guard,
            "ok": False,
            "action": "fallback_free" if not is_auto else "binary_missing",
            "reason": "codex_binary_not_found",
            "limit_reached": False,
        }

    lock_f = None
    if is_auto:
        lock_path = slot_cfg["lock_path"]
        lock_f = open(lock_path, "w", encoding="utf-8")
        try:
            fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock_f.close()
            return {
                **guard,
                "ok": False,
                "action": "slot_busy",
                "reason": "slot_busy_1_concurrent",
                "lock_path": str(lock_path),
                "limit_reached": False,
            }

    started_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    t0 = time.monotonic()
    try:
        cmd = [codex_bin, "exec", "--skip-git-repo-check", "--ephemeral", "--sandbox", sandbox]
        if model:
            cmd.extend(["--model", model])
        cmd.append(prompt)

        try:
            proc = subprocess.run(
                cmd,
                env=_build_isolated_env(wid),
                cwd=cwd or None,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            res = {
                **guard,
                "ok": False,
                "action": "fallback_free" if not is_auto else "timeout",
                "reason": f"timeout_{timeout}s",
                "limit_reached": False,
            }
            if is_auto:
                _write_receipt({**res, "ticket_id": ticket_id, "lease_token": lease_token, "sandbox": sandbox,
                                "cwd": cwd or "", "started_at": started_at,
                                "finished_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                                "duration_sec": round(time.monotonic() - t0, 2)}, ticket_id, receipt_out)
            return res
        except OSError as exc:
            return {
                **guard,
                "ok": False,
                "action": "fallback_free" if not is_auto else "os_error",
                "reason": f"os_error:{type(exc).__name__}",
                "limit_reached": False,
            }

        is_limit = _detect_limit_reached(proc.stdout or "", proc.stderr or "", proc.returncode)
        finished_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")
        duration_sec = round(time.monotonic() - t0, 2)

        if proc.returncode != 0 or is_limit:
            action = "limit_waiting" if is_limit else ("fallback_free" if not is_auto else "exec_failed")
            reason = "limit_waiting" if is_limit else f"codex_exit_{proc.returncode}"
            res = {
                **guard,
                "ok": False,
                "action": action,
                "reason": reason,
                "limit_reached": is_limit,
                "returncode": proc.returncode,
                "stderr_tail": (proc.stderr or "")[-400:],
            }
            if is_auto:
                rpath = _write_receipt({
                    **res,
                    "ticket_id": ticket_id,
                    "lease_token": lease_token,
                    "sandbox": sandbox,
                    "cwd": cwd or "",
                    "started_at": started_at,
                    "finished_at": finished_at,
                    "duration_sec": duration_sec,
                    "stdout_sha256": hashlib.sha256((proc.stdout or "").encode("utf-8")).hexdigest(),
                    "stdout_preview": (proc.stdout or "")[:300],
                }, ticket_id, receipt_out)
                if rpath:
                    res["receipt_path"] = rpath
            return res

        res = {
            **guard,
            "ok": True,
            "action": "executed",
            "limit_reached": False,
            "returncode": 0,
            "stdout": proc.stdout,
            "duration_sec": duration_sec,
        }
        if is_auto:
            rpath = _write_receipt({
                "ok": True,
                "worker_id": wid,
                "ticket_id": ticket_id,
                "lease_token": lease_token,
                "sandbox": sandbox,
                "cwd": cwd or "",
                "started_at": started_at,
                "finished_at": finished_at,
                "duration_sec": duration_sec,
                "returncode": 0,
                "action": "executed",
                "limit_reached": False,
                "paid_fallback": False,
                "api_key_isolated": True,
                "stdout_sha256": hashlib.sha256((proc.stdout or "").encode("utf-8")).hexdigest(),
                "stdout_preview": (proc.stdout or "")[:300],
            }, ticket_id, receipt_out)
            if rpath:
                res["receipt_path"] = rpath
        return res
    finally:
        if lock_f is not None:
            try:
                fcntl.flock(lock_f, fcntl.LOCK_UN)
                lock_f.close()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="1개월 한시 codex exec 안전 래퍼")
    parser.add_argument("--worker-id", default="", help="워커 ID (기본 codex_verifier_01 또는 codex_auto)")
    parser.add_argument("--status", action="store_true", help="현재 가드 및 등록 상태 출력")
    parser.add_argument("--check-env", action="store_true", help="OPENAI_API_KEY 서브프로세스 격리 확인")
    parser.add_argument("--exec", dest="exec_prompt", default="", help="가드 아래 codex exec 실행")
    parser.add_argument("--sandbox", default="read-only", choices=("read-only", "workspace-write", "danger-full-access"))
    parser.add_argument("--model", default="")
    parser.add_argument("--cwd", default="")
    parser.add_argument("--ticket-id", default="")
    parser.add_argument("--lease-token", default="")
    parser.add_argument("--receipt-out", default="")
    parser.add_argument("--timeout", type=int, default=int(os.environ.get("CODEX_TIMEOUT_SEC", str(DEFAULT_TIMEOUT_SEC))))
    args = parser.parse_args(argv)
    wid = _resolve_worker_id(args.worker_id)

    if args.check_env:
        res = check_env_isolation(worker_id=wid)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1

    if args.exec_prompt:
        res = run_codex_exec(
            prompt=args.exec_prompt,
            sandbox=args.sandbox,
            model=args.model,
            cwd=args.cwd or None,
            timeout=args.timeout,
            worker_id=wid,
            ticket_id=args.ticket_id,
            lease_token=args.lease_token,
            receipt_out=args.receipt_out,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1

    status = evaluate_guard(worker_id=wid)
    codex_bin = shutil.which("codex") or (
        "/home/fred9303/.local/lib/node/bin/codex"
        if Path("/home/fred9303/.local/lib/node/bin/codex").is_file()
        else None
    )
    status["codex_bin"] = codex_bin
    status["registry"] = _registry_info(worker_id=wid)
    _cfg = _slot_config(wid)
    if _cfg:
        status["slot"] = {
            "codex_home": _cfg["codex_home"],
            "lock_path": str(_cfg["lock_path"]),
            "write_allowlist": [str(p) for p in _cfg["write_allowlist"]],
            "enabled_env": _cfg["enabled_env"],
            "expires_env": _cfg["expires_env"],
        }
    print(json.dumps(status, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
