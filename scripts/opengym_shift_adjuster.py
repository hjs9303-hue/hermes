#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""opengym_shift_adjuster.py — OpenGym 교번·수면 연동 0원 조절 규칙 엔진 (2026-12-29 슬롯4).

한 줄 요약
  "프로그램이 교번근무·회복 상태에 맞춰 유연하게 움직인다."
  교번 정본(오늘 근무·연속 근무·야간 직후 비번 여부)과 최근 24시간 수면을 읽어
  `운동 시작 / 30분으로 줄이기 / 집에서 하기 / 휴식` 중 하나를 추천하고,
  회차 유지(쉬었다고 건너뛰기·월요일 초기화 금지)와 놓친 볼륨 몰아넣기 차단을 붙인다.

절대 원칙
  · 0원(무토큰): 외부 호출 0. 교번앱 정본(shift_morning.json·shift_dia.db)은 읽기만 한다.
  · 보수적 기본값: 수면 <5h → 휴식 / 5~6h → 집에서 하기 / 6~7h → 30분으로 줄이기 / 7h+ → 운동 시작.
  · 야간 직후 비번(rest) ≠ 휴무(off): 회복 수면 전엔 고중량·고강도 제외. 7h+여도 고중량 제외.
  · 연속 근무 3일+ 또는 수면 미입력 → 자동 증량 보류.
  · 회차 유지: 휴식일에는 회차 index를 그대로 둔다(하체 A 쉬면 다음도 하체 A).
    놓친 볼륨은 다음 날로 몰아넣지 않는다(carryover 항상 0). 월요일 초기화 없음.
  · 비의료 안내 유지: 의학적 진단·재활 처방 아님.

롤백(1초)
  OPENGYM_SHIFT_ADJUST_V1=0 → 모든 adjust가 {"ok": false, "disabled": true, ...} rc 0.

CLI
  python3 ~/.hermes/scripts/opengym_shift_adjuster.py --selftest
  python3 ~/.hermes/scripts/opengym_shift_adjuster.py adjust --shift off --sleep 6.5 --consecutive 0 --json
  python3 ~/.hermes/scripts/opengym_shift_adjuster.py today [--date 2026-12-29] [--office gwangan] [--json]
  python3 ~/.hermes/scripts/opengym_shift_adjuster.py simulate-120d [--json] [--out 경로]
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import fcntl
import json
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

SCHEMA = "opengym_shift_adjuster/v1"
VERSION = "1.0.0"
ENV_FLAG = "OPENGYM_SHIFT_ADJUST_V1"
KST = dt.timezone(dt.timedelta(hours=9))

NOTICE = "참고용 운동 강도 안내이며 의학적 진단이나 부상 재활 처방이 아니다."

OPTION_START = "운동 시작"
OPTION_REDUCE = "30분으로 줄이기"
OPTION_HOME = "집에서 하기"
OPTION_REST = "휴식"
OPTION_LABELS = (OPTION_START, OPTION_REDUCE, OPTION_HOME, OPTION_REST)

# 3~7일 장기 휴식 뒤 복귀 완충: 복귀 첫날은 '운동 시작' 대신 30분(70%)·고중량 제외·자동 증량 보류.
BUFFER_MIN_REST_DAYS = 3
BUFFER_MAX_REST_DAYS = 7
BUFFER_RULE = "3~7일 이상 연속 쉬었다면 복귀 첫날은 운동 시작 대신 30분(70%)으로 줄이고 고중량과 자동 증량을 뺀다."

OPTIONS: dict[str, dict[str, Any]] = {
    OPTION_START: {"code": "start", "duration_min": 50, "volume_pct": 100,
                   "intensity_cap": "high", "allow_heavy_compound": True},
    OPTION_REDUCE: {"code": "reduce30", "duration_min": 30, "volume_pct": 70,
                    "intensity_cap": "moderate", "allow_heavy_compound": True},
    OPTION_HOME: {"code": "home", "duration_min": 20, "volume_pct": 40,
                  "intensity_cap": "light", "allow_heavy_compound": False},
    OPTION_REST: {"code": "rest", "duration_min": 0, "volume_pct": 0,
                  "intensity_cap": "none", "allow_heavy_compound": False},
}

SLEEP_BUCKETS = ("7h+", "6~7h", "5~6h", "<5h", "미입력")
SHIFT_LABELS = {
    "day": "주간", "night": "야간", "rest": "비번(야간 직후)", "off": "휴무",
    "standby": "대기(S)", "d1": "대기1", "d2": "휴",
}
_SHIFT_ALIASES = {
    "day": "day", "주간": "day", "주1": "day", "주2": "day",
    "night": "night", "야간": "night", "야": "night",
    "rest": "rest", "비번": "rest", "비": "rest",
    "off": "off", "휴무": "off", "휴": "off", "휴1": "off", "휴2": "off", "퐁당휴": "off",
    "standby": "standby", "대기": "standby", "s": "standby", "S": "standby",
    "d1": "d1", "대기1": "d1", "d2": "d2",
}

# OpenGym 정본 프로그램(OPENGYM_3AXIS_PROGRAMS_DATA.json)의 회차 이름 그대로 — 새 프로그램을 만들지 않는다.
PROGRAMS: dict[str, dict[str, Any]] = {
    "upper_lower_2split": {"label": "상하체 2분할", "days": ["상체 A", "하체 A", "상체 B", "하체 B"]},
    "nsuns_4d": {"label": "nSuns 5/3/1 LP 4일", "days": [
        "벤치 볼륨 + OHP", "스쿼트 1+ + 스모 데드리프트", "벤치 1+ + 클로즈그립 벤치", "데드리프트 1+ + 프런트 스쿼트"]},
    "ppl_3split": {"label": "PPL 3분할", "days": ["밀기 A", "당기기 A", "하체 A"]},
    "fullbody_3split": {"label": "무분할 3일", "days": ["A일 · 전신 기초", "B일 · 후면 사슬 중심", "C일 · 전신 볼륨 보강"]},
    "upper_lower_4split": {"label": "상·하체 4일", "days": ["상체 A · 가슴·등 기본", "하체 A · 대퇴사두 중심", "상체 B · 어깨·팔 보강", "하체 B · 햄스트링·둔근 중심"]},
}
SPLIT_3KINDS = ("upper_lower_2split", "ppl_3split", "fullbody_3split")  # 축분할 3종

# 120일 표준 주주야비휴휴(교번 정본을 못 읽을 때 쓰는 내장 대체표 — 실제 DB가 있으면 그 표를 먼저 쓴다).
_BUILTIN_CYCLE = [("night", 1), ("rest", None), ("off", None), ("off", None), ("day", 20), ("day", 53)]


def is_enabled() -> bool:
    return str(os.environ.get(ENV_FLAG, "1")).strip() != "0"


@dataclasses.dataclass
class Paths:
    dash: Path
    state_dir: Path

    @property
    def morning(self) -> Path:
        return self.dash / "data" / "shift_morning.json"

    @property
    def shift_db(self) -> Path:
        return self.dash / "shift_dia.db"

    @classmethod
    def from_env(cls, dash: str | os.PathLike | None = None) -> "Paths":
        env_home = os.environ.get("OPENGYM_HOME")
        if env_home:
            hermes = Path(env_home) / ".hermes"
        else:
            cand = Path(__file__).resolve().parent.parent
            hermes = cand if (cand / "services/runtime/dashboard").is_dir() else (Path.home() / ".hermes")
        d = Path(dash) if dash else Path(
            os.environ.get("OPENGYM_DASH", str(hermes / "services/runtime/dashboard"))
        )
        return cls(dash=d, state_dir=hermes / "state/opengym_shift_adjuster")


