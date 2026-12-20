#!/usr/bin/env python3
"""261217-48 타이머 정리 검증 (게이트 verify_cmd).

확인
 1) state_wake.py·queue_board_notify.py 문법
 2) state_wake selftest VERDICT OK (임시 폴더)
 3) state-wake.path·state-wake.timer 가 enabled/active
 4) 13개 주기 타이머가 모두 disabled
 5) queue_board_notify 에 상태 훅이 붙어 있음
"""
import os
import subprocess
import sys

S = os.path.expanduser("~/.hermes/scripts")
U = os.path.expanduser("~/.config/systemd/user")
TIMERS = [
    "hq-run", "factory-supervisor", "render-team", "hermes-queue-auto-verify",
    "hermes-reconcile", "worker-status-watcher", "hermes-debates-snapshot",
    "hermes-learned", "prepare-pipeline", "ticket-wake", "prepare-ahead",
    "grafana-push", "state-heal",
]
fails = []


def sh(*a):
    p = subprocess.run(a, capture_output=True, text=True, timeout=60)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


for f in ("state_wake.py", "queue_board_notify.py"):
    rc, out = sh("/usr/bin/python3", "-m", "py_compile", os.path.join(S, f))
    if rc != 0:
        fails.append(f"문법 {f}: {out[:200]}")

rc, out = sh("/usr/bin/python3", os.path.join(S, "state_wake.py"), "selftest")
if "VERDICT OK" not in out:
    fails.append(f"selftest 실패: {out[-200:]}")

for unit in ("state-wake.path", "state-wake.timer"):
    rc, en = sh("systemctl", "--user", "is-enabled", unit)
    rc2, ac = sh("systemctl", "--user", "is-active", unit)
    if en != "enabled" or ac != "active":
        fails.append(f"{unit} {en}/{ac}")

still = []
for t in TIMERS:
    rc, en = sh("systemctl", "--user", "is-enabled", t + ".timer")
    if en != "disabled":
        still.append(f"{t}={en}")
if still:
    fails.append("아직 켜진 타이머: " + ", ".join(still))

try:
    src = open(os.path.join(S, "queue_board_notify.py"), encoding="utf-8").read()
    if "_state_wake_emit(stage, tid, who)" not in src:
        fails.append("queue_board_notify 상태 훅 없음")
    if "_state_wake_emit_from_event" not in src:
        fails.append("queue_board_notify add 훅 없음")
except Exception as exc:
    fails.append(f"queue_board_notify 읽기 실패: {exc}")

if fails:
    print("FAIL")
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("VERDICT OK — state_wake 훅 가동, 주기 타이머 13개 정지, 안전망 state-wake.timer 활성")
sys.exit(0)
