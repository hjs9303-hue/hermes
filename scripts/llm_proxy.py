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
# 261228: libs.core.event_ledger 는 HERMES_HOME/libs 아래다. venv .pth 에만 기대지 않고
#   HERMES_HOME 을 먼저 sys.path 에 넣어야 일반 python 단독 import 에서도 찾는다.
if str(HERMES_HOME) not in sys.path:
    sys.path.insert(0, str(HERMES_HOME))
from libs.core.event_ledger import record_event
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
# 261227: routing.py STG-01 명시 import 전환으로 canonical_lane 별표 재수출이 사라져 common 정본에서 직접 가져온다.
from llm_proxy_modules.common import canonical_lane
from llm_proxy_modules.routing import normalize_request, estimate_request_tokens, _record_request_event
from llm_proxy_modules.fallback import _handle_request

# 261227-ABSORB-LLM-PROXY-GUARD: 화이트리스트·Heavy·error_hash·JSON복구·120초 캐시 (롤백: LLM_PROXY_GUARD_V1=0)
try:
    import llm_proxy_guard as _guard
except Exception:  # noqa: BLE001 — 가드 import 실패가 프록시를 막지 않는다
    _guard = None


def _lp_flag_on(name: str, default: bool = True) -> bool:
    """261230 ARCH-R1 MERGE fix: 패치가 호출만 하고 정의를 누락한 스위치 평가 함수.
    flag_registry_v1(단일 레지스트리) 경유, 실패 시 기존 ENV 직접 평가(롤백 안전)."""
    try:
        from zr_modules.flag_registry_v1 import flag_on as _fr_flag_on
        return _fr_flag_on(name, default)
    except Exception:
        v = os.environ.get(name)
        if v is None:
            return default
        return str(v).strip().lower() not in ("0", "false", "no", "off", "")


# 261230 L5-B: 신원 계보(identity_lineage_v1) 1줄 실배선 — 기본 0(OFF)·STRICT=0. 롤백: IDENTITY_LINEAGE_V1=0
def _lp_lineage_on() -> bool:
    try:
        return os.environ.get("IDENTITY_LINEAGE_V1", "0").strip().lower() not in ("0", "false", "no", "off", "")
    except Exception:
        return False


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


_B3_CALLER_CACHE = {"at": 0.0, "map": {}}


def _b3_env_of_pid(pid):
    """호출자 프로세스의 /proc/<pid>/environ 에서 HERMES_TICKET_ID · HERMES_LEASE_EPOCH 를 읽는다(같은 사용자 한정)."""
    try:
        with open("/proc/%d/environ" % int(pid), "rb") as fh:
            raw = fh.read(65536).decode("utf-8", "ignore")
        vals = {}
        for kv in raw.split("\0"):
            if "=" in kv:
                k, v = kv.split("=", 1)
                if k in ("HERMES_TICKET_ID", "HERMES_LEASE_EPOCH", "HERMES_LEASE_GEN"):
                    vals[k] = v.strip()
        tid = str(vals.get("HERMES_TICKET_ID") or "").strip()
        lg = str(vals.get("HERMES_LEASE_EPOCH") or vals.get("HERMES_LEASE_GEN") or "").strip()
        return tid, lg
    except Exception:
        return "", ""


def _b3_caller_pid(request):
    """접속 포트(로컬 클라이언트 포트)로 호출자 pid 찾기 — _identify_caller 와 같은 5초 캐시."""
    try:
        client = getattr(request, "client", None)
        port = getattr(client, "port", None) if client else None
        if not port:
            return None
        now = time.time()
        if now - _B3_CALLER_CACHE["at"] > 5:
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
                mapping = _B3_CALLER_CACHE["map"]
            _B3_CALLER_CACHE["map"] = mapping
            _B3_CALLER_CACHE["at"] = now
        return _B3_CALLER_CACHE["map"].get(port)
    except Exception:
        return None


