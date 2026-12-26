#!/usr/bin/env python3
"""
Hermes Nvidia 작업 프록시 — 5년 유지 최소 구현
- 단일 파일, 의존성 명시
- Nvidia 작업 영역 전용: 뉴스/OCR/반복 크론/대량 처리
- 6개 핵심 봇의 Nous 직접 호출 경로와 분리됨
- 실제 키 인증 health check
- /metrics: error_count, key_status, fallback_count
"""

import os, sys, json, time, logging, hashlib, re, threading, uuid, signal
from contextlib import asynccontextmanager
from datetime import datetime
from email.utils import parsedate_to_datetime
import asyncio
from pathlib import Path
from typing import Optional, Dict, List

# 외부 의존성 (필수)
import yaml
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import Response
import uvicorn
import httpx
from prometheus_client import Counter, Gauge, Histogram, generate_latest, REGISTRY
from libs.core.event_ledger import record_event

# 정본 경로 (hermes_canonical_paths 모듈에서 가져옴)
from hermes_canonical_paths import (
    HERMES_HOME,
    LLM_PROXY_ENV,
    PROVIDERS_YAML,
    CHANGE_LOG,
    CONFIG_PATH,
    ENV_PATH,
    AUTH_JSON,
)
import llm_proxy_health_store as health_store
from llm_model_outcomes import record_model_outcome

# The direct Nous workers and this proxy must publish to one circuit-breaker
# ledger. Keep the proxy executable standalone by adding the local agent root.
_AGENT_ROOT = HERMES_HOME / "hermes-agent"
if str(_AGENT_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_ROOT))
from hermes_cli.model_health_registry import clear as shared_health_clear
from hermes_cli.model_health_registry import quarantine as shared_health_quarantine

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

from llm_proxy_modules import common
from llm_proxy_modules.common import *
from llm_proxy_modules.health import ProviderState, load_providers, load_env_keys, load_auth_json_keys, refresh_provider_keys
from llm_proxy_modules.routing import canonical_lane, normalize_request, estimate_request_tokens, _record_request_event
from llm_proxy_modules.fallback import _handle_request


# ── 토큰 사용량 실측 기록 (2026-12-14 지우님 지시) ─────────────────────────
# 실제 제공자가 돌려준 사용량만 한 줄씩 남긴다. 값이 없으면 그 요청은 적지 않는다.
# 기록 실패가 요청을 막으면 안 되므로 예외는 전부 삼킨다(프록시 생존 우선).
USAGE_LOG_PATH = Path(HERMES_HOME) / "logs" / "llm-usage.jsonl"
_usage_write_lock = threading.Lock()


_CALLER_CACHE = {"at": 0.0, "map": {}, "names": {}}


def _identify_caller(request) -> str:
    """이 호출을 어느 에이전트가 보냈는지 남긴다(2026-12-15).
    헤더가 있으면 그 이름, 없으면 접속 포트로 프로세스를 찾는다. 실패하면 빈 값."""
    try:
        hdr = request.headers.get("x-hermes-agent") or request.headers.get("x-agent")
        if hdr:
            return hdr.strip()[:40]
        client = getattr(request, "client", None)
        if not client:
            return ""
        port = getattr(client, "port", None)
        if not port:
            return ""
        now = time.time()
        if now - _CALLER_CACHE["at"] > 5:
            mapping = {}
            try:
                import psutil
                for c in psutil.net_connections(kind="inet"):
                    try:
                        if c.status == psutil.CONN_ESTABLISHED and c.laddr and c.raddr and c.raddr.port == 18081:
                            mapping[c.laddr.port] = c.pid
                    except Exception:
                        continue
            except Exception:
                mapping = _CALLER_CACHE["map"]
            _CALLER_CACHE["map"] = mapping
            _CALLER_CACHE["at"] = now
        pid = _CALLER_CACHE["map"].get(port)
        if not pid:
            return ""
        name = _CALLER_CACHE["names"].get(pid)
        if not name:
            try:
                import psutil
                parts = psutil.Process(pid).cmdline()
                name = " ".join(os.path.basename(a) for a in parts[:3])[:60]
            except Exception:
                name = "pid:%s" % pid
            _CALLER_CACHE["names"][pid] = name
        return name
    except Exception:
        return ""


