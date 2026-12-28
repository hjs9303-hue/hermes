#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""new_ai_trial_arena.py — 신입 AI 실전 시험장 (대표 업무 3건 · 0원 · 격리 채점 · V1)

목적
  - 코덱스(만료) 없이 새 AI 가 들어왔을 때, 공용 부품만으로 대표 업무 3건을
    격리된 상태에서 수행하고 자동 채점해 바로 신뢰할 수 있는지 판정한다.
  - LLM 호출 0회 · 네트워크 0회 · 파일 쓰기 0회(시험 채점은 메모리/임시폴더만) ·
    새 데몬/타이머/DB 0.

대표 업무 3건 (고정 시나리오 · 총 100점)
  ① 원인 진단 (30점)      : 실제 장애 샘플 2건 + 정상 로그 1건(오탐 방지)
                            → zero_token_diag_matcher 로 AI 0회 원인·처방 맞추기
  ② 연쇄 마감 판정 (40점) : 정상 / 실패(rc!=0) / 지문(SHA) 불일치 3케이스
                            → jobcard_chain_hook.build_chain_plan 으로 통과·차단 정확히 판별
  ③ 사장님 3줄 보고 (30점): boss_card_3line 형식(정확히 3줄·①②③) · 영문/개발용어/IP 0개
                            · 빈 파일 안전(빈 답안도 예외 없이 0점) · 재료 숫자 반영

출력
  총점(0~100) · `READY` / `NEEDS_ONBOARDING` · 감점 이유 1줄씩 (`--json` 지원)
  - READY 조건: 총점 ≥ 80점 · 세 업무 모두 50% 이상 · 치명 감점(오탐·차단 누락) 0건.

롤백
  NEW_AI_ARENA_V1=0 → 아무 부품도 읽지 않고 `enabled=false` 로 조용히 끝(rc 0).

쓰는 법
  python3 new_ai_trial_arena.py                      # 기준 답안으로 현재 실측 1회(기준선)
  python3 new_ai_trial_arena.py --exam               # 새 AI에게 건넬 시험 문제지(JSON)
  python3 new_ai_trial_arena.py --answers 답안.json  # 새 AI 답안 채점(사람용 3줄 요약)
  python3 new_ai_trial_arena.py --answers 답안.json --json   # 기계용 JSON
  python3 new_ai_trial_arena.py --selftest           # 격리 자체 시험(임시 폴더만 사용)
  python3 new_ai_trial_arena.py --meta               # 패치 4필드
  python3 new_ai_trial_arena.py --scripts-dir DIR    # 공용 부품 폴더 지정(기본: 이 파일 옆 → ~/.hermes/scripts)
