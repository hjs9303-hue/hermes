#!/usr/bin/env python3
"""funnel_watchdog.py — Tailscale Funnel :8443 3분 자가복구 워치독.

규칙:
1. 로컬 http://127.0.0.1:8082/health 가 HTTP 200 정상일 때만 외부 Funnel 상태를 판정한다.
   로컬이 죽었으면 service_watchdog.py 몫이므로 Funnel 재바인딩을 하지 않는다.
2. 외부 https://musewave.tail62e386.ts.net:8443/health 가 2회 연속 실패하면:
   - tailscale status --json 으로 Online / IPv4 할당을 진단하고
   - tailscale funnel status --json 으로 :8443 매핑을 확인한 뒤
   - tailscale funnel --bg --https=8443 http://127.0.0.1:8082 로 :8443 만 선택 재바인딩한다.
     (기존 8090/8091 Funnel 매핑은 절대 reset 하지 않는다.)
3. 쿨다운 가드(기본 900초 = 15분)로 무한 재바인딩을 막고, 복구/차단 시 n100-notify 로 알린다.
"""
import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

HOME = Path.home()
STATE_FILE = HOME / ".hermes" / "state" / "funnel_watchdog_state.json"
LOG_FILE = HOME / ".hermes" / "logs" / "funnel_watchdog.log"
LOCAL_URL = "http://127.0.0.1:8082/health"
EXTERNAL_URL = "https://musewave.tail62e386.ts.net:8443/health"
FUNNEL_HOST_PORT = "musewave.tail62e386.ts.net:8443"
FUNNEL_TARGET = "http://127.0.0.1:8082"
FAIL_THRESHOLD = 2
COOLDOWN_SEC = 900
# 84탄-B #8: 로컬 :8082 은 200 인데 외부 Funnel 만 실패하면 1회 자동 재기동(재바인딩) 후 재확인.
# ENABLE_FUNNEL_SELFHEAL=0 으로 1초 롤백(기존 2회 임계·재바인딩 경로 그대로).
RECHECK_SEC = float(os.getenv("FUNNEL_RECHECK_SEC", "2"))
_RECHECK_SLEEP = time.sleep


def _selfheal_enabled() -> bool:
    return os.getenv("ENABLE_FUNNEL_SELFHEAL", "1") != "0"


def log(msg: str) -> None:
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > 1024 * 1024:
            LOG_FILE.replace(LOG_FILE.with_suffix(".log.1"))
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except OSError:
        pass


def notify(title: str, body: str) -> None:
    try:
        subprocess.run(["n100-notify", title, body], capture_output=True, text=True, timeout=15)
    except Exception:
        pass


def probe_http(url: str, timeout: int = 8) -> int:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {"consecutive_failures": 0, "last_rebind_ts": 0, "last_status": "init"}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def diagnose_tailscale() -> dict:
    info = {"online": False, "ipv4": None, "funnel_8443_ok": False}
    try:
        r = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=10)
        if r.returncode == 0:
            d = json.loads(r.stdout)
            self_node = d.get("Self", {})
            info["online"] = bool(self_node.get("Online", False))
            ips = self_node.get("TailscaleIPs") or []
            for ip in ips:
                if "." in ip:
                    info["ipv4"] = ip
                    break
    except Exception as exc:
        info["status_err"] = type(exc).__name__

    try:
        r2 = subprocess.run(["tailscale", "funnel", "status", "--json"], capture_output=True, text=True, timeout=10)
        if r2.returncode == 0:
            fd = json.loads(r2.stdout)
            web = fd.get("Web", {}).get(FUNNEL_HOST_PORT, {})
            proxy = web.get("Handlers", {}).get("/", {}).get("Proxy", "")
            allow = fd.get("AllowFunnel", {}).get(FUNNEL_HOST_PORT, False)
            info["funnel_8443_ok"] = (proxy == FUNNEL_TARGET and bool(allow))
    except Exception as exc:
        info["funnel_err"] = type(exc).__name__

    return info


def rebind_funnel_8443(dry_run: bool = False) -> tuple[bool, str]:
    cmd = ["tailscale", "funnel", "--bg", "--https=8443", FUNNEL_TARGET]
    if dry_run:
        return True, f"dry-run: {' '.join(cmd)}"
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        if r.returncode == 0:
            return True, "rebound_ok"
        return False, (r.stderr or r.stdout or f"rc={r.returncode}").strip()[:120]
    except Exception as exc:
        return False, type(exc).__name__