def _record_usage_line(model, provider, usage, agent: str = "", prompt_chars: int = 0, out_chars: int = 0) -> None:
    """벤더별 usage 키 정규화 + usage 없으면 문자수/4 추정 (LLM_USAGE_EST_V1=0 롤백)."""
    try:
        u = usage if isinstance(usage, dict) else {}
        if isinstance(u.get("usageMetadata"), dict):
            u = {**u, **u["usageMetadata"]}
        def _int(*keys):
            for k in keys:
                v = u.get(k)
                if type(v) is int and v >= 0:
                    return v
                if isinstance(v, str) and v.isdigit():
                    return int(v)
            return 0
        tokens_in = _int("prompt_tokens", "promptTokenCount", "input_tokens")
        tokens_out = _int("completion_tokens", "candidatesTokenCount", "output_tokens")
        est = False
        if tokens_in == 0 and tokens_out == 0:
            if os.getenv("LLM_USAGE_EST_V1", "1") != "1":
                return
            tokens_in = max(1, prompt_chars // 4) if prompt_chars else 0
            tokens_out = max(1, out_chars // 4) if out_chars else 0
            if tokens_in == 0 and tokens_out == 0:
                return
            est = True
        row = {
            "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
            "model": model or "",
            "provider": provider or "",
            "in": tokens_in,
            "out": tokens_out,
            "agent": agent or "",
        }
        if est:
            row["est"] = True
        details = u.get("prompt_tokens_details")
        if isinstance(details, dict) and type(details.get("cached_tokens")) is int:
            row["cached"] = details["cached_tokens"]
        line = json.dumps(row, ensure_ascii=False)
        with _usage_write_lock:
            USAGE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with USAGE_LOG_PATH.open("a", encoding="utf-8") as handle:
                handle.write(line + chr(10))
    except Exception:
        return


async def startup():
    
    common.SHUTTING_DOWN = False
    # Uvicorn installs its own handlers before application startup.  Wrap
    # them so the request handler sees shutdown before Uvicorn cancels tasks.
    if threading.current_thread() is threading.main_thread():
        for signum in (signal.SIGTERM, signal.SIGINT):
            previous = signal.getsignal(signum)
            common._PREVIOUS_SIGNAL_HANDLERS[signum] = previous
            signal.signal(signum, common._handle_shutdown_signal)
    providers_cfg, common.routing_config = load_providers()
    env_keys = load_env_keys()
    auth_keys = load_auth_json_keys()

    common.providers_state = {}
    for name, cfg in providers_cfg.items():
        # proxy에서 제외된 제공자 스킵 (ex: nous는 게이트웨이에서 직접 호출)
        if cfg.get("proxy_exclude", False):
            log.info("provider %s excluded from proxy (direct use)", name)
            continue
        keys_env = cfg.get("keys_env", "")
        keys = env_keys.get(name.lower(), [])
        if not keys and keys_env:
            raw = os.getenv(keys_env, "")
            keys = [k.strip() for k in raw.split(",") if k.strip()]
        if not keys:
            keys = auth_keys.get(name.lower(), [])
        state = ProviderState(name, cfg, keys)
        common.providers_state[name] = state
        PROVIDER_HEALTH.labels(provider=name).set(1 if not state.disabled else 0)
        for key in keys:
            prefix = state.key_prefix(key)
            KEY_STATUS.labels(provider=name, key_prefix=prefix).set(1)
    log.info("proxy started with %d providers", len(common.providers_state))
    log_change("proxy_started", f"providers={list(common.providers_state.keys())}")

    # candidates 유효성 검증: 미등록 모델 사용을 다음 세션에서 헷갈리지 않도록 노출
    for task_name, task_cfg in (common.routing_config.get("tasks") or {}).items():
        for cand in task_cfg.get("candidates", []):
            prov_name = cand.get("provider", "")
            model_slug = cand.get("model", "")
            if not prov_name or not model_slug:
                continue
            prov_cfg = providers_cfg.get(prov_name, {})
            mm = prov_cfg.get("model_map", {})
            models_list = prov_cfg.get("models", [])

            # model_slug가 provider-prefixed이면 model_map key(bare)로 resolve 시도
            model_id = model_slug
            if "/" in model_slug:
                # model_map에서 value가 model_slug인 key 찾기
                for k, v in mm.items():
                    if v == model_slug:
                        model_id = k
                        break

            if model_id not in mm and model_id not in models_list:
                log.warning(
                    "candidate validation: task=%s provider=%s model=%s not in model_map/models",
                    task_name, prov_name, model_slug,
                )

    # Start initial key verify in background thread
    def _verify():
        import asyncio
        asyncio.run(_initial_verify())
    threading.Thread(target=_verify, daemon=True).start()


async def shutdown():
    """Bound the graceful drain so one provider request cannot hold restart."""
    
    common.SHUTTING_DOWN = True
    drain_seconds = float(PROXY_POLICY.get("shutdown_drain_seconds", 20))
    log.warning("proxy shutdown started; new requests rejected, drain_limit=%ss", drain_seconds)
    log_change("proxy_shutdown_started", f"drain_limit_seconds={drain_seconds}")
    if threading.current_thread() is threading.main_thread():
        for signum, previous in common._PREVIOUS_SIGNAL_HANDLERS.items():
            signal.signal(signum, previous)
        common._PREVIOUS_SIGNAL_HANDLERS = {}


@asynccontextmanager
async def lifespan(_app):
    """Use FastAPI's current lifecycle API without changing startup behavior."""
    await startup()
    try:
        yield
    finally:
        await shutdown()


app = FastAPI(title="Hermes LLM Proxy", version="5.0", lifespan=lifespan)

async def _initial_verify():
    """Sync version: verify keys without asyncio to prevent AsyncClient leaks."""
    import time
    time.sleep(1)
    for state in common.providers_state.values():
        if state.enabled and not state.disabled and state.keys:
            refresh_provider_keys(state)

def initial_key_verify():
    """Sync wrapper for _initial_verify."""
    _initial_verify()

@app.get("/health")
async def health():
    result = {}
    for name, state in common.providers_state.items():
        healthy_keys = state.healthy_key_count()
        configured_enabled = state.enabled and not state.disabled
        result[name] = {
            "enabled": configured_enabled,
            "keys": healthy_keys,
            "healthy": configured_enabled and healthy_keys > 0,
            "base_url": state.base_url,
            "api_mode": state.api_mode,
            "error_count": state.error_count,
            "disabled_reason": state.disabled_reason or ("no healthy keys" if healthy_keys == 0 else None),
            "in_flight": sum(s.get("concurrent", 0) for s in state.key_states.values()),
            "keys_in_cooldown": sum(s.get("retry_at", 0) > time.time() for s in state.key_states.values()),
            "key_circuits": state.key_circuits(),
            "keys_available": state.available_key_count(),
            "queue_depth": len(common.ADMISSION.waiters),
            "quarantined_models": state.quarantined_models(),
        }
    return result


def _queue_snapshot() -> Dict:
    """Return the proxy's observable admission state.

    Keep this endpoint provider-agnostic: direct providers such as Nous are
    intentionally not loaded by this service and must not be represented as
    if they were local proxy capacity.
    """
    return {
        "active": common.ADMISSION.active,
        "background_active": common.ADMISSION.background,
        "interactive_active": common.ADMISSION.active - common.ADMISSION.background,
        "waiting": len(common.ADMISSION.waiters),
        "limit": common.ADMISSION.limit,
        "reserved_interactive": common.ADMISSION.reserved,
        "background_capacity": max(0, common.ADMISSION.limit - common.ADMISSION.reserved),
        "tokens_in_flight": dict(common.ADMISSION.tokens_in_flight),
        "token_budgets": dict(common.ADMISSION.lane_token_budgets),
        "shutting_down": common.SHUTTING_DOWN,
    }


@app.get("/queue/stats")
async def queue_stats():
    """Expose the admission queue contract used by runtime probes."""
    return _queue_snapshot()

@app.get("/v1/models")
async def list_models():
    models = []
    seen = set()
    for name, state in common.providers_state.items():
        if state.disabled:
            continue
        for model in state.config.get("models", []):
            mid = state.model_map.get(model, model)
            mid = f"{name}/{mid}" if "/" not in mid else mid
            if mid not in seen:
                seen.add(mid)
                models.append({"id": mid, "owned_by": name, "object": "model"})
    return {"object": "list", "data": models}

@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(REGISTRY), media_type="text/plain")


# ---- 261219-488 (keyring_2 2026-12-19): 동일 요청 해시 캐시 (0원 절전) ----
# temperature 가 0 인 비스트림 요청만 캐시한다. 결과는 프로세스 메모리(TTL 600초, 최대 400건).
_HCACHE = {}
_HCACHE_MAX = 400
_HCACHE_TTL = 600
_HCACHE_STAT = {"hit": 0, "miss": 0}


def _hcache_key(body: dict):
    try:
        if body.get("stream"):
            return None
        t = body.get("temperature")
        if not (t == 0 or t == 0.0):
            return None
    except Exception:
        return None
    core = {k: v for k, v in body.items() if k not in ("stream", "stream_options", "user", "metadata")}
    try:
        raw = json.dumps(core, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:
        return None
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _hcache_get(k):
    if not k:
        return None
    it = _HCACHE.get(k)
    if not it:
        _HCACHE_STAT["miss"] += 1
        return None
    ts, content, headers = it
    if time.time() - ts > _HCACHE_TTL:
        _HCACHE.pop(k, None)
        _HCACHE_STAT["miss"] += 1
        return None
    _HCACHE_STAT["hit"] += 1
    return content, headers


def _hcache_put(k, content, headers):
    if not k:
        return
    if len(_HCACHE) >= _HCACHE_MAX:
        old = min(_HCACHE.items(), key=lambda kv: kv[1][0])[0]
        _HCACHE.pop(old, None)
    _HCACHE[k] = (time.time(), content, dict(headers or {}))


# === [EMPTY_GUARD_V1] 빈 입력/초단문 거절 + 빈 응답 30분 서킷 브레이커 (261223-CORE-023) ===
_EMPTY_CIRCUIT: Dict[str, float] = {}
_EMPTY_CIRCUIT_LOCK = threading.Lock()


def _extract_prompt_text(body: dict) -> str:
    msgs = body.get("messages")
    if isinstance(msgs, list) and msgs:
        parts = []
        for m in msgs:
            if not isinstance(m, dict):
                continue
            c = m.get("content")
            if isinstance(c, str):
                parts.append(c)
            elif isinstance(c, list):
                for item in c:
                    if isinstance(item, dict) and isinstance(item.get("text"), str):
                        parts.append(item["text"])
        return "\n".join(parts)
    p = body.get("prompt")
    return p if isinstance(p, str) else ""


def _extract_response_content(response) -> str:
    try:
        if getattr(response, "status_code", 0) != 200:
            return "non_200"
        if "json" not in (getattr(response, "media_type", "") or ""):
            return "non_json"
        raw = getattr(response, "body", None) or getattr(response, "content", b"")
        if not raw:
            return ""
        data = json.loads(raw.decode("utf-8", "ignore") if isinstance(raw, (bytes, bytearray)) else raw)
        choices = data.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            return ""
        c0 = choices[0]
        msg = c0.get("message") if isinstance(c0.get("message"), dict) else {}
        content = msg.get("content")
        if isinstance(content, str) and content.strip():
            return content
        txt = c0.get("text")
        return txt if isinstance(txt, str) else ""
    except Exception:
        return "parse_skip"


def preflight_llm_guard(prompt: str, caller: str, max_tokens: int = 2048) -> tuple:
    if os.getenv("EMPTY_GUARD_V1", "1") == "0":
        return (True, "disabled")
    if not prompt or len(prompt.strip()) < 20 or int(max_tokens) < 32:
        return (False, "reject_empty_or_tiny_input")
    sig = hashlib.sha1(f"{caller}:{prompt[:300]}".encode("utf-8", "ignore")).hexdigest()[:12]
    now_ts = time.time()
    with _EMPTY_CIRCUIT_LOCK:
        exp = _EMPTY_CIRCUIT.get(sig, 0.0)
        if exp > now_ts:
            return (False, f"circuit_open:{sig}")
    return (True, sig)


def record_empty_if_needed(sig: str, content: str, cooldown_s: int = 1800) -> bool:
    if os.getenv("EMPTY_GUARD_V1", "1") == "0" or not sig or sig == "disabled":
        return False
    if not content or not content.strip():
        with _EMPTY_CIRCUIT_LOCK:
            _EMPTY_CIRCUIT[sig] = time.time() + cooldown_s
        return True
    return False
# === /EMPTY_GUARD_V1 ===


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    if common.SHUTTING_DOWN:
        raise HTTPException(503, "proxy is shutting down", headers={"Retry-After": "5"})
    body = normalize_request(await request.json())
    _caller_name = _identify_caller(request) or "EMPTY_AGENT"
    _raw_max_tok = body.get("max_tokens") if body.get("max_tokens") is not None else body.get("max_completion_tokens")
    try:
        _guard_max_tok = int(_raw_max_tok) if _raw_max_tok is not None else 2048
    except (TypeError, ValueError):
        _guard_max_tok = 0
    # 261226-ZG-V1-3WIRE: Z26 프롬프트 팽창 경고(차단 안 함)
    if os.getenv("Z26_WIRE_V1", "1") != "0":
        try:
            _z26_txt = _extract_prompt_text(body) or ""
            _z26_lim = int(os.getenv("Z26_PROMPT_CHARS_WARN", "120000"))
            if len(_z26_txt) > _z26_lim:
                logging.getLogger("llm_proxy").warning("Z26 prompt bloat: caller=%s chars=%d limit=%d", _caller_name, len(_z26_txt), _z26_lim)
        except Exception:
            pass
    _guard_ok, _guard_sig = preflight_llm_guard(_extract_prompt_text(body), _caller_name, _guard_max_tok)
    if not _guard_ok:
        if str(_guard_sig).startswith("circuit_open:"):
            raise HTTPException(503, f"empty_guard: {_guard_sig}", headers={"Retry-After": "1800"})
        raise HTTPException(400, f"empty_guard: {_guard_sig}")
    _hck = _hcache_key(body)
    _hit = _hcache_get(_hck)
    if _hit is not None:
        _content, _hdr = _hit
        _hdr = dict(_hdr or {})
        _hdr["X-Hermes-Cache"] = "hit"
        return Response(content=_content, media_type="application/json", headers=_hdr)
    # 261226-214: audit_tier2 전용 최후 폴백 유료 레인(일/월 하드캡). OPENAI_CREDIT_ENABLED=0 이면 no-op.
    try:
        from llm_proxy_modules import openai_credit_guard as _ocg
        _ocg_resp = _ocg.attempt(body, request.headers.get("x-hermes-tier", ""))
        if _ocg_resp is not None:
            return _ocg_resp
    except Exception as _ocg_exc:
        logging.getLogger("llm_proxy").warning("openai_credit_guard skipped: %s", _ocg_exc)
    model = body.get("model", "") or None  # "" → None으로 정규화
    task = body.get("task")
    if not model and not task:
        raise HTTPException(400, "model or task required")
    
    requested_lane = body.get("workload_type")
    if requested_lane not in {"interactive", "urgent", "background", "bulk"}:
        requested_lane = "interactive" if not task else "background"
    lane = canonical_lane(requested_lane)
    interactive = lane == "interactive"
    estimated_tokens = estimate_request_tokens(body)
    correlation_id = str(uuid.uuid4())
    admitted = False
    try:
        async with common.ADMISSION.slot(interactive=interactive, lane=lane, estimated_tokens=estimated_tokens):
            admitted = True
            _record_request_event("llm.request.admitted", correlation_id=correlation_id, lane=lane,
                                  model=model, task=task, estimated_tokens=estimated_tokens)
            work = asyncio.create_task(asyncio.to_thread(_handle_request, body, model, task, estimated_tokens))
            try:
                response = await asyncio.shield(work)
                _record_request_event(
                    "llm.request.completed", correlation_id=correlation_id, lane=lane,
                    model=response.headers.get("X-Hermes-Model", model), task=task,
                    estimated_tokens=estimated_tokens,
                    status_code=response.status_code,
                    provider=response.headers.get("X-Hermes-Provider"),
                    fallback=response.headers.get("X-Hermes-Fallback", "false"),
                    usage=getattr(response, "provider_usage", {}),
                )
                _record_usage_line(
                    # 261215-96: 요청한 model 이 아니라 실제로 처리한 모델을 적는다.
                    # task 로만 부른 호출은 model=None 이라 로그에 빈 값이 남아
                    # 어느 모델이 캐시를 못 붙였는지 셀 수 없었다(691행, 캐시 0.17%).
                    response.headers.get("X-Hermes-Model") or model,
                    response.headers.get("X-Hermes-Provider"),
                    getattr(response, "provider_usage", {}),
                    agent=_identify_caller(request),
                    prompt_chars=len(json.dumps(body, ensure_ascii=False)),
                    out_chars=len(getattr(response, "body", b"") or b""),
                )
                try:
                    if not body.get("stream"):
                        record_empty_if_needed(_guard_sig, _extract_response_content(response))
                except Exception:
                    pass
                try:
                    if _hck and response.status_code == 200 and "json" in (response.media_type or ""):
                        _hcache_put(_hck, response.body if hasattr(response, "body") else getattr(response, "content", b""), {
                            "X-Hermes-Model": response.headers.get("X-Hermes-Model", ""),
                            "X-Hermes-Provider": response.headers.get("X-Hermes-Provider", ""),
                        })
                except Exception:
                    pass
                return response
            except asyncio.CancelledError:
                # A cancelled HTTP client must not release a slot while its thread runs.
                if common.SHUTTING_DOWN:
                    drain_seconds = float(PROXY_POLICY.get("shutdown_drain_seconds", 20))
                    try:
                        await asyncio.wait_for(asyncio.shield(work), timeout=drain_seconds)
                    except asyncio.TimeoutError:
                        log.warning("request drain limit reached during shutdown; detaching provider work")
                    except Exception:
                        pass
                else:
                    try:
                        await asyncio.shield(work)
                    except Exception:
                        pass
                _record_request_event("llm.request.cancelled", correlation_id=correlation_id, lane=lane,
                                      model=model, task=task, estimated_tokens=estimated_tokens)
                raise
            except Exception as exc:
                _record_request_event("llm.request.failed", correlation_id=correlation_id, lane=lane,
                                      model=model, task=task, estimated_tokens=estimated_tokens,
                                      status_code=getattr(exc, "status_code", None),
                                      error_type=type(exc).__name__)
                raise
    except HTTPException as exc:
        if not admitted:
            _record_request_event("llm.request.rejected", correlation_id=correlation_id, lane=lane,
                                  model=model, task=task, estimated_tokens=estimated_tokens,
                                  status_code=exc.status_code, error_type="admission")
        raise


# === UNIFIED_CFG_HOOK_V1 (5-year single config gateway hook, zero behavior break) ===
def _load_llm_router_ssot():
    try:
        import sys as _sys, pathlib as _pl
        _td = str(_pl.Path.home() / ".hermes/scripts/tools")
        if _td not in _sys.path:
            _sys.path.insert(0, _td)
        from unified_config import get_config as _gc
        data, src = _gc("llm_router")
        return data if src == "ssot_json" else None
    except Exception:
        return None
