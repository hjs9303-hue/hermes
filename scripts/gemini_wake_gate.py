#!/usr/bin/env python3
"""gemini_wake_gate.py — 제미니 워커를 '일이 있을 때만' 깨우는 게이트.

261213-45: 제미니 5명이 10분마다 대기열을 읽어 토큰/시간을 낭비하던 것을 막는다.

systemd 유닛의 ExecCondition 으로 붙인다. 종료코드 0 = 일 있음(워커 실행),
1 = 일 없음/한도 없음(워커 건너뜀, 유닛은 failed 아님).

판단 순서
1. 내 로그 마지막 줄들에 'quota reached / RESOURCE_EXHAUSTED' + 'Resets in Xh Ym'
   가 있고 아직 리셋 전이면 → 안 깨운다(남은 양 0).
2. 대기/ 에 owner == WHO 이고 status 대기, resume_after 지난 티켓이 없으면
   → 안 깨운다.
3. 남은 양이 적은 워커(쿼터 오류가 최근 QUOTA_LOW_WINDOW 안에 있었던 워커)는
   대기열에 내 티켓이 있어도 매 tick 이 아니라 THROTTLE_EVERY tick 에 한 번만 깬다.

비밀 파일은 읽지 않는다. 대기열/로그만 읽는다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
LOG_DIR = Path("/home/fred9303/.hermes/logs")
STATE = Path("/home/fred9303/.hermes/state/gemini_wake_gate.json")
CACHE = Path("/home/fred9303/.hermes/state/gemini_wake_gate_cache.json")
STALE_SECONDS = 30 * 60
# 261213-37: 남은 양 보고 배정. 0%는 쉬고, 적으면 가벼운 일(작음)만, 많은 쪽이 먼저 깬다.
REPORT = Path("/home/fred9303/.hermes/state/gemini_quota_report.json")
PEER_GRACE = 15 * 60        # 남은 양 많은 동료가 최근 이 시간 안에 깨어났으면 이번 tick 은 양보
SCORE_FULL = 100            # 최근 한도 오류 없음
SCORE_LOW = 30              # 최근 6시간 안에 한도 오류(남은 양 적음)
SCORE_EMPTY = 0             # 리셋 전(남은 양 0) — 쉰다
LIGHT_SIZES = ("작음", "small", "light")
THROTTLE_EVERY = 3          # 쿼터 부족 워커는 3번에 1번만
QUOTA_LOW_WINDOW = 6 * 3600  # 6시간 안에 쿼터 오류가 있었으면 '적은 양'
TAIL_LINES = 40
# 로그 파일과 로그 줄에 찍히는 워커 이름표. 2~5는 같은 로그 파일을 같이 쓴다.
LOG_NAMES = {
    "gemini": ("gemini_worker.log", "gemini-worker"),
    "gemini_2": ("gemini_worker_2.log", "gemini2-worker"),
    "gemini_3": ("gemini_worker_2.log", "gemini3-worker"),
    "gemini_4": ("gemini_worker_2.log", "gemini4-worker"),
    "gemini_5": ("gemini_worker_2.log", "gemini5-worker"),
    "gemini_auto": ("gemini_worker_2.log", "gemini2-worker"),
    "gemini_auto_2": ("gemini_worker_2.log", "gemini-auto2"),
}
# 같은 구글 계정을 쓰는 워커끼리는 한도가 함께 준다.
ACCOUNTS = {
    "gemini": ("gemini",),
    "gemini_2": ("gemini_2", "gemini_3", "gemini_4", "gemini_5"),
    "gemini_3": ("gemini_2", "gemini_3", "gemini_4", "gemini_5"),
    "gemini_4": ("gemini_2", "gemini_3", "gemini_4", "gemini_5"),
    "gemini_5": ("gemini_2", "gemini_3", "gemini_4", "gemini_5"),
    "gemini_auto": ("gemini_auto", "gemini_auto_2"),
    "gemini_auto_2": ("gemini_auto", "gemini_auto_2"),
}
# 261226: 실행팀 Codex Auto 3슬롯 — 슬롯마다 guard·상태파일·owner 가 따로다.
CODEX_AUTO_WORKERS = ("codex_auto", "codex_auto_2", "codex_auto_3")
# 270101 할당량 원장 갱신: 이 게이트가 5분마다 돌므로 오래된 Gemini 실측만 router_core 로 갱신한다(0토큰).
ROUTER_CORE = Path("/home/fred9303/.hermes/scripts/router_core.py")

# 270102 KR4: 한도 원장(실측 잔여율)을 깨우기 판정과 남은 양 표에 반영한다.
#   예전에는 로그에 429가 없으면 무조건 '넉넉 100%'라, 주간 5% 남은 계정도 넉넉으로 보였다.
#   롤백: GEMINI_GATE_LEDGER_V1=0
QUOTA_LEDGER = Path("/home/fred9303/.hermes/state/receipts/quota_ledger_latest.json")
QUOTA_LOW_REMAINING = 10.0      # 잔여 10% 이하 = 적음(가벼운 일만)
QUOTA_LEDGER_MAX_AGE = 12 * 3600
QUOTA_ACCOUNT_ALIASES = {"gemini_auto": "gemini_pro", "gemini_auto_2": "gemini_2"}
# 워커 하나가 계정 두 개를 함께 쓰는 경우(router_core.quota_canonical_account 와 같은 표)
QUOTA_LEDGER_NAMES = {"gemini": ("gemini_pro", "gemini_2")}


def quota_ledger_refresh_if_stale(max_age_sec: int = 600) -> None:
    """Gemini 계정 한도 원장(state/receipts/quota_ledger_latest.json)을 agy usage(0토큰)로 갱신.
    max_age_sec 보다 실측이 오래됐을 때만 실제 조회하고, 어떤 실패도 게이트를 막지 않는다(fail-open)."""
    try:
        if not ROUTER_CORE.is_file():
            return
        subprocess.run([sys.executable, str(ROUTER_CORE), "--quota", "--refresh",
                        "--if-stale", str(int(max_age_sec)), "--quiet"],
                       capture_output=True, text=True, timeout=25)
    except Exception:
        pass


def _ledger_remaining(who: str):
    """한도 원장에서 이 워커 계정의 잔여율을 읽는다(읽기 전용·0토큰).
    반환: {"weekly": float|None, "five_hour": float|None, "min": float, "reset_epoch": float|None}
    원장이 없거나·오래됐거나·이 워커 항목이 없으면 None(예전 로그 기준 판정 유지)."""
    try:
        if os.environ.get("GEMINI_GATE_LEDGER_V1", "1").strip() == "0":
            return None
        led = json.loads(QUOTA_LEDGER.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(led, dict):
        return None
    accounts = led.get("accounts") if isinstance(led.get("accounts"), dict) else {}
    names = []
    for w in ACCOUNTS.get(who, (who,)):
        names.extend([w, QUOTA_ACCOUNT_ALIASES.get(w, w)])
    names.append(QUOTA_ACCOUNT_ALIASES.get(who, who))
    names.extend(QUOTA_LEDGER_NAMES.get(who, ()))
    entry = None
    for nm in names:
        if isinstance(accounts.get(nm), dict):
            entry = accounts[nm]
            break
    if not isinstance(entry, dict):
        return None
    try:
        mt = entry.get("measured_at")
        if mt:
            age = time.time() - datetime.fromisoformat(str(mt).replace("Z", "+00:00")).timestamp()
            if age > QUOTA_LEDGER_MAX_AGE:
                return None
    except Exception:
        pass
    groups = entry.get("groups") if isinstance(entry.get("groups"), dict) else {}
    gm = groups.get("gemini_models") if isinstance(groups.get("gemini_models"), dict) else {}

    def _num(v):
        try:
            return float(v) if v is not None else None
        except (TypeError, ValueError):
            return None

    weekly = _num(gm.get("weekly_remaining_percent", entry.get("remaining_7d_percent_reported")))
    five = _num(gm.get("five_hour_remaining_percent", entry.get("remaining_5h_percent_reported")))
    w_reset = _num(gm.get("weekly_resets_at_epoch", entry.get("secondary_7d_resets_at_epoch")))
    f_reset = _num(gm.get("five_hour_resets_at_epoch", entry.get("primary_5h_resets_at_epoch")))
    now = time.time()
    if weekly is not None and w_reset is not None and w_reset <= now:
        weekly = None
    if five is not None and f_reset is not None and f_reset <= now:
        five = None
    vals = [(v, r) for v, r in ((weekly, w_reset), (five, f_reset)) if v is not None]
    if not vals:
        return None
    low_v, low_reset = min(vals, key=lambda x: x[0])
    return {"weekly": weekly, "five_hour": five, "min": low_v, "reset_epoch": low_reset}


def now_dt() -> datetime:
    return datetime.now(timezone.utc).astimezone()


def log(msg: str) -> None:
    line = f"{now_dt().isoformat(timespec='seconds')} gemini-gate {msg}"
    print(line, flush=True)
    try:
        p = LOG_DIR / "gemini_wake_gate.log"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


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
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ("\"", "'"):
                v = v[1:-1]
            meta[k.strip()] = v
    return meta


def ready_blocked(meta: dict) -> bool:
    """261225: ready:false라도 not_ready_reason·depends_on·status:split 등 진짜 차단 사유가 있으면 건너뛴다.
    사유가 전혀 없는 고아 ready:false는 차단으로 오인하지 않는다(auto_queue_self_heal 정교화 기준).
    """
    if str(meta.get("ready") or "").strip().lower() not in ("false", "0", "no", "n"):
        return False
    deps = str(meta.get("depends_on") or "").strip()
    other = any(str(meta.get(k) or "").strip() not in ("", "[]", "none", "null")
                for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by",
                          "decision_owner", "resume_after", "fail_reason"))
    return (bool(str(meta.get("not_ready_reason") or "").strip())
            or deps not in ("", "[]", "none", "null")
            or str(meta.get("status") or "").strip().lower() == "split"
            or other
            or str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y")
            or str(meta.get("no_reclaim") or "").strip().lower() not in ("", "0", "false", "no", "n"))


def parse_iso(value: str) -> float | None:
    raw = (value or "").strip().strip("\"'")
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=now_dt().tzinfo)
        return dt.timestamp()
    except ValueError:
        return None


def _load_cache() -> dict:
    import json
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cache(cache: dict) -> None:
    import json
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass



WORKER_STATUS_DIR = Path("/home/fred9303/.hermes/worker_status")


def human_rest(who: str) -> str:
    """261217-142: worker_status가 human/resting이고 복귀 시각 전이면 사유, 아니면 ''."""
    try:
        st = json.loads((WORKER_STATUS_DIR / f"{who}.json").read_text(encoding="utf-8"))
    except Exception:
        return ""
    if str(st.get("status") or "").lower() not in ("human", "resting", "quota"):
        return ""
    reset = parse_iso(str(st.get("reset_at") or ""))
    if reset is not None and reset <= time.time():
        return ""  # 복귀 시각 지남 — 휴먼 해제 간주(최근 활동 우선 규칙)
    if reset is None:
        try:
            if time.time() - (WORKER_STATUS_DIR / f"{who}.json").stat().st_mtime > 6 * 3600:
                return ""  # reset_at 없는 6시간 경과 유령 human 자동 해제
        except Exception:
            pass
    return f"{who} {st.get('status')} reset_at={st.get('reset_at')}"

def tickets_for(who: str, cache: dict) -> int:
    """대기/ 에서 owner==who 인 티켓 수. 파일이 안 바뀌면 캐시를 쓴다."""
    waiting = QUEUE / "대기"
    if not waiting.is_dir():
        return 0
    now_ts = time.time()
    fresh: dict = {}
    n = 0
    for p in waiting.glob("*.md"):
        try:
            st = p.stat()
        except OSError:
            continue
        sig = f"{int(st.st_mtime)}:{st.st_size}"
        hit = cache.get(p.name)
        if isinstance(hit, dict) and hit.get("sig") == sig:
            meta = hit
        else:
            try:
                meta = parse_frontmatter(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            meta = dict(meta)
            meta["sig"] = sig
        fresh[p.name] = meta
        if meta.get("owner", "") not in (who, "any", "") or (meta.get("claimed_by") or "").strip():
            continue
        if meta.get("status", "대기") != "대기":
            continue
        if ready_blocked(meta):
            continue  # 261217-142: ready=false 결정 존중(261225: 고아 ready:false는 예외)
        resume = parse_iso(meta.get("resume_after", ""))
        if resume is not None and resume > now_ts:
            continue
        n += 1
    cache.clear()
    cache.update(fresh)
    return n


def stale_in_progress(who: str) -> int:
    """진행중/<who> 에 30분 넘게 멈춘 티켓 수(되살리기를 위해 워커를 깨워야 함)."""
    d = QUEUE / "진행중" / who
    if not d.is_dir():
        return 0
    now_ts = time.time()
    n = 0
    for p in d.glob("*.md"):
        try:
            if now_ts - p.stat().st_mtime > STALE_SECONDS:
                n += 1
        except OSError:
            continue
    return n


def _scan_log(who: str) -> tuple[float | None, bool]:
    """한 워커의 로그 꼬리에서 (한도 리셋 시각, 최근 한도부족 여부)."""
    entry = LOG_NAMES.get(who)
    if not entry:
        return None, False
    name, tag = entry
    p = LOG_DIR / name
    if not p.is_file():
        return None, False
    try:
        with open(p, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 128 * 1024))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except Exception:
        return None, False
    # 이 워커 이름표가 붙은 줄만 본다(2~5는 한 파일을 같이 쓴다).
    mine = [ln for ln in lines if f" {tag} " in ln]
    reset_at: float | None = None
    recent = False
    for line in reversed(mine[-TAIL_LINES:]):
        low = line.lower()
        if "quota reached" not in low and "resource_exhausted" not in low:
            continue
        ts = None
        mts = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", line)
        if mts:
            ts = parse_iso(mts.group(1))
        if ts and time.time() - ts < QUOTA_LOW_WINDOW:
            recent = True
        m = re.search(r"Resets in (?:([0-9]+)h)?(?:([0-9]+)m)?(?:([0-9]+)s)?", line)
        if m and (m.group(1) or m.group(2) or m.group(3)):
            delta = (int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60
                     + int(m.group(3) or 0))
            reset_at = (ts or time.time()) + delta
            break
    return reset_at, recent


def quota_state(who: str) -> tuple[bool, bool]:
    """(한도소진, 최근한도부족). 같은 계정 워커의 기록과 한도 원장 실측을 함께 본다."""
    exhausted = False
    low = False
    for peer in ACCOUNTS.get(who, (who,)):
        reset_at, recent = _scan_log(peer)
        if reset_at is not None and reset_at > time.time():
            exhausted = True
        if recent:
            low = True
    led = _ledger_remaining(who)
    if led is not None:
        if led["min"] <= 0:
            exhausted = True
        elif led["min"] <= QUOTA_LOW_REMAINING:
            low = True
    return exhausted, low


def quota_report() -> dict:
    """제미니 5명의 남은 양을 한 표로. 0=쉼, 30=적음(가벼운 일만), 100=넉넉."""
    now = time.time()
    rows: dict = {}
    for who in LOG_NAMES:
        # 같은 계정 워커들의 기록을 함께 본다(_scan_log가 리셋 시각·최근 오류를 준다).
        reset_at = None
        recent = False
        for peer in ACCOUNTS.get(who, (who,)):
            peer_reset, peer_recent = _scan_log(peer)
            if peer_reset is not None and (reset_at is None or peer_reset > reset_at):
                reset_at = peer_reset
            recent = recent or peer_recent
        if reset_at is not None and reset_at > now:
            score, state_txt = SCORE_EMPTY, "0% (리셋 전, 쉼)"
            left_h = round((reset_at - now) / 3600, 1)
        elif recent:
            score, state_txt, left_h = SCORE_LOW, "적음 (가벼운 일만)", None
        else:
            score, state_txt, left_h = SCORE_FULL, "넉넉", None
        # 270102 KR4: 로그에 429가 없어도 한도 원장 실측 잔여가 적으면 그 값을 따른다.
        led = _ledger_remaining(who)
        if led is not None:
            if led["min"] <= 0 and score != SCORE_EMPTY:
                score, state_txt = SCORE_EMPTY, "0% (리셋 전, 쉼)"
                reset_at = led.get("reset_epoch") or reset_at
                left_h = (round((reset_at - now) / 3600, 1)
                          if reset_at and reset_at > now else None)
            elif led["min"] <= QUOTA_LOW_REMAINING and score > SCORE_LOW:
                score, state_txt, left_h = SCORE_LOW, "적음 (가벼운 일만)", None
        rows[who] = {"score": score, "state": state_txt, "reset_in_hours": left_h,
                     "reset_at": (datetime.fromtimestamp(reset_at, timezone.utc).astimezone()
                                  .isoformat(timespec="seconds") if left_h else None),
                     "recent_quota_error": bool(recent),
                     "ledger_min_remaining": (led["min"] if led is not None else None)}
    order = sorted(rows, key=lambda w: (-rows[w]["score"], w))
    for i, w in enumerate(order, 1):
        rows[w]["rank"] = i
    return {"at": now_dt().isoformat(timespec="seconds"), "workers": rows, "order": order}


def save_report(rep: dict) -> None:
    try:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def tickets_detail(who: str, cache: dict) -> list[dict]:
    """대기/ 에서 owner==who, status 대기, resume 지난 티켓의 메타 목록(크기 포함)."""
    waiting = QUEUE / "대기"
    if not waiting.is_dir():
        return []
    now_ts = time.time()
    out: list[dict] = []
    for pth in waiting.glob("*.md"):
        try:
            st = pth.stat()
        except OSError:
            continue
        sig = f"{int(st.st_mtime)}:{st.st_size}"
        hit = cache.get(pth.name)
        if isinstance(hit, dict) and hit.get("sig") == sig:
            meta = hit
        else:
            try:
                meta = parse_frontmatter(pth.read_text(encoding="utf-8"))
            except Exception:
                continue
            meta = dict(meta); meta["sig"] = sig
            cache[pth.name] = meta
        if meta.get("owner", "") not in (who, "any", "") or (meta.get("claimed_by") or "").strip() or meta.get("status", "대기") != "대기":
            continue
        if ready_blocked(meta):
            continue  # 261217-142: ready=false 결정 존중(261225: 고아 ready:false는 예외)
        resume = parse_iso(meta.get("resume_after", ""))
        if resume is not None and resume > now_ts:
            continue
        out.append(meta)
    return out


def is_light(meta: dict) -> bool:
    size = (meta.get("size") or meta.get("규모") or "").strip()
    return size in LIGHT_SIZES


def bump_tick(who: str) -> int:
    """워커별 tick 카운터(스로틀용)."""
    import json
    state = {}
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    ticks = state.get("ticks") or {}
    ticks[who] = int(ticks.get(who, 0)) + 1
    state["ticks"] = ticks
    state.setdefault("last_wake", {})[who] = time.time()
    state["last"] = now_dt().isoformat(timespec="seconds")
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return ticks[who]


def _codex_auto_has_work(worker_id: str = "codex_auto") -> bool:
    """명시적으로 owner==worker_id 인 대기 티켓이 있고 가드·한도가 정상이면 True."""
    try:
        import sys as _sys
        _sdir = "/home/fred9303/.hermes/scripts"
        if _sdir not in _sys.path:
            _sys.path.insert(0, _sdir)
        import codex_guard_wrapper as _cgw
        if _cgw.evaluate_guard(worker_id=worker_id).get("action") != "ready":
            return False
    except Exception:
        return False
    ws_path = WORKER_STATUS_DIR / f"{worker_id}.json"
    if ws_path.is_file():
        try:
            ws = json.loads(ws_path.read_text(encoding="utf-8"))
            if ws.get("status") == "limit_waiting":
                ra = parse_iso(ws.get("reset_at") or "")
                if ra is None or ra > time.time():
                    return False
        except Exception:
            pass
    waiting = QUEUE / "대기"
    if not waiting.is_dir():
        return False
    now_ts = time.time()
    for pth in waiting.glob("*.md"):
        try:
            meta = parse_frontmatter(pth.read_text(encoding="utf-8"))
        except Exception:
            continue
        if (meta.get("owner") or "").strip() != worker_id:
            continue
        if (meta.get("claimed_by") or "").strip() or meta.get("status", "대기") != "대기":
            continue
        if ready_blocked(meta):
            continue
        resume = parse_iso(meta.get("resume_after", ""))
        if resume is not None and resume > now_ts:
            continue
        return True
    return False


def _any_codex_auto_has_work() -> bool:
    """codex_auto 1·2·3호 중 하나라도 명시 대기 티켓이 있고 가드·한도가 정상이면 True."""
    return any(_codex_auto_has_work(w) for w in CODEX_AUTO_WORKERS)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--who", required=True)
    ap.add_argument("--explain", action="store_true")
    ap.add_argument("--report", action="store_true", help="제미니별 남은 양 표만 찍고 끝냄")
    args = ap.parse_args()
    who = args.who
    quota_ledger_refresh_if_stale()

    if who in CODEX_AUTO_WORKERS:
        if _codex_auto_has_work(who):
            log(f"{who} 깨움: 명시 대기 티켓 있음")
            return 0
        if args.explain:
            log(f"{who} 건너뜀: 명시 대기 티켓 없음 또는 가드/한도 대기")
        return 1

    if args.report:
        rep = quota_report()
        save_report(rep)
        for w in rep["order"]:
            r = rep["workers"][w]
            left = f" (리셋 {r['reset_in_hours']}h 후)" if r["reset_in_hours"] else ""
            print(f"{r['rank']}. {w}: 남은 양 {r['state']} · 점수 {r['score']}{left}")
        return 0

    rest = human_rest(who)  # 261217-142: 휴먼 중에는 되살리기 포함해 깨우지 않는다
    if rest:
        log(f"{who} 건너뜀: 의도한 휴식({rest})")
        return 1
    # 2026-12-19 공장점검: 한도 소진 판정을 '되살리기'보다 먼저 한다.
    #   예전 순서는 진행중에 멈춘 티켓이 하나라도 있으면 매 tick 워커를 깨웠는데,
    #   한도가 0이면 깨워도 100% 실패한다(2026-12-19 gemini_2 계정 93시간 소진).
    #   그 결과 10분마다 헛깨우기·실패 기록만 쌓였다.
    exhausted, low = quota_state(who)
    stale = stale_in_progress(who)
    if exhausted:
        if who == "gemini_auto" and _any_codex_auto_has_work():
            log("gemini_auto 한도 소진이나 codex_auto 명시 대기 티켓 있어 깨움")
            return 0
        note = f", 멈춘 티켓 {stale}건은 사람이 처리 필요" if stale else ""
        log(f"{who} 건너뜀: 한도 소진(리셋 전){note}")
        return 1
    if stale:
        log(f"{who} 깨움: 진행중에 멈춘 티켓 {stale}건(되살리기 필요)")
        return 0

    cache = _load_cache()
    mine = tickets_detail(who, cache)
    _save_cache(cache)
    n = len(mine)
    if n == 0:
        if who == "gemini_auto" and _any_codex_auto_has_work():
            log("gemini_auto 티켓 없으나 codex_auto 명시 대기 티켓 있어 깨움")
            return 0
        if args.explain:
            log(f"{who} 건너뜀: 내 티켓 없음")
        return 1

    # 남은 양 표를 매번 갱신해 둔다(사람·에이전트가 바로 볼 수 있게).
    rep = quota_report()
    save_report(rep)
    me = rep["workers"].get(who) or rep["workers"].get("gemini") or {"ok": True}
    light_only = [t for t in mine if is_light(t)]

    if me["score"] == SCORE_EMPTY:
        log(f"{who} 건너뜀: 남은 양 0% (리셋까지 {me['reset_in_hours']}h) — 쉼")
        return 1

    # 남은 양이 더 많은 동료가 방금 깨어 일하고 있으면 이번 tick 은 그쪽에 양보한다.
    state = {}
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    last_wake = state.get("last_wake") or {}
    now_ts = time.time()
    for peer in rep["order"]:
        if peer == who:
            continue
        pm = rep["workers"][peer]
        if pm["score"] <= me["score"]:
            continue
        if not tickets_detail(peer, cache):
            continue
        woke = float(last_wake.get(peer) or 0)
        if now_ts - woke < PEER_GRACE:
            log(f"{who} 양보: 남은 양 더 많은 {peer}({pm['state']})가 방금 깨어 일하는 중")
            return 1
        break

    if me["score"] == SCORE_LOW:
        # 남은 양이 적으면 가벼운 일(작음)만 맡는다.
        if not light_only:
            log(f"{who} 건너뜀: 남은 양 적음 — 가벼운(작음) 티켓 없음(내 티켓 {n}건)")
            return 1
        tick = bump_tick(who)
        if tick % THROTTLE_EVERY != 0:
            log(f"{who} 건너뜀: 남은 양 적음, {tick}번째 tick({THROTTLE_EVERY}번에 1번)")
            return 1
        log(f"{who} 깨움: 가벼운 티켓 {len(light_only)}건만, 남은 양 적어 스로틀 통과({tick})")
        return 0

    log(f"{who} 깨움: 내 티켓 {n}건, 남은 양 {me['state']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
