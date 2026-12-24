#!/usr/bin/env python3
# 다리 감시 (261212-162): /ping 뿐 아니라 중심 기능(/events)까지 본다.
# 17:26 사고 원인: /ping은 살아 있었고 /events·/exec·/get-file만 500이었다.
# 토큰은 쓰지 않는다. 인증이 필요한 엔드포인트는 401이어도 '응답한다'는 뜻이므로 정상으로 본다.
import subprocess, urllib.request, urllib.error, os, time, sys  # 261224 GATEFIX: 누락 import sys

LOG = "/home/fred9303/.hermes/bridge_healthcheck.log"
STATE = "/home/fred9303/.hermes/bridge_healthcheck.state"
STREAK = "/home/fred9303/.hermes/bridge_healthcheck.streak"
UNIT = "pickle-bridge.service"
CENTRAL = "http://127.0.0.1:8090/events?limit=1"
PING = "http://127.0.0.1:8090/ping"

def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)

def probe(url, timeout=5, retries=3, backoff=(0.5, 1.0)):
    """순간 끊김 흡수용 짧은 재시도 (261216-25).

    derp-1(뉴욕 릴레이) 유휴 절단 -> 재연결 사이 1~2분 공백 동안에는 연결이
    곧바로 끊긴다(Remote end closed). 1회 프로브로는 이 순간을 '고장'으로
    오판해 연속 실패 횟수를 올렸다. 그래서 '빠르게 실패한 연결 오류'만
    0.5/1.0초 백오프로 최대 3회 다시 본다.

    단, 타임아웃(timeout)으로 끝난 경우는 재시도하지 않고 그대로 0 을
    돌려준다. 그건 부하로 느린 상태이고, 위 main() 의 SLOW 분기(재시작 금지)
    규칙을 그대로 지켜야 하기 때문이다. HTTP 응답(401/5xx)도 즉시 돌려준다.
    """
    tries = max(1, int(retries))
    for attempt in range(tries):
        started = time.time()
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
        except Exception:
            elapsed = time.time() - started
            # 타임아웃으로 끝났으면 느린 상태 -> 재시도 없이 0
            if elapsed >= timeout - 0.5:
                return 0
            if attempt == tries - 1:
                return 0
            time.sleep(backoff[min(attempt, len(backoff) - 1)])
    return 0

def recent_restarts():
    now = int(time.time())
    try:
        with open(STATE, encoding="utf-8") as f:
            ts = [int(x) for x in f.read().split() if x.isdigit()]
    except Exception:
        ts = []
    ts = [t for t in ts if now - t < 600]
    return now, ts