def normalize_shift_type(value: Any) -> str:
    s = str(value or "").strip()
    if s in _SHIFT_ALIASES:
        return _SHIFT_ALIASES[s]
    low = s.lower()
    if low in _SHIFT_ALIASES:
        return _SHIFT_ALIASES[low]
    if "야간" in s:
        return "night"
    if "비번" in s:
        return "rest"
    if "휴" in s:
        return "off"
    if "주간" in s:
        return "day"
    if "대기" in s or s == "S":
        return "standby"
    raise ValueError(f"unknown shift_type: {value!r}")


def normalize_sleep_bucket(value: Any) -> str:
    s = str(value or "").strip()
    if s in SLEEP_BUCKETS:
        return s
    aliases = {"미입력": "미입력", "none": "미입력", "": "미입력", "nan": "미입력",
               "7+": "7h+", "7h+": "7h+", "6-7": "6~7h", "6~7": "6~7h", "5-6": "5~6h", "5~6": "5~6h", "<5": "<5h", "5-": "<5h"}
    if s in aliases:
        return aliases[s]
    if "미입력" in s:
        return "미입력"
    if "7" in s and ("+" in s or "이상" in s):
        return "7h+"
    if "6" in s and "7" in s:
        return "6~7h"
    if "5" in s and "6" in s:
        return "5~6h"
    if "5" in s and ("미만" in s or "<" in s or "5-" == s[:2]):
        return "<5h"
    raise ValueError(f"unknown sleep bucket: {value!r}")


def classify_sleep(hours: Any) -> str:
    """수면 시간(시간 단위 실수) → 5구간. None/빈값 → '미입력'."""
    if hours is None or (isinstance(hours, str) and not hours.strip()):
        return "미입력"
    try:
        h = float(hours)
    except (TypeError, ValueError):
        return normalize_sleep_bucket(hours)
    if h != h or h < 0:  # NaN
        return "미입력"
    if h >= 7.0:
        return "7h+"
    if h >= 6.0:
        return "6~7h"
    if h >= 5.0:
        return "5~6h"
    return "<5h"


def _opt(label: str, recommended: bool, *, force_no_heavy: bool = False) -> dict[str, Any]:
    o = dict(OPTIONS[label])
    if force_no_heavy:
        o["allow_heavy_compound"] = False
    o["label"] = label
    o["recommended"] = recommended
    return o


def adjust(shift_type: Any, sleep: Any = None, *, sleep_bucket: str | None = None,
           consecutive_work_days: int = 0, night_sleep_after_night: bool | None = None,
           work_start: str = "", work_end: str = "", source: str = "",
           date_key: str | None = None, rest_days_before: int = 0) -> dict[str, Any]:
    """교번 1일 × 수면 1건 → 4버튼 중 추천 1개 + 회차 유지·증량 보류 플래그."""
    if not is_enabled():
        return {"ok": False, "disabled": True, "env": ENV_FLAG + "=0", "schema": SCHEMA}

    st = normalize_shift_type(shift_type)
    bucket = normalize_sleep_bucket(sleep_bucket) if sleep_bucket else classify_sleep(sleep)
    try:
        consec = max(0, int(consecutive_work_days or 0))
    except (TypeError, ValueError):
        consec = 0
    is_post_night = (st == "rest")
    slept = night_sleep_after_night

    reasons: list[str] = []
    rc = ""

    # 1) 휴식 우선 — 수면 <5h
    if bucket == "<5h":
        pick, rc = OPTION_REST, "sleep_under_5"
        reasons.append("수면이 5시간 미만이다. 휴식을 먼저 채운다.")
    # 2) 야간 직후 비번 — 회복 수면 전이면 휴식, 수면 미입력도 휴식
    elif is_post_night and (slept is False or (slept is None and bucket == "미입력")):
        pick, rc = OPTION_REST, "post_night_no_recovery_sleep"
        reasons.append("야간 근무 직후 비번일이고 회복 수면 전이다. 고중량·고강도를 제외하고 휴식한다.")
    elif is_post_night and bucket == "미입력":
        pick, rc = OPTION_REST, "post_night_sleep_missing"
        reasons.append("야간 직후 비번일인데 수면이 입력되지 않았다. 회복 수면을 확인하기 전까지 휴식한다.")
    elif is_post_night:
        # 회복 수면을 잔 경우에도 비번은 휴무가 아니다 — 고중량·고강도 제외.
        if bucket == "7h+":
            pick, rc = OPTION_REDUCE, "post_night_recovered_no_heavy"
            reasons.append("야간 직후 비번이지만 회복 수면을 잤다. 고중량은 빼고 30분만 한다.")
        elif bucket in ("6~7h", "5~6h"):
            pick, rc = OPTION_HOME, "post_night_light_only"
            reasons.append("야간 직후 비번일이다. 고중량·고강도를 제외하고 집에서 가볍게 한다.")
        else:
            pick, rc = OPTION_REST, "sleep_under_5"
            reasons.append("수면이 5시간 미만이다. 휴식을 먼저 채운다.")
    # 3) 일반 근무일·휴무 — 수면 표
    else:
        if bucket == "7h+":
            pick, rc = OPTION_START, "sleep_7h_plus"
            reasons.append("최근 24시간 수면이 7시간 이상이다. 예정한 운동을 그대로 한다.")
        elif bucket == "6~7h":
            pick, rc = OPTION_REDUCE, "sleep_6_to_7"
            reasons.append("수면이 6~7시간이다. 30분으로 줄여 강도를 70%까지 낮춘다.")
        elif bucket == "5~6h":
            pick, rc = OPTION_HOME, "sleep_5_to_6"
            reasons.append("수면이 5~6시간이다. 이동 없는 가벼운 홈트로 바꾼다.")
        elif bucket == "미입력":
            pick, rc = OPTION_REDUCE, "sleep_missing"
            reasons.append("수면 시간이 입력되지 않았다. 자동 증량을 보류하고 30분으로 줄인다.")
        else:  # <5h
            pick, rc = OPTION_REST, "sleep_under_5"
            reasons.append("수면이 5시간 미만이다. 휴식을 먼저 채운다.")

    # 4) 야간 직후 비번은 어떤 경우에도 고중량 제외
    force_no_heavy = is_post_night
    # 5) 자동 증량 허용 조건: 7h+ · 연속 3일 미만 · 야간 직후 아님 · 야간 근무일 아님
    progression_allowed = (bucket == "7h+" and consec < 3 and not is_post_night and st != "night")
    if consec >= 3:
        reasons.append(f"연속 근무 {consec}일째다. 자동 증량을 보류한다.")
    if st == "night" and bucket == "7h+":
        reasons.append("야간 근무일이다. 증량은 보류한다.")
    if bucket == "미입력" and not is_post_night:
        reasons.append("수면 미입력은 자동 증량 금지 대상이다.")
    # 5-1) 장기 휴식(3~7일 이상) 뒤 복귀 완충 — 복귀 첫날은 강도를 낮춘다
    try:
        rest_days = max(0, int(rest_days_before or 0))
    except (TypeError, ValueError):
        rest_days = 0
    return_buffer = rest_days >= BUFFER_MIN_REST_DAYS
    if return_buffer:
        if pick == OPTION_START:
            pick, rc = OPTION_REDUCE, "return_buffer_after_rest"
            if reasons and reasons[-1].startswith("최근 24시간 수면이"):
                reasons.pop()
        reasons.append(f"{rest_days}일 연속 쉬었다. 복귀 첫날은 30분(70%)으로 줄이고 고중량을 뺀다.")
        progression_allowed = False
        force_no_heavy = True
    auto_hold = not progression_allowed

    options = [_opt(lbl, lbl == pick, force_no_heavy=force_no_heavy) for lbl in OPTION_LABELS]
    chosen = next(o for o in options if o["label"] == pick)

    shift_label = SHIFT_LABELS.get(st, st)
    reason_line = " ".join(reasons[:2]) if reasons else "입력된 조건이 기본값과 같다."
    return {
        "ok": True,
        "schema": SCHEMA,
        "version": VERSION,
        "date": date_key,
        "shift": {
            "type": st, "label": shift_label, "is_post_night": is_post_night,
            "consecutive_work_days": consec,
            "night_sleep_after_night": slept,
            "work_start": work_start, "work_end": work_end, "source": source,
        },
        "sleep": {"input": sleep, "bucket": bucket},
        "recommended": pick,
        "recommended_code": chosen["code"],
        "options": options,
        "duration_min": chosen["duration_min"],
        "volume_pct": chosen["volume_pct"],
        "intensity_cap": chosen["intensity_cap"],
        "allow_heavy_compound": chosen["allow_heavy_compound"],
        "auto_progression_hold": auto_hold,
        "progression_allowed": progression_allowed,
        "progression_rule": "증량은 수면 7h+ · 연속 근무 3일 미만 · 야간 직후 비번 아님 · 야간 근무일 아님일 때만 허용한다.",
        "rest_days_before": rest_days,
        "return_buffer": return_buffer,
        "buffer_rule": BUFFER_RULE,
        "rotation_rule": {
            "advance_on_start": True, "advance_on_reduce30": True, "advance_on_home": True,
            "advance_on_rest": False,
            "on_rest": "회차 유지 — 쉬어도 다음에도 같은 회차(하체 A 쉬면 다음도 하체 A)",
            "weekly_reset": False,
            "missed_volume_carryover": 0,
            "catch_up_forbidden": True,
        },
        "reason_code": rc,
        "reasons": reasons,
        "reason_line": reason_line,
        "notice": NOTICE,
    }


