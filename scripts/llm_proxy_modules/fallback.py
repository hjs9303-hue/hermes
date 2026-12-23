import contextlib
import threading
from pathlib import Path as _Path
from . import common
from .common import *
from .health import ProviderState, _classify_response, _candidate_label, _validate_result, refresh_provider_keys, verify_key
from .routing import (
    _detect_input_type, _context_window_for_candidate, _filter_context_candidates,
    _guard_output_budget, _provider_usage, _auto_candidates_for_task, select_provider,
)
try:
    from account_health import record_account_event as _ah_record, mark_active_if_tracked as _ah_active
except Exception:
    def _ah_record(*a, **kw): return None
    def _ah_active(*a, **kw): return False

def _request_budget(body: Dict) -> tuple[float, int]:
    """Resolve one bounded deadline/attempt budget for a request."""
    try:
        deadline = float(body.get("request_deadline_seconds", common.PROXY_POLICY.get("request_deadline_seconds", 180)))
    except (TypeError, ValueError):
        deadline = float(common.PROXY_POLICY.get("request_deadline_seconds", 180))
    try:
        attempts = int(body.get("max_attempts", common.PROXY_POLICY.get("max_attempts", 3)))
    except (TypeError, ValueError):
        attempts = int(common.PROXY_POLICY.get("max_attempts", 3))
    return max(1.0, deadline), max(1, attempts)


def _task_reserves_fallback(task: Optional[str], task_cfg: Optional[Dict]) -> bool:
    """Keep fallback time only for tasks that explicitly need a short deadline.

    News retains its established behavior. Other tasks opt in through the
    routing catalog so retry policy remains visible in the task SSOT.
    """
    return task == "news" or bool((task_cfg or {}).get("reserve_fallback"))


def _candidate_timeout(remaining: float, reserve_fallback: bool, task_cfg: Optional[Dict]) -> float:
    """Give the primary a useful window while preserving a declared fallback reserve."""
    cap = float(common.PROXY_POLICY.get("attempt_timeout_seconds", 30))
    if os.getenv("NVIDIA_READ_TIMEOUT", "1") != "0":
        cap = min(cap, float(os.getenv("NVIDIA_READ_TIMEOUT_SEC", "12")))
    if not reserve_fallback:
        return min(cap, remaining)
    configured = (task_cfg or {}).get("fallback_reserve_seconds")
    try:
        reserve = float(configured) if configured is not None else remaining / 2
    except (TypeError, ValueError):
        reserve = remaining / 2
    reserve = max(1.0, min(reserve, remaining - 1.0))
    return min(cap, max(1.0, remaining - reserve))



# --- 261221-NV01 muse_4_2_7 보완 (CIRCUIT1 미구현분) ---
_NVIDIA_POOL_SEM = threading.BoundedSemaphore(max(1, int(os.getenv("NVIDIA_MAX_INFLIGHT", "4") or 4)))
_NVIDIA_LANE_SEMS = {}
_NVIDIA_LANE_LOCK = threading.Lock()
_QUARANTINE_FILE = _Path("/dev/shm/model_quarantine.json")
_quarantine_cache = {"mtime": 0.0, "data": {}}