def _boundary_trace3(request=None) -> dict:
    """261227 LASTSHOT-2: 라우터 경계(task_id·lease_gen) — 헤더 → 프록시 env → 호출자 프로세스 env 순.
    롤백: BOUNDARY_TRACE3_V1=0 → {} (llm-usage 행에 필드 안 붙음, 하위호환 100%)."""
    try:
        if not _lp_flag_on("BOUNDARY_TRACE3_V1"):   # 261230 L5-B: flag_registry 경유
            return {}
        tid = lg = ""
        hdrs = getattr(request, "headers", None) if request is not None else None
        if hdrs is not None:
            tid = str(hdrs.get("x-hermes-ticket-id") or hdrs.get("x-hermes-task-id") or "").strip()
            lg = str(hdrs.get("x-hermes-lease-epoch") or hdrs.get("x-hermes-lease-gen") or "").strip()
        # Request headers and existing caller-PID resolution have request scope.
        _use_daemon = request is None or not _lp_flag_on("V02_USAGE_CONTEXT")   # 261230 L5-B: flag_registry 경유
        if not tid and _use_daemon:
            tid = str(os.getenv("HERMES_TICKET_ID", "") or "").strip()
        if not lg and _use_daemon:
            lg = str(os.getenv("HERMES_LEASE_EPOCH", "") or os.getenv("HERMES_LEASE_GEN", "") or "").strip()
        if (not tid or not lg) and request is not None:
            pid = _b3_caller_pid(request)
            if pid:
                ptid, plg = _b3_env_of_pid(pid)
                tid = tid or ptid
                lg = lg or plg
        out = {}
        if tid:
            out["ticket"] = tid[:80]
        if lg:
            out["lease_gen"] = int(lg) if str(lg).isdigit() else str(lg)[:20]
        return out
    except Exception:
        return {}