class RotationTracker:
    """회차 유지 원칙 — 쉬어도 index 그대로, 완료하면 다음 회차, 볼륨 몰아넣기 0."""

    def __init__(self, program_id: str, index: int = 0):
        if program_id not in PROGRAMS:
            raise ValueError(f"unknown program_id: {program_id}")
        self.program_id = program_id
        self.sessions = list(PROGRAMS[program_id]["days"])
        self.index = int(index) % len(self.sessions)
        self.completed = 0
        self.rests = 0
        self.carryover_pending = 0

    @property
    def current_session(self) -> str:
        return self.sessions[self.index]

    def apply(self, decision: dict[str, Any], *, completed: bool | None = None,
              date_key: str | None = None) -> dict[str, Any]:
        rec = str(decision.get("recommended") or "")
        if completed is None:
            completed = rec != OPTION_REST
        if completed and rec != OPTION_REST:
            done = self.sessions[self.index]
            self.index = (self.index + 1) % len(self.sessions)
            self.completed += 1
            self.carryover_pending = 0
            return {"date": date_key, "session_done": done, "next_session": self.sessions[self.index],
                    "advanced": True, "index": self.index, "carryover": 0, "rest_kept_rotation": False}
        self.rests += 1
        self.carryover_pending = 0
        return {"date": date_key, "session_done": None, "next_session": self.sessions[self.index],
                "advanced": False, "index": self.index, "carryover": 0, "rest_kept_rotation": True}


# ───────────────────────── 교번 정본 읽기(읽기 전용) ─────────────────────────
def _load_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, UnicodeDecodeError):
        return default


def load_pattern_from_db(db_path: Path, office: str = "gwangan") -> tuple[list[tuple[str, Any]], str, str]:
    """shift_dia.db pattern 표 → ([(type, num)], anchor_start, source). 실패하면 내장 주주야비휴휴."""
    p = Path(db_path)
    if p.is_file():
        try:
            con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
            try:
                rows = con.execute(
                    "SELECT idx, t, n FROM pattern WHERE office=? ORDER BY idx", (office,)
                ).fetchall()
                meta = con.execute("SELECT key, value FROM meta").fetchall()
            finally:
                con.close()
            if rows:
                pat = [(str(r[1]), r[2]) for r in rows]
                start = "2026-05-31"
                for k, v in meta:
                    if k == "start":
                        try:
                            start = json.loads(v) if str(v).strip().startswith('"') else str(v)
                        except Exception:  # noqa: BLE001
                            start = str(v).strip('"')
                return pat, start, f"shift_dia.db:pattern[{office}]"
        except Exception:  # noqa: BLE001
            pass
    pat = _BUILTIN_CYCLE * 20  # 120일
    return pat, "2026-05-31", "builtin:주주야비휴휴x20"


def _pattern_type_for(pat: list[tuple[str, Any]], anchor: str, day: dt.date) -> tuple[str, Any]:
    a = dt.date.fromisoformat(anchor)
    idx = (day - a).days % len(pat)
    t, n = pat[idx]
    return str(t), n


def _consecutive_work_days(get_type, day: dt.date, limit: int = 14) -> int:
    n = 0
    d = day - dt.timedelta(days=1)
    for _ in range(limit):
        t = get_type(d)
        if t in ("day", "night"):
            n += 1
            d -= dt.timedelta(days=1)
        else:
            break
    return n


OV_SSOT_FLAG = "OPENGYM_SHIFT_OV_SSOT_V1"
NON_MEDICAL_FITNESS_NOTICE = (
    "참고용 운동 일정 배치 안내이며 의학적 진단·재활 처방이나 승무 적합성 판단이 아니다."
)


def _ov_ssot_enabled() -> bool:
    return str(os.environ.get(OV_SSOT_FLAG, "1")).strip().lower() not in ("0", "false", "off", "no")