def _nvidia_lane_sem(lane: str):
    with _NVIDIA_LANE_LOCK:
        if lane not in _NVIDIA_LANE_SEMS:
            pool = max(1, int(os.getenv("NVIDIA_MAX_INFLIGHT", "4") or 4))
            _NVIDIA_LANE_SEMS[lane] = threading.BoundedSemaphore(max(1, pool // 2))
        return _NVIDIA_LANE_SEMS[lane]


@contextlib.contextmanager
def _nvidia_inflight_slot(provider: str, lane: str, wait_seconds: float):
    """NVIDIA 풀 동시성 최대 4(레인당 2). NVIDIA_MAX_INFLIGHT=0 이면 해제.
    못 잡으면 False 를 yield 해 호출자가 다음 후보로 넘어간다."""
    if provider != "nvidia" or os.getenv("NVIDIA_MAX_INFLIGHT", "4") == "0":
        yield True
        return
    lane_sem = _nvidia_lane_sem(lane)
    got_lane = lane_sem.acquire(timeout=max(0.1, wait_seconds))
    if not got_lane:
        yield False
        return
    try:
        got_pool = _NVIDIA_POOL_SEM.acquire(timeout=max(0.1, wait_seconds))
        if not got_pool:
            yield False
            return
        try:
            yield True
        finally:
            _NVIDIA_POOL_SEM.release()
    finally:
        lane_sem.release()


def _shm_quarantined(model: str) -> bool:
    """model_health_watch 가 쓴 /dev/shm/model_quarantine.json 격리면 0원 스킵."""
    try:
        mtime = _QUARANTINE_FILE.stat().st_mtime
        if mtime != _quarantine_cache["mtime"]:
            _quarantine_cache["data"] = json.loads(_QUARANTINE_FILE.read_text())
            _quarantine_cache["mtime"] = mtime
        entry = (_quarantine_cache["data"] or {}).get(model) or {}
        return float(entry.get("until", 0) or 0) > time.time()
    except Exception:
        return False


def _cap_prompt_chars(req_body: Dict) -> None:
    """NVIDIA 입력 6,000자 상한: 초과 시 가장 긴 메시지 헤더+발췌만 전달.
    NVIDIA_PROMPT_CAP_CHARS=0 이면 해제."""
    try:
        cap = int(os.getenv("NVIDIA_PROMPT_CAP_CHARS", "6000"))
    except ValueError:
        cap = 6000
    if cap <= 0:
        return
    msgs = req_body.get("messages") or []
    total = sum(len(m.get("content") or "") for m in msgs if isinstance(m, dict) and isinstance(m.get("content"), str))
    if total <= cap:
        return
    excess = total - cap
    for m in sorted((m for m in msgs if isinstance(m, dict) and isinstance(m.get("content"), str)),
                    key=lambda m: -len(m["content"])):
        if excess <= 0:
            break
        content = m["content"]
        cut = min(excess, max(0, len(content) - 500))
        if cut <= 0:
            continue
        keep = len(content) - cut
        head = keep * 2 // 3
        m["content"] = content[:head] + "\n…[입력 상한 발췌]…\n" + content[-(keep - head):]
        excess -= cut


def _prepare_upstream_body(body: Dict, upstream_model: str, provider: str = "") -> Dict:
    """Remove proxy-only controls before sending a provider request.

    The proxy owns task routing and request budget.  Those control fields must
    not become an accidental provider contract.
    """
    req_body = dict(body)
    for key in ("task", "workload_type", "options", "stream_options",
                "request_deadline_seconds", "max_attempts"):
        req_body.pop(key, None)
    req_body["stream"] = False
    req_body["model"] = upstream_model
    if os.getenv("ENABLE_REASONING_CAP", "1") != "0" and "nemotron-3-nano" in upstream_model:
        req_body["temperature"] = min(float(req_body.get("temperature", 0.1) or 0.1), 0.1)
        _rf = str((body.get("response_format") or {}).get("type", "")).lower()
        _cap = 384 if ("json" in _rf or "json" in str(body.get("task", "")).lower()) else 1024
        if isinstance(req_body.get("max_tokens"), int):
            req_body["max_tokens"] = min(req_body["max_tokens"], _cap)
        else:
            req_body["max_tokens"] = _cap
        req_body.setdefault("chat_template_kwargs", {"enable_thinking": False})
    if provider == "nvidia":
        _cap_prompt_chars(req_body)
    return req_body


def _all_candidates_quarantined(candidates: List[Dict]) -> int | None:
    """Return earliest recovery seconds when every executable candidate is cooling down."""
    now = time.time()
    waits = []
    for candidate in candidates:
        pstate = common.providers_state.get(candidate.get("provider"))
        if not pstate or not pstate.enabled or pstate.disabled or not pstate.keys:
            continue
        with pstate._model_lock:
            state = pstate.model_states.get(candidate.get("model"), {})
            until = float(state.get("cooldown_until", 0) or 0)
        if until <= now:
            return None
        waits.append(until - now)
    return max(1, int(min(waits))) if waits else None


def _handle_request(body: Dict, model: Optional[str], task: Optional[str], estimated_tokens: int = 0) -> Response:
    """Handle a single chat completion request with concurrency control."""
    if estimated_tokens <= 0:
        estimated_tokens = estimate_request_tokens(body)
    request_deadline, request_attempts = _request_budget(body)
    deadline = time.monotonic() + request_deadline
    task_cfg = None
    if task:
        task_cfg = common.routing_config.get("tasks", {}).get(task)

    input_type = _detect_input_type(body)

    # task_cfg에서 provider 지정 → 자동 후보 생성
    # models 변경 시 providers.yaml models 리스트만 수정하면 됨
    exec_candidates = []
    if task_cfg:
        task_provider_name = task_cfg.get("provider")
        if task_provider_name:
            pstate = common.providers_state.get(task_provider_name)
            if pstate and pstate.enabled and not pstate.disabled and pstate.keys:
                # A task may declare an ordered model shortlist.  This keeps
                # high-volume tasks on the fast, task-appropriate candidate
                # instead of always inheriting the provider-wide list order.
                configured_models = task_cfg.get("models") or []
                provider_models = configured_models or pstate.config.get("models", [])
                for model_id in provider_models:
                    if model_id in pstate.config.get("models", []):
                        exec_candidates.append({"provider": pstate.name, "model": model_id, "input_types": [input_type]})
        # Tasks pinned to one provider still need an explicit cross-provider
        # recovery path. Without this, a provider outage exhausts only that
        # provider's models and incorrectly becomes a task-wide 503.
        for fallback in task_cfg.get("fallback_providers", []) or []:
            if isinstance(fallback, str):
                fallback = {"provider": fallback}
            if not isinstance(fallback, dict):
                continue
            fallback_state = common.providers_state.get(fallback.get("provider"))
            if not fallback_state or not fallback_state.enabled or fallback_state.disabled:
                continue
            fallback_models = fallback.get("models") or fallback_state.config.get("models", [])
            for model_id in fallback_models:
                if model_id in fallback_state.config.get("models", []):
                    candidate = {"provider": fallback_state.name, "model": model_id, "input_types": [input_type]}
                    if candidate not in exec_candidates:
                        exec_candidates.append(candidate)
        if not exec_candidates:
            exec_candidates = _auto_candidates_for_task(common.providers_state, task, task_cfg)
    if not exec_candidates:
        # 직접 모델명 지정 시 → 해당 모델을 provider에서 찾아서 candidates에 추가
        if model:
            for pname, pstate in common.providers_state.items():
                if not pstate.enabled or pstate.disabled:
                    continue
                models = pstate.config.get("models", [])
                model_map = pstate.config.get("model_map", {})
                if model in models or any(model_map.get(k) == model for k in model_map):
                    exec_candidates.append({"provider": pname, "model": model, "input_types": [input_type]})
        # task가 없고 직접 모델명도 매칭 안 되면, 등록된 모델이 아닌 경우 대체하지 않고 거부
        if not exec_candidates:
            if model and model.lower() != "auto":
                raise HTTPException(503, f"model not registered: {model}")
            provider_states = select_provider(model, task, common.routing_config, common.providers_state, input_type=input_type)
            if not provider_states:
                # 모든 후보가 실패한 경우, 기본 nvidia 제공자를 강제 사용
                default_pstate = common.providers_state.get("nvidia")
                if default_pstate and default_pstate.enabled and not default_pstate.disabled and default_pstate.keys:
                    exec_candidates = [{"provider": default_pstate.name, "model": default_pstate.config["models"][0], "input_types": ["text"]}]
                else:
                    raise HTTPException(503, "no available providers")
            else:
                # provider_states에서 모든 모델을 candidates로 추가
                new_candidates = []
                for pstate in provider_states:
                    provider_models = pstate.config.get("models", [])
                    for model_id in provider_models:
                        new_candidates.append({"provider": pstate.name, "model": model_id, "input_types": [input_type]})
                exec_candidates = new_candidates

    if input_type == "image" and common.PROXY_POLICY.get("vision_models"):
        allowed = set(common.PROXY_POLICY["vision_models"])
        exec_candidates = [c for c in exec_candidates if c["model"] in allowed]
    elif (body.get("tools") or model == "hermes-interactive") and common.PROXY_POLICY.get("interactive_models"):
        allowed = set(common.PROXY_POLICY["interactive_models"])
        exec_candidates = [c for c in exec_candidates if c["model"] in allowed]
    # Deterministic context overflow must never enter the retry/fallback loop.
    # This prevents a known 400 from consuming all candidates and eventually
    # surfacing as a misleading 504.
    _guard_output_budget(exec_candidates, body, estimated_tokens)
    exec_candidates, _ = _filter_context_candidates(exec_candidates, body)
    if not exec_candidates:
        raise HTTPException(413, "no eligible model can accept this request context")
    retry_after = _all_candidates_quarantined(exec_candidates)
    if retry_after is not None:
        raise HTTPException(
            503,
            "provider_degraded: all task candidates are quarantined",
            headers={"Retry-After": str(retry_after), "X-Hermes-Degraded": "true"},
        )
    last_error = None
    last_failure_reason = None
    attempted_candidates = []
    attempts_remaining = request_attempts
    tried = set()
    for cand in exec_candidates:
        cand_key = (cand["provider"], cand["model"])
        if cand_key in tried:
            continue
        tried.add(cand_key)
        attempted_candidates.append(_candidate_label(cand["provider"], cand["model"]))

        pstate = common.providers_state.get(cand["provider"])
        if not pstate or not pstate.enabled or pstate.disabled or not pstate.keys:
            continue
        if pstate.name == "nvidia" and _shm_quarantined(cand["model"]):
            last_failure_reason = "model_quarantined_shm"
            last_error = f"{_candidate_label(pstate.name, cand['model'])}: model quarantined (shm)"
            continue
        if not pstate.model_available(cand["model"]):
            last_failure_reason = "model_quarantined"
            last_error = f"{_candidate_label(pstate.name, cand['model'])}: model quarantined"
            # State transitions are logged by record_model_failure.  Per-request
            # skip lines previously produced tens of thousands of duplicate logs.
            log.debug("skipping quarantined %s", _candidate_label(pstate.name, cand["model"]))
            continue

        keys_to_try = list(pstate.keys)
        # 키 교체 예비 횟수: 모델 한 개가 막혀도 키 10개를 순서대로 바로 써 본다.
        key_failover_limit = min(len(keys_to_try), KEY_MAX_FAILOVER)
        key_failovers = 0
        for attempt in range(max(MAX_RETRIES, key_failover_limit + 1)):
            if not keys_to_try or attempts_remaining <= 0:
                break
            # === Smart Key Selection: atomically select and acquire healthiest key ===
            # Prefer: low concurrency, good success rate, no recent 429
            api_key, key_prefix = pstate.try_acquire_best_key()
            
            if api_key is None:
                # No key available with current concurrency constraints, try next candidate
                open_circuits = len(pstate.key_circuits())
                last_error = (f"{_candidate_label(pstate.name, cand['model'])}: no available keys "
                              f"(circuits open={open_circuits}, available={pstate.available_key_count()})")
                log.warning("%s: %s", _candidate_label(pstate.name, cand['model']), last_error)
                break
            
            try:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise HTTPException(504, "proxy request deadline exceeded")
                start = time.time()
                # Short-deadline tasks may reserve time for an eligible
                # fallback instead of letting the first slow model consume
                # the entire request deadline.
                reserve_fallback = _task_reserves_fallback(task, task_cfg) and attempts_remaining > 1 and any(
                    (candidate["provider"], candidate["model"]) not in tried
                    and (future := common.providers_state.get(candidate["provider"])) is not None
                    and future.enabled and not future.disabled and future.keys
                    # This is only a look-ahead for time budgeting.  It must
                    # not claim the single recovery probe before the candidate
                    # is actually selected below.
                    and future.model_available(candidate["model"], claim_probe=False)
                    for candidate in exec_candidates
                )
                attempt_timeout = _candidate_timeout(remaining, reserve_fallback, task_cfg)
                attempts_remaining -= 1
                
                with httpx.Client(timeout=attempt_timeout) as client:
                    headers = {"Authorization": f"Bearer {api_key}"}
                    url = pstate._build_url("chat/completions")
                    # Buffer upstream JSON; preserve OpenAI SSE framing for agents.
                    upstream_model = (pstate.model_map.get(cand["model"], cand["model"])
                                      if cand["model"] in pstate.model_map else cand["model"])
                    req_body = _prepare_upstream_body(body, upstream_model, provider=pstate.name)
                    window = _context_window_for_candidate(cand)
                    if window and "max_tokens" in req_body and isinstance(req_body["max_tokens"], int):
                        # The lightweight estimator intentionally avoids a provider
                        # tokenizer, but NVIDIA's tokenizer can materially exceed it
                        # on large mixed prompts. Reserve a second estimate so the
                        # provider's input+output context limit remains authoritative.
                        input_reserve = max(estimated_tokens * 2, estimated_tokens + 1000)
                        headroom = window - input_reserve - 1000
                        if headroom > 0 and req_body["max_tokens"] > headroom:
                            clamped = max(512, headroom)
                            log.info("clamped max_tokens %d -> %d for %s (window=%d, in=%d)",
                                     req_body["max_tokens"], clamped, cand["model"], window, estimated_tokens)
                            req_body["max_tokens"] = clamped
                    _lane = str(body.get("lane") or body.get("workload_type") or task or "default")
                    with _nvidia_inflight_slot(pstate.name, _lane, min(12.0, max(0.5, remaining))) as _slot_ok:
                        if not _slot_ok:
                            raise HTTPException(503, "nvidia inflight limit", headers={"Retry-After": "2"})
                        resp = client.post(url, json=req_body, headers=headers)
                
                latency = time.time() - start
                REQUEST_LATENCY.labels(provider=pstate.name).observe(latency)
                REQUESTS_TOTAL.labels(provider=pstate.name, status=str(resp.status_code)).inc()
                REQUESTS_BY_KEY.labels(provider=pstate.name, key_prefix=key_prefix, status=str(resp.status_code)).inc()
                
                # Update key state tracking
                pstate.update_key_state(api_key, resp.status_code < 400, latency * 1000, resp.status_code)
                
                if resp.status_code < 400:
                    valid, reason = _validate_result(resp.text, task_cfg)
                    if not valid:
                        pstate.record_error(error=f"validation_failed:{reason}")
                        pstate.record_model_failure(cand["model"], error=f"validation_failed:{reason}")
                        last_error = f"{_candidate_label(pstate.name, cand['model'])}: validation failed: {reason}"
                        log.warning("result validation failed for %s: %s", _candidate_label(pstate.name, cand["model"]), reason)
                        break
                    pstate.error_count = 0
                    pstate.record_model_success(cand["model"])
                    try:
                        _ah_active(f"{pstate.name}:{key_prefix}", source="llm_proxy")
                    except Exception:
                        pass
                    record_model_outcome(
                        provider=pstate.name, model=cand["model"], task=task,
                        status_code=resp.status_code, latency_seconds=latency,
                        outcome="success", fallback=len(attempted_candidates) > 1,
                    )
                    actual_model = req_body["model"]
                    fallback_used = len(attempted_candidates) > 1
                    response_headers = {
                        "X-Hermes-Provider": pstate.name,
                        "X-Hermes-Model": actual_model,
                        "X-Hermes-Requested-Model": model or "auto",
                        "X-Hermes-Fallback": "true" if fallback_used else "false",
                        "X-Hermes-Fallback-Reason": (last_failure_reason or "none") if fallback_used else "none",
                    }
                    log.info(
                        "provider_used=%s model_used=%s requested_model=%s fallback=%s reason=%s",
                        pstate.name,
                        actual_model,
                        model or "auto",
                        fallback_used,
                        response_headers["X-Hermes-Fallback-Reason"],
                    )
                    result = resp.json()
                    usage = _provider_usage(result)
                    if body.get("stream"):
                        chunks = []
                        for choice in result.get("choices", []):
                            # 261217-78: 업스트림에 종료 신호가 없으면 조용히 stop 으로 덮지 않고 경고를 남긴다.
                            if not choice.get("finish_reason"):
                                log.warning("upstream finish_reason missing — 종료 신호 없는 응답(261217-78)")
                            delta = dict(choice.get("message") or {})
                            for index, call in enumerate(delta.get("tool_calls") or []):
                                call["index"] = index
                            chunk = {"id": result.get("id", "proxy"), "object": "chat.completion.chunk",
                                     "created": result.get("created", int(time.time())),
                                     "model": result.get("model", req_body["model"]),
                                     "choices": [{"index": choice.get("index", 0), "delta": delta,
                                                  "finish_reason": choice.get("finish_reason", "stop")}]}
                            chunks.append("data: " + json.dumps(chunk, ensure_ascii=False) + "\n\n")
                        stream_options = body.get("stream_options")
                        if isinstance(stream_options, dict) and stream_options.get("include_usage") and usage:
                            chunks.append("data: " + json.dumps({
                                "id": result.get("id", "proxy"), "object": "chat.completion.chunk",
                                "created": result.get("created", int(time.time())),
                                "model": result.get("model", req_body["model"]),
                                "choices": [], "usage": usage,
                            }) + "\n\n")
                        chunks.append("data: [DONE]\n\n")
                        response = Response("".join(chunks), media_type="text/event-stream", headers=response_headers)
                        response.provider_usage = usage
                        return response
                    # httpx has already decoded upstream compression.
                    response = Response(content=resp.content, status_code=resp.status_code,
                                        media_type="application/json", headers=response_headers)
                    response.provider_usage = usage
                    return response

                classification = _classify_response(resp, cand, input_type)

                if classification == "request_error":
                    # A 4xx caused by the request body is not evidence that
                    # the model is unhealthy. Do not quarantine a healthy
                    # model because a caller sent an empty assistant message
                    # or another malformed payload.
                    pstate.record_error(status_code=resp.status_code)
                    last_failure_reason = classification
                    last_error = f"{_candidate_label(pstate.name, cand['model'])}: request error: {resp.text[:200]}"
                    record_model_outcome(provider=pstate.name, model=cand["model"], task=task, status_code=resp.status_code, latency_seconds=latency, outcome="failure", reason=classification)
                    log.warning("request error from %s: %s", _candidate_label(pstate.name, cand["model"]), resp.text[:200])
                    raise HTTPException(resp.status_code, f"request error: {resp.text[:200]}")

                if classification == "model_mismatch":
                    pstate.record_error(status_code=resp.status_code)
                    # keyring 2026-12-13: 업스트림이 DEGRADED function(400)로 답한 경우
                    # 원문을 그대로 넘겨 health 쪽이 장기 격리(30분)로 판단하게 한다.
                    _mm_reason = "model/input mismatch"
                    if "degraded" in (resp.text or "").lower():
                        _mm_reason = resp.text[:200]
                    pstate.record_model_failure(cand["model"], resp.status_code, _mm_reason)
                    last_failure_reason = classification
                    last_error = f"{_candidate_label(pstate.name, cand['model'])}: model/input mismatch"
                    record_model_outcome(provider=pstate.name, model=cand["model"], task=task, status_code=resp.status_code, latency_seconds=latency, outcome="failure", reason=classification)
                    log.warning("model/input mismatch from %s, trying next candidate", _candidate_label(pstate.name, cand["model"]))
                    break

                if classification == "provider_rejection":
                    pstate.record_error(status_code=resp.status_code)
                    pstate.record_model_failure(cand["model"], resp.status_code, resp.text[:200])
                    last_failure_reason = classification
                    last_error = f"{_candidate_label(pstate.name, cand['model'])}: provider rejected: {resp.text[:200]}"
                    record_model_outcome(provider=pstate.name, model=cand["model"], task=task, status_code=resp.status_code, latency_seconds=latency, outcome="failure", reason=classification)
                    log.warning("%s rejected, trying next candidate", _candidate_label(pstate.name, cand["model"]))
                    break

                if classification == "auth_error":
                    # A completion endpoint may return 401/403 because this
                    # particular model is unavailable to the account even
                    # while the credential itself remains valid. Verify the
                    # same key against the provider catalog before removing
                    # it from the whole provider.
                    if verify_key(pstate, api_key):
                        reason = "model_access_rejected"
                        pstate.record_error(status_code=resp.status_code, error=reason)
                        pstate.record_model_failure(cand["model"], resp.status_code, reason)
                        record_model_outcome(
                            provider=pstate.name, model=cand["model"], task=task,
                            status_code=resp.status_code, latency_seconds=latency,
                            outcome="failure", reason=reason,
                        )
                        last_failure_reason = reason
                        last_error = f"{_candidate_label(pstate.name, cand['model'])}: model access rejected"
                        log.warning("model access rejected for %s; credential remains enabled",
                                    _candidate_label(pstate.name, cand["model"]))
                        break
                    pstate.mark_key_dead(api_key)
                    try:
                        _ah_record(f"{pstate.name}:{key_prefix}", status_code=resp.status_code, state="expired", reason="auth_error", source="llm_proxy")
                    except Exception:
                        pass
                    record_model_outcome(provider=pstate.name, model=cand["model"], task=task, status_code=resp.status_code, latency_seconds=latency, outcome="failure", reason=classification)
                    last_failure_reason = classification
                    last_error = f"{pstate.name}: credential rejected"
                    continue

                if classification == "rate_limit":
                    _ra = retry_after_seconds(resp)
                    with pstate._key_lock:
                        pstate.key_states[key_prefix]["retry_at"] = time.time() + _ra
                        pstate.key_states[key_prefix]["quarantined_at"] = time.time()
                        pstate.key_states[key_prefix]["circuit_reason"] = "rate_limit"
                    try:
                        _ah_record(f"{pstate.name}:{key_prefix}", status_code=resp.status_code, state="cooldown", retry_after_sec=_ra, reason="rate_limit", source="llm_proxy")
                    except Exception:
                        pass
                    pstate.record_error(status_code=resp.status_code, error="rate_limit")
                    # 429는 그 키만 격리한다. 키를 바꿔도 계속 429면 그때만 모델을 잠시 격리한다.
                    if key_failovers >= 1:
                        pstate.record_model_failure(cand["model"], resp.status_code, "rate_limit")
                    last_failure_reason = classification
                    last_error = f"{_candidate_label(pstate.name, cand['model'])}: rate_limit: {resp.status_code}: {resp.text[:120]}"
                    record_model_outcome(provider=pstate.name, model=cand["model"], task=task, status_code=resp.status_code, latency_seconds=latency, outcome="failure", reason=classification)
                    log.warning("rate_limit from %s (key: %s), trying next candidate", _candidate_label(pstate.name, cand["model"]), key_prefix)
                    # 429는 모델도 잠시 격리한다. 다만 현재 요청에서는
                    # 남은 키를 한 번씩 확인해 이미 확보한 용량은 활용한다.
                    FALLBACK_COUNT.labels(from_provider=pstate.name, to_provider="next").inc()
                    continue

                # provider_failure / timeout - 키 회로를 열고 남은 정상 키로 즉시 우회
                pstate.record_error(status_code=resp.status_code, error=classification)
                last_failure_reason = classification
                last_error = f"{_candidate_label(pstate.name, cand['model'])}: {classification}: {resp.status_code}"
                record_model_outcome(provider=pstate.name, model=cand["model"], task=task, status_code=resp.status_code, latency_seconds=latency, outcome="failure", reason=classification)
                if os.getenv("PROXY_SPLIT_CIRCUIT", "1") != "0":
                    pstate.record_model_failure(cand["model"], resp.status_code, classification)
                    break
                cooldown = pstate.quarantine_key(api_key, reason=classification)
                if key_failovers < key_failover_limit and pstate.available_key_count() > 0:
                    key_failovers += 1
                    attempts_remaining += 1  # 키 교체는 모델 시도 예산을 쓰지 않는다
                    log.warning(
                        "%s: key %s circuit open %ss, failover to another key (%d/%d)",
                        _candidate_label(pstate.name, cand["model"]), key_prefix,
                        int(cooldown), key_failovers, key_failover_limit,
                    )
                    continue
                if attempt < MAX_RETRIES - 1 and attempts_remaining > 0:
                    delay = BASE_DELAY * (2 ** attempt)
                    remaining_budget = deadline - time.monotonic()
                    if remaining_budget <= 0:
                        break
                    delay = min(delay, remaining_budget)
                    log.warning("retrying %s after %ss (attempt %d/%d)", _candidate_label(pstate.name, cand["model"]), delay, attempt+1, request_attempts)
                    time.sleep(delay)
                    continue
                if attempts_remaining <= 0:
                    log.error("request attempt budget exhausted after %d attempts", request_attempts)
                else:
                    log.warning(
                        "candidate attempt failed for %s; %d request attempt(s) remain",
                        _candidate_label(pstate.name, cand["model"]), attempts_remaining,
                    )
                pstate.record_model_failure(cand["model"], resp.status_code, classification)
                break

            except HTTPException:
                raise
            except Exception as e:
                pstate.record_error(error=str(e))
                last_failure_reason = type(e).__name__
                last_error = f"{_candidate_label(pstate.name, cand['model'])}: {type(e).__name__}: {e}"
                record_model_outcome(provider=pstate.name, model=cand["model"], task=task, status_code=0, outcome="failure", reason=type(e).__name__)
                if isinstance(e, httpx.TransportError):
                    if os.getenv("PROXY_SPLIT_CIRCUIT", "1") != "0":
                        pstate.record_model_failure(cand["model"], error=str(e))
                        break
                    cooldown = pstate.quarantine_key(api_key, reason=type(e).__name__)
                    if isinstance(e, httpx.TimeoutException) and reserve_fallback:
                        # 2026-12-13: 타임아웃 한 번에 break 하면 남은 후보(다른 모델)를
                        # 보지도 않고 요청이 실패로 끝났다. reserve_fallback 은 '폴백 몫을
                        # 시간으로 남긴다'는 뜻이지 '폴백을 건너뛴다'가 아니다.
                        pstate.record_model_failure(cand["model"], error=str(e))
                        continue
                    if key_failovers < key_failover_limit and pstate.available_key_count() > 0:
                        key_failovers += 1
                        attempts_remaining += 1  # 키 교체는 모델 시도 예산을 쓰지 않는다
                        log.warning(
                            "%s: key %s circuit open %ss (%s), failover to another key (%d/%d)",
                            _candidate_label(pstate.name, cand["model"]), key_prefix,
                            int(cooldown), type(e).__name__, key_failovers, key_failover_limit,
                        )
                        continue
                if isinstance(e, httpx.TimeoutException) and reserve_fallback:
                    # 위와 같은 이유로 다음 후보를 계속 시도한다(남은 시간이 있으면).
                    pstate.record_model_failure(cand["model"], error=str(e))
                    if deadline - time.monotonic() <= 1.0:
                        break
                    continue
                if attempt < MAX_RETRIES - 1 and attempts_remaining > 0:
                    remaining_budget = deadline - time.monotonic()
                    if remaining_budget <= 0:
                        break
                    time.sleep(min(BASE_DELAY * (2 ** attempt), remaining_budget))
                    continue
                pstate.record_model_failure(cand["model"], error=str(e))
                break
            finally:
                pstate.release_key(api_key)

        if attempts_remaining <= 0:
            # Do not emit synthetic failures for remaining candidates that
            # never received a network attempt after the request budget ran
            # out.  Those stale lines previously obscured the real failure.
            break
        FALLBACK_COUNT.labels(from_provider=pstate.name, to_provider="next").inc()
        log.warning("candidate %s failed, trying next: %s", _candidate_label(pstate.name, cand["model"]), last_error)
        continue

    REQUESTS_TOTAL.labels(provider="all", status="503").inc()
    raise HTTPException(503, f"all candidates failed: {last_error}")

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("HERMES_LLM_PORT", "18081")), log_level="info")
