#!/usr/bin/env python3
"""unit_registry.py — 유닛 등록부(4값 상태)와 '모름' 감시 (티켓 261213-1002, keyring_3)

왜: 예약 타이머가 87개인데 전체를 통제하는 곳이 없다. 실패 집계만으로는
'할 일이 없어 0건으로 끝난 정상'과 '외부 지연으로 실패한 일시 장애'와
'진짜 고장'이 구분되지 않는다.

상태 4값 (pickle_4 권고 반영):
  성공(ok)     마지막 실행이 exit 0
  일시(temp)   실패했지만 최근 창에서 성공 이력이 있고 실패가 연속 3회 미만
  실패(fail)   실패가 연속 3회 이상, 또는 한 번도 성공한 적 없음
  모름(unknown) 실행 기록 자체를 못 읽음(타이머만 있고 서비스 실행 이력 없음 등)
  '모름'이 뜨는 것 자체가 신호다.

쓰는 법:
  python3 unit_registry.py scan              # 등록부 갱신 + 요약 출력
  python3 unit_registry.py scan --json       # 기계용
  python3 unit_registry.py unknown           # 모름 목록만
  python3 unit_registry.py emit-tickets      # 2배 초과 유닛을 티켓 후보 파일로 (중복 억제)
"""
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone

STATE_DIR = os.path.expanduser("~/.hermes/state")
REG = os.path.join(STATE_DIR, "unit_registry.json")
ALERTS = os.path.join(STATE_DIR, "unit_registry_alerts.jsonl")
TICKET_DIR = os.path.join(STATE_DIR, "unit_registry_tickets")
LOG = os.path.expanduser("~/.hermes/logs/unit_registry.log")
CONSEC_FAIL = 3
STALE_FACTOR = 2.0


def sh(args, timeout=20):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return r.stdout
    except Exception:
        return ""


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n")
    except Exception:
        pass


def parse_usec(v):
    """systemd 는 마이크로초(us since epoch) 또는 타임스탬프 문자열을 준다."""
    v = (v or "").strip().lstrip("@")
    if not v or v in {"n/a", "0", "infinity"}:
        return None
    try:
        n = int(v)
    except ValueError:
        return None
    if n > 10**14:      # usec
        return n / 1e6
    if n > 10**11:      # msec
        return n / 1e3
    return float(n)


def show(unit, props):
    args = ["systemctl", "--user", "show", unit, "--timestamp=unix"]
    for p in props:
        args += ["-p", p]
    out = sh(args)
    d = {}
    for line in out.splitlines():
        if "=" in line:
            k, _, v = line.partition("=")
            d[k] = v
    return d


def period_seconds(timer_props):
    """기대 주기(초). OnUnitActiveSec/OnUnitInactiveSec 를 우선, 없으면 NextElapse 간격."""
    for key in ("OnUnitActiveSec", "OnUnitInactiveSec", "OnActiveSec", "OnBootSec"):
        v = timer_props.get(key, "")
        m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*(s|sec|min|m|h|hr|d)?", v)
        if m:
            n = float(m.group(1))
            unit = (m.group(2) or "s")
            mult = {"s": 1, "sec": 1, "m": 60, "min": 60, "h": 3600, "hr": 3600, "d": 86400}[unit]
            if n > 0:
                return n * mult
    cal = timer_props.get("OnCalendar", "")
    if cal:
        if "*:*:*" in cal or "minutely" in cal:
            return 60.0
        if "hourly" in cal or re.search(r"\*-\*-\*\s+\*:00", cal):
            return 3600.0
        if "daily" in cal or re.search(r"\*-\*-\*\s+\d", cal):
            return 86400.0
        if "weekly" in cal:
            return 604800.0
    return None


