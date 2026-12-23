from . import common
from .common import *
from .health import ProviderState

def normalize_request(body):
    """Internal metadata never becomes an unsupported provider parameter."""
    if not isinstance(body, dict):
        raise HTTPException(400, "request must be an object")
    normalized = dict(body)
    if "batch" in normalized:
        raise HTTPException(400, "send batch items as individual chat requests")
    messages = normalized.get("messages")
    if not isinstance(messages, list) or not messages:
        raise HTTPException(400, "messages must be a non-empty list")
    normalized_messages = []
    for index, message in enumerate(messages):
        if not isinstance(message, dict):
            raise HTTPException(400, f"messages[{index}] must be an object")
        normalized_message = dict(message)
        content = normalized_message.get("content")
        role = normalized_message.get("role")
        has_tool_call = bool(normalized_message.get("tool_calls") or normalized_message.get("function_call"))
        if isinstance(content, str) and not content.strip() and not has_tool_call:
            raise HTTPException(400, f"messages[{index}] has empty {role or 'unknown'} content")
        if content is None and not has_tool_call:
            raise HTTPException(400, f"messages[{index}] must include content or tool_calls")
        normalized_messages.append(normalized_message)
    normalized["messages"] = normalized_messages
    data = normalized.pop("data", None)
    if data is not None:
        normalized["messages"].append({"role": "user", "content":
            "Task data:\n" + json.dumps(data, ensure_ascii=False)})
    return normalized


def retry_after_seconds(response, default=60):
    value = response.headers.get("retry-after", "")
    try:
        return max(1.0, float(value))
    except ValueError:
        try:
            return max(1.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError):
            return float(default)


def _detect_input_type(body: Dict) -> str:
    """Detect input type from request body."""
    messages = body.get("messages", [])
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            for part in content:
                if part.get("type") == "image_url":
                    return "image"
    return "text"


def estimate_request_tokens(body: Dict) -> int:
    """보수적인 사전 추정치.

    외부 토크나이저를 프록시에 넣지 않고도 한국어와 비ASCII 텍스트의
    과소평가를 줄인다. 실제 사용량의 대체값이 아니라 입장 제어용이다.
    """
    messages = body.get("messages") or []
    serialized = json.dumps(messages, ensure_ascii=False)
    non_ascii = sum(1 for char in serialized if ord(char) > 127)
    ascii_chars = len(serialized) - non_ascii
    return max(1, int(ascii_chars / 4 + non_ascii / 1.5) + len(messages) * 4)


def _context_window_for_candidate(candidate: Dict) -> Optional[int]:
    """Return the configured provider context window, if known."""
    pstate = providers_state.get(candidate.get("provider"))
    if not pstate:
        return None
    windows = pstate.config.get("context_windows") or {}
    return int(windows.get(candidate.get("model"), 0)) or None


def _filter_context_candidates(candidates: List[Dict], body: Dict) -> tuple[List[Dict], int]:
    """Remove candidates that cannot accept this request before network I/O.

    A 10 percent safety margin prevents a request that barely fits in the
    advertised window from failing after provider-side tokenization.
    """
    estimated = estimate_request_tokens(body)
    eligible = []
    known_windows = []
    for candidate in candidates:
        window = _context_window_for_candidate(candidate)
        if window is None:
            eligible.append(candidate)
            continue
        known_windows.append(window)
        if estimated <= int(window * 0.90):
            eligible.append(candidate)
        else:
            log.warning(
                "context preflight skipped provider=%s model=%s estimated_tokens=%d context_window=%d",
                candidate.get("provider"), candidate.get("model"), estimated, window,
            )
    if candidates and not eligible and known_windows:
        raise HTTPException(
            413,
            f"request exceeds available model context budget (estimated={estimated})",
            headers={"X-Hermes-Estimated-Tokens": str(estimated),
                     "X-Hermes-Max-Context": str(max(known_windows))},
        )
    return eligible, estimated