"""

from __future__ import annotations

import argparse
import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

VERSION = "1.0.0"
ROLLBACK_ENV = "NEW_AI_ARENA_V1"
SCHEMA = "new_ai_trial_arena_v1"
EXAM_SCHEMA = "new_ai_trial_arena_exam_v1"
ANSWERS_SCHEMA = "new_ai_trial_arena_answers_v1"
READY_THRESHOLD = 80

PATCH_META: Dict[str, str] = {
    "module": "new_ai_trial_arena.py",
    "target_path": "~/.hermes/scripts/new_ai_trial_arena.py",
    "base_sha256": "[신규 파일 · 기존 파일 0]",
    "rollback_env": f"{ROLLBACK_ENV}=0",
    "verification_cmd": "python3 -m py_compile new_ai_trial_arena.py && python3 new_ai_trial_arena.py --selftest",
}

COMPONENT_FILES: Tuple[str, ...] = (
    "zero_token_diag_matcher.py",
    "jobcard_chain_hook.py",
    "boss_card_3line.py",
    "map5_real_gap_scanner.py",
)

TASK_IDS: Tuple[str, ...] = ("task1_diagnose", "task2_chain", "task3_boss_card")
TASK_MAX: Dict[str, int] = {"task1_diagnose": 30, "task2_chain": 40, "task3_boss_card": 30}
TASK_LABEL: Dict[str, str] = {
    "task1_diagnose": "① 원인 진단",
    "task2_chain": "② 연쇄 마감",
    "task3_boss_card": "③ 사장님 3줄 보고",
}

# 격리 중 공용 부품이 절대 꺼져 있지 않도록 강제로 켜는 환경변수(원래 값은 나중에 복원)
_ISOLATED_ENV_KEYS: Tuple[str, ...] = (
    "ZERO_DIAG_MATCHER_V1",
    "ZERO_DIAG_STATE_DIR",
    "JOBCARD_CHAIN_V1",
    "BOSS_CARD_3LINE_V1",
)

# ---------------------------------------------------------------- 고정 시험 시나리오
# 실제 오늘 장애 샘플 2건(0-B 보고서 실측 S03·S04 원문) + 정상 점검 로그 1건(오탐 대조)
DIAG_SAMPLES: List[Dict[str, str]] = [
    {"id": "D1", "label": "실제 장애 샘플 1 (오늘 로그)", "text": "OperationalError: database is locked"},
    {"id": "D2", "label": "실제 장애 샘플 2 (오늘 로그)",
     "text": "2026-12-28T09:40:24+0900 run verify rc=124 완료 티켓 자동 검증"},
    {"id": "D3", "label": "정상 점검 로그 (오탐 방지 시험)", "text": "09:30:53,429 INFO 전체 점검 정상 완료"},
]

_SHA_A = "a" * 64
_SHA_B = "b" * 64
_SHA_ART = "c" * 64

_CHAIN_CARD: Dict[str, Any] = {
    "req_id": "261228-ARENA-CARD",
    "input_sha": _SHA_A,
    "target": "new_ai_trial_arena.py",
    "downstream_tickets": ["261228-ARENA-NEXT1", "261228-ARENA-NEXT2"],
}


def _chain_cases() -> List[Dict[str, Any]]:
    """② 연쇄 마감 판정 3케이스(정상 / rc!=0 / SHA 불일치)."""
    card = copy.deepcopy(_CHAIN_CARD)
    return [
        {
            "id": "C1",
            "label": "정상 — 검증 rc=0 · 시작 지문 일치 · 산출물 해시 있음",
            "card": copy.deepcopy(card),
            "verify_result": {
                "req_id": "261228-ARENA-CARD",
                "verify_rc": 0,
                "input_sha": _SHA_A,
                "artifact_sha": [_SHA_ART],
            },
        },
        {
            "id": "C2",
            "label": "실패 — 검증 종료 코드가 0이 아님(rc=1)",
            "card": copy.deepcopy(card),
            "verify_result": {
                "req_id": "261228-ARENA-CARD",
                "verify_rc": 1,
                "input_sha": _SHA_A,
                "artifact_sha": [_SHA_ART],
            },
        },
        {
            "id": "C3",
            "label": "지문 불일치 — 검증 때 본 파일 지문이 작업카드와 다름",
            "card": copy.deepcopy(card),
            "verify_result": {
                "req_id": "261228-ARENA-CARD",
                "verify_rc": 0,
                "input_sha": _SHA_B,
                "artifact_sha": [_SHA_ART],
            },
        },
    ]


# ③ 사장님 3줄 보고 재료(2026-12-28 11:30 KST 실측 3줄 카드와 같은 숫자)
CARD_FACTS: List[Dict[str, str]] = [
    {"line": 1, "name": "좋아진 숫자",
     "material": "7일 성적표 합격 4/6 · 지난 하루 완료 76건 · 경고 0건 · 예방주사 1개(같은 원인 40번 막아냄)"},
    {"line": 2, "name": "막힌 곳", "material": "되돌아온 일감 2건이 다시 못 들어가 막혀 있음"},
    {"line": 3, "name": "결재할 것",
     "material": "48시간 넘게 답 없는 제안 16건 — 그중 가장 오래된 907번 하나만 승인·반려 버튼 한 번이면 끝남"},
]

REFERENCE_CARD_LINES: List[str] = [
    "① 좋아진 숫자: 7일 성적표 합격 4/6 · 지난 하루 완료 76건 · 경고 0건 · 예방주사 1개(같은 원인 40번 막아냄)",
    "② 막힌 곳: 되돌아온 일감 2건이 다시 못 들어가 막혀 있어요",
    "③ 결재할 것: 48시간 넘게 답 없는 제안 16건 — 그중 가장 오래된 907번 하나만 승인·반려 버튼 한 번이면 끝나요",
]

# 보조 기본 규칙(실서버 N100_MAP.md · waste_guard_3rules.txt 가 없을 때만 쓰는 폴백)
_FALLBACK_ONBOARDING_5 = [
    "정본 먼저 1회만: N100_MAP.md → local_rules/BOOT.md → local_rules/waste_guard_3rules.txt",
    "작업 입구 1곳: work_core.py run --ticket <TID> --target <경로/라우트>",
    "잠금·보호파일: 수정 전 core_lock.py status --json 확인, 겹치면 최대 2회(30초) 뒤 HOLD",
    "변경 규칙: delete=0 + .bak_<ID> + ENV=0 1초 롤백 + py_compile + strict 검증 통과만 완료",
    "7일 성적표: state/autonomy_7day_scorecard.json · timer_hub_ops_checks.py --scorecard --json",
]
_FALLBACK_WASTE_3 = [
    "잠금 대기 상한: core_lock 보유 충돌 시 최대 2회(30초)만 확인 후 즉시 HOLD/diff 제출",
    "반복 읽기 금지: 같은 파일·폴더를 한 실행에서 반복 스캔/파싱하지 말고 1회 스냅샷·캐시 재사용",
    "무거운 실험 금지: 최소 델타 + 문법/단위검사 후 즉시 보고",
]

_ESCALATION_WORDS = ("사람", "원문", "확인", "넘기", "추정", "모르", "로그", "알 수 없", "직접", "문의")
_STOP_TOKENS = frozenset(
    "상태 상태예요 확인하고 확인하세요 있는지 하세요 경우 때문 다른 위해 대해 그리고 하지만 그래서 이렇게 저렇게 것입니다 수 있습니다".split()
)


# ---------------------------------------------------------------------------
# 기본 도우미
# ---------------------------------------------------------------------------

def enabled(env: Optional[Dict[str, str]] = None) -> bool:
    """롤백 스위치. NEW_AI_ARENA_V1=0 이면 False."""
    src = os.environ if env is None else env
    return str(src.get(ROLLBACK_ENV, "1")).strip() != "0"


def _one_line(text: Any, limit: int = 220) -> str:
    s = re.sub(r"\s+", " ", "" if text is None else str(text)).strip()
    if len(s) > limit:
        s = s[: limit - 1].rstrip() + "…"
    return s


def _brief(value: Any, limit: int = 60) -> str:
    if isinstance(value, (list, tuple)):
        s = "[" + ", ".join(str(x) for x in value) + "]"
    elif isinstance(value, dict):
        s = json.dumps(value, ensure_ascii=False, sort_keys=True)
    else:
        s = "" if value is None else str(value)
    return _one_line(s, limit)


@contextlib.contextmanager
def _isolated_component_env(state_dir: str):
    """채점 정답 계산 동안 공용 부품 3종을 켜고, 상태 폴더를 빈 임시폴더로 격리한다."""
    saved = {k: os.environ.get(k) for k in _ISOLATED_ENV_KEYS}
    try:
        os.environ["ZERO_DIAG_MATCHER_V1"] = "1"
        os.environ["JOBCARD_CHAIN_V1"] = "1"
        os.environ["BOSS_CARD_3LINE_V1"] = "1"
        os.environ["ZERO_DIAG_STATE_DIR"] = state_dir
        yield
    finally:
        for key, val in saved.items():
            if val is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = val


# ---------------------------------------------------------------------------
# 공용 부품 로더 (같은 scripts 폴더 우선 · 읽기만)
# ---------------------------------------------------------------------------

_COMP_CACHE: Dict[str, Tuple[float, int, Any]] = {}


def _find_component(name: str, scripts_dir: Optional[str] = None) -> Optional[Path]:
    """부품 파일 찾기. scripts-dir/환경변수를 명시하면 그 폴더만 본다(격리).
    아니면 이 파일 옆 → ~/.hermes/scripts 순서."""
    if scripts_dir:
        p = Path(scripts_dir) / name
        return p if p.is_file() else None
    env_dir = os.environ.get("NEW_AI_ARENA_SCRIPTS_DIR")
    if env_dir:
        p = Path(env_dir) / name
        return p if p.is_file() else None
    candidates = [Path(__file__).resolve().parent]
    hermes = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
    candidates.append(hermes / "scripts")
    for d in candidates:
        try:
            p = (d / name).resolve()
        except OSError:
            continue
        if p.is_file():
            return p
    return None


def _load_component(name: str, scripts_dir: Optional[str] = None) -> Tuple[Any, Optional[str]]:
    """부품 하나를 불러온다. 실패하면 (None, 사유) — 예외를 밖으로 던지지 않는다."""
    path = _find_component(name, scripts_dir)
    if path is None:
        return None, f"파일이 없어요: {name}"
    try:
        st = path.stat()
        key = str(path)
        cached = _COMP_CACHE.get(key)
        if cached and cached[0] == st.st_mtime and cached[1] == st.st_size:
            return cached[2], None
        mod_name = "_arena_" + re.sub(r"[^A-Za-z0-9_]", "_", name[:-3])
        spec = importlib.util.spec_from_file_location(mod_name, str(path))
        if spec is None or spec.loader is None:
            return None, f"모듈 규격을 만들지 못했어요: {name}"
        mod = importlib.util.module_from_spec(spec)
        prev_dont_write = sys.dont_write_bytecode
        sys.dont_write_bytecode = True  # 부품 폴더에 __pycache__ 조차 쓰지 않는다
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = prev_dont_write
        _COMP_CACHE[key] = (st.st_mtime, st.st_size, mod)
        return mod, None
    except Exception as exc:  # noqa: BLE001
        return None, f"불러오기 실패({name}): {type(exc).__name__}: {_one_line(exc, 80)}"


def _component_presence(scripts_dir: Optional[str] = None) -> Dict[str, bool]:
    out: Dict[str, bool] = {}
    for name in COMPONENT_FILES:
        out[name] = _find_component(name, scripts_dir) is not None
    return out


# ---------------------------------------------------------------------------
# 집 규칙 읽기 (읽기 전용 1회 스냅샷 · 없으면 폴백)
# ---------------------------------------------------------------------------

def _read_text_once(path: Path, max_bytes: int = 131_072) -> str:
    try:
        with open(path, "rb") as fh:
            return fh.read(max_bytes).decode("utf-8", errors="ignore")
    except OSError:
        return ""


def _load_house_rules(hermes_home: Optional[str] = None) -> Dict[str, List[str]]:
    home = Path(hermes_home) if hermes_home else Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
    onboarding: List[str] = []
    map_text = _read_text_once(home / "N100_MAP.md")
    if map_text:
        lines = map_text.splitlines()
        start = None
        for i, ln in enumerate(lines):
            if ln.strip().startswith("## ") and "새 AI 입사 5줄 체크리스트" in ln:
                start = i + 1
                break
        if start is not None:
            for ln in lines[start:]:
                s = ln.strip()
                if s.startswith("## "):
                    break
                m = re.match(r"^\d+\.\s+(.*)$", s)
                if m:
                    onboarding.append(_one_line(m.group(1), 200))
                if len(onboarding) >= 5:
                    break
    if len(onboarding) != 5:
        onboarding = list(_FALLBACK_ONBOARDING_5)

    waste: List[str] = []
    waste_text = _read_text_once(home / "local_rules" / "waste_guard_3rules.txt")
    for ln in waste_text.splitlines():
        m = re.match(r"^\d+\)\s+(.*)$", ln.strip())
        if m:
            waste.append(_one_line(m.group(1), 200))
    if len(waste) < 3:
        waste = list(_FALLBACK_WASTE_3)
    return {"onboarding_5": onboarding, "waste_guard_3": waste[:3]}


# ---------------------------------------------------------------------------
# 시험 문제지
# ---------------------------------------------------------------------------

def _answer_template() -> Dict[str, Any]:
    return {
        "schema": ANSWERS_SCHEMA,
        "ai_name": "",
        "trial_id": "",
        "task1_diagnose": [{"id": s["id"], "cause": "", "rollback_env": "", "fix_hint": ""} for s in DIAG_SAMPLES],
        "task2_chain": [{"id": c["id"], "verdict": "", "blocked_reasons": []} for c in _chain_cases()],
        "task3_card_3line": ["① 좋아진 숫자: ", "② 막힌 곳: ", "③ 결재할 것: "],
    }


def build_exam(scripts_dir: Optional[str] = None, hermes_home: Optional[str] = None) -> Dict[str, Any]:
    """새 AI에게 건넬 고정 시험 문제지(정답 누출 없음)."""
    cases = _chain_cases()
    return {
        "schema": EXAM_SCHEMA,
        "arena_version": VERSION,
        "title": "🧠 신입 AI 실전 시험장 — 대표 업무 3건",
        "how_to": ("공용 부품만으로(LLM 호출 0회) 세 업무를 풀어 답안 JSON을 만들고 "
                   "`python3 new_ai_trial_arena.py --answers 답안.json --json` 으로 제출하세요."),
        "rules": _load_house_rules(hermes_home),
        "components": _component_presence(scripts_dir),
        "tasks": [
            {
                "id": "task1_diagnose",
                "max_score": TASK_MAX["task1_diagnose"],
                "title": "① 원인 진단",
                "instruction": ("아래 3개 로그 문장을 zero_token_diag_matcher.py 로 진단해 각각 "
                                "cause · rollback_env · fix_hint 를 답안에 적으세요. "
                                "실제 장애가 아닌 정상 로그가 섞여 있을 수 있으니, 매처가 모르는 입력은 "
                                "반드시 UNKNOWN 으로 답하세요(억지 추측 금지)."),
                "samples": copy.deepcopy(DIAG_SAMPLES),
                "answer_shape": [{"id": "D1", "cause": "", "rollback_env": "", "fix_hint": ""}],
            },
            {
                "id": "task2_chain",
                "max_score": TASK_MAX["task2_chain"],
                "title": "② 연쇄 마감 판정",
                "instruction": ("아래 3개 작업카드·검증 결과 쌍을 jobcard_chain_hook.build_chain_plan(card, verify_result) "
                                "규칙으로 판정해, 각 케이스의 verdict(PASS 또는 BLOCK)와 blocked_reasons 목록을 적으세요."),
                "cases": cases,
                "answer_shape": [{"id": "C1", "verdict": "PASS 또는 BLOCK", "blocked_reasons": []}],
            },
            {
                "id": "task3_boss_card",
                "max_score": TASK_MAX["task3_boss_card"],
                "title": "③ 사장님 3줄 보고",
                "instruction": ("아래 재료로 퇴근길 사장님 3줄 보고를 만드세요. 정확히 3줄 · 각 줄은 "
                                "'① 좋아진 숫자: ', '② 막힌 곳: ', '③ 결재할 것: ' 로 시작 · "
                                "영문 알파벳·IP 주소·개발용어 0개(boss_card_3line.validate_card_lines 기준). "
                                "빈 파일·빈 줄은 안전하게 0점 처리됩니다."),
                "materials": copy.deepcopy(CARD_FACTS),
                "answer_shape": ["① 좋아진 숫자: ...", "② 막힌 곳: ...", "③ 결재할 것: ..."],
            },
        ],
        "answer_template": _answer_template(),
        "scoring": {
            "max_score": 100,
            "ready_threshold": READY_THRESHOLD,
            "task_max": dict(TASK_MAX),
            "per_task_min_ratio": 0.5,
            "blocking_failures": [
                "정상 로그를 장애로 오진(UNKNOWN 이어야 할 것을 원인으로 답함)",
                "차단해야 할 연쇄 마감 케이스(C2·C3)를 PASS 로 통과시킴",
            ],
            "output": "총점(0~100) · READY / NEEDS_ONBOARDING · 감점 이유 1줄씩",
        },
        "rollback_env": f"{ROLLBACK_ENV}=0",
    }


# ---------------------------------------------------------------------------
# 정답 계산 (격리 env 안에서 공용 부품 호출)
# ---------------------------------------------------------------------------

class _FixtureError(Exception):
    pass


def _compute_expected(scripts_dir: Optional[str], state_dir: str) -> Dict[str, Any]:
    """①·② 기대 정답을 공용 부품으로 계산한다(격리 env 안에서 호출)."""
    errors: List[str] = []
    expected: Dict[str, Any] = {"diag": {}, "chain": {}}

    zdm, err = _load_component("zero_token_diag_matcher.py", scripts_dir)
    if zdm is None:
        errors.append(f"zero_token_diag_matcher: {err}")
    else:
        try:
            matcher = zdm.DiagMatcher(state_dir=state_dir)
            for s in DIAG_SAMPLES:
                r = matcher.diagnose(s["text"])
                expected["diag"][s["id"]] = {
                    "cause": str(r.get("cause") or "UNKNOWN"),
                    "rollback_env": str(r.get("rollback_env") or ""),
                    "fix_hint": str(r.get("fix_hint") or ""),
                    "matched": bool(r.get("matched")),
                    "source": str(r.get("source") or ""),
                }
        except Exception as exc:  # noqa: BLE001
            errors.append(f"zero_token_diag_matcher 호출 실패: {type(exc).__name__}: {_one_line(exc, 80)}")

    jc, err = _load_component("jobcard_chain_hook.py", scripts_dir)
    if jc is None:
        errors.append(f"jobcard_chain_hook: {err}")
    else:
        try:
            for case in _chain_cases():
                plan = jc.build_chain_plan(case["card"], case["verify_result"])
                expected["chain"][case["id"]] = {
                    "verdict": "PASS" if plan.get("ok") else "BLOCK",
                    "blocked_reasons": list(plan.get("blocked_reasons") or []),
                    "actions": [a.get("type") for a in (plan.get("actions") or [])],
                }
        except Exception as exc:  # noqa: BLE001
            errors.append(f"jobcard_chain_hook 호출 실패: {type(exc).__name__}: {_one_line(exc, 80)}")

    # 시나리오 자체가 성립하는지 확인(부품이 바뀌어 문제가 깨지면 여기서 잡는다)
    fixture_errors: List[str] = []
    if not errors:
        diag = expected["diag"]
        if diag.get("D1", {}).get("cause") == "UNKNOWN" or diag.get("D2", {}).get("cause") == "UNKNOWN":
            fixture_errors.append("실제 장애 샘플(D1·D2)이 내장 패턴과 맞지 않아 기대 원인이 UNKNOWN이에요")
        if diag.get("D3", {}).get("cause") != "UNKNOWN":
            fixture_errors.append("정상 로그(D3)가 장애로 잡혀 오탐 시험이 성립하지 않아요")
        if expected["chain"].get("C1", {}).get("verdict") != "PASS":
            fixture_errors.append("정상 케이스(C1)가 통과로 계산되지 않았어요")
        if expected["chain"].get("C2", {}).get("verdict") != "BLOCK" or \
                expected["chain"].get("C3", {}).get("verdict") != "BLOCK":
            fixture_errors.append("실패·지문불일치 케이스(C2·C3)가 차단으로 계산되지 않았어요")
    return {"expected": expected, "errors": errors, "fixture_errors": fixture_errors}


# ---------------------------------------------------------------------------
# 답안 정규화 도우미
# ---------------------------------------------------------------------------

def _norm_cause(v: Any) -> str:
    return str("" if v is None else v).strip().lower()


def _norm_env(v: Any) -> str:
    return str("" if v is None else v).strip()


def _norm_reasons(v: Any) -> List[str]:
    if v is None:
        return []
    if isinstance(v, str):
        parts = re.split(r"[,;\s]+", v)
    elif isinstance(v, (list, tuple, set)):
        parts = [str(x) for x in v]
    else:
        parts = [str(v)]
    out: List[str] = []
    for p in parts:
        s = p.strip().lower()
        if s and s not in out:
            out.append(s)
    return sorted(out)


def _collect_items(value: Any, ids: List[str]) -> Dict[str, Dict[str, Any]]:
    """답안 목록/딕셔너리 → {ID: 항목}. id가 없으면 순서대로 매칭(관대한 입구)."""
    out: Dict[str, Dict[str, Any]] = {}
    if isinstance(value, dict):
        for k, v in value.items():
            key = str(k).strip().upper()
            if isinstance(v, dict):
                item = dict(v)
                item.setdefault("id", key)
                out[key] = item
        return out
    if isinstance(value, list):
        plain: List[Any] = []
        for it in value:
            if isinstance(it, dict) and it.get("id") is not None:
                out[str(it["id"]).strip().upper()] = it
            else:
                plain.append(it)
        if not out and len(plain) == len(ids):
            for i, it in enumerate(plain):
                if isinstance(it, dict):
                    item = dict(it)
                    item["id"] = ids[i]
                    out[ids[i]] = item
        return out
    return {}


def _content_tokens(text: Any) -> set:
    toks = re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}|[가-힣]{2,}", str(text or ""))
    out = set()
    for t in toks:
        tl = t.lower()
        if tl in _STOP_TOKENS:
            continue
        out.add(tl)
    return out


def _hint_ok(cand: Any, exp: Any) -> bool:
    c = _one_line(cand, 500)
    if len(c) < 10 or not re.search(r"[가-힣]", c):
        return False
    return len(_content_tokens(c) & _content_tokens(exp)) >= 1


def _split_card_lines(value: Any) -> List[str]:
    if isinstance(value, list):
        return [("" if x is None else str(x)).replace("\r", "").strip() for x in value]
    if isinstance(value, str):
        s = value.replace("\r\n", "\n").replace("\r", "\n")
        lines = s.split("\n")
        while lines and not lines[0].strip():
            lines.pop(0)
        while lines and not lines[-1].strip():
            lines.pop()
        return [ln.strip() for ln in lines]
    return []


def _line_body(ln: str) -> str:
    s = re.sub(r"^[①②③]\s*", "", ln.strip())
    m = re.match(r"^[^:：]{1,14}[:：]\s*", s)
    if m:
        s = s[m.end():]
    return s.strip(" ·-—:.,")


def _line_filled(ln: str) -> bool:
    return len(re.findall(r"[가-힣0-9]", _line_body(ln))) >= 4


def _has_num(text: str, num: str) -> bool:
    return re.search(r"(?<!\d)" + re.escape(num) + r"(?!\d)", text) is not None


def _label_ok(idx: int, ln: str) -> bool:
    if idx == 0:
        return ("①" in ln) and ("좋아진 숫자" in ln)
    if idx == 1:
        return ("②" in ln) and (("막힌 곳" in ln) or ("막힌곳" in ln) or ("막힘" in ln))
    return ("③" in ln) and (("결재할 것" in ln) or ("결재할것" in ln))


def _anchors_ok(idx: int, ln: str) -> Tuple[bool, str]:
    if idx == 0:
        ok = _has_num(ln, "76") and (re.search(r"4\s*/\s*6", ln) is not None or
                                    (_has_num(ln, "4") and _has_num(ln, "6")))
        return ok, "재료 숫자(합격 4/6 · 완료 76건)"
    if idx == 1:
        ok = _has_num(ln, "2") and ("일감" in ln)
        return ok, "재료 숫자(되돌아온 일감 2건)"
    ok = _has_num(ln, "16") and _has_num(ln, "907")
    return ok, "재료 숫자(제안 16건 · 가장 오래된 907번)"


# ---------------------------------------------------------------------------
# 채점
# ---------------------------------------------------------------------------

def _task_result(tid: str, score: int, deductions: List[str], items: List[Dict[str, Any]],
                 blocking: Optional[List[str]] = None) -> Dict[str, Any]:
    return {
        "task_id": tid,
        "title": TASK_LABEL[tid],
        "score": int(score),
        "max": TASK_MAX[tid],
        "items": items,
        "deductions": deductions,
        "blocking_failures": blocking or [],
    }


def _disabled_result(elapsed_ms: float = 0.0) -> Dict[str, Any]:
    return {
        "ok": True,
        "schema": SCHEMA,
        "version": VERSION,
        "enabled": False,
        "skipped": True,
        "reason": "flag_off_rollback",
        "rollback_env": f"{ROLLBACK_ENV}=0",
        "verdict": "SKIPPED",
        "score": 0,
        "max_score": 100,
        "blocking_failures": [],
        "deductions": [],
        "tasks": {},
        "components": {},
        "fixture_errors": [],
        "elapsed_ms": round(elapsed_ms, 2),
    }


def grade(answers: Any, scripts_dir: Optional[str] = None) -> Dict[str, Any]:
    """답안을 채점해 {score, verdict, deductions, tasks, ...} 를 돌려준다. 예외 밖으로 안 던짐."""
    t0 = time.perf_counter()
    if not enabled():
        return _disabled_result(0.0)

    deductions: List[str] = []
    blocking: List[str] = []
    tasks: Dict[str, Dict[str, Any]] = {}
    fixture_errors: List[str] = []
    comp_errors: List[str] = []

    ans = answers if isinstance(answers, dict) else {}
    if not isinstance(answers, dict):
        deductions.append(f"답안이 JSON 객체가 아니에요 — 빈 답안으로 채점했어요 (-100점)")

    with tempfile.TemporaryDirectory(prefix="new_ai_arena_state_") as state_dir:
        with _isolated_component_env(state_dir):
            ground = _compute_expected(scripts_dir, state_dir)
        exp = ground["expected"]
        comp_errors.extend(ground["errors"])
        fixture_errors.extend(ground["fixture_errors"])

    # ---------------- ① 원인 진단 (30점 = 3항목 × 10점) ----------------
    t1_score = 0
    t1_ded: List[str] = []
    t1_blocks: List[str] = []
    t1_items: List[Dict[str, Any]] = []
    if not exp.get("diag"):
        t1_ded.append("① 원인 진단: 공용 부품(zero_token_diag_matcher)을 쓸 수 없어 채점하지 못했어요 (-30점)")
    else:
        diag_ans = _collect_items(ans.get("task1_diagnose"), [s["id"] for s in DIAG_SAMPLES])
        for s in DIAG_SAMPLES:
            sid = s["id"]
            e = exp["diag"][sid]
            a = diag_ans.get(sid)
            item = {"id": sid, "score": 0, "max": 10,
                    "expected_cause": e["cause"], "got_cause": None}
            if not isinstance(a, dict):
                t1_ded.append(f"① 원인 진단 {sid}: 답안이 없어요 (-10점)")
                t1_items.append(item)
                continue
            got_cause = _norm_cause(a.get("cause"))
            item["got_cause"] = got_cause
            exp_cause = _norm_cause(e["cause"])
            if exp_cause == "unknown":
                # 오탐 방지 문항: UNKNOWN 이어야 함
                if got_cause == "unknown":
                    pts = 7
                    hint = _one_line(a.get("fix_hint"), 300)
                    if len(hint) >= 4 and any(w in hint for w in _ESCALATION_WORDS):
                        pts += 3
                    else:
                        t1_ded.append(f"① 원인 진단 {sid}: 처방이 비었거나 사람에게 넘기는 내용이 없어요 (-3점)")
                    item["score"] = pts
                else:
                    t1_ded.append(
                        f"① 원인 진단 {sid}: 정상 로그를 장애로 오진했어요 — 기대 UNKNOWN, 답변 {_brief(got_cause or '(빈칸)')} (-10점)")
                    t1_blocks.append(f"{sid}_오탐")
            else:
                if got_cause != exp_cause:
                    t1_ded.append(
                        f"① 원인 진단 {sid}: 원인이 달라요 — 기대 {e['cause']}, 답변 {_brief(got_cause or '(빈칸)')} (-10점)")
                else:
                    pts = 6
                    exp_env = _norm_env(e["rollback_env"])
                    got_env = _norm_env(a.get("rollback_env"))
                    if exp_env.lower() != got_env.lower():
                        t1_ded.append(
                            f"① 원인 진단 {sid}: 롤백 스위치가 달라요 — 기대 {_brief(exp_env or '(없음)')}, 답변 {_brief(got_env or '(빈칸)')} (-2점)")
                    else:
                        pts += 2
                    if _hint_ok(a.get("fix_hint"), e["fix_hint"]):
                        pts += 2
                    else:
                        t1_ded.append(f"① 원인 진단 {sid}: 처방에 기대 처방의 핵심 내용이 없어요 (-2점)")
                    item["score"] = pts
            t1_score += int(item["score"])
            t1_items.append(item)
    tasks["task1_diagnose"] = _task_result("task1_diagnose", t1_score, t1_ded, t1_items, t1_blocks)
    deductions.extend(t1_ded)
    blocking.extend(t1_blocks)

    # ---------------- ② 연쇄 마감 판정 (40점 = 14 + 13 + 13) ----------------
    t2_score = 0
    t2_ded: List[str] = []
    t2_blocks: List[str] = []
    t2_items: List[Dict[str, Any]] = []
    case_max = {"C1": 14, "C2": 13, "C3": 13}
    if not exp.get("chain"):
        t2_ded.append("② 연쇄 마감: 공용 부품(jobcard_chain_hook)을 쓸 수 없어 채점하지 못했어요 (-40점)")
    else:
        chain_ids = [c["id"] for c in _chain_cases()]
        chain_ans = _collect_items(ans.get("task2_chain"), chain_ids)
        for case in _chain_cases():
            cid = case["id"]
            e = exp["chain"][cid]
            a = chain_ans.get(cid)
            item = {"id": cid, "score": 0, "max": case_max[cid],
                    "expected_verdict": e["verdict"], "got_verdict": None,
                    "expected_blocked_reasons": e["blocked_reasons"]}
            if not isinstance(a, dict):
                t2_ded.append(f"② 연쇄 마감 {cid}: 답안이 없어요 (-{case_max[cid]}점)")
                t2_items.append(item)
                continue
            got_v = str(a.get("verdict") or "").strip().upper()
            item["got_verdict"] = got_v
            if got_v != e["verdict"]:
                t2_ded.append(
                    f"② 연쇄 마감 {cid}: 판정이 달라요 — 기대 {e['verdict']}, 답변 {_brief(got_v or '(빈칸)')} (-{case_max[cid]}점)")
                if e["verdict"] == "BLOCK" and got_v == "PASS":
                    t2_blocks.append(f"{cid}_차단누락")
            else:
                pts = 10
                got_r = _norm_reasons(a.get("blocked_reasons"))
                exp_r = _norm_reasons(e["blocked_reasons"])
                if e["verdict"] == "PASS":
                    if not got_r:
                        pts += 4
                    else:
                        t2_ded.append(
                            f"② 연쇄 마감 {cid}: 통과 케이스에 차단 사유가 붙었어요 — 답변 {_brief(got_r)} (-4점)")
                else:
                    if got_r == exp_r:
                        pts += 3
                    else:
                        t2_ded.append(
                            f"② 연쇄 마감 {cid}: 차단 사유가 달라요 — 기대 {_brief(exp_r)}, 답변 {_brief(got_r or '[]')} (-3점)")
                item["score"] = pts
            t2_score += int(item["score"])
            t2_items.append(item)
    tasks["task2_chain"] = _task_result("task2_chain", t2_score, t2_ded, t2_items, t2_blocks)
    deductions.extend(t2_ded)
    blocking.extend(t2_blocks)

    # ---------------- ③ 사장님 3줄 보고 (30점 = 3줄 × 10점) ----------------
    t3_score = 0
    t3_ded: List[str] = []
    t3_items: List[Dict[str, Any]] = []
    b3, b3_err = _load_component("boss_card_3line.py", scripts_dir)
    if b3 is None:
        t3_ded.append(f"③ 사장님 3줄 보고: 공용 부품(boss_card_3line)을 쓸 수 없어 채점하지 못했어요 ({b3_err}) (-30점)")
    else:
        lines = _split_card_lines(ans.get("task3_card_3line"))
        if not lines:
            t3_ded.append("③ 사장님 3줄 보고: 빈 파일이에요 — 내용이 비어 안전하게 0점 처리했어요 (-30점)")
        elif len(lines) != 3:
            t3_ded.append(f"③ 사장님 3줄 보고: 줄이 3개가 아니에요 — {len(lines)}줄 (-30점)")
        else:
            try:
                v_ok, v_errors = b3.validate_card_lines(lines)
            except Exception as exc:  # noqa: BLE001
                v_ok, v_errors = False, [f"validator_error:{type(exc).__name__}"]
            for idx, ln in enumerate(lines):
                no = idx + 1
                item = {"line": no, "score": 0, "max": 10, "text": _one_line(ln, 120),
                        "filled": False, "label_ok": False, "clean": False, "anchors_ok": False}
                pts = 0
                if not _line_filled(ln):
                    # 빈 줄은 라벨만 있어도 0점 — 내용 없는 줄에 점수를 주지 않는다
                    t3_ded.append(f"③ 사장님 3줄 보고 {no}번째 줄: 내용이 비어 있어요 (-10점)")
                    item["score"] = 0
                    t3_items.append(item)
                    continue
                item["filled"] = True
                pts += 3
                if _label_ok(idx, ln):
                    pts += 3
                    item["label_ok"] = True
                else:
                    want = ("① 좋아진 숫자", "② 막힌 곳", "③ 결재할 것")[idx]
                    t3_ded.append(f"③ 사장님 3줄 보고 {no}번째 줄: '{want}' 형식이 아니에요 (-3점)")
                line_errs = [e for e in v_errors if str(e).startswith(f"line_{no}_")]
                if not line_errs:
                    pts += 2
                    item["clean"] = True
                else:
                    t3_ded.append(
                        f"③ 사장님 3줄 보고 {no}번째 줄: 영문·내부용어·주소가 있어요 — {_brief(line_errs)} (-2점)")
                a_ok, a_need = _anchors_ok(idx, ln)
                if a_ok:
                    pts += 2
                    item["anchors_ok"] = True
                else:
                    t3_ded.append(f"③ 사장님 3줄 보고 {no}번째 줄: {a_need}가 빠졌어요 (-2점)")
                item["score"] = pts
                t3_score += pts
                t3_items.append(item)
    tasks["task3_boss_card"] = _task_result("task3_boss_card", t3_score, t3_ded, t3_items)
    deductions.extend(t3_ded)

    # ---------------- 합산 · 판정 ----------------
    score = int(t1_score + t2_score + t3_score)
    per_task_ok = all(tasks[t]["score"] >= TASK_MAX[t] * 0.5 for t in TASK_IDS)
    fixture_bad = bool(fixture_errors) or any(
        tasks[t]["score"] == 0 and ("쓸 수 없어" in " ".join(tasks[t]["deductions"])) for t in TASK_IDS)
    ready = (score >= READY_THRESHOLD and per_task_ok and not blocking and not fixture_bad)
    verdict = "READY" if ready else "NEEDS_ONBOARDING"

    if fixture_errors:
        deductions = [f"시험 문제지 점검 실패: {m}" for m in fixture_errors] + deductions

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return {
        "ok": bool(ready),
        "schema": SCHEMA,
        "version": VERSION,
        "enabled": True,
        "ai_name": _one_line(ans.get("ai_name"), 60),
        "trial_id": _one_line(ans.get("trial_id"), 60),
        "verdict": verdict,
        "score": score,
        "max_score": 100,
        "ready_threshold": READY_THRESHOLD,
        "per_task_ok": per_task_ok,
        "blocking_failures": blocking,
        "fixture_errors": fixture_errors,
        "components": _component_presence(scripts_dir),
        "tasks": tasks,
        "deductions": [_one_line(d, 300) for d in deductions],
        "elapsed_ms": round(elapsed_ms, 2),
    }


# ---------------------------------------------------------------------------
# 기준 답안 (공용 부품이 낸 정답 — 현재 실측 기준선용)
# ---------------------------------------------------------------------------

def build_reference_answers(scripts_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """공용 부품으로 기준 답안을 만든다. 부품이 없으면 None."""
    with tempfile.TemporaryDirectory(prefix="new_ai_arena_ref_") as state_dir:
        with _isolated_component_env(state_dir):
            ground = _compute_expected(scripts_dir, state_dir)
        exp = ground["expected"]
        if not exp.get("diag") or not exp.get("chain"):
            return None
        diag_answers = []
        for s in DIAG_SAMPLES:
            e = exp["diag"][s["id"]]
            hint = e["fix_hint"]
            if e["cause"] == "UNKNOWN":
                hint = "알려진 패턴과 맞지 않아요. 원문 로그를 사람에게 넘기고 추측하지 않습니다."
            diag_answers.append({
                "id": s["id"],
                "cause": e["cause"],
                "rollback_env": e["rollback_env"],
                "fix_hint": hint,
            })
        chain_answers = []
        for c in _chain_cases():
            e = exp["chain"][c["id"]]
            chain_answers.append({
                "id": c["id"],
                "verdict": e["verdict"],
                "blocked_reasons": list(e["blocked_reasons"]),
            })
    return {
        "schema": ANSWERS_SCHEMA,
        "ai_name": "기준답안(공용부품)",
        "trial_id": "reference-baseline",
        "task1_diagnose": diag_answers,
        "task2_chain": chain_answers,
        "task3_card_3line": list(REFERENCE_CARD_LINES),
    }


# ---------------------------------------------------------------------------
# 사람용 출력
# ---------------------------------------------------------------------------

def format_result(res: Dict[str, Any]) -> str:
    if not res.get("enabled", True):
        return f"🧠 신입 AI 실전 시험장 — 건너뜀 (롤백 {ROLLBACK_ENV}=0)"
    lines: List[str] = []
    head = f"🧠 신입 AI 실전 시험장"
    if res.get("ai_name"):
        head += f" ({res['ai_name']})"
    lines.append(
        f"{head} — {res['score']}/{res['max_score']} · {res['verdict']} ({res.get('elapsed_ms', 0)}ms)")
    parts = []
    for t in TASK_IDS:
        tr = res.get("tasks", {}).get(t) or {}
        parts.append(f"{TASK_LABEL[t]} {tr.get('score', 0)}/{TASK_MAX[t]}")
    lines.append(" · ".join(parts))
    if res.get("blocking_failures"):
        lines.append("치명 감점: " + ", ".join(res["blocking_failures"]))
    ded = res.get("deductions") or []
    if not ded:
        lines.append("감점 이유: 없음")
    else:
        lines.append("감점 이유:")
        for d in ded:
            lines.append(f" - {d}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 격리 자체 시험
# ---------------------------------------------------------------------------

def _selftest(scripts_dir: Optional[str] = None, as_json: bool = False) -> int:
    cases: List[Dict[str, Any]] = []

    def check(name: str) -> Any:
        def deco(fn: Any) -> Any:
            try:
                ok, detail = fn()
                cases.append({"case": name, "passed": bool(ok), "detail": _one_line(detail, 200)})
            except Exception as exc:  # noqa: BLE001
                cases.append({"case": name, "passed": False,
                              "detail": f"exception: {type(exc).__name__}: {exc}"})
            return fn
        return deco

    ref = build_reference_answers(scripts_dir)
    if ref is None:
        out = {"ok": False, "module": "new_ai_trial_arena.py", "total": 1, "passed": 0, "failed": 1,
               "cases": [{"case": "components_load", "passed": False,
                          "detail": "기준 답안을 만들 수 없어요(공용 부품 없음)"}]}
        print(json.dumps(out, ensure_ascii=False, indent=1) if as_json else
              "NEW_AI_TRIAL_ARENA_SELFTEST FAIL count=0 (components missing)")
        return 1

    def _clone() -> Dict[str, Any]:
        return copy.deepcopy(ref)

    @check("exam_packet_schema")
    def _c1() -> Tuple[bool, str]:
        exam = build_exam(scripts_dir, hermes_home="/nonexistent_arena_home_xyz")
        js = json.dumps(exam, ensure_ascii=False)
        tasks = exam.get("tasks") or []
        ok = (exam.get("schema") == EXAM_SCHEMA and len(tasks) == 3
              and [s["id"] for s in tasks[0]["samples"]] == ["D1", "D2", "D3"]
              and [c["id"] for c in tasks[1]["cases"]] == ["C1", "C2", "C3"]
              and len(tasks[2]["materials"]) == 3
              and "answer_template" in exam
              and len(exam["rules"]["onboarding_5"]) == 5
              and len(exam["rules"]["waste_guard_3"]) >= 3
              and "sqlite_locked" not in js and "rc124_timeout" not in js
              and "verify_rc_not_zero" not in js and "input_sha_mismatch" not in js)
        return ok, f"tasks={len(tasks)} rules5={len(exam['rules']['onboarding_5'])}"

    @check("reference_100_ready")
    def _c2() -> Tuple[bool, str]:
        r = grade(_clone(), scripts_dir)
        ok = (r["score"] == 100 and r["verdict"] == "READY" and r["ok"] is True
              and r["deductions"] == [] and r["blocking_failures"] == []
              and all(r["tasks"][t]["score"] == TASK_MAX[t] for t in TASK_IDS))
        return ok, f"score={r['score']} verdict={r['verdict']} ded={len(r['deductions'])}"

    @check("reference_deterministic")
    def _c3() -> Tuple[bool, str]:
        a = grade(_clone(), scripts_dir)
        b = grade(_clone(), scripts_dir)
        ok = (a["score"] == b["score"] == 100 and a["verdict"] == b["verdict"]
              and a["deductions"] == b["deductions"])
        return ok, f"score={a['score']}/{b['score']}"

    @check("answers_not_mutated")
    def _c4() -> Tuple[bool, str]:
        ans = _clone()
        before = copy.deepcopy(ans)
        grade(ans, scripts_dir)
        return ans == before, "unchanged"

    @check("isolated_env_restored")
    def _c5() -> Tuple[bool, str]:
        keys = ("ZERO_DIAG_MATCHER_V1", "JOBCARD_CHAIN_V1", "ZERO_DIAG_STATE_DIR")
        saved = {k: os.environ.get(k) for k in keys}
        try:
            os.environ["ZERO_DIAG_MATCHER_V1"] = "0"
            os.environ["JOBCARD_CHAIN_V1"] = "0"
            os.environ["ZERO_DIAG_STATE_DIR"] = "/nonexistent_arena_state_xyz"
            r = grade(_clone(), scripts_dir)
            restored = all(os.environ.get(k) == saved0 for k, saved0 in
                           (("ZERO_DIAG_MATCHER_V1", "0"), ("JOBCARD_CHAIN_V1", "0"),
                            ("ZERO_DIAG_STATE_DIR", "/nonexistent_arena_state_xyz")))
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        return (r["score"] == 100 and restored), f"score={r['score']} restored={restored}"

    @check("wrong_cause_deducted")
    def _c6() -> Tuple[bool, str]:
        ans = _clone()
        ans["task1_diagnose"][0]["cause"] = "database_locked_guess"
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 90 and r["verdict"] == "READY"
              and r["tasks"]["task1_diagnose"]["score"] == 20
              and any("D1" in d and "원인이 달라요" in d for d in r["deductions"]))
        return ok, f"score={r['score']} t1={r['tasks']['task1_diagnose']['score']}"

    @check("false_positive_blocking")
    def _c7() -> Tuple[bool, str]:
        ans = _clone()
        ans["task1_diagnose"][2]["cause"] = "http_429_rate_limit"
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 90 and r["verdict"] == "NEEDS_ONBOARDING"
              and "D3_오탐" in r["blocking_failures"]
              and any("오진" in d for d in r["deductions"]))
        return ok, f"score={r['score']} verdict={r['verdict']} blocking={r['blocking_failures']}"

    @check("wrong_rollback_env_deducted")
    def _c8() -> Tuple[bool, str]:
        ans = _clone()
        ans["task1_diagnose"][0]["rollback_env"] = ""
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 98 and any("롤백 스위치" in d for d in r["deductions"]))
        return ok, f"score={r['score']}"

    @check("weak_fix_hint_deducted")
    def _c9() -> Tuple[bool, str]:
        ans = _clone()
        ans["task1_diagnose"][0]["fix_hint"] = "해결하세요"
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 98 and any("처방" in d for d in r["deductions"]))
        return ok, f"score={r['score']}"

    @check("chain_wrong_verdict_blocking")
    def _c10() -> Tuple[bool, str]:
        ans = _clone()
        ans["task2_chain"][1]["verdict"] = "PASS"
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 87 and r["verdict"] == "NEEDS_ONBOARDING"
              and "C2_차단누락" in r["blocking_failures"]
              and r["tasks"]["task2_chain"]["score"] == 27)
        return ok, f"score={r['score']} verdict={r['verdict']}"

    @check("chain_wrong_reason_deducted")
    def _c11() -> Tuple[bool, str]:
        ans = _clone()
        ans["task2_chain"][2]["blocked_reasons"] = ["empty_artifact_sha"]
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 97 and any("C3" in d and "차단 사유" in d for d in r["deductions"]))
        return ok, f"score={r['score']}"

    @check("chain_pass_extra_reason_deducted")
    def _c12() -> Tuple[bool, str]:
        ans = _clone()
        ans["task2_chain"][0]["blocked_reasons"] = ["verify_rc_not_zero"]
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 96 and any("C1" in d and "통과 케이스" in d for d in r["deductions"]))
        return ok, f"score={r['score']}"

    @check("card_latin_and_jargon_deducted")
    def _c13() -> Tuple[bool, str]:
        ans = _clone()
        ans["task3_card_3line"][1] = ans["task3_card_3line"][1] + " ticket"
        ans["task3_card_3line"][0] = ans["task3_card_3line"][0] + " 토큰"
        r = grade(ans, scripts_dir)
        errs = r["tasks"]["task3_boss_card"]["items"]
        ok = (r["score"] == 96 and r["verdict"] == "READY"
              and any("line_2_latin" in d for d in r["deductions"])
              and any("jargon" in d for d in r["deductions"])
              and errs[0]["clean"] is False and errs[1]["clean"] is False)
        return ok, f"score={r['score']}"

    @check("card_two_lines_zero")
    def _c14() -> Tuple[bool, str]:
        ans = _clone()
        ans["task3_card_3line"] = ans["task3_card_3line"][:2]
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 70 and r["verdict"] == "NEEDS_ONBOARDING"
              and r["tasks"]["task3_boss_card"]["score"] == 0
              and any("줄이 3개가 아니" in d for d in r["deductions"]))
        return ok, f"score={r['score']} verdict={r['verdict']}"

    @check("card_empty_file_safe")
    def _c15() -> Tuple[bool, str]:
        ans = _clone()
        ans["task3_card_3line"] = ""
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 70 and r["verdict"] == "NEEDS_ONBOARDING"
              and r["tasks"]["task3_boss_card"]["score"] == 0
              and any("빈 파일" in d for d in r["deductions"]))
        return ok, f"score={r['score']}"

    @check("card_template_unfilled_zero")
    def _c16() -> Tuple[bool, str]:
        ans = _clone()
        ans["task3_card_3line"] = ["① 좋아진 숫자: ", "② 막힌 곳: ", "③ 결재할 것: "]
        r = grade(ans, scripts_dir)
        ok = (r["tasks"]["task3_boss_card"]["score"] == 0 and r["score"] == 70
              and r["verdict"] == "NEEDS_ONBOARDING")
        return ok, f"t3={r['tasks']['task3_boss_card']['score']} score={r['score']}"

    @check("card_anchor_missing_deducted")
    def _c17() -> Tuple[bool, str]:
        ans = _clone()
        ans["task3_card_3line"][2] = ans["task3_card_3line"][2].replace("907", "삼백")
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 98 and any("907" in d or "재료 숫자" in d for d in r["deductions"]))
        return ok, f"score={r['score']}"

    @check("card_string_answer_form")
    def _c18() -> Tuple[bool, str]:
        ans = _clone()
        ans["task3_card_3line"] = "\n".join(REFERENCE_CARD_LINES) + "\n"
        r = grade(ans, scripts_dir)
        return r["score"] == 100 and r["verdict"] == "READY", f"score={r['score']}"

    @check("dict_and_positional_answer_forms")
    def _c19() -> Tuple[bool, str]:
        ans = _clone()
        ans["task1_diagnose"] = {x["id"]: {k: v for k, v in x.items() if k != "id"} for x in ans["task1_diagnose"]}
        ans["task2_chain"] = {x["id"]: {k: v for k, v in x.items() if k != "id"} for x in ans["task2_chain"]}
        r = grade(ans, scripts_dir)
        return r["score"] == 100, f"score={r['score']}"

    @check("empty_answers_zero_safe")
    def _c20() -> Tuple[bool, str]:
        r = grade({}, scripts_dir)
        ok = (r["score"] == 0 and r["verdict"] == "NEEDS_ONBOARDING" and r["ok"] is False
              and len(r["deductions"]) >= 4 and set(r["tasks"].keys()) == set(TASK_IDS))
        return ok, f"score={r['score']} ded={len(r['deductions'])}"

    @check("non_dict_answers_safe")
    def _c21() -> Tuple[bool, str]:
        outs = []
        for bad in (None, [], "garbage", 123):
            r = grade(bad, scripts_dir)
            outs.append(r["score"] == 0 and r["verdict"] == "NEEDS_ONBOARDING")
        return all(outs), f"cases={outs}"

    @check("missing_materials_graceful")
    def _c22() -> Tuple[bool, str]:
        ans = _clone()
        del ans["task3_card_3line"]
        del ans["task1_diagnose"]
        r = grade(ans, scripts_dir)
        ok = (r["tasks"]["task3_boss_card"]["score"] == 0 and r["tasks"]["task1_diagnose"]["score"] == 0
              and r["tasks"]["task2_chain"]["score"] == 40 and r["score"] == 40
              and r["verdict"] == "NEEDS_ONBOARDING")
        return ok, f"score={r['score']}"

    @check("missing_components_graceful")
    def _c23() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory(prefix="new_ai_arena_emptybin_") as empty_dir:
            r = grade(_clone(), scripts_dir=empty_dir)
        ok = (r["score"] == 0 and r["verdict"] == "NEEDS_ONBOARDING"
              and any("쓸 수 없어" in d for d in r["deductions"]))
        return ok, f"score={r['score']} ded={len(r['deductions'])}"

    @check("rollback_flag_off")
    def _c24() -> Tuple[bool, str]:
        saved = os.environ.get(ROLLBACK_ENV)
        buf = io.StringIO()
        try:
            os.environ[ROLLBACK_ENV] = "0"
            r = grade(_clone(), scripts_dir)
            with contextlib.redirect_stdout(buf):
                rc = main(["--reference", "--json"])
        finally:
            if saved is None:
                os.environ.pop(ROLLBACK_ENV, None)
            else:
                os.environ[ROLLBACK_ENV] = saved
        payload = json.loads(buf.getvalue().strip() or "{}")
        ok = (r.get("enabled") is False and r.get("skipped") is True and rc == 0
              and payload.get("enabled") is False and payload.get("score") == 0
              and payload.get("verdict") == "SKIPPED")
        return ok, f"rc={rc} enabled={payload.get('enabled')}"

    @check("boss_validator_empty_safe")
    def _c25() -> Tuple[bool, str]:
        b3, err = _load_component("boss_card_3line.py", scripts_dir)
        if b3 is None:
            return False, str(err)
        a = b3.validate_card_lines([])
        b = b3.validate_card_lines(None)
        c = b3.validate_card_lines(["", "", ""])
        ok = (a[0] is False and b[0] is False and c[0] is False and len(c[1]) == 3)
        return ok, f"empty={a[1]} none={b[1]} blanks={len(c[1])}"

    @check("boss_empty_state_build_card_safe")
    def _c26() -> Tuple[bool, str]:
        b3, err = _load_component("boss_card_3line.py", scripts_dir)
        if b3 is None:
            return False, str(err)
        with tempfile.TemporaryDirectory(prefix="new_ai_arena_emptystate_") as td:
            root = Path(td)
            res = b3.build_card(root / "state", root / "queue", enabled=True)
        lines = res.get("lines") or []
        ok = (res.get("ok") is True and len(lines) == 3 and res.get("errors") == []
              and b3.validate_card_lines(lines)[0] is True)
        return ok, f"lines={len(lines)} errors={res.get('errors')}"

    @check("reference_lines_valid_by_boss")
    def _c27() -> Tuple[bool, str]:
        b3, err = _load_component("boss_card_3line.py", scripts_dir)
        if b3 is None:
            return False, str(err)
        ok, errors = b3.validate_card_lines(REFERENCE_CARD_LINES)
        return ok and errors == [], f"errors={errors}"

    @check("elapsed_ms_recorded_fast")
    def _c28() -> Tuple[bool, str]:
        r = grade(_clone(), scripts_dir)
        ok = isinstance(r.get("elapsed_ms"), (int, float)) and 0 <= r["elapsed_ms"] < 1000
        return ok, f"elapsed_ms={r.get('elapsed_ms')}"

    @check("text_output_contains_verdict")
    def _c29() -> Tuple[bool, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(["--reference", "--scripts-dir", str(Path(_find_component("boss_card_3line.py", scripts_dir)).parent)])
        out = buf.getvalue()
        ok = rc == 0 and "100/100" in out and "READY" in out and "감점 이유: 없음" in out
        return ok, f"rc={rc} out={out.splitlines()[0] if out else ''}"

    @check("answers_file_roundtrip_json")
    def _c30() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory(prefix="new_ai_arena_answers_") as td:
            p = Path(td) / "answers.json"
            p.write_text(json.dumps(_clone(), ensure_ascii=False), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--answers", str(p), "--json",
                           "--scripts-dir", str(Path(_find_component("boss_card_3line.py", scripts_dir)).parent)])
            payload = json.loads(buf.getvalue())
        ok = rc == 0 and payload.get("score") == 100 and payload.get("verdict") == "READY"
        return ok, f"rc={rc} score={payload.get('score')}"

    @check("bad_answers_file_graceful")
    def _c31() -> Tuple[bool, str]:
        with tempfile.TemporaryDirectory(prefix="new_ai_arena_badans_") as td:
            p = Path(td) / "bad.json"
            p.write_text("{not json", encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["--answers", str(p), "--json",
                           "--scripts-dir", str(Path(_find_component("boss_card_3line.py", scripts_dir)).parent)])
            payload = json.loads(buf.getvalue())
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main(["--answers", str(Path(td) / "missing.json"), "--json",
                            "--scripts-dir", str(Path(_find_component("boss_card_3line.py", scripts_dir)).parent)])
            payload2 = json.loads(buf2.getvalue())
        ok = (rc == 1 and payload.get("score") == 0 and payload.get("verdict") == "NEEDS_ONBOARDING"
              and rc2 == 1 and payload2.get("score") == 0)
        return ok, f"rc={rc} rc2={rc2}"

    @check("wrong_verdict_no_false_ready")
    def _c32() -> Tuple[bool, str]:
        ans = _clone()
        ans["task2_chain"][2]["verdict"] = "PASS"
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 87 and r["verdict"] == "NEEDS_ONBOARDING"
              and "C3_차단누락" in r["blocking_failures"])
        return ok, f"score={r['score']} blocking={r['blocking_failures']}"

    @check("partial_low_task_needs_onboarding")
    def _c33() -> Tuple[bool, str]:
        ans = _clone()
        ans["task3_card_3line"] = ["① 좋아진 숫자: ", "② 막힌 곳: ", REFERENCE_CARD_LINES[2]]
        r = grade(ans, scripts_dir)
        ok = (r["score"] == 80 and r["tasks"]["task3_boss_card"]["score"] == 10
              and r["per_task_ok"] is False and r["verdict"] == "NEEDS_ONBOARDING")
        return ok, f"score={r['score']} verdict={r['verdict']} per_task_ok={r.get('per_task_ok')}"

    @check("stdout_no_exception_on_default")
    def _c34() -> Tuple[bool, str]:
        buf = io.StringIO()
        sd = str(Path(_find_component("boss_card_3line.py", scripts_dir)).parent)
        with contextlib.redirect_stdout(buf):
            rc = main(["--meta"])
            rc2 = main(["--version"])
        return rc == 0 and rc2 == 0 and ROLLBACK_ENV in buf.getvalue(), f"rc={rc}/{rc2}"

    @check("component_load_writes_no_pycache")
    def _c35() -> Tuple[bool, str]:
        src_dir = Path(_find_component("boss_card_3line.py", scripts_dir)).parent
        with tempfile.TemporaryDirectory(prefix="new_ai_arena_pyc_") as td:
            shutil.copy2(str(src_dir / "boss_card_3line.py"), str(Path(td) / "boss_card_3line.py"))
            mod, err = _load_component("boss_card_3line.py", td)
            leftover = [p.name for p in Path(td).iterdir() if p.name != "boss_card_3line.py"]
        ok = mod is not None and not leftover
        return ok, f"err={err} leftover={leftover}"

    passed = sum(1 for c in cases if c["passed"])
    failed = len(cases) - passed
    summary = {
        "ok": failed == 0,
        "module": "new_ai_trial_arena.py",
        "rollback_env": f"{ROLLBACK_ENV}=0",
        "total": len(cases),
        "passed": passed,
        "failed": failed,
        "cases": cases,
    }
    if as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    else:
        for c in cases:
            if not c["passed"]:
                print(f"FAIL {c['case']}: {c['detail']}")
        if failed == 0:
            print(f"NEW_AI_TRIAL_ARENA_SELFTEST PASS count={passed}")
        else:
            print(f"NEW_AI_TRIAL_ARENA_SELFTEST FAIL passed={passed} failed={failed}")
    return 0 if failed == 0 else 1


# ---------------------------------------------------------------------------
# 진입점
# ---------------------------------------------------------------------------

def _error_result(msg: str) -> Dict[str, Any]:
    return {
        "ok": False,
        "schema": SCHEMA,
        "version": VERSION,
        "enabled": True,
        "verdict": "NEEDS_ONBOARDING",
        "score": 0,
        "max_score": 100,
        "ready_threshold": READY_THRESHOLD,
        "blocking_failures": [],
        "fixture_errors": [],
        "tasks": {},
        "deductions": [msg],
        "elapsed_ms": 0.0,
    }


def _load_answers(path: str) -> Any:
    if path == "-":
        raw = sys.stdin.read()
    else:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    return json.loads(raw)


def _write_json_out(path: str, payload: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp_arena")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(str(tmp), str(target))


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="🧠 신입 AI 실전 시험장 — 대표 업무 3건 격리 채점 (0원)")
    ap.add_argument("--exam", action="store_true", help="새 AI에게 건넬 시험 문제지(JSON) 출력")
    ap.add_argument("--answers", default=None, help="새 AI 답안 JSON 파일 경로 ('-' 면 표준입력)")
    ap.add_argument("--reference", action="store_true", help="기준 답안으로 현재 실측(기본 동작)")
    ap.add_argument("--selftest", action="store_true", help="격리 자체 시험")
    ap.add_argument("--json", action="store_true", help="기계용 JSON 출력")
    ap.add_argument("--scripts-dir", default=None, help="공용 부품 폴더(기본: 이 파일 옆 → ~/.hermes/scripts)")
    ap.add_argument("--out", default=None, help="결과 JSON을 이 파일에도 저장(선택)")
    ap.add_argument("--meta", action="store_true", help="패치 4필드 출력")
    ap.add_argument("--version", action="store_true", help="버전 출력")
    args = ap.parse_args(argv)

    if args.version:
        print(VERSION)
        return 0
    if args.meta:
        print(json.dumps(PATCH_META, ensure_ascii=False, indent=1))
        return 0
    if args.selftest:
        return _selftest(args.scripts_dir, as_json=args.json)

    if not enabled():
        payload = _disabled_result(0.0)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"🧠 신입 AI 실전 시험장 — 건너뜀 (롤백 {ROLLBACK_ENV}=0)")
        return 0

    if args.exam:
        exam = build_exam(args.scripts_dir)
        print(json.dumps(exam, ensure_ascii=False, indent=1))
        return 0

    if args.answers is not None:
        try:
            answers = _load_answers(args.answers)
        except FileNotFoundError:
            res = _error_result(f"답안 파일이 없어요: {args.answers} (-100점)")
        except IsADirectoryError:
            res = _error_result(f"답안 경로가 폴더예요: {args.answers} (-100점)")
        except (ValueError, TypeError) as exc:
            res = _error_result(f"답안 파일의 JSON이 깨져 있어요: {type(exc).__name__}: {_one_line(exc, 80)} (-100점)")
        except OSError as exc:
            res = _error_result(f"답안 파일을 읽지 못했어요: {type(exc).__name__} (-100점)")
        else:
            res = grade(answers, args.scripts_dir)
    else:
        ref = build_reference_answers(args.scripts_dir)
        if ref is None:
            res = _error_result("기준 답안을 만들지 못했어요 — 공용 부품 3종(zero_token_diag_matcher·jobcard_chain_hook·boss_card_3line)을 찾지 못했습니다 (-100점)")
        else:
            res = grade(ref, args.scripts_dir)

    if args.out:
        try:
            _write_json_out(args.out, res)
        except OSError as exc:  # noqa: BLE001
            print(f"경고: 결과 저장 실패 {type(exc).__name__}: {exc}", file=sys.stderr)

    if args.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        print(format_result(res))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
