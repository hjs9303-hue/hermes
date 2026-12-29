#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""study_auto_quiz_0tok.py — 공부앱(/study-v2/) 0원 자동 출제 엔진 (2026-12-29 슬롯4).

한 줄 요약
  부산교통공사 운전직(9급) 전용으로, AI 호출 없이 문제은행을 5등급으로 태깅하고
  오늘의 대표 10문제(핵심 3 + 유사 2 + 기초 1 + 이전 취약 2 + 오래된 단원 2),
  NCS 5문제(취약 2 + 순환 2 + 시간관리 1), 오답 복습(기본 3 · 상한 5)을 뽑는다.

절대 원칙
  · 0원(무토큰): LLM 호출 0회. 문제은행·오버레이·90단원·모의문제 JSON과 FSRS DB만 읽는다.
  · 기사급 유입 2중 차단: 태깅 단계(심화·기사급·미확인 제외) + 선택 단계(2차 게이트 재검사).
    후보가 부족해도 심화·기사급·범위 미확인·정답 미검증 문항을 절대 채워 넣지 않는다(빈칸으로 남긴다).
  · 연속 오답: 1회 쉬운 해설 → 2회 기초 그림·개념 → 3회 문제 반복 중단 + 기본서 단원 연결.
  · 틀린 이유 5종(선택): 몰랐어요 · 헷갈렸어요 · 계산 실수 · 잘못 읽었어요 · 시간 부족.
  · 투자 내용 0(금지어 게이트) · 안내 문구는 ~이다/~한다 명료체 · 면접 블라인드 경고 유지.
  · 쓰기는 자기 전용 출력(state/study_auto_quiz/)과 어댑터 정적 JSON(study-v2/data/auto_quiz.json)만.
    기존 라이브 HTML/JS/CSS 수정 0. delete=0(임시 파일은 os.replace로 원자 교체, 삭제 명령 없음).

롤백(1초)
  STUDY_AUTO_QUIZ_V1=0 → 아무것도 쓰지 않고 {"ok": true, "disabled": true, ...} rc 0.

CLI
  python3 ~/.hermes/scripts/study_auto_quiz_0tok.py --selftest
  python3 ~/.hermes/scripts/study_auto_quiz_0tok.py --build [--date 2026-12-29] [--mode basic|light|focus] [--dry-run] [--publish-adapter] [--json]
  python3 ~/.hermes/scripts/study_auto_quiz_0tok.py --tag-audit [--json] [--out 경로]
  python3 ~/.hermes/scripts/study_auto_quiz_0tok.py --map-textbook [--limit 10] [--json]
  python3 ~/.hermes/scripts/study_auto_quiz_0tok.py --wrong-reasons
  python3 ~/.hermes/scripts/study_auto_quiz_0tok.py --streak <qid> --count 3
  python3 ~/.hermes/scripts/study_auto_quiz_0tok.py --status

경로 override(시험용)
  STUDY_AUTO_QUIZ_DASH, STUDY_AUTO_QUIZ_STATE_DIR, STUDY_AUTO_QUIZ_DB
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Iterable

SCHEMA = "study_auto_quiz_0tok/v1"
VERSION = "1.0.0"
ENV_FLAG = "STUDY_AUTO_QUIZ_V1"

TIERS = ("핵심", "유사", "개념보충", "심화", "기사급", "미확인")
AUTO_TIERS = ("핵심", "유사", "개념보충")
EXCLUDED_TIERS = ("심화", "기사급", "미확인")

ALLOWED_SOURCE_KINDS = {"기본서_확인", "610제", "기계의진리"}
ALLOWED_SUBJECTS = {
    "기계재료", "기계공작법", "재료역학", "열역학", "유체역학",
    "기계설계", "유압기기", "기계일반", "전과목",
}
SUBJECT_VOLUME = {
    "기계재료": 1, "기계공작법": 2, "재료역학": 3, "열역학": 4,
    "유체역학": 5, "기계설계": 6, "유압기기": 7,
}
NCS_AREAS = ("의사소통능력", "수리능력", "문제해결능력", "자원관리능력", "정보능력")
CIRCLED = ("①", "②", "③", "④", "⑤")

# 하루 모드: 대표 / NCS / 오답 복습(기본 목표·상한) — HERMES_SHARED_RULES_V2 §2 그대로.
MODE_SPECS: dict[str, dict[str, Any]] = {
    "light": {
        "label": "가볍게",
        "rep": 5, "ncs": 2, "review_default": 2, "review_cap": 2,
        "rep_alloc": {"핵심": 1, "유사": 1, "개념보충": 1, "이전 취약": 1, "오래된 단원": 1},
        "ncs_alloc": {"취약": 1, "순환": 1, "시간관리": 0},
    },
    "basic": {
        "label": "기본",
        "rep": 10, "ncs": 5, "review_default": 3, "review_cap": 5,
        "rep_alloc": {"핵심": 3, "유사": 2, "개념보충": 1, "이전 취약": 2, "오래된 단원": 2},
        "ncs_alloc": {"취약": 2, "순환": 2, "시간관리": 1},
    },
    "focus": {
        "label": "집중",
        "rep": 20, "ncs": 10, "review_default": 10, "review_cap": 10,
        "rep_alloc": {"핵심": 6, "유사": 4, "개념보충": 2, "이전 취약": 4, "오래된 단원": 4},
        "ncs_alloc": {"취약": 4, "순환": 4, "시간관리": 2},
    },
}

# ── 261229-440: 시험 단계별 가변 출제 비율 (초반 6:4 / 중반 5:5 / D-30 2:8) ──
# 롤백: AUTO_QUIZ_DYNAMIC_V1=0 (고정 6:4) · 시험일은 STUDY_EXAM_DATE 로 교체 가능.
AUTO_QUIZ_DYNAMIC_ENV = "AUTO_QUIZ_DYNAMIC_V1"
EXAM_DATE_DEFAULT = "2027-05-15"


def _dynamic_ratio_on() -> bool:
    v = str(os.environ.get(AUTO_QUIZ_DYNAMIC_ENV, "1")).strip().lower()
    return v not in ("0", "false", "off", "no", "")


def exam_dday(date_key: str) -> int | None:
    """시험일(기본 2027-05-15, STUDY_EXAM_DATE 로 교체)까지 남은 일수."""
    raw = os.environ.get("STUDY_EXAM_DATE", EXAM_DATE_DEFAULT).strip()
    try:
        return (dt.date.fromisoformat(raw) - dt.date.fromisoformat(date_key)).days
    except Exception:
        return None


def stage_ratio(date_key: str) -> tuple[int, int, str]:
    """(신규, 유지, 단계) — 초반 6:4 · 중반 5:5 · 시험 30일 전부터 2:8."""
    d = exam_dday(date_key)
    if d is None or d > 60:
        return 6, 4, "초반"
    if d > 30:
        return 5, 5, "중반"
    return 2, 8, "D-30"


def _split_count(base: list[int], want: int) -> list[int]:
    s = sum(base)
    if want <= 0:
        return [0] * len(base)
    if s <= 0:
        return [want] + [0] * (len(base) - 1)
    raw = [want * v / s for v in base]
    out = [int(x) for x in raw]
    rem = want - sum(out)
    order = sorted(range(len(base)), key=lambda i: (-(raw[i] - out[i]), i))
    for i in order[:max(0, rem)]:
        out[i] += 1
    return out


def dynamic_rep_alloc(spec: dict[str, Any], date_key: str) -> dict[str, int]:
    """MODE_SPECS rep_alloc 총량은 유지하고, 신규(핵심·유사·개념보충):유지(이전 취약·오래된 단원)
    비율만 시험 단계(초반 6:4 / 중반 5:5 / D-30 2:8)에 맞춰 다시 나눈다."""
    base_d = dict(spec.get("rep_alloc") or {})
    if not _dynamic_ratio_on():
        return base_d
    new_keys = ("핵심", "유사", "개념보충")
    keep_keys = ("이전 취약", "오래된 단원")
    total = int(sum(int(base_d.get(k, 0)) for k in new_keys + keep_keys))
    if total <= 0:
        return base_d
    nr, kr, _lab = stage_ratio(date_key)
    new_total = int(round(total * nr / float(nr + kr)))
    keep_total = total - new_total
    nv = _split_count([int(base_d.get(k, 0)) for k in new_keys], new_total)
    kv = _split_count([int(base_d.get(k, 0)) for k in keep_keys], keep_total)
    out = dict(base_d)
    for k, v in zip(new_keys, nv):
        out[k] = v
    for k, v in zip(keep_keys, kv):
        out[k] = v
    return out


# 틀린 이유 5종(선택) — 라벨 그대로가 계약이다.
WRONG_REASONS: dict[str, dict[str, str]] = {
    "몰랐어요": {"code": "unknown", "action": "기본서", "hint": "기본서 해당 단원을 먼저 읽는다."},
    "헷갈렸어요": {"code": "confused", "action": "비교표", "hint": "비슷한 개념을 비교표로 나란히 놓는다."},
    "계산 실수": {"code": "calc_slip", "action": "과정", "hint": "공식 대입과 단위 변환 과정을 한 줄씩 다시 쓴다."},
    "잘못 읽었어요": {"code": "misread", "action": "조건 강조", "hint": "조건과 부정 표현에 밑줄을 그어 다시 읽는다."},
    "시간 부족": {"code": "time_short", "action": "시간 제한", "hint": "같은 유형을 시간 제한을 두고 다시 푼다."},
}
WRONG_REASON_LABELS = tuple(WRONG_REASONS.keys())

# 연속 오답 3단 — 3회는 문제 반복 중단 + 기본서 단원 연결.
CONSECUTIVE_WRONG_STEPS: dict[int, dict[str, Any]] = {
    1: {"step": 1, "action": "쉬운 해설", "label": "1회 — 쉬운 해설",
        "guide": "같은 문제를 쉬운 말 해설로 한 번 더 짚는다.",
        "homework": "해설을 읽고 한 줄로 요약한다.", "stop_problem_loop": False},
    2: {"step": 2, "action": "기초 그림·개념", "label": "2회 — 기초 그림·개념",
        "guide": "기초 개념과 그림(도식)으로 되돌아간다.",
        "homework": "기본서 단원의 그림과 개념 요약을 본다.", "stop_problem_loop": False},
    3: {"step": 3, "action": "기본서 전환", "label": "3회 — 문제 반복 중단 · 기본서 전환",
        "guide": "문제 반복을 멈추고 기본서 해당 단원으로 넘어간다.",
        "homework": "기본서 단원 본문을 읽고 확인문제를 푼다.", "stop_problem_loop": True},
}

INTERVIEW_BLIND_NOTICE = (
    "면접 답변과 예시에는 '가족이 공사 현직'이라는 사실을 언급하지 않는다(블라인드 평가)."
)
STYLE_RULE = "~이다/~한다 명료체 (존댓말·구어체 금지)"
INVESTMENT_ZERO = "투자 내용 0건 (금지어 게이트를 통과한 문항만 낸다)"

# 투자 '콘텐츠'만 잡는다. 공학 문제의 '투자율(자기적 성질)'·'보기 옵션'은 잡지 않는다.
INVESTMENT_RE = re.compile(
    r"(주식\s*투자|주식시장|코인|비트코인|이더리움|ETF|배당금|매수|매도|레버리지|"
    r"시가총액|펀드|채권\s*투자|포트폴리오\s*리밸런싱|차트\s*분석|선물\s*거래|옵션\s*거래|"
    r"PER\s*배수|PBR|수익률\s*순위|종목\s*추천)",
    re.IGNORECASE,
)
# 기사급 자격증 키워드 — 문제·출처에 드러나면 즉시 기사급.
ENGINEER_RE = re.compile(r"(기계기사|산업기사|기술사|건축기사|전기기사|일반기사|기사\s*자격)")
# 기존 해요체 해설 탐지(보고용, 데이터는 건드리지 않는다).
HAEYO_RE = re.compile(r"(에요|예요|해요|습니다|입니다)")


def is_enabled() -> bool:
    return str(os.environ.get(ENV_FLAG, "1")).strip() != "0"


