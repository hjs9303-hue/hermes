#!/usr/bin/env python3
"""Zero-token-cost free LLM helper — 설정 정본 기반 무료 경로 라우터 (2026-12-24 support261224).

정본 설정
  - ~/.hermes/state/llm_router.json               : 프록시 라우팅·서킷(cooldown) 정책 + 무료 엔드포인트 실측 목록(endpoints) [261227 정본 단일화]
  - ~/.hermes/config/agent_team_recipes.json      : 지원팀 7역할 → 실제 호출 경로(primary/fallback)
  - (롤백) ~/.hermes/config/free_fallback_endpoints.json : ROUTER_SSOT_ENDPOINTS_V1=0 일 때만 읽는 옛 목록

원칙
  1) 어느 한쪽이 실패(네트워크·키·429·402)해도 예외를 밖으로 던지지 않고 빈 문자열("")을
     돌려줘서 호출자(투자 브리핑·RSS·공부앱·지원팀 일일리포트)가 자기 폴백으로 이어간다.
  2) 429/402/5xx 는 엔드포인트 회로(cooldown)를 열어 잠시 건너뛰고 다음 후보로 자동 우회한다.
     (402=24h, 429=120s, 5xx/네트워크=60s — llm_router.json policy 값을 따른다)
  3) public_data_only=true 인 엔드포인트(OVHcloud 등 키 없는 공개망)에는 public_data=True 인
     호출만 보낸다. 내부 자료는 키 있는 무료 경로(Cloudflare·NVIDIA 등)로만 간다.
  4) 기존 공개 함수 이름(summarize_3lines_cerebras, explain_wrong_item_github)은 그대로 유지한다.

무료 엔드포인트 체인 (2026-12-24 N100 직접 호출 실측)
  cerebras       gpt-oss-120b / qwen-3.8-27b     HTTP 200 (~390ms)   CEREBRAS_API_KEY
  github-models  openai/gpt-4o-mini              HTTP 200 (~730ms)   GITHUB_MODELS_PAT
  groq           openai/gpt-oss-120b             HTTP 200 (~610ms)   GROQ_API_KEY
  openrouter     nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free  HTTP 200 (~1.2s)
  gemini         gemini-3.5-flash-lite / gemini-3.1-flash-lite       HTTP 200 (~3.2s) GEMINI_API_KEY
  nvidia         nvidia/nemotron-3.5-lightning-30b-a3b               HTTP 200 (~8.3s) NVIDIA_API_KEY
  ovhcloud       gpt-oss-120b / Llama-3.3-70B / DeepSeek-V4.1-Flash  HTTP 200 (~1.3~3.1s) 공개데이터 전용
  blockrun       (비활성) /models 200이지만 /chat/completions 는 HTTP 402 x402 결제요구
  sambanova      (비활성) HTTP 402 PAYMENT_METHOD_REQUIRED
"""
import collections
import contextlib
import fcntl
import hashlib
import json

def _flh_flag_on(name: str, default: bool = True) -> bool:
    try:
        from zr_modules.flag_registry_v1 import flag_on as _fr_flag_on
        return _fr_flag_on(name, default)
    except Exception:
        v = os.environ.get(name)
        return default if v is None else str(v).strip().lower() not in ("0", "false", "no", "off", "")


# 261230 L5-B: 신원 계보(identity_lineage_v1) 1줄 실배선 — 기본 0(OFF)·STRICT=0. 롤백: IDENTITY_LINEAGE_V1=0
def _flh_lineage_on() -> bool:
    try:
        return os.environ.get("IDENTITY_LINEAGE_V1", "0").strip().lower() not in ("0", "false", "no", "off", "")
    except Exception:
        return False


def _flh_identity(caller: str, ticket_id=None, job_id=None):
    """resolve_identity 얇은 연결 — OFF/예외 시 None(기존 동작 100%)."""
    try:
        if not _flh_lineage_on():
            return None
        from zr_modules.identity_lineage_v1 import resolve_identity as _ri
        return _ri(caller=caller, tid=ticket_id or None, job_id=job_id or None)
    except Exception:
        return None
import math
import os
import pathlib
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

# ── 261225-P1-GH-RADAR-3PACK context-mode 흡수: 긴 로그/도구 출력을 0토큰 로컬 압축 ──
try:
    from context.context_squeeze import compress_for_llm as _ctx_compress_for_llm
except Exception:  # scripts 경로 밖에서 import 될 때는 기존 절단으로 폴백
    _ctx_compress_for_llm = None

# 261227-ABSORB-LLM-PROXY-GUARD (롤백: LLM_PROXY_GUARD_V1=0 → 아래 가드 훅 전부 no-op)
try:
    import llm_proxy_guard as _guard
except Exception:  # noqa: BLE001 — 가드 import 실패가 헬퍼를 막지 않는다
    _guard = None


def _prepare_llm_input(text, limit: int) -> str:
    """장문 입력은 context_squeeze 로 핵심 줄만 남겨 토큰·TPM 429 부담을 줄인다(실패 시 기존 [:limit])."""
    raw = str(text or "")
    if _ctx_compress_for_llm is not None:
        try:
            out = _ctx_compress_for_llm(raw, max_chars=int(limit))
            if out:
                return out
        except Exception:
            pass
    return raw[:limit]


ENV_PATH = pathlib.Path("/home/fred9303/.hermes/.env")
CONFIG_DIR = pathlib.Path("/home/fred9303/.hermes/config")
ENDPOINTS_PATH = CONFIG_DIR / "free_fallback_endpoints.json"
RECIPES_PATH = CONFIG_DIR / "agent_team_recipes.json"
LLM_ROUTER_PATH = pathlib.Path("/home/fred9303/.hermes/state/llm_router.json")
# 261227 라우터 정본 단일화: 무료 엔드포인트 목록 정본은 state/llm_router.json 의 endpoints.
# 롤백(1초): ROUTER_SSOT_ENDPOINTS_V1=0 → 옛 config/free_fallback_endpoints.json 을 그대로 읽는다.
ENDPOINTS_SSOT_FLAG = "ROUTER_SSOT_ENDPOINTS_V1"
DEFAULT_TIMEOUT = 20

# config JSON에 없는 경로(이미 검증된 무료 키 경로)의 기본 정의. JSON 값이 있으면 그쪽이 우선.
_ENDPOINT_DEFAULTS = {
    "cerebras": {
        "base_url": "https://api.cerebras.ai/v1",
        "key_env": "CEREBRAS_API_KEY",
        "models": ["gpt-oss-120b", "qwen-3.8-27b"],
        "kind": "openai",
    },
    "github-models": {
        "base_url": "https://models.github.ai/inference",
        "key_env": "GITHUB_MODELS_PAT",
        "models": ["openai/gpt-4o-mini"],
        "no_v1_prefix": True,
        "extra_headers": {"Accept": "application/vnd.github+json"},
        "kind": "openai",
        "disabled": True,
        "disabled_reason": "HTTP 200 이지만 본문이 text/plain 'OK' 뿐(카탈로그 경로도 동일) — 실제 대화 응답(JSON choices) 아님. 2026-12-24 21:58 N100 실측",
    },
    "ovhcloud": {
        "base_url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1",
        "keyless": True,
        "public_data_only": True,
        "models": ["gpt-oss-120b", "Meta-Llama-3_3-70B-Instruct", "DeepSeek-V4.1-Flash-1017", "Qwen3.8-27B"],
        "kind": "openai",
    },
    "blockrun": {
        "base_url": "https://blockrun.ai/api/v1",
        "keyless": True,
        "public_data_only": True,
        "disabled": True,
        "disabled_reason": "HTTP 402 x402 payment required on /chat/completions",
        "models": ["openai/gpt-6.3-astra"],
        "kind": "openai",
    },
    "sambanova": {
        "base_url": "https://api.sambanova.ai/v1",
        "key_env": "SAMBANOVA_API_KEY",
        "disabled": True,
        "disabled_reason": "402 PAYMENT_METHOD_REQUIRED (balance_units=0)",
        "models": ["GLM-5.3"],
        "kind": "openai",
    },
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "key_env": "GROQ_API_KEY",
        "models": ["openai/gpt-oss-120b"],
        "kind": "openai",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "key_env": "OPENROUTER_API_KEY",
        "models": ["nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"],
        "kind": "openai",
    },
    "nvidia": {
        "base_url": "https://integrate.api.nvidia.com/v1",
        "key_env": "NVIDIA_API_KEY",
        "models": ["nvidia/nemotron-3.5-lightning-30b-a3b", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"],
        "kind": "openai",
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "key_env": "GEMINI_API_KEY",
        "models": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash"],
        "kind": "gemini",
    },
    "cloudflare": {
        "base_url": "https://api.cloudflare.com/client/v4/accounts/a035901dc2d421da2d8b66105224ae1c/ai/v1",
        "key_env": "CLOUDFLARE_API_TOKEN",
        # 261227 수리D: providers.yaml·llm_router.json 정본과 같은 모델 목록·순서로 맞춘다.
        # 롤백: FREE_LLM_CF_MODELS_V1=0 → 예전 목록(정본에 없는 qwen2.5-coder 포함)
        "models": (["@cf/openai/gpt-oss-120b", "@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/meta/llama-3.1-8b-instruct-fast"]
                   if os.getenv("FREE_LLM_CF_MODELS_V1", "1") != "0"
                   else ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/qwen/qwen2.5-coder-32b-instruct", "@cf/meta/llama-3.1-8b-instruct-fast"]),
        "kind": "openai",
    },
    "gemini_2": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "key_env": "GEMINI_API_KEY_2",
        "models": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash"],
        "kind": "gemini",
    },
}

_LATEST_STATUS = {"total": 0, "ok": 0, "fail": 0}

_ENV_CACHE = {"mtime": 0.0, "data": {}}
_TABLE_CACHE = {"mtime": 0.0, "src": None, "data": None, "cfg_order": []}
_EP_SRC_CACHE = {"key": None, "mtime": -1.0, "data": {}}
_RECIPE_CACHE = {"mtime": 0.0, "data": None}
_CIRCUIT = {}  # endpoint_id -> epoch seconds until which it is skipped

# ───────────────────────── 84탄 LLM 가드 (ENABLE_LLM_GUARD=0 즉시 롤백) ─────────────────────────
#  1) 무료 LLM 2회 실패 10분 격리: 같은 (endpoint, model)이 429/503/타임아웃으로 2번 연속 실패하면
#     600초 격리 후 1회 탐색(probe) 자동 허용. 탐색 실패 시 곧바로 재격리, 성공 시 복귀.
# 28) 통신 지수 백오프: 일시 네트워크 오류(URLError/timeout) 시 2s→4s→8s 재시도(최대 3회).
MODEL_GUARD_PATH = pathlib.Path(os.environ.get(
    "LLM_MODEL_GUARD_PATH", "/home/fred9303/.hermes/state/llm_model_guard.json"))
_CLOCK = time.time
_BACKOFF_SLEEP = time.sleep
# ───────── 261228 WISH4_RETRY_JITTER: retry_budget_full_jitter.full_jitter_delay 흡수 ─────────
# 기존 2s→4s→8s 고정 지수 백오프의 '기다리는 값'만 AWS Full Jitter(0..cap) 로 바꿔 동시 재시도 몰림을 줄인다.
# Retry-After 하한은 호출부가 그대로 max(_ra, ...) 로 지킨다.
# 롤백(1초): RETRY_BUDGET_V1=0 → 예전 고정 지수 백오프 100% 그대로.
WISH4_RETRY_MOD_DIR = pathlib.Path(__file__).resolve().parent / "codepack_modules" / "gem_ext_research_mealkit_261228"  # 261229: ext→mealkit (원본 파일 이동)
_WISH4_FULL_JITTER = {"fn": None, "tried": False}


def _wish4_retry_delay(attempt, base_delay):
    """base_delay * 2**attempt 를 Full Jitter(0..cap) 로. RETRY_BUDGET_V1=0/import 실패면 기존 고정값."""
    cap = float(base_delay) * (2 ** max(0, int(attempt)))
    if os.getenv("RETRY_BUDGET_V1", "1").strip() in ("0", "false", "False", "off", "OFF"):
        return cap
    if not _WISH4_FULL_JITTER["tried"]:
        _WISH4_FULL_JITTER["tried"] = True
        try:
            if str(WISH4_RETRY_MOD_DIR) not in sys.path:
                sys.path.insert(0, str(WISH4_RETRY_MOD_DIR))
            import retry_budget_full_jitter as _rbj
            _WISH4_FULL_JITTER["fn"] = _rbj.full_jitter_delay
        except Exception:  # noqa: BLE001
            _WISH4_FULL_JITTER["fn"] = None
    fn = _WISH4_FULL_JITTER["fn"]
    if fn is None:
        return cap
    try:
        return fn(max(0, int(attempt)), base_delay=float(base_delay), cap_delay=cap)
    except Exception:  # noqa: BLE001
        return cap

_MODEL_GUARD_CACHE = {"mtime": -1.0, "data": {}}
_MODEL_GUARD_LOCK = threading.Lock()


def _llm_guard_enabled() -> bool:
    return os.getenv("ENABLE_LLM_GUARD", "1") != "0"


def _model_quarantine_sec() -> float:
    try:
        return float(os.getenv("LLM_MODEL_QUARANTINE_SEC", "600"))
    except ValueError:
        return 600.0


# 261228 SLOT3 FREE_LLM_EMPTY_MODEL_GUARD_V1: 빈 응답 모델 페널티(기본 ON, =0 1초 롤백).
#   실측 24h empty_content 69건(nvidia 35 · cloudflare 21 · groq 5 · openrouter 4 · cerebras 4).
#   nvidia 빈 응답 p50 21.8s·p90 37.1s·max 88.1s 를 쓰고도 모델 단위 페널티가 없어 같은 모델을 계속
#   다시 불렀다(10연속 빈 응답 → 제공자 회로 30~120분 OPEN). 2회 → 600초 모델 격리로 막는다.
def _empty_model_guard_enabled() -> bool:
    return _flh_flag_on("FREE_LLM_EMPTY_MODEL_GUARD_V1")


def _model_guard_key(eid: str, model: str) -> str:
    return f"{_norm_eid(eid)}::{model or ''}"


def _model_guard_read(force: bool = False) -> dict:
    try:
        st = MODEL_GUARD_PATH.stat()
    except OSError:
        return {}
    if not force and _MODEL_GUARD_CACHE["mtime"] == st.st_mtime:
        return _MODEL_GUARD_CACHE["data"]
    try:
        data = json.loads(MODEL_GUARD_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    _MODEL_GUARD_CACHE.update(mtime=st.st_mtime, data=data)
    return data


def _model_guard_write(data: dict) -> None:
    try:
        MODEL_GUARD_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = MODEL_GUARD_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, MODEL_GUARD_PATH)
        try:
            _MODEL_GUARD_CACHE.update(mtime=MODEL_GUARD_PATH.stat().st_mtime, data=data)
        except OSError:
            pass
    except Exception:
        pass


def model_quarantined(eid: str, model: str, now: float | None = None) -> float:
    """모델이 10분 격리 중이면 남은 초, 아니면 0.0(만료 뒤 첫 호출은 탐색으로 자동 허용)."""
    if not _llm_guard_enabled():
        return 0.0
    rec = (_model_guard_read() or {}).get(_model_guard_key(eid, model))
    if not rec:
        return 0.0
    until = float(rec.get("until", 0) or 0)
    now = _CLOCK() if now is None else now
    return max(0.0, until - now)


def _model_guard_record(eid: str, model: str, ok: bool, status, detail: str = ""):
    """연속 2회 429/503/타임아웃 → 10분 격리. 성공하면 이력 제거, 만료 후 첫 실패는 즉시 재격리."""
    if not _llm_guard_enabled():
        return None
    key = _model_guard_key(eid, model)
    now = _CLOCK()
    transient = status in (429, 503) or status is None
    if status == "empty" and _empty_model_guard_enabled():
        transient = True   # 261228 SLOT3: 200 빈 응답도 비용만 쓰고 실패 — 모델 가드 대상
    with _MODEL_GUARD_LOCK:
        data = dict(_model_guard_read(force=True) or {})
        if ok:
            data.pop(key, None)
            _model_guard_write(data)
            return None
        if not transient:
            return None  # 401/404 등은 키·모델 문제라 격리 대상이 아니다
        rec = dict(data.get(key) or {"fails": 0, "until": 0.0})
        rec["fails"] = int(rec.get("fails", 0)) + 1
        rec["last_status"] = status
        rec["last_fail_ts"] = now
        if rec["fails"] >= 2 and float(rec.get("until", 0) or 0) <= now:
            _qsec = _model_quarantine_sec()
            try:  # 261227-ABSORB-LLM-PROXY-GUARD: RPD_EXHAUSTED면 600초 대신 일일 리셋까지
                if (_guard is not None and _guard.enabled() and detail
                        and _guard.detect_rpd(status, detail)):
                    _qsec = max(_qsec, _guard.daily_reset_epoch(now) - now)
            except Exception:
                pass
            rec["until"] = now + _qsec
            rec["trip_count"] = int(rec.get("trip_count", 0)) + 1
        data[key] = rec
        _model_guard_write(data)
        return rec


def reset_model_guard() -> None:
    """테스트·진단용: 모델 격리 이력을 비운다."""
    with _MODEL_GUARD_LOCK:
        _model_guard_write({})


# ── 261231-315 FREE_LLM_FAIL_COOLDOWN_V1: 호출자(agent)별 5연속 실패 10분 냉각 ──
# 제공자 회로(아래 FREE_LLM_CIRCUIT_V1)와 별개로, 같은 호출자가 입구 호출 전체 실패를
# 5번 연속 내면 그 호출자만 600초 막아 배치 폭주(study_stage2 류)를 공용 입구에서 끊는다.
# - 셈 단위는 엔드포인트 시도가 아니라 입구 호출 1건(_d10_rr·_chain_call·call_role_detail).
# - 다른 호출자는 무영향, 성공 1회로 연속 실패 초기화, 마지막 실패 후 1시간이 지나면
#   연속 셈을 새로 시작한다(오래전 실패와 합쳐 갑자기 막지 않음).
# - 냉각 중 차단된 호출은 실패로 다시 세지 않는다(냉각 연장 방지). 냉각 만료 뒤 첫 호출은
#   탐색으로 허용하고, 또 실패하면 즉시 재냉각한다.
# - 상태는 프로세스 간 flock 으로 공유한다(배치 일꾼이 여럿이어도 한 셈).
# 1초 롤백: FREE_LLM_FAIL_COOLDOWN_V1=0 → 검사·기록 모두 no-op(기존 경로 그대로).
CALLER_COOLDOWN_PATH = pathlib.Path(os.environ.get(
    "FREE_LLM_CALLER_COOLDOWN_PATH",
    "/home/fred9303/.hermes/state/free_llm_caller_cooldown.json"))
_CALLER_COOLDOWN_LOCK = threading.Lock()
_CALLER_COOLDOWN_THRESHOLD = 5
_CALLER_COOLDOWN_SEC = 600.0
_CALLER_COOLDOWN_STALE_SEC = 3600.0


def _caller_cooldown_enabled() -> bool:
    return _flh_flag_on("FREE_LLM_FAIL_COOLDOWN_V1")


def _caller_key(caller) -> str:
    return str(caller or "").strip()[:80]


@contextlib.contextmanager
def _caller_cooldown_flock():
    """여러 일꾼 프로세스가 같은 상태 파일을 동시에 고치지 않도록 스레드+파일 잠금."""
    with _CALLER_COOLDOWN_LOCK:
        fh = None
        try:
            CALLER_COOLDOWN_PATH.parent.mkdir(parents=True, exist_ok=True)
            fh = open(CALLER_COOLDOWN_PATH.with_suffix(".lock"), "a+")  # noqa: SIM115
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        except Exception:  # noqa: BLE001
            fh = None
        try:
            yield
        finally:
            if fh is not None:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except Exception:  # noqa: BLE001, S110
                    pass
                try:
                    fh.close()
                except Exception:  # noqa: BLE001, S110
                    pass


def _caller_cooldown_load() -> dict:
    try:
        data = json.loads(CALLER_COOLDOWN_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return data if isinstance(data, dict) else {}


def _caller_cooldown_save(data: dict) -> None:
    try:
        CALLER_COOLDOWN_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CALLER_COOLDOWN_PATH.with_name(
            CALLER_COOLDOWN_PATH.name + f".tmp{os.getpid()}")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, CALLER_COOLDOWN_PATH)
    except Exception:  # noqa: BLE001, S110
        pass


def caller_cooldown_remaining(caller, now: float | None = None) -> float:
    """호출자가 냉각 중이면 남은 초, 아니면 0.0(꺼짐·빈 호출자·만료 뒤 탐색 허용)."""
    key = _caller_key(caller)
    if not key or not _caller_cooldown_enabled():
        return 0.0
    rec = _caller_cooldown_load().get(key)
    if not isinstance(rec, dict):
        return 0.0
    try:
        until = float(rec.get("until", 0) or 0)
    except (TypeError, ValueError):
        return 0.0
    now = _CLOCK() if now is None else now
    return max(0.0, until - now)


def _caller_cooldown_record(caller, ok: bool, now: float | None = None):
    """입구 호출 1건의 결과를 반영한다. 성공=이력 제거, 5연속 실패=600초 냉각."""
    key = _caller_key(caller)
    if not key or not _caller_cooldown_enabled():
        return None
    now = _CLOCK() if now is None else now
    with _caller_cooldown_flock():
        data = _caller_cooldown_load()
        if ok:
            if key in data:
                data.pop(key, None)
                _caller_cooldown_save(data)
            return None
        rec = data.get(key)
        if not isinstance(rec, dict):
            rec = {"fails": 0, "until": 0.0, "trip_count": 0}
        try:
            last = float(rec.get("last_fail_ts", 0) or 0)
        except (TypeError, ValueError):
            last = 0.0
        if last and now - last > _CALLER_COOLDOWN_STALE_SEC:
            rec["fails"] = 0  # 오래전 실패와 합치지 않는다
        try:
            rec["fails"] = int(rec.get("fails", 0)) + 1
        except (TypeError, ValueError):
            rec["fails"] = 1
        rec["last_fail_ts"] = now
        try:
            until = float(rec.get("until", 0) or 0)
        except (TypeError, ValueError):
            until = 0.0
        if rec["fails"] >= _CALLER_COOLDOWN_THRESHOLD and until <= now:
            rec["until"] = now + _CALLER_COOLDOWN_SEC
            try:
                rec["trip_count"] = int(rec.get("trip_count", 0)) + 1
            except (TypeError, ValueError):
                rec["trip_count"] = 1
        data[key] = rec
        # 낡은 이력 정리(파일이 무한히 자라지 않게): 냉각 끝났고 1시간 지난 것만 제거
        for k in [k for k, v in data.items() if k != key and isinstance(v, dict)
                  and float(v.get("until", 0) or 0) <= now
                  and now - float(v.get("last_fail_ts", 0) or 0) > _CALLER_COOLDOWN_STALE_SEC]:
            data.pop(k, None)
        _caller_cooldown_save(data)
        return dict(rec)


def caller_cooldown_status(caller: str = "") -> dict:
    """진단용: 호출자별 연속 실패·냉각 상태(읽기 전용)."""
    data = _caller_cooldown_load()
    if caller:
        key = _caller_key(caller)
        return {key: data.get(key)} if key in data else {}
    return data


# ───────────────────────── FREE_LLM_CIRCUIT_V1 (261225-P1-FREE-LLM-99ERR-FIX) ─────────────────────────
# 최근 슬라이딩 윈도우(기본 30분)에서 표본 >= 10 이고 실패율 > 80% 이거나 429/401/403 연속 5회이면
# 그 무료 레인을 30분 격리(OPEN, 재격리 60→120분 상한)한다. 격리가 끝나면 10분에 1건만
# HALF_OPEN 프로브로 통과시켜 영구 고립을 막고, 모든 레인이 OPEN 이 되려 하면 실패율이 가장 낮은
# 1개를 HALF_OPEN으로 강제 유지한다(Floor Guard · ALL_FREE_LANES_DEGRADED 1회 기록).
# 실패율에는 실제 오류뿐 아니라 모델 가드/단기 회로로 건너뛴 요청(운영 로그의 실패율과 같은 셈법)을
# 포함하되, 이 제공자 회로가 막은 요청(provider_circuit_*)은 다시 세지 않는다(자가 강화 방지).
# 1초 롤백: FREE_LLM_CIRCUIT_V1=0 (별칭 LLM_CIRCUIT_BREAKER=0) — 상태 파일을 만들지도 읽지도 않는다.
CIRCUIT_PATH = pathlib.Path(os.environ.get("FREE_LLM_CIRCUIT_PATH", "/home/fred9303/.hermes/state/free_llm_circuit.json"))
CIRCUIT_ALERTS_PATH = pathlib.Path(os.environ.get("FREE_LLM_CIRCUIT_ALERTS_PATH", "/home/fred9303/.hermes/logs/free_llm_circuit_alerts.jsonl"))
_CIRCUIT_LOCK = threading.Lock()
_CIRCUIT_CACHE = {"mtime": -1.0, "data": None}
_CIRCUIT_CFG_SKIP = ("disabled", "public_data_only", "missing_key", "unknown_endpoint", "no_model")


def _free_circuit_enabled() -> bool:
    return os.getenv("FREE_LLM_CIRCUIT_V1", "1") != "0" and os.getenv("LLM_CIRCUIT_BREAKER", "1") != "0"


def json_repair_enabled() -> bool:
    """261227-447 FREE_LLM_JSON_REPAIR_V1: 안전 JSON 1회 복구 + 15분/표본5/실패율>=80% 빠른 서킷.

    1초 롤백: FREE_LLM_JSON_REPAIR_V1=0 → 옛 parse_json_recover·기존 서킷 기준(30분/표본10/>80%)만 그대로.
    """
    return _flh_flag_on("FREE_LLM_JSON_REPAIR_V1")


