#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""difficulty_and_route_memory.py — 「15번 난이도 자동 승급 + 18번 실패 경로 기억」 (읽기 전용 판단 헬퍼 · 0원)

한 줄 요약: 작업을 ① 무토큰(tier0) → ② 무료 AI(tier1) → ③ 고성능 AI(코덱스/피클, tier2)로
            "필요한 만큼만" 나누고, 같은 조건에서 반복 실패한 경로(스킬·모델·프로바이더 조합)는
            잠시 제외(COOLDOWN)한 뒤 만료되면 재검사(RECHECK) 1회를 허용한다.

■ 재사용(중복 0)
  - zero_script_router.py  : --match 와 같은 점수 함수(match)를 그대로 불러 0원 스크립트가 있는지 본다.
  - shift_codex_day_router.py + autowake_direct_router.py : work_type 추론(_infer_work_type)과
    고성능 표식(HIGH_TIER_TAGS)·classify_tier(Ticket) 를 그대로 재사용한다.
  - free_llm_helper.py 의 서킷 상태 파일(~/.hermes/state/free_llm_circuit.json) 레코드(events·state·open_until)
    를 check_route_health() 에 그대로 넣을 수 있다(같은 [ts, ok] 이벤트 형식).
  - regression_cases.json (~/.hermes/state/regression_cases.json) 의 열린 회귀 사례를 스캔에 연동한다.

■ 롤백 (1초)
  - DIFFICULTY_ROUTE_MEM_V1=0 (false/off/no 포함) → 모든 판정 끔.
      · choose_tier()  → enabled=false, tier=null, rollback=true (기존 수동 경로 그대로)
      · check_route_health() → HEALTHY·allowed=true (제외 없음)
      · CLI 하위 명령 → skipped JSON, rc 0
  - 이 헬퍼는 어떤 파일도 쓰지 않는다(읽기 전용). 새 데몬/타이머/DB 없음. LLM·네트워크 호출 0.

■ CLI
  python3 difficulty_and_route_memory.py --tier '{"text": "...", "work_type": "..."}' [--json] [--live-health]
  python3 difficulty_and_route_memory.py --tier-text "문장" [--json] [--live-health]
  python3 difficulty_and_route_memory.py --health freellm:cloudflare --events path.json [--now ISO] [--json]
  python3 difficulty_and_route_memory.py --scan [--json] [--now ISO]
  python3 difficulty_and_route_memory.py --bench5 [--json] [--live-health]
  python3 difficulty_and_route_memory.py --selftest
  python3 difficulty_and_route_memory.py --meta

종료 코드: 0 성공 · 1 오류(인자/파일) · 2 자체시험 실패 · 3 사용법 오류
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

# 부품을 불러올 때 부품 폴더에 __pycache__ 조차 쓰지 않는다(읽기 전용).
sys.dont_write_bytecode = True

ENV_FLAG = "DIFFICULTY_ROUTE_MEM_V1"
KST = dt.timezone(dt.timedelta(hours=9))
HERE = Path(__file__).resolve().parent
SCHEMA_TIER = "difficulty_route_mem_tier_v1"
SCHEMA_HEALTH = "difficulty_route_mem_health_v1"
SCHEMA_SCAN = "difficulty_route_mem_scan_v1"

# ───────── 문턱값(환경변수로 조절 가능 · 기본값이 곧 계약) ─────────
DEFAULT_HARD_SCORE = 4          # 이 점수 이상이면 고성능(tier2)
DEFAULT_FAIL_THRESHOLD = 3      # 연속 실패 N회+ → COOLDOWN
DEFAULT_WINDOW_SEC = 1800.0     # 실패율 창(마지막 이벤트 기준 30분)
DEFAULT_MIN_SAMPLES = 5         # 실패율 규칙 최소 표본
DEFAULT_FAIL_RATE = 0.80        # 표본 ≥5 & 실패율 ≥80% → COOLDOWN (free_llm_helper 서킷과 같은 값)
DEFAULT_COOLDOWN_BASE_SEC = 1800.0   # 첫 쿨다운 30분
DEFAULT_COOLDOWN_MAX_SEC = 7200.0    # 상한 2시간 (2배씩 최대 2회)

TIER_NAMES = {
    "tier0": "무토큰(0원)",
    "tier1": "무료 AI",
    "tier2": "고성능 AI(코덱스/피클)",
}
TIER_ROUTES = {
    "tier0": "zero_script_router",
    "tier1": "free_llm_helper",
    "tier2": "codex_auto_or_pickle",
}
TIER_COSTS = {
    "tier0": "0원",
    "tier1": "0원(무료 한도)",
    "tier2": "고성능 1회",
}

# ───────── 난이도 어휘 (쉬운 한국어 중심) ─────────
# 0원으로 끝나는 단순 행동 낱말
SIMPLE_WORDS = (
    "조회", "검색", "개수", "몇 개", "몇개", "목록", "세어", "세줘", "세면",
    "검사", "문법", "컴파일", "py_compile", "실행만", "다시 보여", "보여줘",
    "알려줘", "확인해", "확인 요청", "상태 확인", "상태 보여", "켜져", "꺼져",
    "있는지", "있는가", "맞는지", "비어", "용량", "시각", "시간표", "교번",
)
# 지능(생성·판단)이 필요한 낱말 — 이게 있으면 "단순"으로 보지 않는다.
GENERATIVE_WORDS = (
    "요약", "초안", "작성", "써줘", "써 줘", "만들", "설계", "구현", "분석", "비교",
    "판단", "추천", "번역", "리팩터", "리팩토링", "수정", "고쳐", "패치", "기획",
    "제안", "계획", "정리해", "분류", "조사", "검토", "평가", "해석", "설명해",
    "다시 써", "바꿔", "개선", "최적화", "디버깅", "원인",
)
# 중간 난이도 낱말(+1, 최대 +2)
MEDIUM_WORDS = (
    "요약", "초안", "작성", "정리", "비교", "번역", "분류", "추출", "보고서", "브리핑",
    "면접", "교재", "계획", "설명", "검토", "정리해", "바꿔", "추천", "질문", "답장",
)
# 어려운 낱말(+2, 최대 +4)
HARD_WORDS = (
    "설계", "아키텍처", "리팩터", "리팩토링", "마이그레이션", "멀티파일", "전면",
    "구조 개선", "보안", "결제", "구현", "디버깅", "원인 분석", "회귀", "최적화",
    "코드팩", "패치", "테스트 작성", "회귀 테스트", "버그 수정", "새 기능",
)
CODE_WORK_TYPES = frozenset({"code_edit", "patch", "bugfix", "refactor", "test_run", "verify_exec", "coding"})
LIGHT_WORK_TYPES = frozenset({"prep", "recipe", "readonly", "lint", "metadata", "doc_check", "status_check", "query", "조회", "점검"})
MEDIUM_WORK_TYPES = frozenset({"research", "doc_tidy", "app_qa", "audit_note", "triage", "analysis", "report", "요약", "문서"})

# 상태 파일 이름 (기본은 HERMES_HOME 아래 · 환경변수로 각각 덮어쓸 수 있다)
_OK_STRINGS = {"ok", "success", "succeeded", "pass", "passed", "healthy", "up", "true", "yes", "1", "회복"}
_FAIL_STRINGS = {
    "fail", "failed", "failure", "error", "timeout", "blocked", "down", "rate_limited",
    "throttled", "open", "cooldown", "false", "no", "0", "실패", "에러",
}


# ════════════════════════════════════════════════════════════════════
# 공통 작은 도우미
# ════════════════════════════════════════════════════════════════════
def _env_get(env: Optional[Dict[str, str]], key: str, default: Optional[str] = None) -> Optional[str]:
    src = os.environ if env is None else env
    return src.get(key, default)


def _is_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    v = _env_get(env, ENV_FLAG)
    raw = "1" if v is None else str(v)
    return raw.strip().lower() not in ("0", "false", "off", "no")


def _num_env(env: Optional[Dict[str, str]], key: str, default: float, cast=float):
    try:
        v = _env_get(env, key)
        if v is None or str(v).strip() == "":
            return default
        return cast(v)
    except (TypeError, ValueError):
        return default


def _paths(env: Optional[Dict[str, str]] = None) -> Dict[str, Path]:
    home = _env_get(env, "DRM_HOME") or _env_get(env, "HERMES_HOME") or "/home/fred9303/.hermes"
    home_p = Path(str(home))
    scripts = Path(str(_env_get(env, "DRM_SCRIPTS_DIR") or HERE))
    return {
        "home": home_p,
        "free_llm_circuit": Path(str(_env_get(env, "FREE_LLM_CIRCUIT_PATH") or (home_p / "state" / "free_llm_circuit.json"))),
        "model_circuit": Path(str(_env_get(env, "DRM_MODEL_CIRCUIT_PATH") or (home_p / "runtime" / "model_circuit.json"))),
        "provider_circuit": Path(str(_env_get(env, "DRM_PROVIDER_CIRCUIT_PATH") or (home_p / "runtime" / "provider_circuit.json"))),
        "free_lane_health": Path(str(_env_get(env, "DRM_FREE_LANE_HEALTH_PATH") or (home_p / "state" / "free_lane_health.json"))),
        "regression_cases": Path(str(_env_get(env, "DRM_REGRESSION_CASES_PATH") or (home_p / "state" / "regression_cases.json"))),
        "zero_script_map": Path(str(_env_get(env, "DRM_ZERO_SCRIPT_MAP") or (scripts / "zero_script_map.json"))),
        "scripts_dir": scripts,
    }


