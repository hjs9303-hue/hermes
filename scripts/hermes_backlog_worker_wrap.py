#!/usr/bin/env python3
"""hermes_backlog_worker_wrap.py — 헤르메스 워커 껍데기.

타이머가 워커(hermes_backlog_worker.py)를 직접 부르는 대신 이 껍데기를 부름.
껍데기가 워커를 실행하고, 나오는 기록을 보고, 상태 파일을 씀.
- 워커가 한도에 걸려 죽어도 껍데기는 살아서 "쉬는 중"을 적을 수 있음.
  (한도에 걸린 일꾼은 스스로 못 쓰니까, 밖에서 쓰는 쪽이 필요함.)
- 껍데기는 LLM을 안 쓰니까 한도에 안 걸림.
- 워커가 정상으로 끝나면 "대기 중"을 적음. 워커가 죽으면 "오류"를 적음.

상태 파일: /home/fred9303/.hermes/worker_status/hermes.json
            (2번 자리는 같은 폴더의 hermes_2.json — 2026-12-12 261212-66)
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import glob
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
WORKER_PY = HOME / ".hermes" / "scripts" / "hermes_backlog_worker.py"
STATUS_DIR = HOME / ".hermes" / "worker_status"
# 261212-66: 자리(slot)마다 상태 파일을 따로 쓴다. 1번 자리=hermes.json, 2번 자리=hermes_2.json.
# (예전에는 두 자리가 같은 hermes.json에 써서 대시보드에 워커가 1개로만 보였다.)
SLOT = 1
WORKER_NAME = "hermes"
STATUS_PATH = STATUS_DIR / "hermes.json"


def _set_slot(slot: int) -> None:
    """자리 번호로 상태 파일 이름을 정한다."""
    global SLOT, WORKER_NAME, STATUS_PATH
    SLOT = slot if slot >= 1 else 1
    WORKER_NAME = "hermes" if SLOT == 1 else f"hermes_{SLOT}"
    STATUS_PATH = STATUS_DIR / f"{WORKER_NAME}.json"


def _extract_slot(args: list[str]) -> tuple[int, list[str]]:
    """--slot N 을 빼내고 나머지 인자를 돌려준다. 없으면 환경변수, 그것도 없으면 1."""
    slot = 1
    try:
        env = int(os.environ.get("HERMES_WORKER_SLOT") or 1)
        if env >= 1:
            slot = env
    except ValueError:
        slot = 1
    rest: list[str] = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--slot" and i + 1 < len(args):
            try:
                slot = int(args[i + 1])
            except ValueError:
                pass
            i += 2
            continue
        if a.startswith("--slot="):
            try:
                slot = int(a.split("=", 1)[1])
            except ValueError:
                pass
            i += 1
            continue
        rest.append(a)
        i += 1
    return slot, rest
LOG_PATH = HOME / ".hermes" / "logs" / "hermes_backlog_worker_wrap.log"
KST = timezone(timedelta(hours=9))

LIMIT_RES = [
    re.compile(r"429"),
    re.compile(r"rate[\s_-]?limit", re.I),
    re.compile(r"too many requests", re.I),
    re.compile(r"quota[\s_-]?(exceeded|reached|exhausted|limit)", re.I),
    re.compile(r"한도\s*(초과|도달|꽉|찼|초기화)"),
    re.compile(r"usage[\s_-]?limit", re.I),
    re.compile(r"limit[\s_-]?(exceeded|reached|reset)", re.I),
]
_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")
_TICKET_RE = re.compile(r"\[([A-Z]+\d+)\]")


def now() -> datetime:
    return datetime.now(KST)


def iso() -> str:
    return now().replace(microsecond=0).isoformat()


def log(msg: str) -> None:
    line = f"{iso()} [wrap] {msg}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def next_reset(text: str = "") -> str:
    """초기화 시간. 글에서 HH:MM을 찾으면 그걸 쓰고, 없으면 다음 자정."""
    m = _TIME_RE.search(text or "")
    if m:
        hh, mm = int(m.group(1)), int(m.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            cand = now().replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand <= now():
                cand += timedelta(days=1)
            return cand.strftime("%Y-%m-%d %H:%M")
    cand = now().replace(hour=0, minute=0, second=0, microsecond=0)
    if cand <= now():
        cand += timedelta(days=1)
    return cand.strftime("%Y-%m-%d %H:%M")


def _agent_state_sync(status: str, ticket: str | None, note: str) -> None:
    """261217-9903: 상태 파일과 함께 agent_state.json 한 줄도 갱신한다(PID 포함)."""
    try:
        import sys as _sys
        _hd = str(Path(__file__).resolve().parent)
        if _hd not in _sys.path:
            _sys.path.insert(0, _hd)
        import agent_state as _as
        _st = "working" if status == "working" else ("needs_help" if status == "needs_help" else "idle")
        _as.set_state(WORKER_NAME, _st, ticket=ticket or "", note=note or "", pid=os.getpid())
    except Exception:
        pass


def write_status(status: str, ticket: str | None = None,
                 reset_at: str | None = None, note: str = "") -> None:
    """상태 파일 쓰기. 실패해도 껍데기는 멈추지 않음."""
    try:
        _agent_state_sync(status, ticket, note)
        STATUS_DIR.mkdir(parents=True, exist_ok=True)
        data = {"worker": WORKER_NAME, "status": status, "ticket": ticket,
                "slot": SLOT, "reset_at": reset_at, "updated_at": iso(),
                "last_seen": iso(), "source": "wrapper", "note": note}
        tmp = STATUS_DIR / f".{WORKER_NAME}.json.tmp"
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, STATUS_PATH)
    except Exception as exc:
        log(f"상태 파일 쓰기 실패: {exc}")


QUEUE_ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")


def _frontmatter(path: Path) -> dict[str, str]:
    out = {}
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:2000]
    except Exception:
        return out
    for key in ("owner", "wait_human", "resume_after", "claimed_by", "prework", "lane", "title", "stage"):
        m = re.search(rf"^{key}:\s*\"?([^\"\n]+)", head, re.M)
        if m:
            out[key] = m.group(1).strip()
    return out


def has_eligible_work() -> tuple[bool, str]:
    """LLM 없이 파일만 보고 이 자리에서 잡을 일이 있는지 판단한다."""
    waiting = [Path(p) for p in (glob.glob(str(QUEUE_ROOT / "대기" / "*.md"))
                                 + glob.glob(str(QUEUE_ROOT / "보조" / "*.md")))
               if ".bak" not in Path(p).name]
    if not waiting:
        return False, "idle_no_work waiting=0"
    holders = set()
    for p in glob.glob(str(QUEUE_ROOT / "진행중" / "*" / "*.md")):
        holders.add(Path(p).parent.name)
    today = now().strftime("%Y-%m-%d")
    eligible = 0
    for p in waiting:
        fm = _frontmatter(p)
        if fm.get("wait_human", "").lower() == "yes":
            continue
        from ticket_bug_scan import resume_due_now
        if not resume_due_now(fm.get("resume_after"), datetime.now()):
            continue
        owner = fm.get("owner", "any")
        is_prework = (fm.get("prework", "").lower() in ("1", "true", "yes")
                      or fm.get("lane", "").lower() == "prework"
                      or "[선작업]" in fm.get("title", ""))
        mine = owner in ("any", "", WORKER_NAME, "hermes", "hermes_2")
        # 2026-12-19 지우님 지시: 헤르메스는 선작업만. 실행·검수·무표시는 세지 않는다.
        stage = fm.get("stage", "").strip()
        if mine and stage not in ("실행", "검수") and (is_prework or stage == "선작업"):
            eligible += 1
    if eligible == 0:
        return False, f"idle_no_work waiting={len(waiting)} eligible=0 holders={len(holders)}"
    return True, f"eligible={eligible} waiting={len(waiting)}"


def budget_from_args(args: list[str]) -> int:
    try:
        i = args.index("--budget-sec")
        return int(args[i + 1])
    except Exception:
        return 600


def main() -> int:
    slot, args = _extract_slot(sys.argv[1:])
    _set_slot(slot)
    eligible, reason = has_eligible_work()
    if not eligible:
        write_status("idle", note=reason)
        log(f"일감 없음 → 워커 깨우지 않음 ({reason})")
        return 0
    write_status("working", note=f"주기 시작 {reason}")
    timeout = budget_from_args(args) + 300
    limit_line = ""
    last_ticket: str | None = None
    last_lines: list[str] = []
    rc = 1
    try:
        proc = subprocess.Popen(
            [sys.executable, str(WORKER_PY)] + args,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, bufsize=1,
            env={**os.environ, "HERMES_WORKER_SLOT": str(SLOT)})
        assert proc.stdout is not None
        for line in proc.stdout:
            print(line, end="", flush=True)
            line = line.rstrip("\n")
            last_lines.append(line)
            last_lines = last_lines[-5:]
            m = _TICKET_RE.search(line)
            if m:
                last_ticket = m.group(1)
            if not limit_line and any(rx.search(line) for rx in LIMIT_RES):
                limit_line = line
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        rc = proc.wait()
        log(f"워커 시간 초과({timeout}s) → 강제 종료")
        write_status("error", ticket=last_ticket, note=f"워커 시간 초과({timeout}s)")
        return 1
    except Exception as exc:
        log(f"껍데기 실행 오류: {exc}")
        write_status("error", ticket=last_ticket, note=f"껍데기 실행 오류: {exc}"[:200])
        return 1

    if limit_line:
        write_status("limit_waiting", ticket=last_ticket,
                     reset_at=next_reset(limit_line),
                     note=f"한도 오류: {limit_line[:120]}")
        log(f"한도 오류 감지 → limit_waiting 기록 (워커 종료 코드 {rc})")
    elif rc != 0:
        tail = " | ".join(last_lines[-2:])[:200]
        write_status("error", ticket=last_ticket, note=f"워커 비정상 종료(rc={rc}): {tail}")
        log(f"워커 비정상 종료(rc={rc}) → error 기록")
    else:
        summary = ""
        for line in reversed(last_lines):
            if "주기 종료" in line or "집을 티켓 없음" in line:
                summary = line.split("] ", 1)[-1]
                break
        write_status("idle", note=summary or "주기 정상 종료")
        log("워커 정상 종료 → idle 기록")
    return rc


if __name__ == "__main__":
    sys.exit(main())