def bump_streak(reset=False):
    """연속 실패 횟수. reset=True 면 0으로 되돌린다."""
    try:
        n = int(open(STREAK, encoding="utf-8").read().strip() or "0")
    except Exception:
        n = 0
    n = 0 if reset else n + 1
    try:
        with open(STREAK, "w", encoding="utf-8") as f:
            f.write(str(n) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return n


def unit_age_seconds():
    """서비스가 마지막으로 (재)시작된 지 몇 초 지났는지. 모르면 None."""
    try:
        out = subprocess.run(
            ["systemctl", "--user", "show", UNIT, "-p", "ActiveEnterTimestampMonotonic"],
            capture_output=True, text=True, timeout=10).stdout.strip()
        us = int(out.split("=", 1)[1])
        if us <= 0:
            return None
        up = float(open("/proc/uptime").read().split()[0])
        return max(0.0, up - us / 1_000_000.0)
    except Exception:
        return None


def main_local():
    ping = probe(PING, timeout=8)
    central = probe(CENTRAL, timeout=25)
    if ping == 200 and central == 0:
        # NAS 부하 등으로 일시 지연일 수 있어 1회 재확인
        time.sleep(2)
        central = probe(CENTRAL, timeout=25)
    # 정상: ping 200, 중심기능이 5xx도 0(연결불가)도 아님 (200 또는 401 허용)
    if ping == 200 and central != 0 and central < 500:
        if bump_streak(reset=True) > 0:
            log("OK recovered ping=%s central=%s" % (ping, central))
        return
    # 2026-12-13 muse2: ping은 살아 있는데 중심기능만 시간초과(0)면 부하로
    # 느린 상태다. 이때 재시작하면 종료 대기가 100초 넘게 걸려 끊김이 더
    # 길어지고 반복됐다(15:59·16:05·16:07). 재시작하지 말고 다음 확인까지
    # 기다린다. 중심기능 5xx(실제 고장)나 ping 무응답은 아래에서 재시작한다.
    if ping == 200 and central == 0:
        streak = bump_streak()
        log("SLOW ping=200 central=0 (timeout) 연속 %d회 -> restart skipped, wait next check" % streak)
        return

    # 여기부터는 ping 무응답 또는 중심기능 5xx. 진짜 고장일 수 있지만
    # 부하로 /ping 조차 타임아웃나는 경우도 있다(2026-12-13 16:08 실측).
    # 한 번으로 재시작하지 않고 연속 2회(약 4분) 확인한 뒤에 손댄다.
    streak = bump_streak()
    if streak < 2:
        log("SUSPECT ping=%s central=%s (연속 %d회) -> 아직 재시작하지 않는다" % (ping, central, streak))
        return
    age = unit_age_seconds()
    if age is not None and age < 180:
        log("SUSPECT ping=%s central=%s 이지만 서비스 시작 %d초 전 -> 뜨는 중으로 보고 넘긴다"
            % (ping, central, int(age)))
        return
    now, ts = recent_restarts()
    if len(ts) >= 3:
        log("FAIL ping=%s central=%s but restart limit reached (%d/10min). manual check needed." % (ping, central, len(ts)))
        return
    log("FAIL ping=%s central=%s -> restart pickle-bridge.service (count %d)" % (ping, central, len(ts) + 1))
    ts.append(now)
    try:
        with open(STATE, "w", encoding="utf-8") as f:
            f.write(" ".join(str(t) for t in ts) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        subprocess.run(["systemctl", "--user", "--no-block", "restart", "pickle-bridge.service"],
                       timeout=40, check=False)
    except subprocess.TimeoutExpired:
        # 재시작이 40초를 넘겼다고 감시 자체를 실패로 끝내면 로그가 실패로 덮인다(2026-12-13: 24시간 8회).
        log("WARN restart pickle-bridge.service 응답 없음(40s) — 계속 진행, 상태는 따로 확인 필요")
    time.sleep(8)
    ping2, central2 = probe(PING, timeout=8), probe(CENTRAL, timeout=15)
    log("after restart ping=%s central=%s" % (ping2, central2))
    if ping2 == 200 and central2 != 0 and central2 < 500:
        bump_streak(reset=True)


# ---- 261222-STAB-BRIDGE1: 외부(공개 Funnel) 경로 감시 ----
# 왜: 2026-12-22 09:57~12:10 로컬 /ping 은 200 인데 외부
# https://musewave.tail62e386.ts.net/exec 만 HTTP=000 RC=28 로 2시간 넘게
# 죽었는데 이 감시는 로컬만 봐서 흔적을 0줄 남겼다.
EXT_PING = "https://musewave.tail62e386.ts.net/ping"
EXT_LOG = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/장애_복구_로그.jsonl"
EXT_STREAK = "/home/fred9303/.hermes/bridge_ext_probe.streak"


def _ext_probe(url, timeout=10):
    """HTTP 코드. 연결 실패/타임아웃 0. 401 은 '응답함'이라 살아 있는 것."""
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def _ext_streak(reset=False):
    try:
        n = int(open(EXT_STREAK, encoding="utf-8").read().strip() or "0")
    except Exception:
        n = 0
    n = 0 if reset else n + 1
    try:
        with open(EXT_STREAK, "w", encoding="utf-8") as f:
            f.write(str(n) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return n


def _ext_log(rec):
    """장애/복구 사건만 1줄. 정상 회차는 아무것도 쓰지 않는다."""
    try:
        import json as _json
        os.makedirs(os.path.dirname(EXT_LOG), exist_ok=True)
        with open(EXT_LOG, "a", encoding="utf-8") as f:
            f.write(_json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _ext_check():
    """로컬이 정상인데 외부만 죽는 경우를 잡는다. 재시작은 절대 하지 않는다
    (로컬 다리는 살아 있으므로 재시작하면 끊김만 길어진다)."""
    # 외부 경로는 터널 상태에 따라 한 번씩 튄다 -> 짧은 재시도로 오탐을 줄인다.
    code = _ext_probe(EXT_PING)
    if code != 200:
        time.sleep(1.0)
        code = _ext_probe(EXT_PING)
    if code == 200:
        if _ext_streak(reset=True) > 0:
            _ext_log({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                      "event": "ext_path_recovered", "ext_ping": code})
        return
    n = _ext_streak()
    log("EXT_DOWN ext_ping=%s (연속 %d회) -> 다리 재시작 안 함(funnel/터널 경로 확인 필요)" % (code, n))
    if n == 2:
        # 연속 2회(약 4분) 확인된 사건만 한 번 남긴다(계속 죽어 있는 동안 매 회차 줄이 쌓이지 않게).
        _ext_log({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                  "event": "ext_path_down", "ext_ping": code, "streak": n,
                  "note": "local bridge alive; restart skipped by design"})


def main():
    main_local()
    _ext_check()
# ---- 261222-STAB-BRIDGE1 끝 ----

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    # 261220-353: 도움말/오타 인자에도 다리 재시작 감시가 돌지 않게 (호출처는 무인자)
    import sys as _sys
    _args = _sys.argv[1:]
    _usage = "사용법: bridge_watchdog.py  (무인자만 다리 감시 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args == ["--dry-run"]:
        # 261222-STAB-BRIDGE1: 재시작·연속횟수·사건기록 없이 프로브만 한다.
        _ping = probe(PING, timeout=8)
        _central = probe(CENTRAL, timeout=25)
        _ext = _ext_probe(EXT_PING)
        try:
            os.makedirs(os.path.dirname(EXT_LOG), exist_ok=True)
            open(EXT_LOG, "a", encoding="utf-8").close()
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        print("dry-run ping=%s central=%s ext_ping=%s log=%s exists=%s" % (_ping, _central, _ext, EXT_LOG, os.path.exists(EXT_LOG)))
        raise SystemExit(0 if _ping == 200 else 1)
    if _args:
        print(_usage, file=_sys.stderr); raise SystemExit(2)
    main()
