#!/usr/bin/env python3
"""service_watchdog.py — 서비스가 멈추면 스스로 살린다 (261212-209, 162 확장)

162번(bridge_watchdog)은 다리만 봤다. 여기서는 다리 + 대시보드(공부앱·음악앱 포함)를
같은 방식으로 감시한다. 규칙:
- 정해진 URL 을 실제로 찔러 본다. HTTP 5xx/무응답/유닛 inactive 면 고장으로 본다.
- 고장이면 해당 systemd --user 유닛을 restart 한다.
- 10분에 3번 넘게 재시작하면 그 서비스는 손대지 않고 기록만 남긴다(무한 반복 방지).
- 모든 판정과 재시작은 ~/.hermes/service_healthcheck.log 에 남긴다.
- 토큰은 쓰지 않는다. 인증이 필요한 엔드포인트는 401/404 도 "응답함"으로 본다.
"""
import json
import os
import subprocess
import time
import urllib.error
import urllib.request

LOG = "/home/fred9303/.hermes/service_healthcheck.log"
STATE = "/home/fred9303/.hermes/service_healthcheck.state.json"
MAX_RESTARTS = 3
WINDOW_SEC = 600

# name, unit, 확인할 URL 목록, 필수로 200 이어야 하는 URL(나머지는 응답만 하면 정상)
# 다리(pickle-bridge)는 162번 bridge-watchdog 이 이미 2분마다 보고 재시작한다.
# 여기서 또 재시작하면 이중 재시작이 되므로 다루지 않는다.
CHECKS = [
    {
        "name": "dashboard",
        "unit": "hermes-dashboard-web.service",
        "urls": [
            "http://127.0.0.1:8082/health",
            "http://127.0.0.1:8082/",
            "http://127.0.0.1:8082/study-app",
            "http://127.0.0.1:8082/music-app",
        ],
        "strict": [
            "http://127.0.0.1:8082/health",
            "http://127.0.0.1:8082/",
            "http://127.0.0.1:8082/study-app",
            "http://127.0.0.1:8082/music-app",
        ],
    },
]


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        if os.path.exists(LOG) and os.path.getsize(LOG) > 1024 * 1024:
            os.replace(LOG, LOG + ".1")
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def probe(url, timeout=8):
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def unit_active(unit):
    try:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True, text=True, timeout=10,
        )
        return r.stdout.strip() == "active"
    except Exception:
        return False


def load_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_state(d):
    try:
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(tmp, STATE)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def recent(state, name):
    now = int(time.time())
    ts = [t for t in state.get(name, []) if isinstance(t, int) and now - t < WINDOW_SEC]
    return now, ts


def _problems(c):
    codes = {}
    for u in c["urls"]:
        codes[u] = probe(u)
    problems = []
    for u in c["strict"]:
        if codes.get(u) != 200:
            problems.append("%s=%s" % (u.rsplit("/", 1)[-1] or "root", codes.get(u)))
    for u, code in codes.items():
        if u in c["strict"]:
            continue
        if code == 0 or code >= 500:
            problems.append("%s=%s" % (u.rsplit("/", 1)[-1], code))
    if not unit_active(c["unit"]):
        problems.append("unit=inactive")
    return problems