def _record_usage_line(model, provider, usage, agent: str = "", prompt_chars: int = 0, out_chars: int = 0, boundary=None, request_id: str = "", cache_hit: bool = False) -> None:
    """벤더별 usage 키 정규화 + OpenMeter 1:1 정산(OPENMETER_V1=0 롤백) + 문자수/4 추정 (LLM_USAGE_EST_V1=0 롤백)."""
    try:
        _om_on = _guard is not None and hasattr(_guard, "openmeter_enabled") and _guard.openmeter_enabled()
        if _om_on:
            _settled = _guard.openmeter_settle_usage(
                request_id, agent, usage,
                cache_hit=cache_hit, prompt_chars=prompt_chars, out_chars=out_chars,
                est_enabled=_lp_flag_on("LLM_USAGE_EST_V1"),
            )
            if _settled.get("duplicate"):
                return
            tokens_in = int(_settled.get("in", 0) or 0)
            tokens_out = int(_settled.get("out", 0) or 0)
            est = bool(_settled.get("est"))
            u = usage if isinstance(usage, dict) else {}
            if isinstance(u.get("usageMetadata"), dict):
                u = {**u, **u["usageMetadata"]}
            row = {
                "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
                "model": model or "",
                "provider": provider or "",
                "in": tokens_in,
                "out": tokens_out,
                "agent": _settled.get("caller") or "UNKNOWN",
                "usage_state": _settled.get("usage_state") or "UNKNOWN",
            }
            if request_id:
                row["request_id"] = str(request_id)[:80]
            if _settled.get("tokens_unknown"):
                row["tokens_unknown"] = True
        else:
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
                if not _lp_flag_on("LLM_USAGE_EST_V1"):   # 261230 L5-B: flag_registry 경유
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
                "agent": agent or "EMPTY_AGENT",  # 261227 호출자 기록 강제: 빈 값 금지
            }
        if est:
            row["est"] = True
        details = u.get("prompt_tokens_details")
        if isinstance(details, dict) and type(details.get("cached_tokens")) is int:
            row["cached"] = details["cached_tokens"]
        if isinstance(boundary, dict):   # 261227 LASTSHOT-2: ticket·lease_gen
            for _bk, _bv in boundary.items():
                if _bk not in row and _bv not in (None, ""):
                    row[_bk] = _bv
        if _lp_lineage_on():   # 261230 L5-B: 신원 계보 1줄 실배선(ticket→tk:… / job→job:… / 미귀속→warn:unattributed) · OFF·예외 시 행 무변경
            try:
                from zr_modules.identity_lineage_v1 import resolve_identity as _ri
                _bnd = boundary if isinstance(boundary, dict) else {}
                _lg = _bnd.get("lease_gen")
                _ident = _ri(caller=(agent or "llm_proxy"), tid=_bnd.get("ticket") or None,
                             epoch=(_lg if isinstance(_lg, int) and _lg >= 1 else None))
                row["lineage_id"] = _ident.lineage_id
                row["identity_kind"] = _ident.kind
                if _ident.warning:
                    row["identity_warning"] = _ident.warning[:160]
            except Exception:
                pass
        if _lp_flag_on("V02_USAGE_CONTEXT"):
            from v02_usage_context import stamp
            stamp(row, agent)
        if os.getenv("D10_ID") == "1":
            from v02_usage_context import d10_identity
            d10_identity(row, agent)
        if boundary and boundary.get("l6_pid"):
            from v02_usage_context import sign_l6
            row.update(boundary)
            row["request_id"]=request_id
            row["l6_at"]=time.time()
            row["l6_switch"]=os.getenv("HERMES_L6")=="1" and os.getenv("L6_PHASE")=="1" and os.getenv("ENV")!="0"
            row["l6_exact"]=not est and (tokens_in,tokens_out)==(u.get("prompt_tokens"),u.get("completion_tokens")) and all(type(u.get(k)) is int and u[k]>=0 for k in
                                          ("prompt_tokens","completion_tokens"))
            try:
                row["l6_proof"]=sign_l6(row,"PROXY")
            except Exception:
                row.update(attribution_ok=False,attribution_state="UNKNOWN")
        line = json.dumps(row, ensure_ascii=False)
        with _usage_write_lock:
            USAGE_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            with USAGE_LOG_PATH.open("a", encoding="utf-8") as handle:
                handle.write(line + chr(10))
        if _guard is not None and hasattr(_guard, "record_hourly_tokens"):
            _guard.record_hourly_tokens(row.get("agent") or agent, request_id, tokens_in + tokens_out)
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
# ---- 261227-469: 120초 짧은 응답 캐시 — temperature<=0.2(또는 deterministic=true·seed) · 비스트림 ·
#      같은 (model+프롬프트+파라미터) 해시가 120초 안에 다시 오면 외부 호출 없이 메모리(LRU 128건)에서 반환.
#      키는 해시뿐이고 프롬프트·비밀값 원문은 저장·로그하지 않는다. 롤백: LLM_CACHE_120S=0 → 캐시 우회.
_HCACHE = {}
_HCACHE_MAX = 128
_HCACHE_MAX_BYTES = 256 * 1024
_HCACHE_TTL = 600
_HCACHE_TTL_120 = 120.0
_HCACHE_STAT = {"hit": 0, "miss": 0, "evict": 0, "skip_big": 0}


def _cache120_on():
    return os.getenv("LLM_CACHE_120S", "1").strip().lower() not in ("0", "false", "off", "no")


def _cache120_deterministic(body: dict):
    """temperature <= 0.2 이거나 deterministic=true·seed 지정이면 결정적 요청으로 본다."""
    t = body.get("temperature")
    if t is None:
        return body.get("deterministic") in (True, 1, "1", "true") or body.get("seed") is not None
    try:
        return float(t) <= 0.2
    except (TypeError, ValueError):
        return False


def _cache_key_meta_on():
    """261228 사각지대 감리: 캐시 키에 호출자·권한·원본 버전 메타를 포함한다(롤백: LLM_CACHE_KEY_META_V1=0)."""
    return _lp_flag_on("LLM_CACHE_KEY_META_V1")


