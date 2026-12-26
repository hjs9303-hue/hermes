#!/usr/bin/env python3
"""timer_guard.py — 감시 타이머가 꺼져 있으면 즉시 알린다 (261214-39 사전 점검).

왜 만들었나
  2026-12-14 06:52:41 에 타이머 10개가 한꺼번에 Stopped 되고 worker-status-watcher 는
  06:56:03 에 꺼졌다. 그런데 그것을 알려 줄 장치가 없어서 아무도 몰랐다.
  감시자가 꺼지면 그 사실을 알려 줄 다른 감시자가 필요하다.

하는 일
  - 아래 CRITICAL 목록의 타이머가 ① 유닛 파일이 없거나 ② disabled/masked 이거나
    ③ active 가 아니면 '이상'으로 본다.
  - 이상이 있으면 상태가 바뀐 순간에만 한 번 알린다(같은 상태 반복 알림 없음).
  - 알림은 내부 팀 알림(/events)과 로그 두 곳. 외부(텔레그램)로는 보내지 않는다.

쓰는 법
  python3 timer_guard.py            # 검사 + 상태가 바뀌었으면 알림
  python3 timer_guard.py --dry-run  # 판정만, 알림 없음
  python3 timer_guard.py --json     # 기계용 출력
"""
import json
import os
import subprocess
import sys
import urllib.request

STATE = "/home/fred9303/.hermes/timer_guard.state.json"
LOG = "/home/fred9303/.hermes/timer_guard.log"
EVENTS = "http://127.0.0.1:8090/events"
TOKEN_FILE = "/home/fred9303/.hermes/registry/secrets/factory_supervisor.secret"
QUEUE_ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐"
QUEUE_BOARD = "/home/fred9303/.hermes/scripts/queue_board.py"

# 감시·자동복구 계열. 이게 꺼지면 고장을 아무도 못 본다.
CRITICAL = [
    "bridge-watchdog",
    "service_watchdog",
    "nas-mount-guard",
    "hermes-dashboard-web",
    # 261217-48: 주기 타이머 13개 → state_wake 훅 + 30분 안전망으로 전환.
    # 그래서 감시 대상은 '안전망 타이머'와 '이벤트 훅(path)'이다.
    "state-wake",
]
PATH_UNITS = ["state-wake.path", "ticket-wake.path"]  # 261217-48


def sh(*args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=15)
        return p.returncode, (p.stdout or "").strip()
    except Exception as e:  # noqa: BLE001
        return 99, "err:%s" % e

# 아카이브된 타이머: 되살아나면 자동으로 다시 잠근다 (지우님 2026-12-16 강제성 지시)
BANNED = [
    "hermes-daily-cleanup", "hermes-worker-2", "load-watch", "muse-autochain",
    "pg-dump-all", "hermes-book-library", "hermes-dashboard-snapshot",
    "hermes-gemini3-worker", "hermes-gemini4-worker", "hermes-gemini5-worker",
    "hermes-maintenance", "hermes-trash-cleanup", "hermes-weekly-bak-clean",
    "keyring5-worker",
]

def enforce_banned(dry=False):
    fixed = []
    for name in BANNED:
        target = name + ".timer"
        rc, enabled = sh("systemctl", "--user", "is-enabled", target)
        rc2, active = sh("systemctl", "--user", "is-active", target)
        # 261217-39: 유닛 파일을 실제로 지운 것(not-found)은 다시 mask 하지 않는다.
        # mask 는 /dev/null 심볼릭 링크를 새로 만들어 '정리한 유닛'을 되살리기 때문.
        if enabled == "not-found":
            continue
        if enabled != "masked" or active == "active":
            if not dry:
                sh("systemctl", "--user", "disable", "--now", target)
                sh("systemctl", "--user", "mask", target)
            fixed.append("%s=%s/%s" % (target, enabled, active))
    if fixed and not dry:
        sh("systemctl", "--user", "daemon-reload")
        log("BANNED 되살아남 자동 재잠금: " + ", ".join(fixed))
        notify("아카이브 타이머 되살아남을 자동 재잠금했어요: " + ", ".join(fixed))
    return fixed


