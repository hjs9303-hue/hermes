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
import json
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
_MODEL_GUARD_CACHE = {"mtime": -1.0, "data": {}}
_MODEL_GUARD_LOCK = threading.Lock()


def _llm_guard_enabled() -> bool:
    return os.getenv("ENABLE_LLM_GUARD", "1") != "0"


def _model_quarantine_sec() -> float:
    try:
        return float(os.getenv("LLM_MODEL_QUARANTINE_SEC", "600"))
    except ValueError:
        return 600.0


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
    return os.getenv("FREE_LLM_JSON_REPAIR_V1", "1").strip() != "0"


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
        "open_max_sec": _num("FREE_LLM_CIRCUIT_OPEN_MAX_SEC", 7200.0),
        "probe_sec": _num("FREE_LLM_CIRCUIT_PROBE_SEC", 600.0),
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


def order_steps_by_circuit(steps):
    """생존 레인 우선 정렬: CLOSED 먼저, 소프트 가중치 (1-실패율)^2 큰 순, OPEN은 맨 뒤.

    261227 ROUTER_LIMIT_LOCK_V1: state/limit_locks.json 한도 잠금 중인 레인은 맨 뒤로,
    같으면 충전 주기 순서(무료→5h→매일→주간→무제한)가 짧은 레인을 먼저 쓴다.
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
        return list(steps)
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
        ranked.append((locked, pri, qrank, -round(soft, 4), i, s))
    ranked.sort(key=lambda t: (t[0], t[1], t[2], t[3], t[4]))
    return [t[5] for t in ranked]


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
    if keep and os.getenv("FREE_LLM_SKIP_DISABLED_V1", "1") != "0":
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


def _payload_for(ep: dict, model: str, messages: list, max_tokens: int, temperature):
    if ep.get("kind") == "gemini":
        text = "\n".join(str(m.get("content") or "") for m in messages if isinstance(m, dict))
        gen = {"maxOutputTokens": int(max_tokens), "temperature": 0.2 if temperature is None else temperature}
        return {"contents": [{"role": "user", "parts": [{"text": text}]}], "generationConfig": gen}
    body = {"model": model, "messages": messages, "max_tokens": int(max_tokens)}
    if temperature is not None:
        body["temperature"] = temperature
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


def _proxy_route_raw(eid: str, model: str, payload: dict, timeout: int = DEFAULT_TIMEOUT,
                     agent: str | None = None):
    """:18081 /v1/chat/completions 경유 1회. 성공 시 응답 원문(str), 실패 시 None(직통 폴백)."""
    ids = _proxy_route_models()
    if ids is None:
        _proxy_route_bump("direct_fallback_calls", "preflight_failed")
        return None
    if model not in ids:
        _proxy_route_bump("direct_fallback_calls", "model_not_registered:" + str(eid))
        return None
    headers = inject_agent_header(
        {"Content-Type": "application/json", "User-Agent": "Hermes-Free/1.0"}, agent=agent)
    try:
        req = urllib.request.Request(
            PROXY_ROUTE_URL.rstrip("/") + "/v1/chat/completions",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=max(float(timeout or 0), 1.0)) as r:
            if getattr(r, "status", 0) != 200:
                _proxy_route_bump("direct_fallback_calls", "http_%s" % getattr(r, "status", 0))
                return None
            raw = r.read().decode("utf-8", errors="ignore").strip()
            cache_hdr = str(r.headers.get("X-Hermes-Cache") or "").lower()
    except urllib.error.HTTPError as exc:
        _proxy_route_bump("direct_fallback_calls", "http_%s" % exc.code)
        return None
    except Exception as exc:  # noqa: BLE001 — 프록시 장애는 직통 폴백으로 흡수
        _proxy_route_bump("direct_fallback_calls", type(exc).__name__)
        return None
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("choices"):
            raise ValueError("no_choices")
    except Exception:
        _proxy_route_bump("direct_fallback_calls", "invalid_response")
        return None
    _proxy_route_bump("proxy_calls")
    if cache_hdr == "hit":
        _proxy_route_bump("proxy_cache_hits")
    return raw


def _call_endpoint(eid: str, messages: list, model: str | None = None, max_tokens: int = 400,
                   timeout: int = DEFAULT_TIMEOUT, public_data: bool = False,
                   force: bool = False, temperature=None, agent: str | None = None) -> dict:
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
            return {"ok": False, "text": "", "status": None, "ms": 0,
                    "error": "error_hash_stop: 같은 오류 3회 연속 — 상위 큐로 에스컬레이션"}
    # === /LLM_PROXY_GUARD_V1 ===
    _circ_ok, _circ_reason, _circ_probe = circuit_allow(eid, force=force)
    if not _circ_ok:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": _circ_reason, "skipped": True}
    if not force and not _circ_probe and circuit_open(eid):
        circuit_record(eid, False, None)   # 단기 회로로 건너뛴 요청도 운영 실패율과 같은 셈법으로 센다
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "circuit_open"}
    model = model or (ep.get("models") or [""])[0]
    if not model:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "no_model"}
    if not force and model_quarantined(eid, model) > 0:
        circuit_record(eid, False, None)
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "model_quarantined"}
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
    payload = _payload_for(ep, model, messages, max_tokens, temperature)
    raw = None
    # 261228 PROXY_ROUTE_V1: :18081 llm_proxy 경유 (롤백 LLM_PROXY_ROUTE_V1=0, 실패 시 카운터+1 후 직통 폴백)
    if proxy_route_enabled() and ep.get("kind") != "gemini" and not ep.get("keyless"):
        raw = _proxy_route_raw(eid, model, payload, timeout=timeout, agent=agent)
    # 28) 통신 지수 백오프: 일시 네트워크 오류만 2s→4s→8s 로 최대 3회 재시도
    try:
        max_retry = int(os.getenv("LLM_BACKOFF_MAX_RETRY", "3")) if _llm_guard_enabled() else 0
        backoff_base = float(os.getenv("LLM_BACKOFF_BASE_SEC", "2"))
    except ValueError:
        max_retry, backoff_base = 3, 2.0
    attempts = 1 + max(0, max_retry)
    attempt = -1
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
                    attempt -= 1   # 슬롯 회전은 기존 재시도 예산(attempts)을 쓰지 않는다
                    continue
            # 261225-P1-LOAD-DISTRIBUTE-0TOK: 429/503 은 안전 지수 백오프로 잠깐 재시도
            # (기본 2회 · 최대 10초, Retry-After 존중). 롤백: LLM_429_RETRY=0.
            if exc.code in (429, 503) and _llm_guard_enabled() and os.getenv("LLM_429_RETRY", "1") != "0":
                try:
                    _max429 = int(os.getenv("LLM_429_MAX_RETRY", "2"))
                except ValueError:
                    _max429 = 2
                if attempt < _max429 and attempt + 1 < attempts:
                    try:
                        _ra = float(exc.headers.get("Retry-After") or 0)
                    except Exception:
                        _ra = 0.0
                    _wait429 = min(10.0, max(_ra, backoff_base * (2 ** attempt)))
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
            _bump(False)
            return {"ok": False, "text": "", "status": exc.code, "ms": ms,
                    "error": f"HTTP {exc.code}: {snippet}"}
        except Exception as exc:  # noqa: BLE001 — 헬퍼는 절대 예외를 밖으로 던지지 않는다
            if attempt + 1 < attempts:
                try:
                    _BACKOFF_SLEEP(backoff_base * (2 ** attempt))
                except Exception:
                    pass
                continue
            ms = int((time.time() - t0) * 1000)
            _record_circuit(eid, None)
            _model_guard_record(eid, model, False, None)
            circuit_record(eid, False, None)
            _bump(False)
            return {"ok": False, "text": "", "status": None, "ms": ms,
                    "error": f"{type(exc).__name__}: {str(exc)[:100]}"}
    ms = int((time.time() - t0) * 1000)
    if not raw:
        _record_circuit(eid, None)
        _model_guard_record(eid, model, False, None)
        circuit_record(eid, False, 200)
        _bump(False)
        return {"ok": False, "text": "", "status": 200, "ms": ms, "error": "empty_body"}
    try:
        data = json.loads(raw)
    except Exception as exc:  # 응답 본문이 JSON이 아닌 경우(일시 오류 아님 — 재시도 없이 실패)
        _record_circuit(eid, None)
        circuit_record(eid, False, 200)
        _bump(False)
        return {"ok": False, "text": "", "status": 200, "ms": ms,
                "error": f"invalid_json: {type(exc).__name__}: {str(exc)[:80]}"}
    text = _extract_text(ep, data)
    if not text:
        # 200이지만 본문이 비면 이 경로는 지금 쓸 수 없는 것으로 본다.
        circuit_record(eid, False, 200)
        _bump(False)
        return {"ok": False, "text": "", "status": 200, "ms": ms, "error": "empty_content"}
    _clear_circuit(eid)
    _model_guard_record(eid, model, True, 200)
    circuit_record(eid, True, 200)
    try:  # 261227-ABSORB-LLM-PROXY-GUARD: 성공 시 error_hash 연속 이력 초기화
        if _guard is not None and _guard.enabled():
            _guard.note_success(_g_caller)
    except Exception:
        pass
    _bump(True)
    return {"ok": True, "text": text, "status": 200, "ms": ms, "error": ""}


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
                timeout: int = DEFAULT_TIMEOUT) -> tuple[str, dict]:
    steps = _without_locked_steps(steps)   # 261227 ROUTER_LIMIT_LOCK_V1: 한도 잠금 엔드포인트 건너뛰기
    last = {}
    for step in steps:
        eid, model = step[0], step[1]
        _mt, _to = max_tokens, timeout
        if _norm_eid(eid) == "nvidia":
            # 261227: NVIDIA 추론 모델은 reasoning 토큰을 따로 먹어 500토큰·10초로는 빈 응답/타임아웃이 난다
            _mt, _to = max(int(max_tokens or 0), 1200), max(int(timeout or 0), 35)
        res = _call_endpoint(eid, messages, model=model, max_tokens=_mt,
                             timeout=_to, public_data=public_data)
        _ok = bool(res.get("ok") and res.get("text"))
        _usage_log(_norm_eid(eid), model, res.get("text") if _ok else "", res.get("ms"),
                   "free_llm_chain", "" if _ok else str(res.get("error") or "fail"))
        last = {"endpoint": eid, "model": model, "status": res.get("status"),
                "ms": res.get("ms"), "error": res.get("error")}
        if _ok:
            return res["text"], {"endpoint": eid, "model": model, "ms": res.get("ms")}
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
RR_USAGE_PATH = pathlib.Path("/home/fred9303/.hermes/logs/llm-usage.jsonl")


def _rr_iso() -> str:
    s = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return (s[:-2] + ":" + s[-2:]) if len(s) >= 5 else s


def _b3_llm_fields():
    """261227 LASTSHOT-2: HERMES_TICKET_ID·HERMES_LEASE_EPOCH 가 있을 때만 llm-usage 행에 ticket·lease_gen 을 싣는다. 롤백 BOUNDARY_TRACE3_V1=0."""
    try:
        if os.getenv("BOUNDARY_TRACE3_V1", "1").strip().lower() in ("0", "false", "off", "no"):
            return {}
        out = {}
        tid = str(os.getenv("HERMES_TICKET_ID", "") or "").strip()
        if tid:
            out["ticket"] = tid[:80]
        lg = str(os.getenv("HERMES_LEASE_EPOCH", "") or os.getenv("HERMES_LEASE_GEN", "") or "").strip()
        if lg:
            out["lease_gen"] = int(lg) if lg.isdigit() else lg[:20]
        return out
    except Exception:
        return {}


def _rr_log(eid: str, model: str, text: str, ms, agent: str, error: str = "") -> None:
    """일꾼별·모델별 성공/실패 로그(프록시 llm-usage.jsonl 과 같은 형식 + free_rr 표시 + ms)."""
    try:
        rec = {"ts": _rr_iso(), "model": model, "provider": eid,
               "in": 0, "out": max(0, len(text or "") // 4), "agent": agent,
               "cached": 0, "free_rr": True, "ok": not bool(error), "ms": int(ms or 0)}
        if error:
            rec["ok"] = False
            rec["error"] = error[:160]
        rec.update(_b3_llm_fields())   # 261227 LASTSHOT-2
        RR_USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with RR_USAGE_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _usage_log(eid: str, model: str, text: str, ms, agent: str, error: str = "") -> None:
    """역할·요약 체인 호출도 llm-usage.jsonl 에 남긴다(261227 · 오늘 성공률·속도 실측용). 롤백: FREE_LLM_USAGE_LOG_V1=0."""
    if os.getenv("FREE_LLM_USAGE_LOG_V1", "1") == "0":
        return
    try:
        rec = {"ts": _rr_iso(), "model": model, "provider": eid,
               "in": 0, "out": max(0, len(text or "") // 4), "agent": agent,
               "cached": 0, "free_role": True, "ok": not bool(error), "ms": int(ms or 0)}
        if error:
            rec["ok"] = False
            rec["error"] = error[:160]
        rec.update(_b3_llm_fields())   # 261227 LASTSHOT-2
        RR_USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with RR_USAGE_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def free_round_robin(prompt: str, max_tokens: int = 800, timeout: int = 45,
                     agent: str = "backlog_worker_rr", start_provider: str | None = None,
                     max_tries: int | None = None) -> str:
    """무료 라운드로빈 호출(기본: cloudflare↔nvidia, 예비 gemini/gemini_2). 성공 시 본문, 전부 실패면 "".

    FREE_ROUND_ROBIN_V1=0 이면 비활성(빈 문자열). 예외는 밖으로 던지지 않는다.
    """
    if os.getenv("FREE_ROUND_ROBIN_V1", "1") == "0":
        return ""
    text_in = str(prompt or "")
    if len(text_in.strip()) < 20:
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
    n = len(_steps)
    start = None
    if start_provider:
        for i, (eid, _m) in enumerate(_steps):
            if eid == start_provider:
                start = i
                break
    with RR_LOCK:
        if start is None:
            start = RR_STATE["idx"] % n
        RR_STATE["idx"] = (start + 1) % n
    tries = n if not max_tries else max(1, min(n, int(max_tries)))
    mt = max(int(max_tokens or 0), 600)
    messages = [{"role": "user", "content": text_in}]
    def _run_steps(steps_seq):
        for _eid, _model in steps_seq:
            _mt_k, _to_k = mt, timeout
            if _eid == "nvidia":
                _mt_k = max(mt, 1200)   # 추론형은 reasoning 토큰을 따로 먹는다
                _to_k = max(int(timeout or 0), 35)
            try:
                _res = _call_endpoint(_eid, messages, model=_model, max_tokens=_mt_k,
                                      timeout=_to_k, public_data=False, agent=agent)
            except Exception as exc:  # noqa: BLE001 — 헬퍼는 절대 예외를 밖으로 던지지 않는다
                _res = {"ok": False, "text": "", "ms": 0, "error": f"{type(exc).__name__}: {str(exc)[:80]}"}
            if _res.get("ok") and _res.get("text"):
                _rr_log(_eid, _model, _res.get("text"), _res.get("ms"), agent)
                return str(_res["text"]).strip()
            _rr_log(_eid, _model, "", _res.get("ms"), agent, error=str(_res.get("error") or "fail"))
        return ""

    out = _run_steps([_steps[(start + k) % n] for k in range(tries)])
    if out:
        return out
    # 261227: 주력(Cloudflare·NVIDIA)이 모두 실패한 호출만 예비(gemini/gemini_2)로 한 번 더 시도
    if cfnv_first_enabled() and not any(str(s[0]) in ("gemini", "gemini_2") for s in _steps):
        return _run_steps(_without_locked_steps(CFNV_BACKUP_STEPS))  # 261227 ROUTER_LIMIT_LOCK_V1
    return ""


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
    """1차 체인 뒤에 예비(gemini/gemini_2)를 붙인다(이미 같은 단계가 있으면 중복 제거)."""
    out = list(primary)
    seen = {(_norm_eid(x[0]), x[1]) for x in out}
    for s in CFNV_BACKUP_STEPS:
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


def summarize_3lines(text: str, public_data: bool = False) -> str:
    """핵심 3줄 요약. Cloudflare → NVIDIA → Gemini 순서로 자동 우회(261227).

    public_data=True 이면 공개망(OVHcloud)까지 마지막 후보로 쓴다.
    """
    steps = _summary_steps_now(public_data)
    messages = [
        {"role": "system", "content": "핵심만 쉬운 한글 3줄로 요약하라."},
        {"role": "user", "content": _prepare_llm_input(text, 2000)},
    ]
    out, _meta = _chain_call(steps, messages, 500, public_data, timeout=10)
    return out


def summarize_3lines_cerebras(text: str) -> str:
    """(기존 이름 유지) 3줄 요약 — 실패 시 자동으로 다른 무료 망(Cloudflare→NVIDIA→Gemini)으로 우회한다."""
    return summarize_3lines(text)


def summarize_short(text: str, lines: int = 2, public_data: bool = False, timeout: int = 15) -> str:
    """핵심 1~2줄 짧은 요약(브리핑용). 공개 페이지 변경 내역처럼 짧은 입력에 쓴다.

    summarize_3lines 와 같은 무료 체인을 쓰되 출력 줄 수와 엔드포인트 타임아웃을 조절한다.
    실패 시 빈 문자열을 돌려준다(호출자가 규칙 기반 요약으로 폴백).
    """
    n = max(1, min(int(lines or 2), 3))
    steps = list(_summary_steps_now(public_data))
    if not any(str(st[0]) == "gemini" for st in steps):
        steps.append(("gemini", "gemini-3.5-flash-lite"))
    messages = [
        {"role": "system", "content": "핵심만 쉬운 한글 %d줄 이내로 요약하라." % n},
        {"role": "user", "content": _prepare_llm_input(text, 1800)},
    ]
    out, _meta = _chain_call(steps, messages, 450, public_data, timeout=timeout)
    return out


def explain_wrong_item(question: str, wrong_ans: str = "") -> str:
    """오답 원인 1~2줄 설명. Cloudflare → NVIDIA → Gemini 자동 우회(261227)."""
    prompt = (
        f"문제/개념: {question}\n오답/헷갈린점: {wrong_ans}\n"
        "핵심 원인을 쉬운 한글 1~2줄로 설명해 줘."
    )
    out, _meta = _chain_call(_explain_steps_now(), [{"role": "user", "content": prompt[:1500]}], 250, False, timeout=8)
    return out


def explain_wrong_item_github(question: str, wrong_ans: str = "") -> str:
    """(기존 이름 유지) 오답 설명 — 이제 GitHub Models 실패 시 자동 우회한다."""
    return explain_wrong_item(question, wrong_ans)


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
             agent: str = "json_rr", call_fn=None, repair_retry: bool = True):
    """무료 LLM 응답을 JSON으로 받아 자가복구 파싱. 실패하면 1회 재요청(수리 프롬프트)으로 복구."""
    if call_fn is None:
        def call_fn(p, mt, to):  # noqa: E306 — 기본 호출 경로
            return free_round_robin(p, max_tokens=mt, timeout=to, agent=agent)
    text = call_fn(str(prompt), max_tokens, timeout)
    val = parse_json_recover(text)
    if val is not None or not repair_retry:
        return val
    repair_prompt = (str(prompt) + "\n\n[중요] 이전 응답은 JSON으로 파싱되지 않았어요. 설명·마크다운 없이 "
                     "유효한 JSON 객체 하나만 다시 출력하세요.")
    return parse_json_recover(call_fn(repair_prompt, max_tokens, timeout))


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
                     public_data: bool = False, temperature=None, meta: dict | None = None) -> dict:
    """agent_team_recipes.json 의 역할 하나를 실제 무료 경로(primary→fallback)로 호출한다."""
    if meta is not None and _guard is not None and _guard.enabled():
        try:  # 261227-ABSORB-LLM-PROXY-GUARD: Heavy(대상파일>5·아키텍처 키워드) 입구 차단
            _hv = _guard.classify_heavy(meta, prompt_text=str(prompt or ""))
            if _hv.get("tag") == "heavy":
                return {"ok": False, "text": "",
                        "error": "heavy_blocked: " + ",".join(_hv.get("reasons") or [])[:160],
                        "role": role, "tried": []}
        except Exception:
            pass
    item = _find_recipe(role)
    if not item:
        return {"ok": False, "text": "", "error": "recipe_not_found", "role": role, "tried": []}
    route = item.get("n100_route") or {}
    steps = []
    if isinstance(route.get("primary"), dict):
        steps.append(route["primary"])
    for st in route.get("fallback") or []:
        if isinstance(st, dict):
            steps.append(st)
    steps = _without_locked_steps(steps)   # 261227 ROUTER_LIMIT_LOCK_V1: 한도 잠금 엔드포인트 건너뛰기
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
        res = _call_endpoint(eid, messages, model=mdl, max_tokens=_mt,
                             timeout=_to, public_data=public_data, temperature=temperature)
        _usage_log(eid, mdl or "", res.get("text") if res.get("ok") else "", res.get("ms"),
                   "role:%s" % (item.get("id") or role), "" if res.get("ok") else str(res.get("error") or "fail"))
        tried.append({"endpoint": eid, "model": mdl, "ok": bool(res.get("ok")),
                      "status": res.get("status"), "ms": res.get("ms"), "error": res.get("error")})
        if res.get("ok") and res.get("text"):
            return {"ok": True, "text": res["text"], "endpoint": eid, "model": mdl,
                    "ms": res.get("ms"), "role": item.get("role"), "tried": tried}
    return {"ok": False, "text": "", "role": item.get("role"), "tried": tried,
            "error": tried[-1]["error"] if tried else "no_route"}


def call_role(role: str, prompt: str, max_tokens: int = 600,
              public_data: bool = False, temperature=None, meta: dict | None = None) -> str:
    """지원팀 7역할 호출(텍스트만 반환). 실패 시 빈 문자열."""
    res = call_role_detail(role, prompt, max_tokens=max_tokens, public_data=public_data,
                           temperature=temperature, meta=meta)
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


if __name__ == "__main__":
    import sys as _sys
    if "--rr" in _sys.argv:
        _i = _sys.argv.index("--rr")
        print(free_round_robin(" ".join(_sys.argv[_i + 1:]) or "한 줄로 인사해줘.", max_tokens=800))
    elif "--circuit" in _sys.argv:
        print(json.dumps(circuit_status(), ensure_ascii=False, indent=1))
    elif "--probe" in _sys.argv:
        for row in probe_free_endpoints():
            print(json.dumps(row, ensure_ascii=False))
    elif "--roles" in _sys.argv:
        for row in list_roles():
            print(json.dumps(row, ensure_ascii=False))
    elif len(_sys.argv) > 2 and _sys.argv[1] == "--role":
        print(call_role(_sys.argv[2], " ".join(_sys.argv[3:]) or "한 줄로 인사해줘."))
    else:
        print("usage: free_llm_helper.py --probe | --roles | --role <역할> <질문>")