def _parse_ts(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        if f > 1e11:  # 밀리초로 들어온 경우
            f /= 1000.0
        return f
    s = str(v).strip()
    if not s:
        return None
    try:
        f = float(s)
        if f > 1e11:
            f /= 1000.0
        return f
    except (TypeError, ValueError):
        pass
    try:
        iso = s.replace("Z", "+00:00")
        d = dt.datetime.fromisoformat(iso)
        if d.tzinfo is None:
            d = d.replace(tzinfo=KST)
        return d.timestamp()
    except (TypeError, ValueError):
        return None


def _iso(ts: Optional[float]) -> Optional[str]:
    if ts is None:
        return None
    try:
        return dt.datetime.fromtimestamp(float(ts), KST).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _now(now: Any = None) -> float:
    if now is None:
        return time.time()
    t = _parse_ts(now)
    return time.time() if t is None else t


def _read_json(path: Path) -> Tuple[Any, str]:
    """읽기 전용 JSON 로드. (data, error) — 없거나 깨지면 (None, 이유)."""
    try:
        if not Path(path).is_file():
            return None, "missing"
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh), ""
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}:{exc}"


def _truthy_ok(v: Any) -> Optional[bool]:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        if v in (1, 1.0):
            return True
        if v in (0, 0.0):
            return False
        if 100 <= v < 600:  # HTTP 상태 코드
            return 200 <= v < 400
        return None
    if v is None:
        return None
    s = str(v).strip().lower()
    if s in _OK_STRINGS:
        return True
    if s in _FAIL_STRINGS:
        return False
    try:
        f = float(s)
        if 100 <= f < 600:
            return 200 <= f < 400
    except ValueError:
        pass
    return None


def _normalize_event(e: Any) -> Optional[Tuple[float, bool]]:
    """[ts, ok] · {ts/at/time, ok/success/status/result/verdict} 둘 다 받는다."""
    if isinstance(e, (list, tuple)):
        if len(e) < 2:
            return None
        ts = _parse_ts(e[0])
        ok = _truthy_ok(e[1])
        if ts is None or ok is None:
            return None
        return ts, ok
    if isinstance(e, dict):
        ts = None
        for k in ("ts", "at", "time", "when", "timestamp", "finished_at", "created_at"):
            if k in e:
                ts = _parse_ts(e.get(k))
                if ts is not None:
                    break
        ok = None
        for k in ("ok", "success", "passed", "healthy"):
            if k in e and e.get(k) is not None:
                ok = _truthy_ok(e.get(k))
                if ok is not None:
                    break
        if ok is None:
            for k in ("status", "http_status", "code", "result", "verdict", "outcome", "state"):
                if k in e and e.get(k) is not None:
                    ok = _truthy_ok(e.get(k))
                    if ok is not None:
                        break
        if ok is None and e.get("reason"):
            ok = _truthy_ok(e.get("reason"))
        if ts is None or ok is None:
            return None
        return ts, ok
    return None


# ════════════════════════════════════════════════════════════════════
# 기존 부품 재사용 (zero_script_router · shift_codex_day_router · autowake_direct_router)
# ════════════════════════════════════════════════════════════════════
_COMP_CACHE: Dict[str, Any] = {}


def _load_module_once(name: str, path: Path) -> Any:
    key = f"{name}@{path}"
    if key in _COMP_CACHE:
        return _COMP_CACHE[key]
    mod = None
    try:
        if Path(path).is_file():
            spec = importlib.util.spec_from_file_location(name, str(path))
            if spec and spec.loader:
                mod = importlib.util.module_from_spec(spec)
                sys.modules.setdefault(name, mod)
                spec.loader.exec_module(mod)
    except Exception:  # noqa: BLE001 - 부품이 없어도 헬퍼는 단독으로 동작
        mod = None
    _COMP_CACHE[key] = mod
    return mod


def _zero_router_hits(text: str, scripts_dir: Path, map_path: Optional[Path] = None) -> Dict[str, Any]:
    """zero_script_router.match() 를 그대로 불러 0원 스크립트 후보를 본다(읽기 전용 · 기록 안 함)."""
    out: Dict[str, Any] = {"available": False, "count": 0, "top": None, "error": ""}
    if not text:
        return out
    mod = _load_module_once("zero_script_router", scripts_dir / "zero_script_router.py")
    if mod is None or not hasattr(mod, "match"):
        out["error"] = "zero_script_router_unavailable"
        return out
    if map_path is not None:
        try:
            mod.MAP_PATH = str(map_path)
        except Exception:  # noqa: BLE001
            pass
    try:
        res = mod.match(text)
    except Exception as exc:  # noqa: BLE001
        out["error"] = f"{type(exc).__name__}:{exc}"
        return out
    out["available"] = True
    if not isinstance(res, dict):
        return out
    hits = res.get("hits") or []
    out["count"] = len(hits)
    if hits:
        h = hits[0]
        out["top"] = {
            "id": h.get("id"),
            "script": h.get("script"),
            "score": h.get("score"),
            "tier": h.get("tier"),
            "safe_readonly": h.get("safe_readonly"),
            "matched_team": h.get("matched_team"),
            "core_pillar": h.get("core_pillar"),
        }
    return out


def _aw_parts(scripts_dir: Path) -> Tuple[Any, Any]:
    aw = _load_module_once("autowake_direct_router", scripts_dir / "autowake_direct_router.py")
    scr = _load_module_once("shift_codex_day_router", scripts_dir / "shift_codex_day_router.py")
    return aw, scr


def _infer_work_type(task_meta: Dict[str, Any], scripts_dir: Path) -> str:
    """shift_codex_day_router._infer_work_type 재사용(없으면 같은 낱말 규칙으로 대신)."""
    _, scr = _aw_parts(scripts_dir)
    if scr is not None and hasattr(scr, "_infer_work_type"):
        try:
            wt = scr._infer_work_type(task_meta)
            if wt:
                return str(wt).strip().lower()
        except Exception:  # noqa: BLE001
            pass
    wt = str(task_meta.get("work_type") or "").strip().lower()
    if wt:
        return wt
    hay = f"{task_meta.get('title', '')} {task_meta.get('tags', '')}".lower()
    for kw in ("bugfix", "refactor", "patch", "test_run", "verify_exec", "code_edit", "코드 수정", "버그"):
        if kw in hay:
            return "code_edit"
    for kw in ("research", "doc_tidy", "app_qa", "status_check", "audit_note", "triage", "조사", "문서", "검수", "qa"):
        if kw in hay:
            return "research"
    for kw in ("prep", "recipe", "readonly", "lint", "metadata", "doc_check", "조회", "점검"):
        if kw in hay:
            return "readonly"
    return ""


def _aw_classify(work_type: str, title: str, priority: str, tags: List[str], is_codepack: bool, scripts_dir: Path) -> Optional[str]:
    """autowake_direct_router.classify_tier(Ticket) 재사용 → 'light' | 'codex_auto' | None."""
    aw, _ = _aw_parts(scripts_dir)
    if aw is None or not hasattr(aw, "Ticket") or not hasattr(aw, "classify_tier"):
        return None
    try:
        t = aw.Ticket(
            ticket_id=str(title)[:24] or "task",
            title=str(title),
            work_type=str(work_type or ""),
            priority=str(priority or "P2"),
            is_codepack=bool(is_codepack),
            tags=tuple(tags or ()),
        )
        return str(aw.classify_tier(t))
    except Exception:  # noqa: BLE001
        return None


def _high_tier_tags(scripts_dir: Path) -> Tuple[str, ...]:
    aw, _ = _aw_parts(scripts_dir)
    tags = getattr(aw, "HIGH_TIER_TAGS", None) if aw is not None else None
    if isinstance(tags, (tuple, list)) and tags:
        return tuple(str(t).lower() for t in tags)
    return ("p0", "architecture", "아키텍처", "regression", "회귀", "root_cause", "근본원인",
            "3-strike", "codepack", "코드팩", "hard_fix", "중수리")


# ════════════════════════════════════════════════════════════════════
# 15번 — choose_tier(task_meta)
# ════════════════════════════════════════════════════════════════════
def _task_text(meta: Dict[str, Any]) -> str:
    for k in ("text", "title", "description", "desc", "task", "body", "payload", "prompt", "query"):
        v = meta.get(k)
        if v:
            return str(v)
    return ""


def _task_tags(meta: Dict[str, Any]) -> List[str]:
    raw = meta.get("tags")
    if isinstance(raw, (list, tuple)):
        return [str(x).strip().lower() for x in raw if str(x).strip()]
    if isinstance(raw, str) and raw.strip():
        return [s.strip().lower() for s in raw.replace(";", ",").split(",") if s.strip()]
    return []