def _circuit_policy() -> dict:
    def _num(name, default, cast=float):
        try:
            return cast(os.getenv(name, str(default)))
        except (TypeError, ValueError):
            return default
    return {
        "window_sec": _num("FREE_LLM_CIRCUIT_WINDOW_MIN", 30) * 60.0,
        "min_samples": _num("FREE_LLM_CIRCUIT_MIN_SAMPLES", 10, int),
        "fail_rate": _num("FREE_LLM_CIRCUIT_FAIL_RATE", 0.80),
        "open_base_sec": _num("FREE_LLM_CIRCUIT_OPEN_SEC", 1800.0),
        # 261228 COMBO1: 실측(12-28) cloudflare OPEN streak 9 → 7200초(2h) 동안 복구 후보가 막혀 nvidia 100% 편중.
        #  최장 개방 1h·HALF_OPEN 프로브 5분으로 경계를 조인다(일일쿼터 429 는 limit_locks 가 따로 잠근다).
        "open_max_sec": _num("FREE_LLM_CIRCUIT_OPEN_MAX_SEC", 3600.0),
        "probe_sec": _num("FREE_LLM_CIRCUIT_PROBE_SEC", 300.0),
        "consecutive": _num("FREE_LLM_CIRCUIT_CONSECUTIVE", 5, int),
        # 261227-447 FREE_LLM_JSON_REPAIR_V1: 15분 창·표본 5+·실패율 >= 80% 빠른 개방(기존 상태/쿨다운 재사용)
        "json_window_sec": _num("FREE_LLM_JSON_CIRCUIT_WINDOW_MIN", 15) * 60.0,
        "json_min_samples": _num("FREE_LLM_JSON_CIRCUIT_MIN_SAMPLES", 5, int),
        "json_fail_rate": _num("FREE_LLM_JSON_CIRCUIT_FAIL_RATE", 0.80),
    }


def _circuit_now_iso(now: float) -> str:
    try:
        return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now))
    except Exception:  # noqa: BLE001
        return ""


def _parse_log_ts(s):
    try:
        return datetime.fromisoformat(str(s)).timestamp()
    except Exception:  # noqa: BLE001
        return None


def _circuit_load() -> dict:
    try:
        st = CIRCUIT_PATH.stat()
    except OSError:
        return {"v": 1, "providers": {}}
    if _CIRCUIT_CACHE["data"] is not None and _CIRCUIT_CACHE["mtime"] == st.st_mtime:
        return _CIRCUIT_CACHE["data"]
    try:
        data = json.loads(CIRCUIT_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except Exception:  # noqa: BLE001
        data = {}
    data.setdefault("v", 1)
    if not isinstance(data.get("providers"), dict):
        data["providers"] = {}
    _CIRCUIT_CACHE.update(mtime=st.st_mtime, data=data)
    return data


def _circuit_save(data: dict) -> None:
    try:
        CIRCUIT_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = CIRCUIT_PATH.with_name(CIRCUIT_PATH.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, CIRCUIT_PATH)
        try:
            _CIRCUIT_CACHE.update(mtime=CIRCUIT_PATH.stat().st_mtime, data=data)
        except OSError:
            pass
    except Exception:  # noqa: BLE001, S110
        pass


@contextlib.contextmanager
def _circuit_flock():
    """여러 일꾼 프로세스가 같은 상태 파일을 동시에 고치지 않도록 스레드+파일 잠금."""
    with _CIRCUIT_LOCK:
        fh = None
        try:
            CIRCUIT_PATH.parent.mkdir(parents=True, exist_ok=True)
            fh = open(CIRCUIT_PATH.with_suffix(".lock"), "a+")  # noqa: SIM115
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        except Exception:  # noqa: BLE001
            fh = None
        try:
            yield
        finally:
            if fh is not None:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except Exception:  # noqa: BLE001, S110
                    pass
                try:
                    fh.close()
                except Exception:  # noqa: BLE001, S110
                    pass


def _circuit_rec(data: dict, eid: str) -> dict:
    prov = data.setdefault("providers", {})
    rec = prov.get(eid)
    if not isinstance(rec, dict):
        rec = {"state": "CLOSED", "events": [], "open_streak": 0, "open_until": 0.0, "opened_at": 0.0,
               "next_probe_at": 0.0, "probe_in_flight": False, "probe_claimed_at": 0.0,
               "last_success_at": 0.0, "last_failure_at": 0.0, "consecutive_fail": 0,
               "last_status": None, "last_fail_rate": 0.0, "last_samples": 0, "trip_count": 0}
        prov[eid] = rec
    if not isinstance(rec.get("events"), list):
        rec["events"] = []
    return rec


def _circuit_window(rec: dict, now: float, pol: dict) -> tuple:
    ws = pol["window_sec"]
    ev = [e for e in rec.get("events", [])
          if isinstance(e, (list, tuple)) and len(e) == 2 and float(e[0]) >= now - ws]
    trimmed = len(ev) != len(rec.get("events", []))
    rec["events"] = ev[-400:]
    total = len(rec["events"])
    fails = sum(1 for _ts, ok in rec["events"] if not ok)
    rate = (fails / total) if total else 0.0
    rec["last_samples"] = total
    rec["last_fail_rate"] = round(rate, 4)
    return total, fails, rate, trimmed


def _circuit_fast_window(rec: dict, now: float, pol: dict) -> tuple:
    """261227-447: 15분 창(기본) 안의 (표본, 실패, 실패율). 이벤트 저장은 기존 rec['events'] 그대로 재사용."""
    ws = float(pol.get("json_window_sec", 900.0) or 900.0)
    ev = [e for e in rec.get("events", [])
          if isinstance(e, (list, tuple)) and len(e) == 2 and float(e[0]) >= now - ws]
    total = len(ev)
    fails = sum(1 for _ts, ok in ev if not ok)
    rate = (fails / total) if total else 0.0
    return total, fails, rate


def _circuit_advance(rec: dict, now: float, pol: dict) -> bool:
    changed = False
    if rec.get("state") == "OPEN" and float(rec.get("open_until", 0) or 0) <= now:
        rec["state"] = "HALF_OPEN"
        rec["next_probe_at"] = now
        rec["probe_in_flight"] = False
        rec["half_open_since"] = now
        changed = True
    if (rec.get("state") == "HALF_OPEN" and rec.get("probe_in_flight")
            and now - float(rec.get("probe_claimed_at", 0) or 0) > 120):
        rec["probe_in_flight"] = False   # 프로브 워커가 죽었으면 120초 뒤 회수
        changed = True
    return changed


def _circuit_open(rec: dict, now: float, pol: dict) -> float:
    streak = max(1, int(rec.get("open_streak", 0) or 0) + 1)
    cooldown = min(pol["open_max_sec"], pol["open_base_sec"] * (2 ** min(streak - 1, 2)))
    rec["state"] = "OPEN"
    rec["open_streak"] = streak
    rec["opened_at"] = now
    rec["open_until"] = now + cooldown
    rec["next_probe_at"] = 0.0
    rec["probe_in_flight"] = False
    rec["trip_count"] = int(rec.get("trip_count", 0) or 0) + 1
    return cooldown


def _circuit_lane_ids() -> list:
    """Floor Guard 가 세는 살아있는 무료 레인(키 필요 · 비활성·공개전용 제외)."""
    try:
        table, _order = _endpoint_table()
    except Exception:  # noqa: BLE001
        return []
    out = []
    for eid, ep in table.items():
        if not isinstance(ep, dict) or ep.get("disabled"):
            continue
        if ep.get("public_data_only"):
            continue
        out.append(_norm_eid(eid))
    return out


def _circuit_floor_guard(data: dict, now: float, pol: dict):
    """모든 레인이 OPEN 이 되려 하면 실패율이 가장 낮은 1개를 HALF_OPEN으로 강제 유지한다."""
    lanes = _circuit_lane_ids()
    prov = data.get("providers") or {}
    alive = [p for p in lanes if (prov.get(p) or {}).get("state", "CLOSED") != "OPEN"]
    if alive or not lanes:
        return None
    cands = [p for p in lanes if isinstance(prov.get(p), dict)]
    if not cands:
        return None
    best = min(cands, key=lambda p: (float(prov[p].get("last_fail_rate", 0.0) or 0.0),
                                      -float(prov[p].get("last_success_at", 0.0) or 0.0)))
    rec = prov[best]
    rec["state"] = "HALF_OPEN"
    rec["open_until"] = now
    rec["next_probe_at"] = now
    rec["probe_in_flight"] = False
    rec["floor_guarded_at"] = now
    data["floor_guard"] = {"at": now, "provider": best}
    return best


def _circuit_alert_floor(best: str, data: dict, now: float) -> None:
    fg = data.setdefault("floor_guard", {})
    if now - float(fg.get("alerted_at", 0) or 0) < 3600:
        return
    fg["alerted_at"] = now
    try:
        CIRCUIT_ALERTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        with CIRCUIT_ALERTS_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": _circuit_now_iso(now), "kind": "ALL_FREE_LANES_DEGRADED",
                                 "kept_half_open": best}, ensure_ascii=False) + "\n")
    except Exception as _io_exc:  # noqa: BLE001, S110
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _circuit_seed_from_log(data: dict, now: float, pol: dict) -> None:
    """상태 파일이 처음 만들어질 때 최근 윈도우의 llm-usage.jsonl 결과로 씨앗을 채운다."""
    if data.get("seeded_at"):
        return
    data["seeded_at"] = now
    try:
        if not RR_USAGE_PATH.exists():
            return
        ws = pol["window_sec"]
        cut = now - ws
        with RR_USAGE_PATH.open("r", encoding="utf-8", errors="ignore") as fh:
            tail = collections.deque(fh, maxlen=40000)
        for ln in tail:
            try:
                r = json.loads(ln)
            except Exception:  # noqa: BLE001, S112
                continue
            ts = _parse_log_ts(r.get("ts"))
            if ts is None or ts < cut or ts > now + 60:
                continue
            eid = _norm_eid(r.get("provider") or "")
            if not eid:
                continue
            err = str(r.get("error") or "")
            if err.startswith(_CIRCUIT_CFG_SKIP) or err.startswith("provider_circuit_"):
                continue
            failed = (r.get("ok") is False) or bool(err)
            rec = _circuit_rec(data, eid)
            rec["events"].append([round(ts, 1), 0 if failed else 1])
        prov = data.get("providers") or {}
        for rec in prov.values():
            if not isinstance(rec, dict) or not isinstance(rec.get("events"), list):
                continue
            rec["events"] = sorted(rec["events"], key=lambda e: e[0])[-400:]
            total, _fails, rate, _trimmed = _circuit_window(rec, now, pol)
            _trip = total >= pol["min_samples"] and rate > pol["fail_rate"]
            if json_repair_enabled():
                _jt, _jf, _jr = _circuit_fast_window(rec, now, pol)
                if _jt >= pol["json_min_samples"] and _jr >= pol["json_fail_rate"]:
                    _trip = True
            if _trip and rec.get("state", "CLOSED") == "CLOSED":
                _circuit_open(rec, now, pol)
                rec["seeded_open"] = True
        if any(isinstance(r, dict) and r.get("state") == "OPEN" for r in prov.values()):
            _circuit_floor_guard(data, now, pol)
    except Exception as _io_exc:  # noqa: BLE001, S110
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def circuit_allow(eid: str, force: bool = False) -> tuple:
    """(허용?, 사유, HALF_OPEN 프로브 여부). OPEN은 막고, HALF_OPEN은 10분에 1건만 프로브로 통과."""
    if not _free_circuit_enabled():
        return True, "disabled", False
    eid = _norm_eid(eid)
    now = _CLOCK()
    pol = _circuit_policy()
    with _circuit_flock():
        data = _circuit_load()
        if not data.get("seeded_at"):
            _circuit_seed_from_log(data, now, pol)
            _circuit_save(data)
        rec = (data.get("providers") or {}).get(eid)
        if not isinstance(rec, dict):
            return True, "closed", False
        changed = _circuit_advance(rec, now, pol)
        _total, _fails, _rate, trimmed = _circuit_window(rec, now, pol)
        changed = changed or trimmed
        state = rec.get("state", "CLOSED")
        if state == "OPEN":
            if force:
                return True, "open_force_probe", True
            if changed:
                _circuit_save(data)
            return False, "provider_circuit_open", False
        if state == "HALF_OPEN":
            if force:
                return True, "half_open_force", True
            if rec.get("probe_in_flight") or now < float(rec.get("next_probe_at", 0) or 0):
                if changed:
                    _circuit_save(data)
                return False, "provider_circuit_half_open", False
            rec["probe_in_flight"] = True
            rec["probe_claimed_at"] = now
            rec["next_probe_at"] = now + pol["probe_sec"]
            _circuit_save(data)
            return True, "half_open_probe", True
        if changed:
            _circuit_save(data)
        return True, "closed", False


def circuit_record(eid: str, ok: bool, status=None) -> None:
    """요청 결과를 제공자 회로에 반영한다. 회로가 막아 건너뛴 요청(provider_circuit_*)은 부르지 않는다."""
    if not _free_circuit_enabled():
        return
    eid = _norm_eid(eid)
    now = _CLOCK()
    pol = _circuit_policy()
    floor_best = None
    with _circuit_flock():
        data = _circuit_load()
        if not data.get("seeded_at"):
            _circuit_seed_from_log(data, now, pol)
        rec = _circuit_rec(data, eid)
        _circuit_advance(rec, now, pol)
        st_before = rec.get("state", "CLOSED")
        rec["events"].append([round(now, 1), 1 if ok else 0])
        rec["events"] = rec["events"][-400:]
        if ok:
            rec["state"] = "CLOSED"
            rec["open_streak"] = 0
            rec["open_until"] = 0.0
            rec["next_probe_at"] = 0.0
            rec["probe_in_flight"] = False
            rec["last_success_at"] = now
            rec["consecutive_fail"] = 0
            rec["last_status"] = status if status is not None else 200
            if st_before in ("HALF_OPEN", "OPEN"):
                rec["last_probe_ok"] = True
        else:
            rec["last_failure_at"] = now
            rec["consecutive_fail"] = int(rec.get("consecutive_fail", 0) or 0) + 1
            rec["last_status"] = status
            total, _fails, rate, _trimmed = _circuit_window(rec, now, pol)
            trip_rate = total >= pol["min_samples"] and rate > pol["fail_rate"]
            if json_repair_enabled():
                _jt, _jf, _jr = _circuit_fast_window(rec, now, pol)
                if _jt >= pol["json_min_samples"] and _jr >= pol["json_fail_rate"]:
                    trip_rate = True   # 261227-447: 15분 창·표본 5+·실패율 >= 80%
            trip_consec = rec["consecutive_fail"] >= pol["consecutive"] and status in (401, 403, 429)
            if st_before == "HALF_OPEN":
                # 프로브 실패(또는 강제 시험 실패) → 곧바로 재격리(한 단계 더 길게)
                rec["last_probe_ok"] = False
                _circuit_open(rec, now, pol)
            elif st_before == "CLOSED" and (trip_rate or trip_consec):
                _circuit_open(rec, now, pol)
            elif st_before == "OPEN":
                rec["probe_in_flight"] = False
        _total, _fails, _rate, _trimmed = _circuit_window(rec, now, pol)
        if rec.get("state") == "OPEN":
            floor_best = _circuit_floor_guard(data, now, pol)
        data["updated"] = _circuit_now_iso(now)
        if floor_best:
            _circuit_alert_floor(floor_best, data, now)
        _circuit_save(data)


def circuit_status(eid: str = "") -> dict:
    """읽기 전용 회로 상태(검증·관제용). eid 없으면 전체."""
    if not _free_circuit_enabled():
        return {"enabled": False, "providers": {}}
    now = _CLOCK()
    pol = _circuit_policy()
    data = _circuit_load()
    out = {}
    for p, rec in (data.get("providers") or {}).items():
        if not isinstance(rec, dict):
            continue
        st = rec.get("state", "CLOSED")
        if st == "OPEN" and float(rec.get("open_until", 0) or 0) <= now:
            st = "HALF_OPEN"
        ev = [e for e in rec.get("events", []) if isinstance(e, (list, tuple)) and len(e) == 2
              and float(e[0]) >= now - pol["window_sec"]]
        total = len(ev)
        fails = sum(1 for _t, ok in ev if not ok)
        out[p] = {"state": st, "fail_rate": round(fails / total, 4) if total else 0.0, "samples": total,
                  "open_until": rec.get("open_until", 0), "open_streak": rec.get("open_streak", 0),
                  "next_probe_at": rec.get("next_probe_at", 0), "probe_in_flight": bool(rec.get("probe_in_flight")),
                  "last_success_at": rec.get("last_success_at", 0)}
    if eid:
        return out.get(_norm_eid(eid), {"state": "CLOSED", "fail_rate": 0.0, "samples": 0})
    return {"enabled": True, "window_sec": pol["window_sec"], "min_samples": pol["min_samples"],
            "fail_threshold": pol["fail_rate"], "floor_guard": data.get("floor_guard") or {}, "providers": out}


# ───────────── 261228 EXTRA5_PROXY_RANK_V1: 무료 AI 프록시 1순위 정밀 선별(extra5_contracts.select_route) ─────────────
# 261228 기본 ON(무료 AI 1순위 정밀 선별). 1초 롤백: EXTRA5_PROXY_RANK_V1=0 → 훅 미호출·예전 순서 그대로.
# order_steps_by_circuit 가 만든 기존 순서를 바탕으로, 최근 10분 llm-usage.jsonl 종료 영수증에서
# 최소 3성공·성공률 80%·EWMA×실패 페널티가 가장 좋은 CLOSED 무료 경로 1개를 골라 맨 앞으로 올린다.
# select_route 가 None(불명·HOLD)이거나 import/호출 예외면 기존 order_steps_by_circuit 결과 그대로(폴백).
EXTRA5_PROXY_RANK_FLAG = "EXTRA5_PROXY_RANK_V1"
_EXTRA5_RANK_SCOPE = "free_llm_helper"
_EXTRA5_RANK_QUOTA_DOMAIN = "free"
_EXTRA5_RANK_POLICY_REV = "free_llm_helper_v1"
_EXTRA5_RANK_WINDOW_SEC = 600.0
_EXTRA5_RANK_SKIP_PREFIX = _CIRCUIT_CFG_SKIP + (
    "provider_circuit_", "circuit_open", "error_hash_stop", "model_quarantined",
    "keyslot_cooldown", "rpd_exhausted", "retry_guard")
_EXTRA5_RANK_CACHE = {"key": None, "data": []}


def extra5_proxy_rank_enabled() -> bool:
    """EXTRA5_PROXY_RANK_V1 은 기본 ON. 값이 0 일 때만 False(1초 롤백)."""
    return os.getenv(EXTRA5_PROXY_RANK_FLAG, "1").strip() != "0"


def _extra5_usage_rows(maxlen: int = 4000) -> list:
    """llm-usage.jsonl 꼬리에서 최근 행만 읽는다(읽기 전용·예외 없음)."""
    try:
        with RR_USAGE_PATH.open("r", encoding="utf-8", errors="ignore") as fh:
            tail = collections.deque(fh, maxlen=maxlen)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for ln in tail:
        try:
            r = json.loads(ln)
        except Exception:  # noqa: BLE001, S112
            continue
        if isinstance(r, dict):
            out.append(r)
    return out