def run_check(state_path: Path = STATE_FILE, dry_run: bool = False, now: int | None = None) -> dict:
    ts = int(now if now is not None else time.time())
    state = load_state(state_path)
    local_code = probe_http(LOCAL_URL)

    if local_code != 200:
        state["last_status"] = f"local_down:{local_code}"
        save_state(state_path, state)
        log(f"SKIP local_down={local_code}")
        return {"action": "skip_local_down", "local_code": local_code, "state": state}

    ext_code = probe_http(EXTERNAL_URL)
    if ext_code == 200:
        state["consecutive_failures"] = 0
        state["last_status"] = "ok"
        save_state(state_path, state)
        log("OK local=200 external=200")
        return {"action": "ok", "local_code": local_code, "ext_code": ext_code, "state": state}

    fails = int(state.get("consecutive_failures", 0)) + 1
    state["consecutive_failures"] = fails
    state["last_status"] = f"ext_fail:{ext_code}"

    # ── 84탄 #8: 로컬 정상(200)·외부만 실패 → 쿨다운당 1회 자동 재기동 → 재확인 ──
    if _selfheal_enabled():
        last_rebind = int(state.get("last_rebind_ts", 0))
        if ts - last_rebind < COOLDOWN_SEC:
            remain = COOLDOWN_SEC - (ts - last_rebind)
            save_state(state_path, state)
            log(f"SELFHEAL COOLDOWN active remain={remain}s consecutive={fails}")
            return {"action": "cooldown_blocked", "remain_sec": remain, "local_code": local_code,
                    "ext_code": ext_code, "state": state}
        diag = diagnose_tailscale()
        ok, detail = rebind_funnel_8443(dry_run=dry_run)
        state["last_rebind_ts"] = ts
        if ok:
            ext_after = ext_code
            if not dry_run:
                try:
                    _RECHECK_SLEEP(max(0.0, RECHECK_SEC))
                except Exception:
                    pass
                ext_after = probe_http(EXTERNAL_URL)
            if dry_run or ext_after == 200:
                state["consecutive_failures"] = 0
                state["last_status"] = "rebound_ok" if not dry_run else "rebound_dry_run"
                save_state(state_path, state)
                log(f"SELFHEAL REBIND ok detail={detail} ext_after={ext_after} diag={diag}")
                if not dry_run:
                    notify("Funnel 워치독 복구", f"로컬 200·외부 실패({ext_code}) → 1회 재기동 복구: {detail}")
                return {"action": "rebound", "ok": True, "detail": detail, "ext_after": ext_after,
                        "diag": diag, "state": state}
            state["last_status"] = f"rebound_no_effect:{ext_after}"
            save_state(state_path, state)
            log(f"SELFHEAL REBIND no_effect detail={detail} ext_after={ext_after} diag={diag}")
            if not dry_run:
                notify("Funnel 워치독 재기동 후 실패", f":8443 1회 재기동 했으나 외부 응답 {ext_after}: {detail}")
            return {"action": "rebound", "ok": False, "detail": detail, "ext_after": ext_after,
                    "diag": diag, "state": state}
        state["last_status"] = f"rebind_fail:{detail}"
        save_state(state_path, state)
        log(f"SELFHEAL REBIND fail detail={detail} diag={diag}")
        if not dry_run:
            notify("Funnel 워치독 실패", f":8443 재기동 실패: {detail}")
        return {"action": "rebound", "ok": False, "detail": detail, "diag": diag, "state": state}

    if fails < FAIL_THRESHOLD:
        save_state(state_path, state)
        log(f"WARN ext_fail={ext_code} consecutive={fails}/{FAIL_THRESHOLD}")
        return {"action": "warn_wait_threshold", "local_code": local_code, "ext_code": ext_code, "state": state}

    last_rebind = int(state.get("last_rebind_ts", 0))
    if ts - last_rebind < COOLDOWN_SEC:
        remain = COOLDOWN_SEC - (ts - last_rebind)
        save_state(state_path, state)
        log(f"COOLDOWN active remain={remain}s consecutive={fails}")
        return {"action": "cooldown_blocked", "remain_sec": remain, "local_code": local_code, "ext_code": ext_code, "state": state}

    diag = diagnose_tailscale()
    ok, detail = rebind_funnel_8443(dry_run=dry_run)
    state["last_rebind_ts"] = ts
    if ok:
        state["consecutive_failures"] = 0
        state["last_status"] = "rebound_ok" if not dry_run else "rebound_dry_run"
        save_state(state_path, state)
        log(f"REBIND ok detail={detail} diag={diag}")
        if not dry_run:
            notify("Funnel 워치독 복구", f":8443 외부 응답 실패({fails}회)로 재바인딩 실행: {detail}")
        return {"action": "rebound", "ok": True, "detail": detail, "diag": diag, "state": state}

    state["last_status"] = f"rebind_fail:{detail}"
    save_state(state_path, state)
    log(f"REBIND fail detail={detail} diag={diag}")
    if not dry_run:
        notify("Funnel 워치독 실패", f":8443 재바인딩 실패: {detail}")
    return {"action": "rebound", "ok": False, "detail": detail, "diag": diag, "state": state}


def main() -> int:
    ap = argparse.ArgumentParser(description="Tailscale Funnel :8443 3-minute self-healing watchdog")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--state-file", type=Path, default=STATE_FILE)
    args = ap.parse_args()

    res = run_check(state_path=args.state_file, dry_run=args.dry_run)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("action") in ("ok", "warn_wait_threshold", "skip_local_down", "cooldown_blocked") or res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