def _cache_key_meta(request=None, caller: str = ""):
    """같은 문장이라도 호출자·권한(tier·ticket·lease)·원본 버전(라우터 설정)이 다르면 캐시를 공유하지 않는다."""
    h = getattr(request, "headers", None) if request is not None else None

    def _h(name):
        try:
            return str(h.get(name) or "") if h is not None else ""
        except Exception:
            return ""

    meta = {
        "caller": str(caller or "")[:80],
        "agent": (_h("x-hermes-agent") or _h("x-agent"))[:80],
        "tier": _h("x-hermes-tier")[:40],
        "ticket": (_h("x-hermes-ticket-id") or _h("x-hermes-task-id"))[:80],
        "lease": (_h("x-hermes-lease-epoch") or _h("x-hermes-lease-gen"))[:20],
    }
    try:
        if _guard is not None:
            rc = _guard.router_config() or {}
            meta["router_ver"] = str(rc.get("version") or rc.get("v") or "")[:40]
            try:
                st = _guard._router_path().stat()
                meta["router_mtime"] = "%d:%d" % (int(st.st_mtime), int(st.st_size))
            except Exception:
                pass
    except Exception:
        pass
    return meta


def _hcache_key(body: dict, request=None, caller: str = ""):
    try:
        if not _cache120_on():
            return None
        if body.get("stream"):
            return None
        if not _cache120_deterministic(body):
            return None
    except Exception:
        return None
    meta_on = _cache_key_meta_on()
    excluded = ("stream", "stream_options", "deterministic")
    if not meta_on:
        excluded = ("stream", "stream_options", "user", "metadata", "deterministic")
    core = {k: v for k, v in body.items() if k not in excluded}
    if meta_on:
        core = {"__body": core, "__meta": _cache_key_meta(request, caller)}
    try:
        raw = json.dumps(core, ensure_ascii=False, sort_keys=True, default=str)
    except Exception:
        return None
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _hcache_ttl():
    """261227-469: LLM_CACHE_120S 켜짐=120초(가드 TTL 설정 존중), =0 이면 _hcache_key 가 None(캐시 우회).
    261228: LLM_PROXY_GUARD_V1=0 롤백이면 가드 이전 TTL(_HCACHE_TTL=600초)로 돌아간다."""
    if not _cache120_on():
        return _HCACHE_TTL
    if _guard is not None and _guard.enabled():
        try:
            return float(_guard.response_cache_ttl())
        except Exception:
            pass
        return _HCACHE_TTL_120
    return _HCACHE_TTL


def _hcache_get(k, now=None):
    """LRU 조회: 적중하면 맨 뒤로 옮기고, now-ts>TTL 이면 만료로 버린다."""
    if not k:
        return None
    now = time.time() if now is None else float(now)
    it = _HCACHE.pop(k, None)
    if not it:
        _HCACHE_STAT["miss"] += 1
        return None
    ts, content, headers = it
    if now - ts > _hcache_ttl():
        _HCACHE_STAT["miss"] += 1
        return None
    _HCACHE[k] = it  # LRU: 최근 사용을 맨 뒤로
    _HCACHE_STAT["hit"] += 1
    return content, headers


def _hcache_put(k, content, headers, now=None):
    """LRU 저장: 최대 128건, 256KB 초과 응답은 캐시하지 않는다."""
    if not k:
        return
    try:
        if len(content or b"") > _HCACHE_MAX_BYTES:
            _HCACHE_STAT["skip_big"] += 1
            return
    except Exception:
        return
    now = time.time() if now is None else float(now)
    _HCACHE.pop(k, None)
    if len(_HCACHE) >= _HCACHE_MAX:
        old = next(iter(_HCACHE))
        _HCACHE.pop(old, None)
        _HCACHE_STAT["evict"] += 1
    _HCACHE[k] = (now, content, dict(headers or {}))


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
    if not _lp_flag_on("EMPTY_GUARD_V1"):   # 261230 L5-B: flag_registry 경유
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
    if not _lp_flag_on("EMPTY_GUARD_V1") or not sig or sig == "disabled":   # 261230 L5-B: flag_registry 경유
        return False
    if not content or not content.strip():
        with _EMPTY_CIRCUIT_LOCK:
            _EMPTY_CIRCUIT[sig] = time.time() + cooldown_s
        return True
    return False
