#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""alarmed_bridge.py — 경보기 달린 호환 다리 표준 래퍼 (0원 · 순수 파이썬 표준 라이브러리)

옛 입구를 갑자기 지우면 어디선가 깨지므로, 모든 구→신 이관을 4단 표준으로 묶는다.
  1) 04 의존지도 역참조 확인                       (사람/다른 도구가 확인)
  2) 호출자 1줄 기록 다리  ← 이 파일이 담당
  3) 0건 기간(zero_hit_days >= N, 기본 7일) 확인  ← 이 파일이 담당
  4) 03 반례지도 금지 패턴 1줄 자동 초안          ← 이 파일이 담당

쓰는 법 (라이브러리):
    from alarmed_bridge import wrap
    legacy_lookup = wrap("legacy_lookup", new_lookup, bridge_id="legacy_lookup_v1")

  - 래퍼를 부를 때마다 호출자(file:line)·시각·bridge_id 를
    state/alarmed_bridge_hits.jsonl 에 정확히 1줄 append 한다.
  - 기록은 new_fn 을 부르기 **전에** 남긴다. new_fn 이 예외를 내도 흔적은 남고,
    기록(경보기) 쪽에서 무슨 일이 나도 그 예외를 삼켜 new_fn 은 원래대로 실행된다.
  - 다리 등록 정보(등록 시각·옛/새 이름)는 state/alarmed_bridge_registry.json 1장에
    원자적으로 적는다. 등록 시각이 '0건 관찰 시작 시각'이 된다.

쓰는 법 (명령줄):
    python3 alarmed_bridge.py status                    # 다리별 한눈 상태
    python3 alarmed_bridge.py report --zero-days 7      # 판정 보고 + 03 반례지도 초안
    python3 alarmed_bridge.py report --zero-days 7 --json
    python3 alarmed_bridge.py register --bridge-id B --old-name old --new-name new
    python3 alarmed_bridge.py selftest                  # 격리 자체 시험(--selftest 동일)
    python3 alarmed_bridge.py --version

판정:
  - SAFE_TO_DELETE : zero_hit_days >= N 이고 관찰 기간도 N일 이상
                     → "이제 지워도 안전한 다리" + 03 반례지도 금지 패턴 1줄 초안 생성.
  - ACTIVE         : 최근 N일 안에 호출이 있음 → 아직 지우면 안 됨.
  - WATCHING       : 호출은 없지만 아직 N일을 못 채움 → 더 지켜보기.
  - HOLD / UNKNOWN : 기록·등록 파일이 깨졌거나 근거가 없어 판정 보류.

원칙: delete=0 (아무 파일도 지우지 않음) · 새 데몬/타이머/DB 0 · LLM 호출 0회.
롤백: ALARMED_BRIDGE_V1=0 → 아무 파일도 읽지/쓰지 않고 새 함수로 그대로 통과(출력 없음).
      (명령줄 status/report 는 '꺼짐' 한 줄만 출력, rc 0.)
상태 폴더 기본값: ~/.hermes/state  (환경변수 ALARMED_BRIDGE_STATE_DIR 또는 --state-dir 로 변경)
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import inspect
import io
import json
import os
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:  # POSIX 전용 파일 잠금(없으면 잠금 없이 append)
    import fcntl  # type: ignore
except Exception:  # pragma: no cover
    fcntl = None  # type: ignore

VERSION = "1.1.0"
ENV_FLAG = "ALARMED_BRIDGE_V1"
STATE_DIR_ENV = "ALARMED_BRIDGE_STATE_DIR"
KST = timezone(timedelta(hours=9))

HITS_FILENAME = "alarmed_bridge_hits.jsonl"
REGISTRY_FILENAME = "alarmed_bridge_registry.json"
DEFAULT_ZERO_DAYS = 7

STATUS_SAFE = "SAFE_TO_DELETE"
STATUS_ACTIVE = "ACTIVE"
STATUS_WATCHING = "WATCHING"
STATUS_HOLD = "HOLD"
STATUS_UNKNOWN = "UNKNOWN"

SAFE_PHRASE = "이제 지워도 안전한 다리"

_STATUS_ORDER = {
    STATUS_SAFE: 0,
    STATUS_ACTIVE: 1,
    STATUS_WATCHING: 2,
    STATUS_HOLD: 3,
    STATUS_UNKNOWN: 4,
}


# ---------------------------------------------------------------------------
# 기본 도우미
# ---------------------------------------------------------------------------

def _is_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    """롤백 스위치. ALARMED_BRIDGE_V1=0 이면 꺼짐."""
    src = os.environ if env is None else env
    return str(src.get(ENV_FLAG, "1")).strip() != "0"


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def _iso_kst(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST).isoformat(timespec="milliseconds")


def _kst_hm(dt: Optional[datetime]) -> str:
    if dt is None:
        return "-"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST).strftime("%Y-%m-%d %H:%M")


def _kst_hm_from_iso(iso_text: Optional[str]) -> str:
    if not iso_text:
        return "-"
    dt = _parse_iso(iso_text)
    return _kst_hm(dt) if dt else "-"


