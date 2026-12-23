#!/usr/bin/env python3
"""'다시' 한 마디로 직전 실패를 되살린다 (2026-12-15).

지우 님은 실패한 일을 "다시", "재기동" 한 마디로 되살리라고 400번 넘게 말했다.
그때마다 사람이 어느 서비스가 죽었는지, 어느 티켓이 보류인지 찾아야 했다.

이 도구가 하는 일
 1) 실패한 사용자 서비스(systemctl --user --failed)를 먼저 본다. 없으면
 2) 보류 폴더에서 가장 최근에 손댄 티켓을 본다.
 3) 원인 3줄(무엇이·왜·다음)을 보여 준다.
 4) --apply 를 붙였을 때만 되살린다.
    - 서비스: systemctl --user restart → 살아났는지 바로 확인
    - 티켓: 보류 → 대기로 돌리고 진행 기록에 한 줄 남긴다

쓰는 법
  python3 rerun_last_failed.py              # 미리보기(아무것도 바꾸지 않음)
  python3 rerun_last_failed.py --apply      # 실제로 되살린다
  python3 rerun_last_failed.py --list       # 후보 전체 보기
  python3 rerun_last_failed.py --service-only | --ticket-only

안전선
 - 기본은 미리보기다. --apply 없이는 아무것도 바뀌지 않는다.
 - pickle-bridge·factory_supervisor·queue_board·hq_check 계열은 재시작하지 않는다(보호 엔진).
   만나면 무엇이 죽었는지만 알리고 총괄팀 알림 대상으로 표시한다.
 - 지우님 결정을 기다리는 티켓(결정자: 지우님 / wait_human / 재개일이 미래)은
   대기로 되돌리지 않는다. 그건 사람이 풀 일이다.
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
SCRIPTS = Path("/home/fred9303/.hermes/scripts")
KST = timezone(timedelta(hours=9))
WHO = "pickle"

# 재시작 금지(보호 엔진). 만나면 알림 대상으로만 표시한다.
PROTECTED = ("pickle-bridge", "pickle_bridge", "factory_supervisor", "factory-supervisor",
             "queue_board", "hq_check", "supervisor")


def now_iso():
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def sh(cmd, timeout=25):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", "시간 초과(%ss): %s" % (timeout, cmd)
    except Exception as e:  # noqa: BLE001
        return 1, "", "%s: %s" % (type(e).__name__, e)


def is_protected(unit):
    u = (unit or "").lower()
    return any(p in u for p in PROTECTED)


# ---------- 1) 실패한 서비스 ----------
def failed_units():
    rc, out, _ = sh("systemctl --user --failed --no-legend --no-pager")
    units = []
    for line in out.splitlines():
        parts = line.split()
        if not parts:
            continue
        unit = parts[0].lstrip("●").strip()
        if unit.endswith(".service") or unit.endswith(".timer") or unit.endswith(".socket"):
            units.append(unit)
    return units


def unit_info(unit):
    info = {}
    rc, out, _ = sh(
        "systemctl --user show %s -p Description -p Result -p ExecMainStatus "
        "-p ActiveEnterTimestamp -p NRestarts" % unit
    )
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            info[k] = v
    _, log, _ = sh("journalctl --user -u %s -n 12 --no-pager -o cat" % unit)
    err = ""
    for line in reversed(log.splitlines()):
        low = line.lower()
        if any(w in low for w in ("error", "traceback", "fail", "exception", "denied", "critical", "fatal")):
            err = line.strip()[:200]
            break
    if not err and log:
        err = log.splitlines()[-1].strip()[:200]
    info["_last_error"] = err
    info["_journal_tail"] = log.splitlines()[-3:] if log else []
    return info


def service_report(unit, apply_it):
    info = unit_info(unit)
    protected = is_protected(unit)
    lines = []
    lines.append("무엇이: %s이(가) 실패 상태입니다. (%s)" % (unit, info.get("Description") or "설명 없음"))
    why = "결과=%s · 종료코드=%s · 재시작=%s회" % (
        info.get("Result") or "?", info.get("ExecMainStatus") or "?", info.get("NRestarts") or "0")
    if info.get("_last_error"):
        why += " · 마지막 줄: %s" % info["_last_error"]
    lines.append("왜: %s" % why)
    if protected:
        lines.append("다음: 보호 엔진이라 재시작하지 않습니다. 총괄팀에 알리고 사람이 판단해야 합니다.")
    elif apply_it:
        rc, out, err = sh("systemctl --user restart %s" % unit, timeout=40)
        rc2, state, _ = sh("systemctl --user is-active %s" % unit)
        ok = state.strip() == "active"
        lines.append(
            "다음: 재시작 %s (지금 상태 %s)%s"
            % ("명령 성공" if rc == 0 else "실패 rc=%s" % rc, state.strip() or "?", "" if ok else " — 다시 확인 필요")
        )
        if err:
            print("[재시작 오류] %s" % err[:200])
    else:
        lines.append("다음: --apply 로 붙이면 재시작하고 살아났는지 바로 확인합니다.")
    return {
        "종류": "서비스",
        "대상": unit,
        "보호": protected,
        "원인3줄": lines,
    }


# ---------- 2) 보류 티켓 ----------
def parse_ticket(path):
    text = path.read_text(encoding="utf-8", errors="ignore")
    meta, body = {}, text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                if ":" in line and not line.strip().startswith("#"):
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")
            body = parts[2]
    return meta, body


def hold_tickets():
    d = QUEUE / "보류"
    if not d.exists():
        return []
    files = [p for p in d.rglob("*.md") if ".bak" not in p.name]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return files


def body_field(body, name):
    m = re.search(r"^[\s\-*]*%s\s*[:：]\s*(.+)$" % re.escape(name), body, re.M)
    return m.group(1).strip() if m else ""


def ticket_cause(path):
    meta, body = parse_ticket(path)
    reason = body_field(body, "보류 사유") or meta.get("blocked_reason") or meta.get("hold_reason") or ""
    decider = body_field(body, "결정자") or meta.get("decision_owner") or ""
    resume = body_field(body, "재개일") or meta.get("resume_after") or ""
    last = ""
    for line in reversed(body.splitlines()):
        if re.match(r"^\s*[-*]\s*\d{4}-\d{2}-\d{2}T", line):
            last = line.strip()[:220]
            break
    human = bool(meta.get("wait_human")) or ("지우" in decider) or bool(re.search(r"사람", decider))
    if not human and resume:
        try:
            day = datetime.fromisoformat(resume[:10]).replace(tzinfo=KST)
            human = day > datetime.now(KST) + timedelta(hours=1)
        except Exception:
            pass
    return meta, reason, decider, resume, last, human


def ticket_report(path, apply_it, who=WHO):
    meta, reason, decider, resume, last, human = ticket_cause(path)
    tid = meta.get("id", path.stem[:14])
    lines = []
    lines.append("무엇이: [%s] %s — %s에 있음 (규모 %s, 담당 %s)"
                 % (tid, meta.get("title", path.stem)[:70], "보류",
                    meta.get("size", "?"), meta.get("owner", "?")))
    why = reason or "보류 사유가 적혀 있지 않음"
    if last:
        why += " · 마지막 기록: %s" % last
    lines.append("왜: %s" % why)
    if human:
        lines.append("다음: 사람 결정 대기입니다(결정자 %s%s). 대기로 되돌리지 않습니다 — 총괄팀·지우님이 풀어야 합니다."
                     % (decider or "지우님", (", 재개일 %s" % resume) if resume else ""))
    elif apply_it:
        dest = QUEUE / "대기" / path.name
        body2 = path.read_text(encoding="utf-8", errors="ignore").rstrip() + (
            "\n- %s %s: 다시 — 보류에서 대기로 되돌림 (rerun_last_failed.py, 실패 원인 확인 뒤)\n" % (now_iso(), who)
        )
        body2 = re.sub(r'(?m)^status:\s*.*$', 'status: "대기"', body2, count=1)
        body2 = re.sub(r'(?m)^hold_reason:.*$\n?', "", body2)
        tmp = path.with_suffix(".md.rerun_tmp")
        tmp.write_text(body2, encoding="utf-8")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(dest)
        path.unlink(missing_ok=True)
        rc, out, err = sh("python3 %s/queue_db.py check --apply" % SCRIPTS, timeout=60)  # 2026-12-22 queue_state.json 은퇴
        lines.append("다음: 대기로 되돌렸습니다(%s). 큐 동기화 %s." % (dest.name, "완료" if rc == 0 else "실패 rc=%s" % rc))
    else:
        lines.append("다음: --apply 로 붙이면 대기로 되돌리고 큐를 다시 맞춥니다.")
    return {"종류": "티켓", "대상": tid, "보호": False, "원인3줄": lines}


def main():
    # 보호 대상 유닛 리스트
    protected = {"auth", "recent_alarm"}
    return unit in protected
    import subprocess, shlex, time
    process = subprocess.Popen(shlex.split(cmd), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        out, err = process.communicate(timeout=timeout)
        return out.decode(), err.decode()
    except subprocess.TimeoutExpired:
        process.kill()
        return None, "Timeout"
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
    ap = argparse.ArgumentParser(description="직전 실패를 찾아 되살린다('다시' 한 마디용)")
    ap.add_argument("--apply", action="store_true", help="실제로 되살린다(없으면 미리보기)")
    ap.add_argument("--list", action="store_true", help="후보를 모두 보여 준다")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--service-only", action="store_true")
    g.add_argument("--ticket-only", action="store_true")
    ap.add_argument("--who", default=WHO)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    reports = []
    units = [] if a.ticket_only else failed_units()
    holds = [] if a.service_only else hold_tickets()

    if a.list:
        print("실패한 서비스: %d개" % len(units))
        for u in units:
            print(" - %s%s" % (u, " (보호 엔진)" if is_protected(u) else ""))
        print("보류 티켓: %d개" % len(holds))
        for p in holds[:10]:
            m, _ = parse_ticket(p)
            print(" - [%s] %s (수정 %s)" % (m.get("id", "?"), m.get("title", p.stem)[:60],
                                          datetime.fromtimestamp(p.stat().st_mtime, KST).strftime("%m-%d %H:%M")))
        return 0

    if units:
        for u in units:
            reports.append(service_report(u, a.apply))
    elif holds:
        reports.append(ticket_report(holds[0], a.apply, a.who))
    else:
        print("다시 할 것이 없습니다: 실패한 서비스도, 보류 티켓도 없습니다.")
        return 0

    if a.json:
        print(json.dumps({"시각": now_iso(), "적용": a.apply, "결과": reports}, ensure_ascii=False, indent=1))
    else:
        print("다시 — %s 기준 (%s)" % ("지금 바로 되살림" if a.apply else "미리보기, 아무것도 바꾸지 않음",
                                      now_iso()))
        for r in reports:
            print("")
            print("[%s] %s" % (r["종류"], r["대상"]))
            for i, line in enumerate(r["원인3줄"], 1):
                print(" %d) %s" % (i, line))
        if not a.apply:
            print("\n실제로 하려면 --apply 를 붙이세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())