#!/usr/bin/env python3
"""nginx_watchdog.py — 외부 통로(nginx 8443) 꺼짐 감시+자동 재시작 (구조개선 4번, 0토큰)

안전장치 (2026-12-24 지우님 결정: nginx 활성화는 내일):
  - 무장(armed) 파일이 없으면 절대 켜지 않는다. 감지+기록만 한다.
    무장 파일: ~/.hermes/state/nginx_watchdog_armed  (내일 활성화 때 이 파일을 만든다)
  - 무장 상태에서도: 설정 검사(nginx -t) 통과 + 재시작 횟수 상한(1시간 3회) 안에서만
    sudo systemctl start nginx 를 시도하고, 8443 응답까지 확인한다.
  - 결과는 ~/.hermes/logs/nginx_watchdog.log + state JSON 에 남긴다.
사용: nginx_watchdog.py [--check] [--selftest]
  --selftest: 실제 nginx 를 건드리지 않는 합성시험(가짜 상태 주입).
"""
import json, os, subprocess, sys, time
from pathlib import Path

HOME = Path.home()
ARMED = HOME / ".hermes/state/nginx_watchdog_armed"
STATE = HOME / ".hermes/state/nginx_watchdog.json"
LOG = HOME / ".hermes/logs/nginx_watchdog.log"
MAX_RESTARTS_PER_HOUR = 3


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {msg}"
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line)


def sh(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except Exception as e:
        return 1, str(e)


def real_probe():
    rc, out = sh(["systemctl", "is-active", "nginx"], 10)
    active = out.strip() == "active"
    rc2, out2 = sh(["ss", "-tln"], 10)
    listening = ":8443" in out2 and "127.0.0.1:8443" in out2
    return {"active": active, "listening_8443": listening}


def decide(probe, armed, restarts_last_hour, config_ok=True):
    """순수 판정 — 합성시험 대상. 반환: (action, reason)"""
    if probe["active"] and probe["listening_8443"]:
        return "ok", "nginx active + 8443 listening"
    if not armed:
        return "not_armed", "nginx down but watchdog not armed (활성화 전) — 켜지 않음"
    if not config_ok:
        return "config_bad", "nginx -t 실패 — 재시작 금지, 사람 확인 필요"
    if restarts_last_hour >= MAX_RESTARTS_PER_HOUR:
        return "rate_limited", f"1시간 재시작 {restarts_last_hour}회 상한 도달 — 중단"
    return "restart", "armed + config ok + 상한 이내 — 재시작 시도"


def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {"restarts": []}


def save_state(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def check():
    probe = real_probe()
    armed = ARMED.exists()
    st = load_state()
    now = time.time()
    recent = [t for t in st.get("restarts", []) if now - t < 3600]
    config_ok = True
    if armed and not probe["active"]:
        rc, _ = sh(["sudo", "-n", "nginx", "-t"], 20)
        config_ok = rc == 0
    action, reason = decide(probe, armed, len(recent), config_ok)
    result = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "probe": probe,
              "armed": armed, "action": action, "reason": reason}
    if action == "restart":
        rc, out = sh(["sudo", "-n", "systemctl", "start", "nginx"], 60)
        recent.append(now)
        time.sleep(2)
        probe2 = real_probe()
        result["restart_rc"] = rc
        result["probe_after"] = probe2
        result["recovered"] = bool(probe2["active"] and probe2["listening_8443"])
        st["restarts"] = recent
    st["last"] = result
    save_state(st)
    log(json.dumps(result, ensure_ascii=False))
    return 0 if action in ("ok", "not_armed") or result.get("recovered") else 1


def selftest():
    cases = [
        ({"active": True, "listening_8443": True}, True, 0, True, "ok"),
        ({"active": True, "listening_8443": True}, False, 0, True, "ok"),
        ({"active": False, "listening_8443": False}, False, 0, True, "not_armed"),
        ({"active": False, "listening_8443": False}, True, 0, True, "restart"),
        ({"active": False, "listening_8443": False}, True, 3, True, "rate_limited"),
        ({"active": False, "listening_8443": False}, True, 0, False, "config_bad"),
        ({"active": True, "listening_8443": False}, True, 0, True, "restart"),
        ({"active": True, "listening_8443": False}, False, 0, True, "not_armed"),
    ]
    bad = 0
    for probe, armed, n, cfg, want in cases:
        got, _ = decide(probe, armed, n, cfg)
        ok = got == want
        bad += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} probe={probe} armed={armed} n={n} cfg={cfg} -> {got} (want {want})")
    print(f"selftest {len(cases)-bad}/{len(cases)}")
    return 1 if bad else 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    sys.exit(check())
