#!/usr/bin/env python3
"""빈손 회차 0토큰 게이트 — 일감이 있을 때만 keyring_2 를 깨운다.

매 15분 systemd 타이머로 돈다. 조건:
  ① 내가 잡고 있는 티켓이 있다(진행중/keyring_2/*.md)   → 깨움(이어서 하라고)
  ② self_take --dry-run 에 잡을 후보가 있다               → 깨움
아니면 조용히 끝(알림 0 → 토큰 0).
같은 상태로 60분 안에 두 번 깨우지 않는다(스팸 방지).
"""
import glob, json, os, re, subprocess, sys, time

H = os.path.expanduser("~/.hermes")
STATE = os.path.join(H, "state/kr2_gate_state.json")
NOTIFY = os.path.join(H, "scripts/notify_ev.py")
SELF_TAKE = os.path.join(H, "scripts/self_take.py")
MINE = os.path.join(H, "local_queue/백로그_큐/진행중/keyring_2")
COOLDOWN = 3600


def load():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def save(d):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(d, open(STATE, "w"))


def main():
    now = time.time()
    st = load()
    doing = sorted(glob.glob(os.path.join(MINE, "*.md")))
    reason = ""
    if doing:
        reason = "진행중 %d건: %s" % (len(doing), os.path.basename(doing[0])[:60])
    else:
        try:
            r = subprocess.run([sys.executable, SELF_TAKE, "--who", "keyring_2", "--dry-run"],
                               capture_output=True, text=True, timeout=60)
            out = (r.stdout or "") + (r.stderr or "")
        except Exception as e:
            out = ""
            print("self_take err", e)
        if "[빈 큐]" not in out and out.strip():
            first = [l for l in out.splitlines() if l.strip()][:2]
            reason = "후보 있음: " + " / ".join(l.strip()[:70] for l in first)
    if not reason:
        print("IDLE — 깨우지 않음")
        return 0
    if now - float(st.get("last_notify", 0)) < COOLDOWN and st.get("last_reason") == reason[:200]:
        print("SAME_STATE_COOLDOWN —", reason[:120])
        return 0
    r = subprocess.run([sys.executable, NOTIFY, "note", "keyring_2", "일감 있음 — " + reason[:400],
                        "--source", "gate_check"], capture_output=True, text=True)
    ok = (r.returncode == 0)
    print("WAKE", ok, reason[:200], (r.stdout or "")[-120:])
    if ok:
        save({"last_notify": now, "last_reason": reason[:200]})
    return 0


if __name__ == "__main__":
    sys.exit(main())