def _extra5_receipts(now: float, scope: str, quota_domain: str, policy_rev: str) -> list:
    """최근 10분 종료 영수증(extra5_contracts 계약 dict) — 실제 호출 결과(ok 필드 있는 행)만.

    시도 전 차단(skipped·provider_circuit_*·error_hash_stop·설정 건너뜀)은 영수증이 아니라 제외한다.
    """
    try:
        st = RR_USAGE_PATH.stat()
        key = (str(RR_USAGE_PATH), st.st_mtime_ns, st.st_size, int(float(now) // 5.0),
               scope, quota_domain, policy_rev)
    except Exception:  # noqa: BLE001
        return []
    if _EXTRA5_RANK_CACHE.get("key") == key:
        return list(_EXTRA5_RANK_CACHE.get("data") or [])
    out = []
    for i, r in enumerate(_extra5_usage_rows()):
        if "ok" not in r or r.get("skipped") is True:
            continue
        ts = _parse_log_ts(r.get("ts"))
        if ts is None or not (0 <= now - ts <= _EXTRA5_RANK_WINDOW_SEC):
            continue
        eid = _norm_eid(r.get("provider") or "")
        if not eid:
            continue
        err = str(r.get("error") or "")
        if err.startswith(_EXTRA5_RANK_SKIP_PREFIX):
            continue
        ok = r.get("ok") is True
        if ok:
            status = "ok"
        elif "timeout" in err.lower() or "timed out" in err.lower():
            status = "timeout"
        else:
            status = "fail"
        ms = r.get("ms")
        try:
            elapsed = float(ms) if isinstance(ms, (int, float)) and math.isfinite(ms) and ms > 0 else 0.0
        except Exception:  # noqa: BLE001
            elapsed = 0.0
        out.append({"route": eid, "scope": scope, "quota_domain": quota_domain, "policy_rev": policy_rev,
                    "ts": float(ts), "request_id": "u%d-%s" % (i, r.get("ts") or ""),
                    "terminal": True, "status": status, "semantic_ok": bool(ok), "elapsed_ms": elapsed})
    out = out[-640:]
    _EXTRA5_RANK_CACHE.update(key=key, data=out)
    return list(out)


def _extra5_routes(steps, now: float, scope: str, quota_domain: str, policy_rev: str) -> list:
    """현재 후보 스텝 → 계약 route dict (읽기 전용: circuit_status·router_limit_lock_until·endpoint_table)."""
    try:
        provs = circuit_status().get("providers") or {}
    except Exception:  # noqa: BLE001
        provs = {}
    try:
        table, _order = _endpoint_table()
    except Exception:  # noqa: BLE001
        table = {}
    lock_on = router_limit_lock_enabled()
    routes = []
    seen = set()
    for s in steps:
        eid, mdl = _step_endpoint_model(s)
        if not eid or eid in seen or len(routes) >= 32:
            continue
        seen.add(eid)
        h = provs.get(eid)
        health_current = isinstance(h, dict)
        h = h if isinstance(h, dict) else {}
        cstate = str(h.get("state") or "CLOSED")
        try:
            until = float(router_limit_lock_until(eid, mdl, now=now) or 0.0)
        except Exception:  # noqa: BLE001
            until = 0.0
        ep = table.get(eid) or {}
        rqd = endpoint_quota_cycle(eid) if lock_on else quota_domain
        routes.append({"id": eid, "scope": scope, "quota_domain": rqd, "policy_rev": policy_rev,
                       "allowed": not bool(ep.get("disabled")), "free": True, "budget_ok": True,
                       "quota_available": until <= now, "health_current": health_current,
                       "state": cstate, "retry_after_until": max(0.0, until)})
    return routes


def extra5_proxy_rank_select(steps, now: float | None = None):
    """EXTRA5 select_route 로 1순위 무료 경로 id 를 고른다. 꺼짐/불명/예외는 None."""
    if not extra5_proxy_rank_enabled() or not steps:
        return None
    try:
        try:
            from zr_modules import extra5_contracts as _e5
        except Exception:  # noqa: BLE001
            import extra5_contracts as _e5
        now = float(_CLOCK() if now is None else now)
        scope, qd, rev = _EXTRA5_RANK_SCOPE, _EXTRA5_RANK_QUOTA_DOMAIN, _EXTRA5_RANK_POLICY_REV
        request = {"scope": scope, "quota_domain": qd, "policy_rev": rev,
                   "authorized": True, "submitted": False, "quota_blocked": False, "budget_ok": True}
        routes = _extra5_routes(steps, now, scope, qd, rev)
        receipts = _extra5_receipts(now, scope, qd, rev)
        best = _e5.select_route(request, routes, receipts, now)
        return best if isinstance(best, str) and best else None
    except Exception:  # noqa: BLE001 — 계약 실패는 조용히 기존 순서로
        return None


def _extra5_rank_steps(ordered, now: float | None = None):
    """EXTRA5 1순위 무료 경로를 맨 앞으로 올린 정렬. 못 고르거나 예외면 ordered 그대로."""
    try:
        best = extra5_proxy_rank_select(ordered, now=now)
        if not best:
            return ordered
        picked = [s for s in ordered if _step_endpoint_model(s)[0] == best]
        if not picked:
            return ordered
        rest = [s for s in ordered if _step_endpoint_model(s)[0] != best]
        return picked + rest
    except Exception:  # noqa: BLE001
        return ordered


def _extra5_rank_wrap(ordered):
    """EXTRA5_PROXY_RANK_V1(기본 ON)이면 order_steps_by_circuit 결과에 select_route 1순위를 얹는다(0 이면 그대로)."""
    if not extra5_proxy_rank_enabled():
        return ordered
    try:
        return _extra5_rank_steps(ordered)
    except Exception:  # noqa: BLE001
        return ordered


def order_steps_by_circuit(steps):
    """생존 레인 우선 정렬: CLOSED 먼저, 소프트 가중치 (1-실패율)^2 큰 순, OPEN은 맨 뒤.

    261227 ROUTER_LIMIT_LOCK_V1: state/limit_locks.json 한도 잠금 중인 레인은 맨 뒤로,
    같으면 충전 주기 순서(무료→5h→매일→주간→무제한)가 짧은 레인을 먼저 쓴다.
    261228 EXTRA5_PROXY_RANK_V1(기본 ON)이면 그 순서 위에 select_route 1순위 경로를 맨 앞으로(0 이면 끔·예외 시 폴백).
    롤백: ROUTER_LIMIT_LOCK_V1=0 → 예전 정렬 그대로.
    """
    lock_on = router_limit_lock_enabled()
    st = {}
    if _free_circuit_enabled():
        try:
            st = circuit_status().get("providers") or {}
        except Exception:  # noqa: BLE001
            st = {}
    elif not lock_on:
        return _extra5_rank_wrap(list(steps))
    ranked = []
    for i, s in enumerate(steps):
        eid, mdl = _step_endpoint_model(s)
        h = st.get(eid) or {}
        state = h.get("state", "CLOSED")
        pri = 0 if state == "CLOSED" else (1 if state == "HALF_OPEN" else 2)
        samples = int(h.get("samples", 0) or 0)
        rate = float(h.get("fail_rate", 0.0) or 0.0)
        soft = max(0.05, (1.0 - min(1.0, rate)) ** 2) if samples >= 3 else 1.0
        locked = 1 if (lock_on and router_limit_lock_until(eid, mdl) > 0) else 0
        qrank = endpoint_quota_rank(eid) if lock_on else 0
        # 261228 SLOT3 FREE_LLM_CHAIN_MODEL_RANK_V1: 모델 단위 격리 중인 스텝은 같은 등급 안에서 뒤로(예비체인 포함).
        mq = 0
        if os.getenv("FREE_LLM_CHAIN_MODEL_RANK_V1", "1").strip() != "0":
            try:
                mq = 1 if model_quarantined(eid, mdl) > 0 else 0
            except Exception:  # noqa: BLE001
                mq = 0
        ranked.append((locked, pri, mq, qrank, -round(soft, 4), i, s))
    ranked.sort(key=lambda t: (t[0], t[1], t[2], t[3], t[4], t[5]))
    return _extra5_rank_wrap([t[6] for t in ranked])


# ───────────────────────── 설정·키 읽기 ─────────────────────────
def _env_dict():
    try:
        st = ENV_PATH.stat()
        if _ENV_CACHE["data"] and _ENV_CACHE["mtime"] == st.st_mtime:
            return _ENV_CACHE["data"]
        data = {}
        for ln in ENV_PATH.read_text(encoding="utf-8").splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            data[k.strip()] = v.strip().strip('"').strip("'")
        _ENV_CACHE.update(mtime=st.st_mtime, data=data)
        return data
    except OSError:
        return {}


def _load_env_key(name: str) -> str:
    if not name:
        return ""
    return _env_dict().get(name, "")


def _norm_eid(eid: str) -> str:
    eid = str(eid or "").strip()
    return "github-models" if eid in ("github_models", "github") else eid


def _endpoint_source(force: bool = False):
    """(src_key, path, cfg, mtime) — 정본 llm_router.json endpoints 우선, 롤백/실패 시 옛 파일.

    261227 라우터 정본 단일화: ROUTER_SSOT_ENDPOINTS_V1=0 이면 옛 free_fallback_endpoints.json.
    """
    cands = []
    if os.getenv(ENDPOINTS_SSOT_FLAG, "1") != "0":
        cands.append(("router", LLM_ROUTER_PATH))
    cands.append(("legacy", ENDPOINTS_PATH))
    for src_key, path in cands:
        try:
            st = path.stat()
        except OSError:
            continue
        if (not force and _EP_SRC_CACHE["key"] == src_key
                and _EP_SRC_CACHE["mtime"] == st.st_mtime):
            return src_key, path, _EP_SRC_CACHE["data"], st.st_mtime
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if src_key == "router":
            eps = raw.get("endpoints") if isinstance(raw, dict) else None
            if not isinstance(eps, list) or not eps:
                continue  # 정본에 endpoints 가 없으면 옛 파일로 폴백
            cfg = {"endpoints": eps}
        else:
            if not isinstance(raw, dict):
                continue
            cfg = raw
        _EP_SRC_CACHE.update(key=src_key, mtime=st.st_mtime, data=cfg)
        return src_key, path, cfg, st.st_mtime
    return None, None, {}, 0.0


def _endpoint_table(force: bool = False):
    """정본(llm_router.json endpoints) + 기본표를 합친 엔드포인트 표. (id -> config, 선언 순서는 cfg_order)"""
    src_key, _src_path, cfg, src_mtime = _endpoint_source(force=force)
    if (not force and _TABLE_CACHE["data"] is not None and src_key is not None
            and _TABLE_CACHE.get("src") == src_key
            and _TABLE_CACHE["mtime"] == src_mtime):
        return _TABLE_CACHE["data"], _TABLE_CACHE["cfg_order"]
    table = {k: dict(v) for k, v in _ENDPOINT_DEFAULTS.items()}
    order = []
    for ep in cfg.get("endpoints") or []:
        if not isinstance(ep, dict):
            continue
        eid = _norm_eid(ep.get("id"))
        if not eid:
            continue
        merged = dict(table.get(eid, {}))
        merged.update({k: v for k, v in ep.items() if k != "id"})
        # 표준 키 이름 정리
        if ep.get("key_env"):
            merged["key_env"] = ep["key_env"]
        if ep.get("disabled") or ep.get("enabled") is False:
            merged["disabled"] = True
            merged["disabled_reason"] = ep.get("reason") or ep.get("disabled_reason") or "disabled in config"
        table[eid] = merged
        if eid not in order:
            order.append(eid)
    for eid in table:
        if eid not in order:
            order.append(eid)
    _TABLE_CACHE.update(mtime=src_mtime, src=src_key, data=table, cfg_order=order)
    return table, order


def _load_recipes():
    try:
        st = RECIPES_PATH.stat()
        if _RECIPE_CACHE["data"] is not None and _RECIPE_CACHE["mtime"] == st.st_mtime:
            return _RECIPE_CACHE["data"]
        data = json.loads(RECIPES_PATH.read_text(encoding="utf-8"))
        _RECIPE_CACHE.update(mtime=st.st_mtime, data=data)
        return data
    except Exception:
        return _RECIPE_CACHE["data"] or {}


def _policy():
    """llm_router.json policy(402/429 cooldown 초). 없으면 기본값."""
    pol = {"on_402_cooldown_sec": 86400, "on_429_cooldown_sec": 120}
    try:
        data = json.loads(LLM_ROUTER_PATH.read_text(encoding="utf-8"))
        for k, v in (data.get("policy") or {}).items():
            if isinstance(v, (int, float)):
                pol[k] = v
    except Exception:
        pass
    return pol


# ───────────────────────── 라우터 한도 잠금 공유 (261227 ROUTER_LIMIT_LOCK_V1) ─────────────────────────
# state/limit_locks.json (작업자 한도 잠금표)을 라우터도 같은 파일·같은 스키마로 읽는다.
#  · 한도 잠금 중인 엔드포인트(또는 모델)는 후보에서 건너뛴다(전부 잠기면 원래 목록 그대로 = fail-open).
#  · 실제 한도 신호(HTTP 429 또는 한도 문구)가 났을 때만 엔드포인트 키로 잠금 1건을 같은 스키마
#    ({until_ts,since,strikes,why})로 기록한다. 일반 4xx/5xx 오탐은 기록하지 않는다.
#  · 충전 주기 순서(무료→5h→매일→주간→무제한)는 llm_router.json limit_lock_policy 에서 읽는다
#    (ticket_wake_core.BOOST_QUOTA_ORDER_TIERS 와 같은 순서·같은 가중치).
#  · 1초 롤백: ROUTER_LIMIT_LOCK_V1=0 → 읽기·정렬·기록을 전부 하지 않는다(기존 100% 동일).
LIMIT_LOCKS_PATH = pathlib.Path(os.environ.get(
    "ROUTER_LIMIT_LOCK_PATH", "/home/fred9303/.hermes/state/limit_locks.json"))
_ROUTER_LOCK_CACHE = {"mtime": -1.0, "data": {}}
_ROUTER_LOCK_LOCK = threading.Lock()
_ROUTER_QUOTA_RANK_DEFAULT = {"free": 10, "5h": 20, "daily": 30, "weekly": 40, "unlimited": 50}
_ROUTER_LOCK_COOLDOWN_DEFAULT = {"free": 120, "5h": 3600, "daily": 21600, "weekly": 43200, "unlimited": 1800}
_LIMIT_HINT_WORDS = ("quota", "rate limit", "rate_limit", "too many requests",
                     "limit exceeded", "limit reached", "resource_exhausted", "한도")
# 261227 ROUTER_LIMIT_SPLIT_V1: 일시 429(burst·짧은 Retry-After)와 진짜 쿼터 소진 구분. 롤백=0.
_QUOTA_EXHAUST_WORDS = ("quota exceeded", "quota_exceeded", "exceeded your quota", "exceeded your current quota",
                        "quota reached", "quota exhausted", "insufficient quota", "insufficient_quota",
                        "daily limit", "daily quota", "monthly limit", "monthly quota", "weekly limit",
                        "usage limit", "billing", "credit balance",
                        "daily free allocation", "used up your daily",
                        "한도 초과", "한도 소진", "한도 도달", "일일 한도", "월간 한도", "주간 한도")
_TRANSIENT_429_WORDS = ("per minute", "per second", "requests per", "tokens per", "tokens/min",
                        "requests/min", "rpm", "tpm", "try again in", "try again later", "retry after",
                        "burst", "overloaded", "busy", "일시", "잠시")
_ROUTER_TRANSIENT_COOLDOWN_DEFAULT = 45  # 일시 429 잠금 30~60초


def router_limit_split_enabled() -> bool:
    """ROUTER_LIMIT_SPLIT_V1=0 이면 일시/진짜 한도 분리를 끈다(기존 동작 100% 동일)."""
    return os.getenv("ROUTER_LIMIT_SPLIT_V1", "1").strip() != "0"


def _is_transient_limit_signal(status, detail: str = "", retry_after=None) -> bool:
    """일시적 429(burst·짧은 Retry-After)이면 True, 진짜 한도/판단불가면 False."""
    low = str(detail or "").lower()
    if any(w in low for w in _QUOTA_EXHAUST_WORDS):
        return False  # 쿼터 소진 문구가 있으면 헤더와 무관하게 진짜 한도
    try:
        ra = float(retry_after) if retry_after not in (None, "") else 0.0
    except (TypeError, ValueError):
        ra = 0.0
    if ra > 0:
        if ra <= 60:
            return True
        if ra > 300:  # 매일·주간 리셋처럼 먼 재시도 → 진짜 한도
            return False
    return any(w in low for w in _TRANSIENT_429_WORDS)


# 261228 SLOT3 FREE_LLM_429_QUOTA_FASTFAIL_V1: 쿼터소진 429는 재시도해도 소용없다.
#   실측(최근 24h llm-usage.jsonl): HTTP 429 25건의 지연 p50 6.8s = 2회 재시도(2s+4s 대기)가 만든 시간.
#   Cloudflare "daily free allocation of 10,000 neurons" · Gemini "exceeded your current quota"는
#   일시 한도가 아니라 쿼터 소진이라 재시도 없이 바로 실패 처리(다음 후보로).
#   1초 롤백: FREE_LLM_429_QUOTA_FASTFAIL_V1=0 → 예전 재시도 그대로.
def _quota_429_fastfail_enabled() -> bool:
    return os.getenv("FREE_LLM_429_QUOTA_FASTFAIL_V1", "1").strip() != "0"


def _quota_exhausted_detail(detail: str = "") -> bool:
    """429/한도 본문이 쿼터 소진 문구면 True(재시도 무의미)."""
    low = str(detail or "").lower()
    return any(w in low for w in _QUOTA_EXHAUST_WORDS)


def router_limit_lock_enabled() -> bool:
    """ROUTER_LIMIT_LOCK_V1=0 이면 라우터 한도 잠금 공유를 전부 끈다(1초 롤백)."""
    return os.getenv("ROUTER_LIMIT_LOCK_V1", "1").strip() != "0"


def _router_lock_policy() -> dict:
    """llm_router.json limit_lock_policy 블록(없으면 {}). 0토큰 파일 읽기."""
    try:
        data = json.loads(LLM_ROUTER_PATH.read_text(encoding="utf-8"))
        pol = data.get("limit_lock_policy")
        return pol if isinstance(pol, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _router_limit_locks(force: bool = False) -> dict:
    """state/limit_locks.json 읽기(mtime 캐시). 없거나 깨져도 빈 dict(fail-open)."""
    try:
        st = LIMIT_LOCKS_PATH.stat()
    except OSError:
        return {}
    with _ROUTER_LOCK_LOCK:
        if not force and _ROUTER_LOCK_CACHE["mtime"] == st.st_mtime:
            return _ROUTER_LOCK_CACHE["data"]
        try:
            data = json.loads(LIMIT_LOCKS_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:  # noqa: BLE001
            data = {}
        _ROUTER_LOCK_CACHE.update(mtime=st.st_mtime, data=data)
        return data


def router_limit_lock_until(eid: str, model: str = "", now: float | None = None) -> float:
    """이 엔드포인트(또는 모델)가 지금 한도 잠금 중이면 until_ts, 아니면 0.0."""
    if not router_limit_lock_enabled():
        return 0.0
    locks = _router_limit_locks()
    if not locks:
        return 0.0
    pol = _router_lock_policy()
    aliases = pol.get("endpoint_lock_key_aliases") if isinstance(pol, dict) else None
    keys = [str(eid or "")]
    if model:
        keys.append(str(model))
    if isinstance(aliases, dict):
        al = aliases.get(str(eid or ""))
        if isinstance(al, list):
            keys.extend(str(a) for a in al)
    now = time.time() if now is None else now
    best = 0.0
    for k in keys:
        rec = locks.get(k)
        if not isinstance(rec, dict):
            continue
        try:
            until = float(rec.get("until_ts") or rec.get("unlock_at") or 0)
        except (TypeError, ValueError):
            until = 0.0
        if until > now and until > best:
            best = until
    return best


def endpoint_quota_cycle(eid: str) -> str:
    """엔드포인트 충전 주기 이름(free/5h/daily/weekly/unlimited). 모르면 free."""
    pol = _router_lock_policy()
    m = pol.get("endpoint_quota_cycle") if isinstance(pol, dict) else None
    if isinstance(m, dict):
        v = m.get(_norm_eid(eid))
        if v:
            return str(v)
    return "free"


def endpoint_quota_rank(eid: str) -> int:
    """충전 주기 순서 순위(작을수록 먼저 소진): 무료 10 → 5h 20 → 매일 30 → 주간 40 → 무제한 50 → 그 밖 60."""
    pol = _router_lock_policy()
    ranks = pol.get("quota_cycle_rank") if isinstance(pol, dict) else None
    cyc = endpoint_quota_cycle(eid)
    default_rank = _ROUTER_QUOTA_RANK_DEFAULT.get(cyc, 60)
    if isinstance(ranks, dict):
        try:
            return int(ranks.get(cyc, default_rank))
        except (TypeError, ValueError):
            return default_rank
    return default_rank


def _is_limit_signal(status, detail: str = "") -> bool:
    """진짜 한도 신호(HTTP 429 또는 4xx 본문의 한도 문구)일 때만 참. 오탐 방지."""
    try:
        code = int(status or 0)
    except (TypeError, ValueError):
        code = 0
    if code == 429:
        return True
    if code == 402 or not (400 <= code < 500):
        return False
    low = str(detail or "").lower()
    return any(w in low for w in _LIMIT_HINT_WORDS)


def _step_endpoint_model(s) -> tuple:
    """후보 스텝(튜플 (eid, model) 또는 레시피 dict {endpoint, model})에서 (eid, model)을 꺼낸다."""
    if isinstance(s, dict):
        return _norm_eid(s.get("endpoint") or s.get("provider") or ""), str(s.get("model") or "")
    try:
        return _norm_eid(s[0]), str(s[1] if len(s) > 1 else "")
    except Exception:  # noqa: BLE001
        return "", ""


def _without_locked_steps(steps):
    """한도 잠금 중이거나 비활성(disabled)인 레인을 이번 후보에서 뺀다. 전부 빠지면 원래 목록 그대로(fail-open)."""
    if not router_limit_lock_enabled():
        return list(steps)
    keep = []
    for s in steps:
        eid, mdl = _step_endpoint_model(s)
        if eid and router_limit_lock_until(eid, mdl) > 0:
            continue
        keep.append(s)
    if keep and _flh_flag_on("FREE_LLM_SKIP_DISABLED_V1"):
        # 261227: 꺼진(disabled) API 는 호출 전에 바로 건너뛴다(켜질 때까지 매 후보에서 돌지 않게). 롤백=0.
        try:
            table, _order = _endpoint_table()
            alive = [s for s in keep if not (table.get(_step_endpoint_model(s)[0]) or {}).get("disabled")]
            if alive:
                keep = alive
        except Exception:
            pass
    return keep if keep else list(steps)


def _record_router_limit_lock(eid: str, model: str = "", status=None, detail: str = "",
                              retry_after=None) -> bool:
    """실제 한도 신호일 때만 limit_locks.json 에 엔드포인트 잠금 1건 기록(기존 항목·스키마 보존).
    261227 ROUTER_LIMIT_SPLIT_V1: 일시 429는 30~60초 짧은 쿨다운, 진짜 한도는 기존(충전 주기) 쿨다운."""
    if not router_limit_lock_enabled():
        return False
    eid = _norm_eid(eid)
    if not eid:
        return False
    now = time.time()
    cyc = endpoint_quota_cycle(eid)
    pol = _router_lock_policy()
    if router_limit_split_enabled() and _is_transient_limit_signal(status, detail, retry_after):
        try:
            _ra_t = float(retry_after) if retry_after not in (None, "") else 0.0
        except (TypeError, ValueError):
            _ra_t = 0.0
        cd = int(_ra_t) if _ra_t > 0 else _ROUTER_TRANSIENT_COOLDOWN_DEFAULT
        cd = max(30, min(60, cd))
        until_ts = int(now + cd)
        why = "라우터 일시 429 쿨다운 %d초" % cd
    else:
        cds = pol.get("cooldown_sec_by_cycle") if isinstance(pol, dict) else None
        try:
            cd = int(cds.get(cyc, _ROUTER_LOCK_COOLDOWN_DEFAULT.get(cyc, 120))) if isinstance(cds, dict) else 120
        except (TypeError, ValueError):
            cd = _ROUTER_LOCK_COOLDOWN_DEFAULT.get(cyc, 120)
        try:  # 429 단기 쿨다운(llm_router.json policy)보다 짧게 두지 않는다
            cd = max(cd, int(float(_policy().get("on_429_cooldown_sec", 120))))
        except Exception:  # noqa: BLE001
            pass
        until_ts = int(now + cd)
        why = "라우터 한도 감지(%s) %d초 쿨다운" % (cyc, int(cd))
    try:  # 261227-ABSORB-LLM-PROXY-GUARD: RPD_EXHAUSTED → 일일 리셋(UTC 00:00/KST 09:00 +2분) 자동 해제
        if _guard is not None and _guard.enabled() and _guard.detect_rpd(status, detail):
            _g_until = _guard.rpd_override_until(eid, status, detail, until_ts, model=model, now=now)
            if _g_until > 0:
                until_ts = int(_g_until)
                why = "RPD_EXHAUSTED → 일일 리셋(UTC 00:00/KST 09:00 +2분) 자동 해제"
    except Exception:  # noqa: BLE001
        pass
    if status is not None:
        why += " · HTTP %s" % status
    if model:
        why += " · " + str(model)[:60]
    if detail:
        why += " — " + " ".join(str(detail).split())[:60]
    with _ROUTER_LOCK_LOCK:
        try:
            d = json.loads(LIMIT_LOCKS_PATH.read_text(encoding="utf-8"))
            if not isinstance(d, dict):
                d = {}
        except Exception:  # noqa: BLE001
            d = {}
        prev = d.get(eid) if isinstance(d.get(eid), dict) else {}
        try:
            prev_until = float(prev.get("until_ts") or 0)
        except (TypeError, ValueError):
            prev_until = 0.0
        active_prev = prev_until > now
        since = prev.get("since") or time.strftime("%Y-%m-%dT%H:%M:%S%z")
        try:
            strikes = (int(prev.get("strikes") or 0) + 1) if active_prev else 1
        except (TypeError, ValueError):
            strikes = 1
        d[eid] = {"until_ts": until_ts, "since": since, "strikes": strikes, "why": why[:160]}
        try:
            LIMIT_LOCKS_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = LIMIT_LOCKS_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, LIMIT_LOCKS_PATH)
            try:
                _ROUTER_LOCK_CACHE.update(mtime=LIMIT_LOCKS_PATH.stat().st_mtime, data=d)
            except OSError:
                pass
            return True
        except Exception:  # noqa: BLE001
            return False


# ───────────────────── 261227-448 FREE_LLM_KEYSLOT_ROTATE_V1: 429 (provider, key_slot) 단위 쿨다운 즉시 회전 ─────────────────────
#  429가 오면 제공자 통째로 쉬게 하지 않고, 429를 맞은 (provider, key_slot)만 Retry-After(없으면 60초) 동안
#  쿨다운으로 표시한 뒤 같은 provider 의 다음 정상 키 슬롯으로 즉시 회전한다.
#  · 다중 키 슬롯: llm_router.json providers.<id>.env_key_prefix + slot_count — env 이름 <PREFIX>_1..N + <PREFIX>
#    (값이 비었거나 앞 슬롯과 같은 키 값이면 한 번만 센다. 예: NVIDIA_API_KEY == NVIDIA_API_KEY_10)
#  · 슬롯이 1개뿐인 제공자는 기존 그대로(회로·ROUTER_LIMIT_LOCK_V1/SPLIT_V1 기록 경로 100% 보존).
#  · 모든 슬롯이 429 로 소진된 뒤에만 기존 경로로 떨어져 provider 회로·한도 잠금을 기록한다.
#  · 1초 롤백: FREE_LLM_KEYSLOT_ROTATE_V1=0 (티켓 이름 별칭 KEY_SLOT_COOLDOWN_V1=0) → 이 블록은 읽지도 쓰지도 않는다.
KEYSLOT_FLAG = "FREE_LLM_KEYSLOT_ROTATE_V1"
KEYSLOT_CD_PATH = pathlib.Path(os.environ.get(
    "FREE_LLM_KEYSLOT_CD_PATH", "/home/fred9303/.hermes/state/free_llm_keyslot_cd.json"))
KEYSLOT_DEFAULT_COOLDOWN_SEC = 60.0
_KEYSLOT_CD_LOCK = threading.Lock()
_KEYSLOT_CD_CACHE = {"mtime": -1.0, "data": {}}
_KEYSLOT_PREFIX_CACHE = {"mtime": -1.0, "data": {}}


def keyslot_rotate_enabled() -> bool:
    """FREE_LLM_KEYSLOT_ROTATE_V1=0 또는 KEY_SLOT_COOLDOWN_V1=0 이면 끈다(기존 동작 100%)."""
    if os.getenv("KEY_SLOT_COOLDOWN_V1", "1").strip() == "0":
        return False
    return os.getenv(KEYSLOT_FLAG, "1").strip() != "0"


def _keyslot_provider_prefix() -> dict:
    """llm_router.json providers 에서 env_key_prefix/slot_count 만 모은다(mtime 캐시)."""
    try:
        st = LLM_ROUTER_PATH.stat()
    except OSError:
        return {}
    if _KEYSLOT_PREFIX_CACHE["mtime"] == st.st_mtime:
        return _KEYSLOT_PREFIX_CACHE["data"]
    out = {}
    try:
        provs = json.loads(LLM_ROUTER_PATH.read_text(encoding="utf-8")).get("providers") or {}
        if isinstance(provs, dict):
            for pname, pinfo in provs.items():
                if isinstance(pinfo, dict) and pinfo.get("env_key_prefix"):
                    try:
                        cnt = int(pinfo.get("slot_count") or 0)
                    except (TypeError, ValueError):
                        cnt = 0
                    out[str(pname)] = (str(pinfo.get("env_key_prefix")), cnt)
    except Exception:  # noqa: BLE001
        out = {}
    _KEYSLOT_PREFIX_CACHE.update(mtime=st.st_mtime, data=out)
    return out


def _keyslot_env_names(eid: str, ep: dict) -> list:
    """(provider, endpoint) 의 키 슬롯 env 이름 목록 — 값이 있는 것만, 같은 키 값은 한 번만."""
    eid = _norm_eid(eid)
    prefixes = _keyslot_provider_prefix()
    pinfo = prefixes.get(eid) or prefixes.get(eid.replace("-", "_"))
    names = []
    if pinfo and pinfo[0] and pinfo[1] > 0:
        prefix, cnt = pinfo
        names.extend("%s_%d" % (prefix, i) for i in range(1, cnt + 1))
        names.append(prefix)
    else:
        base = str(ep.get("key_env") or "")
        if base:
            names.append(base)
    env = _env_dict()
    seen, out = set(), []
    for n in names:
        val = env.get(n, "")
        if not val or val in seen:
            continue
        seen.add(val)
        out.append(n)
    return out


def _keyslot_cd_key(eid: str, slot: str) -> str:
    return "%s|%s" % (_norm_eid(eid), slot)


def _keyslot_cd_load(force: bool = False) -> dict:
    try:
        st = KEYSLOT_CD_PATH.stat()
    except OSError:
        return {}
    if not force and _KEYSLOT_CD_CACHE["mtime"] == st.st_mtime:
        return _KEYSLOT_CD_CACHE["data"]
    try:
        data = json.loads(KEYSLOT_CD_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except Exception:  # noqa: BLE001
        data = {}
    _KEYSLOT_CD_CACHE.update(mtime=st.st_mtime, data=data)
    return data


def _keyslot_cd_save(data: dict) -> None:
    try:
        KEYSLOT_CD_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = KEYSLOT_CD_PATH.with_name(KEYSLOT_CD_PATH.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, KEYSLOT_CD_PATH)
        try:
            _KEYSLOT_CD_CACHE.update(mtime=KEYSLOT_CD_PATH.stat().st_mtime, data=data)
        except OSError:
            pass
    except Exception:  # noqa: BLE001
        pass


def keyslot_cooldown_remaining(eid: str, slot: str, now: float | None = None) -> float:
    """(provider, key_slot) 남은 쿨다운(초). 없거나 롤백 상태면 0.0."""
    if not keyslot_rotate_enabled():
        return 0.0
    rec = _keyslot_cd_load().get(_keyslot_cd_key(eid, slot))
    if not isinstance(rec, dict):
        return 0.0
    now = time.time() if now is None else now
    try:
        return max(0.0, float(rec.get("until", 0) or 0) - now)
    except (TypeError, ValueError):
        return 0.0


def _keyslot_pick(eid: str, ep: dict, exclude=None, now: float | None = None):
    """쿨다운 중이 아닌 첫 슬롯 (env 이름, key). 없으면 (None, "")."""
    now = time.time() if now is None else now
    exclude = exclude or set()
    cd = _keyslot_cd_load()
    for name in _keyslot_env_names(eid, ep):
        if name in exclude:
            continue
        rec = cd.get(_keyslot_cd_key(eid, name))
        if isinstance(rec, dict):
            try:
                if float(rec.get("until", 0) or 0) > now:
                    continue
            except (TypeError, ValueError):
                pass
        key = _load_env_key(name)
        if key:
            return name, key
    return None, ""


def _keyslot_retry_after(headers) -> float:
    """Retry-After 헤더(초 또는 HTTP 날짜) → 초. 없거나 해석 불가면 0.0."""
    try:
        raw = headers.get("Retry-After") if headers else None
    except Exception:  # noqa: BLE001
        raw = None
    if raw in (None, ""):
        return 0.0
    try:
        return max(0.0, float(str(raw).strip()))
    except (TypeError, ValueError):
        pass
    try:
        from email.utils import parsedate_to_datetime
        dt = parsedate_to_datetime(str(raw))
        return max(0.0, float(dt.timestamp()) - time.time())
    except Exception:  # noqa: BLE001
        return 0.0


def _keyslot_mark(eid: str, slot: str, retry_after=None, now: float | None = None) -> float:
    """429 를 맞은 (provider, key_slot) 만 Retry-After(없으면 60초) 쿨다운으로 표시한다."""
    now = time.time() if now is None else now
    try:
        sec = float(retry_after) if retry_after not in (None, "") else 0.0
    except (TypeError, ValueError):
        sec = 0.0
    if sec <= 0:
        sec = KEYSLOT_DEFAULT_COOLDOWN_SEC
    sec = min(sec, 86400.0)
    with _KEYSLOT_CD_LOCK:
        data = dict(_keyslot_cd_load(force=True) or {})
        data[_keyslot_cd_key(eid, slot)] = {
            "until": round(now + sec, 3), "marked_at": round(now, 3), "retry_after": sec}
        for k in [k for k, v in data.items()
                  if not isinstance(v, dict) or float(v.get("until", 0) or 0) <= now - 3600]:
            data.pop(k, None)
        _keyslot_cd_save(data)
    return sec


# /261227-448 FREE_LLM_KEYSLOT_ROTATE_V1 ────────────────────────────────────────────────────────────────────────────────


# ───────────────────────── 회로(cooldown) ─────────────────────────
def _cooldown_for(status):
    pol = _policy()
    if status == 402:
        return float(pol.get("on_402_cooldown_sec", 86400))
    if status == 429:
        return float(pol.get("on_429_cooldown_sec", 120))
    if status is None or status >= 500:
        return 60.0
    if status in (401, 403, 404):
        return 0.0  # 키/모델 문제는 다음 후보로 즉시 넘어간다(회로는 짧게 안 잠금)
    return 0.0


def circuit_open(eid: str) -> bool:
    return _CIRCUIT.get(_norm_eid(eid), 0.0) > time.time()


def _record_circuit(eid: str, status):
    sec = _cooldown_for(status)
    if sec > 0:
        _CIRCUIT[_norm_eid(eid)] = time.time() + sec


def _clear_circuit(eid: str):
    _CIRCUIT.pop(_norm_eid(eid), None)


def reset_circuit():
    """테스트·진단용: 모든 회로를 닫는다."""
    _CIRCUIT.clear()


# ───────────────────────── 저수준 호출 ─────────────────────────
def _build_url(ep: dict, model: str, key: str) -> str:
    base = str(ep.get("base_url") or "").rstrip("/")
    if ep.get("kind") == "gemini":
        return f"{base}/models/{model}:generateContent?key={key}"
    return f"{base}/chat/completions"


def _nvidia_think_budget_on() -> bool:
    """261228 NVIDIA 빈응답 수리: nemotron-3.5-lightning 은 reasoning 토큰이 max_tokens 를 다 먹고
    content="" 로 잘린다(실측 1200토큰 전부 reasoning, finish_reason=length). reasoning_budget 으로
    사고 토큰 상한을 걸어 본문이 나오게 한다. 롤백(1초): FREE_LLM_NVIDIA_THINK_BUDGET_V1=0."""
    return os.getenv("FREE_LLM_NVIDIA_THINK_BUDGET_V1", "1").strip() != "0"


def _nvidia_uses_think_budget(model: str) -> bool:
    return str(model or "").startswith("nvidia/nemotron-3.5-lightning")


def _summary_reasoning_budget():
    """261228 S1 요약 경로 추론예산 절감: 3줄 요약·짧은 설명(_chain_call)의 nvidia 사고 토큰을 192로 묶는다.
    실측 512→192: 출력 469→264토큰, 요약 품질 동일. 롤백(1초): FREE_LLM_SUMMARY_RB_V1=0 → 예전(전역 512)."""
    if os.getenv("FREE_LLM_SUMMARY_RB_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return None
    try:
        return int(os.getenv("FREE_LLM_SUMMARY_REASONING_BUDGET", "192"))
    except ValueError:
        return 192


def _payload_for(ep: dict, model: str, messages: list, max_tokens: int, temperature, reasoning_budget=None):
    if ep.get("kind") == "gemini":
        text = "\n".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))
        gen = {"maxOutputTokens": int(max_tokens), "temperature": 0.2 if temperature is None else temperature}
        return {"contents": [{"role": "user", "parts": [{"text": text}]}], "generationConfig": gen}
    body = {"model": model, "messages": messages, "max_tokens": int(max_tokens)}
    if temperature is not None:
        body["temperature"] = temperature
    if _nvidia_think_budget_on() and _nvidia_uses_think_budget(model):
        if reasoning_budget is not None:   # 261228 S1: 요약 경로는 더 낮은 사고 예산
            _rb = int(reasoning_budget)
        else:
            try:
                _rb = int(os.getenv("FREE_LLM_NVIDIA_REASONING_BUDGET", "512"))
            except ValueError:
                _rb = 512
        if _rb > 0:
            body["reasoning_budget"] = _rb
    return body


def _extract_text(ep: dict, data: dict) -> str:
    if ep.get("kind") == "gemini":
        parts = []
        for c in data.get("candidates") or []:
            for p in ((c.get("content") or {}).get("parts") or []):
                if isinstance(p, dict) and isinstance(p.get("text"), str):
                    parts.append(p["text"])
        return "".join(parts).strip()
    try:
        msg = ((data.get("choices") or [{}])[0].get("message") or {})
    except Exception:
        msg = {}
    _c = str(msg.get("content") or "").strip()
    if _c:
        return _c
    if os.getenv("FREE_LLM_NO_REASONING_ONLY_V1", "1") == "0":
        return str(msg.get("reasoning_content") or "").strip()
    return ""  # 261227: reasoning_content 단독 반환 차단


# ───────── 261230 DIRECT_USAGE_V1: 직통 응답의 provider usage 를 llm-usage 행에 실측으로 남긴다 ─────────
#   문제: llm_proxy 를 안 거치는 호출(직통 폴백·gemini)은 응답의 usage 를 버리고 _rr_log/_usage_log 가
#         in=0·out=글자수/4 추정으로 기록했다(24h study_stage2 in=0 추정 274~275행 = 52%).
#   수정: 응답 JSON 의 usage(llm_proxy._record_usage_line 과 같은 키 우선순위)를 정규화해 돌려주고
#         기록부가 그 값을 그대로 적는다(가짜 수치 0). usage 가 없으면 예전처럼 추정 + est 표식.
#   롤백(1초): FREE_LLM_USAGE_REAL_TOKENS_V1=0 → usage 를 넘겨도 예전처럼 in=0·글자수/4 추정.
def _usage_from_response(data):
    """응답 JSON 의 provider usage 정규화. 반환 {"in": int, "out": int, "cached": int(있을 때만)} 또는 None."""
    try:
        if not isinstance(data, dict):
            return None
        u = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        md = data.get("usageMetadata")
        if isinstance(md, dict):
            u = {**u, **md}
        if isinstance(u.get("usageMetadata"), dict):
            u = {**u, **u["usageMetadata"]}
        def _i(*keys):
            for k in keys:
                v = u.get(k)
                if type(v) is int and v >= 0:
                    return v
                if isinstance(v, str) and v.isdigit():
                    return int(v)
            return None
        tin = _i("prompt_tokens", "promptTokenCount", "input_tokens")
        tout = _i("completion_tokens", "candidatesTokenCount", "output_tokens")
        if tin is None and tout is None:
            return None
        out = {"in": int(tin or 0), "out": int(tout or 0)}
        det = u.get("prompt_tokens_details")
        if isinstance(det, dict) and type(det.get("cached_tokens")) is int:
            out["cached"] = det["cached_tokens"]
        return out
    except Exception:
        return None


def inject_agent_header(headers: dict | None = None, agent: str | None = None) -> dict:
    """모든 호출에 소문자 x-hermes-agent 헤더를 자동 주입한다. 롤백: N100_AGENT_HDR_V2=0."""
    out = dict(headers or {})
    if os.getenv("N100_AGENT_HDR_V2", "1") == "0":
        return out
    existing = next((str(v).strip() for k, v in out.items() if str(k).lower() == "x-hermes-agent" and str(v).strip()), "")
    for k in [k for k in out if str(k).lower() == "x-hermes-agent" and k != "x-hermes-agent"]:
        out.pop(k, None)
    val = existing or str(agent or os.getenv("HERMES_AGENT_NAME") or os.getenv("HERMES_AGENT") or "").strip()
    if not val:
        argv0 = os.path.basename(sys.argv[0] or "") if sys.argv else ""
        val = argv0 if argv0 and argv0 not in ("-c", "-m") else "free_llm_helper"
    out["x-hermes-agent"] = val[:40]
    return out


# ───────── 261228 PROXY_ROUTE_V1: :18081 llm_proxy 경유 + 0.8s 직통 폴백 어댑터 (SPOF 0) ─────────
# 롤백(1초): LLM_PROXY_ROUTE_V1=0 → 아래 경로 전부 건너뛰고 기존 직통 호출 100% 그대로.
# 원칙: 기존 함수 시그니처·반환 키 유지. 프록시 거부/5xx/타임아웃/비JSON → 예외 없이
#       direct_fallback_calls +1 후 기존 직통 경로로 즉시 폴백. 카운터는 state JSON 에 flock 누적.
PROXY_ROUTE_FLAG = "LLM_PROXY_ROUTE_V1"
PROXY_ROUTE_URL = os.environ.get("LLM_PROXY_ROUTE_URL", "http://127.0.0.1:18081")
PROXY_ROUTE_PREFLIGHT_TIMEOUT = float(os.environ.get("LLM_PROXY_ROUTE_PREFLIGHT_TIMEOUT", "0.8"))
PROXY_ROUTE_STATS_PATH = pathlib.Path(os.environ.get(
    "LLM_PROXY_ROUTE_STATS_PATH", "/home/fred9303/.hermes/state/llm_proxy_route_counters.json"))
_PROXY_ROUTE_STATS = {"proxy_calls": 0, "direct_fallback_calls": 0, "proxy_cache_hits": 0}
_PROXY_ROUTE_STATS_LOCK = threading.Lock()


def proxy_route_enabled() -> bool:
    """LLM_PROXY_ROUTE_V1=0/false/off/no → 1초 롤백(기존 직통 경로만)."""
    return os.getenv(PROXY_ROUTE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _proxy_route_bump(key: str, error: str = "") -> None:
    """0토큰 카운터 +1 — 메모리 + state JSON(프로세스 간 flock 누적). 실패해도 본 흐름을 막지 않는다."""
    try:
        with _PROXY_ROUTE_STATS_LOCK:
            _PROXY_ROUTE_STATS[key] = int(_PROXY_ROUTE_STATS.get(key, 0)) + 1
    except Exception:
        pass
    try:
        PROXY_ROUTE_STATS_PATH.parent.mkdir(parents=True, exist_ok=True)
        lock_path = PROXY_ROUTE_STATS_PATH.with_name(PROXY_ROUTE_STATS_PATH.name + ".lock")
        with open(lock_path, "a+") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)
            try:
                cur = {}
                try:
                    cur = json.loads(PROXY_ROUTE_STATS_PATH.read_text(encoding="utf-8"))
                except Exception:
                    cur = {}
                if not isinstance(cur, dict):
                    cur = {}
                cur[key] = int(cur.get(key, 0) or 0) + 1
                cur["last_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
                if error:
                    cur["last_error"] = str(error)[:120]
                tmp = PROXY_ROUTE_STATS_PATH.with_name(
                    PROXY_ROUTE_STATS_PATH.name + ".tmp.%d" % os.getpid())
                tmp.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, PROXY_ROUTE_STATS_PATH)
            finally:
                fcntl.flock(lf, fcntl.LOCK_UN)
    except Exception:
        pass


def proxy_route_stats() -> dict:
    """이 프로세스의 카운터 + state JSON 누적값."""
    out = dict(_PROXY_ROUTE_STATS)
    try:
        disk = json.loads(PROXY_ROUTE_STATS_PATH.read_text(encoding="utf-8"))
        if isinstance(disk, dict):
            out["persisted"] = disk
    except Exception:
        pass
    return out


def _proxy_route_models(timeout: float = PROXY_ROUTE_PREFLIGHT_TIMEOUT):
    """:18081 프리플라이트(GET /v1/models). 0.8초 안에 응답이 없으면 None → 즉시 직통 폴백."""
    try:
        req = urllib.request.Request(PROXY_ROUTE_URL.rstrip("/") + "/v1/models",
                                     headers={"Accept": "application/json"}, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            if getattr(r, "status", 0) != 200:
                return None
            data = json.loads(r.read().decode("utf-8", errors="ignore"))
    except Exception:
        return None
    ids = set()
    for item in (data.get("data") if isinstance(data, dict) else None) or []:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "")
        owner = str(item.get("owned_by") or "")
        if not mid:
            continue
        ids.add(mid)
        if owner and mid.startswith(owner + "/"):
            ids.add(mid[len(owner) + 1:])
    return ids


# ───────── 261228 CODEPACK-TOP2 FREE_LLM_ROUTE_HOLD_V1: 프록시 "제출 후" 실패 시 직통 이중 전송 차단 ─────────
# 롤백(1초): FREE_LLM_ROUTE_HOLD_V1=0(기본 1=ON, 261228-419 실전ON) → 아래 분류·결정을 쓰지 않고 기존(실패 시 직통 폴백) 100% 그대로.
# 결정표는 codex_diff_261228 cp1/router_boot.py 의 route_decision(순수)을 그대로 흡수했다.
# 4갈래: preflight_transport+submitted=False → EXISTING_POLICY_ONLY(기존 직통 폴백 허용)
#        quota/rate_limit → DEFER(직통 재전송 안 함 · 한도 잠금 기록)
#        auth/unknown/post_timeout/post_5xx/invalid_response → HOLD(직통 재전송 금지)
ROUTE_HOLD_FLAG = "FREE_LLM_ROUTE_HOLD_V1"


def route_hold_enabled() -> bool:
    """FREE_LLM_ROUTE_HOLD_V1 기본 1(ON, 261228-419 실전ON). 0/false/off/no 면 기존 동작 100%."""
    return os.getenv(ROUTE_HOLD_FLAG, "1").strip().lower() in ("1", "true", "on", "yes")


def route_decision(event, elapsed_ms):
    """cp1 router_boot.route_decision 순수 결정표(그대로 흡수)."""
    if type(elapsed_ms) is not int or elapsed_ms < 0 or elapsed_ms > 1000: return 'HOLD'
    if not isinstance(event,dict) or event.get('authority') is not True or event.get('budget_ok') is not True: return 'HOLD'
    if event.get('kind') in ('quota','rate_limit','auth','unknown','post_timeout','post_5xx','invalid_response'):
        return 'DEFER' if event.get('kind') in ('quota','rate_limit') else 'HOLD'
    if event.get('kind')=='preflight_transport' and event.get('submitted') is False: return 'EXISTING_POLICY_ONLY'
    return 'HOLD'


def _proxy_route_http_kind(code) -> str:
    """프록시 HTTP 오류 코드 → 계약 kind(429=rate_limit, 402=quota, 401/403=auth, 5xx=post_5xx, 그 외 unknown)."""
    try:
        code = int(code)
    except Exception:
        return "unknown"
    if code == 429: return "rate_limit"
    if code == 402: return "quota"
    if code in (401, 403): return "auth"
    if 500 <= code <= 599: return "post_5xx"
    return "unknown"


def _proxy_route_hold_result(eid: str, model: str, event: dict, ms: int):
    """계약 결정 적용 — HOLD/DEFER 이면 직통 재전송 대신 돌려줄 실패 dict, 통과(EXISTING_POLICY_ONLY)면 None."""
    _t_dec0 = time.monotonic()
    try:
        if not route_hold_enabled():
            return None
        if not isinstance(event, dict) or not event:
            event = {"kind": "unknown", "authority": True, "budget_ok": True}
        dec = route_decision(event, int((time.monotonic() - _t_dec0) * 1000))
        if dec == "EXISTING_POLICY_ONLY":
            return None
        kind = str(event.get("kind") or "unknown")
        code = event.get("status")
        code = code if isinstance(code, int) and not isinstance(code, bool) else None
        _proxy_route_bump("route_hold_calls" if dec == "HOLD" else "route_defer_calls", kind)
        if dec == "DEFER":
            try:
                circuit_record(eid, False, code if code is not None else 429)
                _record_router_limit_lock(eid, model, code if code is not None else 429, "proxy_route_" + kind)
            except Exception:
                pass
        try:
            _bump(False)
        except Exception:
            pass
        return {"ok": False, "text": "", "status": code, "ms": ms,
                "error": "proxy_route_%s:%s" % (dec.lower(), kind),
                "route_decision": dec, "route_kind": kind}
    except Exception:
        return {"ok": False, "text": "", "status": None, "ms": ms,
                "error": "proxy_route_hold:unknown", "route_decision": "HOLD", "route_kind": "unknown"}


def _proxy_route_raw(eid: str, model: str, payload: dict, timeout: int = DEFAULT_TIMEOUT,
                     agent: str | None = None, decision_out: dict | None = None, ticket_id=None):
    """:18081 /v1/chat/completions 경유 1회. 성공 시 응답 원문(str), 실패 시 None(직통 폴백).
    261228 FREE_LLM_ROUTE_HOLD_V1: decision_out 이 주어지면 실패 갈래(kind/submitted/status)를 적어 둔다."""
    def _note(kind, submitted, status=None):
        if isinstance(decision_out, dict):
            decision_out.clear()
            decision_out.update({"kind": kind, "submitted": submitted, "status": status,
                                 "authority": True, "budget_ok": True})
    strict = (os.getenv("HERMES_L6") == "1" and os.getenv("L6_PHASE") == "1" and os.getenv("ENV") != "0")
    if strict:
        from zr_modules.llm_pipeline_v1 import _l6_headers, _l6_post
        l6_headers = _l6_headers(payload,PROXY_ROUTE_URL,ticket_id)
    ids = _proxy_route_models()
    if ids is None:
        _note("preflight_transport", False)
        _proxy_route_bump("direct_fallback_calls", "preflight_failed")
        return None
    if model not in ids:
        _note("preflight_transport", False)
        _proxy_route_bump("direct_fallback_calls", "model_not_registered:" + str(eid))
        return None
    headers = inject_agent_header(
        {"Content-Type": "application/json", "User-Agent": "Hermes-Free/1.0"}, agent=agent)
    if os.getenv("ENV") != "0" and _flh_flag_on("ASTRA_PROXY_TICKET_V1"):
        tid = _b3_llm_fields(ticket_id).get("ticket", "")
        if tid and tid.isascii() and tid.isprintable() and tid.upper() not in ("-", "UNKNOWN"):
            headers["x-hermes-ticket-id"] = tid
    try:
        req = urllib.request.Request(
            PROXY_ROUTE_URL.rstrip("/") + "/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=({**headers,**l6_headers} if strict else headers), method="POST")
        with (_l6_post if strict else urllib.request.urlopen)(req, timeout=max(float(timeout or 0), 1.0)) as r:
            if getattr(r, "status", 0) != 200:
                _note(_proxy_route_http_kind(getattr(r, "status", 0)), True, getattr(r, "status", 0))
                _proxy_route_bump("direct_fallback_calls", "http_%s" % getattr(r, "status", 0))
                return None
            raw = r.read().decode("utf-8", errors="ignore").strip()
            cache_hdr = str(r.headers.get("X-Hermes-Cache") or "").lower()
    except urllib.error.HTTPError as exc:
        try: _eb = exc.read().decode("utf-8", "ignore").lower()
        except Exception: _eb = ""
        # 261228 FEEL-D: 프록시 제출 전 503(queue full/timeout·circuit-open·shutting down 등)은 직통 폴백 허용, 제출 후(all candidates failed)만 post_5xx→HOLD
        _pre = int(getattr(exc, "code", 0) or 0) == 503 and any(_m in _eb for _m in ("proxy queue", "shutting down", "empty_guard", "model not registered", "no available providers", "circuit-open", "inflight limit", "provider_degraded"))
        _note("preflight_transport" if _pre else _proxy_route_http_kind(exc.code), not _pre, exc.code)
        _proxy_route_bump("direct_fallback_calls", ("pre_%s" if _pre else "http_%s") % exc.code)
        return None
    except Exception as exc:  # noqa: BLE001 — 프록시 장애는 직통 폴백으로 흡수
        _emsg = str(exc).lower()
        _kind = "post_timeout" if (isinstance(exc, TimeoutError) or "timed out" in _emsg or "timeout" in _emsg) else "unknown"
        _note(_kind, True)
        _proxy_route_bump("direct_fallback_calls", type(exc).__name__)
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("choices"):
            raise ValueError("no_choices")
    except Exception:
        _note("invalid_response", True, 200)
        _proxy_route_bump("direct_fallback_calls", "invalid_response")
        return None
    if isinstance(decision_out, dict):
        decision_out.clear()
        decision_out.update({"kind": "ok", "submitted": True, "status": 200})
        decision_out["cache_hit"] = (cache_hdr == "hit")   # 261228 USAGE_PROXY_DEDUP: 캐시 히트 응답은 프록시가 usage 행을 안 남김
    _proxy_route_bump("proxy_calls")
    if cache_hdr == "hit":
        _proxy_route_bump("proxy_cache_hits")
    return raw


# ───────── 261228 RETRY_GUARD_V1: 무료 LLM 중복 재호출 차단 (KODEX3 V1.1 retry_guard 흡수) ─────────
# 롤백(1초): RETRY_GUARD_V1=0 → 아래 가드 전부 비활성(기존 재시도 루프·기존 플래그 100% 그대로).
# 원칙: retry_guard.py 의 순수 판정기(retry_decision)를 헬퍼에 흡수한다. 첫 시도 1회를 원장에
#       원자 예약(pending)하고, EMPTY_AGENT·HTTP_429·TIMEOUT·schema 실패 뒤 같은 서명 재호출은
#       적격 release 가 없으면 HOLD 한다(새 요청으로 우회 금지). 실제 결과(COMMITTED)면 기록만 남기고
#       다음 새 호출은 막지 않는다. 제안 release 는 아직 원천이 없어 None(보수적 차단)만 넘긴다.
# 보존: LLM_PROXY_ROUTE_V1·FREE_LLM_KEYSLOT_ROTATE_V1·FREE_LLM_JSON_REPAIR_V1·FREE_LLM_SKIP_DISABLED_V1·
#       LLM_BACKOFF_MAX_RETRY·LLM_429_RETRY 경로는 건드리지 않는다(키슬롯 회전은 가드 우회 예약).
RETRY_GUARD_FLAG = "RETRY_GUARD_V1"
RETRY_GUARD_PATH = pathlib.Path(os.environ.get(
    "FREE_LLM_RETRY_GUARD_PATH", "/home/fred9303/.hermes/state/free_llm_retry_guard.json"))
try:
    RETRY_GUARD_TTL_SEC = float(os.environ.get("FREE_LLM_RETRY_GUARD_TTL", "120"))
except ValueError:
    RETRY_GUARD_TTL_SEC = 120.0
_RETRY_GUARD_BLOCK = {"EMPTY_AGENT", "HTTP_429", "TIMEOUT", "INPUT_SCHEMA_ERR", "OUTCOME_UNKNOWN"}
_RETRY_GUARD_MAX_ROWS = 300
_RETRY_GUARD_LOCK = threading.Lock()


def retry_guard_enabled() -> bool:
    """RETRY_GUARD_V1=0/false/off/no → 1초 롤백(기존 재시도 100% 그대로)."""
    return os.getenv(RETRY_GUARD_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _rg_word(s):
    return isinstance(s, str) and bool(s.strip())


def _rg_sha(s):
    return isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s) is not None


def _rg_numeric(x):
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except (OverflowError, TypeError):
        return False


def retry_guard_decision(expected, history, *, outcome, release, now, max_attempts):
    """KODEX3 V1.1 retry_guard.py retry_decision 흡수(순수 판정·네트워크 0·원장 쓰기 0)."""
    def hold(reason):
        return {"allow_provider_call": False, "status": "HOLD", "reason": reason}
    try:
        if (not isinstance(expected, dict) or not _rg_word(expected.get("request_id"))
                or not _rg_sha(expected.get("input_sha"))
                or type(expected.get("generation")) is not int or expected["generation"] < 0
                or type(max_attempts) is not int or max_attempts < 1 or not _rg_numeric(now)):
            return hold("INVALID_CONTEXT")
        if not isinstance(history, list) or outcome not in ("NOT_SENT", "NOT_COMMITTED", "COMMITTED", "UNKNOWN"):
            return hold("MISSING_CANONICAL_OUTCOME")
        if outcome == "COMMITTED":
            return {"allow_provider_call": False, "status": "RETURN_EXISTING_RESULT", "reason": "ALREADY_COMMITTED"}
        if outcome == "UNKNOWN":
            return hold("RECONCILE_ORIGINAL_REQUEST")
        ids = set()
        for h in history:
            if any(type(h.get(k)) is not type(expected[k]) or h.get(k) != expected[k]
                   for k in ("request_id", "input_sha", "generation")):
                return hold("IDENTITY_MISMATCH")
            if not _rg_word(h.get("attempt_id")) or h["attempt_id"] in ids:
                return hold("ATTEMPT_LEDGER_CONFLICT")
            ids.add(h["attempt_id"])
            if not _rg_word(h.get("reason")) or not _rg_numeric(h.get("at")) or h["at"] > now:
                return hold("ATTEMPT_EVIDENCE_MISSING")
        if len(ids) >= max_attempts:
            return hold("ATTEMPT_BUDGET_EXHAUSTED")
        if not history:
            if outcome != "NOT_SENT":
                return hold("MISSING_ATTEMPT_LEDGER")
            return {"allow_provider_call": True, "status": "RESERVE_ONCE", "reason": "FIRST_ATTEMPT"}
        if outcome != "NOT_COMMITTED":
            return hold("OUTCOME_LEDGER_INCONSISTENT")
        latest = max(history, key=lambda h: h["at"])
        if latest["reason"] not in _RETRY_GUARD_BLOCK:
            return hold("UNCLASSIFIED_RETRY_REASON")
        if (not isinstance(release, dict)
                or not all(type(release.get(k)) is type(expected[k]) and release.get(k) == expected[k]
                           for k in ("request_id", "input_sha", "generation"))
                or release.get("attempt_id") != latest["attempt_id"]
                or release.get("retry_safe") is not True
                or not _rg_word(release.get("release_event_id"))
                or not _rg_numeric(release.get("not_before"))
                or not _rg_numeric(release.get("expires_at"))
                or not latest["at"] <= release["not_before"] <= now <= release["expires_at"]):
            return hold("RETRY_BLOCKED_SAME_SIG")
        if latest["reason"] == "INPUT_SCHEMA_ERR":
            return hold("CORRECT_INPUT_THROUGH_OFFICIAL_INTAKE")
        return {"allow_provider_call": True, "status": "RESERVE_ONCE",
                "reason": "VERIFIED_RELEASE", "release_event_id": release["release_event_id"]}
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        return hold("MALFORMED_RECEIPT")


@contextlib.contextmanager
def _retry_guard_flock():
    with _RETRY_GUARD_LOCK:
        try:
            lock_path = RETRY_GUARD_PATH.with_name(RETRY_GUARD_PATH.name + ".lock")
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            lf = open(lock_path, "a+")
        except Exception:
            yield
            return
        try:
            fcntl.flock(lf, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(lf, fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                lf.close()
            except Exception:
                pass


def _rg_ledger_load():
    try:
        d = json.loads(RETRY_GUARD_PATH.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("requests"), dict):
            return d
    except Exception:
        pass
    return {"version": 1, "requests": {}}


def _rg_ledger_save(data):
    try:
        RETRY_GUARD_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = RETRY_GUARD_PATH.with_name(RETRY_GUARD_PATH.name + ".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, RETRY_GUARD_PATH)
    except Exception:
        pass


def _rg_trim(data, now):
    try:
        reqs = data.get("requests")
        if not isinstance(reqs, dict):
            data["requests"] = {}
            return
        ttl = RETRY_GUARD_TTL_SEC if RETRY_GUARD_TTL_SEC > 0 else 120.0
        dead = [k for k, r in reqs.items()
                if not isinstance(r, dict) or (now - float(r.get("updated_at") or r.get("created_at") or 0)) > 4 * ttl]
        for k in dead:
            reqs.pop(k, None)
        if len(reqs) > _RETRY_GUARD_MAX_ROWS:
            ordered = sorted(reqs.items(), key=lambda kv: float((kv[1] or {}).get("updated_at") or 0))
            for k, _ in ordered[: len(reqs) - _RETRY_GUARD_MAX_ROWS]:
                reqs.pop(k, None)
    except Exception:
        pass


def _rg_identity(eid, model, messages, max_tokens, temperature, now):
    try:
        msg_canon = json.dumps(messages, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    except Exception:
        msg_canon = repr(messages)
    input_sha = hashlib.sha256(msg_canon.encode("utf-8", "ignore")).hexdigest()
    sig = "|".join([str(eid or ""), str(model or ""), input_sha, str(int(max_tokens or 0)), str(temperature)])
    request_id = "fllm-" + hashlib.sha256(sig.encode("utf-8", "ignore")).hexdigest()[:24]
    ttl = RETRY_GUARD_TTL_SEC if RETRY_GUARD_TTL_SEC > 0 else 120.0
    return {"request_id": request_id, "input_sha": input_sha, "generation": int(float(now) // ttl)}


def _rg_new_attempt_id(n, now):
    return "a%d-%d-%d" % (n, os.getpid(), int(float(now) * 1000) % 100000000)


def _retry_guard_begin(eid, model, messages, max_tokens, temperature, max_attempts, now=None):
    """첫 provider 호출 전 원자 예약. 반환 state(allowed/decision/expected/attempt_id)."""
    now = time.time() if now is None else float(now)
    exp0 = _rg_identity(eid, model, messages, max_tokens, temperature, now)
    rid = exp0["request_id"]
    ttl = RETRY_GUARD_TTL_SEC if RETRY_GUARD_TTL_SEC > 0 else 120.0
    with _retry_guard_flock():
        data = _rg_ledger_load()
        rec = data["requests"].get(rid)
        if isinstance(rec, dict):
            upd = float(rec.get("updated_at") or rec.get("created_at") or 0)
            if rec.get("status") == "COMMITTED" or (now - upd) > ttl:
                data["requests"].pop(rid, None)
                rec = None
        if not isinstance(rec, dict):
            rec = {
                "request_id": rid, "input_sha": exp0["input_sha"], "generation": exp0["generation"],
                "endpoint": eid, "model": model, "created_at": now, "updated_at": now,
                "status": "OPEN", "attempts": [], "pending": None,
            }
            data["requests"][rid] = rec
            history, outcome = [], "NOT_SENT"
        else:
            history = list(rec.get("attempts") or [])
            if rec.get("pending"):
                outcome = "UNKNOWN"
            elif history and history[-1].get("outcome") == "UNKNOWN":
                outcome = "UNKNOWN"
            elif history:
                outcome = "NOT_COMMITTED"
            else:
                outcome = "NOT_SENT"
        expected = {"request_id": rec["request_id"], "input_sha": rec["input_sha"],
                    "generation": int(rec.get("generation") or 0)}
        dec = retry_guard_decision(expected, list(history), outcome=outcome, release=None,
                                   now=now, max_attempts=max_attempts)
        allowed = dec.get("allow_provider_call") is True
        state = {"allowed": allowed, "decision": dec, "expected": expected,
                 "endpoint": eid, "model": model, "attempt_id": None, "max_attempts": max_attempts}
        if allowed:
            aid = _rg_new_attempt_id(len(history) + 1, now)
            rec["pending"] = {"attempt_id": aid, "at": now}
            state["attempt_id"] = aid
        else:
            rec["last_decision"] = dec
            rec["last_reason"] = dec.get("reason")
        rec["updated_at"] = now
        _rg_trim(data, now)
        _rg_ledger_save(data)
        return state


def _retry_guard_finish(state, reason, outcome, now=None):
    """현재 예약된(pending) 시도를 원장에 결과로 확정한다(이미 확정됐으면 no-op)."""
    if not isinstance(state, dict) or not state.get("attempt_id"):
        return
    aid = state["attempt_id"]
    now = time.time() if now is None else float(now)
    exp = state["expected"]
    with _retry_guard_flock():
        data = _rg_ledger_load()
        rec = data["requests"].get(exp["request_id"])
        if not isinstance(rec, dict):
            rec = {
                "request_id": exp["request_id"], "input_sha": exp["input_sha"],
                "generation": exp["generation"], "endpoint": state.get("endpoint"),
                "model": state.get("model"), "created_at": now, "updated_at": now,
                "status": "OPEN", "attempts": [], "pending": None,
            }
            data["requests"][exp["request_id"]] = rec
        pend = rec.get("pending") if isinstance(rec.get("pending"), dict) else {}
        at = pend.get("at", now) if pend.get("attempt_id") == aid else now
        try:
            at = float(at)
        except (TypeError, ValueError):
            at = now
        if at > now:
            at = now
        rec.setdefault("attempts", []).append({
            "request_id": exp["request_id"], "input_sha": exp["input_sha"],
            "generation": exp["generation"], "attempt_id": aid,
            "reason": str(reason or "UNKNOWN")[:40], "at": at,
            "outcome": str(outcome or "NOT_COMMITTED"), "endpoint": state.get("endpoint"),
            "model": state.get("model"), "finished_at": now,
        })
        if pend.get("attempt_id") == aid:
            rec.pop("pending", None)
        rec["status"] = "COMMITTED" if outcome == "COMMITTED" else "OPEN"
        rec["last_reason"] = str(reason or "UNKNOWN")[:40]
        rec["updated_at"] = now
        _rg_trim(data, now)
        _rg_ledger_save(data)
    state["attempt_id"] = None


def _retry_guard_retry(state, reason, outcome, now=None):
    """실패한 현재 시도를 확정한 뒤 같은 서명 재시도 허용 여부를 가드로 판정한다."""
    if not isinstance(state, dict):
        return True
    now = time.time() if now is None else float(now)
    _retry_guard_finish(state, reason, outcome, now)
    exp = state["expected"]
    with _retry_guard_flock():
        data = _rg_ledger_load()
        rec = data["requests"].get(exp["request_id"])
        if not isinstance(rec, dict):
            return False
        history = list(rec.get("attempts") or [])
        if rec.get("pending"):
            g_outcome = "UNKNOWN"
        elif history and history[-1].get("outcome") == "UNKNOWN":
            g_outcome = "UNKNOWN"
        elif history:
            g_outcome = "NOT_COMMITTED"
        else:
            g_outcome = "NOT_SENT"
        dec = retry_guard_decision(exp, history, outcome=g_outcome, release=None,
                                   now=now, max_attempts=int(state.get("max_attempts") or 1))
        allowed = dec.get("allow_provider_call") is True
        state["decision"] = dec
        if allowed:
            aid = _rg_new_attempt_id(len(history) + 1, now)
            rec["pending"] = {"attempt_id": aid, "at": now}
            state["attempt_id"] = aid
        rec["last_decision"] = dec
        rec["last_reason"] = dec.get("reason")
        rec["updated_at"] = now
        _rg_trim(data, now)
        _rg_ledger_save(data)
        return allowed


def _retry_guard_force_reserve(state, reason, outcome, now=None):
    """기존 FREE_LLM_KEYSLOT_ROTATE_V1 회전 전용: 가드 판정 없이 다음 키슬롯 시도를 예약한다."""
    if not isinstance(state, dict):
        return
    now = time.time() if now is None else float(now)
    _retry_guard_finish(state, reason, outcome, now)
    exp = state["expected"]
    with _retry_guard_flock():
        data = _rg_ledger_load()
        rec = data["requests"].get(exp["request_id"])
        if not isinstance(rec, dict):
            return
        aid = _rg_new_attempt_id(len(rec.get("attempts") or []) + 1, now)
        rec["pending"] = {"attempt_id": aid, "at": now}
        rec["updated_at"] = now
        _rg_trim(data, now)
        _rg_ledger_save(data)
        state["attempt_id"] = aid


def _rg_is_timeout_exc(exc):
    try:
        if isinstance(exc, TimeoutError):
            return True
        nm = type(exc).__name__.lower()
        if "timeout" in nm:
            return True
        reason = getattr(exc, "reason", None)
        if reason is not None and reason is not exc:
            if "timeout" in type(reason).__name__.lower() or "timed out" in str(reason).lower():
                return True
        return "timed out" in str(exc).lower() or "timeout" in str(exc).lower()
    except Exception:
        return False


def _rg_http_reason(code):
    try:
        c = int(code)
    except (TypeError, ValueError):
        return "HTTP_ERR"
    if c == 429:
        return "HTTP_429"
    if c in (400, 422):
        return "INPUT_SCHEMA_ERR"
    return "HTTP_%d" % c


def _l6_admit():
    """Per-entry opt-in for observation only. No cached state or worker mutation."""
    if os.getenv("HERMES_L6", "0") != "1":
        return False
    import stat
    try:
        fd = os.open(os.path.expanduser("~/.hermes/state/HERMES_L6.flag"),
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            st = os.fstat(fd)
            return (stat.S_ISREG(st.st_mode) and st.st_uid == os.geteuid()
                    and not st.st_mode & 0o022 and os.read(fd, 3) in (b"1", b"1\n"))
        finally:
            os.close(fd)
    except (OSError, AttributeError):
        return False


def _l6_keys(packets, eid):
    if type(packets) is not dict or not _l6_admit():
        return {}
    import re
    p = packets.get(eid)
    if type(p) is not dict:
        return {}
    snap = p.copy()
    keys = ("task_id", "run_id", "call_id", "payload_sha")
    if "ticket_id" in snap:
        keys += ("ticket_id",)
    if not all(type(snap.get(k)) is str and snap[k].strip() and snap[k].isprintable()
               and len(snap[k]) <= 256 and snap[k].strip().upper() not in ("UNKNOWN", "-") for k in keys):
        return {}
    if not re.fullmatch("[0-9a-f]{64}", snap["payload_sha"]):
        return {}
    return {k: snap[k] for k in keys}


# 261231 SLOT3 FREE_LLM_L6_BIND_V1: 상위 호출부(_chain_call·_d10_rr·call_role_detail)가 받은
#   l6_packets/L6 binding 을 _call_endpoint·_usage_log·_rr_log 로 넘기는 스위치(기본 1 · =0 1초 롤백).
#   HERMES_L6!=1 이면 _l6_keys 가 {} 를 돌려주므로 기존 호출 동작·로그는 100% 그대로다.
_L6_BIND_ENV = "FREE_LLM_L6_BIND_V1"


def _l6_bind_on() -> bool:
    """FREE_LLM_L6_BIND_V1=0 이면 상위 호출부 L6 바인딩 전달을 끈다(1초 롤백)."""
    return os.getenv(_L6_BIND_ENV, "1").strip() != "0"


def _l6_bind_for(l6_packets, l6_binding, eid):
    """l6_packets(eid별 패킷 dict) 또는 l6_binding(단건 패킷)에서 eid 바인딩을 꺼낸다.
    롤백 스위치·미승인(HERMES_L6!=1)·형식불량이면 None → 하위호환(기존과 동일)."""
    if not _l6_bind_on():
        return None
    try:
        _eid = _norm_eid(eid)
        if isinstance(l6_packets, dict):
            return (_l6_keys(l6_packets, _eid) or _l6_keys(l6_packets, eid) or None)
        if isinstance(l6_binding, dict):
            return _l6_keys({_eid: l6_binding}, _eid) or None
    except Exception:
        return None
    return None


def _call_endpoint(eid: str, messages: list, model: str | None = None, max_tokens: int = 400,
                   timeout: int = DEFAULT_TIMEOUT, public_data: bool = False,
                   force: bool = False, temperature=None, agent: str | None = None,
                   reasoning_budget: int | None = None, ticket_id=None, *,
                   task_id=None, run_id=None, call_id=None, payload_sha=None,
                   l6_binding=None) -> dict:
    """단일 무료 엔드포인트 호출. 예외를 던지지 않고 결과 dict를 돌려준다."""
    eid = _norm_eid(eid)
    table, _order = _endpoint_table()
    ep = table.get(eid)
    t0 = time.time()
    if not ep:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "unknown_endpoint"}
    if ep.get("disabled"):
        return {"ok": False, "text": "", "status": None, "ms": 0,
                "error": "disabled:" + str(ep.get("disabled_reason") or "disabled")[:80]}
    if ep.get("public_data_only") and not public_data:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "public_data_only"}
    # === LLM_PROXY_GUARD_V1 (261227-ABSORB): 유료/미등재 차단 · RPD 일일 리셋 잠금 · error_hash 중단 ===
    _g_caller = str(agent or "free_llm_helper")
    if _guard is not None and _guard.enabled():
        _g_model = model or (ep.get("models") or [""])[0]
        if _g_model and not _guard.is_model_allowed(eid, _g_model):
            return {"ok": False, "text": "", "status": None, "ms": 0,
                    "error": f"FreeOnlyViolation: {eid}/{_g_model} not in ALLOWED_FREE_MODELS"}
        if not force and _g_model and _guard.rpd_blocked(eid, _g_model):
            return {"ok": False, "text": "", "status": None, "ms": 0,
                    "error": "rpd_exhausted: RPD_EXHAUSTED (일일 리셋 대기)", "skipped": True}
        if not force and _guard.error_loop_tripped(_g_caller):
            return {"ok": False, "text": "", "status": None, "ms": 0, "skipped": True,
                    "error": "error_hash_stop: 같은 오류 3회 연속 — 상위 큐로 에스컬레이션"}
    # === /LLM_PROXY_GUARD_V1 ===
    _circ_ok, _circ_reason, _circ_probe = circuit_allow(eid, force=force)
    if not _circ_ok:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": _circ_reason, "skipped": True}
    if not force and not _circ_probe and circuit_open(eid):
        circuit_record(eid, False, None)   # 단기 회로로 건너뛴 요청도 운영 실패율과 같은 셈법으로 센다
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "circuit_open", "skipped": True}
    model = model or (ep.get("models") or [""])[0]
    if not model:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "no_model"}
    if not force and model_quarantined(eid, model) > 0:
        if not _empty_model_guard_enabled():
            circuit_record(eid, False, None)   # 261228 SLOT3: 모델 격리 건너뜀을 제공자 회로 실패로 재집계하지 않는다
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "model_quarantined", "skipped": True}
    # 261227-448 FREE_LLM_KEYSLOT_ROTATE_V1: 다중 키 슬롯 제공자는 쿨다운 아닌 슬롯부터 시작한다(롤백=0 이면 기존 그대로)
    _ks_rot_on = bool(keyslot_rotate_enabled() and not ep.get("keyless"))
    _ks_slot, _ks_tried, _ks_rot_done, _ks_rot_cap = None, set(), 0, 0
    if _ks_rot_on:
        _ks_slots = _keyslot_env_names(eid, ep)
        if len(_ks_slots) >= 2:
            _ks_slot, _ks_pick_key = _keyslot_pick(eid, ep)
            if _ks_slot is None and force and _ks_slots:
                # 진단(force) 호출은 쿨다운 중이어도 첫 슬롯으로 찔러 본다
                _ks_slot = _ks_slots[0]
                _ks_pick_key = _load_env_key(_ks_slots[0])
            if _ks_slot is None:
                return {"ok": False, "text": "", "status": None, "ms": 0, "error": "keyslot_cooldown", "skipped": True}
            key = _ks_pick_key
            try:
                _ks_rot_cap = max(0, int(os.getenv("FREE_LLM_KEYSLOT_MAX_ROTATE", "12")))
            except ValueError:
                _ks_rot_cap = 12
        else:
            _ks_rot_on = False   # 슬롯 1개(또는 키 없음) → 기존 경로 100% 그대로
    if not _ks_rot_on:
        key = "" if ep.get("keyless") else _load_env_key(str(ep.get("key_env") or ""))
    if not ep.get("keyless") and not key:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "missing_key:" + str(ep.get("key_env") or "")}
    headers = {"Content-Type": "application/json", "User-Agent": "Hermes-Free/1.0"}
    if key and ep.get("kind") != "gemini":
        # Gemini 는 ?key= 쿼리 인증만 받는다(Authorization 헤더 동반 시 401).
        headers["Authorization"] = "Bearer " + key
    for k, v in (ep.get("extra_headers") or {}).items():
        headers[str(k)] = str(v)
    headers = inject_agent_header(headers, agent=agent)
    url = _build_url(ep, model, key)
    payload = _payload_for(ep, model, messages, max_tokens, temperature, reasoning_budget=reasoning_budget)
    raw = None
    _via_proxy_logged = False   # 261228 FREE_LLM_USAGE_PROXY_DEDUP_V1: llm_proxy 가 실측 usage 행을 이미 남긴 호출인지
    # 261228 PROXY_ROUTE_V1: :18081 llm_proxy 경유 (롤백 LLM_PROXY_ROUTE_V1=0, 실패 시 카운터+1 후 직통 폴백)
    if proxy_route_enabled() and ep.get("kind") != "gemini" and not ep.get("keyless"):
        _route_dec_out = {}
        raw = _proxy_route_raw(eid, model, payload, timeout=timeout, agent=agent, decision_out=_route_dec_out, ticket_id=ticket_id)
        _via_proxy_logged = bool(raw is not None and _route_dec_out.get("kind") == "ok" and not _route_dec_out.get("cache_hit"))
        # 261228 CODEPACK-TOP2 FREE_LLM_ROUTE_HOLD_V1: 프록시 "제출 후" 실패는 직통 재전송(이중 전송) 금지.
        # 0(off)이면 _route_dec_out 을 무시해 위 호출과 동작이 100% 같다.
        if raw is None and route_hold_enabled():
            _hold_res = _proxy_route_hold_result(eid, model, _route_dec_out, int((time.time() - t0) * 1000))
            if _hold_res is not None:
                return _hold_res
    if (os.getenv("HERMES_L6") == "1" and os.getenv("L6_PHASE") == "1" and os.getenv("ENV") != "0") and raw is None:
        return {"ok":False,"text":"","error":"L6_PROXY_ONLY","ms":0,"status":None}
    # 28) 통신 지수 백오프: 일시 네트워크 오류만 2s→4s→8s 로 최대 3회 재시도
    try:
        max_retry = int(os.getenv("LLM_BACKOFF_MAX_RETRY", "3")) if _llm_guard_enabled() else 0
        backoff_base = float(os.getenv("LLM_BACKOFF_BASE_SEC", "2"))
    except ValueError:
        max_retry, backoff_base = 3, 2.0
    attempts = 1 + max(0, max_retry)
    attempt = -1
    # 261228 RETRY_GUARD_V1: 첫 시도 원자 예약(중복 서명이면 HOLD·호출 0). 롤백=0 이면 state None.
    _rg_state = None
    if retry_guard_enabled() and not force and raw is None:
        try:
            _rg_max = attempts + (int(_ks_rot_cap) if _ks_rot_on else 0)
            _rg_state = _retry_guard_begin(eid, model, messages, max_tokens, temperature, _rg_max, now=time.time())
        except Exception:
            _rg_state = None
        if _rg_state is not None and not _rg_state.get("allowed"):
            _dec = _rg_state.get("decision") or {}
            return {"ok": False, "text": "", "status": None, "ms": int((time.time() - t0) * 1000),
                    "error": "retry_guard: HOLD(%s)" % str(_dec.get("reason") or "BLOCKED"),
                    "retry_guard": _dec, "skipped": True}
    while raw is None and attempt + 1 < attempts:   # 261227-448: 슬롯 회전은 attempt 를 되돌려 기존 재시도 예산을 쓰지 않는다
        attempt += 1
        try:
            req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                         headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8", errors="ignore").strip()
            break
        except urllib.error.HTTPError as exc:
            ms = int((time.time() - t0) * 1000)
            try:
                snippet = exc.read()[:120].decode("utf-8", "replace").replace("\n", " ")
            except Exception:
                snippet = ""
            try:  # 261227 ROUTER_LIMIT_SPLIT_V1: 일시/진짜 한도 판별용 헤더(재시도 분기와 무관하게 먼저 읽는다)
                _ra_hdr = exc.headers.get("Retry-After") if exc.headers else None
            except Exception:
                _ra_hdr = None
            # 261227-448 FREE_LLM_KEYSLOT_ROTATE_V1: 429 를 맞은 슬롯만 쿨다운하고 같은 provider 다음 슬롯으로 즉시 회전
            #  (슬롯이 남아 있을 때만 — 회로·모델가드·ROUTER_LIMIT_LOCK 기록은 모든 슬롯 소진 뒤 기존 경로가 그대로 한다)
            if exc.code == 429 and _ks_rot_on and _ks_rot_done < _ks_rot_cap:
                _keyslot_mark(eid, _ks_slot, retry_after=_keyslot_retry_after(exc.headers))
                _ks_tried.add(_ks_slot)
                _ks_next, _ks_next_key = _keyslot_pick(eid, ep, exclude=_ks_tried)
                if _ks_next:
                    _ks_rot_done += 1
                    _ks_slot = _ks_next
                    key = _ks_next_key
                    if key and ep.get("kind") != "gemini":
                        headers["Authorization"] = "Bearer " + key
                    url = _build_url(ep, model, key)
                    if _rg_state is not None:
                        try:
                            _retry_guard_force_reserve(_rg_state, "HTTP_429", "NOT_COMMITTED", now=time.time())
                        except Exception:
                            pass
                    attempt -= 1   # 슬롯 회전은 기존 재시도 예산(attempts)을 쓰지 않는다
                    continue
            # 261225-P1-LOAD-DISTRIBUTE-0TOK: 429/503 은 안전 지수 백오프로 잠깐 재시도
            # (기본 2회 · 최대 10초, Retry-After 존중). 롤백: LLM_429_RETRY=0.
            # 261228 SLOT3 FREE_LLM_429_QUOTA_FASTFAIL_V1: 쿼터소진 429는 재시도 없이 아래 기록 경로로.
            _quota_429_fastfail = False
            if exc.code == 429 and _quota_429_fastfail_enabled() and _llm_guard_enabled():
                if _quota_exhausted_detail(snippet) or (
                        _guard is not None and _guard.enabled() and _guard.detect_rpd(exc.code, snippet)):
                    _quota_429_fastfail = True
            if (exc.code in (429, 503) and _llm_guard_enabled() and os.getenv("LLM_429_RETRY", "1") != "0"
                    and not _quota_429_fastfail):
                try:
                    _max429 = int(os.getenv("LLM_429_MAX_RETRY", "2"))
                except ValueError:
                    _max429 = 2
                if attempt < _max429 and attempt + 1 < attempts:
                    _rg_ok429 = True
                    if _rg_state is not None:
                        try:
                            _rg_ok429 = _retry_guard_retry(_rg_state, "HTTP_429", "NOT_COMMITTED", now=time.time())
                        except Exception:
                            _rg_ok429 = False
                    if _rg_ok429:
                        try:
                            _ra = float(exc.headers.get("Retry-After") or 0)
                        except Exception:
                            _ra = 0.0
                        _wait429 = min(10.0, max(_ra, _wish4_retry_delay(attempt, backoff_base)))
                        try:
                            _BACKOFF_SLEEP(_wait429)
                        except Exception:
                            pass
                        continue
            _record_circuit(eid, exc.code)
            _model_guard_record(eid, model, False, exc.code, snippet)
            circuit_record(eid, False, exc.code)
            if _is_limit_signal(exc.code, snippet):
                _record_router_limit_lock(eid, model, exc.code, snippet, retry_after=_ra_hdr)  # 261227 ROUTER_LIMIT_LOCK_V1 + SPLIT_V1
            try:  # 261227-ABSORB-LLM-PROXY-GUARD: RPD_EXHAUSTED 기록 + error_hash 3회 연속 중단 추적
                if _guard is not None and _guard.enabled():
                    if _guard.detect_rpd(exc.code, snippet):
                        _guard.record_rpd_exhausted(eid, model, snippet)
                    _guard.note_error(_g_caller, "HTTP %s: %s" % (exc.code, snippet))
            except Exception:
                pass
            if _rg_state is not None:
                try:
                    _retry_guard_finish(_rg_state, _rg_http_reason(exc.code), "NOT_COMMITTED", now=time.time())
                except Exception:
                    pass
            _bump(False)
            return {"ok": False, "text": "", "status": exc.code, "ms": ms,
                    "error": f"HTTP {exc.code}: {snippet}"}
        except Exception as exc:  # noqa: BLE001 — 헬퍼는 절대 예외를 밖으로 던지지 않는다
            _rg_to = _rg_is_timeout_exc(exc)
            _rg_reason, _rg_outcome = ("TIMEOUT", "UNKNOWN") if _rg_to else ("NETWORK_ERROR", "NOT_COMMITTED")
            if attempt + 1 < attempts:
                _rg_ok = True
                if _rg_state is not None:
                    try:
                        _rg_ok = _retry_guard_retry(_rg_state, _rg_reason, _rg_outcome, now=time.time())
                    except Exception:
                        _rg_ok = False
                if _rg_ok:
                    try:
                        _BACKOFF_SLEEP(_wish4_retry_delay(attempt, backoff_base))
                    except Exception:
                        pass
                    continue
            if _rg_state is not None:
                try:
                    _retry_guard_finish(_rg_state, _rg_reason, _rg_outcome, now=time.time())
                except Exception:
                    pass
            ms = int((time.time() - t0) * 1000)
            _record_circuit(eid, None)
            _model_guard_record(eid, model, False, None)
            circuit_record(eid, False, None)
            _bump(False)
            return {"ok": False, "text": "", "status": None, "ms": ms,
                    "error": f"{type(exc).__name__}: {str(exc)[:100]}"}
    ms = int((time.time() - t0) * 1000)
    if not raw:
        if _rg_state is not None:
            try:
                _retry_guard_finish(_rg_state, "EMPTY_AGENT", "NOT_COMMITTED", now=time.time())
            except Exception:
                pass
        _record_circuit(eid, None)
        _model_guard_record(eid, model, False, None)
        circuit_record(eid, False, 200)
        _bump(False)
        return {"ok": False, "text": "", "status": 200, "ms": ms, "error": "empty_body"}
    try:
        data = json.loads(raw)
    except Exception as exc:  # 응답 본문이 JSON이 아닌 경우(일시 오류 아님 — 재시도 없이 실패)
        if _rg_state is not None:
            try:
                _retry_guard_finish(_rg_state, "OUTPUT_SCHEMA_ERR", "NOT_COMMITTED", now=time.time())
            except Exception:
                pass
        _record_circuit(eid, None)
        circuit_record(eid, False, 200)
        _bump(False)
        return {"ok": False, "text": "", "status": 200, "ms": ms,
                "error": f"invalid_json: {type(exc).__name__}: {str(exc)[:80]}"}
    _pu = _usage_from_response(data)   # 261230: 직통 응답도 실측 usage 를 기록부로 넘긴다
    text = _extract_text(ep, data)
    # 261231 SLOT3: l6_binding(상위 호출부 전달) 우선, 없으면 기존 task_id 바인딩(하위호환).
    _l6_obs = None
    if l6_binding is not None:
        if _l6_bind_on() and isinstance(l6_binding, dict):
            _l6_obs = dict(l6_binding)
    elif task_id is not None:
        _l6_obs = dict(task_id=task_id, run_id=run_id, call_id=call_id, payload_sha=payload_sha)
        if ticket_id is not None:
            _l6_obs["ticket_id"] = ticket_id
    _l6_logged = False
    if _l6_obs is not None and not _via_proxy_logged and ep.get("kind") == "gemini":
        try:
            if _l6_keys({eid: _l6_obs}, eid):
                _usage_log(eid, model, "", ms, agent or "gemini", error="" if text else "empty_content",
                           ticket_id=ticket_id, usage=_pu, l6_binding=_l6_obs)
                _l6_logged = True
        except Exception:
            pass  # Observation failure never retries the completed effect.
    if not text:
        # 200이지만 본문이 비면 이 경로는 지금 쓸 수 없는 것으로 본다.
        # 261228 NVIDIA 빈응답 마커: reasoning_content 만 쓰고 finish_reason=length 로 잘린 경우를
        #   empty_content 와 구분해 남긴다(폴백·집계 정직화). 롤백(1초): FREE_LLM_EMPTY_MARKER_V1=0.
        _err = "empty_content"
        _extra = {}
        if _flh_flag_on("FREE_LLM_EMPTY_MARKER_V1"):
            try:
                _ch0 = (data.get("choices") or [{}])[0] or {}
                _msg0 = _ch0.get("message") or {}
                _rc0 = str(_msg0.get("reasoning_content") or "").strip()
                _rt0 = int((((data.get("usage") or {}).get("completion_tokens_details") or {}).get("reasoning_tokens")) or 0)
                _fr0 = _ch0.get("finish_reason")
                if (_rc0 or _rt0) and (_fr0 == "length" or _rt0 > 0):
                    _err = "reasoning_only_truncated"
                    _extra = {"finish_reason": _fr0}
                    if _rt0:
                        _extra["reasoning_tokens"] = _rt0
            except Exception:
                pass
        if _rg_state is not None:
            try:
                _retry_guard_finish(_rg_state, "EMPTY_AGENT", "NOT_COMMITTED", now=time.time())
            except Exception:
                pass
        if _empty_model_guard_enabled():
            _model_guard_record(eid, model, False, "empty", _err)   # 261228 SLOT3: 빈 응답 모델 페널티(2회 → 600s 격리)
        circuit_record(eid, False, 200)
        _bump(False)
        return {"ok": False, "text": "", "status": 200, "ms": ms, "error": _err,
                "provider_usage": _pu, **_extra, **({"l6_logged": True} if _l6_logged else {})}
    if _rg_state is not None:
        try:
            _retry_guard_finish(_rg_state, "OK", "COMMITTED", now=time.time())
        except Exception:
            pass
    _clear_circuit(eid)
    _model_guard_record(eid, model, True, 200)
    circuit_record(eid, True, 200)
    try:  # 261227-ABSORB-LLM-PROXY-GUARD: 성공 시 error_hash 연속 이력 초기화
        if _guard is not None and _guard.enabled():
            _guard.note_success(_g_caller)
    except Exception:
        pass
    _bump(True)
    return {"ok": True, "text": text, "status": 200, "ms": ms, "error": "",
            "via_proxy_logged": _via_proxy_logged, "provider_usage": _pu,
            **({"l6_logged": True} if _l6_logged else {})}


def _bump(ok: bool):
    _LATEST_STATUS["total"] += 1
    if ok:
        _LATEST_STATUS["ok"] += 1
    else:
        _LATEST_STATUS["fail"] += 1


def helper_stats() -> dict:
    return dict(_LATEST_STATUS)


# ───────────────────────── 체인 호출 ─────────────────────────
def _chain_call(steps: list, messages: list, max_tokens: int, public_data: bool,
                timeout: int = DEFAULT_TIMEOUT, ticket_id=None, caller=None, *,
                l6_packets=None, l6_binding=None) -> tuple[str, dict]:
    _source = None
    if _flh_flag_on("V02_USAGE_CONTEXT"):
        _source = caller or inject_agent_header().get("x-hermes-agent")
    steps = _without_locked_steps(steps)   # 261227 ROUTER_LIMIT_LOCK_V1: 한도 잠금 엔드포인트 건너뛰기
    steps = weights_ordered_steps(steps)   # 270101 배선③: llm_model_weights.json 성적 반영(검증된 레인 먼저 · 파일 없으면 그대로)
    _caller = caller or _source or inject_agent_header().get("x-hermes-agent") or "free_llm_chain"
    _cool = caller_cooldown_remaining(_caller) if steps else 0.0
    if _cool > 0:  # 261231-315: 5연속 실패 호출자 10분 냉각(차단 호출은 다시 세지 않음)
        return "", {"endpoint": None, "model": None, "status": None, "ms": 0,
                    "error": f"caller_cooldown:{_cool:.0f}s"}
    last = {}
    for step in steps:
        eid, model = step[0], step[1]
        _mt, _to = max_tokens, timeout
        _l6b = _l6_bind_for(l6_packets, l6_binding, eid)   # 261231 SLOT3: L6 정체성(있을 때만)
        if _norm_eid(eid) == "nvidia":
            # 261227: NVIDIA 추론 모델은 reasoning 토큰을 따로 먹어 500토큰·10초로는 빈 응답/타임아웃이 난다
            _mt, _to = max(int(max_tokens or 0), 1200), max(int(timeout or 0), 35)
        res = _call_endpoint(eid, messages, model=model, max_tokens=_mt,
                             timeout=_to, public_data=public_data, ticket_id=ticket_id, agent=_source,
                             reasoning_budget=(_summary_reasoning_budget() if _norm_eid(eid) == "nvidia" else None),
                             **(({"l6_binding": _l6b}) if _l6b else {}))
        _ok = bool(res.get("ok") and res.get("text"))
        if not res.get("l6_logged"):   # gemini 관측행은 _call_endpoint 가 이미 남김(중복 0)
            _usage_log(_norm_eid(eid), model, res.get("text") if _ok else "", res.get("ms"),
                       _source or "free_llm_chain", "" if _ok else str(res.get("error") or "fail"),
                       skipped=bool(res.get("skipped")), ticket_id=ticket_id,
                       via_proxy=bool(res.get("via_proxy_logged")), usage=res.get("provider_usage"),
                       l6_binding=_l6b)
        last = {"endpoint": eid, "model": model, "status": res.get("status"),
                "ms": res.get("ms"), "error": res.get("error")}
        if _ok:
            _caller_cooldown_record(_caller, True)
            return res["text"], {"endpoint": eid, "model": model, "ms": res.get("ms")}
    if steps:  # 실제로 시도한 입구 호출만 실패로 센다(전부 잠금=제공자 문제)
        _caller_cooldown_record(_caller, False)
    return "", last


# ───────────────────────── 무료 라운드로빈 (워커 직결용, 261225 WORKER-503) ─────────────────────────
# NVIDIA 503 헛돌림을 없애려고 백로그 워커가 프록시 앞에서 먼저 타는 무료 경로.
# 261227-ZERO-TOKEN-ALL-PICKLES: 주력 Cloudflare(100%)·NVIDIA(100%) 1순위.
#   죽은 groq(1.9%)·cerebras(8.3%)·openrouter(0%) 는 기본 체인에서 뺀다(재호출 0건).
#   주력 2레인이 모두 실패할 때만 예비(gemini·gemini_2)로 넘어간다.
#   1초 롤백: FREE_LLM_CFNV_FIRST_V1=0 → 예전 4종 순환(RR_STEPS_LEGACY).
RR_STEPS_LEGACY = [
    ("groq", "openai/gpt-oss-120b"),
    ("gemini", "gemini-3.5-flash-lite"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
    ("cerebras", "gpt-oss-120b"),
]
CFNV_PRIMARY_STEPS = [
    ("cloudflare", "@cf/openai/gpt-oss-120b"),
    ("nvidia", "nvidia/nemotron-3.5-lightning-30b-a3b"),
]
CFNV_BACKUP_STEPS = [
    ("gemini", "gemini-3.5-flash-lite"),
    ("gemini_2", "gemini-3.5-flash-lite"),
]

# 261228 SLOT3 FREE_LLM_DROP_GEMINI2_V1: 죽은 예비 gemini_2 를 기본 예비체인에서 제외.
#   실측(logs/llm-usage.jsonl): gemini_2 최근 24h 92건·7일 92건 전부 실패(ok 0 · error_hash_stop 88 · 429 4),
#   같은 기간 정본 gemini 는 24h 261건 중 164건 성공. gemini_2 는 예비 호출만 헛되이 태운다.
#   기본 1(ON) · 1초 롤백: FREE_LLM_DROP_GEMINI2_V1=0 → 예전처럼 gemini_2 예비 포함(CFNV_BACKUP_STEPS 원본 유지).
DROP_GEMINI2_FLAG = "FREE_LLM_DROP_GEMINI2_V1"


def drop_gemini2_enabled() -> bool:
    """죽은 gemini_2 예비 엔드포인트를 기본 체인에서 제외할지(기본 1, =0 1초 롤백)."""
    return os.getenv(DROP_GEMINI2_FLAG, "1").strip() != "0"


def backup_steps_now() -> list:
    """현재 예비 단계 목록 — 무료 라운드로빈·요약/해설 체인이 함께 쓴다(롤백 시 gemini_2 포함)."""
    steps = list(CFNV_BACKUP_STEPS)
    if drop_gemini2_enabled():
        steps = [s for s in steps if str(s[0]) != "gemini_2"]
    return steps


# ───────────── 261227 중기3 FREE_LLM_ROUTER_ORDER_V1: llm_router.json roles.fast 정본 순서 직결 ─────────────
# 하드코딩 CFNV_PRIMARY_STEPS 대신 state/llm_router.json 의 roles.fast(정본)를 llm_router_ssot 로 읽어
# 1차 체인 순서를 따른다. 엔드포인트 표(_endpoint_table)에 없거나 disabled 인 제공자는 건너뛴다.
# 1초 롤백: FREE_LLM_ROUTER_ORDER_V1=0 → 예전 CFNV_PRIMARY_STEPS 그대로(ROUTER_LIMIT_LOCK_V1/SPLIT_V1 100% 보존).
ROUTER_ORDER_FLAG = "FREE_LLM_ROUTER_ORDER_V1"


def router_order_enabled() -> bool:
    """FREE_LLM_ROUTER_ORDER_V1=0 이면 정본 순서 직결을 끈다(롤백)."""
    return os.getenv(ROUTER_ORDER_FLAG, "1").strip() != "0"


def _router_fast_providers() -> list:
    """state/llm_router.json roles.fast 순서(정본). llm_router_ssot 우선, 실패 시 파일 직접 읽기."""
    try:
        from llm_proxy_modules import llm_router_ssot as _ssot
        order = [str(p) for p in (_ssot.role_order("fast") or []) if p]
        if order:
            return order
    except Exception:
        pass
    try:
        data = json.loads(LLM_ROUTER_PATH.read_text(encoding="utf-8"))
        en = {k for k, v in (data.get("providers") or {}).items()
              if isinstance(v, dict) and v.get("enabled", True)}
        return [str(p) for p in ((data.get("roles") or {}).get("fast") or []) if str(p) in en]
    except Exception:
        return []


def _router_ordered_primary_steps() -> list:
    """roles.fast 순서 → (endpoint, model) 1차 단계 목록. 정본을 못 읽으면 []."""
    table, _order = _endpoint_table()
    steps = []
    for p in _router_fast_providers():
        eid = _norm_eid(p)
        ep = table.get(eid)
        if not isinstance(ep, dict) or ep.get("disabled"):
            continue
        model = str((ep.get("models") or [""])[0] or "")
        if not model:
            continue
        if (eid, model) not in steps:
            steps.append((eid, model))
    return steps


def router_primary_steps() -> list:
    """지금 쓸 1차 단계 목록 — 정본 순서 직결(롤백=0 또는 실패 시 기존 CFNV_PRIMARY_STEPS)."""
    if router_order_enabled():
        _s = _router_ordered_primary_steps()
        if _s:
            return _s
    return list(CFNV_PRIMARY_STEPS)


def cfnv_first_enabled() -> bool:
    """261227 무토큰 배선: Cloudflare·NVIDIA 우선 체인 사용 여부(기본 1, FREE_LLM_CFNV_FIRST_V1=0 이면 옛 체인)."""
    return os.getenv("FREE_LLM_CFNV_FIRST_V1", "1").strip() != "0"


RR_STEPS = (router_primary_steps() if cfnv_first_enabled() else RR_STEPS_LEGACY)
RR_LOCK = threading.Lock()
RR_STATE = {"idx": 0}
# 261228 COMBO1: 프로세스마다 idx=0 으로 시작해 사실상 회전이 죽어 있던 것(실측 12-28 6h nvidia 100%·gemini 0콜)을
#  state/free_llm_rr_state.json 에 회전 인덱스를 영속해 프로세스 간 라운드로빈이 실제로 돌게 한다.
#  · FREE_LLM_RR_PERSIST_V1=0 → 예전(메모리 RR_STATE 만) 그대로 1초 롤백.
#  · FREE_LLM_RR_SPREAD_V1=0 → 예비(gemini) 회전 풀 합류 끔(예전처럼 1차만).
RR_STATE_PATH = pathlib.Path(os.environ.get("FREE_LLM_RR_STATE_PATH", "/home/fred9303/.hermes/state/free_llm_rr_state.json"))
FREE_LLM_RR_PERSIST_FLAG = "FREE_LLM_RR_PERSIST_V1"
FREE_LLM_RR_SPREAD_FLAG = "FREE_LLM_RR_SPREAD_V1"
RR_USAGE_PATH = pathlib.Path("/home/fred9303/.hermes/logs/llm-usage.jsonl")


def rr_persist_enabled() -> bool:
    return os.getenv(FREE_LLM_RR_PERSIST_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def rr_spread_enabled() -> bool:
    return os.getenv(FREE_LLM_RR_SPREAD_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


# ───────── 270101 배선③ FREE_LLM_WEIGHTS_FEEDBACK_V1: llm_model_weights.json → 무료 호출 순서 피드백 ─────────
# workers_rail 성적표가 매시간 state/llm_model_weights.json(제공자별 weight · 최근1일 calls1/ok1)을 갱신해도
# 이 파일을 직접 읽는 곳이 없어, 요약·해설 체인과 RR 회전은 성적과 무관하게 같은 레인을 먼저 탔다.
# 여기서 fail-open 으로 읽어 ① 가중치 낮은(<0.5)·최근1일 전패(calls1>=3·ok1=0) 레인은 뒤로 보내고
# ② 검증된(가중치 높은) 레인을 먼저 쓰게 한다. 파일이 없거나 이상하면 지금 순서 그대로(기본 순서 보존).
#  · 주력(cloudflare·nvidia…)과 예비(gemini·gemini_2) 경계는 넘지 않는다(예비는 쿼터 아낌용 — 기존 설계 보존).
#  · 안정 정렬(가중치 같으면 기존 순서 그대로) · 미등재 제공자는 중립 0.5.
#  · 1초 롤백: FREE_LLM_WEIGHTS_FEEDBACK_V1=0 → 예전 순서 그대로.
WEIGHTS_FEEDBACK_FLAG = "FREE_LLM_WEIGHTS_FEEDBACK_V1"
LLM_MODEL_WEIGHTS_PATH = pathlib.Path(os.environ.get("LLM_MODEL_WEIGHTS_PATH", "/home/fred9303/.hermes/state/llm_model_weights.json"))
WEIGHTS_DEMOTE_FLOOR = 0.5
WEIGHTS_DEMOTE_RECENT_CALLS = 3
_WEIGHTS_CACHE = {"mtime": 0.0, "data": None}


def weights_feedback_enabled() -> bool:
    return os.getenv(WEIGHTS_FEEDBACK_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _step_eid(s) -> str:
    try:
        if isinstance(s, dict):
            return _norm_eid(s.get("endpoint") or s.get("provider") or "")
        return _norm_eid(s[0])
    except Exception:
        return ""


def _model_weights_providers() -> dict:
    """state/llm_model_weights.json 의 providers 사전(mtime 캐시). 없음/이상 → {} (fail-open)."""
    try:
        st = LLM_MODEL_WEIGHTS_PATH.stat()
        if _WEIGHTS_CACHE["data"] is not None and _WEIGHTS_CACHE["mtime"] == st.st_mtime:
            return _WEIGHTS_CACHE["data"]
        d = json.loads(LLM_MODEL_WEIGHTS_PATH.read_text(encoding="utf-8"))
        prov = d.get("providers") if isinstance(d, dict) else None
        prov = prov if isinstance(prov, dict) else {}
        _WEIGHTS_CACHE.update(mtime=st.st_mtime, data=prov)
        return prov
    except Exception:
        return {}


def _weight_of(eid):
    """(가중치, 강등여부) — 미등재는 중립 0.5(뒤로 밀지 않음). 저가중치·최근1일 전패만 강등."""
    try:
        rec = _model_weights_providers().get(str(eid))
        if not isinstance(rec, dict):
            return 0.5, False
        try:
            w = float(rec.get("weight"))
        except (TypeError, ValueError):
            w = 0.5
        c1 = rec.get("calls1")
        o1 = rec.get("ok1")
        recent_all_fail = (isinstance(c1, int) and not isinstance(c1, bool) and c1 >= WEIGHTS_DEMOTE_RECENT_CALLS
                           and isinstance(o1, int) and not isinstance(o1, bool) and o1 == 0)
        return w, bool(w < WEIGHTS_DEMOTE_FLOOR or recent_all_fail)
    except Exception:
        return 0.5, False


def weights_ordered_steps(steps) -> list:
    """체인 순서를 성적 가중치로 정렬(검증된 레인 먼저 · 강등 레인 뒤) — 주력/예비(gemini) 경계는 유지."""
    try:
        if not weights_feedback_enabled() or not steps:
            return list(steps)
        if not _model_weights_providers():
            return list(steps)

        def _k(s):   # sorted(key=) 는 원소 하나를 받는다 — 안정 정렬이라 동률은 기존 순서 그대로
            eid = _step_eid(s)
            grp = 1 if eid in ("gemini", "gemini_2") else 0
            w, dem = _weight_of(eid)
            return (grp, 1 if dem else 0, -round(w, 4))
        return sorted(list(steps), key=_k)
    except Exception:
        return list(steps)


def weights_demote_last(steps) -> list:
    """강등(저가중치·최근 연속 실패) 레인만 맨 뒤로 옮긴다(나머지 순서 그대로 · fail-open)."""
    try:
        if not weights_feedback_enabled() or not steps or not _model_weights_providers():
            return list(steps)
        keep, back = [], []
        for s in steps:
            (back if _weight_of(_step_eid(s))[1] else keep).append(s)
        return keep + back
    except Exception:
        return list(steps)


def weights_healthy_span(steps) -> int:
    """회전 시작을 검증된 선두 레인 안에서만 돌리기 위한 폭 — 선두의 비강등 레인 수(최소 1 · 강등 없으면 전체)."""
    try:
        n = len(steps)
        if not n or not weights_feedback_enabled() or not _model_weights_providers():
            return max(1, n)
        span = 0
        for s in steps:
            if _weight_of(_step_eid(s))[1]:
                break
            span += 1
        return n if span >= n else max(1, span)
    except Exception:
        return max(1, len(steps or []))


def _rr_next_index(n: int) -> int:
    """영속 회전 인덱스(원자적 read-modify-write). 실패 시 메모리 RR_STATE 폴백. 다음 시작 인덱스를 돌려준다."""
    if n <= 0:
        return 0
    if not rr_persist_enabled():
        with RR_LOCK:
            s = RR_STATE["idx"] % n
            RR_STATE["idx"] = (s + 1) % n
            return s
    try:
        RR_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with RR_LOCK:
            fh = open(RR_STATE_PATH, "a+", encoding="utf-8")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
                fh.seek(0)
                try:
                    cur = int((json.loads(fh.read() or "{}") or {}).get("idx", 0))
                except Exception:
                    cur = 0
                s = cur % n
                fh.seek(0)
                fh.truncate()
                fh.write(json.dumps({"idx": (s + 1) % n, "updated": int(time.time())}))
                fh.flush()
                RR_STATE["idx"] = (s + 1) % n
                return s
            finally:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                except Exception:
                    pass
                fh.close()
    except Exception:
        with RR_LOCK:
            s = RR_STATE["idx"] % n
            RR_STATE["idx"] = (s + 1) % n
            return s


def rr_pool_steps(steps):
    """1차 생존 레인이 1개뿐이면(cloudflare 한도잠금 등) 살아있는 예비(gemini)를 회전 풀에 합류 → 무료 쿼터 분산."""
    try:
        if not (rr_spread_enabled() and cfnv_first_enabled() and len(steps) == 1
                and str(steps[0][0]) not in ("gemini", "gemini_2")):
            return list(steps)
        _cs = circuit_status().get("providers") or {}
        _bk = _without_locked_steps(order_steps_by_circuit(backup_steps_now()))
        _pool = list(steps)
        for _bs in _bk:
            _be = _norm_eid(_bs[0])
            if _be in ("gemini", "gemini_2") and all(_norm_eid(x[0]) != _be for x in _pool):
                if str((_cs.get(_be) or {}).get("state", "CLOSED")) == "CLOSED":
                    _pool.append(_bs)
        return _pool
    except Exception:
        return list(steps)


def _rr_iso() -> str:
    s = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return (s[:-2] + ":" + s[-2:]) if len(s) >= 5 else s


def _b3_llm_fields(ticket_id=None):
    """261227 LASTSHOT-2: HERMES_TICKET_ID·HERMES_LEASE_EPOCH 가 있을 때만 llm-usage 행에 ticket·lease_gen 을 싣는다. 롤백 BOUNDARY_TRACE3_V1=0.
    261228 SLOT3 정합: 인자 ticket_id · LLM_TICKET_ID/TICKET_ID env 도 _ticket_id_field 와 같은 출처로 본다(행에 ticket 누락 방지)."""
    try:
        if not _flh_flag_on("BOUNDARY_TRACE3_V1"):   # 261230 L5-B: flag_registry 경유
            return {}
        out = {}
        tid = str(ticket_id or os.getenv("HERMES_TICKET_ID", "") or os.getenv("LLM_TICKET_ID", "")
                  or os.getenv("TICKET_ID", "") or "").strip()
        if tid:
            out["ticket"] = tid[:80]
        lg = str(os.getenv("HERMES_LEASE_EPOCH", "") or os.getenv("HERMES_LEASE_GEN", "") or "").strip()
        if lg:
            out["lease_gen"] = int(lg) if lg.isdigit() else lg[:20]
        return out
    except Exception:
        return {}


def _ticket_id_enabled() -> bool:
    return _flh_flag_on("LLM_USAGE_TICKET_ID_V1")


def _ticket_id_field(ticket_id=None) -> dict:
    """261228 LLM_USAGE_TICKET_ID_V1: 인자·환경변수(HERMES_TICKET_ID/LLM_TICKET_ID/TICKET_ID)에 ticket_id 가 있을 때만
    llm-usage.jsonl 행에 ticket_id 를 곁들인다(없으면 {} → 기존 로그 포맷 그대로). 롤백: LLM_USAGE_TICKET_ID_V1=0."""
    try:
        if not _ticket_id_enabled():
            return {}
        tid = str(ticket_id or os.getenv("HERMES_TICKET_ID", "") or os.getenv("LLM_TICKET_ID", "")
                  or os.getenv("TICKET_ID", "") or "").strip()
        if not tid:
            return {}
        return {"ticket_id": tid[:80]}
    except Exception:
        return {}


def _usage_skip_guard(via_proxy: bool = False, l6_binding=None, l6_logged: bool = False) -> bool:
    """중복 기록(프록시 실측·gemini L6 선기록) 및 미승인 L6 바인딩 기록을 공통 차단한다."""
    if l6_logged:
        return True
    if via_proxy and _flh_flag_on("FREE_LLM_USAGE_PROXY_DEDUP_V1"):
        return True
    if l6_binding is not None and not _l6_admit():
        return True
    return False


def _apply_l6_usage_fields(rec: dict, l6_binding, has_real: bool) -> None:
    """_rr_log·_usage_log 공통 L6 정체성 필드 및 미실측 토큰 마스킹."""
    if l6_binding is None:
        return
    rec.update(l6_binding)
    if "ticket_id" not in l6_binding:
        rec.pop("ticket_id", None)
    if not has_real:
        rec.update({"in": None, "out": None, "usage_src": "UNKNOWN", "est": True})


def _rr_log(eid: str, model: str, text: str, ms, agent: str, error: str = "",
            skipped: bool = False, ticket_id=None, via_proxy: bool = False, usage=None,
            *, l6_binding=None, l6_logged: bool = False) -> None:
    """일꾼별·모델별 성공/실패 로그(프록시 llm-usage.jsonl 과 같은 형식 + free_rr 표시 + ms).
    261228: skipped=True(시도 전 차단: 회로 열림·error_hash_stop 등)는 실제 호출 실패와 분리해 남긴다.
    261228 USAGE_EST_MARK/PROXY_DEDUP: in=0·문자수/4 추정 행은 est=True 를 붙이고, llm_proxy 가 실측 usage 행을 이미 남긴 호출은 다시 쓰지 않는다.
    261230 DIRECT_USAGE_V1: usage 가 오면 provider 실측 in/out 을 그대로 적는다(est 표식 없음). 롤백 FREE_LLM_USAGE_REAL_TOKENS_V1=0."""
    _skip_fn = globals().get("_usage_skip_guard")
    if _skip_fn is not None:
        if _skip_fn(via_proxy=via_proxy, l6_binding=l6_binding, l6_logged=l6_logged):
            return
    elif l6_logged or (via_proxy and _flh_flag_on("FREE_LLM_USAGE_PROXY_DEDUP_V1")) or (l6_binding is not None and not _l6_admit()):
        return
    try:
        _real_ok = (_flh_flag_on("FREE_LLM_USAGE_REAL_TOKENS_V1"))
        _pu = usage if (_real_ok and isinstance(usage, dict)) else None
        _pu_in = int(_pu.get("in") or 0) if _pu else 0
        _pu_out = int(_pu.get("out") or 0) if _pu else 0
        _has_real = bool(_pu) and (_pu_in > 0 or _pu_out > 0)
        rec = {"ts": _rr_iso(), "model": model, "provider": eid,
               "in": _pu_in if _has_real else 0,
               "out": _pu_out if _has_real else max(0, len(text or "") // 4), "agent": agent,
               "cached": 0, "free_rr": True, "ok": not bool(error), "ms": int(ms or 0)}
        if _has_real:
            if type(_pu.get("cached")) is int and _pu.get("cached") > 0:
                rec["cached"] = _pu["cached"]
            rec["usage_src"] = "provider"   # 261230: provider 응답 usage 실측(추정 아님)
        elif _flh_flag_on("FREE_LLM_USAGE_EST_MARK_V1"):
            rec["est"] = True   # in=0·문자수/4 추정 행 — 실측 provider usage 와 분리용 표식
        if error:
            rec["ok"] = False
            rec["error"] = error[:160]
        if skipped:
            rec["skipped"] = True
        rec.update(_b3_llm_fields(ticket_id))   # 261227 LASTSHOT-2
        rec.update(_ticket_id_field(ticket_id))   # 261228 LLM_USAGE_TICKET_ID_V1
        if _flh_flag_on("V02_USAGE_CONTEXT"):
            from v02_usage_context import stamp
            stamp(rec, agent)
        if os.getenv("D10_ID") == "1":
            from v02_usage_context import d10_identity
            d10_identity(rec, agent)
        _apply_fn = globals().get("_apply_l6_usage_fields")
        if _apply_fn is not None:
            _apply_fn(rec, l6_binding, _has_real)
        elif l6_binding is not None:   # 261231 SLOT3: _usage_log 와 같은 L6 정체성 필드 규칙
            rec.update(l6_binding)
            if "ticket_id" not in l6_binding:
                rec.pop("ticket_id", None)
            if not _has_real:
                rec.update({"in": None, "out": None, "usage_src": "UNKNOWN", "est": True})
        RR_USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with RR_USAGE_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _usage_log(eid: str, model: str, text: str, ms, agent: str, error: str = "",
               skipped: bool = False, ticket_id=None, via_proxy: bool = False, usage=None,
               *, l6_binding=None, l6_logged: bool = False) -> None:
    """역할·요약 체인 호출도 llm-usage.jsonl 에 남긴다(261227 · 오늘 성공률·속도 실측용). 롤백: FREE_LLM_USAGE_LOG_V1=0.
    261228: skipped=True(시도 전 차단)는 실제 호출 실패와 분리해 남긴다.
    261228 USAGE_EST_MARK/PROXY_DEDUP: in=0·문자수/4 추정 행은 est=True 를 붙이고, llm_proxy 가 실측 usage 행을 이미 남긴 호출은 다시 쓰지 않는다.
    261230 DIRECT_USAGE_V1: usage 가 오면 provider 실측 in/out 을 그대로 적는다(est 표식 없음). 롤백 FREE_LLM_USAGE_REAL_TOKENS_V1=0."""
    if not _flh_flag_on("FREE_LLM_USAGE_LOG_V1"):   # 261230 L5-B: flag_registry 경유
        return
    _skip_fn = globals().get("_usage_skip_guard")
    if _skip_fn is not None:
        if _skip_fn(via_proxy=via_proxy, l6_binding=l6_binding, l6_logged=l6_logged):
            return
    elif l6_logged or (l6_binding is not None and not _l6_admit()) or (via_proxy and _flh_flag_on("FREE_LLM_USAGE_PROXY_DEDUP_V1")):
        return
    try:
        _real_ok = (_flh_flag_on("FREE_LLM_USAGE_REAL_TOKENS_V1"))
        _pu = usage if (_real_ok and isinstance(usage, dict)) else None
        _pu_in = int(_pu.get("in") or 0) if _pu else 0
        _pu_out = int(_pu.get("out") or 0) if _pu else 0
        _has_real = bool(_pu) and (_pu_in > 0 or _pu_out > 0)
        rec = {"ts": _rr_iso(), "model": model, "provider": eid,
               "in": _pu_in if _has_real else 0,
               "out": _pu_out if _has_real else max(0, len(text or "") // 4), "agent": agent,
               "cached": 0, "free_role": True, "ok": not bool(error), "ms": int(ms or 0)}
        if _has_real:
            if type(_pu.get("cached")) is int and _pu.get("cached") > 0:
                rec["cached"] = _pu["cached"]
            rec["usage_src"] = "provider"   # 261230: provider 응답 usage 실측(추정 아님)
        elif _flh_flag_on("FREE_LLM_USAGE_EST_MARK_V1"):
            rec["est"] = True   # in=0·문자수/4 추정 행 — 실측 provider usage 와 분리용 표식
        if error:
            rec["ok"] = False
            rec["error"] = error[:160]
        if skipped:
            rec["skipped"] = True
        rec.update(_b3_llm_fields(ticket_id))   # 261227 LASTSHOT-2
        rec.update(_ticket_id_field(ticket_id))   # 261228 LLM_USAGE_TICKET_ID_V1
        if _flh_flag_on("V02_USAGE_CONTEXT"):
            from v02_usage_context import stamp
            stamp(rec, agent)
        if os.getenv("D10_ID") == "1":
            from v02_usage_context import d10_identity
            d10_identity(rec, agent)
        _apply_fn = globals().get("_apply_l6_usage_fields")
        if _apply_fn is not None:
            _apply_fn(rec, l6_binding, _has_real)
        elif l6_binding is not None:
            rec.update(l6_binding)
            if "ticket_id" not in l6_binding:
                rec.pop("ticket_id", None)
            if not _has_real:
                rec.update({"in": None, "out": None, "usage_src": "UNKNOWN", "est": True})
        RR_USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with RR_USAGE_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def free_round_robin(prompt: str, max_tokens: int = 800, timeout: int = 45,
                     agent: str = "backlog_worker_rr", start_provider=None,
                     max_tries=None, ticket_id=None, *,
                     l6_packets=None, l6_binding=None) -> str:
    """261230 D10_PIPE: study_stage2·shared_explain_cache 호출을 단일 LLM 파이프라인으로 수렴.
    D10_PIPE != "1" 이면 기존 _d10_rr 경로와 100% 동일하다."""
    def direct(ref):
        return _d10_rr(prompt, max_tokens, timeout, agent, start_provider, max_tries, ref,
                       l6_packets=l6_packets, l6_binding=l6_binding)
    if (os.getenv("HERMES_L6") == "1" and os.getenv("L6_PHASE") == "1" and os.getenv("ENV") != "0"):
        from zr_modules.llm_pipeline_v1 import call_llm_unified
        out=call_llm_unified(prompt,caller=agent,ticket_id=ticket_id or "",timeout=timeout,max_tokens=max_tokens)
        return out.get("content","") if out.get("ok") else ""
    if (os.getenv("D10_PIPE") != "1" or agent not in ("study_stage2", "shared_explain_cache")
            or os.getenv("FREE_ROUND_ROBIN_V1", "1") == "0" or not str(prompt or "").strip()):
        return direct(ticket_id)
    from v02_usage_context import job_id, ticket
    from zr_modules.llm_pipeline_v1 import resolve_call_lineage, LLMPipelineError
    ref = ticket(ticket_id)
    if not ref and (ticket_id or os.getenv("HERMES_TICKET_ID")):
        return direct(ticket_id)
    ref = ref or job_id(agent, str(prompt))
    job = ref.startswith("job.")
    info = resolve_call_lineage(caller=agent, tid=None if job else ref, job_id=ref if job else None)
    if info.get("kind") not in ("ticket", "job"):
        return direct(ref)

    def transport(_):
        return {"content": direct(ref)}

    transport.d10_logged = True
    transport.d10_scope = (start_provider, max_tries, os.getenv("HERMES_LEASE_EPOCH"))
    try:
        out = call_unified_pipeline(prompt, caller=agent, ticket_id=ref, max_tokens=max_tokens,
                                    timeout=timeout, allow_cache=os.getenv("D10_CACHE") == "1",
                                    transport=transport)
    except LLMPipelineError as _exc:
        # 261230: 무음 삼킴 대신 짧은 경고만 남기고 기존 빈 문자열 반환 유지
        try:
            print(f"[d10_pipe] LLMPipelineError {type(_exc).__name__}: {str(_exc)[:160]}", file=sys.stderr)
        except Exception:
            pass
        return ""
    return out.get("content", "") if out.get("ok") else ""


def _rr_provider_key(agent, endpoint):
    """Reuse the caller cooldown ledger with a separate provider/task key."""
    if os.getenv("FREE_LLM_RR_PROVIDER_COOLDOWN_V1", "1") == "0":
        return ""
    # A fixed-size key avoids collisions from the ledger's caller truncation.
    scope = json.dumps([_norm_eid(endpoint), str(agent)], ensure_ascii=False)
    return "rr-provider:" + hashlib.sha256(scope.encode()).hexdigest()


def _d10_rr(prompt: str, max_tokens: int = 800, timeout: int = 45,
                     agent: str = "backlog_worker_rr", start_provider: str | None = None,
                     max_tries: int | None = None, ticket_id=None, *,
                     l6_packets=None, l6_binding=None) -> str:
    """무료 라운드로빈 호출(기본: cloudflare↔nvidia, 예비 gemini — 롤백 0 이면 gemini_2 포함). 성공 시 본문, 전부 실패면 "".

    FREE_ROUND_ROBIN_V1=0 이면 비활성(빈 문자열). 예외는 밖으로 던지지 않는다.
    """
    if os.getenv("FREE_ROUND_ROBIN_V1", "1") == "0":
        return ""
    text_in = str(prompt or "")
    if len(text_in.strip()) < 20:
        return ""
    if caller_cooldown_remaining(agent) > 0:  # 261231-315: 5연속 실패 호출자 10분 냉각
        return ""
    # 261225-P1-ALL-WORKERS-RAIL: DuckDB 성적표 가중치 피드백(없으면 기존 순서 그대로). WORKER_SCORE_V1=0 롤백.
    # 261227 중기3 FREE_LLM_ROUTER_ORDER_V1: 정본(llm_router.json roles.fast) 순서를 매 호출 읽는다(롤백=0).
    _steps = router_primary_steps() if cfnv_first_enabled() else RR_STEPS_LEGACY
    if os.getenv("WORKERS_RAIL_V1", "1") != "0" and os.getenv("WORKER_SCORE_V1", "1") != "0":
        try:
            from zr_modules import workers_rail as _wr_sc
            _steps = _wr_sc.weighted_rr_steps(_steps)
        except Exception:
            pass
    _steps = order_steps_by_circuit(_steps)   # 생존 레인 우선 (FREE_LLM_CIRCUIT_V1=0 이면 그대로)
    _steps = _without_locked_steps(_steps)    # 261227 ROUTER_LIMIT_LOCK_V1: 한도 잠금 엔드포인트 건너뛰기
    _steps = rr_pool_steps(_steps)            # 261228 COMBO1: 살아있는 예비(gemini) 회전 풀 합류(FREE_LLM_RR_SPREAD_V1=0 롤백)
    _steps = weights_demote_last(_steps)      # 270101 배선③: 저가중치·최근 전패 레인은 회전 뒤로(나머지 순서 보존)
    provider_cooling = False
    attempted = set()
    n = len(_steps)
    if not n:
        return ""
    start = None
    if start_provider:
        for i, (eid, _m) in enumerate(_steps):
            if eid == start_provider:
                start = i
                break
    if start is None:
        start = _rr_next_index(weights_healthy_span(_steps))  # 270101 배선③: 검증된 선두 레인 안에서만 회전(강등 레인부터 시작 0)
    else:
        with RR_LOCK:
            RR_STATE["idx"] = (start + 1) % n
    tries = n if not max_tries else max(1, min(n, int(max_tries)))
    mt = max(int(max_tokens or 0), 600)
    messages = [{"role": "user", "content": text_in}]
    def _run_steps(steps_seq):
        nonlocal provider_cooling
        for _eid, _model in steps_seq:
            provider_key = _rr_provider_key(agent, _eid)
            if provider_key and caller_cooldown_remaining(provider_key) > 0:
                provider_cooling = True
                continue
            attempted.add(_norm_eid(_eid))
            _mt_k, _to_k = mt, timeout
            _l6b = _l6_bind_for(l6_packets, l6_binding, _eid)   # 261231 SLOT3: L6 정체성(있을 때만)
            if _eid == "nvidia":
                _mt_k = max(mt, 1200)   # 추론형은 reasoning 토큰을 따로 먹는다
                _to_k = max(int(timeout or 0), 35)
            try:
                _res = _call_endpoint(_eid, messages, model=_model, max_tokens=_mt_k,
                                      timeout=_to_k, public_data=False, agent=agent, ticket_id=ticket_id,
                                      **(({"l6_binding": _l6b}) if _l6b else {}))
            except Exception as exc:  # noqa: BLE001 — 헬퍼는 절대 예외를 밖으로 던지지 않는다
                _res = {"ok": False, "text": "", "ms": 0, "error": f"{type(exc).__name__}: {str(exc)[:80]}"}
            success = bool(_res.get("ok") and _res.get("text"))
            if provider_key:
                success = success and bool(str(_res["text"]).strip())
                if not _res.get("skipped"):
                    record = _caller_cooldown_record(provider_key, success)
                    if record and record.get("until", 0) > _CLOCK():
                        provider_cooling = True
            if success:
                if not _res.get("l6_logged"):   # gemini 관측행은 _call_endpoint 가 이미 남김(중복 0)
                    _rr_log(_eid, _model, _res.get("text"), _res.get("ms"), agent, ticket_id=ticket_id,
                            via_proxy=bool(_res.get("via_proxy_logged")),
                            usage=_res.get("provider_usage"), l6_binding=_l6b)
                return str(_res["text"]).strip()
            if not _res.get("l6_logged"):
                _rr_log(_eid, _model, "", _res.get("ms"), agent, error=str(_res.get("error") or "fail"),
                        skipped=bool(_res.get("skipped")), ticket_id=ticket_id,
                        via_proxy=bool(_res.get("via_proxy_logged")),
                        usage=_res.get("provider_usage"), l6_binding=_l6b)
        return ""

    out = _run_steps([_steps[(start + k) % n] for k in range(tries)])
    if not out and cfnv_first_enabled() and not any(str(s[0]) in ("gemini", "gemini_2") for s in _steps):
        # 261227: 주력(Cloudflare·NVIDIA)이 모두 실패한 호출만 예비(gemini — FREE_LLM_DROP_GEMINI2_V1=0 이면 gemini_2 포함)로 한 번 더 시도
        # 261228: 예비 체인도 1차 체인과 같은 생존·한도 정렬(order_steps_by_circuit)을 경유한다.
        #   EXTRA5_PROXY_RANK_V1(기본 ON)이면 select_route 1순위가 예비 체인에도 적용되고, 0 이면 회로·잠금 정렬만 탄다.
        #   261228 SLOT3: backup_steps_now() — 기본 ON 이면 죽은 gemini_2 제외(롤백 0 이면 종전 목록).
        _backup_steps = weights_ordered_steps(_without_locked_steps(order_steps_by_circuit(backup_steps_now())))   # 270101 배선③
        out = _run_steps(_backup_steps)
    if not out and provider_cooling and "gemini" not in attempted:
        # A skipped primary can leave a bounded RR slice with no runnable lane.
        gemini = [s for s in backup_steps_now() if _norm_eid(s[0]) == "gemini"]
        out = _run_steps(_without_locked_steps(order_steps_by_circuit(gemini))[:1])
    if not provider_cooling or attempted:
        _caller_cooldown_record(agent, bool(out))  # 261231-315: 입구 호출 1건으로 셈
    return out


# 261227-ZERO-TOKEN-ALL-PICKLES: Cloudflare·NVIDIA 1순위 + 예비 gemini/gemini_2.
# 죽은 github-models(비활성)·openrouter·groq·cerebras 는 기본 체인에서 뺀다(재호출 0건).
# 1초 롤백: FREE_LLM_CFNV_FIRST_V1=0 → 예전 체인(_SUMMARY_STEPS_LEGACY / _EXPLAIN_STEPS_LEGACY).
_SUMMARY_STEPS_LEGACY = [
    ("github-models", "openai/gpt-4o-mini"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
    ("groq", "openai/gpt-oss-120b"),
    ("cerebras", "gpt-oss-120b"),
]
_EXPLAIN_STEPS_LEGACY = [
    ("github-models", "openai/gpt-4o-mini"),
    ("groq", "openai/gpt-oss-120b"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
    ("cerebras", "gpt-oss-120b"),
]
def _with_backup_steps(primary):
    """1차 체인 뒤에 예비(gemini — 롤백 0 이면 gemini_2 포함)를 붙인다(이미 같은 단계가 있으면 중복 제거)."""
    out = list(primary)
    seen = {(_norm_eid(x[0]), x[1]) for x in out}
    for s in backup_steps_now():
        if (_norm_eid(s[0]), s[1]) not in seen:
            out.append(s)
            seen.add((_norm_eid(s[0]), s[1]))
    return out


def _summary_steps_now(public_data: bool = False) -> list:
    """지금 시점 요약 체인 — FREE_LLM_ROUTER_ORDER_V1 이면 정본 순서를 매번 읽는다(롤백=0 이면 예전 그대로)."""
    if cfnv_first_enabled():
        steps = _with_backup_steps(router_primary_steps())
    else:
        steps = list(_SUMMARY_STEPS_LEGACY)
    if public_data:
        steps = steps + [("ovhcloud", "Meta-Llama-3_3-70B-Instruct")]
    return steps


def _explain_steps_now() -> list:
    if cfnv_first_enabled():
        return _with_backup_steps(router_primary_steps())
    return list(_EXPLAIN_STEPS_LEGACY)


_SUMMARY_STEPS = (_with_backup_steps(router_primary_steps()) if cfnv_first_enabled()
                  else _SUMMARY_STEPS_LEGACY)
_SUMMARY_STEPS_PUBLIC = _SUMMARY_STEPS + [("ovhcloud", "Meta-Llama-3_3-70B-Instruct")]
_EXPLAIN_STEPS = (_with_backup_steps(router_primary_steps()) if cfnv_first_enabled()
                  else _EXPLAIN_STEPS_LEGACY)



def _zt680_neon_path():
    _neon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "neon_live_c")
    if _neon not in sys.path:
        sys.path.insert(0, _neon)


def _z06_extractive(text, lines=3):
    """261231-680 z06: 짧은 글 0토큰 발췌 요약. ZERO_EXTRACTIVE_SUMMARIZE_V1=0/ENV=0/장문/예외면 None -> 기존 LLM 체인."""
    try:
        _zt680_neon_path()
        from zero_token_replacements.z06_short_extractive_summarizer import extractive_summarize_zero_token
        return extractive_summarize_zero_token(text, lines=lines)
    except Exception:
        return None


def _p05_prefilter(prompt, caller="explain_wrong_item"):
    """261231-680 p05: 빈값 차단·중복 재사용·긴 프롬프트 압축. PREFILTER_UNIVERSAL_LLM_V1=0/ENV=0이면 통과, 예외면 None."""
    try:
        _zt680_neon_path()
        from pre_filter_hooks.p05_universal_llm_prefilter import prefilter_llm_call
        return prefilter_llm_call(prompt, caller=caller)
    except Exception:
        return None


def _p05_record(fingerprint, response):
    try:
        if fingerprint and response:
            _zt680_neon_path()
            from pre_filter_hooks.p05_universal_llm_prefilter import _DEFAULT_FILTER
            _DEFAULT_FILTER.record_response(fingerprint, response)
    except Exception:
        pass


def _z05_passive_probe():
    """261231-680 z05: 로컬 /health 수동 측정. ZERO_PASSIVE_PROBE_V1=0/ENV=0/예외면 None -> 기존 실호출 측정."""
    try:
        _zt680_neon_path()
        from zero_token_replacements.z05_passive_endpoint_health import passive_probe_endpoints_zero_token
        return passive_probe_endpoints_zero_token()
    except Exception:
        return None


def summarize_3lines(text: str, public_data: bool = False, ticket_id=None, *,
                     l6_packets=None, l6_binding=None) -> str:
    """핵심 3줄 요약. Cloudflare → NVIDIA → Gemini 순서로 자동 우회(261227).

    public_data=True 이면 공개망(OVHcloud)까지 마지막 후보로 쓴다.
    """
    _z = _z06_extractive(text, 3)
    if _z is not None:
        return _z
    steps = _summary_steps_now(public_data)
    messages = [
        {"role": "system", "content": "핵심만 쉬운 한글 3줄로 요약하라."},
        {"role": "user", "content": _prepare_llm_input(text, 2000)},
    ]
    out, _meta = _chain_call(steps, messages, 500, public_data, timeout=10, ticket_id=ticket_id,
                             l6_packets=l6_packets, l6_binding=l6_binding)
    return out


def summarize_3lines_cerebras(text: str, *, l6_packets=None, l6_binding=None) -> str:
    """(기존 이름 유지) 3줄 요약 — 실패 시 자동으로 다른 무료 망(Cloudflare→NVIDIA→Gemini)으로 우회한다."""
    return summarize_3lines(text, l6_packets=l6_packets, l6_binding=l6_binding)


def summarize_short(text: str, lines: int = 2, public_data: bool = False, timeout: int = 15, ticket_id=None, *,
                    l6_packets=None, l6_binding=None) -> str:
    """핵심 1~2줄 짧은 요약(브리핑용). 공개 페이지 변경 내역처럼 짧은 입력에 쓴다.

    summarize_3lines 와 같은 무료 체인을 쓰되 출력 줄 수와 엔드포인트 타임아웃을 조절한다.
    실패 시 빈 문자열을 돌려준다(호출자가 규칙 기반 요약으로 폴백).
    """
    n = max(1, min(int(lines or 2), 3))
    _z = _z06_extractive(text, n)
    if _z is not None:
        return _z
    steps = list(_summary_steps_now(public_data))
    if not any(str(st[0]) == "gemini" for st in steps):
        steps.append(("gemini", "gemini-3.5-flash-lite"))
    messages = [
        {"role": "system", "content": "핵심만 쉬운 한글 %d줄 이내로 요약하라." % n},
        {"role": "user", "content": _prepare_llm_input(text, 1800)},
    ]
    out, _meta = _chain_call(steps, messages, 450, public_data, timeout=timeout, ticket_id=ticket_id,
                             l6_packets=l6_packets, l6_binding=l6_binding)
    return out


def explain_wrong_item(question: str, wrong_ans: str = "", ticket_id=None, *,
                       l6_packets=None, l6_binding=None) -> str:
    """오답 원인 1~2줄 설명. Cloudflare → NVIDIA → Gemini 자동 우회(261227)."""
    prompt = (
        f"문제/개념: {question}\n오답/헷갈린점: {wrong_ans}\n"
        "핵심 원인을 쉬운 한글 1~2줄로 설명해 줘."
    )
    _pf = _p05_prefilter(prompt, caller="explain_wrong_item")
    if _pf is not None and not _pf.get("allow_llm", True):
        return str(_pf.get("cached_response") or "")
    _prompt = str(_pf.get("prompt") or prompt) if _pf else prompt
    out, _meta = _chain_call(_explain_steps_now(), [{"role": "user", "content": _prompt[:1500]}], 250, False,
                             timeout=8, ticket_id=ticket_id, l6_packets=l6_packets, l6_binding=l6_binding)
    if _pf:
        _p05_record(_pf.get("fingerprint"), out)
    return out


def explain_wrong_item_github(question: str, wrong_ans: str = "", *,
                              l6_packets=None, l6_binding=None) -> str:
    """(기존 이름 유지) 오답 설명 — 이제 GitHub Models 실패 시 자동 우회한다."""
    return explain_wrong_item(question, wrong_ans, l6_packets=l6_packets, l6_binding=l6_binding)


# ───────────────────────── JSON 자가복구 파서 (84탄 #22) ─────────────────────────
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")


def _strip_fence(text: str) -> str:
    """마크다운 코드 펜스(```json ... ```)와 앞뒤 설명을 벗겨낸다."""
    s = str(text or "").strip().lstrip("\ufeff")
    if "```" in s:
        blocks = re.findall(r"```[a-zA-Z0-9_-]*\s*(.*?)```", s, re.S)
        for b in blocks:
            if "{" in b or "[" in b:
                return b.strip()
        s = s.replace("```", " ")
    return s.strip()


def _close_json(s: str) -> str:
    """문자열 밖 괄호 스택을 추적해 닫히지 않은 따옴표·괄호를 보정한다."""
    stack: list[str] = []
    in_str = False
    quote = ""
    esc = False
    for ch in s:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == quote:
                in_str = False
            continue
        if ch == '"':
            in_str = True
            quote = ch
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in "}]":
            if stack and stack[-1] == ch:
                stack.pop()
    out = s
    if in_str:
        out += quote
    while stack:
        out += stack.pop()
    return out


# ───────────── 261227-447 FREE_LLM_JSON_REPAIR_V1: 안전한 1회 무토큰 JSON 복구 ─────────────
# 코드펜스(```json ... ```)·앞뒤 잡담·trailing comma만 걷어낸다.
# 닫히지 않은 괄호를 채우거나 꼬리를 잘라내는 복구는 하지 않는다(깨진 JSON은 None → 가짜 성공 금지).
# 1초 롤백: FREE_LLM_JSON_REPAIR_V1=0 → parse_json_recover 옛 경로 100% 그대로.
def _extract_balanced_json(s: str, start: int) -> str:
    """s[start]('{' 또는 '[')부터 문자열 밖 괄호가 정확히 닫히는 지점까지. 실패 시 ""."""
    stack: list[str] = []
    in_str = False
    esc = False
    for i in range(start, len(s)):
        ch = s[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in "}]":
            if not stack or stack[-1] != ch:
                return ""
            stack.pop()
            if not stack:
                return s[start:i + 1]
    return ""


def _drop_trailing_commas(s: str) -> str:
    """문자열 밖에서 닫힘 괄호(} ]) 바로 앞에 남은 trailing comma만 제거한다."""
    out: list[str] = []
    in_str = False
    esc = False
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == ",":
            j = i + 1
            while j < n and s[j] in " \t\r\n":
                j += 1
            if j < n and s[j] in "}]":
                i += 1  # comma만 버리고 다음 문자로
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def repair_json_once(text):
    """261227-447: 1회 무토큰 JSON 복구(코드펜스·앞뒤 잡담·trailing comma만). 실패 시 None."""
    if isinstance(text, (dict, list)):
        return text
    if text is None:
        return None
    raw = str(text).strip().lstrip("\ufeff")
    if not raw:
        return None
    try:   # 이미 정상 JSON이면 손대지 않는다
        val = json.loads(raw)
        if isinstance(val, (dict, list)):
            return val
    except Exception:  # noqa: BLE001
        pass
    blocks = []
    if "```" in raw:
        blocks = [b.strip() for b in re.findall(r"```[a-zA-Z0-9_-]*\s*(.*?)```", raw, re.S)
                  if "{" in b or "[" in b]
    cands = blocks + [raw]
    for core in cands:
        starts = [i for i, ch in enumerate(core) if ch in "{["]
        for st in starts[:50]:
            seg = _extract_balanced_json(core, st)
            if not seg:
                continue
            fixed = _drop_trailing_commas(seg).strip()
            try:
                val = json.loads(fixed)
                if isinstance(val, (dict, list)):
                    return val
            except Exception:  # noqa: BLE001
                continue
    return None


def parse_json_recover(text):
    """마크다운 껍데기 제거 + 괄호 짝맞춤 보정으로 LLM 응답을 JSON으로 최대한 복구. 실패 시 None."""
    if isinstance(text, (dict, list)):
        return text
    if text is None:
        return None
    if json_repair_enabled():   # 261227-447: 안전 복구만(실패 시 None — 가짜 성공 금지)
        return repair_json_once(text)
    if _guard is not None and _guard.enabled():  # 261227-ABSORB-LLM-PROXY-GUARD: 코드펜스/괄호 최소 복구 공용
        _v = _guard.parse_json_lenient(text)
        if isinstance(_v, (dict, list)):
            return _v
    core = _strip_fence(str(text))
    if not core:
        return None
    starts = [i for i, ch in enumerate(core) if ch in "{["]
    cands = [core] + [core[st:] for st in starts[:3]]
    for base in list(cands):
        for make in (lambda x: x, _close_json):
            c = _TRAILING_COMMA_RE.sub(r"\1", make(base).strip())
            try:
                val = json.loads(c)
                if isinstance(val, (dict, list)):
                    return val
            except Exception:
                pass
    # 꼬리 절단 복구: 마지막 닫힘/경계 지점에서 잘라내고 다시 닫아 본다
    base = core[starts[0]:] if starts else core
    cut_points = [m.start() for m in re.finditer(r"[}\]]|,\s*(?=[{\"])", base)]
    for cp in reversed(cut_points[-400:]):
        seg = _TRAILING_COMMA_RE.sub(r"\1", _close_json(base[:cp].rstrip().rstrip(",")))
        try:
            val = json.loads(seg)
            if isinstance(val, (dict, list)):
                return val
        except Exception:
            continue
    return None


def ask_json(prompt: str, max_tokens: int = 800, timeout: int = 45,
             agent: str = "json_rr", call_fn=None, repair_retry: bool = True, ticket_id=None, *,
             l6_packets=None, l6_binding=None):
    """무료 LLM 응답을 JSON으로 받아 자가복구 파싱. 실패하면 1회 재요청(수리 프롬프트)으로 복구."""
    if call_fn is None:
        def call_fn(p, mt, to):  # noqa: E306 — 기본 호출 경로
            return free_round_robin(p, max_tokens=mt, timeout=to, agent=agent, ticket_id=ticket_id,
                                    l6_packets=l6_packets, l6_binding=l6_binding)
    text = call_fn(str(prompt), max_tokens, timeout)
    val = parse_json_recover(text)
    if val is not None or not repair_retry:
        return val
    repair_prompt = (str(prompt) + "\n\n[중요] 이전 응답은 JSON으로 파싱되지 않았어요. 설명·마크다운 없이 "
                     "유효한 JSON 객체 하나만 다시 출력하세요.")
    return parse_json_recover(call_fn(repair_prompt, max_tokens, timeout))



# ───────────── 261228 구조개선-3 PACK2_PACK_DATA_V1: pack_data·chaos_rates 흡수 ─────────────
# free-llm-router(singhhimanshu2901)의 패턴을 얇게 흡수.
# pack_data: 같은 키를 반복하는 JSON 레코드 목록을 {keys, rows} 표로 접어 입력 토큰을 줄인다(더 짧을 때만).
# chaos_rates: 429 카오스 시험용 확률 판정 — 테스트에서만 호출하고 운영 호출 경로는 건드리지 않는다.
# 롤백(1초): FREE_LLM_PACK_DATA_V1=0 → pack_data 가 원본을 그대로 돌려준다.
def pack_data_enabled():
    return os.getenv("FREE_LLM_PACK_DATA_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def pack_data(records, max_keys: int = 24):
    """반복 키 dict 목록을 {"__packed__": "table_v1", "keys": [...], "rows": [[...]]} 로 접는다.
    대상이 아니거나(리스트 아님·dict 아님·키 과다) 접은 쪽이 더 길면 원본을 그대로 돌려준다."""
    if not pack_data_enabled():
        return records
    try:
        if not isinstance(records, list) or len(records) < 2:
            return records
        if not all(isinstance(r, dict) for r in records):
            return records
        keys: list = []
        for r in records:
            for k in r.keys():
                if k not in keys:
                    keys.append(k)
        if len(keys) < 2 or len(keys) > max_keys:
            return records
        rows = [[r.get(k) for k in keys] for r in records]
        packed = {"__packed__": "table_v1", "keys": keys, "rows": rows}
        if len(json.dumps(packed, ensure_ascii=False)) >= len(json.dumps(records, ensure_ascii=False)):
            return records
        return packed
    except Exception:  # noqa: BLE001
        return records


def unpack_data(packed):
    """pack_data 로 접힌 표를 원래 레코드 목록으로 되돌린다. 접힌 형식이 아니면 그대로 돌려준다."""
    if isinstance(packed, dict) and packed.get("__packed__") == "table_v1":
        keys = packed.get("keys") or []
        return [dict(zip(keys, row)) for row in (packed.get("rows") or [])]
    return packed


def chaos_rates(rate, rng=None):
    """429 카오스 시험: 확률 rate(0~1)로 429 를 흉내 낼지 판정한다. 운영 경로에서는 호출하지 않는다."""
    try:
        r = float(rate)
    except Exception:  # noqa: BLE001
        return False
    if r <= 0:
        return False
    if r >= 1:
        return True
    import random as _random
    draw = rng() if callable(rng) else _random.random()
    return draw < r


# ───────────────────────── 지원팀 7역할 라우터 ─────────────────────────
def _find_recipe(role: str):
    data = _load_recipes()
    roles = data.get("roles") if isinstance(data, dict) else data
    if not isinstance(roles, list):
        return None
    r = str(role or "").strip()
    if not r:
        return None
    for it in roles:
        if isinstance(it, dict) and (it.get("id") == r or it.get("role") == r):
            return it
    for it in roles:
        nm = str((it or {}).get("role") or "")
        if nm and (r in nm or nm in r):
            return it
    return None


def call_role_detail(role: str, prompt: str, max_tokens: int = 600,
                     public_data: bool = False, temperature=None, meta: dict | None = None,
                     ticket_id=None, *, l6_packets=None, l6_binding=None) -> dict:
    """agent_team_recipes.json 의 역할 하나를 실제 무료 경로(primary→fallback)로 호출한다."""
    _ident = _flh_identity("free_llm_helper.call_role_detail", ticket_id=ticket_id)   # 261230 L5-B: OFF면 None
    def _lin(_res):
        if _ident is not None and isinstance(_res, dict):
            _res["lineage_id"] = _ident.lineage_id
            _res["identity_kind"] = _ident.kind
            if _ident.warning:
                _res["identity_warning"] = _ident.warning[:160]
        return _res
    if meta is not None and _guard is not None and _guard.enabled():
        try:  # 261227-ABSORB-LLM-PROXY-GUARD: Heavy(대상파일>5·아키텍처 키워드) 입구 차단
            _hv = _guard.classify_heavy(meta, prompt_text=str(prompt or ""))
            if _hv.get("tag") == "heavy":
                return _lin({"ok": False, "text": "",
                        "error": "heavy_blocked: " + ",".join(_hv.get("reasons") or [])[:160],
                        "role": role, "tried": []})
        except Exception:
            pass
    item = _find_recipe(role)
    if not item:
        return _lin({"ok": False, "text": "", "error": "recipe_not_found", "role": role, "tried": []})
    route = item.get("n100_route") or {}
    steps = []
    if isinstance(route.get("primary"), dict):
        steps.append(route["primary"])
    for st in route.get("fallback") or []:
        if isinstance(st, dict):
            steps.append(st)
    steps = _without_locked_steps(steps)   # 261227 ROUTER_LIMIT_LOCK_V1: 한도 잠금 엔드포인트 건너뛰기
    _caller = "role:%s" % (item.get("id") or role)
    _cool = caller_cooldown_remaining(_caller) if steps else 0.0
    if _cool > 0:  # 261231-315: 5연속 실패 호출자 10분 냉각(차단 호출은 다시 세지 않음)
        return _lin({"ok": False, "text": "", "error": f"caller_cooldown:{_cool:.0f}s",
                     "role": role, "tried": []})
    messages = [{"role": "user", "content": str(prompt or "")}]
    max_tokens = max(int(max_tokens or 0), int(route.get("min_max_tokens") or 0))
    tried = []
    _budget = int(os.getenv("FREE_LLM_CALL_BUDGET", "3")) if os.getenv("FREE_LLM_CALL_BUDGET_V1", "1") != "0" else 999
    for st in steps:
        if len(tried) >= _budget:
            break
        eid = _norm_eid(st.get("endpoint"))
        mdl = st.get("model")
        try:
            _to = int(st.get("timeout") or (35 if eid == "nvidia" else DEFAULT_TIMEOUT))
        except (TypeError, ValueError):
            _to = DEFAULT_TIMEOUT
        _mt = max(max_tokens, 1200) if eid == "nvidia" else max_tokens  # 261227: NVIDIA 추론형 reasoning 토큰 여유
        _l6b = _l6_bind_for(l6_packets, l6_binding, eid)   # 261231 SLOT3: L6 정체성(있을 때만)
        res = _call_endpoint(eid, messages, model=mdl, max_tokens=_mt,
                             timeout=_to, public_data=public_data, temperature=temperature, ticket_id=ticket_id,
                             **(({"l6_binding": _l6b}) if _l6b else {}))
        if not res.get("l6_logged"):   # gemini 관측행은 _call_endpoint 가 이미 남김(중복 0)
            _usage_log(eid, mdl or "", res.get("text") if res.get("ok") else "", res.get("ms"),
                       "role:%s" % (item.get("id") or role), "" if res.get("ok") else str(res.get("error") or "fail"),
                       ticket_id=ticket_id, via_proxy=bool(res.get("via_proxy_logged")),
                       usage=res.get("provider_usage"), l6_binding=_l6b)
        tried.append({"endpoint": eid, "model": mdl, "ok": bool(res.get("ok")),
                      "status": res.get("status"), "ms": res.get("ms"), "error": res.get("error")})
        if res.get("ok") and res.get("text"):
            _caller_cooldown_record(_caller, True)
            return _lin({"ok": True, "text": res["text"], "endpoint": eid, "model": mdl,
                    "ms": res.get("ms"), "role": item.get("role"), "tried": tried})
    if tried:  # 실제로 시도한 입구 호출만 실패로 센다
        _caller_cooldown_record(_caller, False)
    return _lin({"ok": False, "text": "", "role": item.get("role"), "tried": tried,
            "error": tried[-1]["error"] if tried else "no_route"})


def call_role(role: str, prompt: str, max_tokens: int = 600,
              public_data: bool = False, temperature=None, meta: dict | None = None,
              ticket_id=None, *, l6_packets=None, l6_binding=None) -> str:
    """지원팀 7역할 호출(텍스트만 반환). 실패 시 빈 문자열."""
    res = call_role_detail(role, prompt, max_tokens=max_tokens, public_data=public_data,
                           temperature=temperature, meta=meta, ticket_id=ticket_id,
                           l6_packets=l6_packets, l6_binding=l6_binding)
    return res.get("text", "") if res.get("ok") else ""


def list_roles() -> list:
    """레시피 7역할과 실제 호출 경로 요약."""
    data = _load_recipes()
    roles = data.get("roles") if isinstance(data, dict) else data
    out = []
    for it in roles or []:
        if not isinstance(it, dict):
            continue
        route = it.get("n100_route") or {}
        pri = route.get("primary") or {}
        out.append({
            "id": it.get("id"),
            "role": it.get("role"),
            "primary": f"{pri.get('endpoint')}:{pri.get('model')}",
            "fallback_count": len(route.get("fallback") or []),
        })
    return out


# ───────────────────────── 무료망 상태 실측 ─────────────────────────
_PROBE_PROMPT = "산소의 원자번호를 한 줄로 답해줘."
_PROBE_MODEL = {
    "cerebras": "gpt-oss-120b",
    "github-models": "openai/gpt-4o-mini",
    "ovhcloud": "gpt-oss-120b",
    "groq": "openai/gpt-oss-120b",
    "openrouter": "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "gemini": "gemini-3.5-flash-lite",
    "nvidia": "nvidia/nemotron-3.5-lightning-30b-a3b",
}


def probe_free_endpoints(timeout: int = 12) -> list:
    """무료망 전체에 작은 공개 질문 1개씩 보내 실제 상태(latency)를 잰다.

    - disabled 엔드포인트는 호출하지 않고 비활성 사유만 보고한다.
    - public_data_only 엔드포인트에는 공개 상식 질문만 보낸다(public_data=True).
    - 전체 예산 55초(추론 모델 nvidia 는 최대 20초)를 넘으면 남은 것은 건너뛴다.
      (timer-hub daily 가 180초 상한이므로 리포트가 상한에 걸리지 않게 한다)
    """
    _passive = _z05_passive_probe()
    if _passive is not None:
        return _passive
    table, order = _endpoint_table(force=True)
    results = []
    deadline = time.time() + 55.0
    for eid in order:
        ep = table.get(eid) or {}
        if ep.get("disabled"):
            results.append({"id": eid, "disabled": True, "ok": False, "status": None, "ms": 0,
                            "model": "", "detail": str(ep.get("disabled_reason") or "disabled")[:120]})
            continue
        if time.time() > deadline:
            results.append({"id": eid, "disabled": False, "ok": False, "status": None, "ms": 0,
                            "model": "", "detail": "probe_budget_exceeded"})
            continue
        model = _PROBE_MODEL.get(eid) or (ep.get("models") or [""])[0]
        _mt = 1200 if eid == "nvidia" else 300  # 추론형 모델은 reasoning 토큰을 따로 먹는다
        _to = max(timeout, 20) if eid == "nvidia" else timeout
        res = _call_endpoint(eid, [{"role": "user", "content": _PROBE_PROMPT}], model=model,
                             max_tokens=_mt, timeout=_to, public_data=True, force=True)
        results.append({
            "id": eid,
            "disabled": False,
            "ok": bool(res.get("ok")),
            "status": res.get("status"),
            "ms": res.get("ms", 0),
            "model": model,
            "public_data_only": bool(ep.get("public_data_only")),
            "detail": (res.get("text") or "")[:60].replace("\n", " ") if res.get("ok") else str(res.get("error") or "")[:120],
        })
    return results



def probe_model_health(eid: str, model: str, *, keys: list[str] | None = None, max_tokens: int = 8,
                       timeout: int = 25, prompt: str = "ping",
                       agent: str | None = "model_health_watch") -> dict:
    """업스트림 모델 하나를 직접 찔러 생존을 확인한다 (model_health_watch 전용 진단).

    회로(cooldown)·모델가드 상태 같은 공용 라우터 상태를 건드리지 않는 단발 진단 호출이다.
    반환: {"status": ok|empty|degraded|missing|timeout|error, "seconds": float, "note": str, "http": int|None}
    """
    eid = _norm_eid(eid)
    table, _order = _endpoint_table()
    ep = table.get(eid) or {}
    if not str(ep.get("base_url") or "").strip():
        return {"status": "error", "seconds": 0.0, "note": "unknown_endpoint", "http": None}
    key = ""
    if not ep.get("keyless"):
        cand = [k for k in (keys or []) if k]
        key = cand[0] if cand else _load_env_key(str(ep.get("key_env") or ""))
        if not key:
            return {"status": "error", "seconds": 0.0, "note": "missing_key", "http": None}
    url = _build_url(ep, model, key)
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
               "max_tokens": int(max_tokens)}
    headers = {"Content-Type": "application/json", "User-Agent": "Hermes-Free/1.0"}
    if key and ep.get("kind") != "gemini":
        headers["Authorization"] = "Bearer " + key
    for k, v in (ep.get("extra_headers") or {}).items():
        headers[str(k)] = str(v)
    headers = inject_agent_header(headers, agent=agent)
    t0 = time.time()
    try:
        req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                     headers=headers)
        if (os.getenv("HERMES_L6") == "1" and os.getenv("L6_PHASE") == "1" and os.getenv("ENV") != "0"):
            raise PermissionError("L6_PROXY_ONLY")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", errors="ignore"))
        secs = time.time() - t0
        ok = bool(data.get("choices")) or bool(_extract_text(ep, data))
        return {"status": "ok" if ok else "empty", "seconds": secs, "note": "", "http": 200}
    except urllib.error.HTTPError as e:
        secs = time.time() - t0
        try:
            txt = e.read()[:200].decode("utf-8", "replace")
        except Exception:
            txt = ""
        low = txt.lower()
        if "degraded" in low:
            return {"status": "degraded", "seconds": secs, "note": "DEGRADED function", "http": e.code}
        if e.code in (404, 410) or "not found" in low or "invalid model" in low or "gone" in low:
            return {"status": "missing", "seconds": secs, "note": f"HTTP {e.code} 모델 없음", "http": e.code}
        return {"status": "error", "seconds": secs, "note": f"HTTP {e.code}", "http": e.code}
    except Exception as e:  # noqa: BLE001 — 진단 호출은 예외를 밖으로 던지지 않는다
        secs = time.time() - t0
        _reason = str(getattr(e, "reason", e)).lower()
        if isinstance(e, TimeoutError) or "timed out" in _reason or "timeout" in _reason:
            return {"status": "timeout", "seconds": secs, "note": type(e).__name__, "http": None}
        return {"status": "error", "seconds": secs, "note": type(e).__name__, "http": None}


def call_unified_pipeline(prompt: str, *, caller: str, ticket_id: str = "",
                          role: str = "executor", max_tokens: int = 600,
                          timeout: float = 30.0, allow_cache: bool = True,
                          transport=None) -> dict:
    """단일 LLM 파이프라인(llm_pipeline_v1) 공식 진입점 (롤백: LLM_SINGLE_PIPELINE_V1=0)."""
    from zr_modules import llm_pipeline_v1 as _lpv1
    if _lpv1.pipeline_enforce_enabled():
        _lpv1.install_bypass_guard()
    return _lpv1.call_llm_unified(
        prompt, caller=caller, ticket_id=ticket_id, role=role,
        max_tokens=max_tokens, timeout=timeout, allow_cache=allow_cache,
        transport=transport,
    )


if __name__ == "__main__":
    import sys as _sys
    _argv = list(_sys.argv[1:])
    # 261228 LLM_USAGE_TICKET_ID_V1: --ticket-id <id> / --ticket-id=<id> 인자 → llm-usage 행에 ticket_id 기록
    for _ti, _a in enumerate(list(_argv)):
        if _a in ("--ticket-id", "--ticket_id", "--ticket"):
            if _ti + 1 < len(_argv):
                os.environ["LLM_TICKET_ID"] = _argv[_ti + 1]
                del _argv[_ti:_ti + 2]
            else:
                del _argv[_ti:_ti + 1]
            break
        if _a.startswith(("--ticket-id=", "--ticket_id=", "--ticket=")):
            os.environ["LLM_TICKET_ID"] = _a.split("=", 1)[1]
            del _argv[_ti:_ti + 1]
            break
    if "--rr" in _argv:
        _i = _argv.index("--rr")
        print(free_round_robin(" ".join(_argv[_i + 1:]) or "한 줄로 인사해줘.", max_tokens=800))
    elif "--circuit" in _argv:
        print(json.dumps(circuit_status(), ensure_ascii=False, indent=1))
    elif "--probe" in _argv:
        for row in probe_free_endpoints():
            print(json.dumps(row, ensure_ascii=False))
    elif "--roles" in _argv:
        for row in list_roles():
            print(json.dumps(row, ensure_ascii=False))
    elif len(_argv) > 2 and _argv[0] == "--role":
        print(call_role(_argv[1], " ".join(_argv[2:]) or "한 줄로 인사해줘."))
    else:
        print("usage: free_llm_helper.py --probe | --roles | --role <역할> <질문> [--ticket-id <id>]")
