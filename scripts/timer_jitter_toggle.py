#!/usr/bin/env python3
"""261226 133탄 심화2탄(레버4): systemd 타이머 지터 drop-in 1초 롤백 토글.

정각 동시 발화(thundering herd)를 분산하려고 5개 타이머에 넣은
`~/.config/systemd/user/<unit>.timer.d/10-n100-jitter.conf` 를 껐다 켠다.

사용:
  python3 timer_jitter_toggle.py status
  python3 timer_jitter_toggle.py off      # HERMES_TIMER_JITTER=0 과 동일
  python3 timer_jitter_toggle.py on
  HERMES_TIMER_JITTER=0 python3 timer_jitter_toggle.py   # env로 off

롤백은 삭제가 아니라 `.disabled` 로 이동(delete=0) 후 daemon-reload.
"""
import os
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
UNIT_DIR = HOME / ".config/systemd/user"
UNITS = [
    "timer-hub-core038-1h",
    "timer-hub-core038-daily",
    "timer-hub-core038-3m",
    "state-wake",
    "invest-dashboard-refresh",
]
NAME = "10-n100-jitter.conf"


def _paths(unit):
    d = UNIT_DIR / f"{unit}.timer.d"
    return d / NAME, d / (NAME + ".disabled")


def apply(on: bool) -> dict:
    moved = []
    for u in UNITS:
        live, dis = _paths(u)
        if on:
            if not live.exists() and dis.exists():
                dis.rename(live)
                moved.append(f"{u}:enabled")
        else:
            if live.exists():
                live.rename(dis)
                moved.append(f"{u}:disabled")
    subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True, timeout=30)
    return {"enabled": on, "moved": moved}


def status() -> dict:
    out = {}
    for u in UNITS:
        live, dis = _paths(u)
        out[u] = "on" if live.exists() else ("disabled" if dis.exists() else "none")
    r = subprocess.run(["systemctl", "--user", "list-timers", "--all", "--no-pager"],
                       capture_output=True, text=True, timeout=20)
    nxt = {}
    for line in (r.stdout or "").splitlines():
        for u in UNITS:
            if f"{u}.timer" in line:
                nxt[u] = " ".join(line.split()[:5])
    return {"dropins": out, "next": nxt,
            "env_HERMES_TIMER_JITTER": os.environ.get("HERMES_TIMER_JITTER", "1")}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "status":
        import json
        print(json.dumps(status(), ensure_ascii=False, indent=1))
        return 0
    if argv:
        on = argv[0] not in ("off", "0", "disable", "false")
    else:
        on = os.environ.get("HERMES_TIMER_JITTER", "1") != "0"
    import json
    res = apply(on)
    res["status"] = status()["dropins"]
    print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
