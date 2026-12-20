#!/usr/bin/env python3
"""personal_security_watch_daily.py — 02:45 gitleaks 뒤에 개인 보안 위험 감시를 잇고,
결과가 지난번과 달라졌을 때만 소통방에 한 줄 알린다. (261217-OS06 · 제안 293 · pickle_2)

흐름
  1) secret_scan_daily.py 실행   — 매일 02:45 gitleaks 검사(기존 타이머의 본체)
  2) personal_security_watch.py --save 실행 — 기존 감시 판 한 장을 상태 파일로 남김
  3) 지난 서명(sig)과 비교 → 달라졌을 때만 /events 로 한 줄 알림

원칙
- 새 타이머를 만들지 않는다. secret-scan-daily.timer → 이 파일 → gitleaks → 감시 순서로만 잇는다.
- 비밀값은 읽지도 출력하지도 않는다. 알림에는 상태·개수·영역 이름만 쓴다(경로·비밀 이름도 쓰지 않는다).
- 같은 결과면 조용하다. 알림 발송에 실패하면 서명을 갱신하지 않아 다음 회차에 다시 알린다.
- 첫 회차(기준선 없음)는 알림 없이 기준선만 남긴다.

사용
  python3 personal_security_watch_daily.py                    # 실제(타이머가 부르는 길)
  python3 personal_security_watch_daily.py --dry-run          # 알림·서명 쓰지 않고 판정만
  python3 personal_security_watch_daily.py --skip-scan        # gitleaks 건너뛰고 감시만
  python3 personal_security_watch_daily.py --check-only --state F --sig F   # 상태 파일만 비교(모의 시험)
  python3 personal_security_watch_daily.py --check-only --state F --sig F --test-send  # 한 줄 알림 실제 발송 시험
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HERMES = Path("/home/fred9303/.hermes")
SCRIPTS = HERMES / "scripts"
SCAN_SCRIPT = SCRIPTS / "secret_scan_daily.py"
WATCH_SCRIPT = SCRIPTS / "personal_security_watch.py"
STATE_DEFAULT = HERMES / "state" / "personal_security_watch.json"
SIG_DEFAULT = HERMES / "state" / "personal_security_watch.sig.json"
LOG = HERMES / "logs" / "personal_security_watch_daily.log"
EVENTS = "http://127.0.0.1:8090/events"
COUNT_KEYS = ("secret_findings", "exposed_secrets", "stale_secrets",
              "backup_failed_tests", "failed_units")
COUNT_LABEL = {"secret_findings": "비밀발견", "exposed_secrets": "노출",
               "stale_secrets": "오래된비밀", "backup_failed_tests": "복원실패",
               "failed_units": "실패유닛"}
MAX_LINE = 400


def _now():
    return datetime.now(KST)


def log(msg: str) -> None:
    """사람이 읽는 한 줄 기록 — 표준출력(타이머 로그에 append)과 자체 로그 양쪽."""
    line = "[%s] %s" % (_now().isoformat(timespec="seconds"), msg)
    print(line, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def write_json(p, data) -> bool:
    try:
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        tmp = str(p) + ".tmp"
        Path(tmp).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, str(p))
        return True
    except OSError as exc:
        log("서명 저장 실패: %s" % exc)
        return False


def _norm_text(t) -> str:
    """숫자는 버린다 — '130일'→'131일'처럼 매일 흔들리는 숫자로 알림이 새지 않게."""
    s = re.sub(r"\d+", "#", str(t or ""))
    return re.sub(r"\s+", " ", s).strip()


def signature(state: dict) -> dict:
    """비교용 지문 — 상태·위험 개수·영역/문장(숫자 제거). 값·경로는 담지 않는다."""
    counts = state.get("counts") or {}
    risks = sorted(
        "%s|%s|%s" % (str(r.get("level")), str(r.get("area")), _norm_text(r.get("text")))
        for r in (state.get("risks") or []) if isinstance(r, dict)
    )
    return {
        "state": state.get("state"),
        "high": state.get("high"),
        "warn": state.get("warn"),
        "counts": {k: counts.get(k) for k in COUNT_KEYS},
        "risks": risks,
    }


def _areas(sig) -> set:
    out = set()
    for line in (sig or {}).get("risks") or []:
        parts = str(line).split("|", 2)
        if len(parts) >= 2:
            out.add("%s:%s" % (parts[0], parts[1]))
    return out


def build_line(old: dict, new: dict) -> str:
    """소통방에 보낼 한 줄. 상태·개수·영역 이름만 — 경로·비밀 이름·값은 넣지 않는다."""
    old = old or {}
    parts = ["[보안감시] %s→%s" % (old.get("state") or "-", new.get("state") or "-"),
             "위험 high %s·warn %s" % (new.get("high"), new.get("warn"))]
    oc, nc = old.get("counts") or {}, new.get("counts") or {}
    deltas = ["%s %s→%s" % (COUNT_LABEL.get(k, k), oc.get(k), nc.get(k))
              for k in COUNT_KEYS if oc.get(k) != nc.get(k)]
    if deltas:
        parts.append(", ".join(deltas))
    added, gone = _areas(new) - _areas(old), _areas(old) - _areas(new)
    if added:
        parts.append("새 위험: " + ", ".join(sorted(added)[:4]))
    if gone:
        parts.append("해소: " + ", ".join(sorted(gone)[:4]))
    if not deltas and not added and not gone:
        parts.append("위험 문장 바뀜")
    line = " · ".join(parts)
    return line[:MAX_LINE]


def notify(text: str, to: str = "pickle", status: str = "notice") -> bool:
    """소통방(/events) 한 줄. 토큰은 hermes_secrets 정본에서만 읽고 값은 남기지 않는다."""
    try:
        sys.path.insert(0, str(SCRIPTS))
        from hermes_secrets import bridge_token  # 비밀값 입구(한 곳)
        token = bridge_token()
    except Exception as exc:  # noqa: BLE001
        log("알림 토큰을 읽지 못했습니다: %s" % type(exc).__name__)
        return False
    if not token:
        log("알림 토큰이 비어 있습니다 — 보내지 않음")
        return False
    ev = {"source": "pickle_2", "agent": "pickle_2", "to": to, "status": status,
          "task": "개인 보안 위험 감시", "summary": text[:MAX_LINE]}
    req = urllib.request.Request(
        EVENTS, data=json.dumps(ev, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        method="POST")
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                r.read()
            return True
        except Exception as exc:  # noqa: BLE001
            log("알림 발송 실패(%d/2): %s %s" % (attempt, type(exc).__name__, str(exc)[:120]))
            if attempt == 1:
                time.sleep(3)
    return False


def run_script(path: Path, extra: list, timeout: int) -> int:
    """기존 스크립트를 그대로 부른다(내용은 손대지 않음). 마지막 출력 한 줄만 기록."""
    if not path.is_file():
        log("스크립트가 없습니다: %s" % path)
        return 127
    try:
        r = subprocess.run([sys.executable, str(path)] + extra, capture_output=True,
                           text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        log("%s 시간 초과(%d초)" % (path.name, timeout))
        return 124
    tail = ((r.stdout or "").strip().splitlines() or [""])[-1]
    log("%s 종료 rc=%s · %s" % (path.name, r.returncode, tail[:300]))
    if r.returncode != 0 and (r.stderr or "").strip():
        log("%s stderr: %s" % (path.name, (r.stderr or "").strip().splitlines()[-1][:300]))
    return r.returncode


def main() -> int:
    ap = argparse.ArgumentParser(description="02:45 gitleaks 뒤 개인 보안 위험 감시 연결")
    ap.add_argument("--skip-scan", action="store_true", help="gitleaks 검사는 건너뛰고 감시만")
    ap.add_argument("--check-only", action="store_true", help="감시를 새로 돌리지 않고 --state 파일만 비교")
    ap.add_argument("--state", default=str(STATE_DEFAULT), help="감시 상태 파일(기본: state/personal_security_watch.json)")
    ap.add_argument("--sig", default=str(SIG_DEFAULT), help="지난 서명 파일")
    ap.add_argument("--dry-run", action="store_true", help="알림·서명 저장 없이 판정만")
    ap.add_argument("--test-send", action="store_true", help="판정 결과를 '[시험]' 표시로 실제 발송(서명은 그대로)")
    ap.add_argument("--to", default="pickle", help="알림 받을 곳(기본 pickle)")
    a = ap.parse_args()

    state_p, sig_p = Path(a.state), Path(a.sig)
    log("=== 회차 시작 mode=%s" % ("check-only" if a.check_only else
                                 ("skip-scan" if a.skip_scan else "full")))

    scan_rc = None
    if not a.check_only and not a.skip_scan:
        scan_rc = run_script(SCAN_SCRIPT, [], timeout=1800)
    if not a.check_only:
        watch_rc = run_script(WATCH_SCRIPT, ["--save"], timeout=300)
        if watch_rc != 0:
            log("감시 스크립트가 rc=%s 로 끝났습니다 — 상태 파일을 그대로 판정에 씁니다" % watch_rc)

    state = read_json(state_p)
    prev_wrap = read_json(sig_p) or {}
    prev = prev_wrap.get("sig") if isinstance(prev_wrap.get("sig"), dict) else None

    if not isinstance(state, dict):
        line = "[보안감시] 감시 결과 파일을 읽지 못했습니다 — %s" % state_p.name
        log(line)
        failed_now = {"error": "state_missing"}
        if a.dry_run or a.test_send:
            print("[dry-run] " + line, flush=True)
        elif prev_wrap.get("sig", {}).get("error") != "state_missing":
            if notify(line, to=a.to, status="blocked"):
                write_json(sig_p, {"written_at": _now().isoformat(timespec="seconds"), "sig": failed_now})
        return 1

    sig_new = signature(state)
    log("지금 결과: state=%s high=%s warn=%s 위험=%d건"
        % (state.get("state"), state.get("high"), state.get("warn"), len(state.get("risks") or [])))

    if a.test_send:
        line = build_line(prev or {"state": "-"}, sig_new)
        line = "[시험] " + line
        log("시험 발송: " + line)
        print(("sent" if notify(line, to=a.to) else "FAILED"), flush=True)
        return 0

    if a.dry_run:
        if prev is None:
            print("[dry-run] 기준선 없음 → 첫 회차는 알림 없이 기준선만 저장합니다", flush=True)
        elif prev == sig_new:
            print("[dry-run] 지난 결과와 같음 → 알림 없음", flush=True)
        else:
            print("[dry-run] " + build_line(prev, sig_new), flush=True)
        return 0

    if prev is None:
        log("기준선이 없어 지금 결과를 기준선으로 저장합니다(알림 없음)")
        write_json(sig_p, {"written_at": _now().isoformat(timespec="seconds"), "sig": sig_new})
        return 0 if scan_rc in (0, None) else 1

    if prev == sig_new:
        log("지난 결과와 같음 → 알림 없음")
        return 0 if scan_rc in (0, None) else 1

    line = build_line(prev, sig_new)
    log("결과가 달라졌습니다 → " + line)
    if notify(line, to=a.to):
        write_json(sig_p, {"written_at": _now().isoformat(timespec="seconds"), "sig": sig_new})
        log("알림 발송 완료 · 서명 갱신")
    else:
        log("알림 발송 실패 — 서명을 그대로 두어 다음 회차에 다시 알립니다")
        return 1
    return 0 if scan_rc in (0, None) else 1


if __name__ == "__main__":
    raise SystemExit(main())