def check_unit(name):
    """(ok, 상태문장) — 유닛 파일이 없으면 nofile."""
    has_timer = os.path.exists("/home/fred9303/.config/systemd/user/%s.timer" % name)
    has_service = os.path.exists("/home/fred9303/.config/systemd/user/%s.service" % name)
    if not has_timer and not has_service:
        return False, "nofile"
    target = "%s.timer" % name if has_timer else "%s.service" % name
    rc, enabled = sh("systemctl", "--user", "is-enabled", target)
    if enabled in ("disabled", "masked", "not-found", ""):
        return False, "%s=%s" % (target, enabled or "unknown")
    rc2, active = sh("systemctl", "--user", "is-active", target)
    if active != "active":
        # oneshot 서비스는 active 가 아니라서 타이머만 본다. 타이머가 있으면 타이머로 판정.
        if has_timer:
            return False, "%s=%s" % (target, active or "unknown")
        rc3, en = sh("systemctl", "--user", "is-enabled", target)
        if en not in ("enabled", "static", "enabled-runtime"):
            return False, "%s=%s" % (target, en or "unknown")
    return True, "%s=%s/%s" % (target, enabled, active)


def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def save_state(d):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def log(line):
    with open(LOG, "a") as f:
        f.write(line + "\n")


def notify(text):
    """내부 팀 알림. 실패해도 예외를 밖으로 던지지 않는다."""
    body = {"source": "timer_guard", "to": "지원팀", "status": "alert", "summary": text[:400]}
    data = json.dumps(body, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json"}
    try:
        with open(TOKEN_FILE) as f:
            tok = f.read().strip()
        if tok:
            headers["Authorization"] = "Bearer " + tok
    except Exception as _io_exc:  # noqa: BLE001
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        req = urllib.request.Request(EVENTS, data=data, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=8) as r:
            return r.status in (200, 201)
    except Exception as e:  # noqa: BLE001
        log("notify failed: %s" % e)
        return False


def now_str():
    return subprocess.run(["date", "+%F %T"], capture_output=True, text=True, timeout=60).stdout.strip()


def timer_schedule_info(unit):
    """Return (active_state, sub_state, next_rt, next_mono) for a .timer unit."""
    rc, out = sh(
        "systemctl", "--user", "show", unit,
        "-p", "ActiveState",
        "-p", "SubState",
        "-p", "NextElapseUSecRealtime",
        "-p", "NextElapseUSecMonotonic",
    )
    if rc != 0:
        return "unknown", "unknown", "", ""
    kv = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return (
        kv.get("ActiveState", "unknown"),
        kv.get("SubState", "unknown"),
        kv.get("NextElapseUSecRealtime", ""),
        kv.get("NextElapseUSecMonotonic", ""),
    )


def is_timer_stuck(active_state, sub_state, next_rt, next_mono):
    """enabled 타이머가 비활성이거나(inactive/failed), 실행 중(running)도 아닌데 NEXT가 비었으면 True."""
    if active_state != "active":
        return True
    if sub_state == "running":
        return False
    if not next_rt and not next_mono:
        return True
    return False



# 261217-142: 의도한 멈춤 존중 — 휴먼 상태(복귀 시각 전) 담당자의 타이머는 재활성화하지 않는다.
WORKER_TIMERS = {
    "gemini_auto": ["hermes-gemini-worker.timer"],
    "gemini_auto_2": ["hermes-gemini-worker-2.timer"],
}
INTENTIONAL_STOPS = "/home/fred9303/.hermes/intentional_stops.json"
WORKER_STATUS_DIR = "/home/fred9303/.hermes/worker_status"


def _until_future(raw):
    raw = (raw or "").strip()
    if not raw:
        return True  # 복귀 시각이 없으면 멈춤이 풀릴 때까지 존중
    try:
        import datetime as _dt
        dt = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_dt.timezone(_dt.timedelta(hours=9)))
        return dt > _dt.datetime.now(_dt.timezone.utc)
    except Exception:
        return True


def intentional_stop_timers():
    """지금 되살리면 안 되는 타이머 집합 {unit: 사유}."""
    out = {}
    try:
        for fn in os.listdir(WORKER_STATUS_DIR):
            if not fn.endswith(".json") or fn.startswith("_"):
                continue
            who = fn[:-5]
            if who not in WORKER_TIMERS:
                continue
            try:
                with open(os.path.join(WORKER_STATUS_DIR, fn), encoding="utf-8") as f:
                    st = json.load(f)
            except Exception:
                continue
            if str(st.get("status") or "").lower() in ("human", "resting", "quota") and _until_future(str(st.get("reset_at") or "")):
                for unit in WORKER_TIMERS[who]:
                    out[unit] = "%s %s reset=%s" % (who, st.get("status"), st.get("reset_at"))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        with open(INTENTIONAL_STOPS, encoding="utf-8") as f:
            stops = json.load(f)
        for unit, until in (stops.get("timers") or {}).items():
            if _until_future(str(until or "")):
                out[unit] = "intentional_stops until=%s" % until
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return out