# === /EMPTY_GUARD_V1 ===


def _empty_model_penalty(response) -> None:
    """261228 SLOT3 LLM_PROXY_EMPTY_MODEL_PENALTY_V1: 200 빈 응답을 실제 제공자·모델의 실패로 기록한다.
    반복되면 ProviderState.record_model_failure 가 모델을 격리한다(빈 응답은 과금 0이지만 지연만 소모).
    1초 롤백: LLM_PROXY_EMPTY_MODEL_PENALTY_V1=0 → 기록 안 함.
    """
    if not _lp_flag_on("LLM_PROXY_EMPTY_MODEL_PENALTY_V1"):   # 261230 L5-B: flag_registry 경유
        return
    try:
        ep_name = str(response.headers.get("X-Hermes-Provider") or "")
        ep_model = str(response.headers.get("X-Hermes-Model") or "")
        ep_state = common.providers_state.get(ep_name)
        if ep_state is not None and ep_model:
            ep_state.record_model_failure(ep_model, error="empty_content")
    except Exception:
        pass


def _guard_repair_response(response):
    """LLM_PROXY_GUARD_V1: 응답 content가 깨진 JSON이면 코드펜스/괄호 최소 복구."""
    try:
        if _guard is None or not _guard.enabled():
            return response
        raw = getattr(response, "body", None) or b""
        new_raw, mode = _guard.repair_response_bytes(raw, getattr(response, "media_type", "") or "")
        if mode:
            response.body = new_raw
            try:
                response.headers["content-length"] = str(len(new_raw))
                response.headers["X-Hermes-Json-Repaired"] = mode
            except Exception:
                pass
    except Exception:
        pass
    return response


def _d10_zero(body):
    """D10_CACHE 캐시 히트 응답: 캐시 본문을 그대로 주되 usage 는 TRUE_ZERO(0) 로 정직 표기."""
    data = json.loads(body)
    if not data.get("choices") or not data["choices"][0].get("message", {}).get("content"):
        raise ValueError("missing cache content")
    data["usage"] = dict(prompt_tokens=0, completion_tokens=0, total_tokens=0)
    return json.dumps(data, ensure_ascii=False).encode()


