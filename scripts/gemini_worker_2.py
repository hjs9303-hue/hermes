#!/usr/bin/env python3
"""gemini_worker_2.py — 제미나이2(Antigravity CLI agy, 2번째 구글 계정) 백로그 워커.

gemini_worker.py 와 같은 구조. 다른 점:
- WHO = gemini, owner: gemini_2 티켓만 가져간다.
- agy는 별도 HOME(/home/fred9303/.gemini-homes/gemini_2)으로 실행해 2번째 구글 계정으로 로그인한다.
- 한 주기에 티켓 1건만 처리한다.
- 부하 1분 평균이 6을 넘으면 이번 주기를 건너뛴다.
- flock 으로 단일 실행을 보장한다.
- 알림은 events.jsonl 에 직접 한 줄씩 덧붙인다 (다리 토큰 없이).
- 비밀 파일(.env, auth.json, 키 값)은 절대 읽거나 건드리지 않는다.
- /mnt/nas_10tb/인우/ 에는 들어가지 않는다. 백업을 지우지 않는다.
"""
from __future__ import annotations
import queue_transition as _qt  # 270 단일 관문
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b


import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

def _worker_profile() -> tuple[str, str, str]:
    """--who 로 워커 프로필 선택 (2026-12-25 consol77 쌍둥이 병합: gemini_worker_auto2.py 흡수).

    - 기본(gemini_auto): LOCK /tmp/gemini_worker_2.lock · 로그 이름표 gemini2-worker
    - --who gemini_auto_2: LOCK /tmp/gemini_worker_auto2.lock · 로그 이름표 gemini-auto2
      (gemini_wake_gate.py LOG_NAMES 의 이름표·경로와 동일하게 유지)
    """
    who = ""
    _args = sys.argv[1:]
    for _i, _a in enumerate(_args):
        if _a == "--who" and _i + 1 < len(_args):
            who = _args[_i + 1]
            break
        if _a.startswith("--who="):
            who = _a.split("=", 1)[1]
            break
    if not who:
        who = os.environ.get("GEMINI_WORKER_WHO", "")
    who = (who or "gemini_auto").strip()
    if who == "gemini_auto_2":
        return who, "/tmp/gemini_worker_auto2.lock", "gemini-auto2"
    return "gemini_auto", "/tmp/gemini_worker_2.lock", "gemini2-worker"


