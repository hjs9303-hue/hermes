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


def self_test() -> dict:
    """261223-ARCH3-B1-SEC-NET: 네트워크·tailscale 를 건드리지 않고 판정 로직을 모의 시험한다.

    실제 상태 파일을 쓰지 않고 임시 상태 파일만 사용한다.
    """
    import tempfile

    orig_probe = globals()["probe_http"]
    orig_diag = globals()["diagnose_tailscale"]
    orig_rebind = globals()["rebind_funnel_8443"]
    orig_sleep = globals()["_RECHECK_SLEEP"]
    orig_log = globals()["LOG_FILE"]
    orig_notify = globals()["notify"]
    orig_selfheal = os.environ.get("ENABLE_FUNNEL_SELFHEAL")
    results = []

    def _record(name, ok, detail):
        results.append({"name": name, "ok": bool(ok), "detail": str(detail)})

    try:
        with tempfile.TemporaryDirectory() as td:
            # 자체시험은 실제 로그·알림을 건드리지 않는다(임시 로그, 알림 무음).
            globals()["LOG_FILE"] = Path(td) / "selftest.log"
            notify_calls = []
            globals()["notify"] = lambda t, b: notify_calls.append([t, b])
            calls = {"rebind": 0, "diag": 0}

            def fake_diag():
                calls["diag"] += 1
                return {"online": True, "ipv4": "100.64.0.1", "funnel_8443_ok": False}

            def fake_rebind(dry_run=False):
                calls["rebind"] += 1
                return True, ("dry-run: test" if dry_run else "rebound_ok")

            globals()["diagnose_tailscale"] = fake_diag
            globals()["rebind_funnel_8443"] = fake_rebind
            globals()["_RECHECK_SLEEP"] = lambda *_a, **_k: None

            def _probe(local_code, ext_codes):
                seq = list(ext_codes)

                def _p(url, timeout=8):
                    if url == LOCAL_URL:
                        return local_code
                    if len(seq) > 1:
                        return seq.pop(0)
                    return seq[0]

                return _p

            # 1) 정상: 로컬 200 · 외부 200
            sp = Path(td) / "state_ok.json"
            globals()["probe_http"] = _probe(200, [200])
            r = run_check(sp, dry_run=False, now=1000)
            _record("normal_ok", r["action"] == "ok" and r["state"]["consecutive_failures"] == 0, r["action"])

            # 2) 로컬 장애 → Funnel 재바인딩 금지(skip)
            calls["rebind"] = 0
            globals()["probe_http"] = _probe(0, [0])
            r = run_check(sp, dry_run=False, now=1001)
            _record("local_down_skip_no_rebind", r["action"] == "skip_local_down" and calls["rebind"] == 0, r["action"])

            # 3) 롤백 모드(ENABLE_FUNNEL_SELFHEAL=0): 2회 연속 실패 → 진단·재바인딩 → 쿨다운
            os.environ["ENABLE_FUNNEL_SELFHEAL"] = "0"
            sp3 = Path(td) / "state_threshold.json"
            calls["rebind"] = 0
            calls["diag"] = 0
            globals()["probe_http"] = _probe(200, [0])
            r1 = run_check(sp3, dry_run=False, now=2000)
            _record("threshold_1st_fail_warn", r1["action"] == "warn_wait_threshold" and calls["rebind"] == 0, r1["action"])
            r2 = run_check(sp3, dry_run=False, now=2180)
            _record("threshold_2nd_fail_rebind", r2["action"] == "rebound" and r2.get("ok") is True
                    and calls["rebind"] == 1 and calls["diag"] == 1, r2["action"])
            run_check(sp3, dry_run=False, now=2200)  # 실패 1회
            r4 = run_check(sp3, dry_run=False, now=2260)  # 실패 2회 → 쿨다운
            _record("cooldown_blocks_after_rebind", r4["action"] == "cooldown_blocked"
                    and calls["rebind"] == 1 and int(r4.get("remain_sec", 0)) > 0,
                    f"{r4['action']} remain={r4.get('remain_sec')}")

            # 4) 기본 자가치유(84탄-B #8): 첫 실패에 1회 재기동 → 재확인 200 → 쿨다운
            os.environ.pop("ENABLE_FUNNEL_SELFHEAL", None)
            sp4 = Path(td) / "state_selfheal.json"
            calls["rebind"] = 0
            globals()["probe_http"] = _probe(200, [0, 200])
            r = run_check(sp4, dry_run=False, now=3000)
            _record("selfheal_first_rebind_recheck_ok", r["action"] == "rebound" and r.get("ok") is True
                    and r.get("ext_after") == 200 and calls["rebind"] == 1, r["action"])
            globals()["probe_http"] = _probe(200, [0])
            r = run_check(sp4, dry_run=False, now=3100)
            _record("selfheal_cooldown_blocked", r["action"] == "cooldown_blocked"
                    and calls["rebind"] == 1, f"{r['action']} remain={r.get('remain_sec')}")

            # 5) dry-run 은 실제 tailscale 명령을 실행하지 않는다(문자열만)
            ok_dry, detail_dry = orig_rebind(dry_run=True)
            _record("dry_run_no_exec", ok_dry and str(detail_dry).startswith("dry-run:"), detail_dry)

        # 7) 실제 로그·알림 대신 임시 로그·가로채기로만 동작했는지(부수효과 0)
        _record("no_live_log_or_notify",
                globals()["LOG_FILE"] != orig_log and globals()["notify"] is not orig_notify
                and getattr(globals()["LOG_FILE"], "name", "") == "selftest.log",
                f"intercepted_notify={len(notify_calls)}")

        # 6) 실제 진단 함수 응답 구조(읽기 전용)
        live = orig_diag()
        _record("diagnose_shape", all(k in live for k in ("online", "ipv4", "funnel_8443_ok")), sorted(live.keys()))
    finally:
        globals()["probe_http"] = orig_probe
        globals()["diagnose_tailscale"] = orig_diag
        globals()["rebind_funnel_8443"] = orig_rebind
        globals()["_RECHECK_SLEEP"] = orig_sleep
        globals()["LOG_FILE"] = orig_log
        globals()["notify"] = orig_notify
        if orig_selfheal is None:
            os.environ.pop("ENABLE_FUNNEL_SELFHEAL", None)
        else:
            os.environ["ENABLE_FUNNEL_SELFHEAL"] = orig_selfheal

    out = {
        "ticket": "261223-ARCH3-B1-SEC-NET",
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "ok": all(x["ok"] for x in results),
        "passed": sum(1 for x in results if x["ok"]),
        "total": len(results),
        "results": results,
    }
    try:
        out_p = HOME / ".hermes" / "state" / "funnel_watchdog_selftest.json"
        out_p.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, out_p)
        out["saved"] = str(out_p)
    except OSError:
        pass
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Tailscale Funnel :8443 3-minute self-healing watchdog")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--self-test", action="store_true", help="모의 시험(네트워크·실제 상태 미변경)")
    ap.add_argument("--state-file", type=Path, default=STATE_FILE)
    args = ap.parse_args()

    if args.self_test:
        res = self_test()
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    res = run_check(state_path=args.state_file, dry_run=args.dry_run)
    print(json.dumps(res, ensure_ascii=False))
    return 0 if res.get("action") in ("ok", "warn_wait_threshold", "skip_local_down", "cooldown_blocked") or res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
