#!/usr/bin/env python3
"""0-token 4-domain hub sync for timer-hub-core038 (15m / 1h).
No new daemons/timers; runs ticket_bug_scan, ast_bug_scan, ui_bug_scan, and refreshes system_health.json.
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))


def _hermes_home() -> pathlib.Path:
    home = pathlib.Path.home()
    if (home / ".hermes/scripts/ast_bug_scan.py").exists():
        return home / ".hermes"
    return pathlib.Path("/home/fred9303/.hermes")


H = _hermes_home()
SCRIPTS = H / "scripts"
STATE = H / "state"


def _atomic_write_json(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _run_json_cmd(cmd: list[str], timeout_s: int = 60) -> dict:
    env = dict(os.environ)
    env["HOME"] = str(H.parent)
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, env=env)
    except subprocess.TimeoutExpired:
        return {"ok": False, "err": f"timeout after {timeout_s}s"}
    out = (r.stdout or "").strip()
    if r.returncode != 0 and not out:
        return {"ok": False, "rc": r.returncode, "err": (r.stderr or "")[-200:]}
    try:
        # Handle scripts that may emit a warning line before JSON
        for line in reversed(out.splitlines()):
            line = line.strip()
            if line.startswith("{"):
                return json.loads(line)
        return json.loads(out)
    except Exception as e:
        return {"ok": False, "rc": r.returncode, "parse_err": str(e)[:120]}


def _save_scan_result(path: pathlib.Path, res: dict, ts: str) -> dict:
    """실패·빈값일 때 기존 정상 파일을 덮지 않고 실패를 또렷이 알린다(작업팩 02)."""
    # 261231-786 체크2: 적발 있어 ok=False인 정직한 검사 결과도 최신본으로 저장한다(낡은본 동결 방지).
    #   seen>0·not_seen 아님·counts 있을 때만. 롤백 HUB_SAVE_HONEST_SCAN_V1=0 (구 ok=True만 저장).
    _honest_scan = (
        os.getenv("HUB_SAVE_HONEST_SCAN_V1", "1") != "0"
        and isinstance(res, dict)
        and isinstance(res.get("counts"), dict) and bool(res["counts"])
        and (res.get("seen") is None or (isinstance(res.get("seen"), int) and res["seen"] > 0))
        and not res.get("not_seen")
        and "err" not in res and "parse_err" not in res
    )
    if not _honest_scan and (not isinstance(res, dict) or res.get("ok") is not True or not isinstance(res.get("counts"), dict) or not res["counts"]):
        return {
            "ok": False,
            "preserved_existing": path.exists(),
            "err": (res or {}).get("err") or (res or {}).get("parse_err") or "invalid_or_empty_scan",
        }
    res["ts"] = ts
    _atomic_write_json(path, res)
    return {"ok": True, "counts": res["counts"]}


def run_15m() -> dict:
    ts = datetime.now(KST).isoformat(timespec="seconds")
    ticket_res = _run_json_cmd([sys.executable, str(SCRIPTS / "ticket_bug_scan.py"), "--apply", "--json"], timeout_s=30)
    ticket_saved = _save_scan_result(STATE / "ticket_bug_scan_latest.json", ticket_res, ts)

    ast_res = _run_json_cmd([sys.executable, str(SCRIPTS / "ast_bug_scan.py"), "--json", "--ledger-apply"], timeout_s=60)
    if isinstance(ast_res, dict) and isinstance(ast_res.get("counts"), dict) and ast_res["counts"]:
        ast_res["ts"] = ts
        _atomic_write_json(STATE / "ast_bug_scan_latest.json", ast_res)
        ast_saved = {"ok": True, "counts": ast_res["counts"]}
    else:
        ast_saved = {"ok": False, "preserved_existing": (STATE / "ast_bug_scan_latest.json").exists()}
    return {"ticket": ticket_saved, "ast": ast_saved}


def run_1h() -> dict:
    ts = datetime.now(KST).isoformat(timespec="seconds")
    # 261228 HUB_UIBUG_TIMEOUT_150_V1: ui_bug_scan 90→150초 (롤백: ENV=0 → 90초)
    _ui_timeout = 150 if os.getenv("HUB_UIBUG_TIMEOUT_150_V1", "1") != "0" else 90
    ui_res = _run_json_cmd(["/usr/bin/python3", str(SCRIPTS / "ui_bug_scan.py")], timeout_s=_ui_timeout)
    if isinstance(ui_res, dict) and ui_res and "err" not in ui_res and "parse_err" not in ui_res:
        # 261231-786 체크2: ui payload ok 하드코딩 금지(롤백 HUB_UI_HONEST_V1=0).
        _ui_failed = [k for k, v in ui_res.items() if isinstance(v, dict) and (v.get("err") or (v.get("console_err") or 0) > 0 or (v.get("http_fail") or 0) > 0)]
        payload = {"ts": ts, "ok": os.getenv("HUB_UI_HONEST_V1", "1") == "0" or not _ui_failed,
                   "failed_apps": _ui_failed, "apps": ui_res}
        _atomic_write_json(STATE / "ui_bug_scan_latest.json", payload)
    # 261223-CORE-053: 1시간 주기 수집기 신선도 동시 갱신 (신규 타이머 0개)
    try:
        env = dict(os.environ)
        env["HOME"] = str(H.parent)
        subprocess.run(["/usr/bin/python3", str(SCRIPTS / "collector_freshness_check.py")],
                       capture_output=True, text=True, timeout=60, env=env)
    except Exception:
        pass
    # 261223-CORE-052 + 054: 7종 0토큰 검사기 1시간 주기 합산
    scan_summary = {}
    for name in (
        "sec_bug_scan", "sync_bug_scan", "perf_bug_scan",
        "data_bug_scan", "api_route_scan", "skill_bug_scan", "complaint_bug_scan",
    ):
        res = _run_json_cmd([sys.executable, str(SCRIPTS / f"{name}.py"), "--json"], timeout_s=15)
        scan_summary[name] = _save_scan_result(STATE / f"{name}_latest.json", res, ts)
    return {"ui_apps": list(ui_res.keys()) if isinstance(ui_res, dict) else [], "scans": scan_summary}


def refresh_health() -> None:
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import system_health_snapshot
    system_health_snapshot.refresh(force=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("15m", "1h", "all"), default="15m")
    args = ap.parse_args()
    summary = {}
    if args.mode in ("15m", "all"):
        summary["15m"] = run_15m()
    if args.mode in ("1h", "all"):
        summary["1h"] = run_1h()
    refresh_health()
    print(json.dumps({"ok": True, "mode": args.mode, "summary": summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_token_hub_sync', 1, True)
    raise SystemExit(main())