def _parse_iso(value: Any) -> Optional[datetime]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        if text.endswith("Z") or text.endswith("z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    except Exception:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def _parse_since(value: str) -> Optional[datetime]:
    """--since 값: 날짜만(YYYY-MM-DD)이면 한국 시각 0시로 본다."""
    text = str(value or "").strip()
    if not text:
        return None
    parsed = _parse_iso(text)
    if parsed is not None:
        return parsed
    try:
        d = datetime.strptime(text[:10], "%Y-%m-%d")
    except Exception:
        return None
    return d.replace(tzinfo=KST).astimezone(timezone.utc)


def default_state_dir() -> Path:
    env = os.environ.get(STATE_DIR_ENV, "").strip()
    if env:
        return Path(env).expanduser()
    hermes_home = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
    return hermes_home / "state"


def resolve_paths(state_dir: Optional[Path] = None) -> Tuple[Path, Path, Path]:
    sd = Path(state_dir).expanduser() if state_dir is not None else default_state_dir()
    return sd, sd / HITS_FILENAME, sd / REGISTRY_FILENAME


def _capture_caller(depth: int = 2) -> Tuple[str, str, int, str]:
    """호출자 정보 -> (파일이름:줄, 전체경로, 줄번호, 함수이름). 실패해도 예외 없음."""
    try:
        frame = sys._getframe(depth)
        filename = str(frame.f_code.co_filename or "")
        lineno = int(frame.f_lineno or 0)
        func = str(frame.f_code.co_name or "")
        base = os.path.basename(filename) or filename or "unknown"
        return "%s:%d" % (base, lineno), filename, lineno, func
    except Exception:
        return "unknown:0", "", 0, ""


def _append_jsonl(log_path: Path, record: Dict[str, Any]) -> bool:
    """JSONL 1줄 append. 무슨 일이 나도 예외를 밖으로 던지지 않는다."""
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        data = line.encode("utf-8")
        fd = os.open(str(log_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            if fcntl is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                except Exception:
                    pass
            os.write(fd, data)
            try:
                os.fsync(fd)
            except Exception:
                pass
        finally:
            if fcntl is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except Exception:
                    pass
            try:
                os.close(fd)
            except Exception:
                pass
        return True
    except Exception:
        return False


def _load_registry(reg_path: Path) -> Tuple[Dict[str, Dict[str, Any]], int]:
    """등록 파일 읽기 -> (다리 사전, 깨짐 여부). 파일이 없으면 ({}, 0)."""
    if not reg_path.exists():
        return {}, 0
    try:
        raw = reg_path.read_text(encoding="utf-8")
    except Exception:
        return {}, 1
    if not raw.strip():
        return {}, 0
    try:
        data = json.loads(raw)
    except Exception:
        return {}, 1
    if not isinstance(data, dict):
        return {}, 1
    bridges = data.get("bridges")
    if not isinstance(bridges, dict):
        return {}, 1
    clean: Dict[str, Dict[str, Any]] = {}
    for key, val in bridges.items():
        if isinstance(key, str) and isinstance(val, dict):
            clean[key] = val
    return clean, 0


def register_bridge(
    bridge_id: str,
    old_name: str,
    new_name: str = "",
    *,
    state_dir: Optional[Path] = None,
    replacement: str = "",
    now: Optional[datetime] = None,
) -> bool:
    """다리 등록(등록 시각 = 0건 관찰 시작 시각). 이미 있으면 등록 시각은 유지하고 이름만 갱신.

    파일 잠금 아래에서 읽고-합치고-원자적으로 다시 쓴다. 실패해도 예외 없이 False.
    """
    if not _is_enabled():
        return False
    if not isinstance(bridge_id, str) or not bridge_id.strip():
        return False
    bid = bridge_id.strip()
    try:
        sd, _hits, reg_path = resolve_paths(state_dir)
        sd.mkdir(parents=True, exist_ok=True)
        now_dt = (now or _now_utc())
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=KST)
        now_utc = now_dt.astimezone(timezone.utc)

        with open(reg_path, "a+", encoding="utf-8") as fh:
            if fcntl is not None:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                except Exception:
                    pass
            try:
                fh.seek(0)
                raw = fh.read()
                if raw.strip():
                    try:
                        data = json.loads(raw)
                    except Exception:
                        data = {}
                else:
                    data = {}
                if not isinstance(data, dict):
                    data = {}
                data["version"] = 1
                bridges = data.get("bridges")
                if not isinstance(bridges, dict):
                    bridges = {}
                    data["bridges"] = bridges

                cur = bridges.get(bid)
                changed = False
                if isinstance(cur, dict) and cur.get("registered_at"):
                    if old_name and cur.get("old_name") != old_name:
                        cur["old_name"] = old_name
                        changed = True
                    if new_name and cur.get("new_name") != new_name:
                        cur["new_name"] = new_name
                        changed = True
                    if replacement and cur.get("replacement") != replacement:
                        cur["replacement"] = replacement
                        changed = True
                    if changed:
                        cur["updated_at"] = _iso_utc(now_utc)
                else:
                    bridges[bid] = {
                        "bridge_id": bid,
                        "old_name": old_name or "",
                        "new_name": new_name or "",
                        "replacement": replacement or new_name or "",
                        "registered_at": _iso_utc(now_utc),
                        "registered_at_kst": _iso_kst(now_utc),
                        "updated_at": _iso_utc(now_utc),
                    }
                    changed = True

                if changed:
                    out = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
                    fh.seek(0)
                    fh.truncate(0)
                    fh.write(out)
                    fh.flush()
                    try:
                        os.fsync(fh.fileno())
                    except Exception:
                        pass
                return True
            finally:
                if fcntl is not None:
                    try:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                    except Exception:
                        pass
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 래퍼 (경보기 달린 호환 다리)
# ---------------------------------------------------------------------------

def wrap(
    old_name: str,
    new_fn: Callable[..., Any],
    *,
    bridge_id: str,
    state_dir: Optional[Path] = None,
    replacement: str = "",
    register: bool = True,
    now: Optional[datetime] = None,
) -> Callable[..., Any]:
    """옛 입구(old_name)를 감싸 새 함수(new_fn)로 위임하는 '경보기 달린 호환 다리'를 만든다.

    - 부를 때마다 caller(file:line)·시각·bridge_id 를 hits JSONL 에 1줄 append.
    - 기록 전에 new_fn 을 실행하지 않고 기록을 먼저 남긴다(호출 시도 자체를 기록).
    - 기록·등록 어디서 무슨 예외가 나도 완전히 삼켜서, new_fn 은 원래대로 실행/반환/예외전파.
    - ALARMED_BRIDGE_V1=0 이면 기록·등록을 전부 건너뛰고 new_fn 으로만 통과(롤백).
    """
    if not isinstance(old_name, str) or not old_name.strip():
        raise ValueError("old_name must be a non-empty string")
    if not callable(new_fn):
        raise TypeError("new_fn must be callable")
    if not isinstance(bridge_id, str) or not bridge_id.strip():
        raise ValueError("bridge_id must be a non-empty string")

    old_clean = old_name.strip()
    bid = bridge_id.strip()
    new_name = str(replacement or getattr(new_fn, "__name__", "") or type(new_fn).__name__ or "canonical")
    _sd, log_path, _reg = resolve_paths(state_dir)

    if register and _is_enabled():
        try:
            register_bridge(
                bid,
                old_clean,
                new_name,
                state_dir=_sd,
                replacement=replacement or "",
                now=now,
            )
        except Exception:
            pass

    @functools.wraps(new_fn)
    def _wrapped(*args: Any, **kwargs: Any) -> Any:
        if not _is_enabled():
            return new_fn(*args, **kwargs)
        try:
            caller, caller_file, caller_line, caller_func = _capture_caller(2)
            now_dt = _now_utc()
            record = {
                "event": "hit",
                "ts": _iso_utc(now_dt),
                "ts_kst": _iso_kst(now_dt),
                "bridge_id": bid,
                "old_name": old_clean,
                "new_name": new_name,
                "caller": caller,
                "caller_file": caller_file,
                "caller_line": caller_line,
                "caller_func": caller_func,
                "pid": os.getpid(),
            }
            _append_jsonl(log_path, record)
        except Exception:
            pass
        return new_fn(*args, **kwargs)

    try:
        _wrapped.__name__ = old_clean
        _wrapped.__qualname__ = old_clean
    except Exception:
        pass
    try:
        _wrapped.__bridge_id__ = bid
        _wrapped.__old_name__ = old_clean
        _wrapped.__new_name__ = new_name
    except Exception:
        pass
    return _wrapped


# ---------------------------------------------------------------------------
# 기록 읽기 · 판정
# ---------------------------------------------------------------------------

def _scan_hits(log_path: Path, cutoff: datetime) -> Dict[str, Any]:
    """hits JSONL 1회 읽기 -> 다리별 집계. 깨진 줄은 bad_lines 로 센다."""
    out: Dict[str, Any] = {
        "exists": False,
        "read_error": False,
        "bad_lines": 0,
        "total_lines": 0,
        "bridges": {},
    }
    try:
        out["exists"] = log_path.exists()
    except Exception:
        out["exists"] = False
    if not out["exists"]:
        return out
    try:
        fh = log_path.open("r", encoding="utf-8", errors="replace")
    except Exception:
        out["read_error"] = True
        return out
    try:
        with fh:
            for raw in fh:
                s = raw.strip()
                if not s:
                    continue
                out["total_lines"] += 1
                try:
                    rec = json.loads(s)
                except Exception:
                    out["bad_lines"] += 1
                    continue
                if not isinstance(rec, dict):
                    out["bad_lines"] += 1
                    continue
                if str(rec.get("event", "hit")) in ("register", "meta"):
                    continue
                ts = _parse_iso(rec.get("ts") or rec.get("ts_utc"))
                bid = rec.get("bridge_id") or rec.get("bridge")
                if ts is None or not isinstance(bid, str) or not bid.strip():
                    out["bad_lines"] += 1
                    continue
                bid = bid.strip()
                b = out["bridges"].get(bid)
                if b is None:
                    b = {
                        "hits_total": 0,
                        "hits_recent": 0,
                        "first_hit": None,
                        "last_hit": None,
                        "old_name": "",
                        "new_name": "",
                        "last_caller": "",
                    }
                    out["bridges"][bid] = b
                b["hits_total"] += 1
                if b["first_hit"] is None or ts < b["first_hit"]:
                    b["first_hit"] = ts
                if b["last_hit"] is None or ts >= b["last_hit"]:
                    b["last_hit"] = ts
                    if rec.get("old_name"):
                        b["old_name"] = str(rec["old_name"])
                    if rec.get("new_name"):
                        b["new_name"] = str(rec["new_name"])
                    if rec.get("caller"):
                        b["last_caller"] = str(rec["caller"])
                if ts >= cutoff:
                    b["hits_recent"] += 1
    except Exception:
        out["read_error"] = True
    return out


def _build_ban_draft(
    bridge_id: str,
    old_name: str,
    new_name: str,
    zero_hit_days: float,
    threshold: int,
    now_utc: datetime,
) -> str:
    old_txt = ("`%s`" % old_name) if old_name else "(옛 입구)"
    new_txt = ("`%s`" % new_name) if (new_name and new_name != old_name) else "새 정본 입구"
    day = now_utc.astimezone(KST).strftime("%Y-%m-%d")
    return (
        "03 반례지도 금지 패턴: 옛 입구 %s 호출 금지 → 새 입구 %s 사용 "
        "(다리 %s · 0건 %.1f일 확인 · 기준 %d일 · %s 박제 후보 · delete=0)"
        % (old_txt, new_txt, bridge_id, zero_hit_days, threshold, day)
    )


def evaluate_bridges(
    state_dir: Optional[Path] = None,
    zero_days: int = DEFAULT_ZERO_DAYS,
    now: Optional[datetime] = None,
    bridge_filter: Optional[str] = None,
    since_override: Optional[datetime] = None,
    old_name_override: str = "",
    new_name_override: str = "",
) -> Dict[str, Any]:
    """모든 다리의 zero_hit_days 를 계산해 판정 결과 사전을 돌려준다(읽기 전용)."""
    if isinstance(zero_days, bool) or not isinstance(zero_days, int) or zero_days < 1:
        raise ValueError("zero_days must be an integer >= 1")

    if not _is_enabled():
        return {
            "ok": True,
            "enabled": False,
            "version": VERSION,
            "reason": "flag_off_rollback",
            "generated_at": None,
            "generated_at_kst": None,
            "threshold_days": zero_days,
            "state_dir": None,
            "hits_log": None,
            "hits_log_exists": False,
            "hits_log_bad_lines": 0,
            "registry_bad": 0,
            "summary": {
                "total": 0,
                "safe_to_delete": 0,
                "active": 0,
                "watching": 0,
                "hold": 0,
                "unknown": 0,
                "ban_drafts": 0,
            },
            "bridges": [],
            "message": "🌉 경보기 달린 호환 다리: 꺼짐 (%s=0 · 아무 파일도 읽지 않음)" % ENV_FLAG,
        }

    now_dt = now or _now_utc()
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=KST)
    now_utc = now_dt.astimezone(timezone.utc)
    cutoff = now_utc - timedelta(days=zero_days)

    sd, hits_path, reg_path = resolve_paths(state_dir)
    reg_bridges, reg_bad = _load_registry(reg_path)
    scan = _scan_hits(hits_path, cutoff)

    if since_override is not None:
        if since_override.tzinfo is None:
            since_override = since_override.replace(tzinfo=KST)
        since_override = since_override.astimezone(timezone.utc)

    if bridge_filter:
        bid = str(bridge_filter).strip()
        ids = {bid} if bid else set()
        if bid and bid not in reg_bridges and since_override is not None:
            reg_bridges = dict(reg_bridges)
            reg_bridges[bid] = {
                "bridge_id": bid,
                "old_name": old_name_override or "",
                "new_name": new_name_override or "",
                "replacement": new_name_override or "",
                "registered_at": _iso_utc(since_override),
            }
    else:
        ids = set(reg_bridges.keys()) | set(scan["bridges"].keys())

    entries: List[Dict[str, Any]] = []
    for bid in sorted(ids):
        reg = reg_bridges.get(bid) if isinstance(reg_bridges.get(bid), dict) else {}
        hr = scan["bridges"].get(bid) or {}
        reg_at = _parse_iso(reg.get("registered_at"))
        earliest_hit = hr.get("first_hit")
        last_hit = hr.get("last_hit")

        first_candidates = [x for x in (reg_at, earliest_hit) if x is not None]
        anchor_candidates = [x for x in (reg_at, last_hit) if x is not None]
        first_seen = min(first_candidates) if first_candidates else None
        anchor = max(anchor_candidates) if anchor_candidates else None

        hits_total = int(hr.get("hits_total") or 0)
        hits_recent = int(hr.get("hits_recent") or 0)
        old_name = str(reg.get("old_name") or hr.get("old_name") or "")
        new_name = str(reg.get("replacement") or reg.get("new_name") or hr.get("new_name") or "")

        zero_hit_days: Optional[float] = None
        observed_days: Optional[float] = None
        reason = ""
        message = ""
        ban_draft = ""

        if first_seen is None or anchor is None:
            status = STATUS_UNKNOWN
            reason = "no_registration_or_hits"
            message = "판정 보류 — 등록 기록도 호출 기록도 없어요"
        else:
            zero_hit_days = max(0.0, (now_utc - anchor).total_seconds() / 86400.0)
            observed_days = max(0.0, (now_utc - first_seen).total_seconds() / 86400.0)

            if hits_recent > 0:
                status = STATUS_ACTIVE
                reason = "recent_hits"
            elif reg_bad > 0:
                status = STATUS_HOLD
                reason = "corrupt_registry"
            elif scan["bad_lines"] > 0 or scan["read_error"]:
                status = STATUS_HOLD
                reason = "corrupt_or_unreadable_hits_log"
            elif zero_hit_days >= zero_days and observed_days >= zero_days:
                status = STATUS_SAFE
                reason = "zero_hits_for_threshold"
            elif zero_hit_days >= zero_days:
                status = STATUS_WATCHING
                reason = "observation_window_short"
            else:
                status = STATUS_WATCHING
                reason = "zero_hit_days_below_threshold"

            if status == STATUS_SAFE:
                message = "%s — 0건 %.1f일째 (기준 %d일 충족)" % (SAFE_PHRASE, zero_hit_days, zero_days)
                ban_draft = _build_ban_draft(bid, old_name, new_name, zero_hit_days, zero_days, now_utc)
            elif status == STATUS_ACTIVE:
                message = "지금도 불리고 있음 — 최근 %d일 %d건 · 마지막 호출 %s (%.1f일 전)" % (
                    zero_days, hits_recent, _kst_hm(last_hit), zero_hit_days)
            elif status == STATUS_WATCHING:
                remaining = max(0.0, zero_days - zero_hit_days)
                if reason == "observation_window_short":
                    message = "아직 관찰 중 — 관찰 기간 %.1f일 / 기준 %d일 (%.1f일 더 지켜보기)" % (
                        observed_days, zero_days, remaining)
                else:
                    message = "아직 관찰 중 — 0건 %.1f일째 · 기준 %d일까지 %.1f일 더 지켜보기" % (
                        zero_hit_days, zero_days, remaining)
            elif status == STATUS_HOLD:
                if reason == "corrupt_registry":
                    message = "판정 보류 — 다리 등록 파일이 깨져 있어요"
                else:
                    message = "판정 보류 — 호출 기록에 깨진 줄 %d개가 있어요" % scan["bad_lines"]

        entries.append({
            "bridge_id": bid,
            "old_name": old_name,
            "new_name": new_name,
            "registered_at": _iso_utc(reg_at) if reg_at else None,
            "registered_at_kst": _iso_kst(reg_at) if reg_at else None,
            "first_seen_kst": _iso_kst(first_seen) if first_seen else None,
            "last_hit_at": _iso_utc(last_hit) if last_hit else None,
            "last_hit_kst": _iso_kst(last_hit) if last_hit else None,
            "last_caller": str(hr.get("last_caller") or ""),
            "hits_total": hits_total,
            "hits_recent": hits_recent,
            "zero_hit_days": round(zero_hit_days, 2) if zero_hit_days is not None else None,
            "observed_days": round(observed_days, 2) if observed_days is not None else None,
            "threshold_days": zero_days,
            "status": status,
            "safe_to_delete": status == STATUS_SAFE,
            "delete_allowed": False,
            "reason": reason,
            "message": message,
            "ban_draft": ban_draft,
        })

    entries.sort(key=lambda e: (_STATUS_ORDER.get(str(e.get("status")), 9), str(e.get("bridge_id"))))

    def _count(st: str) -> int:
        return sum(1 for e in entries if e.get("status") == st)

    summary = {
        "total": len(entries),
        "safe_to_delete": _count(STATUS_SAFE),
        "active": _count(STATUS_ACTIVE),
        "watching": _count(STATUS_WATCHING),
        "hold": _count(STATUS_HOLD),
        "unknown": _count(STATUS_UNKNOWN),
        "ban_drafts": sum(1 for e in entries if e.get("ban_draft")),
    }

    return {
        "ok": True,
        "enabled": True,
        "version": VERSION,
        "generated_at": _iso_utc(now_utc),
        "generated_at_kst": _iso_kst(now_utc),
        "threshold_days": zero_days,
        "state_dir": str(sd),
        "hits_log": str(hits_path),
        "hits_log_exists": bool(scan.get("exists")),
        "hits_log_bad_lines": int(scan.get("bad_lines") or 0),
        "registry_bad": int(reg_bad),
        "summary": summary,
        "bridges": entries,
    }


# ---------------------------------------------------------------------------
# 글 출력 (자연스러운 한글 · 영문 코드는 식별자만)
# ---------------------------------------------------------------------------

def _bridge_title(e: Dict[str, Any]) -> str:
    old_name = e.get("old_name") or "?"
    new_name = e.get("new_name") or "정본 입구"
    return "[%s] 옛 입구 `%s` → 새 입구 `%s`" % (e.get("bridge_id", "?"), old_name, new_name)


def _report_line_for_safe(e: Dict[str, Any], threshold: int) -> List[str]:
    last_txt = "마지막 호출 " + _kst_hm_from_iso(e.get("last_hit_kst")) if e.get("last_hit_kst") else "호출된 적 없음"
    reg_txt = _kst_hm_from_iso(e.get("registered_at_kst")) if e.get("registered_at_kst") else "등록 시각 모름"
    days = e.get("zero_hit_days")
    days_txt = ("%.1f" % days) if isinstance(days, (int, float)) else "?"
    return [
        "  • " + _bridge_title(e),
        "    · %s · 등록 %s · 0건 %s일째 (기준 %d일 충족) · %s" % (last_txt, reg_txt, days_txt, threshold, SAFE_PHRASE),
        "    ↳ 초안: " + str(e.get("ban_draft") or ""),
    ]


def format_report(result: Dict[str, Any]) -> str:
    if not result.get("enabled", True):
        return str(result.get("message") or ("🌉 경보기 달린 호환 다리: 꺼짐 (%s=0)" % ENV_FLAG))

    threshold = int(result.get("threshold_days") or DEFAULT_ZERO_DAYS)
    gen_txt = _kst_hm_from_iso(result.get("generated_at_kst") or result.get("generated_at"))
    lines: List[str] = [
        "🌉 경보기 달린 호환 다리 보고 — %s KST · 기준 0건 %d일" % (gen_txt, threshold),
    ]
    if result.get("registry_bad"):
        lines.append("알림: 다리 등록 파일이 깨져 일부 판정을 보류했어요.")
    if result.get("hits_log_bad_lines"):
        lines.append("알림: 호출 기록에 깨진 줄 %d개가 있어 일부 판정을 보류했어요." % int(result["hits_log_bad_lines"]))

    entries = result.get("bridges") or []
    if not entries:
        lines.append("")
        lines.append("아직 등록된 호환 다리가 없어요. `wrap(옛 입구 이름, 새 함수, bridge_id=...)`로 다리를 만들면 여기에 나타나요.")
        lines.append("(이 도구는 아무것도 지우지 않아요 · delete=0)")
        return "\n".join(lines)

    safe = [e for e in entries if e.get("status") == STATUS_SAFE]
    active = [e for e in entries if e.get("status") == STATUS_ACTIVE]
    watching = [e for e in entries if e.get("status") == STATUS_WATCHING]
    hold = [e for e in entries if e.get("status") == STATUS_HOLD]
    unknown = [e for e in entries if e.get("status") == STATUS_UNKNOWN]

    lines.append("")
    lines.append("✅ %s %d개" % (SAFE_PHRASE, len(safe)))
    if safe:
        for e in safe:
            lines.extend(_report_line_for_safe(e, threshold))
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("⚠️ 지금도 불리고 있는 다리 %d개" % len(active))
    if active:
        for e in active:
            lines.append("  • " + _bridge_title(e))
            lines.append("    · %s · 전체 %d건" % (e.get("message", ""), int(e.get("hits_total") or 0)))
    else:
        lines.append("  (없음)")

    lines.append("")
    lines.append("⏳ 아직 관찰 중인 다리 %d개" % len(watching))
    if watching:
        for e in watching:
            lines.append("  • " + _bridge_title(e))
            lines.append("    · " + str(e.get("message") or ""))
    else:
        lines.append("  (없음)")

    other = hold + unknown
    if other:
        lines.append("")
        lines.append("❔ 판정 보류 %d개" % len(other))
        for e in other:
            lines.append("  • " + _bridge_title(e))
            lines.append("    · " + str(e.get("message") or ""))

    s = result.get("summary") or {}
    lines.append("")
    lines.append("합계: 전체 %d · %s %d · 불림 %d · 관찰 중 %d · 보류 %d" % (
        int(s.get("total") or 0), SAFE_PHRASE, int(s.get("safe_to_delete") or 0),
        int(s.get("active") or 0), int(s.get("watching") or 0),
        int(s.get("hold") or 0) + int(s.get("unknown") or 0)))
    lines.append("※ 이 도구는 아무 파일도 지우지 않아요(delete=0). 안전 판정이 나온 다리도 삭제는 사람이 한 번 더 보고 결정하세요.")
    return "\n".join(lines)


def format_status(result: Dict[str, Any]) -> str:
    if not result.get("enabled", True):
        return str(result.get("message") or ("🌉 경보기 달린 호환 다리: 꺼짐 (%s=0)" % ENV_FLAG))

    threshold = int(result.get("threshold_days") or DEFAULT_ZERO_DAYS)
    gen_txt = _kst_hm_from_iso(result.get("generated_at_kst") or result.get("generated_at"))
    lines: List[str] = [
        "🌉 경보기 달린 호환 다리 상태 — %s KST · 기준 0건 %d일" % (gen_txt, threshold),
    ]
    entries = result.get("bridges") or []
    if not entries:
        lines.append("아직 등록된 호환 다리가 없어요.")
        return "\n".join(lines)

    tag = {
        STATUS_SAFE: "✅ 안전",
        STATUS_ACTIVE: "⚠️ 불림",
        STATUS_WATCHING: "⏳ 관찰 중",
        STATUS_HOLD: "❔ 보류",
        STATUS_UNKNOWN: "❔ 보류",
    }
    for e in entries:
        st = str(e.get("status") or "")
        if st == STATUS_SAFE:
            days = e.get("zero_hit_days")
            days_txt = ("%.1f" % days) if isinstance(days, (int, float)) else "?"
            lines.append("• %s %s · 0건 %s일째 (기준 %d일 충족) · %s" % (
                tag.get(st, "•"), _bridge_title(e), days_txt, threshold, SAFE_PHRASE))
        else:
            lines.append("• %s %s — %s" % (tag.get(st, "•"), _bridge_title(e), e.get("message", "")))
        if st == STATUS_SAFE and e.get("ban_draft"):
            lines.append("    ↳ 초안: " + str(e["ban_draft"]))

    s = result.get("summary") or {}
    lines.append("합계: 전체 %d · 안전 %d · 불림 %d · 관찰 중 %d · 보류 %d" % (
        int(s.get("total") or 0), int(s.get("safe_to_delete") or 0), int(s.get("active") or 0),
        int(s.get("watching") or 0), int(s.get("hold") or 0) + int(s.get("unknown") or 0)))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 명령줄
# ---------------------------------------------------------------------------

def _positive_int(text: str) -> int:
    try:
        val = int(str(text).strip())
    except Exception:
        raise argparse.ArgumentTypeError("1 이상의 정수여야 해요: %r" % (text,))
    if val < 1:
        raise argparse.ArgumentTypeError("1 이상의 정수여야 해요: %r" % (text,))
    return val


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="alarmed_bridge.py",
        description="경보기 달린 호환 다리 표준 래퍼 (0원 · delete=0 · 롤백 %s=0)" % ENV_FLAG,
    )

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--state-dir", default=None, help="상태 폴더(기본: ~/.hermes/state)")
        p.add_argument("--zero-days", type=_positive_int, default=DEFAULT_ZERO_DAYS,
                       help="0건 확인 일수(기본 7)")
        p.add_argument("--bridge", default=None, help="이 다리 하나만 보기")
        p.add_argument("--since", default=None,
                       help="등록 기록이 없을 때 관찰 시작 시각(ISO8601 · --bridge 와 함께)")
        p.add_argument("--old-name", default=None, help="--since 와 함께 쓸 옛 입구 이름")
        p.add_argument("--new-name", default=None, help="--since 와 함께 쓸 새 입구 이름")
        p.add_argument("--now", default=None, help="지금 시각(ISO8601, 시험용)")
        p.add_argument("--json", action="store_true", help="기계용 JSON 출력")

    p_status = ap.add_subparsers(dest="command")
    p_s = p_status.add_parser("status", help="다리별 상태 한눈에 보기")
    add_common(p_s)
    p_r = p_status.add_parser("report", help="0건 기준 판정 보고 + 03 반례지도 초안")
    add_common(p_r)
    p_g = p_status.add_parser("register", help="다리 수동 등록(보통 wrap 이 자동 등록)")
    p_g.add_argument("--bridge-id", required=True)
    p_g.add_argument("--old-name", required=True)
    p_g.add_argument("--new-name", default="")
    p_g.add_argument("--state-dir", default=None)
    p_g.add_argument("--json", action="store_true")
    p_status.add_parser("selftest", help="격리 자체 시험 실행")
    ap.add_argument("--version", action="store_true", help="버전 출력")
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)

    if "--selftest" in args_list:
        return _selftest()
    if "--version" in args_list:
        print("alarmed_bridge %s" % VERSION)
        return 0

    ap = _build_parser()
    ns = ap.parse_args(args_list)

    if ns.command == "selftest":
        return _selftest()
    if ns.command is None:
        ap.print_help()
        return 0

    if ns.command == "register":
        if not _is_enabled():
            if ns.json:
                print(json.dumps({"ok": False, "enabled": False, "reason": "flag_off_rollback"},
                                 ensure_ascii=False))
            else:
                print("🌉 경보기 달린 호환 다리: 꺼짐 (%s=0) — 등록하지 않음" % ENV_FLAG)
            return 0
        sd = Path(ns.state_dir) if ns.state_dir else None
        ok = register_bridge(ns.bridge_id, ns.old_name, ns.new_name, state_dir=sd)
        if ns.json:
            print(json.dumps({
                "ok": bool(ok),
                "bridge_id": ns.bridge_id,
                "old_name": ns.old_name,
                "new_name": ns.new_name,
            }, ensure_ascii=False))
        else:
            if ok:
                print("등록 완료: %s (%s → %s)" % (ns.bridge_id, ns.old_name, ns.new_name or "정본"))
            else:
                print("등록 실패 — 상태 폴더에 쓸 수 없어요")
        return 0 if ok else 1

    # status / report
    now_dt: Optional[datetime] = None
    if ns.now:
        now_dt = _parse_iso(ns.now)
        if now_dt is None:
            ap.error("--now 는 시간대가 붙은 ISO8601 이어야 해요")
    since_dt: Optional[datetime] = None
    if ns.since:
        since_dt = _parse_since(ns.since)
        if since_dt is None:
            ap.error("--since 는 ISO8601(YYYY-MM-DD 포함)이어야 해요")
        if not ns.bridge:
            ap.error("--since 는 --bridge 와 함께 써야 해요")

    try:
        res = evaluate_bridges(
            state_dir=Path(ns.state_dir) if ns.state_dir else None,
            zero_days=ns.zero_days,
            now=now_dt,
            bridge_filter=ns.bridge,
            since_override=since_dt,
            old_name_override=ns.old_name or "",
            new_name_override=ns.new_name or "",
        )
    except ValueError as exc:
        print("입력 오류: %s" % exc, file=sys.stderr)
        return 2

    if ns.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(format_report(res) if ns.command == "report" else format_status(res))
    return 0


