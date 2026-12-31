#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cron_rc_wrap.py — 크론 공통 rc 래퍼 (0토큰 · 단어 검색 0 · 순수 rc 판정).

사용법: python3 cron_rc_wrap.py <job_name> -- <원래 명령...>

  · 원래 명령의 stdout/stderr/종료코드(rc)를 그대로 전달한다(stdio 상속, 가공 0).
  · rc == 0 : ~/.hermes/state/cron_rc_state.json 의 <job_name> 연속 실패 카운터를 0으로 리셋.
  · rc != 0 : 연속 실패 카운터 +1. 3연속 이상이고 오늘 아직 알림을 보내지 않았으면
              team_bus.py send '#총괄' "🚨 크론 3연속 실패: <job_name>(N연속 rc=R)" --from pickle --kind alert
              딱 1통만 보내고 오늘 날짜를 기록한다(하루 1통).
  · 롤백(1초): CRON_RC_WRAP_V1=0 → 기록·알림 0, 원래 명령만 그대로 통과.

  시험용 env(기본은 정본 경로): CRON_RC_STATE_PATH · CRON_RC_TEAM_BUS · CRON_RC_NOW(YYYY-MM-DD 고정)
"""
from __future__ import annotations

import datetime as dt
import fcntl
import json
import os
import pathlib
import subprocess
import sys

HOME = pathlib.Path.home()
STATE_PATH = pathlib.Path(os.environ.get("CRON_RC_STATE_PATH") or (HOME / ".hermes" / "state" / "cron_rc_state.json"))
TEAM_BUS = os.environ.get("CRON_RC_TEAM_BUS") or str(HOME / ".hermes" / "scripts" / "team_bus.py")
ALERT_THRESHOLD = 3
ENV_FLAG = "CRON_RC_WRAP_V1"


def _enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _today() -> str:
    fixed = os.environ.get("CRON_RC_NOW", "").strip()
    if fixed:
        return fixed
    return dt.datetime.now().astimezone().strftime("%Y-%m-%d")


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _load_state(path: pathlib.Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            if not isinstance(d.get("jobs"), dict):
                d["jobs"] = {}
            return d
    except Exception:
        pass
    return {"schema": "cron_rc_state_v1", "jobs": {}}


def _save_state(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _send_alert(job: str, consec: int, rc: int) -> bool:
    msg = "🚨 크론 3연속 실패: %s(%d연속 rc=%d)" % (job, consec, rc)
    try:
        r = subprocess.run(
            ["python3", TEAM_BUS, "send", "#총괄", msg, "--from", "pickle", "--kind", "alert"],
            capture_output=True, text=True, timeout=60,
        )
        return r.returncode == 0
    except Exception:
        return False


def _record(job: str, rc: int) -> None:
    lock_path = STATE_PATH.with_name(STATE_PATH.name + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, "w") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            st = _load_state(STATE_PATH)
            jobs = st["jobs"]
            j = jobs.get(job) if isinstance(jobs.get(job), dict) else {}
            now_iso = _now_iso()
            today = _today()
            if rc == 0:
                j["consecutive_fail"] = 0
                j["last_rc"] = 0
                j["last_run_at"] = now_iso
                j["last_success_at"] = now_iso
            else:
                consec = int(j.get("consecutive_fail") or 0) + 1
                j["consecutive_fail"] = consec
                j["last_rc"] = int(rc)
                j["last_run_at"] = now_iso
                j["last_fail_at"] = now_iso
                if consec >= ALERT_THRESHOLD and j.get("last_alert_date") != today:
                    if _send_alert(job, consec, int(rc)):
                        j["last_alert_date"] = today
                        j["last_alert_at"] = now_iso
                        j["last_alert_rc"] = int(rc)
                        j["last_alert_consecutive"] = consec
            jobs[job] = j
            st["schema"] = "cron_rc_state_v1"
            st["updated_at"] = now_iso
            _save_state(STATE_PATH, st)
        finally:
            try:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass



def _event_gate_record(job_name: str, payload: bytes) -> dict:
    try:
        if os.environ.get("EVENT_GATE_V1", "1") == "0":
            return {"enabled": False}
        import importlib.util
        gp = os.path.expanduser("~/.hermes/scripts/event_gate_hash.py")
        if not os.path.exists(gp):
            return {"enabled": False}
        spec = importlib.util.spec_from_file_location("event_gate_hash", gp)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.check_and_update(f"cron.{job_name}", payload)
    except Exception as _eg_err:
        return {"error": type(_eg_err).__name__}

def main(argv: list) -> int:
    if len(argv) < 4 or argv[2] != "--":
        sys.stderr.write("usage: cron_rc_wrap.py <job_name> -- <command...>\n")
        return 2
    job = argv[1].strip()
    cmd = argv[3:]
    if not job or not cmd:
        sys.stderr.write("usage: cron_rc_wrap.py <job_name> -- <command...>\n")
        return 2
    try:
        p = subprocess.run(cmd)
        rc = p.returncode
    except FileNotFoundError:
        sys.stderr.write("cron_rc_wrap: command not found: %s\n" % (cmd[0],))
        rc = 127
    except PermissionError:
        sys.stderr.write("cron_rc_wrap: permission denied: %s\n" % (cmd[0],))
        rc = 126
    if rc < 0:
        rc = 128 + (-rc)
    if _enabled():
        try:
            _record(job, rc)
        except Exception as e:  # 기록 실패가 원래 명령 rc를 바꾸지 않는다
            sys.stderr.write("cron_rc_wrap: state error: %s\n" % (e,))
    _event_gate_record(job, f'rc={rc}'.encode('utf-8'))
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