def read_fail_streak(unit):
    """최근 실행 결과를 저널에서 세어 연속 실패 횟수를 구한다."""
    out = sh(["journalctl", "--user", "-u", unit, "--since", "-6h", "--no-pager", "-o", "short-iso"], timeout=25)
    streak = 0
    for line in reversed(out.splitlines()):
        if "Failed with result" in line or "Main process exited, code=exited, status=" in line and "status=0" not in line:
            if "status=0" in line:
                break
            streak += 1
        elif "Deactivated successfully" in line or "Finished" in line:
            break
    return streak


def _allowlisted_inactive():
    """의도적으로 꺼 둔 유닛(소유권 등록부 ALLOWLIST_INACTIVE)은 '예약 누락'이 아니다."""
    try:
        import sys as _sys
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in _sys.path:
            _sys.path.insert(0, _d)
        from service_ownership_registry import ALLOWLIST_INACTIVE
        return set(ALLOWLIST_INACTIVE)
    except Exception:
        return set()


def _timer_disabled(timer_name):
    """타이머 유닛이 'disabled' 면 의도적으로 꺼 둔 것이다(고장이 아니다)."""
    if not timer_name:
        return False
    try:
        r = subprocess.run(["systemctl", "--user", "is-enabled", timer_name],
                           capture_output=True, text=True, timeout=10)
        return (r.stdout or "").strip() in ("disabled", "masked")
    except Exception:
        return False


def _journal_ok(unit, days=7):
    """systemd 타임스탬프가 비어 있어도(데몬 reload 뒤) 저널에 완료 기록이 있으면 실제로 돈 것이다."""
    try:
        r = subprocess.run(["journalctl", "--user", "-u", unit, "--since", f"-{days}d",
                            "--no-pager", "-o", "cat"],
                           capture_output=True, text=True, timeout=20)
        txt = r.stdout or ""
        return ("Finished " in txt) or ("Deactivated successfully" in txt)
    except Exception:
        return False


def _timer_pending(timer_name, hours=24):
    """방금 설치한 타이머는 첫 발화 전이다. '실행 기록 없음'은 고장이 아니라 대기다."""
    if not timer_name:
        return False
    try:
        p = os.path.expanduser(f"~/.config/systemd/user/{timer_name}")
        if os.path.exists(p):
            age_h = (time.time() - os.path.getmtime(p)) / 3600.0
            if age_h <= hours:
                return True
        r = subprocess.run(["systemctl", "--user", "show", timer_name, "-p", "LastTriggerUSec", "--no-pager"],
                           capture_output=True, text=True, timeout=10)
        return "LastTriggerUSec=" in (r.stdout or "") and "n/a" in (r.stdout or "")
    except Exception:
        return False


def unregistered():
    """타이머가 없는데 enabled 로 상시 돌거나, 타이머에 물리지 않은 서비스 = 검사가 잡아야 할 대상."""
    out = sh(["systemctl", "--user", "list-unit-files", "--type=service", "--state=enabled", "--no-pager", "--no-legend"], timeout=30)
    timers = sh(["systemctl", "--user", "list-timers", "--all", "--no-pager", "--output=json"], timeout=30)
    try:
        covered = {t.get("activates") for t in json.loads(timers or "[]")}
    except Exception:
        covered = set()
    rows = []
    for line in out.splitlines():
        name = line.split()[0] if line.strip() else ""
        if not name.endswith(".service"):
            continue
        if name in covered:
            continue
        sp = show(name, ["ActiveState", "Type", "SubState", "FragmentPath"])
        # 사용자 홈 유닛이 아니면(배포판 기본 유닛) 대상이 아니다
        fp = sp.get("FragmentPath", "")
        if fp and not fp.startswith(os.path.expanduser("~/.config/systemd/user/")):
            continue
        # 의도적으로 꺼 둔 유닛은 '예약 누락'이 아니다
        if name in _allowlisted_inactive():
            continue
        # oneshot 이 아닌데 타이머도 없는 enabled 서비스만 '미등록 예약'으로 본다
        if sp.get("Type") in ("oneshot", "") and sp.get("ActiveState") == "inactive":
            rows.append((name, "enabled·oneshot·타이머 없음 — 예약이 빠졌는지 확인 필요"))
    return rows


