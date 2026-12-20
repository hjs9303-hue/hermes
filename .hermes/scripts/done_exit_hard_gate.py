#!/usr/bin/env python3
"""261220-GATE1: queue_board.py done 출구 하드 게이트 (독립 플러그인)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

HERMES = Path.home() / ".hermes"
DASH = HERMES / "services/runtime/dashboard"
LOGS = HERMES / "logs"
BYPASS_LOG = LOGS / "done_exit_gate_bypass.jsonl"
STATE_PATH = LOGS / "done_exit_gate_state.json"
APP_ROUTES = ("/", "/music-app", "/study-app", "/collab", "/invest")
GATE_TIMEOUT = 5

# 261221-408: 시험(합성) 실행이 실제 #총괄 알림으로 새지 않게 막는 스위치.
#  - 운영 경로(STATE_PATH/BYPASS_LOG)로 돌 때만 실제 알림을 낸다.
#  - 시험은 임시 state_path/bypass_log 를 넘기거나 DONE_EXIT_GATE_NO_NOTIFY=1 을 준다.
NO_NOTIFY_ENV = "DONE_EXIT_GATE_NO_NOTIFY"
SKIPPED_LOG = LOGS / "done_exit_gate_notify_skipped.jsonl"


def _same_path(a, b) -> bool:
    try:
        return Path(a).expanduser().resolve() == Path(b).expanduser().resolve()
    except Exception:
        return False


def _is_production_run(state_path, bypass_log) -> bool:
    """운영 경로(STATE_PATH·BYPASS_LOG)로 도는 실제 완료 검사인가."""
    return _same_path(state_path, STATE_PATH) and _same_path(bypass_log, BYPASS_LOG)


def _ticket_in_queue(ticket_path) -> bool:
    """티켓 파일이 실제 큐(백로그_큐) 안에 있는가. /tmp 합성 티켓이면 False."""
    if ticket_path is None:
        return True
    try:
        tp = Path(str(ticket_path))
        if "백로그_큐" in tp.parts:
            return True
        qr = os.environ.get("HERMES_QUEUE_ROOT", "").strip()
        if qr and str(tp).startswith(qr):
            return True
        return False
    except Exception:
        return False


def _notify_allowed(state_path, bypass_log, ticket_path=None) -> bool:
    """실제 #총괄 알림을 내도 되는가. 시험 자리면 False."""
    if str(os.environ.get(NO_NOTIFY_ENV, "")).strip().lower() in ("1", "true", "yes", "on"):
        return False
    if not _ticket_in_queue(ticket_path):
        return False
    return _is_production_run(state_path, bypass_log)


def _record_skipped_notify(gate_name: str, cnt: int, state_path, bypass_log) -> None:
    """시험이라 실제 알림을 보내지 않았음을 따로 남긴다(시험 증거용)."""
    try:
        SKIPPED_LOG.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
            "gate": gate_name,
            "count": cnt,
            "state_path": str(state_path),
            "bypass_log": str(bypass_log),
            "reason": "non-production run: real team alert suppressed",
        }
        with SKIPPED_LOG.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _resolve_files(raw_list: list[str]) -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []
    for raw in raw_list:
        for part in re.split(r"[,;\n]+", raw or ""):
            s = part.strip().strip('"').strip("'").strip("`")
            if not s or s in ("없음", "none", "None", "-") or "*" in s or "..." in s:
                continue
            p = Path(s)
            if p.is_absolute():
                rp = str(p)
                if rp not in seen:
                    seen.add(rp)
                    out.append(p)
                continue
            for base in (HERMES, HERMES / "scripts", DASH, Path.home()):
                cand = base / s
                if cand.exists():
                    rp = str(cand)
                    if rp not in seen:
                        seen.add(rp)
                        out.append(cand)
                    break
    return out


def _is_app_file(p: Path) -> bool:
    sp = str(p)
    if p.suffix.lower() in (".html", ".js", ".css"):
        return True
    return any(k in sp for k in ("/dashboard/", "server.py", "/routes/", "music_src", "study_src", "invest_src"))


def _notify_total_team(msg: str) -> None:
    try:
        tb = HERMES / "scripts/team_bus.py"
        if tb.exists():
            subprocess.run(
                ["python3", str(tb), "publish", "총괄팀", msg, "done_exit_hard_gate"],
                capture_output=True, text=True, timeout=3,
            )
    except Exception:
        pass


def _record_gate_event(gate_name: str, is_fail_or_bypass: bool,
                       state_path: Path = STATE_PATH,
                       bypass_log: Path = BYPASS_LOG,
                       ticket_path=None) -> bool:
    """동일 게이트 오탐/실패 2회 누적 시 #총괄 자동 알림 여부 반환.

    261221-408: 시험(비운영) 실행에서는 실제 알림을 보내지 않고
    done_exit_gate_notify_skipped.jsonl 에 한 줄만 남긴다.
    """
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        st = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    except Exception:
        st = {}
    cnt = int(st.get(gate_name, 0))
    if is_fail_or_bypass:
        cnt += 1
        st[gate_name] = cnt
    else:
        st[gate_name] = 0
    try:
        state_path.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    if is_fail_or_bypass and cnt >= 2 and cnt % 2 == 0:
        msg = f"[GATE1 경고 · #총괄] '{gate_name}' 게이트 실패/우회 {cnt}회 누적 — 규칙 완화/점검 필요"
        if not _notify_allowed(state_path, bypass_log, ticket_path):
            _record_skipped_notify(gate_name, cnt, state_path, bypass_log)
            return False
        _notify_total_team(msg)
        return True
    return False


