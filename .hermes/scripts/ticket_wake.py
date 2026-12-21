#!/usr/bin/env python3
"""ticket_wake.py — 대기 폴더에 새 티켓이 '생기는 순간' 담당 워커를 깨운다.

261216-70 (지우님 2026-12-16 06:00 지적)
  "10분 타이머는 느리다. 상태·이벤트 기반으로 바꾼다.
   대기 폴더에 새 티켓이 생기면 즉시 담당 워커를 깨우고,
   깨운 뒤 일감이 없으면 바로 종료해 로그만 남긴다."

왜 타이머로는 안 되는가 (실측)
  - 새 티켓 알림(queue_board post_event, status=assigned)은 긴급 표시가 없어
    받은편지함에서 level=next 로 떨어지고, inbox_mod 는 level=now 만 깨운다.
    → 티켓이 생겨도 아무도 안 깨우고, 각자 타이머(감독관 2분·제미나이 10분)를 기다린다.
  - 반대로 게이트(gemini_wake_gate)가 '깨움'을 찍고도 워커는 "집을 티켓 없음"으로
    끝난 실측이 있었다(05:58). 스냅숏을 본 시점과 워커가 집는 시점 사이에
    다른 워커가 먼저 가져가면 생기는 공백이다.

이 스크립트가 지키는 것
  1) 깨우기 전에 '지금 그 워커가 실제로 집을 수 있는 티켓'이 있는지 다시 확인한다.
     없으면 깨우지 않고 로그만 남긴다 → 빈 깨우기 0건.
  2) 진행중 티켓을 이미 쥔 워커는 깨우지 않는다(1인 1티켓).
  3) 같은 워커를 90초 안에 두 번 깨우지 않는다. 서지 브레이크(261221-SURGE1): 한 번 스캔에 최대 2명, 신규 기동 후 120초 쿨다운, load1>=6.0 보류/<=3.0 해제(SURGE_BRAKE=0 우회).
  4) 첫 실행은 지금 있는 티켓을 '이미 본 것'으로 기준선만 잡는다(85건 폭주 방지).
  5) 상태가 human/limit/dead/blocked 인 워커는 깨우지 않는다.

쓰는 법
  python3 ~/.hermes/scripts/ticket_wake.py --scan            # 실제 깨우기
  python3 ~/.hermes/scripts/ticket_wake.py --scan --dry-run  # 판단만
  python3 ~/.hermes/scripts/ticket_wake.py --report          # 최근 24시간 성적

261218-개선1 (키링2 제안 1번, 2026-12-18 pickle_2)
  - 활동 증거에 티켓이 선언한 산출물(files:)·증거 폴더 mtime 을 더한다.
  - 무기록 회수 창의 최소를 20분으로 통일한다(핑 5분 회수 구멍 제거).
  - 회수하면 원 담당자에게 /events 로 알린다.

로그: ~/.hermes/state/ticket_wake.log (JSON 한 줄씩)
상태: ~/.hermes/state/ticket_wake.json
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
import sys as _sys
_here = str(Path(__file__).resolve().parent)
if _here not in _sys.path:
    _sys.path.insert(0, _here)
try:
    from pickle1_wake_gate import is_pickle1 as _is_pickle1, ticket_allows_pickle1 as _ticket_allows_pickle1
except Exception:
    _is_pickle1 = lambda n: str(n or "").strip().lower() in ("pickle", "pickle_1")
    _ticket_allows_pickle1 = lambda text: False
PICKLE1_GAP = 1800  # 261217-59: 피클1 협업 감시 30분 주기

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
WAIT = QUEUE / "대기"
DONE = QUEUE / "완료"
PROG = QUEUE / "진행중"
STATUS_DIR = Path("/home/fred9303/.hermes/worker_status")
STATE = Path("/home/fred9303/.hermes/state/ticket_wake.json")
LOG = Path("/home/fred9303/.hermes/state/ticket_wake.log")
WAKE_RESULT_LOG = Path("/home/fred9303/.hermes/state/agent_wake_result.log")
QUOTA_UNTIL = Path("/home/fred9303/.hermes/state/gemini_quota_until.json")
INTENTIONAL_STOPS = Path("/home/fred9303/.hermes/intentional_stops.json")

SAME_AGENT_GAP = 90      # 같은 워커 재깨우기 최소 간격(초)
# 261221-SURGE1 서지 3중 브레이크 (지우님 완화 기준)
#  1) 워밍업: 1틱당 최대 2명  2) 쿨다운: 신규 기동 후 120초
#  3) 히스테리시스: load1>=6.0 기상 보류, <=3.0 해제. SURGE_BRAKE=0 이면 이 브레이크만 우회
#     (scan()의 load_gate >=4.0/<=2.5 차단은 별도 층이라 우회되지 않는다)
SURGE_MAX_PER_TICK = 2
SURGE_COOLDOWN_SEC = 120
SURGE_LOAD_HIGH = 6.0
SURGE_LOAD_LOW = 3.0

def _surge_decide(st, load1, now_ts):
    """순수 판정: (이번 틱 기상 상한, 새 상태). 상태는 wake_hysteresis.json 모양."""
    st = dict(st or {})
    gate = st.get("gate", "OPEN")
    if load1 >= SURGE_LOAD_HIGH:
        st["gate"], st["cool_ok"] = "BLOCKED", 0
        return 0, st
    if gate == "BLOCKED":
        if load1 > SURGE_LOAD_LOW:
            st["cool_ok"] = 0
            return 0, st
        st["gate"], st["cool_ok"] = "OPEN", 0
    if now_ts - float(st.get("last_wake_ts", 0) or 0) < SURGE_COOLDOWN_SEC:
        return 0, st
    st["last_wake_ts"] = now_ts
    return SURGE_MAX_PER_TICK, st

def _dynamic_max_wake():
    if os.environ.get("SURGE_BRAKE", "1") == "0":
        return SURGE_MAX_PER_TICK
    try:
        import json, time, pathlib
        st_p = pathlib.Path.home() / ".hermes/data/wake_hysteresis.json"
        st = json.loads(st_p.read_text(encoding="utf-8")) if st_p.is_file() else {"gate": "OPEN", "cool_ok": 0, "last_wake_ts": 0}
        quota, st = _surge_decide(st, os.getloadavg()[0], time.time())
        st_p.parent.mkdir(parents=True, exist_ok=True)
        st_p.write_text(json.dumps(st), encoding="utf-8")
        return quota
    except Exception:
        return 0  # fail-closed: 부하를 못 읽으면 깨우지 않는다 (우회는 SURGE_BRAKE=0)

MAX_WAKE_PER_SCAN = _dynamic_max_wake()
DEAD_STATUS = {
    "human", "limit", "quota", "limit_waiting", "near_limit",
    "dead", "blocked", "pause", "paused", "offline", "error",
}
FREE_STATUS = {"idle", "quiet", "resting", ""}
CORE_TIMERS = ("ticket-wake.timer", "factory-supervisor.timer", "state-heal.timer")
HOLD_PING_SEC = 15 * 60          # 진행중 티켓 무활동 핑 기준(15분)
PING_ACK_TIMEOUT_SEC = 5 * 60    # 핑 발송 후 응답(ack)·상태 갱신 대기 한도(5분)
# 261218-개선1 (키링2 사이드채팅 개선안 1번): 무기록 회수 창의 '최소'를 20분으로 통일한다.
#   순서: 무활동 HOLD_PING_SEC(15분) → 생존확인 핑 → PING_ACK_TIMEOUT_SEC(5분) 무응답 → 회수.
#   상태가 human/blocked 라 곧바로 핑을 보내는 경우에도 이 창이 안 찼으면 거두지 않는다
#   (실측 2026-12-18: blocked 워커는 핑 5분 만에 회수돼 '최소 창' 규칙이 비켜 갔다).
MIN_QUIET_RECLAIM_SEC = int(os.environ.get("TICKET_WAKE_MIN_QUIET_SEC", str(20 * 60)))
# 회수 판정에 함께 세는 산출물 자리(261218-개선1 요구 2): 선언한 대상 파일·증거 폴더.
ARTIFACT_BASES = (
    Path("/home/fred9303/.hermes/scripts"),
    Path("/home/fred9303/.hermes/services/runtime/dashboard"),
)
ARTIFACT_SCAN_LIMIT = 8          # 한 티켓에서 볼 files: 개수 상한
ARTIFACT_DIR_FILE_CAP = 60       # 증거 폴더에서 볼 파일 개수 상한
# 2026-12-18: 선작업 전용 레인 — agent_wake_run.py 가 본티켓을 아예 안 집는다.
PREWORK_ONLY = {"nvidia_team", "openrouter_team"}

def _is_prework_only(a):
    # 2026-12-19 지우님 지시: 헤르메스 계열은 선작업 전용이라 본티켓 깨우기에서 제외
    return a in PREWORK_ONLY or (a or "").lower().split("_")[0] == "hermes"
# 2026-12-18: 스캔이 NAS 를 너무 많이 읽어 18초씩 걸렸다(대기 52건 x 후보 워커).
#   한 스캔에 볼 티켓 수와 전체 시간에 상한을 둔다 — 다음 스캔(경로 이벤트·안전망)이 이어 본다.
SCAN_TICKET_CAP = 12
SCAN_BUDGET_SEC = 20.0


def now() -> float:
    return time.time()


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def parse_frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    meta: dict = {}
    for line in text[3:end].strip().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
                v = v[1:-1]
            meta[k.strip()] = v
    return meta


def parse_iso(value: str):
    raw = (value or "").strip().strip("\"'")
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        import datetime as _dt
        d = _dt.datetime.fromisoformat(raw)
        if d.tzinfo is None:
            d = d.replace(tzinfo=_dt.datetime.now().astimezone().tzinfo)
        return d.timestamp()
    except Exception:
        return None


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(st: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE)
    except Exception:
        pass


def log_line(rec: dict) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def worker_status(agent: str) -> str:
    try:
        d = json.loads((STATUS_DIR / (agent + ".json")).read_text(encoding="utf-8"))
        return str(d.get("status") or "").strip().lower()
    except Exception:
        return ""


def is_blocked_status(st: str) -> bool:
    """human/limit 계열 및 중단 상태면 True (배정·깨우기 100% 차단)."""
    s = (st or "").strip().lower()
    return s in DEAD_STATUS or "human" in s or "limit" in s or "cooldown" in s


def _systemd_env() -> dict:
    env = dict(os.environ)
    env.setdefault("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid())
    return env


def _intentional_stop_until(unit: str) -> str:
    """intentional_stops.json 에 유효한 멈춤 기한이 있으면 그 문자열을 돌려준다."""
    try:
        d = json.loads(INTENTIONAL_STOPS.read_text(encoding="utf-8"))
        timers = d.get("timers") or {}
        until = str(timers.get(unit) or timers.get(unit.removesuffix(".timer")) or "").strip()
        if not until:
            return ""
        ts = parse_iso(until)
        if ts is not None and ts > now():
            return until
    except Exception:
        pass
    return ""


def heal_core_timers(dry: bool = False) -> dict:
    """핵심 타이머(ticket-wake, factory-supervisor, state-heal)가 꺼져 있으면 자동 복구한다.

    의도적 멈춤(intentional_stops.json)과 masked 유닛은 건드리지 않는다.
    """
    res = {"checked": 0, "healed": [], "failed": [], "skipped": []}
    env = _systemd_env()
    for unit in CORE_TIMERS:
        res["checked"] += 1
        until = _intentional_stop_until(unit)
        if until:
            res["skipped"].append(unit)
            log_line({"ts": now_iso(), "event": "timer_skip_intentional", "unit": unit, "until": until})
            continue
        try:
            r_en = subprocess.run(["systemctl", "--user", "is-enabled", unit],
                                  capture_output=True, text=True, timeout=5, env=env)
            enabled = (r_en.stdout or "").strip()
            if enabled in ("masked", "not-found"):
                res["skipped"].append(unit)
                log_line({"ts": now_iso(), "event": "timer_skip_%s" % enabled, "unit": unit})
                continue
            r_ac = subprocess.run(["systemctl", "--user", "is-active", unit],
                                  capture_output=True, text=True, timeout=5, env=env)
            active = (r_ac.stdout or "").strip()
            if active == "active":
                continue
            if dry:
                res["healed"].append(unit)
                log_line({"ts": now_iso(), "event": "timer_heal_dry", "unit": unit, "was": active or "unknown"})
                continue
            subprocess.run(["systemctl", "--user", "restart", unit],
                           capture_output=True, text=True, timeout=10, env=env)
            r_ac2 = subprocess.run(["systemctl", "--user", "is-active", unit],
                                   capture_output=True, text=True, timeout=5, env=env)
            active2 = (r_ac2.stdout or "").strip()
            if active2 == "active":
                res["healed"].append(unit)
                log_line({"ts": now_iso(), "event": "timer_heal", "unit": unit, "was": active or "unknown"})
            else:
                res["failed"].append(unit)
                log_line({"ts": now_iso(), "event": "timer_heal_fail", "unit": unit, "was": active or "unknown", "now": active2 or "unknown"})
        except Exception as e:
            res["failed"].append(unit)
            log_line({"ts": now_iso(), "event": "timer_heal_error", "unit": unit, "err": str(e)[:120]})
    return res


def _worker_status_meta(agent: str) -> tuple[str, float]:
    """(status, updated_ts) 를 돌려준다."""
    p = STATUS_DIR / (agent + ".json")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        st = str(d.get("status") or "").strip().lower()
        upd = parse_iso(str(d.get("updated_at") or d.get("last_seen") or "")) or p.stat().st_mtime
        return st, float(upd)
    except Exception:
        return "", 0.0


def _auto_release_expired_cooldowns(dry: bool = False) -> list[str]:
    released: list[str] = []
    cur_ts = now()
    for sp in sorted(STATUS_DIR.glob("*.json")):
        try:
            d = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        st = str(d.get("status") or "").strip().lower()
        note = str(d.get("note") or "")
        if "지우님 지시" in note:
            continue
        should_release = False
        if st == "cooldown":
            until_ts = float(d.get("cooldown_until_ts") or 0)
            if until_ts <= 0 or cur_ts >= until_ts:
                should_release = True
        elif st == "human" and d.get("source") == "ticket_wake":
            upd_ts = parse_iso(str(d.get("updated_at") or "")) or sp.stat().st_mtime
            if (cur_ts - float(upd_ts)) >= 1800:
                should_release = True
        if should_release:
            released.append(sp.stem)
            if not dry:
                d["status"] = "idle"
                d["ticket"] = ""
                d.pop("cooldown_until_ts", None)
                d["updated_at"] = now_iso()
                d["note"] = "30분 쿨다운 만료 — 자동 idle 복귀"
                tmp = sp.with_suffix(".tmp")
                tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
                tmp.replace(sp)
    return released


def _mark_worker_human_limit(agent: str, ticket_id: str, dry: bool = False) -> None:
    """5분 무응답 일꾼을 human 상태로 기록해 이후 배정·깨우기를 100% 차단한다."""
    if dry:
        return
    p = STATUS_DIR / (agent + ".json")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        d = {}
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                d = {}
        cur = str(d.get("status") or "").strip().lower()
        # 261220-P542: 반복 무응답을 세어 둔다(6시간 넘게 조용하면 1회로 다시 셈).
        #   회수·재배정 안전장치는 그대로 두고, 판정 쪽이 '한 번인지 반복인지'를 볼 수 있게만 한다.
        _prev_miss = int(d.get("ping_miss_count") or 0)
        _prev_at = float(d.get("ping_miss_last_ts") or 0.0)
        if _prev_at and (now() - _prev_at) > 6 * 3600:
            _prev_miss = 0
        d["ping_miss_count"] = _prev_miss + 1
        d["ping_miss_last_ts"] = int(now())
        # 이미 human/limit 로 막힌 일꾼은 상태·출처·메모를 건드리지 않는다.
        # (진짜 휴먼 지시를 ticket_wake 무응답 기록으로 덮어써 하루 잠그던 것이 이 버그의 원인)
        if not is_blocked_status(cur) or cur == "cooldown":
            d["status"] = "cooldown"
            d["cooldown_until_ts"] = int(now()) + 1800
            d["worker"] = d.get("worker") or agent
            d["updated_at"] = now_iso()
            d["source"] = "ticket_wake"
            d["note"] = "생존확인 핑 무응답 — 무기록 %d분 초과로 30분 쿨다운 (%s, 연속 %d회)" % (
                int(MIN_QUIET_RECLAIM_SEC // 60), ticket_id, d["ping_miss_count"])
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
    except Exception:
        pass


def _send_team_bus_ping(agent: str, ticket_id: str, dry: bool = False) -> str:
    """team_bus.py 로 일꾼에게 생존 확인 핑을 보내고 msg_id 를 돌려준다."""
    msg = ("[생존확인 핑] 티켓 %s 진행 상태 확인 요청 — team_bus ack·상태 갱신·티켓/산출물 파일 수정 중 "
           "하나라도 보이면 그대로 이어서 하세요. 무기록 창이 %d분을 넘으면 대기로 회수하고 원 담당자에게 알립니다."
           % (ticket_id, int(MIN_QUIET_RECLAIM_SEC // 60)))
    if dry:
        return "dry_%d" % int(now())
    try:
        import team_bus as _tb
        res = _tb.publish(agent, msg, source="ticket_wake")
        if isinstance(res, dict) and res.get("ok"):
            return str(res.get("id") or "")
    except Exception:
        pass
    try:
        tb_path = Path(__file__).resolve().parent / "team_bus.py"
        r = subprocess.run(
            [_sys.executable, str(tb_path), "publish", agent, msg, "--from", "ticket_wake"],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode == 0 and r.stdout.strip():
            res = json.loads(r.stdout.strip().splitlines()[-1])
            if isinstance(res, dict) and res.get("ok"):
                return str(res.get("id") or "")
    except Exception:
        pass
    return ""


def _team_bus_acked_since(agent: str, msg_id: str, since_ts: float) -> bool:
    """team_bus ack(q:team:acked 또는 team:ack:last)가 ping 이후에 찍혔는지 본다."""
    try:
        import team_bus as _tb
        if msg_id:
            acked_val = _tb.redis("HGET", "q:team:acked", "%s|%s" % (agent, msg_id))
            if acked_val:
                try:
                    if float(acked_val) >= since_ts:
                        return True
                except Exception:
                    return True
        last_raw = _tb.redis("HGET", "team:ack:last", agent)
        if last_raw:
            last_d = json.loads(last_raw)
            last_at = parse_iso(str(last_d.get("at") or "").replace(" ", "T"))
            if last_at is not None and last_at >= since_ts:
                return True
    except Exception:
        pass
    return False


def _reclaim_ticket_to_wait(p: Path, agent: str, ticket_id: str, dry: bool = False) -> bool:
    """진행중 티켓을 대기로 회수한다."""
    if dry:
        return True
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
        meta = parse_frontmatter(text)
        nth = int(str(meta.get("return_count") or "0").strip() or "0") + 1
        updates = {
            "status": "대기",
            "claimed_by": "",
            "reaped_from": agent,
            "returned_at": now_iso(),
            "return_count": str(nth),
        }
        if text.startswith("---"):
            end = text.find("\n---", 3)
            if end >= 0:
                fm_lines = text[3:end].strip().splitlines()
                body = text[end + 4:]
                seen_k = set()
                new_fm = []
                for line in fm_lines:
                    if ":" in line:
                        k = line.split(":", 1)[0].strip()
                        if k in updates:
                            new_fm.append("%s: %s" % (k, updates[k]))
                            seen_k.add(k)
                            continue
                    new_fm.append(line)
                for k, v in updates.items():
                    if k not in seen_k:
                        new_fm.append("%s: %s" % (k, v))
                text = "---\n" + "\n".join(new_fm) + "\n---" + body
        note = "\n- %s ticket_wake: %s 무기록 %d분(최소 창) 초과·생존확인 핑 무응답(휴먼/한도 추정) → 대기로 회수\n" % (
            now_iso(), agent, int(MIN_QUIET_RECLAIM_SEC // 60)
        )
        text = text.rstrip() + note
        p.write_text(text, encoding="utf-8")
        WAIT.mkdir(parents=True, exist_ok=True)
        dst = WAIT / p.name
        if dst.exists():
            dst = WAIT / ("%s_%d.md" % (p.stem, int(now())))
        try:
            os.replace(p, dst)
        except OSError:
            shutil.move(str(p), str(dst))
        return True
    except Exception:
        return False


def _dir_latest_mtime(d: Path, cap: int = ARTIFACT_DIR_FILE_CAP) -> float:
    """폴더와 그 안 파일(최대 cap 개)의 가장 최근 수정 시각. 읽기 실패는 0."""
    try:
        latest = d.stat().st_mtime
    except OSError:
        return 0.0
    n = 0
    try:
        for q in d.rglob("*"):
            n += 1
            if n > cap:
                break
            try:
                if q.is_file():
                    mt = q.stat().st_mtime
                    if mt > latest:
                        latest = mt
            except OSError:
                continue
    except OSError:
        pass
    return latest


def ticket_artifact_mtime(meta: dict, tid: str = "") -> float:
    """티켓이 선언한 산출물(files:)·증거 폴더의 최근 수정 시각(261218-개선1 요구 2).

    티켓 한 장의 mtime 만 보면 '대상 코드를 고치는 중'인 일꾼이 놀고 있는 것으로 보인다.
    회수 판정의 활동 증거에 대상 파일·증거 폴더의 mtime 도 함께 센다.
    """
    latest = 0.0
    raw = str((meta or {}).get("files") or "").replace(";", ",")
    names = [x.strip().strip('"\'') for x in raw.split(",") if x.strip()]
    for name in names[:ARTIFACT_SCAN_LIMIT]:
        p = Path(name)
        cands = [p] if p.is_absolute() else [base / name for base in ARTIFACT_BASES]
        for c in cands:
            try:
                if c.is_file():
                    mt = c.stat().st_mtime
                    if mt > latest:
                        latest = mt
            except OSError:
                continue
    if tid:
        try:
            ev = QUEUE / "증거" / str(tid)
            if ev.is_dir():
                mt = _dir_latest_mtime(ev)
                if mt > latest:
                    latest = mt
        except OSError:
            pass
    return latest


def _post_event(ev: dict) -> str:
    """/events 한 건 게시. queue_board_notify 를 먼저 쓰고, 안 되면 직접 보낸다."""
    try:
        from queue_board_notify import post_event as _pe
        res = _pe(ev, quiet=True)
        if res:
            return str(res)
    except Exception:
        pass
    try:
        import urllib.request as _u
        from hermes_secrets import read as _hs
        req = _u.Request(
            "http://127.0.0.1:8090/events",
            data=json.dumps(ev, ensure_ascii=False).encode(),
            headers={"Authorization": "Bearer %s" % _hs("factory_supervisor"),
                     "Content-Type": "application/json"},
            method="POST",
        )
        with _u.urlopen(req, timeout=8) as r:
            return r.read(200).decode()
    except Exception:
        return ""


def _notify_reclaim(agent: str, tid: str, quiet_min: int, dry: bool = False) -> str:
    """회수 사실을 원 담당자에게 알린다(261218-개선1 요구 3). 감독(muse)에게도 사본."""
    if dry:
        return ""
    ev = {
        "source": "ticket_wake",
        "to": agent or "any",
        "task": "[%s] 회수 알림 — 대기로 돌아갔습니다" % tid,
        "status": "notice",
        "summary": ("무기록 %d분(최소 창 %d분)이 지나 생존확인 핑에도 응답이 없어 티켓을 대기로 회수했습니다. "
                    "이어서 하려면 대기에서 다시 잡으세요: queue_board.py claim --id %s --who %s"
                    % (quiet_min, int(MIN_QUIET_RECLAIM_SEC // 60), tid, agent or "<이름>")),
    }
    res = _post_event(dict(ev))
    try:
        _post_event(dict(ev, to="muse"))
    except Exception:
        pass
    return res


def reap_unresponsive_in_progress(st: dict, dry: bool = False) -> dict:
    """진행중 티켓을 오래 쥔 일꾼에게 생존확인 핑을 보내고, 무기록 창(기본 20분)을 넘긴 무응답만 회수한다.

    261218-개선1: 활동 증거 = 티켓 mtime + 산출물 mtime + 상태 갱신 + team_bus ack.
    회수하면 원 담당자에게 /events 로 알린다(요구 3).
    """
    pings: dict = st.setdefault("pings", {})
    summary = {"pinged": [], "acked": [], "reclaimed": [], "held": []}
    if not PROG.is_dir():
        return summary

    ts = now()
    active_keys = set()
    for agent_dir in sorted(PROG.iterdir()):
        if not agent_dir.is_dir():
            continue
        agent = agent_dir.name
        w_st, w_upd = _worker_status_meta(agent)
        for p in sorted(agent_dir.glob("*.md")):
            if ".bak" in p.name:
                continue
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
                mtime = p.stat().st_mtime
            except Exception:
                continue
            meta = parse_frontmatter(text)
            if str(meta.get("work_done_at") or "").strip():
                continue
            tid = str(meta.get("id") or p.stem.split("_")[0])
            key = "%s|%s" % (agent, p.name)
            active_keys.add(key)

            # 261218-개선1 요구 2: 티켓 파일 mtime + 산출물(files:·증거 폴더) mtime 을 함께 센다.
            art_mtime = ticket_artifact_mtime(meta, tid)
            last_act = max(
                mtime,
                art_mtime,
                parse_iso(str(meta.get("claimed_at") or "")) or 0.0,
                parse_iso(str(meta.get("assigned_at") or "")) or 0.0,
            )

            rec = pings.get(key)
            if not rec:
                if (ts - last_act) < HOLD_PING_SEC and not is_blocked_status(w_st):
                    continue
                msg_id = _send_team_bus_ping(agent, tid, dry=dry)
                pings[key] = {
                    "pinged_at": ts,
                    "ticket_id": tid,
                    "agent": agent,
                    "file": p.name,
                    "msg_id": msg_id,
                    "ticket_mtime": mtime,
                    "artifact_mtime": art_mtime,
                    "status_updated_at": w_upd,
                }
                summary["pinged"].append(key)
                log_line({"ts": now_iso(), "event": "ping_sent", "id": tid,
                          "agent": agent, "msg_id": msg_id, "dry": dry})
                continue

            pinged_at = float(rec.get("pinged_at") or ts)
            # 응답(ack)·상태 갱신·티켓 갱신 확인
            # 개선 전에 만들어진 핑 기록에는 artifact_mtime 이 없다 — 그때는 산출물 비교를 건너뛴다
            # (0 과 비교하면 하루 전 증거 폴더도 '방금 움직임'이 되어 핑이 저절로 풀린다).
            _prev_art = rec.get("artifact_mtime")
            ticket_progressed = (
                mtime > float(rec.get("ticket_mtime") or 0.0)
                or (_prev_art is not None and art_mtime > float(_prev_art or 0.0))
            )
            status_refreshed = (w_upd > float(rec.get("status_updated_at") or 0.0)) and not is_blocked_status(w_st)
            bus_acked = _team_bus_acked_since(agent, str(rec.get("msg_id") or ""), pinged_at)
            if ticket_progressed or status_refreshed or bus_acked:
                pings.pop(key, None)
                summary["acked"].append(key)
                log_line({"ts": now_iso(), "event": "ping_acked", "id": tid,
                          "agent": agent, "ticket_progressed": ticket_progressed,
                          "status_refreshed": status_refreshed, "bus_acked": bus_acked})
                continue

            if (ts - pinged_at) < PING_ACK_TIMEOUT_SEC:
                continue
            # 261218-개선1 요구 3: 핑 응답이 없어도 '무기록 창'(기본 20분)이 안 찼으면 거두지 않는다.
            #   핑 시각만 세면 blocked 워커가 5분 만에 회수된다 — 창은 마지막 기록부터 센다.
            if (ts - last_act) < MIN_QUIET_RECLAIM_SEC:
                summary["held"].append(key)
                log_line({"ts": now_iso(), "event": "reclaim_hold_min_quiet", "id": tid,
                          "agent": agent, "quiet_sec": int(ts - last_act),
                          "min_sec": MIN_QUIET_RECLAIM_SEC, "dry": dry})
                if not dry:
                    # 창이 찰 때까지 다시 묻는다(핑을 한 번 보내고 잊지 않게).
                    rec["pinged_at"] = ts
                    rec["ticket_mtime"] = mtime
                    rec["artifact_mtime"] = art_mtime
                    rec["status_updated_at"] = w_upd
                continue
            _mark_worker_human_limit(agent, tid, dry=dry)
            ok = _reclaim_ticket_to_wait(p, agent, tid, dry=dry)
            if ok:
                pings.pop(key, None)
                summary["reclaimed"].append(key)
                log_line({"ts": now_iso(), "event": "ping_timeout_reclaim",
                          "id": tid, "agent": agent,
                          "quiet_sec": int(ts - last_act), "dry": dry})
                _notify_reclaim(agent, tid, int((ts - last_act) // 60), dry=dry)

    # 이미 사라진 티켓의 핑 기록 정리
    for k in list(pings):
        if k not in active_keys:
            pings.pop(k, None)
    return summary


TEAMS_JSON = Path("/home/fred9303/.hermes/registry/teams.json")
HIBERNATE_TEAM = "휴면"


def roster() -> list[str]:
    """깨울 수 있는 일꾼 이름.

    2026-12-16 실측 두 가지를 같이 막는다.
      ① 상태 폴더를 그대로 글롭하면 `_lane_cache.json` 같은 비(非)일꾼 파일이
         이름으로 잡혀 엉뚱한 곳을 깨웠다 → 밑줄로 시작하는 파일은 뺀다.
      ② teams.json 만 쓰면 명부에 안 적힌 실제 일꾼(keyring_2_2·hermes_3·hermes_4)을
         놓쳐 "빈 워커 없음"으로 넘어간다 → 상태 파일에 있는 이름도 함께 본다.
    휴면 팀은 어느 쪽에서 왔든 뺀다.
    """
    names = set()
    try:
        d = json.loads(TEAMS_JSON.read_text(encoding="utf-8"))
        for team, members in (d.get("teams") or {}).items():
            if team == HIBERNATE_TEAM:
                continue
            names.update(members or [])
    except Exception:
        pass
    try:
        for p in STATUS_DIR.glob("*.json"):
            if ".bak" in p.name or p.stem.startswith("_"):
                continue
            names.add(p.stem)
    except Exception:
        pass
    return sorted(names - hibernating())


def hibernating() -> set[str]:
    try:
        d = json.loads(TEAMS_JSON.read_text(encoding="utf-8"))
        return set((d.get("teams") or {}).get(HIBERNATE_TEAM) or [])
    except Exception:
        return set()


def holds_ticket(agent: str) -> bool:
    d = PROG / agent
    try:
        return d.is_dir() and any(p.suffix == ".md" for p in d.glob("*.md"))
    except Exception:
        return False


def waiting_tickets() -> list[dict]:
    """지금 대기/ 에서 집을 수 있는 티켓(보류·미래 resume 제외)."""
    out = []
    if not WAIT.is_dir():
        return out
    ts = now()
    for p in sorted(WAIT.glob("*.md")):
        if ".bak" in p.name:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        meta = parse_frontmatter(text)
        if meta.get("status", "대기") not in ("대기", ""):
            continue
        resume = parse_iso(meta.get("resume_after", ""))
        if resume is not None and resume > ts:
            continue
        out.append({
            "file": p.name,
            "id": meta.get("id") or p.stem.split("_")[0],
            "owner": (meta.get("owner") or "any").strip().lower(),
            "title": meta.get("title", ""),
            "created": meta.get("created") or meta.get("assigned_at") or "",
        })
    return out


def _quota_dead(agent: str) -> bool:
    """제미나이 쿼터가 소진 상태면 그 워커는 깨워도 '쿼터소진'으로 끝난다(2026-12-18).

    실측: gemini_quota_until.json 의 until 이 48시간 뒤였는데 ticket_wake 는
    그걸 몰라 90초마다 gemini_auto·gemini_auto_2 를 깨웠다. 깨우기만 반복되고
    아무 일도 안 일어난다.
    """
    if not (agent or "").lower().startswith("gemini"):
        return False
    try:
        d = json.loads(QUOTA_UNTIL.read_text(encoding="utf-8"))
        return float(d.get("until") or 0) > now()
    except Exception:
        return False


def _can_take(agent: str, ticket: dict) -> bool:
    """그 워커가 이 티켓을 실제로 집을 수 있는가(queue_board.usable 과 같은 판정).

    2026-12-18 실측: usable() 에 헤르메스 입구 차단(261216-237)이 들어온 뒤로
    owner=any 티켓도 hermes_* 는 집을 수 없는데 pick_free_worker 는 그걸 몰라
    hermes_21~26 을 15분마다 깨웠다 → 전부 '빈손'. 30분에 wake 476회, load 12.
    """
    if _is_pickle1(agent):
        # 261217-59 (지우님 승인 #36357): 피클1은 '지우님 결재/진짜 비상' 티켓일 때만 깨운다.
        head = ""
        try:
            p0 = WAIT / ticket["file"]
            if p0.exists():
                head = p0.read_text(encoding="utf-8", errors="ignore")[:1500]
        except Exception:
            head = ""
        if not _ticket_allows_pickle1(str(ticket.get("title") or "") + "\n" + head):
            return False
    try:
        import queue_board as _qb
        p = WAIT / ticket["file"]
        if not p.exists():
            return False
        meta, _ = _qb.parse(p)
        return bool(_qb.usable(p, meta, agent))
    except Exception:
        return True   # 판정 자체가 실패하면 기존 동작(깨운다)을 유지한다


def pick_free_worker(candidates: list[str], last_wake: dict, gap: float = SAME_AGENT_GAP, ticket: dict | None = None) -> str | None:
    """owner=any 티켓을 받을 워커 하나. 노는(진행중 없음·상태 idle/quiet) 쪽 우선.

    2026-12-16 실측: 방금 깨운 워커를 후보로 돌려주면 90초 가드에 걸려 그 티켓이
    통째로 건너뛰어졌다. 가드에 걸리는 워커는 처음부터 빼고 다음 노는 워커를 고른다.
    """
    ts = now()
    # 2026-12-18: 예전엔 후보 전부를 훑어 usable() 을 다 돌렸다(스캔 17초).
    # 노는 순서(마지막 깨움 오래된 순)대로 보면서 '집을 수 있는' 첫 워커에서 멈춘다.
    order = sorted(candidates, key=lambda a: float(last_wake.get(a) or 0))
    for a in order:
        st = worker_status(a)
        if is_blocked_status(st):
            continue
        if _quota_dead(a):
            continue   # 쿼터 소진 워커는 깨워도 빈손
        if _is_prework_only(a):
            continue   # 선작업 전용 레인은 본티켓을 집지 않는다
        if holds_ticket(a):
            continue
        need_gap = PICKLE1_GAP if _is_pickle1(a) else gap
        if not (st in FREE_STATUS and (ts - float(last_wake.get(a) or 0)) >= need_gap):
            continue
        if ticket is not None and not _can_take(a, ticket):
            continue   # 이 티켓을 못 집는 워커는 깨워도 빈손이다
        return a
    return None


def start_wake(agent: str, dry: bool) -> bool:
    if is_blocked_status(worker_status(agent)):
        log_line({"ts": now_iso(), "event": "wake_blocked", "agent": agent, "status": worker_status(agent)})
        return False
    if dry:
        return True
    env = _systemd_env()
    unit = "agent-wake@%s.service" % agent
    try:
        r = subprocess.run(["systemctl", "--user", "start", "--no-block", unit],
                           capture_output=True, text=True, timeout=10, env=env)
        return r.returncode == 0
    except Exception:
        return False


def scan(dry: bool = False) -> int:
    _auto_release_expired_cooldowns(dry=dry)
    st = load_state()
    seen: dict = st.get("seen") or {}
    last_wake: dict = st.get("last_wake") or {}
    baseline = bool(st.get("baseline"))

    tickets = waiting_tickets()
    cur_keys = {t["file"] for t in tickets}

    if not baseline:
        # 첫 실행 — 지금 있는 것은 이미 처리된 것으로 본다.
        for t in tickets:
            seen[t["file"]] = now_iso()
        st.update({"seen": seen, "last_wake": last_wake, "baseline": True,
                   "updated": now_iso()})
        save_state(st)
        log_line({"ts": now_iso(), "event": "baseline", "count": len(tickets)})
        print("baseline: %d tickets marked seen (no wake)" % len(tickets))
        return 0

    try:
        import load_gate as _lg
        _g = _lg.check()
        if not _g.get("allowed", True):
            log_line({"ts": now_iso(), "event": "load_gate_block", "load1": _g.get("load1"),
                      "d_state": _g.get("d_state"), "reason": _g.get("reason")})
            print("load_gate: 차단 — load1=%.2f D=%d (%s)" % (
                _g.get("load1") or 0, _g.get("d_state") or 0, _g.get("reason") or ""))
            return 0
        if _g.get("jitter_s"):
            time.sleep(_g["jitter_s"])
    except Exception:
        pass

    heal_core_timers(dry=dry)
    reap_unresponsive_in_progress(st, dry=dry)

    fresh = [t for t in tickets if t["file"] not in seen]
    if not fresh:
        # 대기에서 사라진 파일은 seen 에서 정리(무한 증가 방지)
        for k in list(seen):
            if k not in cur_keys and len(seen) > 400:
                seen.pop(k, None)
        # 2026-12-16 gemini_agent (지우님 승인 11:06): 기존 대기 적체 티켓도 노는 워커가 있으면 깨운다
        agents_bg = roster()
        asleep_bg = hibernating()
        woke_bg = 0
        _t0 = now()
        for _i, t in enumerate(tickets):
            if woke_bg >= MAX_WAKE_PER_SCAN:
                break
            if _i >= SCAN_TICKET_CAP or (now() - _t0) > SCAN_BUDGET_SEC:
                break
            ow = t["owner"]
            if ow in asleep_bg:
                continue
            tgt = None
            if ow in ("any", ""):
                tgt = pick_free_worker(agents_bg, last_wake, ticket=t)
            elif ow in agents_bg and not is_blocked_status(worker_status(ow)) and not holds_ticket(ow):
                if _quota_dead(ow) or _is_prework_only(ow):
                    continue
                _gap_ow = PICKLE1_GAP if _is_pickle1(ow) else SAME_AGENT_GAP
                if (now() - float(last_wake.get(ow) or 0)) >= _gap_ow and _can_take(ow, t):
                    tgt = ow
            if tgt and start_wake(tgt, dry):
                woke_bg += 1
                last_wake[tgt] = now()
                log_line({"ts": now_iso(), "event": "wake_backlog", "id": t["id"], "owner": ow, "target": tgt, "dry": dry})
                print("%s %s → %s (적체 재깨우기)" % ("would wake" if dry else "wake", t["id"], tgt))
        st["seen"] = seen
        st["last_wake"] = last_wake
        st["updated"] = now_iso()
        if not dry:
            save_state(st)
        if woke_bg == 0:
            print("no new ticket")
        return 0

    agents = roster()
    asleep = hibernating()
    woke = 0
    skip_counts = {}  # 261219-W01: 같은 사유 skip 은 스캔당 1줄만, 나머지는 합계로
    for t in fresh:
        if woke >= MAX_WAKE_PER_SCAN:
            break
        owner = t["owner"]
        target = None
        why = ""
        if owner in ("any", ""):
            target = pick_free_worker(agents, last_wake, ticket=t)
            why = "any→빈 워커" if target else "any→빈 워커 없음"
        elif owner in asleep:
            why = "휴면 팀 소속"
        elif owner in agents:
            if is_blocked_status(worker_status(owner)):
                why = "담당 상태 %s" % worker_status(owner)
            elif holds_ticket(owner):
                why = "담당이 이미 진행중"
            elif not _can_take(owner, t):
                why = "담당이 이 티켓을 못 집음"
            else:
                target = owner
                why = "담당 직접"
        else:
            why = "담당이 명부에 없음"

        if not target:
            # '지금은 아무도 못 받는다'는 영구 판정이 아니다. seen 에 넣지 않아
            # 워커가 하나 비면 다음 스캔(경로 이벤트/15분 안전망)에서 다시 집는다.
            permanent = why in ("휴면 팀 소속", "담당이 명부에 없음")
            if permanent:
                seen[t["file"]] = now_iso()
            skip_counts[why] = skip_counts.get(why, 0) + 1
            if skip_counts[why] == 1:
                log_line({"ts": now_iso(), "event": "skip", "id": t["id"],
                          "owner": owner, "why": why, "retry": not permanent})
                print("skip %s (%s)%s" % (t["id"], why, "" if permanent else " [다음 스캔 재시도]"))
            continue

        gap = now() - float(last_wake.get(target) or 0)
        if gap < SAME_AGENT_GAP:
            log_line({"ts": now_iso(), "event": "skip", "id": t["id"],
                      "owner": owner, "why": "%s 최근 깨움 %.0fs 전" % (target, gap),
                      "retry": True})
            print("skip %s (%s 최근 깨움) [다음 스캔 재시도]" % (t["id"], target))
            continue

        # 깨우기 직전 재확인 — 그 사이 다른 워커가 가져갔으면 깨우지 않는다.
        if not (WAIT / t["file"]).exists():
            seen[t["file"]] = now_iso()
            log_line({"ts": now_iso(), "event": "skip", "id": t["id"],
                      "owner": owner, "why": "이미 사라짐"})
            continue

        ok = start_wake(target, dry)
        if ok:
            woke += 1
            last_wake[target] = now()
        seen[t["file"]] = now_iso()
        log_line({"ts": now_iso(), "event": "wake" if ok else "wake_fail",
                  "id": t["id"], "owner": owner, "target": target,
                  "why": why, "dry": dry})
        print("%s %s → %s (%s)" % ("would wake" if dry else "wake", t["id"], target, why))

    if any(v > 1 for v in skip_counts.values()):
        log_line({"ts": now_iso(), "event": "skip_summary", "counts": skip_counts})
        print("skip 합계:", skip_counts)
    st.update({"seen": seen, "last_wake": last_wake, "baseline": True,
               "updated": now_iso()})
    if not dry:
        # dry-run 은 판단만 한다. 여기서 상태를 저장하면 '미리 본 것'으로 남아
        # 실제 깨우기가 막힌다(2026-12-16 실측).
        save_state(st)
    return 0


def report() -> int:
    """최근 24시간: 깨운 수, 빈손 수, 깨운 뒤 실제로 잡힌 비율."""
    since = now() - 24 * 3600
    wakes = []
    try:
        for line in LOG.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("event") != "wake":
                continue
            ts = parse_iso(r.get("ts", ""))
            if ts and ts >= since:
                wakes.append((ts, r))
    except Exception:
        pass
    verdicts = []
    try:
        for line in WAKE_RESULT_LOG.read_text(encoding="utf-8").splitlines():
            parts = line.split("\t")
            if len(parts) < 4:
                continue
            ts = parse_iso(parts[0])
            if ts and ts >= since:
                verdicts.append((ts, parts[1], parts[2], parts[3]))
    except Exception:
        pass

    work = sum(1 for _, _, v, _ in verdicts if v == "일함")
    empty = sum(1 for _, _, v, _ in verdicts if v == "빈손")
    human = sum(1 for _, _, v, _ in verdicts if v == "휴먼")
    print(json.dumps({
        "window": "24h",
        "ticket_wake_wakes": len(wakes),
        "agent_wake_verdicts": {"일함": work, "빈손": empty, "휴먼": human},
        "empty_wake_ratio": round(empty / max(1, work + empty), 3),
        "last_wakes": [{"ts": time.strftime("%H:%M:%S", time.localtime(ts)),
                        "id": r.get("id"), "target": r.get("target")}
                       for ts, r in wakes[-8:]],
    }, ensure_ascii=False, indent=1))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report:
        return report()
    if a.scan:
        return scan(dry=a.dry_run)
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