def collect():
    timers = json.loads(sh(["systemctl", "--user", "list-timers", "--all", "--no-pager", "--output=json"], timeout=30) or "[]")
    reg = {}
    if os.path.exists(REG):
        try:
            reg = json.load(open(REG, encoding="utf-8"))
        except Exception:
            reg = {}
    units = {}
    now = time.time()
    for t in timers:
        tname = t.get("unit", "")
        sname = t.get("activates", "")
        if not sname:
            continue
        tp = show(tname, ["OnCalendar", "OnUnitActiveSec", "OnUnitInactiveSec", "OnActiveSec", "OnBootSec"])
        period = period_seconds(tp)
        # 타이머 속성이 비어 있으면 실제 예약 간격(next-last)으로 대신한다
        if period is None:
            nxt, lst = t.get("next"), t.get("last")
            if nxt and lst and nxt > lst:
                gap = (nxt - lst) / 1e6
                if 10 <= gap <= 86400 * 8:
                    period = round(gap, 1)
        sp = show(sname, ["ActiveState", "Result", "ExecMainStatus", "ExecMainExitTimestamp",
                          "ExecMainStartTimestamp", "NRestarts", "Description"])
        last_ts = parse_usec(sp.get("ExecMainExitTimestamp", ""))
        last_start = parse_usec(sp.get("ExecMainStartTimestamp", ""))
        code = sp.get("ExecMainStatus", "")
        result = sp.get("Result", "")
        active = sp.get("ActiveState", "")

        if last_ts is None and last_start is None:
            if _timer_disabled(tname):
                status = "꺼둠"
                why = "타이머를 꺼 둠(disabled) — 실행 기록 없음"
            elif _journal_ok(sname):
                status = "성공"
                why = "저널에 완료 기록 있음(systemd 타임스탬프 비어 있음)"
                last_ts = now
            elif _timer_pending(tname):
                status = "대기"
                why = "새로 등록된 타이머 — 첫 실행 전"
            else:
                status = "모름"
                why = "실행 기록 없음(타이머만 등록)"
        elif code == "0" and result in ("success", ""):
            status = "성공"
            why = "마지막 실행 exit 0"
        else:
            streak = read_fail_streak(sname)
            if streak >= CONSEC_FAIL:
                status = "실패"
                why = f"연속 실패 {streak}회"
            else:
                status = "일시"
                why = f"실패 1회(연속 {streak}) — 외부 지연 등"

        prev = reg.get(sname, {})
        last_ok = prev.get("last_success")
        if status == "성공":
            last_ok = last_ts
        age = (now - last_ts) if last_ts else None
        stale = bool(period and last_ok and (now - last_ok) > period * STALE_FACTOR)
        if period and last_ok is None and age is not None and age > period * STALE_FACTOR:
            stale = True
        units[sname] = {
            "timer": tname,
            "owner": prev.get("owner", "미지정"),
            "purpose": prev.get("purpose") or sp.get("Description", "")[:120],
            "expected_period_s": period,
            "last_success": last_ok,
            "last_exit": last_ts,
            "last_status_code": code,
            "status": status,
            "why": why,
            "stale_2x": stale,
            "checked_at": now,
        }
    # 등록부에 있던 유닛이 타이머에서 사라지면 표시
    for sname, prev in reg.items():
        if sname not in units:
            prev = dict(prev)
            tname = prev.get("timer", "")
            if _timer_disabled(tname):
                prev["status"] = "꺼둠"
                prev["why"] = f"{tname} 를 꺼 둠(disabled) — 의도적 중지"
            else:
                prev["status"] = "모름"
                prev["why"] = "등록부엔 있으나 타이머 없음(제거·이름변경 의심)"
            units[sname] = prev
    return units