def heal_bad_overrides(dry=False):
    """261220-1818: 값 없는 `OnCalendar=` 만 남은 override.conf 가 있으면
    daemon-reload 순간 systemd 가 그 타이머를 통째로 거부한다
    ("Timer unit lacks value setting. Refusing."). restart 로는 안 낫는다.
    reload 전에 override 를 고치고 reload 해서, 아래 재활성화가 실제로 살아나게 한다.
    """
    checker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "timer_override_check.py")
    if not os.path.exists(checker):
        return [], "no_checker"
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("timer_override_check", checker)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        bad, total = mod.scan(fix=not dry)
    except Exception as e:
        return [], "checker_error: %s" % e
    if not bad:
        return [], ""
    names = [os.path.basename(os.path.dirname(p)) for p, _ in bad]
    if dry:
        return names, "dry-run"
    sh("systemctl", "--user", "daemon-reload")
    return names, "fixed+reload"


def check_and_heal_enabled_timers(dry=False):
    """enabled 타이머 중 NEXT가 비었거나 inactive인 항목을 찾아 5분 주기 안에 자동 재활성화한다."""
    rc, out = sh("systemctl", "--user", "list-unit-files", "--type=timer", "--state=enabled", "--no-pager", "--no-legend")
    if rc != 0:
        return [], [], []
    banned_set = set(BANNED)
    intentional = intentional_stop_timers()  # 261217-142
    stuck, healed, failed = [], [], []
    for line in out.splitlines():
        parts = line.split()
        if not parts:
            continue
        unit = parts[0]
        if not unit.endswith(".timer"):
            continue
        base = unit[:-6]
        if base in banned_set:
            continue
        if unit in intentional:  # 261217-142: 의도한 멈춤은 되살리지 않는다
            if not dry:
                log("%s SKIP_INTENTIONAL_STOP %s (%s)" % (now_str(), unit, intentional[unit]))
            continue
        ac, sub, nrt, nmono = timer_schedule_info(unit)
        if not is_timer_stuck(ac, sub, nrt, nmono):
            continue
        stuck.append("%s(%s/%s)" % (unit, ac, sub))
        if dry:
            continue
        sh("systemctl", "--user", "restart", unit)
        ac2, sub2, nrt2, nmono2 = timer_schedule_info(unit)
        if not is_timer_stuck(ac2, sub2, nrt2, nmono2):
            healed.append(unit)
            log("%s HEALED %s (%s/%s -> %s/%s next=%s)" % (now_str(), unit, ac, sub, ac2, sub2, nrt2 or nmono2 or "running"))
        else:
            failed.append("%s(%s/%s)" % (unit, ac2, sub2))
            log("%s HEAL_FAIL %s (%s/%s -> %s/%s)" % (now_str(), unit, ac, sub, ac2, sub2))
    return stuck, healed, failed


def create_failure_ticket(failed_items):
    """자동 재활성화가 실패했을 때만 백로그 티켓을 생성한다."""
    if not failed_items or not os.path.exists(QUEUE_BOARD):
        return None
    title = "타이머 자동 재활성화 실패: %s" % (", ".join(failed_items[:3]))
    title = title[:80]
    body = (
        "enabled 타이머의 NEXT가 비어 자동 재활성화를 시도했지만 복구에 실패했습니다.\n\n"
        "- 실패 대상: %s\n"
        "- 감지 시각: %s\n"
        "- 확인 명령: `systemctl --user status %s`\n"
        "- 로그 위치: `/home/fred9303/.hermes/timer_guard.log`\n"
    ) % (", ".join(failed_items), now_str(), " ".join(x.split("(")[0] for x in failed_items))
    cmd = [
        sys.executable, QUEUE_BOARD, "--root", QUEUE_ROOT, "add",
        "--title", title,
        "--owner", "any",
        "--priority", "1",
        "--size", "작음",
        "--est", "30분",
        "--source", "timer_guard 자동(261214-39)",
        "--content", body,
    ]
    rc, out = sh(*cmd)
    if rc == 0:
        log("%s TICKET_CREATED %s" % (now_str(), out[:200]))
        return out[:200]
    log("%s TICKET_FAIL rc=%s %s" % (now_str(), rc, out[:200]))
    return None