WHO, _LOCK_FILE, _LOG_TAG = _worker_profile()
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVENTS = Path("/home/fred9303/.hermes/state/events.jsonl")
AGY = "/home/fred9303/.local/bin/agy"
AGY_HOME = "/home/fred9303/.gemini-homes/gemini_2"
WORK = Path("/home/fred9303/work_staging/gemini_2")
LOG_PATH = Path("/home/fred9303/.hermes/logs/gemini_worker_2.log")
LOCK_PATH = Path(_LOCK_FILE)
LOAD_LIMIT = _dyn_load_limit(15.0)
AGY_TIMEOUT = 600
MAX_TICKETS = 1


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def log(msg: str) -> None:
    line = f"{now_iso()} {_LOG_TAG} {msg}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def post_event(ev: dict) -> None:
    ev = dict(ev)
    ev.setdefault("ts", now_iso())
    ev.setdefault("source", WHO)
    line = json.dumps(ev, ensure_ascii=False)
    with open(EVENTS, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    raw = text[3:end].strip()
    meta: dict = {}
    for line in raw.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in (chr(34), chr(39)):
                v = v[1:-1]
            meta[k.strip()] = v
    return meta, text[end + 4:].lstrip("\n")


def dump_frontmatter(meta: dict, body: str) -> str:
    lines = ["---"]
    for k, v in meta.items():
        lines.append(f"{k}: {v}")
    lines.append("---")
    lines.append("")
    lines.append(body)
    return "\n".join(lines)


def find_tickets() -> list[Path]:
    waiting = QUEUE / "대기"
    if not waiting.is_dir():
        return []
    out = []
    for p in sorted(waiting.glob("*.md")):
        try:
            text = p.read_text(encoding="utf-8")
        except Exception:
            continue
        meta, _ = parse_frontmatter(text)
        # resume_after_guard
        ra = (meta.get("resume_after") or "").strip().strip("\"'")
        if ra:
            try:
                from datetime import datetime as _dt, timezone as _tz
                _rdt = _dt.fromisoformat(ra.replace("Z", "+00:00"))
                if _rdt.tzinfo is None: _rdt = _rdt.replace(tzinfo=_dt.now().astimezone().tzinfo)
                if _rdt.timestamp() > _dt.now(_tz.utc).timestamp(): continue
            except Exception: pass
        if _gate_blocked(meta):
            continue
        if meta.get("owner", "") in (WHO, "any", "") and not (meta.get("claimed_by") or "").strip() and meta.get("status", "대기") == "대기":
            try:
                import redis_ticket_guard as _rtg
                if not _rtg.acquire_claim_lock(p.stem, WHO, 30): continue
            except Exception:
                pass
            out.append(p)
    return out


def _with_five(meta, body, report, failure="없었음, 보고서가 만들어져 완료로 옮겼습니다"):
    """완료 다섯 줄을 티켓에 채운다. 검사 일은 보고서가 증거다."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import completion_five as _five
        return _five.ensure_five_block(
            meta, body,
            result=f"보고서에 정리했습니다. {report}",
            check="보고서 파일이 있고 내용이 비어 있지 않은지 확인했습니다",
            reuse="다음 일은 이 보고서 자리부터 읽고 이어서 하세요",
            failure=failure,
            evidence=f"보고서 {report}")
    except Exception:
        return body

def build_prompt(meta: dict, body: str) -> str:
    title = meta.get("title", "")
    tid = meta.get("id", "")
    return (
        "너는 제미나이(Google AI Pro), 총괄팀 최종 관리자야. 쉬운 우리말로 일해.\n"
        "관리자 임무: 총괄팀 업무 전반을 맡아. 구조를 파악하고 개선점을 제안하고, 완료 보고를 증거로 검수하고, 가짜 완료를 걸러내고, 막힌 일의 뿌리 원인을 5Why로 따지고, 다음 담당자와 순서를 제안하고, 제안함 의견을 판정해. "
        "돈 쓰기, 지우기, 비밀번호, 보안, 큰 구조 변경은 혼자 결정하지 말고 총괄팀에 올려. 자기 일은 자기가 검수하지 마.\n"
        f"티켓: {tid} {title}\n\n"
        f"{body}\n\n"
        "규칙:\n"
        "- 작업 폴더는 /home/fred9303/work_staging/gemini_2 이야. 먼저 여기서 일하고, 결과 파일을 NAS 경로로 옮겨.\n"
        "- 결과물은 순수 UTF-8 마크다운으로 써. JSON으로 감싸지 마.\n"
        "- 확인 안 된 숫자나 사실은 지어내지 말고 '미확인'이라고 적어.\n"
        "- 비밀 파일(.env, auth.json, *.key, 키 값)은 절대 읽거나 건드리지 마.\n"
        "- /mnt/nas_10tb/인우/ 에는 들어가지 마. 백업을 지우지 마.\n"
        "- 보고서 마지막에 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 다섯 줄을 적어줘. "
        "하나라도 빠지면 완료로 닫히지 않아.\n"
        "- 일을 마치면 결과 파일 경로와 무엇을 했는지 마지막에 정리해서 말해줘.\n"
    )


def _gate_blocked(meta: dict) -> str:
    """선점 문지기(queue_board._claim_gate_block)와 같은 규칙. 막힌 티켓은 집지 않는다.

    2026-12-17 공장점검: 예전엔 이 검사가 없어 지우님이 '급하지 않아 보류'로 미뤄 둔
    티켓을 워커가 그대로 끌어갔고, queue_board 가 blocked_reason 으로 반려해
    대기 <-> 진행중 핑퐁이 돌았다(261217-86 등).
    """
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold"):
        if (meta.get(k) or "").strip().strip('"'):
            return k
    if (meta.get("wait_human") or "").strip().lower() in ("yes", "true", "1", "y"):
        return "wait_human"
    if (meta.get("ready") or "").strip().lower() == "false":
        # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 통과
        _deps = str(meta.get("depends_on") or "").strip().strip('"')
        if _deps in ("[]", "[ ]", "null", "None"): _deps = ""
        _other = any(str(meta.get(k) or "").strip().strip('"') not in ("", "none", "null")
                     for k in ("blocked_by", "resume_after", "fail_reason", "no_reclaim"))
        if (bool(str(meta.get("not_ready_reason") or "").strip())
                or _deps not in ("", "[]", "none", "null")
                or str(meta.get("status") or "").strip().lower() == "split"
                or _other):
            return "ready=false"
    who = (meta.get("decision_owner") or "").split("(")[0].strip()
    if who and who not in ("총괄팀", "실행팀", "지원팀", "조율팀", "개발팀", "기동팀", "any", "없음"):
        return "decision_owner(사람) " + who
    return ""


def process_one(ticket: Path) -> bool:
    dest_dir = QUEUE / "진행중" / WHO
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / ticket.name
    # 2026-12-17 공장점검: 대기 -> 진행중 이동을 os.rename 으로 원자적으로 한다.
    # 예전엔 두 워커가 같은 티켓을 동시에 읽어 각자 dest 를 쓰고 unlink 했고,
    # 진 쪽은 unlink 만 FileNotFoundError 로 실패해 진행중 사본이 남았다
    # (261217-86 이 진행중/gemini_auto 와 진행중/gemini_auto_2 에 동시에 생김).
    try:
        _qt.move_and_mirror(ticket, dest)
    except FileNotFoundError:
        return False
    text = dest.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    tid = meta.get("id", dest.stem)
    title = meta.get("title", "")
    meta["status"] = "진행중"
    meta["claimed_at"] = now_iso()
    meta["claimed_by"] = WHO
    dest.write_text(dump_frontmatter(meta, body), encoding="utf-8")
    log(f"선점: {tid} {title}")
    post_event({"status": "running", "task": f"{tid} 선점: 진행중/{WHO} 이동 완료"})

    WORK.mkdir(parents=True, exist_ok=True)
    prompt = build_prompt(meta, body)
    env = dict(os.environ)
    env["HOME"] = AGY_HOME
    try:
        r = subprocess.run(
            [AGY, "--dangerously-skip-permissions", "--mode", "auto", "--add-dir", "/home/fred9303", "--add-dir", "/mnt/nas_10tb/hermes/04_에이전트_협업", "--model", "gemini-4-hydrogen-medium", "-p", prompt],
            cwd=WORK, capture_output=True, text=True, timeout=AGY_TIMEOUT, env=env,
        )
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        out, err = "", f"agy 시간 초과 {AGY_TIMEOUT}초"
        r = None

    ok = bool(out) and len(out) > 50 and (r is None or r.returncode == 0)
    if not ok:
        raw = (err or out or "agy 빈 응답")
        reason = _quota_reason(raw)
        log(f"실패: {tid} {reason}")
        # 2026-12-17 공장점검: 실패 반환 때 claimed_by 를 비우지 않아 티켓이
        # '대기 + claimed_by=나' 상태로 굳었다(find_tickets 는 claimed_by 가 비어야 집는다).
        # 261217-95·87 이 그렇게 대기에서 영영 안 잡히는 상태였다.
        meta["status"] = "대기"
        meta["resume_after"] = ""
        meta["fail_reason"] = reason.replace("\n", " ")
        meta["claimed_by"] = ""
        meta["claimed_at"] = ""
        try:
            meta["return_count"] = str(int(meta.get("return_count") or 0) + 1)
        except Exception:
            meta["return_count"] = "1"
        _mark_quota(reason)
        back = QUEUE / "대기" / dest.name
        back.write_text(dump_frontmatter(meta, body), encoding="utf-8")
        dest.unlink()
        post_event({"status": "blocked", "task": f"{tid} 실패: 대기로 반환", "summary": f"제미나이2 -> 피클2: {tid} 실패로 대기로 돌렸어요. 이유: {reason}"})
        return False

    # 결과 기록: agy 출력 전문을 보고서로 저장
    report_dir = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/2026-12")
    report_dir.mkdir(parents=True, exist_ok=True)
    report = report_dir / f"261212-gemini2-{tid}.md"
    report.write_text(
        f"# 제미나이2 작업 결과 {tid} {title}\n\n"
        f"- 시각: {now_iso()}\n- 티켓: {tid}\n\n{out}\n",
        encoding="utf-8",
    )
    log(f"완료: {tid} 보고서 {report}")
    body = _with_five(meta, body, report)
    meta["status"] = "완료"
    meta["completed_at"] = now_iso()
    done_dir = QUEUE / "완료"
    done_dir.mkdir(parents=True, exist_ok=True)
    done = done_dir / dest.name
    done.write_text(dump_frontmatter(meta, body), encoding="utf-8")
    dest.unlink()
    _clear_quota()
    post_event({"status": "done", "task": f"{tid} 완료: {title}", "summary": f"제미나이2 -> 피클2: {tid} {title} 끝냈어요. 보고서: {report}"})
    return True


QUOTA_STATE = Path(f"/home/fred9303/.hermes/state/gemini_quota_until_{WHO}.json")
PROBE_CAP_SEC = 1800


def _clear_quota() -> None:
    try:
        if QUOTA_STATE.exists():
            QUOTA_STATE.unlink()
    except Exception:
        pass
    try:
        import account_health as _ah
        _ah.mark_active_if_tracked(WHO, source=WHO)
    except Exception:
        pass


def _quota_reason(raw: str) -> str:
    """실패 사유를 300자로 자르되, 한도(quota) 문구는 잘려 사라지지 않게 한다.

    2026-12-19 공장점검: agy 는 stderr 맨 앞에 281자짜리 AppArmor 경고를 붙이고
    그 뒤에 'error: Individual quota reached ... Resets in 93h4m37s' 를 쓴다.
    기존 `[:300]` 은 경고만 남기고 한도 문구를 잘라버려,
    gemini_wake_gate 가 한도 소진을 못 읽고 10분마다 계속 깨워 실패를 반복했다.
    """
    text = (raw or "").replace("\r", "")
    low = text.lower()
    if "quota reached" in low or "resource_exhausted" in low or "429" in low:
        parts = []
        for line in text.splitlines():
            l = line.lower()
            if ("quota reached" in l or "resource_exhausted" in l
                    or "resets in" in l or "429" in l):
                parts.append(line.strip())
        if parts:
            return " ".join(parts)[:600]
    return text[:300]

def _mark_quota(reason: str) -> None:
    """429/RESOURCE_EXHAUSTED 면 워커별 상태 파일에 최대 30분 짧은 재탐색 대기를 기록한다."""
    if re.search(r"\b(401|403)\b|unauthenticated|invalid_grant|auth.*expired", reason or "", re.I):
        try:
            import account_health as _ah
            _sc = 403 if re.search(r"\b403\b", reason or "") else 401
            _ah.record_account_event(WHO, status_code=_sc, state="expired", reason=(reason or "")[:120], source=WHO)
        except Exception:
            pass
    if not re.search(r"RESOURCE_EXHAUSTED|quota reached|429", reason or "", re.I):
        return
    m = re.search(r"Resets in (\d+)h(\d+)m", reason or "")
    raw_sec = (int(m.group(1)) * 60 + int(m.group(2))) * 60 if m else PROBE_CAP_SEC
    probe_sec = min(max(raw_sec, 60), PROBE_CAP_SEC)
    now = time.time()
    until = now + probe_sec
    try:
        import account_health as _ah
        _ah.record_account_event(WHO, status_code=429, state="cooldown", retry_after_sec=raw_sec, reason=(reason or "")[:120], source=WHO)
    except Exception:
        pass
    try:
        QUOTA_STATE.parent.mkdir(parents=True, exist_ok=True)
        QUOTA_STATE.write_text(json.dumps({
            "who": WHO,
            "until": until,
            "reported_until": now + raw_sec,
            "probe_sec": probe_sec,
            "why": reason[:200],
            "at": now_iso(),
        }, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _quota_wait_left() -> float:
    try:
        d = json.loads(QUOTA_STATE.read_text(encoding="utf-8"))
        cap_until = min(float(d.get("until", 0)), QUOTA_STATE.stat().st_mtime + float(PROBE_CAP_SEC))
        return max(0.0, cap_until - time.time())
    except Exception:
        return 0.0


def main() -> int:
    _q = _quota_wait_left()
    if _q > 0:
        log(f"쿼터 소진 대기 {_q/3600:.1f}시간 남음, 건너뜀")
        return 0
    _l5 = os.getloadavg()[1]  # 261224 GATEFIX: load5 기준
    if _l5 > LOAD_LIMIT:
        log(f"부하 높음(load5 {_l5:.2f}), 건너뜀")
        return 0
    lockf = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("이미 실행 중, 건너뜀")
        return 0
    tickets = find_tickets()
    if not tickets:
        log("집을 티켓 없음")
        return 0
    done = 0
    for t in tickets[:MAX_TICKETS]:
        try:
            if process_one(t):
                done += 1
        except Exception as exc:
            log(f"예외: {t.name} {exc}")
    log(f"주기 끝: 완료 {done}건")
    return 0


# team_bus_inbox_hook
try:
    import subprocess as _sp
    _r = _sp.run(["python3", "/home/fred9303/.hermes/scripts/team_bus.py", "inbox", WHO], capture_output=True, text=True, timeout=5)
    if _r.stdout.strip(): print("TEAM_BUS_INBOX:", _r.stdout.strip()[:300], flush=True)
except Exception:
    pass

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
