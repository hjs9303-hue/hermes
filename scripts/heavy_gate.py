#!/usr/bin/env python3
"""heavy_gate.py — 무거운/가벼운 작업 동시성 문지기 + 정기 작업 지터 오프셋 (261229-275).

무엇을 하나
  1) 무거운 작업(백업·스냅샷·복원시험·OCR·Playwright 등)의 동시 실행 상한을 센다.
     - 야간(00:00~07:00) 최대 1개, 주간 최대 2개 (기본값)
     - 백업(systemd --user 유닛)이 돌고 있으면 무거운 작업은 대기(회피)
     - load_gate 밴드가 SURGE/NIGHT_IO(blocked)면 거부
  2) 정각(:00)에 몰리는 정기 작업은 이름 해시 기반 고정 지터 오프셋(0~45초)만큼
     늦춰 깨운다(thundering herd 완화).

롤백(1초): HEAVY_GATE_JITTER_V1=0 → 전부 허용·지터 0 (예전 동작 그대로).

CLI
  heavy_gate.py status
  heavy_gate.py decide <name> [--now HH:MM]
  heavy_gate.py acquire <name> ; heavy_gate.py release <name>
  heavy_gate.py jitter <name> [--max 45] [--sleep]
  heavy_gate.py is_heavy <name>
"""
import hashlib
import json
import os
import subprocess
import sys
import time

STATE_DIR = os.path.expanduser("~/.hermes/state/heavy_gate")
LOAD_STATE = os.path.expanduser("~/.hermes/state/load_state.json")

# 야간 창: 이 시간대에는 무거운 작업 동시 1개만
NIGHT_START_H = int(os.environ.get("HEAVY_GATE_NIGHT_START", "0"))
NIGHT_END_H = int(os.environ.get("HEAVY_GATE_NIGHT_END", "7"))
NIGHT_CAP = int(os.environ.get("HEAVY_GATE_NIGHT_CAP", "1"))
DAY_CAP = int(os.environ.get("HEAVY_GATE_DAY_CAP", "2"))
LEASE_MAX_AGE_S = float(os.environ.get("HEAVY_GATE_LEASE_AGE_S", "7200"))
JITTER_MAX_S = float(os.environ.get("HEAVY_GATE_JITTER_MAX_S", "45"))

# 백업이 돌고 있으면 무거운 작업은 비켜 간다(유닛 이름, systemd --user)
BACKUP_UNITS = (
    "restic-backup-share.service",
    "hermes-4tb-backup.service",
    "hermes-dr-backup.service",
    "hermes-weekly-backup.service",
    "important-data-backup.service",
    "invest-nas-backup.service",
    "nvme-nas-backup.service",
    "study-nas-backup.service",
    "auth-backup-encrypted.service",
)

# 무거운 작업 판정: 이름에 이 말이 들어가면 무거운 작업으로 본다
HEAVY_KEYWORDS = (
    "backup", "snapshot", "restore", "restic", "offsite", "rsync", "mirror",
    "playwright", "ocr", "attendance", "drill", "pg-dump",
)


def gate_on():
    """롤백 스위치: HEAVY_GATE_JITTER_V1=0 이면 문지기·지터 모두 끔."""
    return os.environ.get("HEAVY_GATE_JITTER_V1", "1").strip() != "0"


def is_heavy(name):
    n = str(name or "").lower()
    return any(k in n for k in HEAVY_KEYWORDS)


def _hour_of(now=None):
    if now is None:
        return time.localtime().tm_hour
    s = str(now)
    try:
        return int(s.split(":")[0])
    except Exception:
        return time.localtime().tm_hour


def night_window(now=None):
    h = _hour_of(now)
    if NIGHT_START_H <= NIGHT_END_H:
        return NIGHT_START_H <= h < NIGHT_END_H
    return h >= NIGHT_START_H or h < NIGHT_END_H


def cap_for(now=None):
    return NIGHT_CAP if night_window(now) else DAY_CAP


def backup_active():
    """지금 백업 유닛이 돌고 있나. 테스트 훅: HEAVY_GATE_TEST_BACKUP=1."""
    if os.environ.get("HEAVY_GATE_TEST_BACKUP", "").strip() in ("1", "true", "yes"):
        return "test_hook"
    for u in BACKUP_UNITS:
        try:
            r = subprocess.run(["systemctl", "--user", "is-active", "--quiet", u],
                               timeout=3, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if r.returncode == 0:
                return u
        except Exception:
            continue
    return ""


def load_band():
    try:
        with open(LOAD_STATE, encoding="utf-8") as f:
            d = json.load(f)
        return str(d.get("band") or ""), bool(d.get("blocked"))
    except Exception:
        return "", False


def _pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def _lease_path(name):
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in str(name))
    return os.path.join(STATE_DIR, safe + ".json")