def save(units):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = REG + ".tmp"
    json.dump(units, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, REG)


def summarize(units):
    from collections import Counter
    c = Counter(u["status"] for u in units.values())
    stale = [k for k, u in units.items() if u.get("stale_2x")]
    return c, stale


def cmd_scan(as_json=False):
    units = collect()
    save(units)
    c, stale = summarize(units)
    if as_json:
        print(json.dumps({"counts": dict(c), "stale": stale, "unregistered": unregistered(),
                          "units": units}, ensure_ascii=False, indent=1))
        return 0
    print(f"유닛 등록부: {len(units)}개 · 성공 {c.get('성공',0)} · 일시 {c.get('일시',0)} · 실패 {c.get('실패',0)} · 모름 {c.get('모름',0)} · 꺼둠 {c.get('꺼둠',0)}")
    for st in ("실패", "모름", "일시"):
        rows = [(k, v) for k, v in sorted(units.items()) if v["status"] == st]
        if not rows:
            continue
        print(f"\n[{st}] {len(rows)}건")
        for k, v in rows[:25]:
            print(f"  - {k} · {v['why']} · 주기={v['expected_period_s']}s · {v.get('purpose','')[:40]}")
    if stale:
        print(f"\n[2배 초과] {len(stale)}건: " + ", ".join(sorted(stale)[:20]))
    unreg = unregistered()
    if unreg:
        print(f"\n[등록 안 된 예약] {len(unreg)}건")
        for n, why in unreg[:20]:
            print(f"  - {n} · {why}")
    log(f"scan units={len(units)} " + " ".join(f"{k}={v}" for k, v in c.items()))
    return 0


def cmd_unknown():
    units = collect()
    save(units)
    rows = sorted(k for k, v in units.items() if v["status"] == "모름")
    print(f"모름 유닛 {len(rows)}건")
    for k in rows:
        print("  -", k, "·", units[k]["why"])
    return 0


def cmd_emit_tickets():
    units = collect()
    save(units)
    os.makedirs(TICKET_DIR, exist_ok=True)
    made = []
    for name, u in sorted(units.items()):
        if not (u["status"] in ("실패", "모름") or u.get("stale_2x")):
            continue
        slug = re.sub(r"[^a-z0-9]+", "_", name.replace(".service", ""))[:60]
        path = os.path.join(TICKET_DIR, f"{slug}.md")
        if os.path.exists(path):
            continue          # 중복 억제: 같은 유닛은 한 번만
        body = (
            f"---\nid: \"unit-{slug}\"\nowner: \"keyring_3\"\nstatus: \"대기\"\n"
            f"title: \"유닛 {name} 상태 {u['status']}\"\nsource: \"unit_registry\"\n---\n\n"
            f"## 왜\n등록부 판정: {u['status']} — {u['why']}. 기대 주기 {u['expected_period_s']}초, "
            f"마지막 성공 {u['last_success']}, 2배 초과={u['stale_2x']}.\n\n"
            f"## 할 일\n1. 저널에서 마지막 실패 원인을 확인한다.\n2. 고칠 수 있으면 고치고, 아니면 사유를 적는다.\n"
        )
        open(path, "w", encoding="utf-8").write(body)
        made.append(path)
        with open(ALERTS, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.time(), "unit": name, "status": u["status"], "why": u["why"]}, ensure_ascii=False) + "\n")
    print(f"티켓 후보 {len(made)}건 생성 → {TICKET_DIR}")
    for p in made:
        print("  -", os.path.basename(p))
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "scan"
    if cmd == "scan":
        sys.exit(cmd_scan("--json" in sys.argv))
    if cmd == "unknown":
        sys.exit(cmd_unknown())
    if cmd == "emit-tickets":
        sys.exit(cmd_emit_tickets())
    print(__doc__)