def _guard_output_budget(candidates: List[Dict], body: Dict, estimated_tokens: int) -> None:
    """Keep input plus output reservation inside the provider context window.

    Providers count the requested output cap against the same window as the
    prompt.  Without this guard a large prompt can send an impossible
    ``max_tokens`` request, producing a 400 that incorrectly enters fallback
    and retry loops.
    """
    output_key = next(
        (key for key in ("max_completion_tokens", "max_tokens", "max_output_tokens")
         if isinstance(body.get(key), int) and body[key] > 0),
        None,
    )
    if output_key is None:
        return
    windows = [
        window for candidate in candidates
        if (window := _context_window_for_candidate(candidate))
    ]
    if not windows:
        return

    # The estimator is deliberately conservative for mixed Korean/tool
    # transcripts. Reserve twice the estimate plus a provider safety margin.
    headroom = min(windows) - max(estimated_tokens * 2, estimated_tokens + 1000) - 1000
    if headroom < 512:
        raise HTTPException(
            413,
            "request context leaves no safe output budget; start a new session or compress first",
            headers={"X-Hermes-Estimated-Tokens": str(estimated_tokens),
                     "X-Hermes-Max-Context": str(min(windows))},
        )
    requested = int(body[output_key])
    if requested > headroom:
        body[output_key] = max(512, int(headroom))
        log.warning(
            "clamped request output budget %d -> %d (estimated_input=%d, window=%d)",
            requested, body[output_key], estimated_tokens, min(windows),
        )


def _provider_usage(result: object) -> Dict:
    """Keep only provider-reported token counts; missing usage is not zero usage."""
    raw = result.get("usage") if isinstance(result, dict) else None
    if not isinstance(raw, dict):
        return {}
    usage = {key: raw[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
             if type(raw.get(key)) is int and raw[key] >= 0}
    details = raw.get("prompt_tokens_details")
    if isinstance(details, dict) and type(details.get("cached_tokens")) is int and details["cached_tokens"] >= 0:
        usage["prompt_tokens_details"] = {"cached_tokens": details["cached_tokens"]}
    return usage


def _record_request_event(event_type: str, *, correlation_id: str, lane: str,
                          model: Optional[str], task: Optional[str],
                          estimated_tokens: int, **extra: object) -> None:
    """요청 메타데이터만 원장에 기록한다. 본문과 비밀값은 기록하지 않는다."""
    record_event(
        event_type,
        source="scripts/llm_proxy.py",
        actor="llm-proxy",
        correlation_id=correlation_id,
        data={
            "lane": lane,
            "model": model,
            "task": task,
            "estimated_tokens": estimated_tokens,
            **extra,
        },
    )



def _auto_candidates_for_task(providers_state, task_name: str, task_cfg) :
    """providers.yaml의 model_map/models에서 task candidates 자동 생성"""
    candidates: List[Dict] = []
    input_types = ["text"]
    if "vision" in task_name or task_name.endswith("_image"):
        input_types = ["image", "text"]

    for pname, pstate in providers_state.items():
        if not pstate.enabled or pstate.disabled:
            continue
        pcfg = pstate.config
        mm = pcfg.get("model_map", {})
        models = pcfg.get("models", [])
        seen = set()
        for model_id in models:
            if model_id in seen:
                continue
            seen.add(model_id)
            slug = mm.get(model_id, model_id)
            candidates.append({
                "provider": pname,
                "model": slug,
                "input_types": input_types,
            })

    candidates.sort(key=lambda c: providers_state[c["provider"]].priority, reverse=True)
    return candidates


def select_provider(model: Optional[str], task: Optional[str], routing: Dict, providers: Dict[str, ProviderState], input_type: str = "text") -> List[ProviderState]:
    candidates = []
    model_lower = (model or "").lower()

    if task:
        task_cfg = routing.get("tasks", {}).get(task)
        if task_cfg:
            task_provider_name = task_cfg.get("provider")
            if task_provider_name:
                pstate = providers.get(task_provider_name)
                if pstate and pstate.enabled and not pstate.disabled and pstate.keys:
                    candidates.append(pstate)
            task_input_type = task_cfg.get("input_type")
            if task_input_type and task_input_type != "text":
                input_type = task_input_type
            if not candidates:
                for pname, pstate in providers.items():
                    if not pstate.enabled or pstate.disabled or pstate in candidates:
                        continue
                    patterns = pstate.config.get("model_patterns", [])
                    for pat in patterns:
                        if pat.lower() in model_lower:
                            candidates.append(pstate)
                            break

    if not candidates:
        route_key = None
        for key in routing:
            if key in ("default", "tasks"):
                continue
            if key.lower() in model_lower:
                route_key = key
                break
        if route_key:
            route_providers = routing.get(route_key, {}).get("providers", [])
            for pname in route_providers:
                pstate = providers.get(pname)
                if pstate and pstate.enabled and not pstate.disabled and pstate.keys and pstate not in candidates:
                    candidates.append(pstate)

    default_providers = routing.get("default", {}).get("providers", [])
    for pname in default_providers:
        pstate = providers.get(pname)
        if pstate and pstate.enabled and not pstate.disabled and pstate.keys and pstate not in candidates:
            candidates.append(pstate)

    candidates.sort(key=lambda p: p.priority, reverse=True)
    return candidates