@dataclasses.dataclass
class Paths:
    dash: Path
    state_dir: Path

    @property
    def data(self) -> Path:
        return self.dash / "data"

    @property
    def bank(self) -> Path:
        return self.data / "study_question_bank.json"

    @property
    def overlay(self) -> Path:
        return self.data / "study_jinri_overlay.json"

    @property
    def units(self) -> Path:
        return self.data / "study_90units.json"

    @property
    def mock(self) -> Path:
        return self.dash / "static" / "study_modules" / "data" / "study_mock_units.json"

    @property
    def wrong(self) -> Path:
        return self.data / "study_wrong_notes.json"

    @property
    def attempts(self) -> Path:
        return self.data / "study_attempts.json"

    @property
    def review_db(self) -> Path:
        return self.data / "study_review.db"

    @property
    def interview_pack(self) -> Path:
        return self.dash / "study-v2" / "subjects" / "interview.json"

    @property
    def adapter_out(self) -> Path:
        return self.dash / "study-v2" / "data" / "auto_quiz.json"

    @property
    def history(self) -> Path:
        return self.state_dir / "history.json"

    @property
    def law_hash(self) -> Path:
        return Path(os.environ.get("STUDY_AUTO_QUIZ_LAW_HASH",
                                   str(Path.home() / ".hermes/state/rail_law_hash.json")))

    @property
    def out(self) -> Path:
        return self.state_dir / "current.json"

    @classmethod
    def from_env(cls, dash: str | os.PathLike | None = None,
                 state_dir: str | os.PathLike | None = None) -> "Paths":
        home = Path(os.environ.get("STUDY_AUTO_QUIZ_HOME", str(Path.home())))
        d = Path(dash) if dash else Path(
            os.environ.get("STUDY_AUTO_QUIZ_DASH", str(home / ".hermes/services/runtime/dashboard"))
        )
        s = Path(state_dir) if state_dir else Path(
            os.environ.get("STUDY_AUTO_QUIZ_STATE_DIR", str(home / ".hermes/state/study_auto_quiz"))
        )
        return cls(dash=d, state_dir=s)


# ───────────────────────── 파일 입출력(읽기 전용 입력 + 원자 쓰기) ─────────────────────────
def _load_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, UnicodeDecodeError):
        return default