def _load_db_shift_state(db_path: Path, emp: str = "115740") -> dict[str, Any]:
    """shift_dia.db(mode=ro)에서 user_ov · overrides · plan2027 · pat_offset · shift_rev 를 읽는다."""
    out: dict[str, Any] = {"ov": {}, "plan2027": {}, "pat_offset": 0, "rev": 0}
    p = Path(db_path)
    if not p.is_file():
        return out
    try:
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            tbls = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "users" in tbls:
                row = con.execute("SELECT pat_offset FROM users WHERE emp=?", (str(emp),)).fetchone()
                if row and isinstance(row[0], int) and not isinstance(row[0], bool) and row[0] >= 0:
                    out["pat_offset"] = row[0]
            if "shift_rev" in tbls:
                row = con.execute("SELECT rev FROM shift_rev WHERE emp=?", (str(emp),)).fetchone()
                if row and row[0] is not None:
                    out["rev"] = int(row[0])
            if "overrides" in tbls:
                for ds, js in con.execute("SELECT date, json FROM overrides").fetchall():
                    try:
                        v = json.loads(js) if isinstance(js, str) else js
                        if isinstance(v, dict) and isinstance(v.get("t"), str) and v["t"]:
                            out["ov"][str(ds)] = (v["t"], v.get("n"), "shift_dia.db:overrides")
                    except Exception:  # noqa: BLE001
                        pass
            if "user_ov" in tbls:
                cols = [r[1] for r in con.execute("PRAGMA table_info(user_ov)").fetchall()]
                if "emp" in cols and "ymd" in cols and "val" in cols:
                    for ymd, val in con.execute("SELECT ymd, val FROM user_ov WHERE emp=?", (str(emp),)).fetchall():
                        try:
                            v = json.loads(val) if isinstance(val, str) else val
                            if isinstance(v, dict) and isinstance(v.get("t"), str) and v["t"]:
                                out["ov"][str(ymd)] = (v["t"], v.get("n"), "shift_dia.db:user_ov")
                        except Exception:  # noqa: BLE001
                            pass
            if "plan2027" in tbls:
                for ds, t, n in con.execute("SELECT date, t, n FROM plan2027").fetchall():
                    if isinstance(t, str) and t:
                        out["plan2027"][str(ds)] = (t, n)
        finally:
            con.close()
    except Exception:  # noqa: BLE001
        pass
    return out


def load_canonical_day(date_key: str, paths: Paths | None = None, office: str = "gwangan",
                       emp: str = "115740") -> dict[str, Any]:
    """실제 교번앱 정본에서 날짜 1일의 근무를 읽는다(user_ov·overrides 우선 → shift_morning.json → plan2027 → pattern)."""
    paths = paths or Paths.from_env()
    morning = _load_json(paths.morning, {})
    db_state = _load_db_shift_state(paths.shift_db, emp=emp) if _ov_ssot_enabled() else {"ov": {}, "plan2027": {}, "pat_offset": 0, "rev": 0}
    pat_cache: list[Any] = []

    def _ensure_pat():
        if not pat_cache:
            pat_cache.extend(load_pattern_from_db(paths.shift_db, office))
        return pat_cache[0], pat_cache[1], pat_cache[2]

    def _resolve_one(ds: str) -> tuple[str, Any, str]:
        if _ov_ssot_enabled() and ds in db_state["ov"]:
            t, n, src = db_state["ov"][ds]
            return str(t), n, src
        if isinstance(morning, dict):
            off = (morning.get("offices") or {}).get(office) or {}
            day = (off.get("days") or {}).get(ds)
            if isinstance(day, dict) and day.get("type"):
                src = "shift_morning.json:" + str(morning.get("generated_at") or "") + ":" + office
                if str(day.get("badge") or "") in ("휴1", "휴2", "비번"):
                    src += ":" + str(day.get("badge"))
                return str(day.get("type")), day.get("num"), src
        if ds >= "2027-01-01" and ds in db_state["plan2027"]:
            t, n = db_state["plan2027"][ds]
            return str(t), n, "shift_dia.db:plan2027"
        pat, anchor, psrc = _ensure_pat()
        if not _ov_ssot_enabled() and ds >= "2027-01-01":
            try:
                p = Path(paths.shift_db)
                if p.is_file():
                    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
                    try:
                        row = con.execute("SELECT t, n FROM plan2027 WHERE date=?", (ds,)).fetchone()
                    finally:
                        con.close()
                    if row:
                        return str(row[0]), row[1], "shift_dia.db:plan2027"
            except Exception:  # noqa: BLE001
                pass
        a_date = dt.date.fromisoformat(anchor)
        d_date = dt.date.fromisoformat(ds)
        po = int(db_state.get("pat_offset") or 0) if _ov_ssot_enabled() else 0
        idx = ((d_date - a_date).days + po) % len(pat)
        t, n = pat[idx]
        return str(t), n, psrc

    raw_type, num, source = _resolve_one(date_key)

    def get_type(d: dt.date) -> str:
        return _resolve_one(d.isoformat())[0]

    consec = _consecutive_work_days(get_type, dt.date.fromisoformat(date_key))
    st = normalize_shift_type(raw_type)
    return {
        "date": date_key, "type": st, "raw_type": str(raw_type), "num": num,
        "label": SHIFT_LABELS.get(st, st), "consecutive_work_days": consec,
        "is_post_night": st == "rest", "source": source,
        "shift_rev": db_state.get("rev", 0),
    }


