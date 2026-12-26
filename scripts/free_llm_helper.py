#!/usr/bin/env python3
"""Zero-token-cost free LLM helper — 설정 정본 기반 무료 경로 라우터 (2026-12-24 support261224).

정본 설정
  - ~/.hermes/config/free_fallback_endpoints.json : 무료 엔드포인트(상태·모델·지연) 실측 목록
  - ~/.hermes/config/agent_team_recipes.json      : 지원팀 7역할 → 실제 호출 경로(primary/fallback)
  - ~/.hermes/state/llm_router.json               : 프록시 라우팅·서킷(cooldown) 정책

원칙
  1) 어느 한쪽이 실패(네트워크·키·429·402)해도 예외를 밖으로 던지지 않고 빈 문자열("")을
     돌려줘서 호출자(투자 브리핑·RSS·공부앱·지원팀 일일리포트)가 자기 폴백으로 이어간다.
  2) 429/402/5xx 는 엔드포인트 회로(cooldown)를 열어 잠시 건너뛰고 다음 후보로 자동 우회한다.
     (402=24h, 429=120s, 5xx/네트워크=60s — llm_router.json policy 값을 따른다)
  3) public_data_only=true 인 엔드포인트(OVHcloud 등 키 없는 공개망)에는 public_data=True 인
     호출만 보낸다. 내부 자료는 키 있는 무료 경로(Cerebras·GitHub Models 등)로만 간다.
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
        "models": ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/qwen/qwen2.5-coder-32b-instruct", "@cf/meta/llama-3.1-8b-instruct-fast"],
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
_TABLE_CACHE = {"mtime": 0.0, "data": None, "cfg_order": []}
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


def _model_guard_record(eid: str, model: str, ok: bool, status):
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
            rec["until"] = now + _model_quarantine_sec()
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
            if total >= pol["min_samples"] and rate > pol["fail_rate"] and rec.get("state", "CLOSED") == "CLOSED":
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
    """생존 레인 우선 정렬: CLOSED 먼저, 소프트 가중치 (1-실패율)^2 큰 순, OPEN은 맨 뒤."""
    if not _free_circuit_enabled():
        return list(steps)
    try:
        st = circuit_status().get("providers") or {}
    except Exception:  # noqa: BLE001
        return list(steps)
    ranked = []
    for i, s in enumerate(steps):
        eid = _norm_eid(s[0])
        h = st.get(eid) or {}
        state = h.get("state", "CLOSED")
        pri = 0 if state == "CLOSED" else (1 if state == "HALF_OPEN" else 2)
        samples = int(h.get("samples", 0) or 0)
        rate = float(h.get("fail_rate", 0.0) or 0.0)
        soft = max(0.05, (1.0 - min(1.0, rate)) ** 2) if samples >= 3 else 1.0
        ranked.append((pri, -round(soft, 4), i, s))
    ranked.sort(key=lambda t: (t[0], t[1], t[2]))
    return [t[3] for t in ranked]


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


def _endpoint_table(force: bool = False):
    """config JSON + 기본표를 합친 엔드포인트 표. (id -> config, JSON 선언 순서는 cfg_order)"""
    try:
        st = ENDPOINTS_PATH.stat()
    except OSError:
        st = None
    if (not force and _TABLE_CACHE["data"] is not None and st is not None
            and _TABLE_CACHE["mtime"] == st.st_mtime):
        return _TABLE_CACHE["data"], _TABLE_CACHE["cfg_order"]
    table = {k: dict(v) for k, v in _ENDPOINT_DEFAULTS.items()}
    order = []
    if st is not None:
        try:
            cfg = json.loads(ENDPOINTS_PATH.read_text(encoding="utf-8"))
        except Exception:
            cfg = {}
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
    _TABLE_CACHE.update(mtime=st.st_mtime if st else 0.0, data=table, cfg_order=order)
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
    return str(msg.get("content") or msg.get("reasoning_content") or "").strip()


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
    # 28) 통신 지수 백오프: 일시 네트워크 오류만 2s→4s→8s 로 최대 3회 재시도
    try:
        max_retry = int(os.getenv("LLM_BACKOFF_MAX_RETRY", "3")) if _llm_guard_enabled() else 0
        backoff_base = float(os.getenv("LLM_BACKOFF_BASE_SEC", "2"))
    except ValueError:
        max_retry, backoff_base = 3, 2.0
    attempts = 1 + max(0, max_retry)
    raw = None
    for attempt in range(attempts):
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
            _model_guard_record(eid, model, False, exc.code)
            circuit_record(eid, False, exc.code)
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
    last = {}
    for step in steps:
        eid, model = step[0], step[1]
        res = _call_endpoint(eid, messages, model=model, max_tokens=max_tokens,
                             timeout=timeout, public_data=public_data)
        last = {"endpoint": eid, "model": model, "status": res.get("status"),
                "ms": res.get("ms"), "error": res.get("error")}
        if res.get("ok") and res.get("text"):
            return res["text"], {"endpoint": eid, "model": model, "ms": res.get("ms")}
    return "", last


# ───────────────────────── 무료 4종 라운드로빈 (워커 직결용, 261225 WORKER-503) ─────────────────────────
# NVIDIA 503 헛돌림을 없애려고 백로그 워커가 프록시 앞에서 먼저 타는 무료 경로.
# 호출마다 시작 제공자를 한 칸씩 돌리고(cerebras→groq→gemini→openrouter), 실패·회로열림은
# 같은 호출 안에서 다음 제공자로 넘어간다. 결과는 logs/llm-usage.jsonl 에도 남긴다.
# cerebras-last rx261225: 지우 님 지시로 우선순위 맨 뒤 (30일 $5 체험 과금 우려). 롤백: 원래 순서로 원복
RR_STEPS = [
    ("groq", "openai/gpt-oss-120b"),
    ("gemini", "gemini-3.5-flash-lite"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
    ("cerebras", "gpt-oss-120b"),
]
RR_LOCK = threading.Lock()
RR_STATE = {"idx": 0}
RR_USAGE_PATH = pathlib.Path("/home/fred9303/.hermes/logs/llm-usage.jsonl")


def _rr_iso() -> str:
    s = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return (s[:-2] + ":" + s[-2:]) if len(s) >= 5 else s


def _rr_log(eid: str, model: str, text: str, ms, agent: str, error: str = "") -> None:
    """일꾼별·모델별 성공/실패 로그(프록시 llm-usage.jsonl 과 같은 형식 + free_rr 표시)."""
    try:
        rec = {"ts": _rr_iso(), "model": model, "provider": eid,
               "in": 0, "out": max(0, len(text or "") // 4), "agent": agent,
               "cached": 0, "free_rr": True, "ok": not bool(error)}
        if error:
            rec["ok"] = False
            rec["error"] = error[:160]
        RR_USAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        with RR_USAGE_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def free_round_robin(prompt: str, max_tokens: int = 800, timeout: int = 45,
                     agent: str = "backlog_worker_rr", start_provider: str | None = None,
                     max_tries: int | None = None) -> str:
    """무료 4종(cerebras·groq·gemini·openrouter) 라운드로빈 호출. 성공 시 본문, 전부 실패면 "".

    FREE_ROUND_ROBIN_V1=0 이면 비활성(빈 문자열). 예외는 밖으로 던지지 않는다.
    """
    if os.getenv("FREE_ROUND_ROBIN_V1", "1") == "0":
        return ""
    text_in = str(prompt or "")
    if len(text_in.strip()) < 20:
        return ""
    # 261225-P1-ALL-WORKERS-RAIL: DuckDB 성적표 가중치 피드백(없으면 기존 순서 그대로). WORKER_SCORE_V1=0 롤백.
    _steps = RR_STEPS
    if os.getenv("WORKERS_RAIL_V1", "1") != "0" and os.getenv("WORKER_SCORE_V1", "1") != "0":
        try:
            from zr_modules import workers_rail as _wr_sc
            _steps = _wr_sc.weighted_rr_steps(RR_STEPS)
        except Exception:
            _steps = RR_STEPS
    _steps = order_steps_by_circuit(_steps)   # 생존 레인 우선 (FREE_LLM_CIRCUIT_V1=0 이면 그대로)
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
    for k in range(tries):
        eid, model = _steps[(start + k) % n]
        try:
            res = _call_endpoint(eid, messages, model=model, max_tokens=mt,
                                 timeout=timeout, public_data=False, agent=agent)
        except Exception as exc:  # noqa: BLE001 — 헬퍼는 절대 예외를 밖으로 던지지 않는다
            res = {"ok": False, "text": "", "ms": 0, "error": f"{type(exc).__name__}: {str(exc)[:80]}"}
        if res.get("ok") and res.get("text"):
            _rr_log(eid, model, res.get("text"), res.get("ms"), agent)
            return str(res["text"]).strip()
        _rr_log(eid, model, "", res.get("ms"), agent, error=str(res.get("error") or "fail"))
    return ""


# cerebras-last rx261225: 맨 뒤
_SUMMARY_STEPS = [
    ("github-models", "openai/gpt-4o-mini"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
    ("groq", "openai/gpt-oss-120b"),
    ("cerebras", "gpt-oss-120b"),
]
_SUMMARY_STEPS_PUBLIC = _SUMMARY_STEPS + [("ovhcloud", "Meta-Llama-3_3-70B-Instruct")]

# cerebras-last rx261225: 맨 뒤
_EXPLAIN_STEPS = [
    ("github-models", "openai/gpt-4o-mini"),
    ("groq", "openai/gpt-oss-120b"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
    ("cerebras", "gpt-oss-120b"),
]


def summarize_3lines(text: str, public_data: bool = False) -> str:
    """핵심 3줄 요약. Cerebras → GitHub Models → OpenRouter → Groq 순서로 자동 우회.

    public_data=True 이면 공개망(OVHcloud)까지 마지막 후보로 쓴다.
    """
    steps = _SUMMARY_STEPS_PUBLIC if public_data else _SUMMARY_STEPS
    messages = [
        {"role": "system", "content": "핵심만 쉬운 한글 3줄로 요약하라."},
        {"role": "user", "content": _prepare_llm_input(text, 2000)},
    ]
    out, _meta = _chain_call(steps, messages, 500, public_data, timeout=10)
    return out


def summarize_3lines_cerebras(text: str) -> str:
    """(기존 이름 유지) 3줄 요약 — 이제 Cerebras 실패 시 자동으로 다른 무료 망으로 우회한다."""
    return summarize_3lines(text)


def summarize_short(text: str, lines: int = 2, public_data: bool = False, timeout: int = 15) -> str:
    """핵심 1~2줄 짧은 요약(브리핑용). 공개 페이지 변경 내역처럼 짧은 입력에 쓴다.

    summarize_3lines 와 같은 무료 체인을 쓰되 출력 줄 수와 엔드포인트 타임아웃을 조절한다.
    실패 시 빈 문자열을 돌려준다(호출자가 규칙 기반 요약으로 폴백).
    """
    n = max(1, min(int(lines or 2), 3))
    steps = list(_SUMMARY_STEPS_PUBLIC if public_data else _SUMMARY_STEPS)
    if not any(str(st[0]) == "gemini" for st in steps):
        steps.append(("gemini", "gemini-3.5-flash-lite"))
    messages = [
        {"role": "system", "content": "핵심만 쉬운 한글 %d줄 이내로 요약하라." % n},
        {"role": "user", "content": _prepare_llm_input(text, 1800)},
    ]
    out, _meta = _chain_call(steps, messages, 450, public_data, timeout=timeout)
    return out


def explain_wrong_item(question: str, wrong_ans: str = "") -> str:
    """오답 원인 1~2줄 설명. GitHub Models → Cerebras → Groq → OpenRouter 자동 우회."""
    prompt = (
        f"문제/개념: {question}\n오답/헷갈린점: {wrong_ans}\n"
        "핵심 원인을 쉬운 한글 1~2줄로 설명해 줘."
    )
    out, _meta = _chain_call(_EXPLAIN_STEPS, [{"role": "user", "content": prompt[:1500]}], 250, False, timeout=8)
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


def parse_json_recover(text):
    """마크다운 껍데기 제거 + 괄호 짝맞춤 보정으로 LLM 응답을 JSON으로 최대한 복구. 실패 시 None."""
    if isinstance(text, (dict, list)):
        return text
    if text is None:
        return None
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
                     public_data: bool = False, temperature=None) -> dict:
    """agent_team_recipes.json 의 역할 하나를 실제 무료 경로(primary→fallback)로 호출한다."""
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
    messages = [{"role": "user", "content": str(prompt or "")}]
    max_tokens = max(int(max_tokens or 0), int(route.get("min_max_tokens") or 0))
    tried = []
    for st in steps:
        eid = _norm_eid(st.get("endpoint"))
        mdl = st.get("model")
        try:
            _to = int(st.get("timeout") or (35 if eid == "nvidia" else DEFAULT_TIMEOUT))
        except (TypeError, ValueError):
            _to = DEFAULT_TIMEOUT
        res = _call_endpoint(eid, messages, model=mdl, max_tokens=max_tokens,
                             timeout=_to, public_data=public_data, temperature=temperature)
        tried.append({"endpoint": eid, "model": mdl, "ok": bool(res.get("ok")),
                      "status": res.get("status"), "ms": res.get("ms"), "error": res.get("error")})
        if res.get("ok") and res.get("text"):
            return {"ok": True, "text": res["text"], "endpoint": eid, "model": mdl,
                    "ms": res.get("ms"), "role": item.get("role"), "tried": tried}
    return {"ok": False, "text": "", "role": item.get("role"), "tried": tried,
            "error": tried[-1]["error"] if tried else "no_route"}


def call_role(role: str, prompt: str, max_tokens: int = 600,
              public_data: bool = False, temperature=None) -> str:
    """지원팀 7역할 호출(텍스트만 반환). 실패 시 빈 문자열."""
    res = call_role_detail(role, prompt, max_tokens=max_tokens, public_data=public_data,
                           temperature=temperature)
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