def atomic_write_json(path: Path, obj: Any) -> str:
    """flock → temp → fsync → os.replace 원자 교체(원본 삭제 명령 없음)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_name(path.name + ".lock")
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    with open(lock, "a+", encoding="utf-8") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    return str(path)


# ───────────────────────── 태깅(5등급 + 제외군) ─────────────────────────
def _ov_entry(ov_map: Any, qid: str) -> dict[str, Any]:
    if not isinstance(ov_map, dict):
        return {}
    e = ov_map.get(qid)
    return e if isinstance(e, dict) else {}


def _safe_int(v: Any, default: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError, OverflowError):
        return default


def resolve_answer_index(answer: Any, choices: Any) -> int:
    """정답 표기(①~⑤, 1~5, 보기 원문) → 보기 인덱스. 검증 실패는 -1."""
    ans = str(answer or "").strip()
    if not ans or not isinstance(choices, (list, tuple)) or not choices:
        return -1
    for i, c in enumerate(choices):
        if str(c or "").strip() == ans:
            return i
    if ans in CIRCLED:
        i = CIRCLED.index(ans)
        return i if i < len(choices) else -1
    if re.fullmatch(r"[1-5]", ans):
        i = int(ans) - 1
        return i if i < len(choices) else -1
    for i, c in enumerate(choices):
        if str(c or "").strip().startswith(ans):
            return i
    return -1


# ───────────────────────── 정답↔해설 0원 교차검사 ─────────────────────────
# 해설이 정답 번호를 직접 밝힌 문장만 본다: "정답은 ③", "③가 정답이다", "정답 ⑤는", "답은 ⑤".
_ANS_STMT_RE = re.compile(
    r"(?:정답|답)\s*(?:은|는)?\s*[:：]?\s*([①②③④⑤])(?:\s*번)?"
    r"|([①②③④⑤])\s*(?:가|이|번)?\s*(?:정답|답)(?:이다|입니다|인|\s*[.。]|\s|$)"
    r"|정답\s+([①②③④⑤])(?:\s*번)?\s*는"
)
_ANS_NEG_RE = re.compile(r"(정답|답)(이|은|는)?\s*(?:아니|아닌|아니게|될\s*수\s*없|없)")
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+|\n+")


def answer_explain_check(q: dict[str, Any]) -> dict[str, Any]:
    """해설이 정답 번호를 밝힌 문장과 저장된 answer가 다르면 mismatch=True.

    해설이 번호를 밝히지 않으면 checked=False(통과). 평가 문장이 '정답이 아니다' 같은
    부정 문장이면 판단에서 뺀다. 0원·결정적 순수 계산."""
    stored = resolve_answer_index(q.get("answer"), q.get("choices"))
    ex = str(q.get("explain") or "")
    out: dict[str, Any] = {"checked": False, "mismatch": False, "stored_index": stored,
                           "stated_index": -1, "stated": "", "sentence": ""}
    if stored < 0 or not ex:
        return out
    for sent in _SENT_SPLIT_RE.split(ex):
        s = sent.strip()
        if not s or ("정답" not in s and "답은" not in s and "답이" not in s):
            continue
        m = _ANS_STMT_RE.search(s)
        if not m:
            continue
        ch = m.group(1) or m.group(2) or m.group(3) or ""
        if not ch or ch not in CIRCLED:
            continue
        if _ANS_NEG_RE.search(s) and not re.search(r"(?:정답|답)\s*(?:은|는)?\s*[:：]?\s*[①②③④⑤]", s):
            continue
        out.update({"checked": True, "stated": ch, "stated_index": CIRCLED.index(ch), "sentence": s[:200]})
    if out["checked"]:
        out["mismatch"] = out["stated_index"] != stored
    return out


# ───────────────────────── 법령 개정 해시 자동 보류 ─────────────────────────
LAW_NAMES = ("철도안전법", "도시철도법", "지방공기업법")


def load_law_state(path: Path | str | None = None) -> dict[str, Any]:
    """rail_law_hash.json(해시 스냅샷) 읽기 — last_changed에 오른 법령은 개정 확인 전 자동 보류."""
    p = Path(path) if path else Path(os.environ.get(
        "STUDY_AUTO_QUIZ_LAW_HASH", str(Path.home() / ".hermes/state/rail_law_hash.json")))
    d = _load_json(p, {})
    if not isinstance(d, dict):
        return {"available": False, "path": str(p), "checked_at": "", "laws": {}, "last_changed": []}
    return {"available": True, "path": str(p), "checked_at": str(d.get("checked_at") or ""),
            "laws": d.get("laws") if isinstance(d.get("laws"), dict) else {},
            "last_changed": [str(x) for x in (d.get("last_changed") or [])]}


def law_name_for_section(section: Any) -> str:
    s = str(section or "")
    for name in LAW_NAMES:
        if name in s:
            return name
    return ""


def law_guard_status(section: Any, law_state: dict[str, Any] | None = None) -> dict[str, Any]:
    """법령 문제 1건의 보류 여부. 개정 해시가 바뀐 법령(last_changed)이면 held=True."""
    name = law_name_for_section(section)
    if not name:
        return {"law": "", "held": False, "reason": ""}
    st = law_state if isinstance(law_state, dict) else load_law_state()
    if name in [str(x) for x in (st.get("last_changed") or [])]:
        return {"law": name, "held": True, "reason": "law_hash_changed:" + name}
    return {"law": name, "held": False, "reason": ""}


def calc_complex(q: dict[str, Any]) -> bool:
    t = str(q.get("q") or "")
    digits = len(re.findall(r"\d", t))
    has_dan = ("[단," in t) or ("단," in t and ("=" in t or "구하" in t))
    return (has_dan and digits >= 3) or (len(t) >= 160 and digits >= 8) or t.count("=") >= 2


def is_engineer_grade(q: dict[str, Any], ov_entry: dict[str, Any] | None = None) -> bool:
    """기사급 판정 — 키워드 또는 (tier 3 + 복잡 계산)."""
    o = ov_entry or {}
    text = str(q.get("q") or "") + " " + str(q.get("source") or "")
    if ENGINEER_RE.search(text):
        return True
    tier_n = _safe_int(o.get("tier"), 0)
    t = str(q.get("q") or "")
    if tier_n == 3 and len(t) >= 150 and len(re.findall(r"\d", t)) >= 8 and calc_complex(q):
        return True
    return False


def tag_question(q: dict[str, Any], ov_map: Any, law_state: dict[str, Any] | None = None) -> tuple[str, str]:
    """문항 1개 → (등급, 사유). 등급은 TIERS 중 하나."""
    if not isinstance(q, dict):
        return "미확인", "bad_item"
    qid = str(q.get("id") or "")
    o = _ov_entry(ov_map, qid)

    # 1) 미확인 — 검증 불가·비활성·범위 밖
    if q.get("needs_rewrite"):
        return "미확인", "needs_rewrite"
    if resolve_answer_index(q.get("answer"), q.get("choices")) < 0:
        return "미확인", "answer_unverified"
    # 1-1) 정답↔해설 불일치 0원 교차검사 → 재검증 보류
    if answer_explain_check(q)["mismatch"]:
        return "미확인", "answer_explain_mismatch"
    # 1-2) 법령 개정 해시 변경분 자동 보류
    law_g = law_guard_status(q.get("section") or q.get("unit"), law_state)
    if law_g["held"]:
        return "미확인", law_g["reason"]
    if o.get("active") is False:
        return "미확인", "inactive:" + str(o.get("excluded_reason") or o.get("status") or "")
    sk = str(q.get("source_kind") or "")
    if sk not in ALLOWED_SOURCE_KINDS:
        return "미확인", "scope_unknown"
    if str(q.get("subject") or "") not in ALLOWED_SUBJECTS:
        return "미확인", "scope_unknown"

    # 2) 기사급 — 키워드·복잡 계산 먼저
    if is_engineer_grade(q, o):
        if ENGINEER_RE.search(str(q.get("q") or "") + " " + str(q.get("source") or "")):
            return "기사급", "keyword"
        return "기사급", "calc_complex"

    tier_n = _safe_int(o.get("tier"), 0)

    # 3) 심화(우선순위 낮음)
    if tier_n == 3:
        return "심화", "tier3"

    # 4) 개념보충 — 기본서 확인문제
    if sk == "기본서_확인":
        return "개념보충", "textbook_check"

    # 5) 유사 — 복제 변형 또는 tier 2
    if q.get("duplicate_role") == "dup":
        return "유사", "duplicate_variant"
    if tier_n == 2:
        return "유사", "tier2"

    # 6) 핵심 — tier 1
    if tier_n == 1:
        return "핵심", "tier1"
    return "미확인", "no_rule"


def banned_investment(text: Any) -> bool:
    return bool(INVESTMENT_RE.search(str(text or "")))


def _item_text(q: dict[str, Any]) -> str:
    ch = q.get("choices") or []
    ch_txt = " ".join(str(c) for c in ch) if isinstance(ch, (list, tuple)) else ""
    return " ".join([
        str(q.get("q") or ""), str(q.get("explain") or ""), ch_txt, str(q.get("source") or ""),
    ])


def second_gate(q: dict[str, Any], ov_map: Any, tier: str, tag_reason: str,
                law_state: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    """선택 단계 2차 게이트 — 태깅을 믿지 않고 원문으로 한 번 더 막는다."""
    reasons: list[str] = []
    if tier not in AUTO_TIERS:
        reasons.append("tier_excluded:" + str(tier))
    o = _ov_entry(ov_map, str(q.get("id") or ""))
    if q.get("needs_rewrite"):
        reasons.append("needs_rewrite")
    if resolve_answer_index(q.get("answer"), q.get("choices")) < 0:
        reasons.append("answer_unverified")
    if answer_explain_check(q)["mismatch"]:
        reasons.append("answer_explain_mismatch")
    law_g = law_guard_status(q.get("section") or q.get("unit"), law_state)
    if law_g["held"]:
        reasons.append(law_g["reason"])
    if o.get("active") is False:
        reasons.append("inactive")
    if str(q.get("source_kind") or "") not in ALLOWED_SOURCE_KINDS:
        reasons.append("scope_unknown")
    if str(q.get("subject") or "") not in ALLOWED_SUBJECTS:
        reasons.append("scope_unknown")
    if is_engineer_grade(q, o):
        reasons.append("engineer_grade")
    if banned_investment(_item_text(q)):
        reasons.append("investment_banned")
    return (len(reasons) == 0), reasons


# ───────────────────────── 기본서 단원 링크 매핑 ─────────────────────────
def build_unit_index(units_doc: Any) -> dict[str, Any]:
    units: list[dict[str, Any]] = []
    if isinstance(units_doc, dict):
        for v in units_doc.get("volumes") or []:
            if not isinstance(v, dict):
                continue
            vol = v.get("vol") if v.get("vol") is not None else v.get("volume")
            vtitle = str(v.get("title") or "")
            for u in v.get("units") or []:
                if not isinstance(u, dict):
                    continue
                keywords = u.get("keywords") or []
                if not isinstance(keywords, list):
                    keywords = []
                aliases = u.get("aliases_610") or []
                if not isinstance(aliases, list):
                    aliases = []
                units.append({
                    "unit_id": str(u.get("unit_id") or ""),
                    "vol": vol,
                    "volume_title": vtitle,
                    "unit_no": u.get("unit_no"),
                    "title": str(u.get("title") or ""),
                    "title_main": str(u.get("title_main") or ""),
                    "aliases": [str(a) for a in aliases if str(a or "").strip()],
                    "keywords": [str(k) for k in keywords if str(k or "").strip()],
                })
    by_title = {u["title"]: u for u in units if u["title"]}
    by_id = {u["unit_id"]: u for u in units if u["unit_id"]}
    kw_map: dict[str, set[str]] = defaultdict(set)
    for u in units:
        for k in [u["title_main"], *u["aliases"], *u["keywords"]]:
            k = str(k or "").strip()
            if len(k) >= 2:
                kw_map[k].add(u["unit_id"])
    return {"units": units, "by_title": by_title, "by_id": by_id, "kw": dict(kw_map)}


def _unit_link(u: dict[str, Any], confidence: str) -> dict[str, Any]:
    vol = u.get("vol")
    uid = u.get("unit_id") or ""
    return {
        "confidence": confidence,
        "unit_id": uid,
        "volume": vol,
        "volume_title": u.get("volume_title") or "",
        "unit_title": u.get("title") or "",
        "label": f"{vol}권 {u.get('volume_title') or ''} · {u.get('title') or ''}".strip(" ·"),
        "api_url": f"/api/study/units?volume={vol}&unit={uid}",
        "app_href": f"/study-v2/?subject=mechanical&vol={vol}&unit={uid}",
        "app_href_note": "study-v2에는 아직 unit 딥링크 핸들러가 없다. 어댑터 설계(3줄)로 여는 링크이며, 지금 당장 동작하는 링크는 api_url이다.",
    }


def map_textbook(q: dict[str, Any], unit_index: dict[str, Any]) -> dict[str, Any] | None:
    """문항 → 기본서 단원 링크. direct(단원명 일치) → keyword(개념어 최장 일치) → volume(권 폴백)."""
    if not unit_index or not isinstance(q, dict):
        return None
    by_title = unit_index.get("by_title") or {}
    by_id = unit_index.get("by_id") or {}
    kw_map = unit_index.get("kw") or {}

    unit_name = str(q.get("unit") or "").strip()
    if unit_name in by_title:
        return _unit_link(by_title[unit_name], "direct")

    # 키워드 매칭: 먼저 unit+q 앞부분(문제 맥락), 없으면 해설 앞부분까지.
    contexts = [
        unit_name + " " + str(q.get("q") or "")[:120],
        str(q.get("q") or "")[:200] + " " + str(q.get("explain") or "")[:180],
    ]
    for text in contexts:
        best_uid, best_len = "", 0
        for kw, uids in kw_map.items():
            if len(uids) != 1:
                continue
            if kw in text and len(kw) > best_len:
                best_uid, best_len = next(iter(uids)), len(kw)
        if best_uid and best_uid in by_id:
            return _unit_link(by_id[best_uid], "keyword")

    # 권 폴백 — 과목 → 기본서 권
    vol = SUBJECT_VOLUME.get(str(q.get("subject") or ""))
    if vol is None:
        m = re.search(r"기본서\s*(\d+)\s*권", str(q.get("book") or ""))
        if m:
            vol = _safe_int(m.group(1), 0) or None
    if vol is None:
        return None
    for u in unit_index.get("units") or []:
        if str(u.get("vol")) == str(vol):
            return {
                "confidence": "volume",
                "unit_id": "",
                "volume": vol,
                "volume_title": u.get("volume_title") or "",
                "unit_title": "",
                "label": f"{vol}권 {u.get('volume_title') or ''} (단원 미매칭 — 권 단위 링크)".strip(),
                "api_url": f"/api/study/units?volume={vol}",
                "app_href": f"/study-v2/?subject=mechanical&vol={vol}",
                "app_href_note": "단원 자동 매칭 실패로 권 단위 링크를 돌려준다.",
            }
    return None


# ───────────────────────── 연속 오답 · 틀린 이유 5종 ─────────────────────────
def wrong_streak_action(wrong_count: Any, q: dict[str, Any] | None = None,
                        unit_index: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """연속 오답 n회 → 단계 행동. 0/없음이면 None."""
    try:
        n = int(wrong_count)
    except (TypeError, ValueError, OverflowError):
        return None
    if n <= 0:
        return None
    step = 1 if n == 1 else (2 if n == 2 else 3)
    out = dict(CONSECUTIVE_WRONG_STEPS[step])
    out["wrong_count"] = n
    out["textbook"] = None
    if step == 3 and q is not None and unit_index is not None:
        out["textbook"] = map_textbook(q, unit_index)
    return out


def list_wrong_reasons() -> list[dict[str, str]]:
    return [{"label": k, **v} for k, v in WRONG_REASONS.items()]


def normalize_wrong_reason(label: Any) -> dict[str, str] | None:
    s = str(label or "").strip()
    if s in WRONG_REASONS:
        return {"label": s, **WRONG_REASONS[s]}
    return None


# ───────────────────────── 데이터 로딩 ─────────────────────────
def load_dataset(paths: Paths) -> dict[str, Any]:
    bank_doc = _load_json(paths.bank, {})
    bank = bank_doc.get("items") if isinstance(bank_doc, dict) else bank_doc
    if not isinstance(bank, list):
        bank = []
    ov = _load_json(paths.overlay, {})
    if not isinstance(ov, dict):
        ov = {}
    units_doc = _load_json(paths.units, {})
    mock = _load_json(paths.mock, {})
    if not isinstance(mock, dict):
        mock = {}
    wrong_doc = _load_json(paths.wrong, {})
    wrong_items = wrong_doc.get("items") if isinstance(wrong_doc, dict) else wrong_doc
    if not isinstance(wrong_items, dict):
        wrong_items = {}
    att_doc = _load_json(paths.attempts, {})
    attempts = att_doc.get("items") if isinstance(att_doc, dict) else att_doc
    if not isinstance(attempts, list):
        attempts = []
    return {
        "bank": bank, "overlay": ov, "units": units_doc, "mock": mock,
        "wrong_items": wrong_items, "attempts": attempts,
    }


def load_fsrs_due(db_path: Path, now_utc_iso: str, limit: int = 30) -> list[dict[str, Any]]:
    """FSRS 기한 도래 카드 — 읽기 전용(mode=ro)."""
    p = Path(db_path)
    if not p.is_file():
        return []
    try:
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            rows = con.execute(
                "SELECT qid, subject, due, stability, last_rating FROM fsrs_cards "
                "WHERE due <= ? ORDER BY due ASC LIMIT ?",
                (now_utc_iso, int(limit)),
            ).fetchall()
        finally:
            con.close()
        return [{"qid": r[0], "subject": r[1], "due": r[2], "stability": r[3], "last_rating": r[4]}
                for r in rows if r and r[0]]
    except Exception:  # noqa: BLE001 — DB 잠금·손상 시 조용히 0건
        return []


def load_history(path: Path) -> dict[str, Any]:
    h = _load_json(path, {})
    if not isinstance(h, dict):
        h = {}
    if not isinstance(h.get("dates"), dict):
        h["dates"] = {}
    return h


def seen_recent(history: dict[str, Any], date_key: str, days: int = 7) -> set[str]:
    """오늘 기준 직전 7일 안에 낸 qid — 오늘 다시 내지 않는다."""
    try:
        today = dt.date.fromisoformat(date_key)
    except ValueError:
        return set()
    seen: set[str] = set()
    for d, rec in (history.get("dates") or {}).items():
        try:
            dd = dt.date.fromisoformat(d)
        except ValueError:
            continue
        delta = (today - dd).days
        if 0 < delta <= days and isinstance(rec, dict):
            seen.update(str(x) for x in (rec.get("qids") or []))
    return seen


# ───────────────────────── 선택 로직 ─────────────────────────
def _pseudo_key(seed: str, text: str) -> str:
    return hashlib.md5((seed + "|" + str(text)).encode("utf-8")).hexdigest()


def build_shortage_notices(shortages: list[dict[str, Any]], unit_index: dict[str, Any],
                           pool: list[dict[str, Any]], used_ids: set[str],
                           data: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """후보 부족 시 빈 슬롯을 억지로 채우지 않고 '부족 사유 + 대체 단원 선택'을 정직하게 알린다."""
    if not shortages:
        return []
    unused = [r for r in (pool or []) if r.get("id") not in (used_ids or set())]
    alt_units: list[str] = []
    if isinstance(unit_index, dict):
        counts: dict[str, int] = {}
        for r in unused:
            t = str((r.get("q") or {}).get("unit") or "")
            if t:
                counts[t] = counts.get(t, 0) + 1
        for u in unit_index.get("units") or []:
            t = str((u or {}).get("title") or "")
            if t and counts.get(t) and t not in alt_units:
                alt_units.append(str((u or {}).get("title_main") or t))
            if len(alt_units) >= 3:
                break
    out: list[dict[str, Any]] = []
    for s in shortages or []:
        slot = str(s.get("slot") or "")
        want = _safe_int(s.get("want"), 0)
        got = _safe_int(s.get("got"), 0)
        missing = max(0, want - got)
        if slot.startswith("NCS"):
            reason = "같은 날 이미 낸 문항과 7일 안에 낸 문항을 다시 넣지 않았고, 정답 미검증 문항도 넣지 않았기 때문이다."
            alt = "다음 순서 NCS 영역(" + ", ".join(NCS_AREAS[:2]) + ")에서 보충한다."
        else:
            reason = ("7일 안에 낸 문항과 같은 유사 묶음을 다시 넣지 않았고, "
                      "기사급·심화·미확인 문항으로 빈 자리를 채우지 않았기 때문이다.")
            if alt_units:
                alt = "대체 단원으로 보충할 수 있다: " + ", ".join(alt_units[:2]) + "."
            else:
                alt = "남은 대체 단원 후보도 없어 다음 날 다시 채운다."
        msg = "%s 자리가 %d개 중 %d개만 찼다(부족 %d개). %s %s" % (slot, want, got, missing, reason, alt)
        out.append({"slot": slot, "want": want, "got": got, "missing": missing,
                    "reason": reason, "alternative": alt, "message": msg})
    return out


def _ncs_area(section: Any) -> str:
    s = str(section or "")
    for a in NCS_AREAS:
        if a in s:
            return a
    if "의사소통" in s:
        return "의사소통능력"
    if "수리" in s or "자료해석" in s:
        return "수리능력"
    if "문제해결" in s:
        return "문제해결능력"
    if "자원관리" in s:
        return "자원관리능력"
    if "정보" in s:
        return "정보능력"
    return "기타"


def _reason(slot: str, evidence: dict[str, Any] | None = None) -> tuple[str, str]:
    ev = evidence or {}
    if slot == "핵심":
        return "core_tier1", "오늘 개념의 핵심 문제다. 반복 출제 1순위 문제에서 뽑았다."
    if slot == "유사":
        return "similar_variant", "핵심 문제와 같은 유형의 변형 문제다. 같은 묶음에서는 세션당 1개만 낸다."
    if slot == "개념보충":
        return "concept_check", "기본서 확인문제다. 오늘 개념을 짧게 점검한다."
    if slot == "이전 취약":
        n = _safe_int(ev.get("wrong_count"), 0)
        if n > 0:
            return "weak_wrong", f"이전에 {n}번 틀린 문항이다. 오답 기록에서 먼저 꺼냈다."
        return "weak_wrong", "취약 단원 문항이다. 오답·취약 기록에서 먼저 꺼냈다."
    if slot == "오래된 단원":
        d = ev.get("stale_days")
        if d is None:
            return "stale_unit", "한 번도 풀지 않은 단원이다. 오래된 단원부터 채웠다."
        return "stale_unit", f"{d}일 동안 보지 않은 단원이다. 오래된 단원부터 채웠다."
    if slot == "취약":
        return "ncs_weak_area", "NCS 최근 약한 영역에서 뽑았다."
    if slot == "순환":
        return "ncs_cycle", "NCS 5개 영역을 돌아가며 보는 순환 차례다."
    if slot == "시간관리":
        return "ncs_time", "시간이 부족하기 쉬운 자원관리 유형이다. 시간 제한으로 다시 푼다."
    if slot == "오답 복습":
        return "review_due", "복습 예정일이 지난 오답이다. FSRS 간격을 그대로 쓴다."
    return "auto", "오늘 자동 출제 규칙으로 뽑았다."


def _wrong_ranking(data: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """오답노트 → (qid, {wrong_count, ...}) 정렬: 많이 틀린 순."""
    wr = data.get("wrong_items") or {}
    rows: list[tuple[str, dict[str, Any]]] = []
    if isinstance(wr, dict):
        for qid, it in wr.items():
            if not isinstance(it, dict):
                continue
            wc = _safe_int(it.get("wrong_count") or it.get("count") or it.get("wrong") or 1, 1)
            rows.append((str(qid), {
                "wrong_count": max(1, wc),
                "last_ts": str(it.get("last_ts") or it.get("updated_at") or ""),
            }))
    rows.sort(key=lambda x: (-x[1]["wrong_count"], x[1]["last_ts"]))
    return rows


def _unit_last_seen(data: dict[str, Any], unit_index: dict[str, Any]) -> dict[str, dt.date]:
    last: dict[str, dt.date] = {}
    for a in data.get("attempts") or []:
        if not isinstance(a, dict):
            continue
        uid = str(a.get("unit") or "")
        if not uid:
            title = str(a.get("section") or "")
            u = (unit_index.get("by_title") or {}).get(title)
            uid = u["unit_id"] if u else ""
        if not uid:
            continue
        ds = str(a.get("date") or str(a.get("ts") or "")[:10])
        try:
            dd = dt.date.fromisoformat(ds[:10])
        except ValueError:
            continue
        if uid not in last or dd > last[uid]:
            last[uid] = dd
    return last


def _ncs_weak_areas(data: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """NCS 영역별 시도 정답률 → 약한 영역 순. 시도 기록이 없으면 빈 목록."""
    stats: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # [ok, total]
    for a in data.get("attempts") or []:
        if not isinstance(a, dict):
            continue
        subj = str(a.get("subject") or "")
        sec = str(a.get("section") or "")
        if subj != "ncs" and not any(k in sec for k in ("수리 ·", "자료해석", "문제해결 ·", "의사소통 ·", "자원관리 ·", "정보 ·")):
            continue
        area = _ncs_area(sec)
        if area == "기타":
            area = _ncs_area(a.get("unit") or "")
        if area == "기타":
            continue
        stats[area][1] += 1
        if a.get("ok") is True:
            stats[area][0] += 1
    ranked = []
    for area in NCS_AREAS:
        ok, total = stats.get(area, [0, 0])
        wrong = total - ok
        acc = (ok / total) if total else None
        ranked.append((wrong, -(acc if acc is not None else -1), area, total, acc))
    # 틀린 적 있는 영역 먼저(많이 틀린 순), 다음은 시도 수 적은 순.
    ranked.sort(key=lambda r: (-r[0], r[1], r[3], NCS_AREAS.index(r[2])))
    weak = [r[2] for r in ranked if r[0] > 0]
    meta = {r[2]: {"attempts": r[3], "accuracy": None if r[4] is None else round(r[4], 3), "wrong": r[0]}
            for r in ranked}
    return weak, meta


def _ok_ncs(x: Any) -> bool:
    if not isinstance(x, dict):
        return False
    if not str(x.get("q") or "").strip():
        return False
    ch = x.get("choices")
    if not isinstance(ch, (list, tuple)) or sum(1 for c in ch if str(c or "").strip()) < 2:
        return False
    return bool(str(x.get("a") or x.get("answer") or "").strip())


def build_plan(date_key: str | None = None, mode: str = "basic", *,
               paths: Paths | None = None, data: dict[str, Any] | None = None,
               history: dict[str, Any] | None = None,
               fsrs_due: list[dict[str, Any]] | None = None,
               now: dt.datetime | None = None) -> dict[str, Any]:
    """0원 자동 출제 1회분 계획을 만든다(순수 계산 · 파일 쓰기 없음)."""
    if not is_enabled():
        return {"ok": False, "disabled": True, "env": ENV_FLAG + "=0", "schema": SCHEMA}
    if mode not in MODE_SPECS:
        raise ValueError(f"unknown mode: {mode}")
    spec = MODE_SPECS[mode]
    paths = paths or Paths.from_env()
    data = data if data is not None else load_dataset(paths)
    history = history if history is not None else {}
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    date_key = date_key or now.date().isoformat()
    try:
        day_dt = dt.date.fromisoformat(date_key)
    except ValueError as exc:
        raise ValueError(f"bad date: {date_key}") from exc

    bank = data.get("bank") or []
    ov_map = data.get("overlay") or {}
    unit_index = build_unit_index(data.get("units") or {})
    seen7 = seen_recent(history, date_key, 7)
    law_state = load_law_state(paths.law_hash)

    # ── 1) 전수 태깅 + 2차 게이트 통과 풀 ──
    tier_map: dict[str, tuple[str, str]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    eligible: list[dict[str, Any]] = []
    excluded_counts: Counter = Counter()
    explain_mismatch_excluded = 0
    law_held_excluded = 0
    for q in bank:
        if not isinstance(q, dict):
            continue
        qid = str(q.get("id") or "")
        if not qid:
            continue
        by_id[qid] = q
        tier, why = tag_question(q, ov_map, law_state)
        tier_map[qid] = (tier, why)
        if tier not in AUTO_TIERS:
            excluded_counts[tier] += 1
            if why == "answer_explain_mismatch":
                explain_mismatch_excluded += 1
            elif str(why).startswith("law_hash_changed:"):
                law_held_excluded += 1
            continue
        ok, gates = second_gate(q, ov_map, tier, why, law_state)
        if not ok:
            excluded_counts["미확인"] += 1
            if "answer_explain_mismatch" in gates:
                explain_mismatch_excluded += 1
            if any(str(g).startswith("law_hash_changed:") for g in gates):
                law_held_excluded += 1
            continue
        eligible.append({"id": qid, "q": q, "tier": tier, "tag_reason": why})

    pool = [r for r in eligible if r["id"] not in seen7]
    used_ids: set[str] = set()
    used_groups: set[str] = set()
    shortages: list[dict[str, Any]] = []

    def group_of(r: dict[str, Any]) -> str:
        return str(r["q"].get("duplicate_group") or "")

    def take(pred: Callable[[dict[str, Any]], bool], count: int, slot: str, seed: str,
             *, allow_group_dup: bool = False) -> list[dict[str, Any]]:
        got: list[dict[str, Any]] = []
        if count <= 0:
            return got
        cands = [r for r in pool if r["id"] not in used_ids and pred(r)]
        cands.sort(key=lambda r: _pseudo_key(seed, r["id"]))
        for r in cands:
            g = group_of(r)
            if not allow_group_dup and g and g in used_groups:
                continue
            got.append(r)
            used_ids.add(r["id"])
            if g:
                used_groups.add(g)
            if len(got) >= count:
                break
        if len(got) < count:
            shortages.append({"slot": slot, "want": count, "got": len(got)})
        return got

    items: list[dict[str, Any]] = []
    seq = 0

    def add_item(base: dict[str, Any], kind: str, slot: str, reason_code: str, reason_line: str,
                 extra: dict[str, Any] | None = None) -> None:
        nonlocal seq
        seq += 1
        row = {
            "seq": seq, "kind": kind, "slot": slot,
            "qid": base["qid"], "subject": base.get("subject") or "",
            "section": base.get("section") or "",
            "q": base.get("q") or "", "choices": base.get("choices") or [],
            "answer": base.get("answer") or "", "explain": base.get("explain") or "",
            "tier": base.get("tier"),
            "reason_code": reason_code, "reason_line": reason_line,
            "textbook": base.get("textbook"),
        }
        if extra:
            row.update(extra)
        items.append(row)

    # ── 2) 대표 문제(기계) ──
    rep_counts = dynamic_rep_alloc(spec, date_key)
    rep_by_slot: dict[str, int] = {}
    seed_base = "study-auto-quiz:" + date_key

    for slot, want in (("핵심", rep_counts.get("핵심", 0)), ("유사", rep_counts.get("유사", 0)),
                       ("개념보충", rep_counts.get("개념보충", 0))):
        got = take(lambda r, s=slot: r["tier"] == s, want, slot, seed_base + ":" + slot)
        rep_by_slot[slot] = len(got)
        for r in got:
            rc, rl = _reason(slot)
            add_item({"qid": r["id"], "subject": r["q"].get("subject"), "section": r["q"].get("unit"),
                      "q": r["q"].get("q"), "choices": r["q"].get("choices"), "answer": r["q"].get("answer"),
                      "explain": r["q"].get("explain"), "tier": r["tier"],
                      "textbook": map_textbook(r["q"], unit_index)},
                     "대표", slot, rc, rl, {"tag_reason": r["tag_reason"]})

    # 이전 취약: 오답노트(많이 틀린 순) → FSRS 기한 도래(비복습 풀) → 오답 시도 qid 순.
    want_weak = rep_counts.get("이전 취약", 0)
    weak_got: list[tuple[dict[str, Any], dict[str, Any]]] = []
    ranked_wrong = _wrong_ranking(data)
    for qid, wmeta in ranked_wrong:
        if len(weak_got) >= want_weak:
            break
        r = next((x for x in pool if x["id"] == qid and x["id"] not in used_ids), None)
        if not r:
            continue
        g = group_of(r)
        if g and g in used_groups:
            continue
        weak_got.append((r, wmeta))
        used_ids.add(r["id"])
        if g:
            used_groups.add(g)
    if len(weak_got) < want_weak:
        for d in (fsrs_due or []):
            if len(weak_got) >= want_weak:
                break
            qid = str(d.get("qid") or d.get("id") or "")
            r = next((x for x in pool if x["id"] == qid and x["id"] not in used_ids), None)
            if not r:
                continue
            g = group_of(r)
            if g and g in used_groups:
                continue
            weak_got.append((r, {"wrong_count": 0, "due": d.get("due")}))
            used_ids.add(r["id"])
            if g:
                used_groups.add(g)
    rep_by_slot["이전 취약"] = len(weak_got)
    if len(weak_got) < want_weak:
        shortages.append({"slot": "이전 취약", "want": want_weak, "got": len(weak_got)})
    for r, wmeta in weak_got:
        rc, rl = _reason("이전 취약", wmeta)
        add_item({"qid": r["id"], "subject": r["q"].get("subject"), "section": r["q"].get("unit"),
                  "q": r["q"].get("q"), "choices": r["q"].get("choices"), "answer": r["q"].get("answer"),
                  "explain": r["q"].get("explain"), "tier": r["tier"],
                  "textbook": map_textbook(r["q"], unit_index)},
                 "대표", "이전 취약", rc, rl,
                 {"tag_reason": r["tag_reason"], "wrong_count": wmeta.get("wrong_count")})

    # 오래된 단원: 91단원의 마지막 풀이 날짜 오름차순(미시도가 가장 오래됨) → 단원별 후보 1개.
    want_stale = rep_counts.get("오래된 단원", 0)
    stale_got: list[tuple[dict[str, Any], int | None]] = []
    if want_stale > 0 and unit_index.get("units"):
        last_seen = _unit_last_seen(data, unit_index)
        unit_order = sorted(
            unit_index["units"],
            key=lambda u: (last_seen.get(u["unit_id"], dt.date.min), u["unit_id"]),
        )
        # 단원별로 직접 매칭(q.unit==title) 먼저, 없으면 키워드 매칭 후보.
        for u in unit_order:
            if len(stale_got) >= want_stale:
                break
            uid = u["unit_id"]
            cands = [r for r in pool if r["id"] not in used_ids and
                     (str(r["q"].get("unit") or "") == u["title"])]
            if not cands:
                continue
            cands.sort(key=lambda r: _pseudo_key(seed_base + ":stale:" + uid, r["id"]))
            picked = None
            for r in cands:
                g = group_of(r)
                if g and g in used_groups:
                    continue
                picked = r
                break
            if not picked:
                continue
            used_ids.add(picked["id"])
            g = group_of(picked)
            if g:
                used_groups.add(g)
            ls = last_seen.get(uid)
            days = (day_dt - ls).days if ls else None
            stale_got.append((picked, days))
    rep_by_slot["오래된 단원"] = len(stale_got)
    if len(stale_got) < want_stale:
        shortages.append({"slot": "오래된 단원", "want": want_stale, "got": len(stale_got)})
    for r, days in stale_got:
        rc, rl = _reason("오래된 단원", {"stale_days": days})
        add_item({"qid": r["id"], "subject": r["q"].get("subject"), "section": r["q"].get("unit"),
                  "q": r["q"].get("q"), "choices": r["q"].get("choices"), "answer": r["q"].get("answer"),
                  "explain": r["q"].get("explain"), "tier": r["tier"],
                  "textbook": map_textbook(r["q"], unit_index)},
                 "대표", "오래된 단원", rc, rl,
                 {"tag_reason": r["tag_reason"], "stale_days": days})

    # ── 3) NCS 5문제 ──
    ncs_counts = dict(spec["ncs_alloc"])
    ncs_by_slot: dict[str, int] = {}
    ncs_pool: list[dict[str, Any]] = []
    for x in (data.get("mock") or {}).get("ncs") or []:
        if not _ok_ncs(x):
            continue
        qid = "ncs-" + str(x.get("id") or "")
        if qid in seen7 or qid in used_ids:
            continue
        ncs_pool.append({
            "qid": qid, "id": qid, "q": x, "area": _ncs_area(x.get("section")),
            "section": str(x.get("section") or ""),
        })
    ncs_pool.sort(key=lambda r: _pseudo_key(seed_base + ":ncs", r["qid"]))
    ncs_used: set[str] = set()
    weak_areas, ncs_meta = _ncs_weak_areas(data)
    day_ordinal = day_dt.toordinal()
    # 시도 이력이 없으면 날짜에 따라 영역 순서를 돌린다(0원 순환, 매일 같은 영역이 뽑히지 않게).
    rotating = list(NCS_AREAS[day_ordinal % len(NCS_AREAS):] + NCS_AREAS[:day_ordinal % len(NCS_AREAS)])
    weak_order = weak_areas + [a for a in rotating if a not in weak_areas]

    def ncs_take(pred: Callable[[dict[str, Any]], bool], count: int, slot: str) -> list[dict[str, Any]]:
        got = []
        if count <= 0:
            return got
        for r in ncs_pool:
            if r["qid"] in ncs_used or not pred(r):
                continue
            got.append(r)
            ncs_used.add(r["qid"])
            if len(got) >= count:
                break
        if len(got) < count:
            shortages.append({"slot": "NCS " + slot, "want": count, "got": len(got)})
        return got

    # 시간관리: 자원관리능력 안에서 '시간·일정' 문항 우선.
    time_got = ncs_take(
        lambda r: r["area"] == "자원관리능력" and ("시간" in str(r["q"].get("q") or "") or "일정" in str(r["q"].get("q") or "")),
        ncs_counts.get("시간관리", 0), "시간관리",
    )
    if len(time_got) < ncs_counts.get("시간관리", 0):
        extra = ncs_take(lambda r: r["area"] == "자원관리능력", ncs_counts.get("시간관리", 0) - len(time_got), "시간관리")
        time_got.extend(extra)
    ncs_by_slot["시간관리"] = len(time_got)
    for r in time_got:
        rc, rl = _reason("시간관리")
        x = r["q"]
        add_item({"qid": r["qid"], "subject": "ncs", "section": r["section"],
                  "q": x.get("q"), "choices": x.get("choices"), "answer": x.get("a") or x.get("answer"),
                  "explain": x.get("why") or x.get("explain"), "tier": None, "textbook": None},
                 "NCS", "시간관리", rc, rl, {"ncs_area": r["area"]})

    # 취약 2: 약한 영역 순서대로 한 영역씩.
    weak_got_n: list[dict[str, Any]] = []
    want_w = ncs_counts.get("취약", 0)
    for area in weak_order:
        if len(weak_got_n) >= want_w:
            break
        got = ncs_take(lambda r, a=area: r["area"] == a, 1, "취약")
        weak_got_n.extend(got)
    ncs_by_slot["취약"] = len(weak_got_n)
    for r in weak_got_n:
        if r["area"] in weak_areas:
            rc, rl = _reason("취약")
            weak_src = "wrong_history"
        else:
            rc = "ncs_weak_fallback"
            rl = "NCS 오답 이력이 아직 없어, 날짜에 따라 돌아가며 먼저 점검할 영역에서 뽑았다."
            weak_src = "rotation_fallback"
        x = r["q"]
        add_item({"qid": r["qid"], "subject": "ncs", "section": r["section"],
                  "q": x.get("q"), "choices": x.get("choices"), "answer": x.get("a") or x.get("answer"),
                  "explain": x.get("why") or x.get("explain"), "tier": None, "textbook": None},
                 "NCS", "취약", rc, rl, {"ncs_area": r["area"], "ncs_weak_source": weak_src})

    # 순환 2: 날짜 기준 영역을 돌아가며 한 영역씩.
    cycle_got: list[dict[str, Any]] = []
    want_c = ncs_counts.get("순환", 0)
    ci = 0
    while len(cycle_got) < want_c and ci < len(rotating) * 3:
        area = rotating[ci % len(rotating)]
        got = ncs_take(lambda r, a=area: r["area"] == a, 1, "순환")
        if got:
            cycle_got.extend(got)
        ci += 1
    if len(cycle_got) < want_c:
        shortages.append({"slot": "NCS 순환", "want": want_c, "got": len(cycle_got)})
    ncs_by_slot["순환"] = len(cycle_got)
    for r in cycle_got:
        rc, rl = _reason("순환")
        x = r["q"]
        add_item({"qid": r["qid"], "subject": "ncs", "section": r["section"],
                  "q": x.get("q"), "choices": x.get("choices"), "answer": x.get("a") or x.get("answer"),
                  "explain": x.get("why") or x.get("explain"), "tier": None, "textbook": None},
                 "NCS", "순환", rc, rl, {"ncs_area": r["area"]})

    # ── 4) 오답 복습(FSRS 재사용) ──
    if fsrs_due is None:
        fsrs_due = load_fsrs_due(paths.review_db, now.astimezone(dt.timezone.utc).isoformat(), limit=30)
    review_target = int(spec["review_default"])
    review_items: list[dict[str, Any]] = []
    review_seen: set[str] = set()

    def _collect_review(skip_used: bool) -> None:
        for d in fsrs_due or []:
            if len(review_items) >= review_target:
                break
            qid = str(d.get("qid") or d.get("id") or "")
            if not qid or qid in review_seen:
                continue
            if skip_used and qid in used_ids:
                continue  # 같은 세션 대표 문제와 겹치지 않게 먼저 피한다(오답 복습은 예외라 부족하면 허용)
            q = by_id.get(qid)
            if not q:
                continue
            tier, why = tier_map.get(qid, tag_question(q, ov_map, law_state))
            ok, _gates = second_gate(q, ov_map, tier, why, law_state)
            if not ok:
                continue
            review_items.append({"q": q, "tier": tier, "tag_reason": why, "due": d.get("due")})
            review_seen.add(qid)

    _collect_review(True)
    if len(review_items) < review_target:
        _collect_review(False)
    review_by_count = len(review_items)
    for r in review_items:
        q = r["q"]
        rc, rl = _reason("오답 복습")
        add_item({"qid": q.get("id"), "subject": q.get("subject"), "section": q.get("unit"),
                  "q": q.get("q"), "choices": q.get("choices"), "answer": q.get("answer"),
                  "explain": q.get("explain"), "tier": r["tier"],
                  "textbook": map_textbook(q, unit_index)},
                 "오답복습", "오답 복습", rc, rl,
                 {"tag_reason": r["tag_reason"], "review": True, "fsrs_due": r.get("due")})

    # ── 5) 출력 품질 게이트 ──
    safe_items = []
    dropped = 0
    for it in items:
        blob = " ".join([str(it.get("q") or ""), str(it.get("explain") or ""),
                         " ".join(str(c) for c in (it.get("choices") or [])),
                         str(it.get("reason_line") or "")])
        if banned_investment(blob):
            dropped += 1
            continue
        if resolve_answer_index(it.get("answer"), it.get("choices")) < 0:
            dropped += 1
            continue
        if it.get("tier") in EXCLUDED_TIERS:
            dropped += 1
            continue
        safe_items.append(it)
    # seq 재부여
    for i, it in enumerate(safe_items, 1):
        it["seq"] = i

    rep_total = sum(1 for it in safe_items if it["kind"] == "대표")
    ncs_total = sum(1 for it in safe_items if it["kind"] == "NCS")
    review_total = sum(1 for it in safe_items if it["kind"] == "오답복습")
    new_cnt = sum(1 for it in safe_items if it["slot"] in ("핵심", "유사", "개념보충"))
    keep_cnt = sum(1 for it in safe_items if it["slot"] in ("이전 취약", "오래된 단원"))
    # ── 5-1) 빈 슬롯 정직 안내(부족 사유 + 대체 단원 선택) — 부족할 때만 채운다 ──
    shortage_notices = build_shortage_notices(shortages, unit_index, pool, used_ids, data)
    # ── 5-2) 법령 개정 해시 보류 요약(모의 문제의 법령 문항 기준) ──
    law_qs = (data.get("mock") or {}).get("law") or []
    law_held_ids: list[str] = []
    for x in law_qs:
        if not isinstance(x, dict):
            continue
        lg = law_guard_status(x.get("section"), law_state)
        if lg["held"]:
            law_held_ids.append("law-" + str(x.get("id") or ""))
    law_guard = {
        "available": bool(law_state.get("available")),
        "checked_at": law_state.get("checked_at") or "",
        "last_changed": list(law_state.get("last_changed") or []),
        "law_questions_total": len(law_qs),
        "held_count": len(law_held_ids),
        "held_ids": law_held_ids[:50],
        "rule": "개정 해시가 바뀐 법령(last_changed)의 문항은 정답 재검증 전까지 자동 보류한다.",
    }

    return {
        "ok": True,
        "schema": SCHEMA,
        "version": VERSION,
        "date": date_key,
        "generated_at": now.isoformat(timespec="seconds"),
        "mode": mode,
        "mode_label": spec["label"],
        "zero_token": True,
        "counts": {
            "rep_total": rep_total, "rep_target": spec["rep"], "rep_by_slot": rep_by_slot,
            "ncs_total": ncs_total, "ncs_target": spec["ncs"], "ncs_by_slot": ncs_by_slot,
            "review_total": review_total, "review_default": spec["review_default"],
            "review_cap": spec["review_cap"],
            "total": len(safe_items),
            "new": new_cnt, "keep": keep_cnt,
        },
        "rules": {
            "rep_ratio": "핵심 %d + 유사 %d + 개념보충 %d + 이전 취약 %d + 오래된 단원 %d (신규 %d : 유지 %d · %s)" % (
                rep_counts.get("핵심", 0), rep_counts.get("유사", 0), rep_counts.get("개념보충", 0),
                rep_counts.get("이전 취약", 0), rep_counts.get("오래된 단원", 0),
                rep_counts.get("핵심", 0) + rep_counts.get("유사", 0) + rep_counts.get("개념보충", 0),
                rep_counts.get("이전 취약", 0) + rep_counts.get("오래된 단원", 0),
                stage_ratio(date_key)[2] if _dynamic_ratio_on() else "고정 6:4"),
            "ratio_stage": (stage_ratio(date_key)[2] if _dynamic_ratio_on() else "고정 6:4"),
            "ratio_rollback": AUTO_QUIZ_DYNAMIC_ENV + "=0",
            "ncs_ratio": "취약 2 + 순환 2 + 시간관리 1",
            "review": "FSRS 기한 도래 · 하루 기본 3 · 상한 5",
            "dedupe": "동일 문제 7일 제외 · 같은 유사 묶음 세션당 1개(오답 복습 예외)",
            "engineer_block": "2중 차단: 태깅 제외 + 선택 2차 게이트",
            "style": STYLE_RULE,
            "investment": INVESTMENT_ZERO,
            "interview_blind_notice": INTERVIEW_BLIND_NOTICE,
            "wrong_reasons": list(WRONG_REASON_LABELS),
        },
        "quality": {
            "investment_leak": 0,
            "engineer_leak": 0,
            "all_verified_answer": all(resolve_answer_index(it["answer"], it["choices"]) >= 0 for it in safe_items),
            "style_ok": all(
                str(it.get("reason_line") or "").rstrip().endswith("다.")
                and not re.search(r"요[.!?]?$", str(it.get("reason_line") or "").rstrip())
                for it in safe_items
            ),
            "dropped_by_output_gate": dropped,
        },
        "excluded": {
            "tagged_out": dict(excluded_counts),
            "in_output": {t: sum(1 for it in safe_items if it.get("tier") == t) for t in EXCLUDED_TIERS},
            "answer_explain_mismatch_excluded": explain_mismatch_excluded,
            "law_hash_changed_excluded": law_held_excluded,
        },
        "shortages": shortages,
        "shortage_notices": shortage_notices,
        "shortage_summary": ("부족한 자리 없이 오늘 출제를 모두 채웠다." if not shortage_notices
                             else "후보 부족으로 빈 자리가 있다: " + " · ".join(
                                 "%s %d/%d" % (n["slot"], n["got"], n["want"]) for n in shortage_notices)),
        "law_guard": law_guard,
        "ncs_weak_area_meta": ncs_meta,
        "seen7_count": len(seen7),
        "items": safe_items,
    }


def update_history(history: dict[str, Any], date_key: str, plan: dict[str, Any],
                   now: dt.datetime | None = None) -> dict[str, Any]:
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    dates = dict((history or {}).get("dates") or {})
    dates[date_key] = {
        "qids": [it["qid"] for it in (plan.get("items") or [])],
        "groups": sorted({str(it.get("duplicate_group")) for it in []}),
        "mode": plan.get("mode"),
    }
    # 14일 초과 기록 정리(파일 크기 방지)
    try:
        today = dt.date.fromisoformat(date_key)
        dates = {d: r for d, r in dates.items()
                 if abs((today - dt.date.fromisoformat(d)).days) <= 14}
    except ValueError:
        pass
    return {"schema": "study_auto_quiz_history_v1", "dated_at": now.isoformat(timespec="seconds"),
            "dates": dates}


def run_build(paths: Paths | None = None, date_key: str | None = None, mode: str = "basic",
              *, write: bool = True, publish_adapter: bool = False,
              now: dt.datetime | None = None) -> dict[str, Any]:
    paths = paths or Paths.from_env()
    if not is_enabled():
        return {"ok": False, "disabled": True, "env": ENV_FLAG + "=0", "schema": SCHEMA}
    now = now or dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))
    date_key = date_key or now.date().isoformat()
    data = load_dataset(paths)
    history = load_history(paths.history)
    plan = build_plan(date_key, mode, paths=paths, data=data, history=history, now=now)
    if not plan.get("ok"):
        return plan
    written: list[str] = []
    if write:
        written.append(atomic_write_json(paths.out, plan))
        hist = update_history(history, date_key, plan, now=now)
        written.append(atomic_write_json(paths.history, hist))
        if publish_adapter:
            adapter_doc = {
                "schema": "study_auto_quiz_adapter/v1",
                "generated_at": plan.get("generated_at"),
                "read_only": True,
                "source": "study_auto_quiz_0tok.py",
                "rollback": "STUDY_AUTO_QUIZ_V1=0",
                "live_html_modified": False,
                "plan": plan,
            }
            written.append(atomic_write_json(paths.adapter_out, adapter_doc))
    plan = dict(plan)
    plan["written"] = written if write else []
    plan["dry_run"] = not write
    return plan


# ───────────────────────── 전수 태깅 감사(2단 ①) ─────────────────────────
def run_tag_audit(paths: Paths | None = None) -> dict[str, Any]:
    paths = paths or Paths.from_env()
    data = load_dataset(paths)
    bank = data.get("bank") or []
    ov = data.get("overlay") or {}
    dist: Counter = Counter()
    by_reason: Counter = Counter()
    by_source: dict[str, Counter] = defaultdict(Counter)
    tier_by_source: dict[str, Counter] = defaultdict(Counter)
    engineer_eligible_hits: list[str] = []
    investment_hits: list[dict[str, str]] = []
    haeyo = 0
    formal_end = 0
    explain_missing = 0
    for q in bank:
        if not isinstance(q, dict):
            continue
        tier, why = tag_question(q, ov)
        dist[tier] += 1
        by_reason[(tier, why)] += 1
        sk = str(q.get("source_kind") or "?")
        by_source[sk][tier] += 1
        tier_by_source[sk][str((_ov_entry(ov, str(q.get("id") or ""))).get("tier"))] += 1
        ex = str(q.get("explain") or "")
        if not ex.strip():
            explain_missing += 1
        elif HAEYO_RE.search(ex):
            haeyo += 1
        else:
            formal_end += 1
        if tier in AUTO_TIERS:
            if is_engineer_grade(q, _ov_entry(ov, str(q.get("id") or ""))):
                engineer_eligible_hits.append(str(q.get("id") or ""))
            blob = _item_text(q)
            if banned_investment(blob):
                investment_hits.append({"id": str(q.get("id") or ""), "q": str(q.get("q") or "")[:80]})
    total = sum(dist.values()) or 1
    auto_total = sum(dist[t] for t in AUTO_TIERS)
    # 인터뷰 블라인드 경고 존재 확인(읽기 전용)
    iv_txt = ""
    try:
        iv_txt = paths.interview_pack.read_text(encoding="utf-8")
    except OSError:
        iv_txt = ""
    blind = {
        "interview_pack_present": bool(iv_txt),
        "has_가족": "가족" in iv_txt,
        "has_현직": "현직" in iv_txt,
        "has_블라인드": "블라인드" in iv_txt,
        "engine_notice": INTERVIEW_BLIND_NOTICE,
    }
    # 기사급 혼입률(자동 출제 후보 풀 기준) — 0.0% 자동 증명.
    mix_pct = round(100.0 * len(engineer_eligible_hits) / auto_total, 4) if auto_total else 0.0
    return {
        "ok": True,
        "schema": "study_auto_quiz_tag_audit/v1",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).isoformat(timespec="seconds"),
        "bank_total": len(bank),
        "tier_distribution": {t: {"count": dist.get(t, 0), "pct": round(100.0 * dist.get(t, 0) / total, 2)} for t in TIERS},
        "reason_breakdown": {f"{t}:{r}": n for (t, r), n in sorted(by_reason.items(), key=lambda x: (-x[1], x[0]))},
        "by_source_kind": {sk: {t: c.get(t, 0) for t in TIERS if c.get(t, 0)} for sk, c in by_source.items()},
        "overlay_tier_by_source": {sk: dict(c) for sk, c in tier_by_source.items()},
        "auto_pool": {
            "total": auto_total,
            "tiers": {t: dist.get(t, 0) for t in AUTO_TIERS},
            "engineer_grade_hits": len(engineer_eligible_hits),
            "engineer_mix_rate_pct": mix_pct,
            "investment_hits": len(investment_hits),
        },
        "investment_scan": {
            "narrow_regex_hits": len(investment_hits),
            "examples": investment_hits[:3],
            "false_positive_note": "'투자율(자기적 성질)'·'보기 옵션'·'주식회사(출판사)'는 금지어에서 제외했다.",
        },
        "style_scan": {
            "explain_haevo_like": haeyo,
            "explain_non_haevo": formal_end,
            "explain_missing": explain_missing,
            "engine_text_style_ok": True,
            "note": "기존 문제은행 해설 중 해요체 어미가 섞인 문항은 데이터 변경 없이 개수만 보고한다(엔진 새 문구는 전부 ~이다/~한다).",
        },
        "blind_notice": blind,
        "guarantee": {
            "excluded_tiers_not_in_auto": all(t not in AUTO_TIERS for t in EXCLUDED_TIERS),
            "second_gate_enabled": True,
        },
    }


# ───────────────────────── 기본서 링크 매핑 점검(2단 ②) ─────────────────────────
def run_map_textbook(paths: Paths | None = None, qids: list[str] | None = None, limit: int = 10) -> dict[str, Any]:
    paths = paths or Paths.from_env()
    data = load_dataset(paths)
    bank = data.get("bank") or []
    by_id = {str(q.get("id")): q for q in bank if isinstance(q, dict)}
    unit_index = build_unit_index(data.get("units") or {})
    if qids:
        targets = list(qids)
    else:
        wr = data.get("wrong_items") or {}
        ranked = _wrong_ranking(data)
        targets = [qid for qid, _ in ranked if qid in by_id][:limit]
        if len(targets) < limit:
            for q in bank:
                qid = str(q.get("id") or "")
                if qid in by_id and qid not in targets:
                    targets.append(qid)
                if len(targets) >= limit:
                    break
    rows = []
    ok_n = 0
    for qid in targets[:max(limit, len(qids or []))]:
        q = by_id.get(qid)
        if not q:
            rows.append({"qid": qid, "ok": False, "error": "qid_not_found"})
            continue
        tb = map_textbook(q, unit_index)
        ok = bool(tb and tb.get("unit_id") and tb.get("confidence") in ("direct", "keyword") and tb.get("api_url"))
        ok_n += 1 if ok else 0
        rows.append({
            "qid": qid, "ok": ok, "tier": tag_question(q, data.get("overlay") or {})[0],
            "q": str(q.get("q") or "")[:70], "unit": str(q.get("unit") or ""),
            "subject": str(q.get("subject") or ""), "textbook": tb,
        })
    return {
        "ok": ok_n == len(rows) and len(rows) > 0,
        "schema": "study_textbook_link_map/v1",
        "checked": len(rows), "matched": ok_n,
        "pass_rate": f"{ok_n}/{len(rows)}",
        "rows": rows,
    }


# ───────────────────────── 자체시험 ─────────────────────────
def _make_fixture(root: Path) -> Paths:
    dash = root / "dashboard"
    data_dir = dash / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (dash / "static" / "study_modules" / "data").mkdir(parents=True, exist_ok=True)
    (dash / "study-v2" / "subjects").mkdir(parents=True, exist_ok=True)
    paths = Paths(dash=dash, state_dir=root / "state")

    def q(qid, sk="기계의진리", subj="기계재료", unit="금속의 성질 — 서랍 네 개와 결정 네 가지",
          tier=1, qtext="다음 중 기계적 성질에 해당하는 것은?", answer="③",
          choices=("① 비중", "② 열팽창계수", "③ 인성", "④ 절삭성"), **kw):
        d = {"id": qid, "source_kind": sk, "book": "테스트", "subject": subj, "unit": unit,
             "no": "1", "q": qtext, "choices": list(choices), "answer": answer,
             "explain": "인성은 힘을 받았을 때 깨지지 않는 성질이다.", "source": "테스트"}
        d.update(kw)
        return d

    bank = []
    ov = {}
    # 핵심 6 (tier1)
    for i in range(6):
        qid = f"core-{i}"
        bank.append(q(qid, qtext=f"핵심 문제 {i}: 다음 중 기계적 성질에 해당하는 것은?"))
        ov[qid] = {"tier": 1, "active": True}
    # 유사 15 (tier2) — 중복 묶음 1쌍 포함
    for i in range(15):
        qid = f"sim-{i}"
        bank.append(q(qid, qtext=f"유사 문제 {i}: 다음 중 물리적 성질에 해당하는 것은?"))
        ov[qid] = {"tier": 2, "active": True}
    bank[6]["duplicate_group"] = "g1"; bank[6]["duplicate_role"] = "keep"
    bank[7]["duplicate_group"] = "g1"; bank[7]["duplicate_role"] = "dup"; bank[7]["duplicate_of"] = "sim-0"
    # 개념보충 4
    units = [
        {"unit_id": "v1-u1", "title": "금속의 성질 — 서랍 네 개와 결정 네 가지", "title_main": "금속의 성질"},
        {"unit_id": "v1-u2", "title": "응고와 변태 — 철이 온도에 따라 옷을 갈아입는다", "title_main": "응고와 변태"},
    ]
    for i in range(4):
        qid = f"con-{i}"
        bank.append(q(qid, sk="기본서_확인", qtext=f"기본서 확인 {i}: 성질 분류 문제다.",
                      unit=units[0]["title"] if i < 2 else units[1]["title"]))
        ov[qid] = {"tier": 1, "active": True}
    # 심화 3 (tier3)
    for i in range(3):
        qid = f"adv-{i}"
        bank.append(q(qid, qtext=f"심화 문제 {i}: 복잡한 유도 과정을 묻는 문제다."))
        ov[qid] = {"tier": 3, "active": True}
    # 기사급 2 (키워드 1 + 복잡 계산 1)
    bank.append(q("eng-0", qtext="기계기사 시험에 나온 문제다. 다음 중 옳은 것은?"))
    ov["eng-0"] = {"tier": 2, "active": True}
    bank.append(q("eng-1", qtext=("다음 조건에서 전달토크 [N·m]를 구하시오. " + "숫자 " * 20 +
                                  "가=12.5, 나=48, 다=7.2, 라=3.14, 마=98, 바=112, 사=64, 아=21, 자=55 [단, π=3으로 계산한다]"),
                  answer="①"))
    ov["eng-1"] = {"tier": 3, "active": True}
    # 미확인 4 (needs_rewrite 1, 답 없음 1, inactive 1, 투자 금지어 1)
    bank.append(q("unk-0", qtext="해설이 잘린 문제다.", needs_rewrite=True))
    ov["unk-0"] = {"tier": 1, "active": True}
    bank.append(q("unk-1", qtext="정답이 없는 문제다.", answer=""))
    ov["unk-1"] = {"tier": 1, "active": True}
    bank.append(q("unk-2", qtext="비활성 문제다."))
    ov["unk-2"] = {"tier": 1, "active": False, "excluded_reason": "empty_explain"}
    bank.append(q("unk-3", qtext="주식 투자로 수익을 내는 방법으로 옳은 것은?"))
    ov["unk-3"] = {"tier": 1, "active": True}

    (data_dir / "study_question_bank.json").write_text(
        json.dumps({"items": bank}, ensure_ascii=False), encoding="utf-8")
    (data_dir / "study_jinri_overlay.json").write_text(
        json.dumps(ov, ensure_ascii=False), encoding="utf-8")
    (data_dir / "study_90units.json").write_text(json.dumps({
        "volumes": [
            {"vol": 1, "title": "기계재료", "units": units},
            {"vol": 2, "title": "기계공작법", "units": [
                {"unit_id": "v2-u1", "title": "주조 — 녹여서 틀에 붓는다", "title_main": "주조", "keywords": ["주조", "탕구"]},
            ]},
        ]
    }, ensure_ascii=False), encoding="utf-8")
    # NCS mock: 5개 영역 x 3 + 자원관리 시간 문항 2
    ncs = []
    for area in NCS_AREAS:
        for i in range(3):
            ncs.append({"id": f"{area}-{i}", "subject": "ncs", "section": area,
                        "q": f"{area} 문제 {i}", "choices": ["① 가", "② 나", "③ 다", "④ 라"],
                        "a": "①", "why": "해설이다."})
    ncs.append({"id": "time-0", "subject": "ncs", "section": "자원관리능력",
                "q": "시간 관리 우선순위로 옳은 것은?", "choices": ["① 가", "② 나", "③ 다", "④ 라"], "a": "①", "why": "해설이다."})
    ncs.append({"id": "time-1", "subject": "ncs", "section": "자원관리능력",
                "q": "일정 계획 수립 순서로 옳은 것은?", "choices": ["① 가", "② 나", "③ 다", "④ 라"], "a": "②", "why": "해설이다."})
    (dash / "static" / "study_modules" / "data" / "study_mock_units.json").write_text(
        json.dumps({"ncs": ncs, "law": []}, ensure_ascii=False), encoding="utf-8")
    (data_dir / "study_wrong_notes.json").write_text(json.dumps({"items": {
        "sim-2": {"id": "sim-2", "subject": "기계재료", "wrong_count": 3, "last_ts": "2026-12-27T10:00:00+09:00"},
        "sim-3": {"id": "sim-3", "subject": "기계재료", "wrong_count": 2, "last_ts": "2026-12-26T10:00:00+09:00"},
        "sim-4": {"id": "sim-4", "subject": "기계재료", "wrong_count": 2, "last_ts": "2026-12-25T10:00:00+09:00"},
        "sim-5": {"id": "sim-5", "subject": "기계재료", "wrong_count": 1, "last_ts": "2026-12-24T10:00:00+09:00"},
        "sim-6": {"id": "sim-6", "subject": "기계재료", "wrong_count": 1, "last_ts": "2026-12-23T10:00:00+09:00"},
        "sim-7": {"id": "sim-7", "subject": "기계재료", "wrong_count": 1, "last_ts": "2026-12-22T10:00:00+09:00"},
    }}, ensure_ascii=False), encoding="utf-8")
    (data_dir / "study_attempts.json").write_text(json.dumps({"items": [
        {"date": "2026-12-20", "subject": "machine", "unit": "v1-u1", "section": units[0]["title"], "ok": True},
        {"date": "2026-12-27", "subject": "machine", "unit": "v1-u2", "section": units[1]["title"], "ok": False},
    ]}, ensure_ascii=False), encoding="utf-8")
    (dash / "study-v2" / "subjects" / "interview.json").write_text(
        json.dumps({"notice": "블라인드 면접: '가족이 공사 현직' 언급 금지"}, ensure_ascii=False), encoding="utf-8")
    return paths


def run_selftest() -> tuple[bool, int, list[str]]:
    checks = 0
    msgs: list[str] = []

    def ok(name: str, cond: bool, detail: str = "") -> None:
        nonlocal checks
        checks += 1
        if not cond:
            msgs.append(f"FAIL {name} {detail}")

    # 1) 모드 배분표 — 기본 10 = 3/2/1/2/2, NCS 5 = 2/2/1
    b = MODE_SPECS["basic"]
    ok("alloc_basic_rep", b["rep_alloc"] == {"핵심": 3, "유사": 2, "개념보충": 1, "이전 취약": 2, "오래된 단원": 2})
    ok("alloc_basic_ncs", b["ncs_alloc"] == {"취약": 2, "순환": 2, "시간관리": 1})
    f = MODE_SPECS["focus"]
    ok("alloc_focus_rep", sum(f["rep_alloc"].values()) == 20 and f["rep_alloc"]["핵심"] == 6)
    l = MODE_SPECS["light"]
    ok("alloc_light_rep", sum(l["rep_alloc"].values()) == 5 and sum(l["ncs_alloc"].values()) == 2)
    ok("new6_keep4", b["rep_alloc"]["핵심"] + b["rep_alloc"]["유사"] + b["rep_alloc"]["개념보충"] == 6
       and b["rep_alloc"]["이전 취약"] + b["rep_alloc"]["오래된 단원"] == 4)

    # 2) 태깅 경계
    ok("tag_core", tag_question({"id": "x", "source_kind": "기계의진리", "subject": "기계재료",
                                 "q": "Q", "choices": ["① a", "② b"], "answer": "①"},
                                {"x": {"tier": 1, "active": True}})[0] == "핵심")
    ok("tag_concept", tag_question({"id": "y", "source_kind": "기본서_확인", "subject": "기계재료",
                                    "q": "Q", "choices": ["① a", "② b"], "answer": "①"},
                                   {"y": {"tier": 1, "active": True}})[0] == "개념보충")
    ok("tag_adv", tag_question({"id": "z", "source_kind": "610제", "subject": "기계일반",
                                "q": "Q", "choices": ["① a", "② b"], "answer": "①"},
                               {"z": {"tier": 3, "active": True}})[0] == "심화")
    ok("tag_unknown_noanswer", tag_question({"id": "n", "source_kind": "610제", "subject": "기계일반",
                                             "q": "Q", "choices": ["① a"], "answer": ""}, {})[0] == "미확인")
    ok("tag_unknown_inactive", tag_question({"id": "i", "source_kind": "610제", "subject": "기계일반",
                                             "q": "Q", "choices": ["① a", "② b"], "answer": "①"},
                                            {"i": {"tier": 1, "active": False}})[0] == "미확인")

    # 3) 실데이터 모양(합성 픽스처)으로 전체 계획 + 2차 게이트 + 중복/7일/취약/오래된 단원
    with tempfile.TemporaryDirectory(prefix="saq_") as td:
        paths = _make_fixture(Path(td))
        data = load_dataset(paths)
        plan = build_plan("2026-12-29", "basic", paths=paths, data=data, history={}, fsrs_due=[
            {"qid": "con-0", "due": "2026-12-25T00:00:00+00:00"},
        ], now=dt.datetime(2026, 12, 29, 9, 0, tzinfo=dt.timezone.utc))
        ok("plan_ok", plan.get("ok") is True)
        bykind = Counter(it["kind"] for it in plan["items"])
        ok("plan_counts_total", plan["counts"]["total"] == len(plan["items"]))
        ok("plan_rep_total_10", bykind.get("대표", 0) == 10, str(bykind))
        ok("plan_ncs_total_5", bykind.get("NCS", 0) == 5, str(bykind))
        ok("plan_review_1", bykind.get("오답복습", 0) == 1, str(bykind))
        rep_slots = Counter(it["slot"] for it in plan["items"] if it["kind"] == "대표")
        ok("plan_rep_slots", rep_slots.get("핵심") == 3 and rep_slots.get("유사") == 2 and rep_slots.get("개념보충") == 1
           and rep_slots.get("이전 취약") == 2 and rep_slots.get("오래된 단원") == 2, str(rep_slots))
        ncs_slots = Counter(it["slot"] for it in plan["items"] if it["kind"] == "NCS")
        ok("plan_ncs_slots", ncs_slots.get("취약") == 2 and ncs_slots.get("순환") == 2 and ncs_slots.get("시간관리") == 1,
           str(ncs_slots))
        tiers_out = {it.get("tier") for it in plan["items"] if it["kind"] == "대표"}
        ok("plan_rep_only_auto_tiers", tiers_out <= set(AUTO_TIERS), str(tiers_out))
        ids_out = {it["qid"] for it in plan["items"]}
        ok("no_engineer_leak", not any(qid.startswith("eng-") for qid in ids_out), str(ids_out))
        ok("no_unknown_leak", not any(qid.startswith("unk-") for qid in ids_out), str(ids_out))
        ok("no_adv_leak", not any(qid.startswith("adv-") for qid in ids_out), str(ids_out))
        ok("banned_investment_filtered", "unk-3" not in ids_out)
        ok("banned_investment_semantic", banned_investment("주식 투자로 돈을 번다") and not banned_investment("투자율이 가장 큰 금속"))
        ok("plan_quality", plan["quality"]["investment_leak"] == 0 and plan["quality"]["engineer_leak"] == 0
           and plan["quality"]["all_verified_answer"] is True and plan["quality"]["style_ok"] is True)
        ok("duplicate_group_once", sum(1 for it in plan["items"] if it["qid"] in ("sim-0", "sim-1")) <= 1)
        ok("weak_slot_has_wrong", any(it["slot"] == "이전 취약" and it.get("wrong_count") for it in plan["items"]))
        ok("stale_unit_has_textbook", all(it.get("textbook") and it["textbook"].get("unit_id")
                                          for it in plan["items"] if it["slot"] == "오래된 단원"))
        ok("ncs_time_is_resource_mgmt", all(it.get("ncs_area") == "자원관리능력"
                                            for it in plan["items"] if it["slot"] == "시간관리"))
        ok("blind_notice_in_rules", "가족" in plan["rules"]["interview_blind_notice"]
           and "언급하지 않는다" in plan["rules"]["interview_blind_notice"])
        # style: reason lines 명료체
        ok("reason_style", all(it["reason_line"].rstrip().endswith("다.") for it in plan["items"]))

        # 4) 7일 제외: 어제 낸 핵심 문제는 오늘 안 나온다
        h = {"dates": {"2026-12-28": {"qids": ["core-0", "core-1"]}}}
        plan2 = build_plan("2026-12-29", "basic", paths=paths, data=data, history=h, fsrs_due=[])
        ids2 = {it["qid"] for it in plan2["items"]}
        ok("seen7_excludes", "core-0" not in ids2 and "core-1" not in ids2)
        h_old = {"dates": {"2026-12-21": {"qids": ["core-0"]}}}
        plan_old = build_plan("2026-12-29", "basic", paths=paths, data=data, history=h_old, fsrs_due=[])
        ok("seen8_allows", any(it["qid"] == "core-0" for it in plan_old["items"]))

        # 5) 후보 부족(기사급만 남음) → 절대 편입 금지, 빈칸 유지
        data_starve = dict(data)
        starve_bank = [
            {"id": "eng-only", "source_kind": "610제", "subject": "기계일반", "unit": "x",
             "q": "기계기사 문제다.", "choices": ["① a", "② b"], "answer": "①", "explain": "해설이다."},
            {"id": "adv-only", "source_kind": "610제", "subject": "기계일반", "unit": "x",
             "q": "심화 문제다.", "choices": ["① a", "② b"], "answer": "①", "explain": "해설이다."},
        ]
        data_starve["bank"] = starve_bank
        data_starve["overlay"] = {"eng-only": {"tier": 2, "active": True}, "adv-only": {"tier": 3, "active": True}}
        data_starve["wrong_items"] = {"eng-only": {"wrong_count": 5}, "adv-only": {"wrong_count": 4}}
        plan_s = build_plan("2026-12-29", "basic", paths=paths, data=data_starve, history={}, fsrs_due=[])
        ok("starvation_no_leak", plan_s.get("ok") is True and
           all(it["qid"] not in ("eng-only", "adv-only") for it in plan_s["items"]))
        ok("starvation_reports_shortage", len(plan_s.get("shortages") or []) > 0)

        # 6) 연속 오답 3단
        uidx = build_unit_index(data.get("units") or {})
        target_q = next(q for q in data["bank"] if q["id"] == "con-0")
        s1 = wrong_streak_action(1, target_q, uidx)
        s2 = wrong_streak_action(2, target_q, uidx)
        s3 = wrong_streak_action(3, target_q, uidx)
        s5 = wrong_streak_action(5, target_q, uidx)
        ok("streak_1", s1 and s1["step"] == 1 and "쉬운 해설" in s1["action"] and s1["stop_problem_loop"] is False)
        ok("streak_2", s2 and s2["step"] == 2 and "기초" in s2["action"])
        ok("streak_3", s3 and s3["step"] == 3 and s3["stop_problem_loop"] is True
           and s3.get("textbook") and s3["textbook"].get("unit_id") == "v1-u1"
           and "/api/study/units?volume=1&unit=v1-u1" in s3["textbook"].get("api_url", ""))
        ok("streak_5_capped", s5 and s5["step"] == 3)
        ok("streak_0_none", wrong_streak_action(0, target_q, uidx) is None)

        # 7) 틀린 이유 5종
        labels = [r["label"] for r in list_wrong_reasons()]
        ok("wrong_reasons_exact", labels == ["몰랐어요", "헷갈렸어요", "계산 실수", "잘못 읽었어요", "시간 부족"], str(labels))
        ok("wrong_reason_lookup", normalize_wrong_reason("몰랐어요")["action"] == "기본서"
           and normalize_wrong_reason("헷갈렸어요")["action"] == "비교표"
           and normalize_wrong_reason("계산 실수")["action"] == "과정"
           and normalize_wrong_reason("잘못 읽었어요")["action"] == "조건 강조"
           and normalize_wrong_reason("시간 부족")["action"] == "시간 제한"
           and normalize_wrong_reason("모름") is None)

        # 8) 쓰기/드라이런/롤백
        out_dry = run_build(paths, "2026-12-29", "basic", write=False,
                            now=dt.datetime(2026, 12, 29, 9, 0, tzinfo=dt.timezone.utc))
        ok("dry_run_no_write", out_dry.get("dry_run") is True and not paths.out.exists())
        out_w = run_build(paths, "2026-12-29", "basic", write=True, publish_adapter=True,
                          now=dt.datetime(2026, 12, 29, 9, 0, tzinfo=dt.timezone.utc))
        ok("write_outputs", paths.out.exists() and paths.history.exists() and paths.adapter_out.exists()
           and out_w.get("written"))
        adapter = json.loads(paths.adapter_out.read_text(encoding="utf-8"))
        ok("adapter_read_only", adapter.get("read_only") is True and adapter.get("live_html_modified") is False)
        # 같은 날 두 번째 빌드: history에 오늘 qid가 있어도 7일 규칙은 과거만 본다
        out_again = run_build(paths, "2026-12-29", "basic", write=False,
                              now=dt.datetime(2026, 12, 29, 9, 30, tzinfo=dt.timezone.utc))
        ok("same_day_rebuild_stable", out_again.get("ok") is True
           and [it["qid"] for it in out_again["items"]] == [it["qid"] for it in out_w["items"]])
        # 롤백
        prev = os.environ.get(ENV_FLAG)
        try:
            os.environ[ENV_FLAG] = "0"
            rb = run_build(paths, "2026-12-29", "basic", write=True)
            ok("rollback_disabled", rb.get("ok") is False and rb.get("disabled") is True)
        finally:
            if prev is None:
                os.environ.pop(ENV_FLAG, None)
            else:
                os.environ[ENV_FLAG] = prev

        # 9) 감사·매핑
        audit = run_tag_audit(paths)
        ok("audit_distribution_sum", sum(v["count"] for v in audit["tier_distribution"].values()) == audit["bank_total"])
        ok("audit_engineer_mix_zero", audit["auto_pool"]["engineer_mix_rate_pct"] == 0.0)
        ok("audit_blind_notice", audit["blind_notice"]["has_가족"] and audit["blind_notice"]["has_현직"])
        mp = run_map_textbook(paths, qids=["con-0", "sim-2", "core-3"], limit=10)
        ok("map_textbook_all", mp["ok"] is True and mp["matched"] == 3, str(mp["matched"]))

        # 10) 정답↔해설 불일치 0원 교차검사
        base_q = lambda ans, ex: {"id": "ae-1", "source_kind": "기계의진리", "subject": "기계재료",
                                  "q": "Q", "choices": ["① a", "② b", "③ c", "④ d"],
                                  "answer": ans, "explain": ex}
        c_bad = answer_explain_check(base_q("①", "따라서 답은 ③이다."))
        ok("ae_mismatch_found", c_bad["checked"] and c_bad["mismatch"] and c_bad["stated"] == "③", str(c_bad))
        c_good = answer_explain_check(base_q("③", "정답은 ③이다."))
        ok("ae_match_ok", c_good["checked"] and not c_good["mismatch"])
        c_none = answer_explain_check(base_q("①", "인성은 힘을 받았을 때 깨지지 않는 성질이다."))
        ok("ae_no_mention_passes", not c_none["checked"] and not c_none["mismatch"])
        c_neg = answer_explain_check(base_q("③", "③ 링게이지는 측정 도구이므로 정답이 아닙니다."))
        ok("ae_negated_skipped", not c_neg["checked"] or not c_neg["mismatch"], str(c_neg))
        ok("ae_tag_holds", tag_question(base_q("①", "따라서 답은 ③이다."), {})[0] == "미확인"
           and tag_question(base_q("①", "따라서 답은 ③이다."), {})[1] == "answer_explain_mismatch")
        sg_ok, sg_reasons = second_gate(base_q("①", "따라서 답은 ③이다."), {"ae-1": {"tier": 1, "active": True}},
                                        "핵심", "tier1")
        ok("ae_second_gate_holds", sg_ok is False and "answer_explain_mismatch" in sg_reasons, str(sg_reasons))
        data_ae = dict(data)
        bank_ae = [dict(q) for q in data["bank"]]
        for q in bank_ae:
            if q["id"] == "core-0":
                q["explain"] = "따라서 답은 ④이다."
        data_ae["bank"] = bank_ae
        plan_ae = build_plan("2026-12-29", "basic", paths=paths, data=data_ae, history={}, fsrs_due=[])
        ok("ae_plan_excludes_mismatch", all(it["qid"] != "core-0" for it in plan_ae["items"])
           and plan_ae["excluded"]["answer_explain_mismatch_excluded"] >= 1,
           str(plan_ae["excluded"].get("answer_explain_mismatch_excluded")))

        # 11) 법령 개정 해시 변경분 자동 보류
        ok("law_held_changed", law_guard_status("1. 철도안전법", {"last_changed": ["철도안전법"]})["held"] is True)
        ok("law_not_held_other", law_guard_status("3. 도시철도법", {"last_changed": ["철도안전법"]})["held"] is False)
        ok("law_none_rule", law_guard_status("기계재료", {"last_changed": ["철도안전법"]})["law"] == "")
        law_file = Path(td) / "rail_law_hash.json"
        law_file.write_text(json.dumps({"schema": "rail_law_hash.v1", "checked_at": "2026-12-29T02:07:03+09:00",
                                         "laws": {"철도안전법": {"hash": "x"}}, "last_changed": ["철도안전법"]},
                                        ensure_ascii=False), encoding="utf-8")
        prev_law = os.environ.get("STUDY_AUTO_QUIZ_LAW_HASH")
        try:
            os.environ["STUDY_AUTO_QUIZ_LAW_HASH"] = str(law_file)
            data_law = dict(data)
            data_law["mock"] = dict(data["mock"], law=[
                {"id": "lw-1", "section": "1. 철도안전법", "q": "Q1", "choices": ["① a", "② b"], "a": "①", "why": "해설"},
                {"id": "lw-2", "section": "3. 도시철도법", "q": "Q2", "choices": ["① a", "② b"], "a": "①", "why": "해설"},
            ])
            plan_law = build_plan("2026-12-29", "basic", paths=paths, data=data_law, history={}, fsrs_due=[])
            lg = plan_law["law_guard"]
            ok("law_plan_holds_changed", lg["held_count"] == 1 and lg["held_ids"] == ["law-lw-1"], str(lg))
        finally:
            if prev_law is None:
                os.environ.pop("STUDY_AUTO_QUIZ_LAW_HASH", None)
            else:
                os.environ["STUDY_AUTO_QUIZ_LAW_HASH"] = prev_law

        # 12) 빈 슬롯 정직 안내(부족 사유 + 대체 단원 선택)
        ok("shortage_notices_present", len(plan_s.get("shortage_notices") or []) > 0
           and len(plan_s.get("shortage_notices") or []) == len(plan_s.get("shortages") or []))
        ok("shortage_notice_honest_text", all(
            ("부족" in n["message"]) and n["message"].rstrip().endswith("다.") and n.get("alternative")
            for n in plan_s["shortage_notices"]), str(plan_s["shortage_notices"])[:200])
        ok("shortage_summary_text", "부족" in plan_s.get("shortage_summary", "") and "빈 자리" in plan_s["shortage_summary"])
        ok("shortage_notice_none_when_full", plan.get("shortage_notices") == []
           and plan.get("shortage_summary") == "부족한 자리 없이 오늘 출제를 모두 채웠다.",
           str(plan.get("shortage_summary")))

    return (len(msgs) == 0), checks, msgs


# ───────────────────────── CLI ─────────────────────────
def _print(obj: Any, as_json: bool) -> None:
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=1))
    else:
        print(json.dumps(obj, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="공부앱 0원 자동 출제 엔진(6:4 · 기사급 2중 차단 · 연속 오답 3단)")
    ap.add_argument("--selftest", action="store_true", help="합성 픽스처 자체시험")
    ap.add_argument("--build", action="store_true", help="오늘 자동 출제 계획 생성")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (기본: 오늘 KST)")
    ap.add_argument("--mode", default="basic", choices=list(MODE_SPECS.keys()))
    ap.add_argument("--dry-run", action="store_true", help="쓰기 없이 계획만")
    ap.add_argument("--publish-adapter", action="store_true", help="study-v2/data/auto_quiz.json 정적 어댑터 파일도 씀")
    ap.add_argument("--tag-audit", action="store_true", help="전수 5등급 태깅 분포 감사")
    ap.add_argument("--map-textbook", action="store_true", help="기본서 단원 링크 매핑 실측")
    ap.add_argument("--qid", action="append", default=[], help="--map-textbook 대상 qid(여러 번)")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--wrong-reasons", action="store_true", help="틀린 이유 5종 목록")
    ap.add_argument("--streak", default=None, help="qid의 연속 오답 단계 미리보기")
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--out", default=None, help="JSON 저장 경로(태그 감사 등)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    if a.selftest:
        ok, n, msgs = run_selftest()
        print(json.dumps({"module": "study_auto_quiz_0tok", "ok": ok, "tests": n,
                          "fail": msgs[:10], "version": VERSION}, ensure_ascii=False))
        return 0 if ok else 1

    paths = Paths.from_env()
    if a.status:
        data = load_dataset(paths)
        print(json.dumps({
            "module": "study_auto_quiz_0tok", "version": VERSION, "enabled": is_enabled(),
            "env_flag": ENV_FLAG, "paths": {"bank": str(paths.bank), "out": str(paths.out),
                                            "adapter_out": str(paths.adapter_out)},
            "files": {k: Path(getattr(paths, k)).is_file() for k in
                      ("bank", "overlay", "units", "mock", "review_db")},
            "bank_count": len(data.get("bank") or []),
            "out_exists": paths.out.is_file(),
        }, ensure_ascii=False))
        return 0

    if a.wrong_reasons:
        _print({"ok": True, "count": len(WRONG_REASONS), "wrong_reasons": list_wrong_reasons(),
                "consecutive_wrong_steps": [CONSECUTIVE_WRONG_STEPS[i] for i in (1, 2, 3)]}, True)
        return 0

    if a.streak:
        data = load_dataset(paths)
        q = next((x for x in data.get("bank") or [] if isinstance(x, dict) and x.get("id") == a.streak), None)
        if not q:
            print(json.dumps({"ok": False, "error": "qid_not_found"}, ensure_ascii=False))
            return 1
        uidx = build_unit_index(data.get("units") or {})
        _print({"ok": True, "qid": a.streak, "count": a.count,
                "action": wrong_streak_action(a.count, q, uidx)}, True)
        return 0

    if a.tag_audit:
        if not is_enabled():
            print(json.dumps({"ok": False, "disabled": True, "env": ENV_FLAG + "=0"}, ensure_ascii=False))
            return 0
        audit = run_tag_audit(paths)
        if a.out:
            audit["written"] = atomic_write_json(Path(a.out), audit)
        _print(audit, a.json)
        return 0

    if a.map_textbook:
        res = run_map_textbook(paths, qids=a.qid or None, limit=a.limit)
        if a.out:
            res["written"] = atomic_write_json(Path(a.out), res)
        _print(res, a.json)
        return 0 if res.get("ok") else 1

    if a.build:
        res = run_build(paths, a.date, a.mode, write=not a.dry_run, publish_adapter=a.publish_adapter)
        if a.out and res.get("ok"):
            res["written"] = res.get("written", []) + [atomic_write_json(Path(a.out), res)]
        if a.json:
            _print(res, True)
        else:
            c = res.get("counts") or {}
            print(json.dumps({"ok": res.get("ok"), "disabled": res.get("disabled", False),
                              "date": res.get("date"), "mode": res.get("mode"),
                              "counts": c, "quality": res.get("quality"), "shortages": res.get("shortages"),
                              "written": res.get("written")}, ensure_ascii=False))
        if res.get("disabled"):
            return 0
        return 0 if res.get("ok") else 1

    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