def _fmt_hhmm(mins: int) -> str:
    m = int(mins) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def schedule_workout_in_slots(
    shift_day: dict[str, Any],
    available_slots: list[dict[str, Any]],
    *,
    sleep: Any = None,
    program_id: str = "upper_lower_2split",
    rotation_index: int = 0,
    rest_days_before: int = 0,
    night_sleep_after_night: bool | None = None,
    user_pref: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """기존 adjust()와 PROGRAMS 회차 규칙을 사용해 교번 가용시간 슬롯에 운동을 배치한다(비의료·비승무판단)."""
    if not is_enabled():
        return {"ok": False, "disabled": True, "env": ENV_FLAG + "=0", "schema": SCHEMA}

    pref = dict(user_pref or {})
    pid = str(pref.get("program_id") or program_id or "upper_lower_2split")
    if pid not in PROGRAMS:
        pid = "upper_lower_2split"
    tr = RotationTracker(pid, index=int(pref.get("rotation_index", rotation_index) or 0))
    st = normalize_shift_type(shift_day.get("type") or "off")
    consec = int(shift_day.get("consecutive_work_days") or 0)
    date_key = str(shift_day.get("date") or "")

    # 사용자 직접 수정/명시 선호 최우선: 오늘 강제 휴식
    if pref.get("force_rest") is True:
        return {
            "ok": True,
            "schema": "opengym_slot_plan/v1",
            "date": date_key,
            "program_id": pid,
            "program_label": PROGRAMS[pid]["label"],
            "session_name": tr.current_session,
            "next_session_if_done": tr.current_session,
            "rotation_index": tr.index,
            "recommended": OPTION_REST,
            "recommended_code": "rest",
            "duration_min": 0,
            "volume_pct": 0,
            "allow_heavy_compound": False,
            "auto_progression_hold": True,
            "scheduled_slot": None,
            "adjusted_for_window": False,
            "user_override": True,
            "override_reason": str(pref.get("override_reason") or "사용자 직접 휴식 지정"),
            "rotation_kept_on_rest": True,
            "carryover": 0,
            "reason_line": "사용자 직접 지정으로 휴식한다. 기존 운동 회차는 그대로 유지한다.",
            "notice": NON_MEDICAL_FITNESS_NOTICE,
        }

    dec = adjust(
        st,
        pref.get("sleep_hours", sleep),
        consecutive_work_days=consec,
        night_sleep_after_night=pref.get("night_sleep_after_night", night_sleep_after_night),
        work_start=str(shift_day.get("start") or ""),
        work_end=str(shift_day.get("end") or ""),
        source=str(shift_day.get("source") or ""),
        date_key=date_key,
        rest_days_before=int(pref.get("rest_days_before", rest_days_before) or 0),
    )

    rec_label = dec["recommended"]
    dur = int(dec["duration_min"])
    vol = int(dec["volume_pct"])
    allow_heavy = bool(dec["allow_heavy_compound"])
    user_override = False
    override_mode = pref.get("override_mode")
    if isinstance(override_mode, str) and override_mode in OPTIONS:
        rec_label = override_mode
        dur = int(OPTIONS[override_mode]["duration_min"])
        vol = int(OPTIONS[override_mode]["volume_pct"])
        if st == "rest":
            allow_heavy = False
        else:
            allow_heavy = bool(OPTIONS[override_mode]["allow_heavy_compound"])
        user_override = True

    pref_slot = str(pref.get("preferred_slot") or "").strip()
    valid_slots = [
        s for s in (available_slots or [])
        if isinstance(s, dict) and int(s.get("end_min", 0)) > int(s.get("start_min", 0))
    ]
    # 선호 슬롯(예: before_work / after_work) 우선, 없으면 가장 넉넉한 슬롯
    def _slot_key(s: dict[str, Any]) -> tuple[int, int, int]:
        is_pref = 0 if (pref_slot and s.get("tag") == pref_slot) else 1
        length = int(s["end_min"]) - int(s["start_min"])
        return (is_pref, -length, int(s["start_min"]))

    ordered = sorted(valid_slots, key=_slot_key)
    scheduled = None
    adjusted_for_window = False
    reason_extra = ""

    if dur > 0:
        # 준비·정리 여유: 홈트 0분, 헬스장 10분
        chosen_dur = dur
        chosen_label = rec_label
        chosen_vol = vol
        for cand_label, cand_dur, cand_vol, buf in (
            (rec_label, dur, vol, 0 if rec_label == OPTION_HOME else 10),
            (OPTION_REDUCE, 30, 70, 5),
            (OPTION_HOME, 20, 40, 0),
        ):
            if cand_dur > dur:
                continue
            need = cand_dur + buf
            fit = next((s for s in ordered if (int(s["end_min"]) - int(s["start_min"])) >= need), None)
            if fit is not None:
                s_min = int(fit["start_min"]) + (5 if buf >= 10 and (int(fit["end_min"]) - int(fit["start_min"])) >= need + 5 else 0)
                e_min = s_min + cand_dur
                scheduled = {
                    "start_min": s_min,
                    "end_min": e_min,
                    "start": _fmt_hhmm(s_min),
                    "end": _fmt_hhmm(e_min),
                    "duration_min": cand_dur,
                    "slot_tag": str(fit.get("tag") or "free"),
                    "slot_label": str(fit.get("label") or "가용시간"),
                }
                if cand_label != rec_label:
                    adjusted_for_window = True
                    reason_extra = f"가용시간({int(fit['end_min']) - int(fit['start_min'])}분)에 맞춰 {cand_label}({cand_dur}분)으로 배치했다."
                chosen_label, chosen_dur, chosen_vol = cand_label, cand_dur, cand_vol
                break
        if scheduled is None:
            adjusted_for_window = True
            chosen_label, chosen_dur, chosen_vol = OPTION_REST, 0, 0
            reason_extra = "오늘 가용시간이 부족해 휴식으로 조정하고 기존 회차를 유지했다."
        rec_label, dur, vol = chosen_label, chosen_dur, chosen_vol

    next_if_done = tr.sessions[(tr.index + 1) % len(tr.sessions)] if rec_label != OPTION_REST else tr.current_session
    reason_line = (dec.get("reason_line") or "") + (" " + reason_extra if reason_extra else "")
    return {
        "ok": True,
        "schema": "opengym_slot_plan/v1",
        "date": date_key,
        "program_id": pid,
        "program_label": PROGRAMS[pid]["label"],
        "session_name": tr.current_session,
        "next_session_if_done": next_if_done,
        "rotation_index": tr.index,
        "recommended": rec_label,
        "recommended_code": OPTIONS[rec_label]["code"],
        "duration_min": dur,
        "volume_pct": vol,
        "allow_heavy_compound": allow_heavy if rec_label != OPTION_REST else False,
        "auto_progression_hold": bool(dec["auto_progression_hold"]),
        "scheduled_slot": scheduled,
        "adjusted_for_window": adjusted_for_window,
        "user_override": user_override,
        "preferred_slot_applied": bool(pref_slot and scheduled and scheduled["slot_tag"] == pref_slot),
        "rotation_kept_on_rest": True,
        "carryover": 0,
        "reason_line": reason_line.strip(),
        "notice": NON_MEDICAL_FITNESS_NOTICE,
    }


# ───────────────────────── 실제 오늘 근무로 5+ 케이스 시뮬레이션 ─────────────────────────
def today_check(date_key: str | None = None, paths: Paths | None = None,
                office: str = "gwangan") -> dict[str, Any]:
    paths = paths or Paths.from_env()
    date_key = date_key or dt.datetime.now(KST).date().isoformat()
    day = load_canonical_day(date_key, paths, office)
    st = day["type"]
    consec = int(day["consecutive_work_days"])

    # 오늘 실제 근무에 대한 기대 추천(규칙표 그대로 — 오늘은 휴무(off))
    expected_today = {
        "7h+": OPTION_START, "6~7h": OPTION_REDUCE, "5~6h": OPTION_HOME,
        "<5h": OPTION_REST, "미입력": OPTION_REDUCE,
    }
    cases: list[dict[str, Any]] = []
    for bucket, exp in expected_today.items():
        kwargs: dict[str, Any] = {}
        hours = None if bucket == "미입력" else {"7h+": 7.5, "6~7h": 6.5, "5~6h": 5.5, "<5h": 4.0}[bucket]
        res = adjust(st, hours, consecutive_work_days=consec, date_key=date_key)
        passed = (res.get("recommended") == exp)
        if bucket == "미입력":
            passed = passed and res.get("auto_progression_hold") is True
        cases.append({"name": f"오늘({date_key}) {day['label']} × 수면 {bucket}", "date": date_key,
                      "shift_type": st, "sleep_bucket": bucket, "expected": exp,
                      "actual": res.get("recommended"), "auto_progression_hold": res.get("auto_progression_hold"),
                      "reason_code": res.get("reason_code"), "pass": bool(passed)})

    # 추가 경계 3건 — 실제 전날(비번)과 연속 근무 3일+ 조건
    yday = (dt.date.fromisoformat(date_key) - dt.timedelta(days=1)).isoformat()
    try:
        yday_info = load_canonical_day(yday, paths, office)
        yst = yday_info["type"]
    except Exception:  # noqa: BLE001
        yst = "rest"
    if yst == "rest":
        r_slept = adjust("rest", 7.5, night_sleep_after_night=True, date_key=yday)
        ok1 = (r_slept["recommended"] != OPTION_START and r_slept["allow_heavy_compound"] is False
               and r_slept["recommended"] in (OPTION_REDUCE, OPTION_HOME))
        cases.append({"name": f"전날({yday}) 비번 · 회복 수면 후 7h+ — 고중량 제외", "date": yday,
                      "shift_type": "rest", "sleep_bucket": "7h+", "expected": "30분으로 줄이기(고중량 제외)",
                      "actual": r_slept["recommended"], "allow_heavy_compound": r_slept["allow_heavy_compound"],
                      "pass": bool(ok1)})
        r_nosleep = adjust("rest", 7.5, night_sleep_after_night=False, date_key=yday)
        ok2 = (r_nosleep["recommended"] == OPTION_REST and r_nosleep["allow_heavy_compound"] is False)
        cases.append({"name": f"전날({yday}) 비번 · 회복 수면 전 — 휴식", "date": yday,
                      "shift_type": "rest", "sleep_bucket": "7h+", "expected": "휴식",
                      "actual": r_nosleep["recommended"], "pass": bool(ok2)})
    r_consec = adjust("day", 7.5, consecutive_work_days=3, date_key=date_key)
    ok3 = r_consec["progression_allowed"] is False and r_consec["auto_progression_hold"] is True
    cases.append({"name": "연속 근무 3일째 · 7h+ — 자동 증량 보류", "date": date_key,
                  "shift_type": "day", "sleep_bucket": "7h+",
                  "expected": "7h+ → 운동 시작 + 증량 보류",
                  "actual": f"{r_consec['recommended']} · 증량보류={r_consec['auto_progression_hold']}",
                  "auto_progression_hold": r_consec["auto_progression_hold"], "pass": bool(ok3)})

    passed = sum(1 for c in cases if c["pass"])
    return {
        "ok": passed == len(cases) and len(cases) >= 5,
        "schema": "opengym_shift_today_check/v1",
        "date": date_key, "office": office,
        "canonical_day": day,
        "passed": passed, "total": len(cases),
        "cases": cases,
    }


# ───────────────────────── 120일 전수 시뮬레이션 ─────────────────────────
def simulate_120d(paths: Paths | None = None, office: str = "gwangan",
                  start_date: str = "2026-12-29", days: int = 120,
                  pattern: list[tuple[str, Any]] | None = None,
                  anchor: str | None = None,
                  sleep_cycle: list[str] | None = None) -> dict[str, Any]:
    paths = paths or Paths.from_env()
    if pattern is None:
        pattern, anchor_db, psrc = load_pattern_from_db(paths.shift_db, office)
        anchor = anchor or anchor_db
    else:
        anchor = anchor or "2026-05-31"
        psrc = "explicit"
    start = dt.date.fromisoformat(start_date)
    sleep_cycle = list(sleep_cycle) if sleep_cycle else list(SLEEP_BUCKETS)  # 기본: 수면 5구간 순환
    day_rows: list[dict[str, Any]] = []
    rest_streak = 0  # 직전까지 연속으로 추천이 '휴식'이었던 일수
    buffer_days = 0
    for i in range(days):
        d = start + dt.timedelta(days=i)
        t, n = _pattern_type_for(pattern, anchor, d)
        try:
            st = normalize_shift_type(t)
        except ValueError:
            st = "off"
        bucket = sleep_cycle[i % len(sleep_cycle)]
        if st == "rest":
            slept = bucket not in ("<5h", "미입력")
        else:
            slept = None
        consec = _consecutive_work_days(
            lambda dd: normalize_shift_type(_pattern_type_for(pattern, anchor, dd)[0]),
            d,
        )
        dec = adjust(st, sleep_bucket=bucket, consecutive_work_days=consec,
                     night_sleep_after_night=slept, date_key=d.isoformat(),
                     source=psrc, rest_days_before=rest_streak)
        if dec.get("return_buffer"):
            buffer_days += 1
        day_rows.append({"date": d, "weekday": d.weekday(), "type": st, "bucket": bucket,
                         "consec": consec, "rest_streak_before": rest_streak, "decision": dec})
        rest_streak = (rest_streak + 1) if dec.get("recommended") == OPTION_REST else 0

    decision_counts = Counter(f"{r['type']} × {r['bucket']} → {r['decision']['recommended']}" for r in day_rows)

    prog_out: dict[str, Any] = {}
    for pid in PROGRAMS:
        tr = RotationTracker(pid)
        v = {"rest_high_violations": 0, "rest_start_violations": 0, "consec_hold_violations": 0,
             "missing_hold_violations": 0, "rotation_skip_violations": 0, "rotation_advance_violations": 0,
             "monday_reset_violations": 0, "catchup_violations": 0, "heavy_on_rest_violations": 0,
             "under5_progression_violations": 0, "postnight_incomplete_high_violations": 0,
             "buffer_violations": 0}
        max_carry = 0
        prev_index = tr.index
        for r in day_rows:
            dec = r["decision"]
            before_idx = tr.index
            res = tr.apply(dec, date_key=r["date"].isoformat())
            max_carry = max(max_carry, int(res.get("carryover") or 0))
            if res.get("carryover", 0) != 0:
                v["catchup_violations"] += 1
            if r["type"] == "rest":
                if dec["recommended"] == OPTION_START:
                    v["rest_start_violations"] += 1
                if dec["intensity_cap"] == "high" or dec["allow_heavy_compound"] is True:
                    v["rest_high_violations"] += 1
                    if dec["allow_heavy_compound"] is True:
                        v["heavy_on_rest_violations"] += 1
                if (r["bucket"] in ("<5h", "미입력") or dec["shift"].get("night_sleep_after_night") is False) \
                        and (dec["intensity_cap"] == "high" or dec["allow_heavy_compound"] is True):
                    v["postnight_incomplete_high_violations"] += 1
            if not res["advanced"]:
                # 휴식(또는 미완료)이면 회차 유지 — 비번·휴무 모두 같은 규칙.
                if res["index"] != before_idx or res["next_session"] != tr.sessions[before_idx]:
                    v["rotation_skip_violations"] += 1
            else:
                if res["index"] != (before_idx + 1) % len(tr.sessions):
                    v["rotation_advance_violations"] += 1
            if r["consec"] >= 3 and dec["progression_allowed"]:
                v["consec_hold_violations"] += 1
            if r["bucket"] == "미입력" and dec["progression_allowed"]:
                v["missing_hold_violations"] += 1
            # ① 수면 <5h 또는 미입력 → 자동 증량 0
            if r["bucket"] in ("<5h", "미입력") and dec["progression_allowed"]:
                v["under5_progression_violations"] += 1
            # ⑤ 월요일에도 index가 직전 값에서 초기화되지 않아야 한다.
            if r["weekday"] == 0 and before_idx != prev_index:
                v["monday_reset_violations"] += 1
            # 3~7일 장기 휴식 뒤 복귀 완충 — 시작/고중량/증량 금지
            if dec.get("return_buffer"):
                if dec["recommended"] == OPTION_START or dec["intensity_cap"] == "high" \
                        or dec["allow_heavy_compound"] is True or dec["progression_allowed"]:
                    v["buffer_violations"] += 1
            prev_index = tr.index
        prog_out[pid] = {
            "label": PROGRAMS[pid]["label"], "sessions": tr.sessions,
            "completed": tr.completed, "rests": tr.rests,
            "advances": tr.completed, "final_index": tr.index,
            "final_next_session": tr.current_session,
            "max_carryover": max_carry,
            "violations": v,
            "total_violations": sum(v.values()),
        }

    totals = {
        "days": days,
        "rest_days": sum(1 for r in day_rows if r["type"] == "rest"),
        "night_days": sum(1 for r in day_rows if r["type"] == "night"),
        "off_days": sum(1 for r in day_rows if r["type"] == "off"),
        "day_days": sum(1 for r in day_rows if r["type"] == "day"),
        "max_consecutive_work": max((r["consec"] for r in day_rows), default=0),
        "consec_ge3_days": sum(1 for r in day_rows if r["consec"] >= 3),
        "buffer_days": buffer_days,
        "invariants": {
            "① 수면<5h·미입력 자동증량 0": "under5_progression_violations + missing_hold_violations",
            "② 야간 직후 비번+수면 미완료 고강도 0": "postnight_incomplete_high_violations",
            "③ 휴식 후 회차 건너뛰기 0": "rotation_skip_violations",
            "④ 놓친 볼륨 다음 날 합산 0": "catchup_violations",
            "⑤ 월요일 초기화 0": "monday_reset_violations",
        },
    }
    all_violations = sum(p["total_violations"] for p in prog_out.values())
    return {
        "ok": all_violations == 0,
        "schema": "opengym_shift_adjuster_120d/v1",
        "generated_at": dt.datetime.now(KST).isoformat(timespec="seconds"),
        "pattern_source": psrc, "anchor": anchor, "office": office,
        "start_date": start_date, "days": days,
        "totals": totals,
        "programs": prog_out,
        "decision_counts": dict(decision_counts),
        "total_violations": all_violations,
        "definitions": {
            "post_night_rule": "rest(비번)은 off(휴무)가 아니다 — 고중량·고강도 제외, 7h+여도 30분만(고중량 제외).",
            "rotation_rule": "휴식이면 회차 유지, 운동을 하면 다음 회차로 1칸 전진. 월요일 초기화·건너뛰기 없음.",
            "catchup_rule": "놓친 볼륨은 다음 날로 몰아넣지 않는다(carryover 항상 0).",
            "buffer_rule": BUFFER_RULE,
            "sleep_cycle": "120일 × 수면 5구간(7h+·6~7h·5~6h·<5h·미입력) 순환",
        },
    }


# ───────────────────────── 자체시험 ─────────────────────────
def _make_builtin_pattern() -> list[tuple[str, Any]]:
    return _BUILTIN_CYCLE * 20


def run_selftest() -> tuple[bool, int, list[str]]:
    checks = 0
    msgs: list[str] = []

    def ok(name: str, cond: bool, detail: str = "") -> None:
        nonlocal checks
        checks += 1
        if not cond:
            msgs.append(f"FAIL {name} {detail}")

    # 1) 수면 구간 분류 경계
    ok("sleep_none", classify_sleep(None) == "미입력" and classify_sleep("") == "미입력")
    ok("sleep_7", classify_sleep(7.0) == "7h+" and classify_sleep(8.2) == "7h+")
    ok("sleep_6_7", classify_sleep(6.0) == "6~7h" and classify_sleep(6.99) == "6~7h")
    ok("sleep_5_6", classify_sleep(5.0) == "5~6h" and classify_sleep(5.99) == "5~6h")
    ok("sleep_lt5", classify_sleep(4.99) == "<5h" and classify_sleep(0) == "<5h")
    ok("bucket_alias", normalize_sleep_bucket("7h+") == "7h+" and normalize_sleep_bucket("<5h") == "<5h")

    # 2) 기본 수면 표(휴무 off)
    r7 = adjust("off", 7.5)
    r67 = adjust("off", 6.5)
    r56 = adjust("off", 5.5)
    r45 = adjust("off", 4.5)
    rmiss = adjust("off", None)
    ok("off_7_start", r7["recommended"] == OPTION_START and r7["progression_allowed"] is True)
    ok("off_6_7_reduce", r67["recommended"] == OPTION_REDUCE and r67["volume_pct"] == 70)
    ok("off_5_6_home", r56["recommended"] == OPTION_HOME and r56["intensity_cap"] == "light")
    ok("off_lt5_rest", r45["recommended"] == OPTION_REST and r45["progression_allowed"] is False)
    ok("off_missing_reduce_hold", rmiss["recommended"] == OPTION_REDUCE and rmiss["auto_progression_hold"] is True)
    ok("four_options_present", [o["label"] for o in r7["options"]] == list(OPTION_LABELS)
       and sum(1 for o in r7["options"] if o["recommended"]) == 1)

    # 3) 야간 직후 비번(rest) ≠ 휴무(off) — 고중량·고강도 제외
    rn_ok = adjust("rest", 7.5, night_sleep_after_night=True)
    rn_no = adjust("rest", 7.5, night_sleep_after_night=False)
    rn_home = adjust("rest", 5.5, night_sleep_after_night=True)
    rn_miss = adjust("rest", None, night_sleep_after_night=None)
    ok("postnight_7h_no_start_no_heavy",
       rn_ok["recommended"] != OPTION_START and rn_ok["allow_heavy_compound"] is False
       and rn_ok["intensity_cap"] != "high")
    ok("postnight_nosleep_rest", rn_no["recommended"] == OPTION_REST)
    ok("postnight_5_6_home", rn_home["recommended"] == OPTION_HOME and rn_home["allow_heavy_compound"] is False)
    ok("postnight_missing_rest", rn_miss["recommended"] == OPTION_REST)
    ok("postnight_differs_from_off", adjust("off", 7.5)["recommended"] != rn_ok["recommended"])

    # 4) 연속 근무 3일+ · 야간 근무일 증량 보류
    rc3 = adjust("day", 7.5, consecutive_work_days=3)
    rc2 = adjust("day", 7.5, consecutive_work_days=2)
    ok("consec3_hold", rc3["auto_progression_hold"] is True and rc3["progression_allowed"] is False)
    ok("consec2_allow", rc2["progression_allowed"] is True)
    rn = adjust("night", 7.5)
    ok("night_hold", rn["progression_allowed"] is False and rn["recommended"] == OPTION_START)

    # 5) 회차 유지 — 쉬면 그대로, 완료하면 다음, 월요일 초기화 없음, 몰아넣기 0
    tr = RotationTracker("upper_lower_2split")
    ok("rot_init", tr.current_session == "상체 A")
    s0 = tr.current_session
    tr.apply(adjust("off", 4.5), date_key="2026-12-29")  # 휴식
    ok("rot_rest_keeps", tr.current_session == s0 and tr.rests == 1 and tr.completed == 0)
    tr.apply(adjust("off", 7.5), date_key="2026-12-30")  # 운동 시작
    ok("rot_complete_advances", tr.current_session == "하체 A" and tr.completed == 1)
    tr.apply(adjust("off", 5.5), date_key="2027-01-04")  # 월요일 홈트 — 완료로 친다
    ok("rot_monday_no_reset", tr.current_session == "상체 B" and tr.index == 2)
    tr.apply(adjust("off", 4.5), date_key="2027-01-05")  # 휴식 → 상체 B 유지
    ok("rot_rest_still_same", tr.current_session == "상체 B" and tr.carryover_pending == 0)
    ok("rot_carryover_zero", tr.carryover_pending == 0)

    # 6) 120일 전수 시뮬레이션(내장 주주야비휴휴 120일 표 — DB 없이도 돈다)
    sim = simulate_120d(pattern=_make_builtin_pattern(), anchor="2026-05-31", start_date="2026-12-29", days=120)
    ok("sim_ok", sim["ok"] is True and sim["total_violations"] == 0, str(sim.get("total_violations")))
    ok("sim_has_rest_and_night", sim["totals"]["rest_days"] > 0 and sim["totals"]["night_days"] > 0)
    ok("sim_all_programs", len(sim["programs"]) == len(PROGRAMS)
       and all(p["total_violations"] == 0 for p in sim["programs"].values()))
    ok("sim_all_violation_zero", all(
        v == 0 for p in sim["programs"].values() for v in p["violations"].values()))
    ok("sim_consec_ge3_seen", sim["totals"]["consec_ge3_days"] > 0)
    ok("sim_rotation_counts", all(
        p["completed"] + p["rests"] == 120 for p in sim["programs"].values()))
    ok("sim_split_3kinds", all(pid in PROGRAMS for pid in SPLIT_3KINDS) and len(SPLIT_3KINDS) == 3)
    # 6-1) 속성 불변식 5개 키 존재 + 전부 0
    inv_keys = ("under5_progression_violations", "postnight_incomplete_high_violations",
                "rotation_skip_violations", "catchup_violations", "monday_reset_violations", "buffer_violations")
    ok("sim_invariants_present_zero", all(all(p["violations"].get(k) == 0 for k in inv_keys)
                                          for p in sim["programs"].values()))
    # 6-2) 3~7일 장기 휴식 복귀 완충 규칙
    rb3 = adjust("off", 7.5, rest_days_before=3)
    rb2 = adjust("off", 7.5, rest_days_before=2)
    rb5 = adjust("off", 4.5, rest_days_before=5)
    rb7 = adjust("off", 7.5, rest_days_before=7)
    ok("buffer_3days_reduce_no_heavy", rb3["recommended"] == OPTION_REDUCE and rb3["return_buffer"] is True
       and rb3["allow_heavy_compound"] is False and rb3["progression_allowed"] is False)
    ok("buffer_2days_not_applied", rb2["recommended"] == OPTION_START and rb2["return_buffer"] is False)
    ok("buffer_5days_keeps_rest", rb5["recommended"] == OPTION_REST and rb5["return_buffer"] is True)
    ok("buffer_7days_boundary", rb7["return_buffer"] is True and rb7["recommended"] != OPTION_START)
    # 6-3) 장기 휴식이 생기는 수면 사이클로 120일 시뮬 — 완충 발동 + 위반 0
    sim_b = simulate_120d(pattern=_make_builtin_pattern(), anchor="2026-05-31", start_date="2026-12-29",
                          days=120, sleep_cycle=["<5h", "<5h", "<5h", "7h+"])
    ok("sim_buffer_triggered_zero_viol", sim_b["totals"]["buffer_days"] > 0 and sim_b["ok"] is True
       and all(p["violations"]["buffer_violations"] == 0 for p in sim_b["programs"].values()),
       "buffer_days=%s" % sim_b["totals"].get("buffer_days"))
    ok("sim_buffer_days_capped_reduce", sim_b["totals"]["buffer_days"] > 0
       and any(k.endswith("→ 30분으로 줄이기") for k in sim_b["decision_counts"]))

    # 7) 안내·롤백
    ok("notice", "의학적 진단" in NOTICE and "재활 처방" in NOTICE)
    prev = os.environ.get(ENV_FLAG)
    try:
        os.environ[ENV_FLAG] = "0"
        rb = adjust("off", 7.5)
        ok("rollback_disabled", rb.get("ok") is False and rb.get("disabled") is True)
    finally:
        if prev is None:
            os.environ.pop(ENV_FLAG, None)
        else:
            os.environ[ENV_FLAG] = prev

    return (len(msgs) == 0), checks, msgs


def _atomic_write(path: Path, obj: Any) -> str:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_name(path.name + ".lock")
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    with open(lock, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    return str(path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OpenGym 교번·수면 연동 0원 조절 규칙 엔진")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--date", default=None)
    ap.add_argument("--office", default="gwangan")
    ap.add_argument("--out", default=None)
    sub = ap.add_subparsers(dest="cmd")

    a1 = sub.add_parser("adjust", help="교번 1일 × 수면 1건 → 추천 1개")
    a1.add_argument("--shift", required=True, help="day|night|rest|off|standby|d1|d2 또는 주간·야간·비번·휴무")
    a1.add_argument("--sleep", default=None, help="수면 시간(예: 6.5) 또는 7h+|6~7h|5~6h|<5h|미입력")
    a1.add_argument("--bucket", default=None, choices=list(SLEEP_BUCKETS))
    a1.add_argument("--consecutive", type=int, default=0)
    a1.add_argument("--night-slept", default=None, choices=["yes", "no"])
    a1.add_argument("--date", default=None)
    a1.add_argument("--json", action="store_true")

    a2 = sub.add_parser("today", help="실제 교번 정본 오늘 근무로 5+ 케이스 점검")
    a2.add_argument("--date", default=None)
    a2.add_argument("--office", default="gwangan")
    a2.add_argument("--json", action="store_true")

    a3 = sub.add_parser("simulate-120d", help="120일 패턴 × 수면 5구간 전수 시뮬레이션")
    a3.add_argument("--start", default="2026-12-29")
    a3.add_argument("--office", default="gwangan")
    a3.add_argument("--out", default=argparse.SUPPRESS)
    a3.add_argument("--json", action="store_true", default=argparse.SUPPRESS)

    a = ap.parse_args(argv)

    if a.selftest:
        ok, n, msgs = run_selftest()
        print(json.dumps({"module": "opengym_shift_adjuster", "ok": ok, "tests": n,
                          "fail": msgs[:10], "version": VERSION}, ensure_ascii=False))
        return 0 if ok else 1

    if a.cmd == "adjust":
        sleep_val: Any = a.bucket or a.sleep
        if a.sleep is not None and a.bucket is None:
            try:
                sleep_val = float(a.sleep)
            except ValueError:
                sleep_val = a.sleep
        slept = None if a.night_slept is None else (a.night_slept == "yes")
        res = adjust(a.shift, sleep_val, sleep_bucket=a.bucket, consecutive_work_days=a.consecutive,
                     night_sleep_after_night=slept, date_key=a.date)
        print(json.dumps(res, ensure_ascii=False, indent=1 if a.json else None))
        if res.get("disabled"):
            return 0
        return 0 if res.get("ok") else 1

    if a.cmd == "today":
        res = today_check(a.date, office=a.office)
        if a.out:
            _atomic_write(Path(a.out), res)
        print(json.dumps(res, ensure_ascii=False, indent=1 if a.json else None))
        return 0 if res.get("ok") else 1

    if a.cmd == "simulate-120d":
        res = simulate_120d(office=a.office, start_date=a.start)
        if a.out:
            res["written"] = _atomic_write(Path(a.out), res)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print(json.dumps({"ok": res["ok"], "days": res["days"], "totals": res["totals"],
                              "total_violations": res["total_violations"],
                              "programs": {k: {"completed": v["completed"], "rests": v["rests"],
                                               "violations": v["total_violations"]}
                                           for k, v in res["programs"].items()},
                              "written": res.get("written")}, ensure_ascii=False))
        return 0 if res.get("ok") else 1

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
