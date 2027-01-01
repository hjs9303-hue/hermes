#!/usr/bin/env python3
"""codex_guard_wrapper.py — Hermes 정식 공용 아스트라(codex exec) 안전 래퍼 (2027-01-01 정식 전환).

기능:
  1. CODEX_ENABLED=0 시 즉시 fallback_free 반환 (1초 롤백).
  2. 2027-01-26 이후 자동 만료 시 즉시 fallback_free 반환 (무손실 이탈).
  3. OPENAI_API_KEY 격리: 자식 프로세스 환경에서 OPENAI_API_KEY를 제거하고 값을 읽거나 출력하지 않음.
  4. 실패·타임아웃·바이너리 미존재 시에도 fallback_free로 안전 이탈.

CLI:
  python3 codex_guard_wrapper.py --status
  python3 codex_guard_wrapper.py --check-env
  python3 codex_guard_wrapper.py --exec "프롬프트"
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

WORKER_ID = "codex_verifier_01"
CODEX_AUTO_ID = "codex_auto"
DEFAULT_EXPIRES_AT = "2099-12-31"  # 정식 공용 추론 자원 전환 (2027-01-01 지우님 승인, 기존 1개월 만료 해제)
DEFAULT_TIMEOUT_SEC = 120
DISABLED_VALUES = {"0", "false", "no", "off"}
ISOLATED_ENV_KEYS = ("OPENAI_API_KEY",)
_HERMES_ROOT = Path(__file__).resolve().parent.parent
if not (_HERMES_ROOT / "state").is_dir():
    _HERMES_ROOT = Path("/home/fred9303/.hermes")
RECEIPT_DIR = _HERMES_ROOT / "state" / "receipts"
# 270101 배선②: CLI 실행 영수증을 기존 통합 원장(logs/llm-usage.jsonl)에 1줄 append 할 목적지(새 파일 아님).
LLM_USAGE_LOG_PATH = _HERMES_ROOT / "logs" / "llm-usage.jsonl"
CODEX_AUTO_LOCK_PATH = Path("/tmp/codex_auto_slot.lock")
CODEX_AUTO_WRITE_ALLOWLIST = (
    Path("/home/fred9303/work_staging/codex_auto"),
    Path("/home/fred9303/work_staging/gemini_2"),
)
# 261226: 실행팀 Codex Auto 3슬롯 분리 — 슬롯마다 계정(CODEX_HOME)·잠금·작업폴더·롤백 ENV를 따로 쓴다.
# codex_auto(1번)는 기존 그대로: ~/.codex(CODEX_HOME 미지정), 기존 잠금·허용목록·CODEX_AUTO_ENABLED.
CODEX_AUTO_SLOT_CONFIG: dict[str, dict[str, Any]] = {
    CODEX_AUTO_ID: {
        "codex_home": None,
        "lock_path": CODEX_AUTO_LOCK_PATH,
        "write_allowlist": CODEX_AUTO_WRITE_ALLOWLIST,
        "enabled_env": "CODEX_AUTO_ENABLED",
        "expires_env": "CODEX_AUTO_EXPIRES_AT",
    },
    "codex_auto_2": {
        "codex_home": "/home/fred9303/.codex_verifier_02",
        "lock_path": Path("/tmp/codex_auto_2_slot.lock"),
        "write_allowlist": (Path("/home/fred9303/work_staging/codex_auto_2"),),
        "enabled_env": "CODEX_AUTO_2_ENABLED",
        "expires_env": "CODEX_AUTO_2_EXPIRES_AT",
    },
    "codex_auto_3": {
        "codex_home": "/home/fred9303/.codex_verifier_03",
        "lock_path": Path("/tmp/codex_auto_3_slot.lock"),
        "write_allowlist": (Path("/home/fred9303/work_staging/codex_auto_3"),),
        "enabled_env": "CODEX_AUTO_3_ENABLED",
        "expires_env": "CODEX_AUTO_3_EXPIRES_AT",
    },
}


def _slot_config(worker_id: str) -> dict[str, Any] | None:
    """codex_auto* 슬롯 설정. 일반 감리 워커(codex_verifier_*)면 None."""
    return CODEX_AUTO_SLOT_CONFIG.get(worker_id)


# ───────────────────────── 270101 CODEX_DYNAMIC_MODEL_V1: 4단 동적 모델 배분(luna→sol→terra→astra) ─────────────────────────
# 지우님 지시(2027-01-01): 단순 작업에 astra(최상위·고비용)를 낭비하지 않도록, 실측 models_cache.json 에
# 실존하는 모델만 골라 난이도(collab_level)와 재시도 횟수(failed_attempts)에 맞춰 --model 을 자동 선택한다.
#   L0~L2(단순·경량·읽기·소수정) → gpt-6-luna · L3(일반 구현·패치·테스트) → gpt-6.2-sol
#   L4(다중 파일·구조) → gpt-6.1-terra · L5 또는 failed_attempts>=2(난제·재시도 승격) → gpt-6.3-astra(미지원 시 gpt-6.2-astra → gpt-6-astra)
#   명시 --model 은 항상 최우선(자동 선택 안 함). 기본 --model "" 일 때만 자동 선택.
#   1초 롤백: CODEX_DYNAMIC_MODEL_V1=0 → 예전처럼 --model 생략(빈 값, Codex CLI 기본값).
DYNAMIC_MODEL_ENV = "CODEX_DYNAMIC_MODEL_V1"
CODEX_TIER_PRIMARY = {"luna": "gpt-6-luna", "sol": "gpt-6.2-sol", "terra": "gpt-6.1-terra", "astra": "gpt-6.3-astra"}
# 각 단의 대표 모델이 캐시에 없을 때만 쓰는 대체 순서(캐시에 실존하는 첫 모델 선택). astra 는 gpt-6.2-astra → gpt-6-astra 순.
CODEX_TIER_CANDIDATES = {
    "luna": ("gpt-6-luna", "gpt-5.6-luna", "gpt-6-sol", "gpt-6.1-sol", "gpt-6.2-sol",
             "gpt-6.1-terra", "gpt-6.3-astra", "gpt-6.2-astra", "gpt-6-astra"),
    "sol": ("gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-sol", "gpt-6.1-terra",
            "gpt-6-luna", "gpt-5.6-luna", "gpt-6.3-astra", "gpt-6.2-astra", "gpt-6-astra"),
    "terra": ("gpt-6.1-terra", "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-sol",
              "gpt-6.3-astra", "gpt-6.2-astra", "gpt-6-astra", "gpt-6-luna", "gpt-5.6-luna"),
    "astra": ("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6-astra", "gpt-6.1-terra",
              "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6-sol", "gpt-6-luna", "gpt-5.6-luna"),
}
CODEX_LEVEL_TIER = {"L0": "luna", "L1": "luna", "L2": "luna", "L3": "sol", "L4": "terra", "L5": "astra"}


def _dynamic_model_enabled() -> bool:
    return os.environ.get(DYNAMIC_MODEL_ENV, "1").strip().lower() not in DISABLED_VALUES


def _codex_models_cache_path(worker_id: str | None = None) -> Path:
    cfg = _slot_config(_resolve_worker_id(worker_id)) if worker_id else None
    if cfg and cfg.get("codex_home"):
        home = Path(str(cfg["codex_home"]))
    else:
        home = Path(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"))
    return home / "models_cache.json"


def _available_codex_models(worker_id: str | None = None, models_cache_path: str | Path | None = None) -> list[str]:
    """models_cache.json 에 실존하는 모델 슬러그 목록. 파일이 없거나 해석 실패면 빈 목록(안전 가드)."""
    try:
        p = Path(models_cache_path) if models_cache_path else _codex_models_cache_path(worker_id)
        data = json.loads(p.read_text(encoding="utf-8"))
        models = data.get("models") if isinstance(data, dict) else data
        out: list[str] = []
        for m in models or []:
            slug = m.get("slug") if isinstance(m, dict) else (m if isinstance(m, str) else None)
            if isinstance(slug, str) and slug.strip():
                out.append(slug.strip())
        return out
    except Exception:
        return []


# 270101 DYNLOOP-WIRE: router_core dyn_loop reasoning_effort -> codex -c model_reasoning_effort.
#   동일 문자열 무조건 전달 금지: models_cache.json 의 모델별 supported_reasoning_levels 로 클램프한다.
#   실측(2027-01-01, 3슬롯 동일): 전 모델 low~xhigh 지원, luna 계열은 ultra/persistent 미지원(max 까지),
#   persistent 는 gpt-6.3-astra 만. python_sql(L0)은 모델 강도가 아니므로 전달하지 않는다.
CODEX_EFFORT_LADDER = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")


def _supported_codex_efforts(model: str, worker_id: str | None = None) -> list[str]:
    """models_cache.json 에서 해당 모델의 supported_reasoning_levels. 없으면 빈 목록."""
    try:
        p = _codex_models_cache_path(worker_id)
        data = json.loads(p.read_text(encoding="utf-8"))
        models = data.get("models") if isinstance(data, dict) else data
        for m in models or []:
            if isinstance(m, dict) and str(m.get("slug") or "").strip() == str(model or "").strip():
                return [str(x.get("effort") if isinstance(x, dict) else x).strip().lower()
                        for x in (m.get("supported_reasoning_levels") or []) if str(x).strip()]
    except Exception:
        pass
    return []


def _clamp_codex_effort(effort: str, model: str, worker_id: str | None = None) -> tuple[str, str]:
    """요청 강도 -> (실제 전달값, 사유). 미지원이면 지원 범위 안에서 한 단계씩 내린다."""
    e = str(effort or "").strip().lower()
    if e not in CODEX_EFFORT_LADDER:
        return "", "not_a_model_effort:%s" % (e or "empty")
    sup = _supported_codex_efforts(model, worker_id) if model else []
    if sup:
        if e in sup:
            return e, "supported"
        for cand in reversed(CODEX_EFFORT_LADDER[:CODEX_EFFORT_LADDER.index(e)]):
            if cand in sup:
                return cand, "clamped:%s->%s(model=%s)" % (e, cand, model)
        return "", "no_supported_effort_below:%s" % e
    # 모델 미정(CLI 기본값)·캐시 없음: 전 모델 공통 구간(low~xhigh)만 전달
    if CODEX_EFFORT_LADDER.index(e) <= CODEX_EFFORT_LADDER.index("xhigh"):
        return e, "common_range_model_unknown"
    return "xhigh", "clamped:%s->xhigh(model_unknown)" % e


def _norm_collab_level(collab_level: Any) -> str:
    """'L3'·'l3'·'3'·3 → 'L3'. 알 수 없으면 빈 문자열."""
    if collab_level is None or isinstance(collab_level, bool):
        return ""
    if isinstance(collab_level, int):
        return f"L{collab_level}" if 0 <= collab_level <= 5 else ""
    s = str(collab_level).strip().upper()
    m = re.match(r"^(?:LV\.?|LEVEL|L)?\s*([0-5])$", s)
    return f"L{m.group(1)}" if m else ""


def _infer_collab_level(prompt: str) -> tuple[str, str]:
    """프롬프트만 있을 때 router_core.decide_collab_level(순수 정규식, 무토큰)로 단계를 추정한다."""
    txt = str(prompt or "").strip()
    if not txt:
        return "", ""
    try:
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        import router_core as _rc  # noqa: PLC0415
        _r = _rc.decide_collab_level(txt[:800]) or {}
        return _norm_collab_level(_r.get("level")), str(_r.get("reason") or "")
    except Exception:
        return "", ""


def _resolve_codex_model_detail(collab_level: Any = None, explicit_model: str = "", failed_attempts: int = 0,
                                worker_id: str | None = None, prompt: str = "",
                                models_cache_path: str | Path | None = None) -> dict[str, Any]:
    """모델 선택 상세. model(실제 --model 값) · model_requested · model_used · model_tier · escalation_reason."""
    ex = str(explicit_model or "").strip()
    if ex:
        return {"model": ex, "model_requested": ex, "model_used": ex, "model_tier": "explicit",
                "escalation_reason": "explicit_model", "collab_level": "", "source": "explicit"}
    if not _dynamic_model_enabled():
        return {"model": "", "model_requested": "", "model_used": "", "model_tier": "off",
                "escalation_reason": f"{DYNAMIC_MODEL_ENV}=0", "collab_level": "", "source": "disabled"}
    try:
        failed = int(failed_attempts or 0)
    except (TypeError, ValueError):
        failed = 0
    lvl = _norm_collab_level(collab_level)
    src = "param" if lvl else ""
    if not lvl and prompt:
        lvl, _lvl_reason = _infer_collab_level(prompt)
        src = "router_core" if lvl else ""
    tier, reason = "", ""
    if failed >= 2:
        tier, reason = "astra", f"failed_attempts={failed}>=2"
    elif lvl in CODEX_LEVEL_TIER:
        tier, reason = CODEX_LEVEL_TIER[lvl], f"collab_level={lvl}"
    if not tier:
        return {"model": "", "model_requested": "", "model_used": "", "model_tier": "",
                "escalation_reason": "collab_level_unavailable_legacy_default", "collab_level": lvl, "source": src or "none"}
    avail = _available_codex_models(worker_id, models_cache_path)
    if not avail:
        return {"model": "", "model_requested": CODEX_TIER_PRIMARY[tier], "model_used": "", "model_tier": tier,
                "escalation_reason": reason + ";models_cache_unavailable", "collab_level": lvl, "source": src or "none"}
    avail_set = set(avail)
    primary = CODEX_TIER_PRIMARY.get(tier, "")
    picked = ""
    for cand in CODEX_TIER_CANDIDATES.get(tier, (primary,)):
        if cand in avail_set:
            picked = cand
            break
    if not picked:
        return {"model": "", "model_requested": primary, "model_used": "", "model_tier": tier,
                "escalation_reason": reason + ";no_cached_model_for_tier", "collab_level": lvl, "source": src or "none"}
    if picked != primary:
        reason = f"{reason};cache_fallback:{primary}->{picked}"
    return {"model": picked, "model_requested": primary, "model_used": picked, "model_tier": tier,
            "escalation_reason": reason, "collab_level": lvl, "source": src or "none"}


def resolve_codex_model(collab_level: Any = None, explicit_model: str = "", failed_attempts: int = 0,
                        worker_id: str | None = None, prompt: str = "",
                        models_cache_path: str | Path | None = None) -> str:
    """4단 동적 모델 배분(luna→sol→terra→astra). --model 에 넣을 모델 문자열을 돌려준다.

    - 명시 모델이 있으면 항상 그 모델(최우선).
    - L0~L2 → gpt-6-luna · L3 → gpt-6.2-sol · L4 → gpt-6.1-terra · L5/failed_attempts>=2 → gpt-6.3-astra.
    - models_cache.json 에 실존하는 모델만 선택(없으면 "" = Codex CLI 기본값).
    - CODEX_DYNAMIC_MODEL_V1=0 이면 예전처럼 ""(자동 선택 안 함).
    """
    return str(_resolve_codex_model_detail(collab_level, explicit_model, failed_attempts,
                                           worker_id=worker_id, prompt=prompt,
                                           models_cache_path=models_cache_path).get("model") or "")


def _is_codex_auto_worker(worker_id: str) -> bool:
    return worker_id in CODEX_AUTO_SLOT_CONFIG


LIMIT_PATTERNS = re.compile(
    r"(429|rate[_\s-]?limit|usage[_\s-]?limit|quota[_\s-]?(exceeded|reached|exhausted|limit)"
    r"|insufficient_quota|too many requests|hit your .*limit|한도\s*(초과|도달))",
    re.I,
)
# 261226 버그 1 수리: 정상 보고서 본문에 '429'·'한도'가 나와도 한도 도달로 오탐하지 않는다.
# 1초 롤백: CODEX_LIMIT_STRICT_V1=0 이면 예전처럼 stdout+stderr 전체에서 LIMIT_PATTERNS 를 찾는다.
LIMIT_STRICT_ENV = "CODEX_LIMIT_STRICT_V1"
LIMIT_ERROR_LINE = re.compile(
    r"^\s*(?:\[?(?:error|fatal)\]?\s*[:\-]|error\s*[:\-]|ERROR\b).*(?:429|rate[_ -]?limit|usage[_ -]?limit|quota|insufficient_quota|too many requests|한도\s*(?:초과|도달))"
    r"|^\s*(?:HTTP\s*)?429\s+Too\s+Many\s+Requests\b"
    r"|RESOURCE_EXHAUSTED",
    re.I | re.M,
)


def _limit_strict_enabled() -> bool:
    return os.environ.get(LIMIT_STRICT_ENV, "1").strip().lower() not in DISABLED_VALUES


def _detect_limit_reached(stdout: str, stderr: str, returncode: int) -> bool:
    """codex exec 결과가 '한도 도달'인지 판정한다.

    - CODEX_LIMIT_STRICT_V1=0 (롤백): 예전처럼 stdout+stderr 전체에서 LIMIT_PATTERNS 를 찾는다.
    - 기본(엄격): returncode==0 이고 정상 stdout 보고서가 있으면 본문 속 429/한도 문구는 무시한다.
      실패(returncode!=0)이거나 stdout 이 비었을 때만 한도 문구를 한도로 본다.
      returncode==0 이어도 stderr 에 명시적 API 오류 줄(ERROR ... 429 등)이 있으면 한도로 본다.
    """
    out = stdout or ""
    err = stderr or ""
    combined = f"{out}\n{err}"
    if not _limit_strict_enabled():
        return bool(LIMIT_PATTERNS.search(combined))
    if returncode == 0 and out.strip():
        return bool(LIMIT_ERROR_LINE.search(err))
    if returncode == 0:
        return bool(LIMIT_PATTERNS.search(err)) or bool(LIMIT_ERROR_LINE.search(err))
    return bool(LIMIT_PATTERNS.search(combined)) or bool(LIMIT_ERROR_LINE.search(combined))
REGISTRY_CANDIDATES = (
    _HERMES_ROOT / "state" / "workers_registry.json",
    _HERMES_ROOT / "registry" / "workers_registry.json",
    Path("/home/fred9303/.hermes/state/workers_registry.json"),
    Path("/home/fred9303/.hermes/registry/workers_registry.json"),
)


def _resolve_worker_id(worker_id: str | None = None) -> str:
    wid = (worker_id or os.environ.get("CODEX_WORKER_ID") or WORKER_ID).strip()
    return wid or WORKER_ID


def _worker_env_names(worker_id: str) -> tuple[str, str]:
    cfg = _slot_config(worker_id)
    if cfg:
        return cfg["enabled_env"], cfg["expires_env"]
    return "CODEX_ENABLED", "CODEX_EXPIRES_AT"


def _parse_expires_at(raw: str | None = None, worker_id: str = WORKER_ID) -> tuple[str, dt.date]:
    _, exp_env = _worker_env_names(worker_id)
    val = (raw or os.environ.get(exp_env) or DEFAULT_EXPIRES_AT).strip()
    try:
        parsed = dt.date.fromisoformat(val)
        return val, parsed
    except ValueError:
        return DEFAULT_EXPIRES_AT, dt.date.fromisoformat(DEFAULT_EXPIRES_AT)


def _is_enabled(worker_id: str = WORKER_ID) -> bool:
    en_env, _ = _worker_env_names(worker_id)
    raw = os.environ.get(en_env, "1").strip().lower()
    return raw not in DISABLED_VALUES


def _build_isolated_env(worker_id: str | None = None) -> dict[str, str]:
    """자식 프로세스용 격리 환경을 만든다. OPENAI_API_KEY는 무조건 제거한다.

    codex_auto_2·codex_auto_3은 자기 계정 폴더(CODEX_HOME)를 지정한다.
    codex_auto(1번)는 기존 그대로 환경을 건드리지 않는다(CODEX_HOME 미지정).
    """
    env = os.environ.copy()
    for key in ISOLATED_ENV_KEYS:
        env.pop(key, None)
    if Path("/home/fred9303/.codex").is_dir():
        env["HOME"] = "/home/fred9303"
    cfg = _slot_config(_resolve_worker_id(worker_id)) if worker_id else None
    if cfg and cfg.get("codex_home"):
        env["CODEX_HOME"] = str(cfg["codex_home"])
    return env


def _is_allowed_workspace_write(cwd: str | None, worker_id: str = CODEX_AUTO_ID) -> bool:
    if not cwd:
        return False
    try:
        resolved = Path(cwd).resolve()
    except Exception:
        return False
    _cfg = _slot_config(worker_id)
    _allowlist = tuple(_cfg["write_allowlist"]) if _cfg else CODEX_AUTO_WRITE_ALLOWLIST
    for allowed in _allowlist:
        try:
            a_res = allowed.resolve()
            if resolved == a_res or a_res in resolved.parents:
                return True
        except Exception:
            continue
    return False


def _registry_info(worker_id: str = WORKER_ID) -> dict[str, Any]:
    for path in REGISTRY_CANDIDATES:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        workers = data.get("workers") or {}
        if worker_id in workers:
            entry = workers[worker_id]
            return {
                "registered": True,
                "path": str(path),
                "team": entry.get("team", ""),
                "status": entry.get("status", "unknown"),
                "expires_at": entry.get("expires_at"),
                "dormant": bool(entry.get("dormant", False)),
            }
    return {"registered": False, "path": None}


def evaluate_guard(today: dt.date | None = None, worker_id: str | None = None) -> dict[str, Any]:
    """현재 가드 상태(활성/롤백/만료)를 평가해 공통 응답 딕셔너리를 반환한다."""
    wid = _resolve_worker_id(worker_id)
    en_env, _ = _worker_env_names(wid)
    now_date = today or dt.date.today()
    expires_str, expires_date = _parse_expires_at(worker_id=wid)
    days_remaining = (expires_date - now_date).days
    enabled = _is_enabled(wid)
    expired = now_date > expires_date
    _is_auto = _is_codex_auto_worker(wid)
    disabled_action = "disabled_stop" if _is_auto else "fallback_free"
    expired_action = "expired_stop" if _is_auto else "fallback_free"

    if not enabled:
        return {
            "ok": True,
            "worker_id": wid,
            "enabled": False,
            "expired": expired,
            "expires_at": expires_str,
            "days_remaining": days_remaining,
            "action": disabled_action,
            "reason": f"{en_env}=0",
            "api_key_isolated": True,
            "paid_fallback": False,
        }

    if expired:
        return {
            "ok": True,
            "worker_id": wid,
            "enabled": False,
            "expired": True,
            "expires_at": expires_str,
            "days_remaining": days_remaining,
            "action": expired_action,
            "reason": f"expired_after_{expires_str}",
            "api_key_isolated": True,
            "paid_fallback": False,
        }

    return {
        "ok": True,
        "worker_id": wid,
        "enabled": True,
        "expired": False,
        "expires_at": expires_str,
        "days_remaining": days_remaining,
        "action": "ready",
        "reason": "temporary_active",
        "api_key_isolated": True,
        "paid_fallback": False,
    }


def check_env_isolation(worker_id: str | None = None) -> dict[str, Any]:
    """실제 서브프로세스에서 OPENAI_API_KEY가 격리(제거)되는지 검증한다."""
    wid = _resolve_worker_id(worker_id)
    env = _build_isolated_env(wid)
    proc = subprocess.run(
        [sys.executable, "-c", "import os; print('OPENAI_API_KEY' in os.environ)"],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    leaked = proc.stdout.strip().lower() == "true"
    return {
        "ok": proc.returncode == 0 and not leaked,
        "worker_id": wid,
        "openai_api_key_present_in_child": leaked,
        "api_key_isolated": not leaked,
        "paid_fallback": False,
    }


def _collect_rollout_telemetry(worker_id: str, started_epoch: float, sessions_root: Path | None = None) -> dict[str, Any]:
    """270101 Task3: Codex 0.180.0 rollout JSONL 에서 토큰·한도(%) 실측을 읽어 영수증에 연결한다.
    미확인 시 가짜 0을 채우지 않고 source_state='UNKNOWN'으로 표기. 롤백: CODEX_ROLLOUT_RECEIPT_V1=0
    270101 할당량 원장: model·measured_at(rollout 기록 시각)·plan_type 도 꺼내 계정별 실측으로 남긴다.
    이번 실행의 새 rollout 이 없으면 같은 계정의 가장 최근 rollout 로 폴백하되 from_this_run=False 로
    표시하고 measured_at 은 그 기록의 실제 시각을 쓴다(오래된 값을 새 값으로 위장하지 않는다)."""
    if os.environ.get("CODEX_ROLLOUT_RECEIPT_V1", "1").strip().lower() in DISABLED_VALUES:
        return {"enabled": False, "source_state": "DISABLED"}
    if sessions_root is None:
        cfg = _slot_config(worker_id)
        codex_home = Path(cfg["codex_home"]) if (cfg and cfg.get("codex_home")) else Path(os.environ.get("CODEX_HOME") or "/home/fred9303/.codex")
        sessions_root = codex_home / "sessions"
    if not sessions_root.is_dir():
        return {"enabled": True, "source_state": "UNKNOWN", "reason": "sessions_dir_missing"}
    cands: list[tuple[float, Path]] = []
    try:
        for p in sessions_root.rglob("rollout-*.jsonl"):
            try:
                cands.append((p.stat().st_mtime, p))
            except OSError:
                continue
    except OSError:
        return {"enabled": True, "source_state": "UNKNOWN", "reason": "sessions_scan_error"}
    if not cands:
        return {"enabled": True, "source_state": "UNKNOWN", "reason": "no_matching_rollout"}
    cands.sort(key=lambda x: x[0], reverse=True)
    target_mtime, target = cands[0]
    from_this_run = target_mtime >= started_epoch - 5.0
    info_obj: dict[str, Any] | None = None
    rl_obj: dict[str, Any] | None = None
    model_name: str | None = None
    rl_measured_at: str | None = None
    try:
        for raw_ln in target.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not raw_ln.strip() or ("token" not in raw_ln and "rate_limits" not in raw_ln and "model" not in raw_ln):
                continue
            try:
                rec = json.loads(raw_ln)
            except Exception:
                continue
            if not isinstance(rec, dict):
                continue
            payload = rec.get("payload") if isinstance(rec.get("payload"), dict) else rec
            if not model_name and isinstance(payload.get("model"), str) and payload.get("model"):
                model_name = payload.get("model")
            ts_set = payload.get("thread_settings") if isinstance(payload.get("thread_settings"), dict) else None
            if not model_name and ts_set and isinstance(ts_set.get("model"), str) and ts_set.get("model"):
                model_name = ts_set.get("model")
            if not model_name:
                st_ws = payload.get("state") if isinstance(payload.get("state"), dict) else None
                cm = st_ws.get("collaboration_mode") if st_ws and isinstance(st_ws.get("collaboration_mode"), dict) else None
                if cm and isinstance(cm.get("model"), str) and cm.get("model"):
                    model_name = cm.get("model")
            cand_info = payload.get("info") if isinstance(payload.get("info"), dict) else None
            if cand_info and isinstance(cand_info.get("total_token_usage"), dict):
                info_obj = cand_info["total_token_usage"]
            elif cand_info and "input_tokens" in cand_info:
                info_obj = cand_info
            elif "input_tokens" in payload:
                info_obj = payload
            if isinstance(payload.get("rate_limits"), dict):
                rl_obj = payload["rate_limits"]
                rl_measured_at = rec.get("timestamp") if isinstance(rec.get("timestamp"), str) else None
            elif isinstance(rec.get("rate_limits"), dict):
                rl_obj = rec["rate_limits"]
                rl_measured_at = rec.get("timestamp") if isinstance(rec.get("timestamp"), str) else None
    except OSError:
        return {"enabled": True, "source_state": "UNKNOWN", "reason": "rollout_read_error"}
    out: dict[str, Any] = {
        "enabled": True,
        "rollout_file": target.name,
        "from_this_run": bool(from_this_run),
        "rollout_age_sec": round(max(0.0, time.time() - target_mtime), 1),
        "source_state": "EXACT" if (info_obj and from_this_run) else "UNKNOWN",
        "token_usage_state": "EXACT" if info_obj else "UNKNOWN",
        "rate_limits_state": "EXACT" if rl_obj else "UNKNOWN",
        "measured_at": rl_measured_at,
        "model": model_name,
    }
    if info_obj:
        in_tok = info_obj.get("input_tokens")
        cached_tok = info_obj.get("cached_input_tokens")
        out_tok = info_obj.get("output_tokens")
        reason_tok = info_obj.get("reasoning_output_tokens")
        tot_tok = info_obj.get("total_tokens")
        uncached_tok = (in_tok - cached_tok) if (isinstance(in_tok, int) and isinstance(cached_tok, int)) else None
        out["token_usage"] = {
            "input_tokens": in_tok,
            "cached_input_tokens": cached_tok,
            "uncached_input_tokens": uncached_tok,
            "output_tokens": out_tok,
            "reasoning_output_tokens": reason_tok,
            "total_tokens": tot_tok,
            "cache_included_in_input": True,
            "reasoning_included_in_output": True,
        }
    if rl_obj:
        pri = rl_obj.get("primary") if isinstance(rl_obj.get("primary"), dict) else {}
        sec = rl_obj.get("secondary") if isinstance(rl_obj.get("secondary"), dict) else {}
        out["rate_limits"] = {
            "primary_5h_used_percent": pri.get("used_percent"),
            "primary_window_minutes": pri.get("window_minutes"),
            "primary_resets_at": pri.get("resets_at"),
            "secondary_7d_used_percent": sec.get("used_percent"),
            "secondary_window_minutes": sec.get("window_minutes"),
            "secondary_resets_at": sec.get("resets_at"),
            "plan_type": rl_obj.get("plan_type"),
            "limit_id": rl_obj.get("limit_id"),
        }
    return out


# ───────────────────────── 할당량 원장 (270101 QUOTA_LEDGER_V1) ─────────────────────────
# state/receipts/quota_ledger_latest.json 하나에 계정별 5h/7d 한도 실측을 모은다(새 DB·새 파일 최소 1개).
#   - 계정 항목 키: worker_id (codex_auto / codex_auto_2 / codex_auto_3 …)
#   - pool_id: 실제 OpenAI 계정(account_id) 단위 — 계정마다 창(resets_at)이 따로 돌아 잔여 합산 금지
#   - 토큰 집계: cached ⊂ input, reasoning ⊂ output, total = input + output (이중 계산 없음)
QUOTA_LEDGER_SCHEMA = "quota_ledger_v1"
QUOTA_STALE_SEC = 1800.0
QUOTA_TOKEN_ACCOUNTING = {
    "cached_input_tokens_included_in_input_tokens": True,
    "reasoning_output_tokens_included_in_output_tokens": True,
    "total_tokens_equals": "input_tokens + output_tokens",
    "verified_on_rollouts": "2744/2744 rows (2027-01-01 N100 실측): total==input+output, reasoning<=output",
    "note": "이중 계산 없음 — cached 는 input 안에, reasoning 은 output 안에 포함",
}


def _quota_ledger_path() -> Path:
    return RECEIPT_DIR / "quota_ledger_latest.json"


def _q_iso_utc(epoch: Any) -> str | None:
    try:
        return dt.datetime.fromtimestamp(float(epoch), tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def _account_identity(worker_id: str) -> dict[str, Any]:
    """슬롯의 실제 계정 신원(auth.json). 토큰 값은 절대 꺼내지 않고 계정 식별자(이메일·조직·계정ID)만 읽는다."""
    cfg = _slot_config(worker_id)
    home = Path(cfg["codex_home"]) if (cfg and cfg.get("codex_home")) else Path(os.environ.get("CODEX_HOME") or "/home/fred9303/.codex")
    out: dict[str, Any] = {"account": worker_id, "account_home": str(home)}
    try:
        auth = json.loads((home / "auth.json").read_text(encoding="utf-8"))
        toks = auth.get("tokens") if isinstance(auth.get("tokens"), dict) else {}
        aid = str(toks.get("account_id") or "").strip()
        if aid:
            out["account_id"] = aid
            out["account_ref"] = aid[:8]
        idt = toks.get("id_token")
        if isinstance(idt, str) and idt.count(".") >= 2:
            seg = idt.split(".")[1]
            seg += "=" * (-len(seg) % 4)
            claims = json.loads(base64.urlsafe_b64decode(seg).decode("utf-8", "ignore"))
            if claims.get("email"):
                out["account_email"] = claims.get("email")
            oa = claims.get("https://api.openai.com/auth") if isinstance(claims.get("https://api.openai.com/auth"), dict) else {}
            orgs = oa.get("organizations") if isinstance(oa.get("organizations"), list) else []
            if orgs and isinstance(orgs[0], dict):
                out["org_id"] = orgs[0].get("id")
                out["org_title"] = orgs[0].get("title")
    except Exception:
        pass
    return out


def _quota_rc() -> Any:
    """router_core 공용 부품 지연 import(270101 중복 90줄 제거) — 같은 scripts 폴더의 router_core."""
    _sd = os.path.dirname(os.path.abspath(__file__))
    if _sd not in sys.path:
        sys.path.insert(0, _sd)
    import router_core as _rc  # noqa: PLC0415
    return _rc


def _quota_state_of(entry: dict[str, Any], now: float | None = None) -> str:
    """measured / stale / unknown — router_core.quota_account_state 판정 재사용(30분 기준, 중복 제거)."""
    return str(_quota_rc().quota_account_state(entry, now=now).get("state") or "unknown")


def _quota_snapshot(worker_id: str, model: str, telemetry: dict[str, Any], finished_at: str) -> dict[str, Any]:
    """codex 실행 1회의 할당량 실측 스냅샷(통합 스키마 quota_ledger_v1 항목). 미측정은 0 이 아니라 None."""
    ident = _account_identity(worker_id)
    tel = telemetry if isinstance(telemetry, dict) else {}
    rl = tel.get("rate_limits") if isinstance(tel.get("rate_limits"), dict) else {}
    tu = tel.get("token_usage") if isinstance(tel.get("token_usage"), dict) else None
    if tu is None and any(tel.get(k) is not None for k in ("input_tokens", "output_tokens")):
        _in = tel.get("input_tokens")
        _cached = tel.get("cached_input_tokens")
        _out = tel.get("output_tokens")
        tu = {
            "input_tokens": _in, "cached_input_tokens": _cached,
            "uncached_input_tokens": (max(0, int(_in) - int(_cached)) if isinstance(_in, int) and isinstance(_cached, int) else None),
            "output_tokens": _out, "reasoning_output_tokens": tel.get("reasoning_output_tokens"),
            "total_tokens": (int(_in) + int(_out) if isinstance(_in, int) and isinstance(_out, int) else None),
            "cache_included_in_input": True, "reasoning_included_in_output": True,
        }
    if isinstance(tu, dict):
        tu = dict(tu)
        tu.setdefault("cache_included_in_input", True)
        tu.setdefault("reasoning_included_in_output", True)
    p5 = rl.get("primary_5h_used_percent")
    r7 = rl.get("secondary_7d_used_percent")
    r5_ep = rl.get("primary_resets_at")
    r7_ep = rl.get("secondary_resets_at")
    model_v = model or tel.get("model") or None
    aid = str(ident.get("account_id") or "").strip()
    measured = tel.get("measured_at") or finished_at
    snap: dict[str, Any] = {
        "account": worker_id,
        "provider": "codex",
        "model": model_v,
        "account_ref": ident.get("account_ref"),
        "account_id": aid or None,
        "account_email": ident.get("account_email"),
        "org_id": ident.get("org_id"),
        "home": ident.get("account_home"),
        "plan_type": rl.get("plan_type"),
        "pool_id": "codex:" + (aid or worker_id),
        "pool_basis": "OpenAI 계정(account_id/org) 단위 — 계정마다 5h/7d 창(resets_at)이 따로 돌아 잔여 합산 금지",
        "token_usage": tu,
        "token_usage_accounting": QUOTA_TOKEN_ACCOUNTING,
        "primary_5h_used_percent": p5,
        "primary_5h_resets_at": (_q_iso_utc(r5_ep) if r5_ep is not None else None),
        "primary_5h_resets_at_epoch": (int(r5_ep) if isinstance(r5_ep, (int, float)) and not isinstance(r5_ep, bool) else None),
        "secondary_7d_used_percent": r7,
        "secondary_7d_resets_at": (_q_iso_utc(r7_ep) if r7_ep is not None else None),
        "secondary_7d_resets_at_epoch": (int(r7_ep) if isinstance(r7_ep, (int, float)) and not isinstance(r7_ep, bool) else None),
        "measured_at": measured,
        "source": "codex_rollout" if rl else "codex_stdout_telemetry",
        "source_state": "EXACT" if rl else "UNKNOWN",
        "unknown_reason": (None if rl else str(tel.get("rate_limits_note") or tel.get("reason") or "no_rate_limits")),
        "run_finished_at": finished_at,
    }
    snap["state"] = _quota_state_of(snap)
    return snap


def _quota_rebuild_pools(ledger: dict[str, Any]) -> dict[str, Any]:
    """같은 pool_id 를 하나의 풀로 묶는다(잔여 합산 금지·대표 1개) — router_core._quota_rebuild_pools 재사용."""
    return _quota_rc()._quota_rebuild_pools(ledger)


def _quota_ledger_merge(entries: dict[str, Any]) -> dict[str, Any]:
    """state/receipts/quota_ledger_latest.json 에 계정 항목을 원자적으로 합친다(fail-open).
    router_core._quota_write_merge 재사용(receipts 폴더 flock 직렬화·원자적 교체 동일). 새 DB·새 잠금파일 0."""
    res = _quota_rc()._quota_write_merge(entries, path=str(_quota_ledger_path()))
    res.setdefault("accounts", 0)
    return res


def _write_receipt(payload: dict[str, Any], ticket_id: str = "", receipt_out: str = "") -> str | None:
    try:
        RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
        last_path = RECEIPT_DIR / f"{payload.get('worker_id', CODEX_AUTO_ID)}_last.json"
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        last_path.write_text(text, encoding="utf-8")
        if ticket_id:
            safe_tid = re.sub(r"[^A-Za-z0-9_.-]+", "_", ticket_id)
            (RECEIPT_DIR / f"{payload.get('worker_id', CODEX_AUTO_ID)}_{safe_tid}.json").write_text(text, encoding="utf-8")
        if receipt_out:
            rp = Path(receipt_out)
            rp.parent.mkdir(parents=True, exist_ok=True)
            rp.write_text(text, encoding="utf-8")
        return str(last_path)
    except Exception:
        return None


# ───────────────────────── 270101 배선②: CLI 실행 영수증 → llm-usage.jsonl ─────────────────────────
# codex exec 종료 시 토큰 실측(token_usage)이 있으면 기존 통합 원장 logs/llm-usage.jsonl 에 표준 1줄을 append 한다.
#   - fail-open: 어떤 오류도 실행 결과를 막지 않는다(반환은 성공 여부 bool).
#   - 시크릿·프롬프트 원문 0: 숫자·모델명·worker_id·ticket_id 만 남긴다(stderr·프롬프트·키 없음).
#   - 중복 0: 실행 식별자 run_ref(worker_id|started_at)를 꼬리에서 확인해 이미 있으면 다시 쓰지 않는다.
#   - 이번 실행 토큰이 아닌 값(오래된 rollout 폴백: from_this_run=False·source_state UNKNOWN)은 쓰지 않는다.
#   - 1초 롤백: CODEX_LLM_USAGE_APPEND_V1=0 → 아무것도 쓰지 않는다.
LLM_USAGE_APPEND_FLAG = "CODEX_LLM_USAGE_APPEND_V1"


def _llm_usage_append(worker_id: str, model_name: str, telemetry: dict[str, Any], ticket_id: str = "",
                      started_at: str = "", ok: bool = True,
                      model_requested: str = "", model_used: str = "", model_tier: str = "",
                      escalation_reason: str = "", reasoning_effort_requested: str = "",
                      reasoning_effort_applied: str = "", collab_level: str = "",
                      multi_verify: bool = False, retry_strategy: str = "") -> bool:
    """codex exec 1회 실행의 토큰 실측을 통합 원장(llm-usage.jsonl)에 1줄 남긴다(fail-open)."""
    try:
        if os.environ.get(LLM_USAGE_APPEND_FLAG, "1").strip().lower() in DISABLED_VALUES:
            return False
        tel = telemetry if isinstance(telemetry, dict) else {}
        if not (tel.get("source_state") in ("EXACT", "OK") or tel.get("from_this_run") is True):
            return False
        tu = tel.get("token_usage") if isinstance(tel.get("token_usage"), dict) else None
        if not isinstance(tu, dict) and any(isinstance(tel.get(k), int) for k in ("input_tokens", "output_tokens")):
            tu = {"input_tokens": tel.get("input_tokens"), "cached_input_tokens": tel.get("cached_input_tokens"),
                  "output_tokens": tel.get("output_tokens"),
                  "reasoning_output_tokens": tel.get("reasoning_output_tokens")}
        if not isinstance(tu, dict):
            return False
        _in, _cached = tu.get("input_tokens"), tu.get("cached_input_tokens")
        _out, _reason = tu.get("output_tokens"), tu.get("reasoning_output_tokens")
        _nums = [x for x in (_in, _out) if isinstance(x, int) and not isinstance(x, bool)]
        if not _nums or max(_nums) <= 0:
            return False
        run_ref = hashlib.sha1(("%s|%s" % (worker_id or "", started_at or "")).encode("utf-8")).hexdigest()[:16]
        try:
            if LLM_USAGE_LOG_PATH.is_file():
                with open(LLM_USAGE_LOG_PATH, "rb") as fh:
                    fh.seek(0, os.SEEK_END)
                    _sz = fh.tell()
                    fh.seek(max(0, _sz - 262144))
                    if run_ref in fh.read().decode("utf-8", "ignore"):
                        return False
        except Exception:
            pass
        rec = {
            "ts": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
            "source": "codex_cli", "provider": "codex",
            "model": str(model_name or tel.get("model") or "").strip()[:120],
            "model_requested": str(model_requested or model_name or tel.get("model") or "").strip()[:120],
            "model_used": str(model_used or model_name or tel.get("model") or "").strip()[:120],
            "model_tier": str(model_tier or "").strip()[:20],
            "escalation_reason": str(escalation_reason or "").strip()[:160],
            "reasoning_effort_requested": str(reasoning_effort_requested or "").strip()[:20],
            "reasoning_effort_applied": str(reasoning_effort_applied or "").strip()[:20],
            "router_collab_level": str(collab_level or "").strip()[:8],
            "multi_verify": bool(multi_verify),
            "retry_strategy": str(retry_strategy or "").strip()[:40],
            "worker_id": str(worker_id or "")[:80],
            "in": _in if isinstance(_in, int) else 0, "out": _out if isinstance(_out, int) else 0,
            "cached": _cached if isinstance(_cached, int) else 0,
            "input_tokens": _in, "cached_input_tokens": _cached,
            "output_tokens": _out, "reasoning_output_tokens": _reason,
            "ticket_id": str(ticket_id or "")[:80],
            "agent": "codex_guard_wrapper.py", "usage_state": "MEASURED", "ok": bool(ok),
            "token_usage_state": str(tel.get("token_usage_state") or ("EXACT" if tel.get("source_state") in ("EXACT", "OK") else "UNKNOWN"))[:20],
            "from_this_run": bool(tel.get("from_this_run") or tel.get("source_state") in ("EXACT", "OK")), "run_ref": run_ref,
            "started_at": str(started_at or "")[:40],
        }
        LLM_USAGE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LLM_USAGE_LOG_PATH, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


# 270101-P0-CODEX-CTX-DIET: 누적 입력의 본체는 프롬프트(평균 3.5k자)가 아니라
# 긴 세션에서 매 턴 전체 히스토리를 재전송하는 구조다(2027-01-01 실측 37세션
# 누적 1,362만, 상위 7세션이 78.9%, 턴당 증가 중앙값 1,707토큰).
# 그래서 (1) 프롬프트 안 중복 문단 제거 (2) 도구 출력·턴 수 규율을 짧게 붙인다.
# 롤백: CODEX_CTX_DIET_V1=0
_CTX_DIET_SUFFIX = (
    "\n[문맥 규율] 도구 호출은 한 번에 묶어 스크립트 1개로 실행하고, "
    "파일·로그 전체 출력 금지(개수·grep·head 좁은 조회 먼저), "
    "필요한 조각만 읽고, 도구 턴 8회 이내를 목표로 한다."
)

def _diet_prompt(prompt: str) -> tuple[str, dict[str, Any]]:
    before = len(prompt or "")
    info: dict[str, Any] = {"ctx_diet_applied": False, "prompt_chars_before": before,
                            "prompt_chars_after": before, "deduped_chars": 0}
    if os.environ.get("CODEX_CTX_DIET_V1", "1").strip() == "0":
        return prompt, info
    seen: set[str] = set()
    kept: list[str] = []
    deduped = 0
    for para in (prompt or "").split("\n\n"):
        key = para.strip()
        if len(key) >= 200 and key in seen:
            deduped += len(para) + 2
            continue
        if len(key) >= 200:
            seen.add(key)
        kept.append(para)
    out = "\n\n".join(kept)
    if "[문맥 규율]" not in out:
        out = out.rstrip() + "\n" + _CTX_DIET_SUFFIX.strip()
    info.update(ctx_diet_applied=True, prompt_chars_after=len(out), deduped_chars=deduped)
    return out, info


def run_codex_exec(
    prompt: str,
    sandbox: str = "read-only",
    model: str = "",
    reasoning_effort: str = "",
    cwd: str | None = None,
    timeout: int = DEFAULT_TIMEOUT_SEC,
    worker_id: str | None = None,
    ticket_id: str = "",
    lease_token: str = "",
    receipt_out: str = "",
    collab_level: str | None = None,
    failed_attempts: int = 0,
    multi_verify: bool = False,
    retry_strategy: str = "",
    assignment_worker: str = "",
) -> dict[str, Any]:
    """codex exec를 가드 조건 아래 실행한다. 비활성·만료·오류·한도 시 paid fallback 없이 안전 이탈.

    270101 CODEX_DYNAMIC_MODEL_V1: model(명시) 이 빈 값이면 collab_level(없으면 프롬프트로 추정)과
    failed_attempts 로 4단 모델(luna→sol→terra→astra)을 자동 선택한다.
    """
    wid = _resolve_worker_id(worker_id)
    guard = evaluate_guard(worker_id=wid)
    if guard["action"] != "ready":
        return {**guard, "ok": False, "limit_reached": False}
    prompt, _diet = _diet_prompt(prompt)

    _md = _resolve_codex_model_detail(collab_level, model, failed_attempts, worker_id=wid, prompt=prompt)
    _model = str(_md.get("model") or "")
    _eff_req = str(reasoning_effort or "").strip().lower()
    _eff_applied, _eff_reason = _clamp_codex_effort(_eff_req, _model, wid)
    _mfields = {
        "model_requested": _md.get("model_requested", ""),
        "model_used": _model,
        "model_tier": _md.get("model_tier", ""),
        "escalation_reason": _md.get("escalation_reason", ""),
        "reasoning_effort_requested": _eff_req,
        "reasoning_effort_applied": _eff_applied,
        "effort_clamp_reason": _eff_reason,
        "router_collab_level": str(_md.get("collab_level") or collab_level or ""),
        "multi_verify": bool(multi_verify),
        "retry_strategy": str(retry_strategy or "")[:40],
        "assignment_worker": str(assignment_worker or "")[:80],
        "assignment_match": (str(assignment_worker or "") == wid) if assignment_worker else None,
        **_diet,
    }

    is_auto = _is_codex_auto_worker(wid)
    slot_cfg = _slot_config(wid) if is_auto else None
    if is_auto:
        if sandbox == "danger-full-access":
            return {
                **guard,
                "ok": False,
                "action": "sandbox_blocked",
                "reason": f"danger_full_access_forbidden_for_{wid}",
                "limit_reached": False,
            }
        if sandbox == "workspace-write" and not _is_allowed_workspace_write(cwd, wid):
            return {
                **guard,
                "ok": False,
                "action": "sandbox_blocked",
                "reason": "workspace_write_outside_allowlist",
                "limit_reached": False,
            }

    codex_bin = shutil.which("codex") or (
        "/home/fred9303/.local/lib/node/bin/codex"
        if Path("/home/fred9303/.local/lib/node/bin/codex").is_file()
        else None
    )
    if not codex_bin:
        return {
            **guard,
            "ok": False,
            "action": "fallback_free" if not is_auto else "binary_missing",
            "reason": "codex_binary_not_found",
            "limit_reached": False,
        }

    lock_f = None
    if is_auto:
        lock_path = slot_cfg["lock_path"]
        lock_f = open(lock_path, "w", encoding="utf-8")
        try:
            fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock_f.close()
            return {
                **guard,
                "ok": False,
                "action": "slot_busy",
                "reason": "slot_busy_1_concurrent",
                "lock_path": str(lock_path),
                "limit_reached": False,
            }

    started_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    started_epoch = time.time()
    t0 = time.monotonic()
    try:
        cmd = [codex_bin, "exec", "--skip-git-repo-check", "--json", "--sandbox", sandbox]
        if _model:
            cmd.extend(["--model", _model])
        if _eff_applied:  # 270101 DYNLOOP-WIRE: 모델별 지원 강도로 클램프된 값만 전달
            cmd.extend(["-c", f'model_reasoning_effort="{_eff_applied}"'])
        cmd.append(prompt)

        try:
            proc = subprocess.run(
                cmd,
                env=_build_isolated_env(wid),
                cwd=cwd or None,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            res = {
                **guard,
                "ok": False,
                "action": "fallback_free" if not is_auto else "timeout",
                "reason": f"timeout_{timeout}s",
                "limit_reached": False,
            }
            if is_auto:
                _write_receipt({**res, "ticket_id": ticket_id, "lease_token": lease_token, "sandbox": sandbox,
                                "cwd": cwd or "", "started_at": started_at,
                                "finished_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                                "duration_sec": round(time.monotonic() - t0, 2)}, ticket_id, receipt_out)
            return res
        except OSError as exc:
            return {
                **guard,
                "ok": False,
                "action": "fallback_free" if not is_auto else "os_error",
                "reason": f"os_error:{type(exc).__name__}",
                "limit_reached": False,
            }

        is_limit = _detect_limit_reached(proc.stdout or "", proc.stderr or "", proc.returncode)
        finished_at = dt.datetime.now().astimezone().isoformat(timespec="seconds")
        duration_sec = round(time.monotonic() - t0, 2)
        _msgs_all = []
        for _ln0 in (proc.stdout or "").splitlines():
            _ls0 = _ln0.strip()
            if _ls0.startswith("{"):
                try:
                    _ev0 = json.loads(_ls0)
                    if _ev0.get("type") == "item.completed" and isinstance(_ev0.get("item"), dict):
                        _it0 = _ev0["item"]
                        if _it0.get("type") == "agent_message" and _it0.get("text"):
                            _msgs_all.append(str(_it0["text"]))
                except Exception:
                    pass
        _out_text = "\n".join(_msgs_all) if _msgs_all else (proc.stdout or "")
        telemetry = _collect_rollout_telemetry(wid, started_epoch)
        _rollout_has_this_run_usage = bool(telemetry.get("from_this_run")) and telemetry.get("token_usage_state") == "EXACT"
        if not _rollout_has_this_run_usage:
            _u = None
            _msgs = []
            for _ln in (proc.stdout or "").splitlines():
                _ls = _ln.strip()
                if not _ls.startswith("{"):
                    continue
                try:
                    _ev = json.loads(_ls)
                except Exception:
                    continue
                if _ev.get("type") == "turn.completed" and isinstance(_ev.get("usage"), dict):
                    _u = _ev["usage"]
                elif _ev.get("type") == "item.completed" and isinstance(_ev.get("item"), dict):
                    _it = _ev["item"]
                    if _it.get("type") == "agent_message" and _it.get("text"):
                        _msgs.append(str(_it["text"]))
            if _u is not None:
                _inp = int(_u.get("input_tokens") or 0)
                _cached = int(_u.get("cached_input_tokens") or 0)
                _outp = int(_u.get("output_tokens") or 0)
                _rl_keep = telemetry.get("rate_limits") if isinstance(telemetry.get("rate_limits"), dict) else None
                telemetry = {
                    "enabled": True,
                    "source_state": "OK",
                    "source": "stdout_json_ephemeral",
                    "input_tokens": _inp,
                    "cached_input_tokens": _cached,
                    "uncached_input_tokens": max(0, _inp - _cached),
                    "output_tokens": _outp,
                    "reasoning_output_tokens": int(_u.get("reasoning_output_tokens") or 0),
                    "token_usage": {
                        "input_tokens": _inp, "cached_input_tokens": _cached,
                        "uncached_input_tokens": max(0, _inp - _cached),
                        "output_tokens": _outp,
                        "reasoning_output_tokens": int(_u.get("reasoning_output_tokens") or 0),
                        "total_tokens": _inp + _outp,
                        "cache_included_in_input": True, "reasoning_included_in_output": True,
                    },
                    "rate_limits": _rl_keep,
                    "rate_limits_note": None if _rl_keep else "ephemeral_json_no_rate_limits",
                    "rate_limits_state": "EXACT" if _rl_keep else "UNKNOWN",
                    "measured_at": telemetry.get("measured_at"),
                    "model": telemetry.get("model"),
                    "rollout_file": telemetry.get("rollout_file"),
                    "from_this_run": telemetry.get("from_this_run"),
                }
                _out_text = "\n".join(_msgs) if _msgs else (proc.stdout or "")

        if proc.returncode != 0 or is_limit:
            action = "limit_waiting" if is_limit else ("fallback_free" if not is_auto else "exec_failed")
            reason = "limit_waiting" if is_limit else f"codex_exit_{proc.returncode}"
            res = {
                **guard,
                **_mfields,
                "ok": False,
                "action": action,
                "reason": reason,
                "limit_reached": is_limit,
                "returncode": proc.returncode,
                "stderr_tail": (proc.stderr or "")[-400:],
            }
            _qsnap = _quota_snapshot(wid, _model, telemetry, finished_at)
            _qled = _quota_ledger_merge({wid: _qsnap})
            _llm_usage_append(wid, (_qsnap.get("model") or _model), telemetry, ticket_id, started_at, ok=False,
                              model_requested=_mfields["model_requested"],
                              model_used=(_qsnap.get("model") or _mfields["model_used"]),
                              model_tier=_mfields["model_tier"],
                              escalation_reason=_mfields["escalation_reason"],
                              reasoning_effort_requested=_mfields["reasoning_effort_requested"],
                              reasoning_effort_applied=_mfields["reasoning_effort_applied"],
                              collab_level=_mfields["router_collab_level"],
                              multi_verify=_mfields["multi_verify"],
                              retry_strategy=_mfields["retry_strategy"])  # 270101 배선② + CODEX_DYNAMIC_MODEL_V1 + DYNLOOP-WIRE
            if is_auto:
                rpath = _write_receipt({
                    **res,
                    "ticket_id": ticket_id,
                    "lease_token": lease_token,
                    "sandbox": sandbox,
                    "cwd": cwd or "",
                    "started_at": started_at,
                    "finished_at": finished_at,
                    "duration_sec": duration_sec,
                    "stdout_sha256": hashlib.sha256(_out_text.encode("utf-8")).hexdigest(),
                    "stdout_preview": _out_text[:300],
                    "telemetry": telemetry,
                    "account": _qsnap["account"],
                    "provider": "codex",
                    "model": _qsnap["model"],
                    "token_usage": _qsnap["token_usage"],
                    "primary_5h_used_percent": _qsnap["primary_5h_used_percent"],
                    "primary_5h_resets_at": _qsnap["primary_5h_resets_at"],
                    "secondary_7d_used_percent": _qsnap["secondary_7d_used_percent"],
                    "secondary_7d_resets_at": _qsnap["secondary_7d_resets_at"],
                    "measured_at": _qsnap["measured_at"],
                    "quota_state": _qsnap["state"],
                    "pool_id": _qsnap["pool_id"],
                    "quota": _qsnap,
                    "quota_ledger": _qled,
                }, ticket_id, receipt_out)
                if rpath:
                    res["receipt_path"] = rpath
            return res

        res = {
            **guard,
            **_mfields,
            "ok": True,
            "action": "executed",
            "limit_reached": False,
            "returncode": 0,
            "stdout": _out_text,
            "duration_sec": duration_sec,
            "telemetry": telemetry,
        }
        # 270101 할당량 원장: 정상 실행 직후 계정·모델·토큰·5h/7d 한도를 기존 영수증과 공용 원장에 남긴다.
        _qsnap = _quota_snapshot(wid, _model, telemetry, finished_at)
        _qled = _quota_ledger_merge({wid: _qsnap})
        _llm_usage_append(wid, (_qsnap.get("model") or _model), telemetry, ticket_id, started_at, ok=True,
                          model_requested=_mfields["model_requested"],
                          model_used=(_qsnap.get("model") or _mfields["model_used"]),
                          model_tier=_mfields["model_tier"],
                          escalation_reason=_mfields["escalation_reason"],
                          reasoning_effort_requested=_mfields["reasoning_effort_requested"],
                          reasoning_effort_applied=_mfields["reasoning_effort_applied"],
                          collab_level=_mfields["router_collab_level"],
                          multi_verify=_mfields["multi_verify"],
                          retry_strategy=_mfields["retry_strategy"])  # 270101 배선② + CODEX_DYNAMIC_MODEL_V1 + DYNLOOP-WIRE
        res["quota"] = _qsnap
        res["quota_ledger"] = _qled
        if is_auto:
            rpath = _write_receipt({
                **_mfields,
                "ok": True,
                "worker_id": wid,
                "ticket_id": ticket_id,
                "lease_token": lease_token,
                "sandbox": sandbox,
                "cwd": cwd or "",
                "started_at": started_at,
                "finished_at": finished_at,
                "duration_sec": duration_sec,
                "returncode": 0,
                "action": "executed",
                "limit_reached": False,
                "paid_fallback": False,
                "api_key_isolated": True,
                "stdout_sha256": hashlib.sha256(_out_text.encode("utf-8")).hexdigest(),
                "stdout_preview": _out_text[:300],
                "telemetry": telemetry,
                "account": _qsnap["account"],
                "provider": "codex",
                "model": _qsnap["model"],
                "token_usage": _qsnap["token_usage"],
                "primary_5h_used_percent": _qsnap["primary_5h_used_percent"],
                "primary_5h_resets_at": _qsnap["primary_5h_resets_at"],
                "secondary_7d_used_percent": _qsnap["secondary_7d_used_percent"],
                "secondary_7d_resets_at": _qsnap["secondary_7d_resets_at"],
                "measured_at": _qsnap["measured_at"],
                "quota_state": _qsnap["state"],
                "pool_id": _qsnap["pool_id"],
                "quota": _qsnap,
                "quota_ledger": _qled,
            }, ticket_id, receipt_out)
            if rpath:
                res["receipt_path"] = rpath
        return res
    finally:
        if lock_f is not None:
            try:
                fcntl.flock(lock_f, fcntl.LOCK_UN)
                lock_f.close()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="1개월 한시 codex exec 안전 래퍼")
    parser.add_argument("--worker-id", default="", help="워커 ID (기본 codex_verifier_01 또는 codex_auto)")
    parser.add_argument("--status", action="store_true", help="현재 가드 및 등록 상태 출력")
    parser.add_argument("--check-env", action="store_true", help="OPENAI_API_KEY 서브프로세스 격리 확인")
    parser.add_argument("--exec", dest="exec_prompt", default="", help="가드 아래 codex exec 실행")
    parser.add_argument("--sandbox", default="read-only", choices=("read-only", "workspace-write", "danger-full-access"))
    parser.add_argument("--model", default="")
    parser.add_argument("--collab-level", default="", help="작업 난이도 L0~L5 (빈 값이면 프롬프트로 router_core 추정)")
    parser.add_argument("--reasoning-effort", default="", help="router_core dyn_loop 추론 강도(low~xhigh, 모델별 지원 범위로 클램프)")
    parser.add_argument("--failed-attempts", type=int, default=0, help="이 티켓의 이전 실패 횟수(>=2 이면 astra 승격)")
    parser.add_argument("--cwd", default="")
    parser.add_argument("--ticket-id", default="")
    parser.add_argument("--lease-token", default="")
    parser.add_argument("--receipt-out", default="")
    parser.add_argument("--timeout", type=int, default=int(os.environ.get("CODEX_TIMEOUT_SEC", str(DEFAULT_TIMEOUT_SEC))))
    args = parser.parse_args(argv)
    wid = _resolve_worker_id(args.worker_id)

    if args.check_env:
        res = check_env_isolation(worker_id=wid)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1

    if args.exec_prompt:
        res = run_codex_exec(
            prompt=args.exec_prompt,
            sandbox=args.sandbox,
            model=args.model,
            cwd=args.cwd or None,
            timeout=args.timeout,
            worker_id=wid,
            ticket_id=args.ticket_id,
            lease_token=args.lease_token,
            receipt_out=args.receipt_out,
            collab_level=args.collab_level or None,
            reasoning_effort=args.reasoning_effort,
            failed_attempts=args.failed_attempts,
        )
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res["ok"] else 1

    status = evaluate_guard(worker_id=wid)
    codex_bin = shutil.which("codex") or (
        "/home/fred9303/.local/lib/node/bin/codex"
        if Path("/home/fred9303/.local/lib/node/bin/codex").is_file()
        else None
    )
    status["codex_bin"] = codex_bin
    status["registry"] = _registry_info(worker_id=wid)
    status["dynamic_model"] = {
        "env": DYNAMIC_MODEL_ENV, "enabled": _dynamic_model_enabled(),
        "tiers": dict(CODEX_TIER_PRIMARY), "level_tier": dict(CODEX_LEVEL_TIER),
        "available_models": _available_codex_models(wid),
    }
    _cfg = _slot_config(wid)
    if _cfg:
        status["slot"] = {
            "codex_home": _cfg["codex_home"],
            "lock_path": str(_cfg["lock_path"]),
            "write_allowlist": [str(p) for p in _cfg["write_allowlist"]],
            "enabled_env": _cfg["enabled_env"],
            "expires_env": _cfg["expires_env"],
        }
    print(json.dumps(status, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# 정식 공용 별칭 (기존 auto/1개월 명칭 호출처 100% 하위 호환)
run_astra_exec = run_codex_exec


# === 1-TURN ZERO-TOOL CONSULT PRESET (2027-01-01 #86972) ===
# Proven: 211k -> 15.8k tokens (-92.5%), ~16-20s, read-only single turn.
def consult_1turn_astra(
    goal: str,
    facts_0tok: str,
    response_format: str = "",
    effort: str = "low",
    worker_id: str = "codex_auto_2",
    ticket_id: str = "",
    timeout: int = 180,
) -> dict[str, Any]:
    """Standard 1-turn zero-tool design consultation preset (Astra low by default)."""
    fmt = response_format.strip() or (
        "응답 형식(한국어 평문, 별표·백틱 금지, 25줄 이내):\n"
        "1) 결론 및 핵심 설계안\n"
        "2) 실행 순서(앞 단계가 뒤 단계 연료가 되게)\n"
        "3) 피해야 할 안티패턴 2가지"
    )
    prompt = (
        "너는 도구 호출 없이 아래 0토큰 실측 사실만 보고 1턴으로 간결히 설계 자문만 하라.\n"
        f"목표: {goal.strip()}\n\n"
        f"[0토큰 실측]\n{facts_0tok.strip()}\n\n"
        f"{fmt}"
    )
    return run_astra_exec(
        prompt=prompt,
        sandbox="read-only",
        model="gpt-6.3-astra",
        reasoning_effort=effort,
        worker_id=worker_id,
        ticket_id=ticket_id or "CONSULT-1TURN",
        timeout=timeout,
    )