def active_leases(now_ts=None):
    """살아있는 무거운 작업 임대 목록(죽은 pid·오래된 파일은 치운다).

    pid=0 인 임대는 CLI 처럼 짧게 사는 프로세스가 남긴 시간제 임대(ttl 초).
    """
    now = time.time() if now_ts is None else float(now_ts)
    out = []
    try:
        names = os.listdir(STATE_DIR)
    except Exception:
        return out
    for fn in names:
        if not fn.endswith(".json"):
            continue
        p = os.path.join(STATE_DIR, fn)
        try:
            with open(p, encoding="utf-8") as f:
                rec = json.load(f)
            ts = float(rec.get("ts") or 0)
            pid = int(rec.get("pid") or 0)
            ttl = float(rec.get("ttl") or LEASE_MAX_AGE_S)
            dead_pid = (pid > 0 and not _pid_alive(pid))
            _max_age = ttl if pid == 0 else max(ttl, 21600.0)
            if dead_pid or now - ts > _max_age:
                try:
                    os.remove(p)
                except Exception:
                    pass
                continue
            out.append(rec)
        except Exception:
            continue
    return out


def decide(name=None, now=None, band=None, blocked=None, backup=None):
    """허용 여부 판정. 반환: {allow, reason, cap, active, night, backup}."""
    if not gate_on():
        return {"allow": True, "reason": "gate_off", "cap": 0, "active": 0,
                "night": False, "backup": "", "name": name}
    if band is None or blocked is None:
        band, blocked = load_band()
    if backup is None:
        backup = backup_active()
    night = night_window(now)
    cap = NIGHT_CAP if night else DAY_CAP
    leases = [r for r in active_leases() if r.get("name") != name]
    active = len(leases)
    base = {"cap": cap, "active": active, "night": night, "backup": backup, "name": name,
            "band": band, "blocked": bool(blocked)}
    if blocked or band in ("SURGE", "NIGHT_IO"):
        return dict(base, allow=False, reason="load_blocked:" + (band or "blocked"))
    if backup:
        return dict(base, allow=False, reason="backup_active:" + str(backup))
    if active >= cap:
        return dict(base, allow=False, reason="cap_full:%d/%d" % (active, cap))
    return dict(base, allow=True, reason="ok")


def acquire(name, now=None, pid=None, ttl=None):
    """무거운 작업 임대 1개 점유. (ok, reason) 반환.

    pid=None 이면 지금 프로세스 pid 로 산다(허브처럼 오래 사는 실행자용).
    CLI 는 pid=0·ttl(기본 300초) 시간제 임대로 점유한다.
    """
    if not gate_on():
        return True, "gate_off"
    d = decide(name, now=now)
    if not d["allow"]:
        return False, d["reason"]
    _pid = os.getpid() if pid is None else int(pid)
    _ttl = LEASE_MAX_AGE_S if ttl is None else float(ttl)
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        p = _lease_path(name)
        tmp = p + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"name": name, "pid": _pid, "ttl": _ttl, "ts": time.time(),
                       "night": d["night"], "cap": d["cap"]}, f)
        os.replace(tmp, p)
        return True, "ok:active=%d/%d" % (d["active"] + 1, d["cap"])
    except Exception as e:
        return False, "lease_err:" + type(e).__name__


def release(name):
    try:
        os.remove(_lease_path(name))
        return True
    except Exception:
        return False


def jitter_seconds(name, max_s=None):
    """이름 해시 기반 고정 지터 오프셋(초). 같은 이름·같은 시간대면 같은 값."""
    if not gate_on():
        return 0.0
    mx = JITTER_MAX_S if max_s is None else float(max_s)
    if mx <= 0:
        return 0.0
    h = hashlib.sha1(str(name).encode("utf-8")).digest()
    return round((int.from_bytes(h[:4], "big") % int(mx * 10)) / 10.0, 1)


def status():
    band, blocked = load_band()
    leases = active_leases()
    return {
        "gate_on": gate_on(),
        "night": night_window(),
        "cap": cap_for(),
        "active": len(leases),
        "leases": [{"name": r.get("name"), "pid": r.get("pid")} for r in leases],
        "backup_active": backup_active(),
        "band": band,
        "blocked": blocked,
        "jitter_max_s": JITTER_MAX_S,
    }


def _main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "status":
        print(json.dumps(status(), ensure_ascii=False))
        return 0
    if cmd == "is_heavy":
        print(json.dumps({"name": argv[1] if len(argv) > 1 else "", "heavy": is_heavy(argv[1] if len(argv) > 1 else "")}))
        return 0
    if cmd == "decide":
        now = None
        if "--now" in argv:
            now = argv[argv.index("--now") + 1]
        print(json.dumps(decide(argv[1] if len(argv) > 1 else None, now=now), ensure_ascii=False))
        return 0
    if cmd == "acquire":
        _ttl = 300.0
        if "--ttl" in argv:
            _ttl = float(argv[argv.index("--ttl") + 1])
        ok, why = acquire(argv[1] if len(argv) > 1 else "job", pid=0, ttl=_ttl)
        print(json.dumps({"ok": ok, "reason": why}, ensure_ascii=False))
        return 0 if ok else 1
    if cmd == "release":
        print(json.dumps({"released": release(argv[1] if len(argv) > 1 else "job")}))
        return 0
    if cmd == "jitter":
        name = argv[1] if len(argv) > 1 else ""
        mx = None
        if "--max" in argv:
            mx = float(argv[argv.index("--max") + 1])
        off = jitter_seconds(name, max_s=mx)
        print("%.1f" % off)
        if "--sleep" in argv and off > 0:
            time.sleep(off)
        return 0
    print("unknown command: %s" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