def _d10_scoped_cache_key(hck, caller, headers, body):
    """261230 D10_CACHE: 캐시 키에 인증·테넌트 선별 헤더(Authorization·X-Caller·X-API-Key)만 해시한다.
    x-request-id·date·traceparent 같은 변동 헤더는 넣지 않아 같은 요청이 재히트되게 하면서
    Authorization/X-Caller/X-API-Key 가 다르면 서로 다른 캐시 키(테넌트 격리)가 된다."""
    import hashlib as _d10_hash
    low = {}
    try:
        for _k, _v in headers.items():
            low[str(_k).lower()] = str(_v)
    except Exception:
        pass
    sel = [low.get("authorization", ""), low.get("x-caller", ""), low.get("x-api-key", "")]
    auth = _d10_hash.sha256("\x1f".join(sel).encode("utf-8", "ignore")).hexdigest()
    return _d10_hash.sha256(
        json.dumps([hck, caller, auth, body], sort_keys=True, default=str).encode()
    ).hexdigest()


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    if common.SHUTTING_DOWN:
        raise HTTPException(503, "proxy is shutting down", headers={"Retry-After": "5"})
    raw = await request.json()
    strict = (os.getenv("HERMES_L6") == "1" and os.getenv("L6_PHASE") == "1" and os.getenv("ENV") != "0")
    if strict:
        from zr_modules.llm_pipeline_v1 import _l6_request
        from v02_usage_context import l6_fields
        try:
            packet=request.headers["x-hermes-l6"]
            ticket=request.headers["x-hermes-ticket-id"]
            contract=_l6_request(raw,packet,ticket)
            request_id=request.headers["x-hermes-request-id"]
            if not re.fullmatch("[0-9a-f]{32}",request_id) or request.client.host!="127.0.0.1":
                raise ValueError()
        except Exception:
            raise HTTPException(403,"L6_REJECT") from None
    body = normalize_request(raw)
    _caller_name = _identify_caller(request) or "EMPTY_AGENT"
    _req_id = str(
        request.headers.get("x-hermes-request-id")
        or request.headers.get("x-request-id")
        or body.get("request_id")
        or uuid.uuid4()
    ).strip()[:80]
    if strict:
        _l6_request(body,packet,ticket)
        _b3_fields=l6_fields(contract,request_id)
        _b3_fields.update(l6_pid=os.getpid(),l6_peer=_b3_caller_pid(request),
                          l6_started=Path("/proc/self/stat").read_text().rsplit(")",1)[1].split()[19])
    else:
        _b3_fields = _boundary_trace3(request)   # 261227 LASTSHOT-2: 라우터 경계 task_id(헤더·env)
    # === LLM_PROXY_GUARD_V1 (261227-ABSORB): 유료차단 · Heavy 입구 · error_hash 3회 중단 · 1h 토큰 상한 ===
    try:
        if _guard is not None and _guard.enabled():
            _guard.check_request_model(body.get("model") or "")
            _guard.heavy_gate(_guard.proxy_request_meta(body, dict(request.headers)))
            if hasattr(_guard, "check_hourly_token_cap"):
                _guard.check_hourly_token_cap(_caller_name)
            if _guard.error_loop_tripped(_caller_name):
                raise HTTPException(409, "error_hash_stop: 같은 오류 3회 연속 — 상위 큐/이종 레인으로 에스컬레이션",
                                    headers={"Retry-After": "60"})
    except HTTPException:
        raise
    except Exception as _g_exc:
        raise HTTPException(int(getattr(_g_exc, "status_code", 403) or 403),
                            "%s: %s" % (type(_g_exc).__name__, _g_exc),
                            headers={"X-Hermes-Guard": type(_g_exc).__name__})
    # === /LLM_PROXY_GUARD_V1 ===
    _raw_max_tok = body.get("max_tokens") if body.get("max_tokens") is not None else body.get("max_completion_tokens")
    try:
        _guard_max_tok = int(_raw_max_tok) if _raw_max_tok is not None else 2048
    except (TypeError, ValueError):
        _guard_max_tok = 0
    # 261227 PROXY_PROMPT_EXTRACT_ONCE_V1: 같은 messages 본문 발췌(_extract_prompt_text)를 요청당 1회만
    #   (Z26 팽창 경고와 빈 입력 가드가 같은 본문을 두 번 결합·순회하던 것을 1회로). 롤백: =0 → 예전 두 번 발췌.
    _prompt_once = _lp_flag_on("PROXY_PROMPT_EXTRACT_ONCE_V1")
    _prompt_txt = _extract_prompt_text(body) if _prompt_once else None
    # 261226-ZG-V1-3WIRE: Z26 프롬프트 팽창 경고(차단 안 함)
    if os.getenv("Z26_WIRE_V1", "1") != "0":
        try:
            _z26_txt = (_prompt_txt if _prompt_once else _extract_prompt_text(body)) or ""
            _z26_lim = int(os.getenv("Z26_PROMPT_CHARS_WARN", "120000"))
            if len(_z26_txt) > _z26_lim:
                logging.getLogger("llm_proxy").warning("Z26 prompt bloat: caller=%s chars=%d limit=%d", _caller_name, len(_z26_txt), _z26_lim)
        except Exception:
            pass
    _guard_ok, _guard_sig = preflight_llm_guard((_prompt_txt if _prompt_once else _extract_prompt_text(body)), _caller_name, _guard_max_tok)
    if not _guard_ok:
        if str(_guard_sig).startswith("circuit_open:"):
            raise HTTPException(503, f"empty_guard: {_guard_sig}", headers={"Retry-After": "1800"})
        raise HTTPException(400, f"empty_guard: {_guard_sig}")
    _hck = _hcache_key(body, request, _caller_name)
    if _hck and os.getenv("D10_CACHE") == "1":
        # Extra scope: selected identity headers + complete request. Never persist headers.
        _hck = _d10_scoped_cache_key(_hck, _caller_name, request.headers, body)
    _hit = None if strict else _hcache_get(_hck)
    if _hit is not None and os.getenv("D10_CACHE") == "1":
        try:
            _hit = (_d10_zero(_hit[0]), _hit[1])
        except (TypeError, ValueError, KeyError, IndexError, AttributeError):
            _hit = None
    if _hit is not None:
        _content, _hdr = _hit
        _hdr = dict(_hdr or {})
        _hdr["X-Hermes-Cache"] = "hit"
        if _guard is not None and hasattr(_guard, "openmeter_enabled") and _guard.openmeter_enabled():
            _record_usage_line(
                _hdr.get("X-Hermes-Model") or body.get("model") or "",
                _hdr.get("X-Hermes-Provider") or "",
                {},
                agent=_caller_name,
                boundary=_b3_fields,
                request_id=_req_id,
                cache_hit=True,
            )
        return Response(content=_content, media_type="application/json", headers=_hdr)
    # 261226-214: audit_tier2 전용 최후 폴백 유료 레인(일/월 하드캡). OPENAI_CREDIT_ENABLED=0 이면 no-op.
    try:
        from llm_proxy_modules import openai_credit_guard as _ocg
        _ocg_resp = None if strict else _ocg.attempt(body, request.headers.get("x-hermes-tier", ""))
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
    correlation_id = _req_id
    admitted = False
    try:
        async with common.ADMISSION.slot(interactive=interactive, lane=lane, estimated_tokens=estimated_tokens):
            admitted = True
            _record_request_event("llm.request.admitted", correlation_id=correlation_id, lane=lane,
                                  model=model, task=task, estimated_tokens=estimated_tokens)
            if strict:
                _l6_request(body,packet,ticket)
            work = asyncio.create_task(asyncio.to_thread(_handle_request, body, model, task, estimated_tokens))
            try:
                response = await asyncio.shield(work)
                if strict:
                    _b3_fields["l6_success"]=False
                    try:
                        choice=json.loads(response.body)["choices"][0]["message"]
                        _b3_fields["l6_success"]=(response.status_code==200 and
                            not choice.get("tool_calls") and not choice.get("function_call")
                            and bool(str(choice.get("content") or "").strip()))
                    except Exception:
                        pass
                response = _guard_repair_response(response)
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
                    agent=_caller_name,  # 261227 재식별 실패로 빈 값이 되던 경로 제거
                    prompt_chars=len(json.dumps(body, ensure_ascii=False)),
                    out_chars=len(getattr(response, "body", b"") or b""),
                    boundary=_b3_fields,
                    request_id=correlation_id,
                )
                if strict and not _b3_fields["l6_success"]:
                    raise HTTPException(502,"L6_TOOL_OR_EMPTY_OUTPUT")
                try:
                    if not body.get("stream"):
                        if record_empty_if_needed(_guard_sig, _extract_response_content(response)):
                            _empty_model_penalty(response)   # 261228 SLOT3: 빈 응답 모델 페널티
                except Exception:
                    pass
                try:
                    if not strict and _hck and response.status_code == 200 and "json" in (response.media_type or ""):
                        _hcache_put(_hck, response.body if hasattr(response, "body") else getattr(response, "content", b""), {
                            "X-Hermes-Model": response.headers.get("X-Hermes-Model", ""),
                            "X-Hermes-Provider": response.headers.get("X-Hermes-Provider", ""),
                        })
                except Exception:
                    pass
                try:
                    if _guard is not None and _guard.enabled():
                        _guard.note_success(_caller_name)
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
                try:
                    if _guard is not None and _guard.enabled():
                        _guard.note_error(_caller_name, "%s: %s" % (type(exc).__name__, getattr(exc, "detail", exc)))
                except Exception:
                    pass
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