def check_one(c, state):
    """고장이면 True. 고쳤으면 'fixed', 손 못 댔으면 'stuck' 문자열도 함께 돌려준다."""
    problems = _problems(c)
    if problems:
        # 일꾼이 일부러 다시 시작하는 중이거나 잠깐 밀린 것일 수 있다.
        # 한 번 더 확인하고도 같은 고장이면 그때만 다시 시작한다.
        time.sleep(6)
        problems = _problems(c)
    if problems and int(time.strftime("%M")) < 5:
        # 261215-53: 정각 5분 창(00~04분)에는 배치 부하를 고려해 1회 더 확인(총 3회)
        time.sleep(6)
        problems = _problems(c)
    if not problems:
        return False, None

    detail = ",".join(problems)
    now, ts = recent(state, c["name"])
    if len(ts) >= MAX_RESTARTS:
        log("FAIL %s %s but restart limit reached (%d/%dmin) -> manual check"
            % (c["name"], detail, len(ts), WINDOW_SEC // 60))
        return True, "stuck"

    ts.append(now)
    state[c["name"]] = ts
    log("FAIL %s %s -> restart %s (count %d)"
        % (c["name"], detail, c["unit"], len(ts)))
    try:
        if c["unit"] == "hermes-dashboard-web.service":
            # 261215-53: 대시보드 재시작은 단일 래퍼(5분 쿨다운·444 자동 재잠금) 경유
            env = dict(os.environ)
            env["RESTART_WHO"] = "service_watchdog"
            env["RESTART_REASON"] = "watchdog:" + detail
            subprocess.run(
                ["/usr/bin/env", "bash", "/home/fred9303/.hermes/scripts/dashboard_restart.sh"],
                capture_output=True, text=True, timeout=90, env=env,
            )
        else:
            subprocess.run(
                ["systemctl", "--user", "restart", c["unit"]],
                capture_output=True, text=True, timeout=60,
            )
    except Exception as e:
        log("restart error %s: %s" % (c["unit"], e))

    # 살아날 시간을 준다 (앱은 기동에 몇 초 걸린다)
    for _ in range(12):
        time.sleep(3)
        if unit_active(c["unit"]):
            codes2 = {u: probe(u) for u in c["strict"]}
            if all(v == 200 for v in codes2.values()):
                break

    after = ",".join("%s=%s" % (u.rsplit("/", 1)[-1] or "root", probe(u)) for u in c["strict"])
    log("after restart %s %s" % (c["name"], after))
    return True, "fixed"


def notify(title, msg):
    """실패/복구는 ntfy_core_push 정본 경로로도 알린다(있으면). 없으면 조용히 넘어간다."""
    try:
        try:
            import ntfy_core_push
        except ImportError:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            import ntfy_core_push
        ntfy_core_push.push_notice(
            "service_watchdog", title.encode("ascii", "ignore").decode() or "N100 health", msg,
            topic="n100-health", tags="wrench", gap_min=0, again_hours=0,
        )
    except Exception as _io_warn:
        print(f"[io_warn] {_io_warn}", file=sys.stderr)


def main():
    # 261215-53: server.py 쓰기 가능 10분 초과 시 메타루프 확정 고장 발행
    try:
        import sys as _sys
        if "/home/fred9303/.hermes/scripts" not in _sys.path:
            _sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        from server_lock_guard import check_server_lock
        lock_res = check_server_lock()
        if lock_res.get("confirmed_failure"):
            log("SERVER_PY_UNLOCK_GT10M mode=%s sec=%s ticket=%s"
                % (lock_res.get("mode"), lock_res.get("unlocked_sec"), lock_res.get("ticket") or "deduped"))
    except Exception as e:
        log("server_lock_guard error: %s" % e)

    state = load_state()
    fixed, stuck = [], []
    for c in CHECKS:
        try:
            broken, result = check_one(c, state)
        except Exception as e:
            log("check error %s: %s" % (c["name"], e))
            continue
        if result == "fixed":
            fixed.append(c["name"])
        elif result == "stuck":
            stuck.append(c["name"])
        elif broken:
            stuck.append(c["name"])
    save_state(state)

    if fixed or stuck:
        log("summary fixed=%s stuck=%s" % (",".join(fixed) or "-", ",".join(stuck) or "-"))
        notify("N100 자동 복구", "fixed=%s stuck=%s" % (",".join(fixed) or "-", ",".join(stuck) or "-"))
        print("WATCHDOG_ACTION fixed=%s stuck=%s" % (fixed, stuck))
        return 0
    print("WATCHDOG_OK all services healthy")
    return 0


if __name__ == "__main__":
    # 261220-349: 도움말/오타 인자에도 복구 감시가 돌지 않게 (호출처는 전부 무인자)
    import sys as _sys
    _args = _sys.argv[1:]
    _usage = "사용법: service_watchdog.py  (무인자만 서비스 복구 감시 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=_sys.stderr); raise SystemExit(2)
    try:
        subprocess.run(["/usr/bin/python3","/home/fred9303/.hermes/scripts/bottleneck_guard.py"],timeout=50,capture_output=True)
        subprocess.run(["/usr/bin/python3","/home/fred9303/.hermes/scripts/supervisor_lanes.py"],timeout=50,capture_output=True)
        subprocess.run(["/usr/bin/python3","/home/fred9303/.hermes/scripts/queue_outlet.py"],timeout=50,capture_output=True)
    except Exception:
        pass
    raise SystemExit(main())