def main():
    _args = sys.argv[1:]
    _usage = "사용법: timer_guard.py [--dry-run] [--json]  (무인자=검사·복구·알림)"
    if _args in (["-h"], ["--help"]):
        print(_usage); return 0
    if _args not in ([], ["--dry-run"], ["--json"], ["--dry-run", "--json"], ["--json", "--dry-run"]):
        print(_usage, file=sys.stderr); return 2
    dry = "--dry-run" in _args
    as_json = "--json" in _args

    enforce_banned(dry=dry)
    # 261220-1818: override 부터 고친다. 순서를 뒤집으면 거부된 타이머를 restart 만 반복한다.
    ov_fixed, ov_note = heal_bad_overrides(dry=dry)
    if ov_fixed:
        log("%s OVERRIDE_FIX %d개 (%s): %s" % (now_str(), len(ov_fixed), ov_note, ", ".join(ov_fixed)))
    stuck, healed, heal_failed = check_and_heal_enabled_timers(dry=dry)

    bad = []
    detail = {}
    for name in CRITICAL:
        ok, state = check_unit(name)
        detail[name] = state
        if not ok:
            bad.append("%s(%s)" % (name, state))
    for pu in PATH_UNITS:  # 261217-48 이벤트 훅
        rc, en = sh("systemctl", "--user", "is-enabled", pu)
        rc2, ac = sh("systemctl", "--user", "is-active", pu)
        detail[pu] = "%s/%s" % (en, ac)
        if en != "enabled" or ac != "active":
            bad.append("%s(%s/%s)" % (pu, en, ac))

    prev = load_state()
    prev_bad = set(prev.get("bad", []))
    prev_fail = set(prev.get("heal_failed", []))
    prev_healed = set(prev.get("healed", []))
    cur_bad = set(bad)
    cur_fail = set(heal_failed)
    cur_healed = set(healed)

    newly = sorted(cur_bad - prev_bad)
    newly_fail = sorted(cur_fail - prev_fail)
    newly_healed = sorted(cur_healed - prev_healed)

    if as_json:
        print(json.dumps({
            "bad": bad,
            "detail": detail,
            "newly": newly,
            "stuck": stuck,
            "healed": healed,
            "heal_failed": heal_failed,
            "override_fixed": ov_fixed,
        }, ensure_ascii=False))
        return 0

    if bad or heal_failed:
        print("이상: 감시 %d개(%s) · 재활성화 실패 %d개(%s)" % (
            len(bad), ", ".join(bad) or "없음",
            len(heal_failed), ", ".join(heal_failed) or "없음",
        ))
    elif healed:
        print("자동 복구 완료 — NEXT 빈 타이머 %d개 재활성화: %s" % (len(healed), ", ".join(healed)))
    else:
        print("정상 — 감시 타이머 %d개 살아 있음, enabled 타이머 NEXT 누락 0개" % len(CRITICAL))

    if newly and not dry:
        msg = "감시 타이머가 꺼졌습니다: " + ", ".join(newly) + " — timer_guard"
        ok = notify(msg)
        log("%s ALERT %s (events=%s)" % (now_str(), msg, ok))
        print("알림 보냄: %s" % msg)

    if newly_healed and not dry:
        msg = "NEXT 빈 enabled 타이머 자동 재활성화 완료: " + ", ".join(newly_healed) + " — timer_guard"
        ok = notify(msg)
        log("%s HEAL_NOTICE %s (events=%s)" % (now_str(), msg, ok))

    if newly_fail and not dry:
        msg = "enabled 타이머 자동 재활성화 실패(티켓 생성): " + ", ".join(newly_fail) + " — timer_guard"
        ok = notify(msg)
        create_failure_ticket(newly_fail)
        log("%s HEAL_FAIL_ALERT %s (events=%s)" % (now_str(), msg, ok))

    if not dry:
        save_state({
            "bad": bad,
            "detail": detail,
            "heal_failed": heal_failed,
            "healed": healed,
            "updated_at": now_str(),
        })
    return 1 if (bad or heal_failed) else 0


if __name__ == "__main__":
    sys.exit(main())