def _task_files(meta: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for k in ("files", "target_file", "target_files"):
        v = meta.get(k)
        if isinstance(v, (list, tuple)):
            out.extend(str(x) for x in v if str(x).strip())
        elif isinstance(v, str) and v.strip():
            out.extend(s.strip() for s in v.replace(";", ",").split(",") if s.strip())
    try:
        fc = int(meta.get("file_count") or 0)
    except (TypeError, ValueError):
        fc = 0
    while len(out) < fc:
        out.append(f"file_{len(out) + 1}")
    return out


def _norm_priority(meta: Dict[str, Any]) -> str:
    raw = str(meta.get("priority") or meta.get("prio") or "").strip().upper()
    for p in ("P0", "P1", "P2", "P3", "P4"):
        if p in raw:
            return p
    return ""


def _scale_num(meta: Dict[str, Any], keys: Iterable[str]) -> float:
    for k in keys:
        v = meta.get(k)
        if v is None or isinstance(v, bool):
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return 0.0


def _health_verdict(health: Any, key: str) -> str:
    """health: {route_key: 'COOLDOWN'|'HEALTHY'|'RECHECK'|{verdict:...}} 또는 목록."""
    if not health:
        return ""
    if isinstance(health, dict):
        v = health.get(key)
        if v is None:
            return ""
        if isinstance(v, dict):
            return str(v.get("verdict") or "").upper()
        return str(v).upper()
    if isinstance(health, (list, tuple)):
        for it in health:
            if isinstance(it, dict) and it.get("route_key") == key:
                return str(it.get("verdict") or "").upper()
    return ""


def _health_map(health: Any) -> Dict[str, str]:
    out: Dict[str, str] = {}
    if isinstance(health, dict):
        for k, v in health.items():
            out[str(k)] = (str(v.get("verdict") or "").upper() if isinstance(v, dict) else str(v).upper())
    elif isinstance(health, (list, tuple)):
        for it in health:
            if isinstance(it, dict) and it.get("route_key"):
                out[str(it["route_key"])] = str(it.get("verdict") or "").upper()
    return out


def choose_tier(
    task_meta: Optional[Dict[str, Any]] = None,
    *,
    now: Any = None,
    health: Any = None,
    use_live_health: bool = False,
    env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """작업 하나를 tier0(무토큰) → tier1(무료 AI) → tier2(고성능 AI) 로 배정 + 이유 1줄 (읽기 전용).

    task_meta 에 넣을 수 있는 것(전부 선택 · 없으면 문장만으로 판단):
      text/title/description, work_type, priority, tags, files/file_count,
      input_chars, expected_output_chars, ambiguity(low/med/high), risk(low/med/high),
      needs_reasoning, needs_fresh_context, multi_step, codepack, zero_token(True), tier_hint(tier0/1/2),
      difficulty(simple/medium/hard 또는 1~3)
    health: {"route_key": "COOLDOWN" ...} 또는 scan_route_health() 결과 목록.
    """
    meta = dict(task_meta or {})
    base: Dict[str, Any] = {
        "schema": SCHEMA_TIER,
        "enabled": _is_enabled(env),
        "rollback": False,
        "tier": None,
        "tier_name": None,
        "route": None,
        "route_key": None,
        "cost_class": None,
        "reason": "",
        "score": 0,
        "signals": [],
        "zero_script": None,
        "escalated": False,
    }
    if not base["enabled"]:
        base["rollback"] = True
        base["reason"] = "롤백 스위치(DIFFICULTY_ROUTE_MEM_V1=0) — 난이도 자동 승급을 쓰지 않아요"
        return base

    paths = _paths(env)
    scripts_dir = paths["scripts_dir"]
    text = _task_text(meta)
    low = text.lower()
    tags = _task_tags(meta)
    files = _task_files(meta)
    priority = _norm_priority(meta)
    work_type = _infer_work_type({**meta, "title": meta.get("title") or text[:200]}, scripts_dir)
    is_codepack = bool(meta.get("codepack") or meta.get("is_codepack"))
    hard_threshold = int(_num_env(env, "DRM_HARD_SCORE", DEFAULT_HARD_SCORE, int))
    high_tags = _high_tier_tags(scripts_dir)

    signals: List[str] = []
    score = 0
    hard_hits: List[str] = []

    # ── 1) 고성능(어려움) 신호 — 기존 autowake 분류기와 HIGH_TIER_TAGS 재사용 ──
    if priority == "P0":
        hard_hits.append("P0")
    if is_codepack:
        hard_hits.append("코드팩")
    aw_tier = _aw_classify(work_type, text[:200], priority or "P2", tags, is_codepack, scripts_dir)
    if aw_tier == "codex_auto":
        hard_hits.append("고성능 표식(" + ", ".join(t for t in (tags + [work_type, priority]) if t and t != "p2")[:60] + ")")
    for t in tags:
        if t in high_tags and t not in ("p0",):
            if "고성능 표식" not in " ".join(hard_hits):
                hard_hits.append("태그:" + t)
    explicit = str(meta.get("tier_hint") or meta.get("difficulty") or "").strip().lower()
    if explicit in ("tier2", "hard", "어려움", "3", "high"):
        hard_hits.append("지정:" + explicit)

    # 문장 안의 어려운 낱말
    hard_word_hits = [w for w in HARD_WORDS if w in low]
    if hard_word_hits:
        add = min(4, 2 * len(hard_word_hits))
        score += add
        signals.append("어려운 낱말(%s) +%d" % (",".join(hard_word_hits[:4]), add))

    # ── 2) 점수: 크기·파일·작업유형·모호함·위험·추론 ──
    n = len(text)
    if n > 2500:
        score += 3
        signals.append("긴 문장(%d자) +3" % n)
    elif n > 800:
        score += 2
        signals.append("긴 문장(%d자) +2" % n)
    elif n > 200:
        score += 1
        signals.append("문장 %d자 +1" % n)

    input_chars = _scale_num(meta, ("input_chars", "context_chars"))
    if input_chars > 8000:
        score += 2
        signals.append("입력 %d자 +2" % int(input_chars))
    elif input_chars > 2000:
        score += 1
        signals.append("입력 %d자 +1" % int(input_chars))

    if files:
        nf = len(files)
        if work_type in CODE_WORK_TYPES or any(f.endswith((".py", ".js", ".ts", ".html", ".css", ".json", ".sql")) for f in files):
            if nf >= 5:
                score += 3
                signals.append("코드 파일 %d개 +3" % nf)
            elif nf >= 3:
                score += 2
                signals.append("코드 파일 %d개 +2" % nf)
            else:
                score += 1
                signals.append("코드 파일 %d개 +1" % nf)
        elif nf >= 3:
            score += 1
            signals.append("파일 %d개 +1" % nf)

    if work_type in CODE_WORK_TYPES:
        score += 2
        signals.append("작업유형 %s +2" % work_type)
    elif work_type in MEDIUM_WORK_TYPES:
        score += 1
        signals.append("작업유형 %s +1" % work_type)
    elif work_type in LIGHT_WORK_TYPES:
        signals.append("가벼운 작업유형 %s" % work_type)

    medium_hits = [w for w in MEDIUM_WORDS if w in low]
    if medium_hits:
        add = min(2, len(medium_hits))
        score += add
        signals.append("중간 낱말(%s) +%d" % (",".join(medium_hits[:3]), add))

    amb = str(meta.get("ambiguity") or "").strip().lower()
    if amb in ("high", "높음", "3") or meta.get("ambiguous") is True:
        score += 2
        signals.append("모호함 높음 +2")
    elif amb in ("medium", "med", "중간", "2"):
        score += 1
        signals.append("모호함 중간 +1")

    risk = str(meta.get("risk") or "").strip().lower()
    if risk in ("high", "높음", "3") or meta.get("destructive") is True:
        score += 2
        signals.append("위험 높음 +2")
    elif risk in ("medium", "med", "중간", "2"):
        score += 1
        signals.append("위험 중간 +1")

    out_chars = _scale_num(meta, ("expected_output_chars", "output_chars"))
    if out_chars > 5000:
        score += 2
        signals.append("출력 %d자 +2" % int(out_chars))
    elif out_chars > 1000:
        score += 1
        signals.append("출력 %d자 +1" % int(out_chars))

    for flag, label in (("needs_reasoning", "판단 필요"), ("needs_fresh_context", "최신 맥락 필요"), ("multi_step", "여러 단계")):
        if meta.get(flag) is True:
            score += 1
            signals.append(label + " +1")
    if priority == "P1":
        score += 1
        signals.append("P1 +1")

    # ── 3) 0원(무토큰) 후보 판정 ──
    zres = _zero_router_hits(text, scripts_dir, paths["zero_script_map"])
    base["zero_script"] = zres.get("top") if zres.get("available") else {"error": zres.get("error") or "unavailable"}
    zero_hit = None
    if zres.get("available") and zres.get("top"):
        top = zres["top"]
        try:
            sc = int(top.get("score") or 0)
        except (TypeError, ValueError):
            sc = 0
        if sc >= 5:
            zero_hit = top

    generative = [w for w in GENERATIVE_WORDS if w in low]
    simple_hits = [w for w in SIMPLE_WORDS if w in low]
    zero_why = ""
    if explicit in ("tier0", "simple", "쉬움", "간단", "1", "zero", "zero_token") or meta.get("zero_token") is True:
        zero_why = "지정 힌트"
    elif work_type in LIGHT_WORK_TYPES and not generative:
        zero_why = "가벼운 작업유형(%s)" % work_type
    elif simple_hits and not generative and n <= 180 and len(files) <= 1:
        zero_why = "단순 낱말(%s)" % ",".join(simple_hits[:3])
    elif zero_hit is not None:
        zero_why = "0원 스크립트 후보(%s, 점수 %s)" % (zero_hit.get("id"), zero_hit.get("score"))

    # ── 4) 배정 ──
    tier = "tier1"
    reason = ""
    if hard_hits or score >= hard_threshold:
        tier = "tier2"
        why = " · ".join(hard_hits + (["복잡도 %d점(≥%d)" % (score, hard_threshold)] if score >= hard_threshold and not hard_hits else []))
        if hard_hits and score >= hard_threshold:
            why = " · ".join(hard_hits) + " · 복잡도 %d점" % score
        reason = "설계·코드·여러 파일처럼 어려운 작업이에요(%s) — 고성능 AI(코덱스/피클)에 배정해요" % why
    elif zero_why:
        tier = "tier0"
        reason = "0원 스크립트로 끝나는 단순·조회 작업이에요(%s) — AI를 쓰지 않아요" % zero_why
    else:
        tier = "tier1"
        if score >= 2:
            reason = "판단이 조금 필요한 중간 작업이에요(복잡도 %d점) — 무료 AI(0원 한도)로 먼저 처리해요" % score
        elif medium_hits or work_type in MEDIUM_WORK_TYPES:
            reason = "요약·초안처럼 중간 작업이에요 — 무료 AI(0원 한도)로 먼저 처리해요"
        else:
            reason = "단순 규칙으로 자르기 어려운 보통 작업이에요 — 무료 AI(0원 한도)로 먼저 처리해요"

    route_key = "zero_token"
    if tier == "tier0":
        if zero_hit is not None and zero_hit.get("id"):
            route_key = "script:" + str(zero_hit.get("id"))
    elif tier == "tier1":
        route_key = "freellm"
    else:
        route_key = "codex_auto"

    # ── 5) 실패 경로 기억 연동 — 쿨다운이면 한 단계 승급 ──
    hmap: Dict[str, str] = {}
    if use_live_health:
        try:
            hmap = _health_map(scan_route_health(now=now, env=env).get("routes", []))
        except Exception:  # noqa: BLE001
            hmap = {}
    if health:
        hmap.update(_health_map(health))
    escalated = False
    if tier == "tier0" and hmap.get(route_key) == "COOLDOWN":
        old_key = route_key
        tier = "tier1"
        route_key = "freellm"
        escalated = True
        reason = "0원 스크립트 경로(%s)가 반복 실패로 쿨다운 중이라 — 무료 AI로 대신 처리해요" % old_key
    if tier == "tier1" and hmap:
        free_keys = [k for k in hmap if k == "freellm" or k.startswith("freellm:")]
        if free_keys and all(hmap.get(k) == "COOLDOWN" for k in free_keys):
            tier = "tier2"
            route_key = "codex_auto"
            escalated = True
            reason = "무료 AI 경로가 전부 쿨다운 중이라(반복 실패) — 고성능 AI(코덱스/피클)로 승급해요"

    base.update({
        "tier": tier,
        "tier_name": TIER_NAMES[tier],
        "route": TIER_ROUTES[tier],
        "route_key": route_key,
        "cost_class": TIER_COSTS[tier],
        "reason": reason,
        "score": int(score),
        "signals": signals + (["고성능 표식:" + h for h in hard_hits] if hard_hits else []) + (["0원 근거:" + zero_why] if zero_why else []),
        "work_type": work_type,
        "priority": priority or None,
        "escalated": escalated,
        "evaluated_at": _iso(_now(now)),
    })
    return base


# ════════════════════════════════════════════════════════════════════
# 18번 — check_route_health(route_key, events)
# ════════════════════════════════════════════════════════════════════
def _cooldown_sec_for(streak: int, base_sec: float, max_sec: float) -> float:
    streak = max(1, int(streak))
    return float(min(max_sec, base_sec * (2 ** min(streak - 1, 2))))


def check_route_health(
    route_key: str,
    events: Any,
    *,
    now: Any = None,
    threshold: Optional[int] = None,
    window_sec: Optional[float] = None,
    min_samples: Optional[int] = None,
    fail_rate: Optional[float] = None,
    cooldown_base_sec: Optional[float] = None,
    cooldown_max_sec: Optional[float] = None,
    prior_streak: int = 0,
    state: Optional[str] = None,
    open_until: Any = None,
    env: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """경로 하나(스킬·모델·프로바이더 조합)의 실패 기억 → COOLDOWN / RECHECK / HEALTHY 판정 (읽기 전용).

    events:
      - [[ts, ok], ...]  (free_llm_helper 서킷과 같은 형식 · ts는 epoch초 또는 ISO 문자열)
      - [{"ts"/"at"/"time": ..., "ok"/"success"/"status"/"result": ...}, ...]
      - free_llm_circuit.json 의 프로바이더 레코드 dict({"events": [...], "state": "OPEN", "open_until": ...})
    규칙:
      · 연속 실패 N회+(기본 3) → COOLDOWN (쿨다운 30분, 2배씩 최대 2시간)
      · 마지막 이벤트 기준 30분 창에서 표본 5+ & 실패율 80%+ → COOLDOWN
      · 쿨다운이 끝났으면(now ≥ cooldown_until) → RECHECK(재검사 1회 허용 · allowed=True)
      · 쿨다운 뒤에 성공 이벤트가 있으면 → HEALTHY(회복)
      · 실패가 모자라면 → HEALTHY · allowed=True
    """
    now_ts = _now(now)
    threshold = int(threshold if threshold is not None else _num_env(env, "DRM_FAIL_THRESHOLD", DEFAULT_FAIL_THRESHOLD, int))
    window_sec = float(window_sec if window_sec is not None else _num_env(env, "DRM_WINDOW_SEC", DEFAULT_WINDOW_SEC, float))
    min_samples = int(min_samples if min_samples is not None else _num_env(env, "DRM_MIN_SAMPLES", DEFAULT_MIN_SAMPLES, int))
    fail_rate = float(fail_rate if fail_rate is not None else _num_env(env, "DRM_FAIL_RATE", DEFAULT_FAIL_RATE, float))
    cooldown_base_sec = float(cooldown_base_sec if cooldown_base_sec is not None else _num_env(env, "DRM_COOLDOWN_BASE_SEC", DEFAULT_COOLDOWN_BASE_SEC, float))
    cooldown_max_sec = float(cooldown_max_sec if cooldown_max_sec is not None else _num_env(env, "DRM_COOLDOWN_MAX_SEC", DEFAULT_COOLDOWN_MAX_SEC, float))
    threshold = max(1, threshold)

    out: Dict[str, Any] = {
        "schema": SCHEMA_HEALTH,
        "route_key": str(route_key),
        "verdict": "HEALTHY",
        "allowed": True,
        "probe_allowed": False,
        "enabled": _is_enabled(env),
        "rollback": False,
        "reason": "",
        "threshold": threshold,
        "window_sec": window_sec,
        "min_samples": min_samples,
        "fail_rate_limit": fail_rate,
        "consecutive_fail": 0,
        "fail_count": 0,
        "sample_count": 0,
        "window_fail_rate": 0.0,
        "streak": 0,
        "cooldown_sec": 0.0,
        "cooldown_until": None,
        "cooldown_until_iso": None,
        "recheck_at": None,
        "remaining_sec": 0,
        "last_failure_at": None,
        "last_success_at": None,
        "last_event_at": None,
        "ignored_events": 0,
        "evaluated_at": _iso(now_ts),
    }
    if not out["enabled"]:
        out["rollback"] = True
        out["reason"] = "롤백 스위치(DIFFICULTY_ROUTE_MEM_V1=0) — 경로 기억 꺼짐(제외 없음)"
        return out

    # 레코드 dict면 안에서 이벤트·상태를 꺼낸다
    rec_state = state
    rec_open_until = open_until
    if isinstance(events, dict):
        rec = events
        if rec_state is None:
            rec_state = rec.get("state")
        if rec_open_until is None:
            rec_open_until = rec.get("open_until")
        if not prior_streak:
            try:
                prior_streak = int(rec.get("open_streak") or 0)
            except (TypeError, ValueError):
                prior_streak = 0
        events = rec.get("events") or []

    norm: List[Tuple[float, bool]] = []
    if isinstance(events, (list, tuple)):
        for e in events:
            ne = _normalize_event(e)
            if ne is None:
                out["ignored_events"] += 1
            else:
                norm.append(ne)
    elif events is not None:
        out["ignored_events"] += 1
    norm.sort(key=lambda x: x[0])

    # ── 이벤트 시뮬레이션 ──
    consecutive = 0
    streak = max(0, int(prior_streak or 0))
    last_failure: Optional[float] = None
    last_success: Optional[float] = None
    trigger_anchor: Optional[float] = None
    for ts, ok in norm:
        if ok:
            consecutive = 0
            streak = 0
            last_success = ts
            trigger_anchor = None
        else:
            consecutive += 1
            last_failure = ts
            if consecutive >= threshold:
                streak += 1
                consecutive = 0
                trigger_anchor = ts

    last_ts = norm[-1][0] if norm else None
    window_events: List[Tuple[float, bool]] = []
    if last_ts is not None:
        wstart = last_ts - window_sec
        window_events = [ev for ev in norm if ev[0] >= wstart]
    w_total = len(window_events)
    w_fails = sum(1 for _t, ok in window_events if not ok)
    w_rate = (w_fails / w_total) if w_total else 0.0

    triggered = streak > 0 and last_failure is not None
    by_rate = False
    if not triggered and w_total >= min_samples and w_rate >= fail_rate and w_fails > 0:
        triggered = True
        by_rate = True
        streak = max(1, streak)
    if triggered and by_rate and streak == 0:
        streak = 1

    out["consecutive_fail"] = consecutive
    out["fail_count"] = sum(1 for _t, ok in norm if not ok)
    out["sample_count"] = len(norm)
    out["window_sample_count"] = w_total
    out["window_fail_count"] = w_fails
    out["window_fail_rate"] = round(w_rate, 4)
    out["streak"] = streak
    out["last_failure_at"] = _iso(last_failure)
    out["last_success_at"] = _iso(last_success)
    out["last_event_at"] = _iso(last_ts)
    out["triggered_by_rate_rule"] = bool(by_rate)

    if triggered:
        anchor = last_failure if last_failure is not None else (trigger_anchor or last_ts or now_ts)
        cd = _cooldown_sec_for(streak, cooldown_base_sec, cooldown_max_sec)
        until = float(anchor) + cd
        out["cooldown_sec"] = cd
        out["cooldown_until"] = round(until, 3)
        out["cooldown_until_iso"] = _iso(until)
        if now_ts < until:
            out["verdict"] = "COOLDOWN"
            out["allowed"] = False
            out["recheck_at"] = _iso(until)
            out["remaining_sec"] = int(math.ceil(until - now_ts))
            mins = int(math.ceil(out["remaining_sec"] / 60.0))
            if by_rate:
                out["reason"] = "최근 %d건 중 %d건 실패(%.0f%%) — %d분 동안 제외하고 %s에 재검사해요" % (
                    w_total, w_fails, w_rate * 100, mins, out["cooldown_until_iso"])
            else:
                out["reason"] = "같은 조건에서 %d번 연속 실패 — %d분 동안 제외하고 %s에 재검사해요" % (
                    threshold * streak if streak > 1 else threshold, mins, out["cooldown_until_iso"])
        else:
            out["verdict"] = "RECHECK"
            out["allowed"] = True
            out["probe_allowed"] = True
            out["recheck_at"] = _iso(now_ts)
            out["remaining_sec"] = 0
            out["reason"] = "쿨다운(%s)이 끝났어요 — 재검사 1회를 허용해요(성공하면 HEALTHY)" % out["cooldown_until_iso"]
    else:
        out["verdict"] = "HEALTHY"
        out["allowed"] = True
        if not norm:
            out["reason"] = "기록된 실패가 없어요 — 정상 경로예요"
        elif out["consecutive_fail"] > 0:
            out["reason"] = "실패 %d회(%d/%d 연속) — 아직 기준(%d회) 전이라 정상이에요" % (
                out["fail_count"], out["consecutive_fail"], threshold, threshold)
        else:
            out["reason"] = "최근 이벤트 정상 — 정상 경로예요"

    # 저장된 서킷 상태(OPEN)가 있으면 그 값을 존중한다(free_llm_helper 서킷 연동).
    if rec_state is not None and str(rec_state).strip().upper() == "OPEN":
        ou = _parse_ts(rec_open_until)
        if ou is not None and ou > now_ts:
            out["verdict"] = "COOLDOWN"
            out["allowed"] = False
            out["probe_allowed"] = False
            out["cooldown_until"] = round(ou, 3)
            out["cooldown_until_iso"] = _iso(ou)
            out["recheck_at"] = _iso(ou)
            out["remaining_sec"] = int(math.ceil(ou - now_ts))
            out["reason"] = "서킷이 열려 있어요(OPEN) — %s까지 제외해요" % out["cooldown_until_iso"]
        else:
            out["verdict"] = "RECHECK"
            out["allowed"] = True
            out["probe_allowed"] = True
            out["recheck_at"] = _iso(now_ts)
            out["remaining_sec"] = 0
            out["cooldown_until"] = round(ou, 3) if ou is not None else None
            out["cooldown_until_iso"] = _iso(ou) if ou is not None else None
            out["reason"] = "열린 서킷의 쿨다운이 끝났어요 — 재검사 1회를 허용해요"
    return out


# ════════════════════════════════════════════════════════════════════
# 현재 상태 읽기 전용 스캔 — scan_route_health()
# ════════════════════════════════════════════════════════════════════
def _mk_health(
    route_key: str,
    source: str,
    verdict: str,
    allowed: bool,
    reason: str,
    *,
    cooldown_until: Optional[float] = None,
    now_ts: float = 0.0,
    extra: Optional[Dict[str, Any]] = None,
    probe_allowed: bool = False,
) -> Dict[str, Any]:
    d: Dict[str, Any] = {
        "schema": SCHEMA_HEALTH,
        "route_key": route_key,
        "source": source,
        "verdict": verdict,
        "allowed": allowed,
        "probe_allowed": probe_allowed,
        "reason": reason,
        "cooldown_until": round(cooldown_until, 3) if cooldown_until is not None else None,
        "cooldown_until_iso": _iso(cooldown_until),
        "recheck_at": _iso(cooldown_until) if (verdict == "COOLDOWN" and cooldown_until) else (
            _iso(now_ts) if verdict == "RECHECK" else None),
        "remaining_sec": int(math.ceil(cooldown_until - now_ts)) if (cooldown_until and cooldown_until > now_ts) else 0,
        "evaluated_at": _iso(now_ts),
    }
    if extra:
        d.update(extra)
    return d


def scan_route_health(now: Any = None, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """지금 N100 상태 파일 5종을 읽기 전용으로 훑어 제외(COOLDOWN)·재검사(RECHECK)·정상(HEALTHY) 경로를 낸다.

    읽는 것: free_llm_circuit.json · model_circuit.json · provider_circuit.json ·
             free_lane_health.json · regression_cases.json  (전부 읽기만 · 쓰기 0)
    """
    now_ts = _now(now)
    paths = _paths(env)
    out: Dict[str, Any] = {
        "schema": SCHEMA_SCAN,
        "generated_at": _iso(now_ts),
        "now_epoch": round(now_ts, 3),
        "enabled": _is_enabled(env),
        "skipped": False,
        "sources": {},
        "routes": [],
        "excluded": [],
        "recheck": [],
        "watch": [],
        "counts": {"COOLDOWN": 0, "RECHECK": 0, "HEALTHY": 0},
    }
    if not out["enabled"]:
        out["skipped"] = True
        out["rollback"] = True
        out["reason"] = "롤백 스위치(DIFFICULTY_ROUTE_MEM_V1=0) — 경로 상태를 읽지 않아요"
        return out

    routes: List[Dict[str, Any]] = []
    thr = int(_num_env(env, "DRM_FAIL_THRESHOLD", DEFAULT_FAIL_THRESHOLD, int))

    # 1) free_llm_helper 서킷 (프로바이더별 레코드)
    p = paths["free_llm_circuit"]
    data, err = _read_json(p)
    out["sources"]["free_llm_circuit"] = {"path": str(p), "present": data is not None, "error": err}
    if isinstance(data, dict) and isinstance(data.get("providers"), dict):
        for prov, rec in data["providers"].items():
            if not isinstance(rec, dict):
                continue
            h = check_route_health("freellm:" + str(prov), rec, now=now_ts, env=env)
            h["source"] = "free_llm_circuit"
            h["state"] = rec.get("state")
            h["trip_count"] = rec.get("trip_count")
            h["last_status"] = rec.get("last_status")
            routes.append(h)

    # 2) model_circuit (모델별 until)
    p = paths["model_circuit"]
    data, err = _read_json(p)
    out["sources"]["model_circuit"] = {"path": str(p), "present": data is not None, "error": err}
    if isinstance(data, dict):
        for name, rec in data.items():
            if not isinstance(rec, dict):
                continue
            until = _parse_ts(rec.get("until")) or 0.0
            tries = rec.get("fails")
            try:
                tries = int(tries or 0)
            except (TypeError, ValueError):
                tries = 0
            key = "model:" + str(name)
            if until > now_ts:
                routes.append(_mk_health(
                    key, "model_circuit", "COOLDOWN", False,
                    "모델 서킷 열림(실패 %d회) — %s까지 제외해요" % (tries, _iso(until)),
                    cooldown_until=until, now_ts=now_ts,
                    extra={"fails": tries, "last_reason": rec.get("reason")}))
            elif tries > 0:
                routes.append(_mk_health(
                    key, "model_circuit", "RECHECK", True,
                    "모델 쿨다운 만료(실패 %d회 기록) — 다음 호출 때 재검사해요" % tries,
                    probe_allowed=True, extra={"fails": tries, "last_reason": rec.get("reason")}))
            else:
                routes.append(_mk_health(key, "model_circuit", "HEALTHY", True,
                                         "모델 서킷 정상", extra={"fails": 0}))

    # 3) provider_circuit (~/.hermes/runtime/provider_circuit.json)
    p = paths["provider_circuit"]
    data, err = _read_json(p)
    out["sources"]["provider_circuit"] = {"path": str(p), "present": data is not None, "error": err}
    if isinstance(data, dict):
        for prov, rec in data.items():
            if not isinstance(rec, dict):
                continue
            ou = _parse_ts(rec.get("open_until")) or 0.0
            fails = rec.get("failures")
            try:
                fails = int(fails or 0)
            except (TypeError, ValueError):
                fails = 0
            key = "provider:" + str(prov)
            if ou > now_ts:
                routes.append(_mk_health(key, "provider_circuit", "COOLDOWN", False,
                                         "프로바이더 서킷 열림 — %s까지 제외해요" % _iso(ou),
                                         cooldown_until=ou, now_ts=now_ts, extra={"failures": fails}))
            elif fails > 0:
                routes.append(_mk_health(key, "provider_circuit", "RECHECK", True,
                                         "프로바이더 쿨다운 만료(실패 %d회) — 재검사해요" % fails,
                                         probe_allowed=True, extra={"failures": fails}))
            else:
                routes.append(_mk_health(key, "provider_circuit", "HEALTHY", True,
                                         "프로바이더 서킷 정상", extra={"failures": 0}))

    # 4) free_lane_health (레인별 rest_until)
    p = paths["free_lane_health"]
    data, err = _read_json(p)
    out["sources"]["free_lane_health"] = {"path": str(p), "present": data is not None, "error": err}
    if isinstance(data, dict) and isinstance(data.get("lanes"), dict):
        for lane, rec in data["lanes"].items():
            if not isinstance(rec, dict):
                continue
            rest = _parse_ts(rec.get("rest_until"))
            key = "lane:" + str(lane)
            if rest and rest > now_ts:
                routes.append(_mk_health(key, "free_lane_health", "COOLDOWN", False,
                                         "무료 레인 휴식 중 — %s까지 제외해요" % _iso(rest),
                                         cooldown_until=rest, now_ts=now_ts,
                                         extra={"legacy_ok": (rec.get("legacy") or {}).get("ok"),
                                                "legacy_fail": (rec.get("legacy") or {}).get("fail")}))
            elif rest and rec.get("legacy"):
                routes.append(_mk_health(key, "free_lane_health", "HEALTHY", True,
                                         "무료 레인 휴식 끝 — 정상",
                                         extra={"legacy_ok": (rec.get("legacy") or {}).get("ok"),
                                                "legacy_fail": (rec.get("legacy") or {}).get("fail")}))
            # 레인 기록이 오래돼 아무 값도 없으면 넣지 않는다(소음 방지)

    # 5) regression_cases.json — 열린 회귀 사례(같은 조건 반복 실패 기억)
    p = paths["regression_cases"]
    data, err = _read_json(p)
    out["sources"]["regression_cases"] = {"path": str(p), "present": data is not None, "error": err}
    cases = data.get("cases") if isinstance(data, dict) else None
    if isinstance(cases, list):
        for c in cases:
            if not isinstance(c, dict):
                continue
            status = str(c.get("status") or "").lower()
            try:
                hits = int(c.get("hits") or 0)
            except (TypeError, ValueError):
                hits = 0
            if status != "open" or hits <= 0:
                continue
            guard = str(c.get("guard") or c.get("source") or "unknown")
            reason_code = str(c.get("reason") or "unknown")
            key = "regression:%s:%s" % (guard, reason_code)
            if hits >= thr:
                routes.append(_mk_health(
                    key, "regression_cases", "COOLDOWN", False,
                    "열린 회귀 사례 %d회 — 닫힐 때까지 같은 조건 경로를 제외해요" % hits,
                    now_ts=now_ts,
                    extra={"hits": hits, "hold_until_resolved": True, "case_id": c.get("id"),
                           "detail": str(c.get("detail") or "")[:160]}))
            else:
                routes.append(_mk_health(
                    key, "regression_cases", "HEALTHY", True,
                    "열린 회귀 사례 %d회 — 기준(%d회) 전이라 지켜보기만 해요" % (hits, thr),
                    now_ts=now_ts,
                    extra={"hits": hits, "watch": True, "case_id": c.get("id")}))

    out["routes"] = routes
    for r in routes:
        v = str(r.get("verdict") or "HEALTHY").upper()
        if v not in out["counts"]:
            out["counts"][v] = 0
        out["counts"][v] += 1
        if v == "COOLDOWN":
            out["excluded"].append(r["route_key"])
        elif v == "RECHECK":
            out["recheck"].append(r["route_key"])
        if r.get("watch"):
            out["watch"].append(r["route_key"])
    return out


# ════════════════════════════════════════════════════════════════════
# 대표 작업 5종 (실측용 고정 문제)
# ════════════════════════════════════════════════════════════════════
BENCHMARK_TASKS: List[Dict[str, Any]] = [
    {
        "id": "B1",
        "label": "간단 · 교번표 앱 오늘 내 근무 조회",
        "expect_tier": "tier0",
        "meta": {"text": "교번표 앱에서 오늘 내 근무(출근·퇴근 시각) 조회해줘", "work_type": "status_check"},
    },
    {
        "id": "B2",
        "label": "간단 · 스크립트 문법 검사(py_compile)",
        "expect_tier": "tier0",
        "meta": {"text": "지금 스크립트 py_compile 문법 검사만 해줘", "work_type": "lint"},
    },
    {
        "id": "B3",
        "label": "중간 · 안 읽은 메일 5통 요약 + 답장 초안",
        "expect_tier": "tier1",
        "meta": {"text": "안 읽은 메일 5통 요약해서 답장 초안 써줘", "work_type": "doc_tidy"},
    },
    {
        "id": "B4",
        "label": "중간 · 이번 주 티켓 제목 분류 + 표 정리",
        "expect_tier": "tier1",
        "meta": {"text": "이번 주 티켓 제목들을 분류하고 표로 정리해줘", "work_type": "doc_tidy"},
    },
    {
        "id": "B5",
        "label": "어려움 · 작업코어 라우터 리팩터링 + 회귀 시험 3종",
        "expect_tier": "tier2",
        "meta": {
            "text": "작업코어 라우터 구조를 리팩터링하고 멀티파일 패치와 회귀 테스트 3종을 설계·작성해줘",
            "work_type": "code_edit",
            "priority": "P1",
            "tags": ["architecture", "regression"],
            "files": ["core_kit.py", "work_core.py", "queue_board.py"],
        },
    },
]


def bench5(*, now: Any = None, use_live_health: bool = False, env: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """대표 작업 5종 난이도 배정 결과(읽기 전용)."""
    enabled = _is_enabled(env)
    out: Dict[str, Any] = {"schema": "difficulty_route_mem_bench5_v1", "enabled": enabled,
                           "skipped": False, "results": [], "matched_expect": 0, "total": len(BENCHMARK_TASKS)}
    if not enabled:
        out["skipped"] = True
        out["rollback"] = True
        out["reason"] = "롤백 스위치(DIFFICULTY_ROUTE_MEM_V1=0)"
        return out
    health = scan_route_health(now=now, env=env)["routes"] if use_live_health else None
    for item in BENCHMARK_TASKS:
        res = choose_tier(item["meta"], now=now, health=health, env=env)
        res["id"] = item["id"]
        res["label"] = item["label"]
        res["expect_tier"] = item["expect_tier"]
        res["expect_ok"] = res.get("tier") == item["expect_tier"]
        if res["expect_ok"]:
            out["matched_expect"] += 1
        out["results"].append(res)
    return out


# ════════════════════════════════════════════════════════════════════
# 자체 시험 — 격리(임시 폴더만) · 실제 상태 파일 쓰기 0
# ════════════════════════════════════════════════════════════════════
def _selftest_env(env: Dict[str, str], flag: Optional[str] = None) -> Dict[str, str]:
    e = dict(env)
    if flag is None:
        e[ENV_FLAG] = "1"
    else:
        e[ENV_FLAG] = flag
    return e


def run_selftest() -> int:
    import tempfile

    fails: List[str] = []
    total = 0

    def check(ok: Any, msg: str) -> None:
        nonlocal total
        total += 1
        if not ok:
            fails.append(msg)
            print("FAIL %s" % msg)

    base_env = dict(os.environ)
    base_env[ENV_FLAG] = "1"
    tbase = 1_800_000_000.0  # 고정 기준 시각(결정적)
    now_iso = _iso(tbase)

    # ── 0) 롤백 스위치 문자열 ──
    for v in ("0", "false", "OFF", "no"):
        check(_is_enabled({"DIFFICULTY_ROUTE_MEM_V1": v}) is False, "rollback flag %r" % v)
    for v in ("1", "", "true", "on"):
        check(_is_enabled({"DIFFICULTY_ROUTE_MEM_V1": v}) is True, "enabled flag %r" % v)

    # ── 1) choose_tier — 간단→0원 / 중간→무료 AI / 어려움→고성능 ──
    t0a = choose_tier({"text": "교번표 앱에서 오늘 내 근무 조회해줘", "work_type": "status_check"}, env=base_env)
    check(t0a["tier"] == "tier0", "simple lookup → tier0 (got %s)" % t0a.get("tier"))
    check("0원" in t0a["reason"] and "\n" not in t0a["reason"], "tier0 reason one line")
    check(t0a["route"] == "zero_script_router" and t0a["cost_class"] == "0원", "tier0 route/cost")

    t0b = choose_tier({"text": "지금 스크립트 py_compile 문법 검사만 해줘"}, env=base_env)
    check(t0b["tier"] == "tier0", "simple lint → tier0 (got %s)" % t0b.get("tier"))

    t0c = choose_tier({"text": "이거 다시 실행해줘", "zero_token": True}, env=base_env)
    check(t0c["tier"] == "tier0", "explicit zero_token hint → tier0")

    t1a = choose_tier({"text": "안 읽은 메일 5통 요약해서 답장 초안 써줘", "work_type": "doc_tidy"}, env=base_env)
    check(t1a["tier"] == "tier1", "medium summary → tier1 (got %s)" % t1a.get("tier"))
    check("무료 AI" in t1a["reason"], "tier1 reason mentions 무료 AI")

    t1b = choose_tier({"text": "이번 주 티켓 제목들을 분류하고 표로 정리해줘", "work_type": "doc_tidy"}, env=base_env)
    check(t1b["tier"] == "tier1", "medium classify → tier1 (got %s)" % t1b.get("tier"))

    t1c = choose_tier({}, env=base_env)
    check(t1c["tier"] == "tier1", "empty meta → default tier1")

    t2a = choose_tier(BENCHMARK_TASKS[4]["meta"], env=base_env)
    check(t2a["tier"] == "tier2", "hard refactor → tier2 (got %s)" % t2a.get("tier"))
    check("고성능" in t2a["reason"], "tier2 reason mentions 고성능")

    for meta, label in (
        ({"text": "티켓 정리", "priority": "P0"}, "P0"),
        ({"text": "티켓 정리", "codepack": True}, "codepack"),
        ({"text": "설계 검토", "tags": ["architecture"]}, "architecture tag"),
        ({"text": "이거 고쳐줘", "tier_hint": "tier2"}, "explicit tier2"),
        ({"text": "요약해줘", "ambiguity": "high", "risk": "high"}, "ambiguity+risk"),
    ):
        r = choose_tier(meta, env=base_env)
        check(r["tier"] == "tier2", "%s → tier2 (got %s)" % (label, r.get("tier")))

    # 큰 입력·여러 파일
    big = choose_tier({"text": "자료를 정리해줘", "input_chars": 9000, "files": ["a.js", "b.js", "c.js", "d.py"], "expected_output_chars": 6000}, env=base_env)
    check(big["tier"] == "tier2", "big input+files → tier2 (got %s, score %s)" % (big.get("tier"), big.get("score")))

    # ── 2) check_route_health ──
    def ev(offsets_ok):
        return [[tbase + off, ok] for off, ok in offsets_ok]

    h_empty = check_route_health("freellm:x", [], now=tbase, env=base_env)
    check(h_empty["verdict"] == "HEALTHY" and h_empty["allowed"], "no events → HEALTHY")

    h_1 = check_route_health("freellm:x", ev([(-100, 0)]), now=tbase, env=base_env)
    check(h_1["verdict"] == "HEALTHY" and h_1["allowed"], "1 fail → HEALTHY (below threshold)")

    h_2 = check_route_health("freellm:x", ev([(-200, 0), (-100, 0)]), now=tbase, env=base_env)
    check(h_2["verdict"] == "HEALTHY", "2 consecutive fail → HEALTHY (threshold 3)")

    h_3 = check_route_health("freellm:x", ev([(-300, 0), (-200, 0), (-100, 0)]), now=tbase, env=base_env)
    check(h_3["verdict"] == "COOLDOWN" and h_3["allowed"] is False, "3 consecutive fail → COOLDOWN")
    check(h_3["recheck_at"] is not None and h_3["remaining_sec"] > 0, "COOLDOWN has recheck time")
    check(abs(h_3["cooldown_until"] - (tbase - 100 + 1800)) < 1, "cooldown anchored at last failure + 1800")
    check("연속 실패" in h_3["reason"], "COOLDOWN reason mentions consecutive fails")

    # 성공이 끼면 초기화
    h_ok = check_route_health("freellm:x", ev([(-400, 0), (-300, 0), (-200, 1), (-100, 0)]), now=tbase, env=base_env)
    check(h_ok["verdict"] == "HEALTHY", "fail,fail,ok,fail → HEALTHY")

    # 6회 연속 → 2배(3600초)
    ev6 = [(tbase - 700 + i * 10, 0) for i in range(6)]
    h_6 = check_route_health("freellm:x", ev6, now=tbase, env=base_env)
    check(h_6["verdict"] == "COOLDOWN" and abs(h_6["cooldown_sec"] - 3600) < 1, "6 fails → cooldown 3600 (got %s)" % h_6.get("cooldown_sec"))
    ev9 = [(tbase - 900 + i * 10, 0) for i in range(9)]
    h_9 = check_route_health("freellm:x", ev9, now=tbase, env=base_env)
    check(abs(h_9["cooldown_sec"] - 7200) < 1, "9 fails → cooldown capped 7200 (got %s)" % h_9.get("cooldown_sec"))

    # 만료 → 재검사(RECHECK)
    h_exp = check_route_health("freellm:x", ev([(-3800, 0), (-3700, 0), (-3600, 0)]), now=tbase, env=base_env)
    check(h_exp["verdict"] == "RECHECK" and h_exp["allowed"] is True and h_exp["probe_allowed"] is True,
          "expired cooldown → RECHECK (got %s)" % h_exp.get("verdict"))
    check("만료" in h_exp["reason"] or "끝났" in h_exp["reason"], "RECHECK reason")

    # 만료 뒤 성공 → 회복(HEALTHY)
    h_rec = check_route_health("freellm:x", ev([(-3800, 0), (-3700, 0), (-3600, 0), (-3000, 1)]), now=tbase, env=base_env)
    check(h_rec["verdict"] == "HEALTHY" and h_rec["consecutive_fail"] == 0, "success after expiry → HEALTHY")

    # 실패율 규칙(표본 5+, 80%+, 연속은 기준 미만)
    ev_rate = ev([(-500, 0), (-400, 0), (-300, 1), (-200, 0), (-100, 0)])
    h_rate = check_route_health("freellm:x", ev_rate, now=tbase, threshold=5, env=base_env)
    check(h_rate["verdict"] == "COOLDOWN" and h_rate.get("triggered_by_rate_rule") is True,
          "5 samples 80%% fail → COOLDOWN by rate (got %s)" % h_rate.get("verdict"))
    h_rate_ok = check_route_health("freellm:x", ev([(-500, 0), (-400, 1), (-300, 1), (-200, 0), (-100, 1)]), now=tbase, threshold=5, env=base_env)
    check(h_rate_ok["verdict"] == "HEALTHY", "5 samples 40%% fail → HEALTHY")

    # 형식: dict 이벤트 · ISO 시각 · HTTP 429 · 밀리초 epoch
    iso_ev = [
        {"at": _iso(tbase - 300), "status": 429},
        {"at": _iso(tbase - 200), "result": "fail"},
        {"time": (tbase - 100) * 1000, "ok": False},
    ]
    h_iso = check_route_health("skill:a+model:b+prov:c", iso_ev, now=now_iso, env=base_env)
    check(h_iso["verdict"] == "COOLDOWN" and h_iso["sample_count"] == 3, "dict/ISO/429/ms events → COOLDOWN (got %s, n=%s)" % (h_iso.get("verdict"), h_iso.get("sample_count")))
    h_garbage = check_route_health("x", [{"foo": 1}, None, "bad", [tbase - 10, "weird"]], now=tbase, env=base_env)
    check(h_garbage["verdict"] == "HEALTHY" and h_garbage["ignored_events"] >= 3, "garbage events ignored safely")

    # 서킷 레코드 dict 입력(OPEN 존중 · 만료 → RECHECK)
    rec_open = {"state": "OPEN", "open_until": tbase + 600, "events": [[tbase - 100, 0]], "open_streak": 2}
    h_open = check_route_health("freellm:cloudflare", rec_open, now=tbase, env=base_env)
    check(h_open["verdict"] == "COOLDOWN" and abs(h_open["remaining_sec"] - 600) <= 1, "OPEN record → COOLDOWN 600s")
    rec_exp = {"state": "OPEN", "open_until": tbase - 10, "events": [[tbase - 3000, 0]], "open_streak": 2}
    h_rec_exp = check_route_health("freellm:cloudflare", rec_exp, now=tbase, env=base_env)
    check(h_rec_exp["verdict"] == "RECHECK" and h_rec_exp["allowed"] is True, "expired OPEN record → RECHECK")

    # ── 3) 롤백: 두 함수 모두 판정 끔 ──
    off_env = _selftest_env(base_env, "0")
    ro_t = choose_tier({"text": "py_compile 검사"}, env=off_env)
    check(ro_t["enabled"] is False and ro_t["rollback"] is True and ro_t["tier"] is None, "rollback choose_tier disabled")
    ro_h = check_route_health("freellm:x", ev([(-300, 0), (-200, 0), (-100, 0)]), now=tbase, env=off_env)
    check(ro_h["enabled"] is False and ro_h["rollback"] is True and ro_h["verdict"] == "HEALTHY" and ro_h["allowed"] is True,
          "rollback check_route_health → HEALTHY allowed")
    ro_s = scan_route_health(now=tbase, env=off_env)
    check(ro_s["skipped"] is True and ro_s["rollback"] is True and not ro_s["routes"], "rollback scan skipped")

    # ── 4) 격리 스캔(임시 HERMES_HOME만 씀) ──
    with tempfile.TemporaryDirectory(prefix="drm_selftest_") as td:
        tdp = Path(td)
        (tdp / "state").mkdir(parents=True, exist_ok=True)
        (tdp / "runtime").mkdir(parents=True, exist_ok=True)
        (tdp / "state" / "free_llm_circuit.json").write_text(json.dumps({
            "v": 1,
            "providers": {
                "openprov": {"state": "OPEN", "open_until": tbase + 900, "events": [[tbase - 50, 0]], "open_streak": 1, "trip_count": 3, "last_status": 429},
                "okprov": {"state": "CLOSED", "open_until": 0.0, "events": [[tbase - 50, 1]], "open_streak": 0, "last_status": 200},
                "expiredprov": {"state": "OPEN", "open_until": tbase - 60, "events": [[tbase - 3000, 0]], "open_streak": 1},
            },
        }), encoding="utf-8")
        (tdp / "runtime" / "model_circuit.json").write_text(json.dumps({
            "m/active": {"fails": 4, "until": tbase + 300, "reason": "r85_503_sync"},
            "m/expired": {"fails": 2, "until": tbase - 300, "reason": "r85_503_sync"},
            "m/clean": {"fails": 0, "until": 0},
        }), encoding="utf-8")
        (tdp / "runtime" / "provider_circuit.json").write_text(json.dumps({
            "p1": {"failures": 0, "open_until": 0}, "p2": {"failures": 2, "open_until": tbase + 120},
        }), encoding="utf-8")
        (tdp / "state" / "free_lane_health.json").write_text(json.dumps({
            "lanes": {"laneA": {"rest_until": _iso(tbase + 60), "legacy": {"ok": 1, "fail": 2}},
                      "laneB": {"rest_until": _iso(tbase - 60), "legacy": {"ok": 5, "fail": 1}}},
        }), encoding="utf-8")
        (tdp / "state" / "regression_cases.json").write_text(json.dumps({
            "schema": "qa_regression_cases_v1",
            "cases": [
                {"id": "v1", "status": "open", "source": "auto_vaccine", "guard": "auto_vaccine", "reason": "timeout_no_heartbeat", "hits": 44, "detail": "반복 정지"},
                {"id": "v2", "status": "open", "source": "queue_auto_verify", "guard": "queue_auto_verify", "reason": "verify_fail", "hits": 1},
                {"id": "v3", "status": "resolved", "source": "x", "guard": "x", "reason": "y", "hits": 9},
            ],
        }), encoding="utf-8")
        iso_env = _selftest_env(base_env, "1")
        iso_env["DRM_HOME"] = str(tdp)
        sc = scan_route_health(now=tbase, env=iso_env)
        keys = {r["route_key"]: r for r in sc["routes"]}
        check(keys.get("freellm:openprov", {}).get("verdict") == "COOLDOWN", "scan open provider → COOLDOWN")
        check(keys.get("freellm:okprov", {}).get("verdict") == "HEALTHY", "scan closed provider → HEALTHY")
        check(keys.get("freellm:expiredprov", {}).get("verdict") == "RECHECK", "scan expired provider → RECHECK")
        check(keys.get("model:m/active", {}).get("verdict") == "COOLDOWN", "scan active model → COOLDOWN")
        check(keys.get("model:m/expired", {}).get("verdict") == "RECHECK", "scan expired model → RECHECK")
        check(keys.get("model:m/clean", {}).get("verdict") == "HEALTHY", "scan clean model → HEALTHY")
        check(keys.get("provider:p2", {}).get("verdict") == "COOLDOWN", "scan provider circuit → COOLDOWN")
        check(keys.get("lane:laneA", {}).get("verdict") == "COOLDOWN", "scan lane rest → COOLDOWN")
        check(keys.get("lane:laneB", {}).get("verdict") == "HEALTHY", "scan lane rest done → HEALTHY")
        check(keys.get("regression:auto_vaccine:timeout_no_heartbeat", {}).get("verdict") == "COOLDOWN", "regression 44 hits → COOLDOWN")
        check(keys.get("regression:queue_auto_verify:verify_fail", {}).get("verdict") == "HEALTHY", "regression 1 hit → watch/HEALTHY")
        check("regression:x:y" not in keys, "resolved regression case excluded from scan")
        check("freellm:openprov" in sc["excluded"] and "model:m/active" in sc["excluded"], "excluded list built")
        check("freellm:expiredprov" in sc["recheck"] and "model:m/expired" in sc["recheck"], "recheck list built")
        check(sc["counts"]["COOLDOWN"] == len(sc["excluded"]), "counts match excluded")
        check(keys["freellm:openprov"]["remaining_sec"] > 0, "remaining_sec present")

        # health 연동 승급: 무료 AI 전부 쿨다운 → 고성능 / 하나라도 정상이면 유지
        esc = choose_tier({"text": "메일 요약 초안 써줘"}, health={"freellm:a": "COOLDOWN", "freellm:b": "COOLDOWN"}, env=iso_env)
        check(esc["tier"] == "tier2" and esc["escalated"] is True, "all freellm COOLDOWN → escalate tier2 (got %s)" % esc.get("tier"))
        stay = choose_tier({"text": "메일 요약 초안 써줘"}, health={"freellm:a": "COOLDOWN", "freellm:b": "HEALTHY"}, env=iso_env)
        check(stay["tier"] == "tier1" and stay["escalated"] is False, "one freellm HEALTHY → stay tier1")
        z_esc = choose_tier({"text": "이거 다시 실행해줘", "zero_token": True}, health={"zero_token": "COOLDOWN"}, env=iso_env)
        check(z_esc["tier"] == "tier1" and z_esc["escalated"] is True, "zero route COOLDOWN → escalate tier1")
        sc_health = choose_tier({"text": "메일 요약 초안 써줘"}, health=sc["routes"], env=iso_env)
        check(sc_health["tier"] == "tier1", "scan routes: one freellm healthy → tier1 stays")

        # 벤치 5종 (격리 env · zero_script 부품은 이 폴더에 없어도 안전)
        b5 = bench5(now=tbase, env=iso_env)
        check(b5["total"] == 5 and b5["matched_expect"] == 5, "bench5 matches expected tiers (%s/5)" % b5.get("matched_expect"))
        b5_live = bench5(now=tbase, use_live_health=True, env=iso_env)
        check(b5_live["total"] == 5, "bench5 with live health runs")

        # 상태 파일은 스캔이 읽기만 함(내용 해시 그대로)
        import hashlib
        before = hashlib.sha256((tdp / "state" / "free_llm_circuit.json").read_bytes()).hexdigest()
        scan_route_health(now=tbase, env=iso_env)
        after = hashlib.sha256((tdp / "state" / "free_llm_circuit.json").read_bytes()).hexdigest()
        check(before == after, "scan is read-only (state json byte-identical)")

    # ── 5) rollback bench5 ──
    b5off = bench5(now=tbase, env=_selftest_env(base_env, "0"))
    check(b5off["skipped"] is True and not b5off["results"], "rollback bench5 skipped")

    print("selftest %d/%d PASS" % (total - len(fails), total))
    return 0 if not fails else 2


# ════════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════════
def _print_human_tier(res: Dict[str, Any]) -> None:
    if res.get("rollback"):
        print("롤백: " + res.get("reason", ""))
        return
    print("%s — %s" % (res.get("tier"), res.get("tier_name")))
    print(res.get("reason", ""))
    print("경로: %s · 비용: %s · 점수: %s" % (res.get("route_key"), res.get("cost_class"), res.get("score")))


def _print_human_scan(sc: Dict[str, Any]) -> None:
    if sc.get("skipped"):
        print("롤백(스킵): " + sc.get("reason", ""))
        return
    print("경로 상태 스캔 — %s · COOLDOWN %d · RECHECK %d · HEALTHY %d" % (
        sc.get("generated_at"), sc["counts"].get("COOLDOWN", 0), sc["counts"].get("RECHECK", 0), sc["counts"].get("HEALTHY", 0)))
    print("제외 대상(COOLDOWN):")
    for r in sc.get("routes", []):
        if r.get("verdict") == "COOLDOWN":
            print("  - %s — %s" % (r["route_key"], r.get("reason")))
    print("재검사(RECHECK):")
    for r in sc.get("routes", []):
        if r.get("verdict") == "RECHECK":
            print("  - %s — %s" % (r["route_key"], r.get("reason")))


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="15+18번 난이도 자동 승급 · 실패 경로 기억 (읽기 전용)")
    ap.add_argument("--tier", help="작업 설명 JSON 문자열 또는 @파일")
    ap.add_argument("--tier-text", help="작업 문장 하나로 배정")
    ap.add_argument("--live-health", action="store_true", help="현재 서킷 상태를 읽어 승급에 반영")
    ap.add_argument("--health", help="경로 하나 판정: --health <route_key> --events <json>")
    ap.add_argument("--events", help="이벤트 JSON 파일/문자열")
    ap.add_argument("--now", help="기준 시각(ISO 또는 epoch초)")
    ap.add_argument("--threshold", type=int)
    ap.add_argument("--window-sec", type=float)
    ap.add_argument("--min-samples", type=int)
    ap.add_argument("--fail-rate", type=float)
    ap.add_argument("--cooldown-base", type=float)
    ap.add_argument("--cooldown-max", type=float)
    ap.add_argument("--state", help="서킷 상태(OPEN 등)")
    ap.add_argument("--open-until", help="서킷 열림 종료 시각(epoch/ISO)")
    ap.add_argument("--scan", action="store_true", help="지금 상태 파일 읽기 전용 스캔")
    ap.add_argument("--bench5", action="store_true", help="대표 작업 5종 난이도 배정")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--meta", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return run_selftest()

    if args.meta:
        info = {"name": "difficulty_and_route_memory", "flag": ENV_FLAG, "read_only": True,
                "schema": [SCHEMA_TIER, SCHEMA_HEALTH, SCHEMA_SCAN],
                "reuses": ["zero_script_router.match", "shift_codex_day_router._infer_work_type",
                           "autowake_direct_router.classify_tier", "free_llm_circuit.json",
                           "regression_cases.json"]}
        print(json.dumps(info, ensure_ascii=False, indent=1))
        return 0

    if args.bench5:
        res = bench5(now=args.now, use_live_health=args.live_health)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            if res.get("skipped"):
                print("롤백(스킵): " + res.get("reason", ""))
            else:
                for r in res["results"]:
                    print("[%s] %s → %s (%s) %s" % (r["id"], r["label"], r["tier"], r["score"],
                                                   "OK" if r["expect_ok"] else "기대 " + r["expect_tier"]))
                    print("    " + r["reason"])
                print("기대 일치 %d/%d" % (res["matched_expect"], res["total"]))
        return 0

    if args.scan:
        sc = scan_route_health(now=args.now)
        if args.json:
            print(json.dumps(sc, ensure_ascii=False, indent=1))
        else:
            _print_human_scan(sc)
        return 0

    if args.health:
        raw = args.events
        if raw is None:
            print("--events 가 필요해요", file=sys.stderr)
            return 3
        events: Any = raw
        if raw.startswith("@"):
            try:
                events = json.loads(Path(raw[1:]).read_text(encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                print("이벤트 파일을 못 읽었어요: %s" % exc, file=sys.stderr)
                return 1
        else:
            try:
                events = json.loads(raw)
            except Exception:  # noqa: BLE001
                p = Path(raw)
                if p.is_file():
                    events = json.loads(p.read_text(encoding="utf-8"))
                else:
                    print("이벤트 JSON이 아니에요: %s" % raw[:120], file=sys.stderr)
                    return 1
        if args.now and _parse_ts(args.now) is None:
            print("--now 형식을 읽을 수 없어요: %s" % args.now, file=sys.stderr)
            return 1
        res = check_route_health(
            args.health, events, now=args.now, threshold=args.threshold, window_sec=args.window_sec,
            min_samples=args.min_samples, fail_rate=args.fail_rate,
            cooldown_base_sec=args.cooldown_base, cooldown_max_sec=args.cooldown_max,
            state=args.state, open_until=args.open_until,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("%s — %s (allowed=%s)" % (res["route_key"], res["verdict"], str(res["allowed"]).lower()))
            print(res["reason"])
        return 0

    if args.tier or args.tier_text:
        meta: Dict[str, Any]
        if args.tier_text:
            meta = {"text": args.tier_text}
        else:
            raw = args.tier
            if raw.startswith("@"):
                try:
                    meta = json.loads(Path(raw[1:]).read_text(encoding="utf-8"))
                except Exception as exc:  # noqa: BLE001
                    print("작업 JSON을 못 읽었어요: %s" % exc, file=sys.stderr)
                    return 1
            else:
                try:
                    meta = json.loads(raw)
                except Exception as exc:  # noqa: BLE001
                    print("작업 JSON이 아니에요: %s" % exc, file=sys.stderr)
                    return 1
        if not isinstance(meta, dict):
            print("작업 설명은 JSON 객체여야 해요", file=sys.stderr)
            return 1
        res = choose_tier(meta, now=args.now, use_live_health=args.live_health)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            _print_human_tier(res)
        return 0

    ap.print_help()
    return 3


if __name__ == "__main__":
    sys.exit(main())