# ---------------------------------------------------------------------------
# 격리 자체 시험 (임시 폴더만 사용 · 실제 state 무수정)
# ---------------------------------------------------------------------------

def _selftest() -> int:
    passed = 0
    failed: List[str] = []

    def check(cond: Any, name: str) -> None:
        nonlocal passed
        if cond:
            passed += 1
        else:
            failed.append(name)

    prev_flag = os.environ.get(ENV_FLAG)
    prev_state_env = os.environ.get(STATE_DIR_ENV)
    os.environ.pop(ENV_FLAG, None)
    os.environ.pop(STATE_DIR_ENV, None)

    try:
        with tempfile.TemporaryDirectory(prefix="alarmed_bridge_selftest_") as td:
            tdp = Path(td)
            fixed_now = datetime(2026, 12, 28, 3, 0, 0, tzinfo=timezone.utc)  # 12:00 KST

            def new_impl(a: int, b: int = 1, *, scale: int = 1) -> int:
                return (a + b) * scale

            # ---- T1. 시그니처: wrap(old_name, new_fn, *, bridge_id) ----
            sig = inspect.signature(wrap)
            params = list(sig.parameters.values())
            check([p.name for p in params[:3]] == ["old_name", "new_fn", "bridge_id"], "sig_param_names")
            check(params[2].kind == inspect.Parameter.KEYWORD_ONLY, "sig_bridge_id_keyword_only")
            raised_te = False
            try:
                wrap("old_x", new_impl, "bid_positional")  # type: ignore[misc]
            except TypeError:
                raised_te = True
            check(raised_te, "sig_positional_bridge_rejected")

            # ---- T2. 입력 검증 ----
            for bad_old, bad_fn, bad_bid, label in (
                ("", new_impl, "b", "empty_old_name"),
                ("old", None, "b", "non_callable_new_fn"),
                ("old", new_impl, "  ", "empty_bridge_id"),
            ):
                raised = False
                try:
                    wrap(bad_old, bad_fn, bridge_id=bad_bid)  # type: ignore[arg-type]
                except (ValueError, TypeError):
                    raised = True
                check(raised, "validate_" + label)

            # ---- T3. 위임: 인자·키워드·반환값 그대로 ----
            sd1 = tdp / "s_basic"
            wrapped = wrap("legacy_add", new_impl, bridge_id="bridge-basic",
                           state_dir=sd1, now=fixed_now)
            check(wrapped(2, 3, scale=10) == 50, "delegates_args_kwargs_return")
            check(wrapped(4) == 5, "delegates_default_arg")
            check(wrapped.__name__ == "legacy_add", "wrapper_name_is_old_name")
            check(getattr(wrapped, "__wrapped__", None) is new_impl, "wrapper_wrapped_attr")
            check(getattr(wrapped, "__bridge_id__", "") == "bridge-basic", "wrapper_bridge_id_attr")

            # ---- T4. 호출 기록 1줄 · 내용 · 호출자(file:line) 정확 포착 ----
            hits_path = sd1 / HITS_FILENAME
            lines = [x for x in hits_path.read_text(encoding="utf-8").splitlines() if x.strip()]
            check(len(lines) == 2, "hit_line_exactly_once_per_call")
            rec = json.loads(lines[0])
            check(rec.get("bridge_id") == "bridge-basic", "hit_bridge_id_recorded")
            check(rec.get("old_name") == "legacy_add" and rec.get("new_name") == "new_impl", "hit_names_recorded")
            check(rec.get("event") == "hit", "hit_event_field")
            ts_parsed = _parse_iso(rec.get("ts"))
            check(ts_parsed is not None and ts_parsed.tzinfo is not None, "hit_ts_has_timezone")
            check(abs((_now_utc() - ts_parsed).total_seconds()) < 120, "hit_ts_is_call_time")
            ts_kst_parsed = _parse_iso(rec.get("ts_kst"))
            check(ts_kst_parsed is not None and rec.get("ts_kst", "").endswith("+09:00") and
                  abs((ts_kst_parsed - ts_parsed).total_seconds()) < 0.001, "hit_ts_kst_matches_utc")
            check(str(rec.get("caller", "")).startswith("alarmed_bridge.py:"), "hit_caller_file_line")
            check(isinstance(rec.get("caller_line"), int) and rec["caller_line"] > 0, "hit_caller_line_int")
            check(str(rec.get("caller_file", "")).endswith("alarmed_bridge.py"), "hit_caller_full_path")
            check(rec.get("caller_func") == "_selftest", "hit_caller_func")

            # 정확한 줄번호 포착: 다음 줄에서 부르고 기대 줄번호를 미리 잡는다
            w_line = wrap("legacy_line", lambda v: v + 1, bridge_id="bridge-line",
                          state_dir=sd1, now=fixed_now)
            expected_line = inspect.currentframe().f_lineno + 1
            got = w_line(1)
            check(got == 2, "line_wrapper_delegates")
            last_rec = json.loads([x for x in (sd1 / HITS_FILENAME).read_text(encoding="utf-8").splitlines() if x.strip()][-1])
            check(last_rec.get("caller") == "alarmed_bridge.py:%d" % expected_line, "caller_exact_file_line")

            # 다른 함수에서 부르면 그 함수 이름이 caller_func 로
            def _caller_helper() -> int:
                return w_line(10)

            check(_caller_helper() == 11, "helper_delegates")
            helper_rec = json.loads([x for x in (sd1 / HITS_FILENAME).read_text(encoding="utf-8").splitlines() if x.strip()][-1])
            check(helper_rec.get("caller_func") == "_caller_helper", "caller_other_function_name")
            check(str(helper_rec.get("caller", "")).startswith("alarmed_bridge.py:"), "caller_other_function_line")

            # ---- T5. new_fn 예외: 그대로 전파 + 호출 기록은 남음 ----
            class BoomError(RuntimeError):
                pass

            def boom() -> None:
                raise BoomError("boom-42")

            sd_boom = tdp / "s_boom"
            w_boom = wrap("legacy_boom", boom, bridge_id="bridge-boom",
                          state_dir=sd_boom, now=fixed_now)
            caught = None
            try:
                w_boom()
            except BoomError as exc:
                caught = exc
            check(isinstance(caught, BoomError) and str(caught) == "boom-42", "new_fn_exception_propagates")
            boom_lines = [x for x in (sd_boom / HITS_FILENAME).read_text(encoding="utf-8").splitlines() if x.strip()]
            check(len(boom_lines) == 1 and json.loads(boom_lines[0])["bridge_id"] == "bridge-boom",
                  "hit_logged_even_when_new_fn_raises")

            # ---- T6. 경보기 예외 격리 1: 기록 파일 자리에 폴더가 있어 열기 실패 ----
            sd_badlog = tdp / "s_badlog"
            (sd_badlog / HITS_FILENAME).mkdir(parents=True)
            w_badlog = wrap("legacy_badlog", new_impl, bridge_id="bridge-badlog",
                            state_dir=sd_badlog, now=fixed_now)
            check(w_badlog(1, 2) == 3, "alarm_log_failure_isolated_return")
            check(os.path.isdir(str(sd_badlog / HITS_FILENAME)), "badlog_dir_untouched")

            # ---- T7. 경보기 예외 격리 2: 기록 함수가 예외를 던져도 new_fn 정상 ----
            orig_append = globals()["_append_jsonl"]
            orig_now = globals()["_now_utc"]
            try:
                def _append_raises(*_a: Any, **_k: Any) -> bool:
                    raise RuntimeError("alarm-down")

                globals()["_append_jsonl"] = _append_raises
                w_iso = wrap("legacy_iso", new_impl, bridge_id="bridge-iso",
                             state_dir=tdp / "s_iso", now=fixed_now)
                check(w_iso(3, 4) == 7, "append_exception_isolated")

                def _now_raises() -> datetime:
                    raise RuntimeError("clock-down")

                globals()["_now_utc"] = _now_raises
                check(w_iso(5, 6) == 11, "now_exception_isolated")
                check(wrapped(1) == 2, "other_wrapper_still_ok_under_alarm_failure")
            finally:
                globals()["_append_jsonl"] = orig_append
                globals()["_now_utc"] = orig_now

            # 기록 파일 자리에 폴더 → hit 0줄로 집계(깨진 줄 아님)
            res_badlog = evaluate_bridges(sd_badlog, zero_days=7, now=fixed_now)
            check(res_badlog["ok"] is True and len(res_badlog["bridges"]) == 1, "badlog_eval_no_crash")

            # 등록 파일 자리에 폴더 → wrap 자체는 안 죽고 호출도 정상
            sd_badreg = tdp / "s_badreg_dir"
            (sd_badreg / REGISTRY_FILENAME).mkdir(parents=True)
            w_badreg = wrap("legacy_badreg", new_impl, bridge_id="bridge-badreg",
                            state_dir=sd_badreg, now=fixed_now)
            check(w_badreg(2, 2) == 4, "registry_write_failure_isolated")

            # ---- T8. 롤백 ALARMED_BRIDGE_V1=0 ----
            before_lines = len([x for x in hits_path.read_text(encoding="utf-8").splitlines() if x.strip()])
            os.environ[ENV_FLAG] = "0"
            check(wrapped(7, 8) == 15, "rollback_delegates")
            after_lines = len([x for x in hits_path.read_text(encoding="utf-8").splitlines() if x.strip()])
            check(before_lines == after_lines, "rollback_skips_hit_log")

            sd_off = tdp / "s_off"
            w_off = wrap("legacy_off", new_impl, bridge_id="bridge-off",
                         state_dir=sd_off, now=fixed_now)
            check(w_off(1) == 2, "rollback_wrap_delegates")
            check(not (sd_off / REGISTRY_FILENAME).exists(), "rollback_wrap_no_registry_file")
            check(not (sd_off / HITS_FILENAME).exists(), "rollback_wrap_no_hits_file")

            ghost = tdp / "s_ghost_never_created"
            res_off = evaluate_bridges(ghost, zero_days=7, now=fixed_now)
            check(res_off.get("enabled") is False, "rollback_eval_disabled")
            check(res_off.get("bridges") == [], "rollback_eval_no_bridges")
            check("꺼짐" in format_report(res_off), "rollback_report_says_off")
            check("꺼짐" in format_status(res_off), "rollback_status_says_off")
            check(not ghost.exists(), "rollback_never_creates_dir")
            os.environ.pop(ENV_FLAG, None)

            # ---- T9. 등록: 첫 시각 유지 · 이름 갱신 · 원자적 1파일 ----
            sd_reg = tdp / "s_reg"
            t1 = datetime(2026, 12, 1, 0, 0, 0, tzinfo=timezone.utc)
            t2 = t1 + timedelta(days=5)
            ok1 = register_bridge("bridge-idem", "old_a", "new_a", state_dir=sd_reg, now=t1)
            ok2 = register_bridge("bridge-idem", "old_renamed", "new_a", state_dir=sd_reg, now=t2)
            reg_data = json.loads((sd_reg / REGISTRY_FILENAME).read_text(encoding="utf-8"))
            reg_item = reg_data["bridges"]["bridge-idem"]
            check(ok1 and ok2, "register_returns_true")
            check(reg_item["registered_at"].startswith("2026-12-01T00:00:00"), "register_keeps_first_time")
            check(reg_item["old_name"] == "old_renamed", "register_updates_name")
            check(reg_item["registered_at_kst"].startswith("2026-12-01T09:00:00"), "register_kst_stamp")
            check(len(reg_data["bridges"]) == 1, "register_single_entry")

            # wrap 재호출(모듈 재적재 흉내) → 등록 시각 안 바뀜 · 항목 1개
            w_reg2 = wrap("old_a", new_impl, bridge_id="bridge-idem", state_dir=sd_reg, now=t2)
            reg_after = json.loads((sd_reg / REGISTRY_FILENAME).read_text(encoding="utf-8"))["bridges"]
            check(len(reg_after) == 1 and reg_after["bridge-idem"]["registered_at"].startswith("2026-12-01T00:00:00"),
                  "rewrap_keeps_registered_at")
            check(callable(w_reg2), "rewrap_callable")

            # ---- T10. zero_hit_days 판정 (픽스처: 등록 + 호출 기록) ----
            sd_fix = tdp / "s_fixture"
            sd_fix.mkdir()

            def _ago(days: float) -> datetime:
                return fixed_now - timedelta(days=days)

            fixture_reg = {
                "version": 1,
                "bridges": {
                    "b_safe_never": {"bridge_id": "b_safe_never", "old_name": "old_never",
                                     "new_name": "new_never", "registered_at": _iso_utc(_ago(10))},
                    "b_safe_oldhit": {"bridge_id": "b_safe_oldhit", "old_name": "old_oldhit",
                                      "new_name": "new_oldhit", "registered_at": _iso_utc(_ago(30))},
                    "b_active": {"bridge_id": "b_active", "old_name": "old_active",
                                 "new_name": "new_active", "registered_at": _iso_utc(_ago(30))},
                    "b_watch": {"bridge_id": "b_watch", "old_name": "old_watch",
                                "new_name": "new_watch", "registered_at": _iso_utc(_ago(1))},
                    "b_edge_safe": {"bridge_id": "b_edge_safe", "old_name": "old_edge_safe",
                                    "new_name": "new_edge_safe",
                                    "registered_at": _iso_utc(fixed_now - timedelta(days=7, minutes=1))},
                    "b_edge_watch": {"bridge_id": "b_edge_watch", "old_name": "old_edge_watch",
                                     "new_name": "new_edge_watch",
                                     "registered_at": _iso_utc(fixed_now - timedelta(days=7) + timedelta(hours=1))},
                },
            }
            (sd_fix / REGISTRY_FILENAME).write_text(json.dumps(fixture_reg, ensure_ascii=False), encoding="utf-8")

            def _hit_line(ts_dt: datetime, bid: str, old: str = "old", new: str = "new") -> str:
                return json.dumps({
                    "event": "hit",
                    "ts": _iso_utc(ts_dt),
                    "ts_kst": _iso_kst(ts_dt),
                    "bridge_id": bid,
                    "old_name": old,
                    "new_name": new,
                    "caller": "caller_fixture.py:7",
                }, ensure_ascii=False)

            hit_lines = [
                _hit_line(_ago(8), "b_safe_oldhit", "old_oldhit", "new_oldhit"),
                _hit_line(_ago(2), "b_active", "old_active", "new_active"),
                _hit_line(_ago(1.0 / 24.0), "b_active", "old_active", "new_active"),
                # 예전 형식(별칭 키: bridge / ts_utc, 등록 없는 다리)
                json.dumps({"ts_utc": _iso_utc(_ago(9)), "bridge": "b_legacy",
                            "old_name": "old_legacy", "new_name": "new_legacy",
                            "caller": "legacy.py:3"}, ensure_ascii=False),
            ]
            (sd_fix / HITS_FILENAME).write_text("\n".join(hit_lines) + "\n", encoding="utf-8")

            res7 = evaluate_bridges(sd_fix, zero_days=7, now=fixed_now)
            by_id = {e["bridge_id"]: e for e in res7["bridges"]}

            check(by_id["b_safe_never"]["status"] == STATUS_SAFE, "never_called_10d_safe")
            check(by_id["b_safe_never"]["hits_total"] == 0 and by_id["b_safe_never"]["safe_to_delete"] is True,
                  "safe_never_zero_hits")
            check(abs(float(by_id["b_safe_never"]["zero_hit_days"]) - 10.0) < 0.01, "safe_never_zero_days_10")
            check(SAFE_PHRASE in by_id["b_safe_never"]["message"], "safe_message_has_phrase")
            check(by_id["b_safe_never"]["delete_allowed"] is False, "safe_delete_allowed_false")
            draft = by_id["b_safe_never"]["ban_draft"]
            check("03 반례지도 금지 패턴" in draft and "\n" not in draft, "ban_draft_one_line")
            check("b_safe_never" in draft and "old_never" in draft and "new_never" in draft, "ban_draft_contents")

            check(by_id["b_safe_oldhit"]["status"] == STATUS_SAFE, "old_hit_8d_safe")
            check(by_id["b_safe_oldhit"]["hits_total"] == 1 and by_id["b_safe_oldhit"]["hits_recent"] == 0,
                  "old_hit_counts")
            check(abs(float(by_id["b_safe_oldhit"]["zero_hit_days"]) - 8.0) < 0.01, "old_hit_zero_days_8")

            check(by_id["b_active"]["status"] == STATUS_ACTIVE, "recent_hit_active")
            check(by_id["b_active"]["hits_total"] == 2 and by_id["b_active"]["hits_recent"] == 2,
                  "active_hit_counts")
            check(by_id["b_active"]["safe_to_delete"] is False and by_id["b_active"]["ban_draft"] == "",
                  "active_not_safe_no_draft")
            check("지금도 불리고 있음" in by_id["b_active"]["message"], "active_message")

            check(by_id["b_watch"]["status"] == STATUS_WATCHING, "fresh_1d_watching")
            check(abs(float(by_id["b_watch"]["zero_hit_days"]) - 1.0) < 0.01, "watch_zero_days_1")

            check(by_id["b_edge_safe"]["status"] == STATUS_SAFE, "boundary_7d_minus_1m_safe")
            check(by_id["b_edge_watch"]["status"] == STATUS_WATCHING, "boundary_6d23h_watching")

            check(by_id["b_legacy"]["status"] == STATUS_SAFE, "legacy_alias_unregistered_safe")
            check(by_id["b_legacy"]["hits_total"] == 1 and by_id["b_legacy"]["old_name"] == "old_legacy",
                  "legacy_alias_parsed")

            check(res7["summary"]["total"] == 7, "summary_total_7")
            check(res7["summary"]["safe_to_delete"] == 4, "summary_safe_4")
            check(res7["summary"]["active"] == 1, "summary_active_1")
            check(res7["summary"]["watching"] == 2, "summary_watching_2")
            check(res7["summary"]["ban_drafts"] == 4, "summary_ban_drafts_4")
            # 정렬: 안전이 먼저
            check(res7["bridges"][0]["status"] == STATUS_SAFE, "sorted_safe_first")

            # ---- T11. 기준 일수(--zero-days N)를 바꾸면 판정이 바뀐다 ----
            res5 = evaluate_bridges(sd_fix, zero_days=5, now=fixed_now)
            by5 = {e["bridge_id"]: e for e in res5["bridges"]}
            check(by5["b_edge_watch"]["status"] == STATUS_SAFE, "threshold_5_edge_watch_safe")
            check(by5["b_watch"]["status"] == STATUS_WATCHING, "threshold_5_watch_still_watching")
            check(by5["b_active"]["status"] == STATUS_ACTIVE, "threshold_5_active_still_active")

            res12 = evaluate_bridges(sd_fix, zero_days=12, now=fixed_now)
            by12 = {e["bridge_id"]: e for e in res12["bridges"]}
            check(by12["b_safe_never"]["status"] == STATUS_WATCHING, "threshold_12_10d_not_safe")
            check(by12["b_safe_oldhit"]["status"] == STATUS_ACTIVE, "threshold_12_8d_hit_counts_recent")
            check(by12["b_active"]["status"] == STATUS_ACTIVE, "threshold_12_recent_hit_active")

            res10 = evaluate_bridges(sd_fix, zero_days=10, now=fixed_now)
            by10 = {e["bridge_id"]: e for e in res10["bridges"]}
            check(by10["b_safe_never"]["status"] == STATUS_SAFE, "threshold_10_exact_boundary_safe")

            # 예전 형식 로그의 '최근 호출' 도 최근으로 잡힌다(별칭 키)
            sd_legacy_now = tdp / "s_legacy_now"
            sd_legacy_now.mkdir()
            (sd_legacy_now / HITS_FILENAME).write_text(
                json.dumps({"ts_utc": _iso_utc(_ago(0.1)), "bridge": "b_legacy_now",
                            "caller": "x.py:1"}) + "\n", encoding="utf-8")
            res_ln = evaluate_bridges(sd_legacy_now, zero_days=7, now=fixed_now)
            check(res_ln["bridges"][0]["status"] == STATUS_ACTIVE, "legacy_alias_recent_active")

            # ---- T12. 로그 없음 + 오래된 등록 → 호출 0건으로 보고 안전 판정 ----
            sd_nolog = tdp / "s_nolog"
            sd_nolog.mkdir()
            (sd_nolog / REGISTRY_FILENAME).write_text(json.dumps({
                "version": 1,
                "bridges": {"b_nolog": {"bridge_id": "b_nolog", "old_name": "old_nolog",
                                        "new_name": "new_nolog", "registered_at": _iso_utc(_ago(9))}},
            }, ensure_ascii=False), encoding="utf-8")
            res_nolog = evaluate_bridges(sd_nolog, zero_days=7, now=fixed_now)
            check(res_nolog["hits_log_exists"] is False, "missing_log_flag_false")
            check(res_nolog["bridges"][0]["status"] == STATUS_SAFE, "missing_log_old_registration_safe")

            # ---- T13. 깨진 로그 줄 → 안전 판정 보류(HOLD), 최근 호출은 ACTIVE 유지 ----
            sd_corrupt = tdp / "s_corrupt"
            sd_corrupt.mkdir()
            (sd_corrupt / REGISTRY_FILENAME).write_text(json.dumps({
                "version": 1,
                "bridges": {"b_c_safe": {"bridge_id": "b_c_safe", "old_name": "old_c",
                                         "new_name": "new_c", "registered_at": _iso_utc(_ago(20))}},
            }, ensure_ascii=False), encoding="utf-8")
            (sd_corrupt / HITS_FILENAME).write_text(
                "{broken json\n" + _hit_line(_ago(0.05), "b_c_hot") + "\n", encoding="utf-8")
            res_c = evaluate_bridges(sd_corrupt, zero_days=7, now=fixed_now)
            by_c = {e["bridge_id"]: e for e in res_c["bridges"]}
            check(res_c["hits_log_bad_lines"] == 1, "corrupt_line_counted")
            check(by_c["b_c_safe"]["status"] == STATUS_HOLD and by_c["b_c_safe"]["safe_to_delete"] is False,
                  "corrupt_log_blocks_safe")
            check(by_c["b_c_hot"]["status"] == STATUS_ACTIVE, "corrupt_log_recent_hit_still_active")

            # ---- T14. 깨진 등록 파일 → 크래시 없이 보류(HOLD) ----
            sd_badregfix = tdp / "s_badregfix"
            sd_badregfix.mkdir()
            (sd_badregfix / REGISTRY_FILENAME).write_text("{not valid json", encoding="utf-8")
            (sd_badregfix / HITS_FILENAME).write_text(
                _hit_line(_ago(0.05), "b_badreg_hot") + "\n" + _hit_line(_ago(9), "b_badreg_old") + "\n",
                encoding="utf-8")
            res_br = evaluate_bridges(sd_badregfix, zero_days=7, now=fixed_now)
            by_br = {e["bridge_id"]: e for e in res_br["bridges"]}
            check(res_br["registry_bad"] == 1, "corrupt_registry_flagged")
            check(by_br["b_badreg_hot"]["status"] == STATUS_ACTIVE, "corrupt_registry_recent_active")
            check(by_br["b_badreg_old"]["status"] == STATUS_HOLD, "corrupt_registry_old_hold")

            # ---- T15. --bridge 필터 · --since 대체 등록 ----
            res_f1 = evaluate_bridges(sd_fix, zero_days=7, now=fixed_now, bridge_filter="b_active")
            check(len(res_f1["bridges"]) == 1 and res_f1["bridges"][0]["bridge_id"] == "b_active",
                  "filter_single_bridge")
            res_fnone = evaluate_bridges(sd_fix, zero_days=7, now=fixed_now, bridge_filter="b_does_not_exist")
            check(len(res_fnone["bridges"]) == 1 and res_fnone["bridges"][0]["status"] == STATUS_UNKNOWN,
                  "filter_unknown_bridge")
            sd_empty = tdp / "s_since"
            res_since = evaluate_bridges(sd_empty, zero_days=7, now=fixed_now, bridge_filter="b_since",
                                         since_override=_ago(8), old_name_override="old_since",
                                         new_name_override="new_since")
            check(res_since["bridges"][0]["status"] == STATUS_SAFE, "since_override_safe")
            check("b_since" in res_since["bridges"][0]["ban_draft"], "since_override_draft")
            check(not (sd_empty / REGISTRY_FILENAME).exists(), "evaluate_is_read_only")

            # ---- T16. 보고/상태 글 출력 ----
            report_txt = format_report(res7)
            check(SAFE_PHRASE in report_txt, "report_text_has_safe_phrase")
            check("03 반례지도" in report_txt and "금지 패턴" in report_txt, "report_text_has_ban_draft")
            check("지금도 불리고 있음" in report_txt, "report_text_has_active")
            check("아직 관찰 중" in report_txt, "report_text_has_watching")
            check("delete=0" in report_txt, "report_text_has_delete_zero")
            check("b_safe_never" in report_txt and "b_active" in report_txt, "report_text_lists_bridges")

            status_txt = format_status(res7)
            check(SAFE_PHRASE in status_txt and "03 반례지도" in status_txt, "status_text_has_safe_and_draft")
            check("불림" in status_txt and "관찰 중" in status_txt, "status_text_has_tags")

            empty_res = evaluate_bridges(tdp / "s_empty", zero_days=7, now=fixed_now)
            check(len(empty_res["bridges"]) == 0, "empty_state_zero_bridges")
            check("등록된 호환 다리가 없어요" in format_report(empty_res), "empty_report_text")
            check("등록된 호환 다리가 없어요" in format_status(empty_res), "empty_status_text")

            # ---- T17. CLI 경로(argparse · JSON · 종료코드) ----
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_json = main(["report", "--state-dir", str(sd_fix), "--zero-days", "7",
                                "--now", fixed_now.isoformat(), "--json"])
            cli_data = json.loads(buf.getvalue())
            check(rc_json == 0 and cli_data.get("ok") is True, "cli_report_json_rc0")
            check(cli_data["summary"]["safe_to_delete"] == 4 and cli_data["threshold_days"] == 7,
                  "cli_report_json_values")
            check(json.dumps(cli_data, ensure_ascii=False) == json.dumps(
                json.loads(json.dumps(cli_data, ensure_ascii=False)), ensure_ascii=False), "json_roundtrip")

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_txt = main(["status", "--state-dir", str(sd_fix), "--zero-days", "7",
                               "--now", fixed_now.isoformat()])
            check(rc_txt == 0 and SAFE_PHRASE in buf2.getvalue() and "03 반례지도" in buf2.getvalue(),
                  "cli_status_text")

            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc_rep = main(["report", "--state-dir", str(sd_fix), "--zero-days", "7",
                               "--now", fixed_now.isoformat()])
            check(rc_rep == 0 and SAFE_PHRASE in buf3.getvalue(), "cli_report_text")

            bad_rc = None
            try:
                sink = io.StringIO()
                with contextlib.redirect_stderr(sink), contextlib.redirect_stdout(sink):
                    main(["report", "--zero-days", "0", "--state-dir", str(sd_fix)])
            except SystemExit as exc:
                bad_rc = exc.code
            check(bad_rc == 2, "cli_zero_days_0_rejected_rc2")

            bad_rc2 = None
            try:
                sink = io.StringIO()
                with contextlib.redirect_stderr(sink), contextlib.redirect_stdout(sink):
                    main(["report", "--zero-days", "abc", "--state-dir", str(sd_fix)])
            except SystemExit as exc:
                bad_rc2 = exc.code
            check(bad_rc2 == 2, "cli_zero_days_text_rejected_rc2")

            # direct evaluate validation
            raised_val = False
            try:
                evaluate_bridges(sd_fix, zero_days=0, now=fixed_now)
            except ValueError:
                raised_val = True
            check(raised_val, "evaluate_zero_days_0_value_error")
            raised_bool = False
            try:
                evaluate_bridges(sd_fix, zero_days=True, now=fixed_now)  # type: ignore[arg-type]
            except ValueError:
                raised_bool = True
            check(raised_bool, "evaluate_zero_days_bool_rejected")

            # register CLI
            buf4 = io.StringIO()
            with contextlib.redirect_stdout(buf4):
                rc_reg = main(["register", "--bridge-id", "b_cli", "--old-name", "old_cli",
                               "--new-name", "new_cli", "--state-dir", str(tdp / "s_cli_reg"), "--json"])
            check(rc_reg == 0 and json.loads(buf4.getvalue()).get("ok") is True, "cli_register_ok")

            # ---- T18. 동시 호출(스레드 3 × 15) → 45줄 전부 유효 JSON ----
            sd_th = tdp / "s_threads"
            w_th = wrap("old_th", lambda x: x + 1, bridge_id="b_th", state_dir=sd_th, now=fixed_now)
            errs: List[str] = []

            def _worker() -> None:
                try:
                    for i in range(15):
                        if w_th(i) != i + 1:
                            errs.append("value-mismatch")
                except Exception as exc:  # pragma: no cover
                    errs.append(str(exc))

            threads = [threading.Thread(target=_worker) for _ in range(3)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            th_lines = [x for x in (sd_th / HITS_FILENAME).read_text(encoding="utf-8").splitlines() if x.strip()]
            th_json_ok = True
            for ln in th_lines:
                try:
                    if json.loads(ln).get("bridge_id") != "b_th":
                        th_json_ok = False
                except Exception:
                    th_json_ok = False
            check(not errs, "threads_no_errors")
            check(len(th_lines) == 45, "threads_45_hit_lines")
            check(th_json_ok, "threads_lines_valid_json")

            # ---- T19. 비밀값 없음(플래그 파일 자체 점검은 gitleaks 가 별도 수행) ----
            check(ENV_FLAG == "ALARMED_BRIDGE_V1", "rollback_env_name")
            check(HITS_FILENAME == "alarmed_bridge_hits.jsonl", "hits_filename_standard")
    finally:
        if prev_flag is None:
            os.environ.pop(ENV_FLAG, None)
        else:
            os.environ[ENV_FLAG] = prev_flag
        if prev_state_env is None:
            os.environ.pop(STATE_DIR_ENV, None)
        else:
            os.environ[STATE_DIR_ENV] = prev_state_env

    if failed:
        print("ALARMED_BRIDGE_SELFTEST_FAIL passed=%d failed=%d names=%s" % (passed, len(failed), ",".join(failed)))
        return 1
    print("ALARMED_BRIDGE_SELFTEST_PASS count=%d rc=0" % passed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