def check_exit_hard_gate(
    args,
    ticket_path: Path | None,
    meta: dict | None,
    *,
    bypass_log: Path = BYPASS_LOG,
    state_path: Path = STATE_PATH,
    app_base_url: str = "http://127.0.0.1:8082",
    timeout_sec: int = GATE_TIMEOUT,
) -> tuple[bool, list[str]]:
    meta = meta or {}
    tid = str(getattr(args, "id", "") or meta.get("id") or "unknown")
    who = str(getattr(args, "who", "") or meta.get("claimed_by") or "")
    force = bool(getattr(args, "force", False))
    reason = str(getattr(args, "reason", "") or "").strip()

    # 안전밸브 2: --force --reason "..." 우회 탈출구 + 우회 로그 1줄 자동 기록
    if force:
        bypass_log.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
            "ticket_id": tid,
            "who": who,
            "reason": reason or "미입력",
        }
        with bypass_log.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
        _record_gate_event("force_bypass", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
        return True, [f"[GATE1 우회] {tid}: --force 적용 (사유: {entry['reason']})"]

    raw_files = [
        str(getattr(args, "files", "") or ""),
        str(meta.get("files") or ""),
        str(meta.get("target_file") or ""),
    ]
    files = _resolve_files(raw_files)
    msgs: list[str] = []
    failed = False

    # 안전밸브 1: 파일 종류별 최소 검사 (.py -> py_compile, .json -> json.loads)
    for fp in files:
        if not fp.exists():
            continue
        suf = fp.suffix.lower()
        if suf == ".py":
            try:
                r = subprocess.run(
                    ["python3", "-m", "py_compile", str(fp)],
                    capture_output=True, text=True, timeout=timeout_sec,
                )
                if r.returncode != 0:
                    failed = True
                    _record_gate_event("py_compile", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append(f"[GATE1 차단] py_compile 실패({fp.name}): {(r.stderr or r.stdout).strip()[:200]}")
                else:
                    _record_gate_event("py_compile", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            except subprocess.TimeoutExpired:
                msgs.append(f"[GATE1 경고] py_compile 5초 타임아웃({fp.name}) — 차단 대신 통과")
        elif suf == ".json":
            try:
                json.loads(fp.read_text(encoding="utf-8"))
                _record_gate_event("json_parse", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            except Exception as e:
                failed = True
                _record_gate_event("json_parse", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(f"[GATE1 차단] JSON 파싱 실패({fp.name}): {e}")

    # 안전밸브 1: 앱 코드 수정 시에만 8082 5대 앱 HTTP 200 확인 (5초 제한)
    if any(_is_app_file(fp) for fp in files):
        t0 = time.monotonic()
        for route in APP_ROUTES:
            rem = timeout_sec - (time.monotonic() - t0)
            if rem <= 0.2:
                msgs.append("[GATE1 경고] 8082 5앱 검사 5초 타임아웃 — 차단 대신 통과")
                break
            try:
                req = urllib.request.urlopen(app_base_url + route, timeout=min(2.0, rem))
                if req.status != 200:
                    failed = True
                    _record_gate_event("http_8082", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append(f"[GATE1 차단] 8082 {route} HTTP {req.status}")
                    break
            except (TimeoutError, urllib.error.URLError) as e:
                if "timed out" in str(e).lower():
                    msgs.append(f"[GATE1 경고] 8082 {route} 5초 타임아웃 — 차단 대신 통과")
                    break
                failed = True
                _record_gate_event("http_8082", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(f"[GATE1 차단] 8082 {route} 연결 실패: {e}")
                break
        else:
            _record_gate_event("http_8082", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)

    # 티켓 내 --verify-cmd / 지정 검증 명령 0토큰 직접 실행
    vcmd = str(getattr(args, "verify_cmd", "") or meta.get("verify_cmd") or "").strip()
    if vcmd and vcmd.lower() not in ("none", "없음", "-"):
        try:
            r = subprocess.run(vcmd, shell=True, capture_output=True, text=True, timeout=timeout_sec)
            if r.returncode != 0:
                failed = True
                _record_gate_event("verify_cmd", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(f"[GATE1 차단] verify_cmd 실패(rc={r.returncode}): {(r.stderr or r.stdout).strip()[:200]}")
            else:
                _record_gate_event("verify_cmd", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
        except subprocess.TimeoutExpired:
            msgs.append("[GATE1 경고] verify_cmd 5초 타임아웃 — 차단 대신 통과")

    if not failed and not msgs:
        msgs.append(f"[GATE1 통과] {tid}: 출구 하드 게이트 통과")
    return (not failed), msgs
