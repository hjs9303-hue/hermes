from . import common
from .common import *

def _classify_response(resp: httpx.Response, candidate: Dict, input_type: str) -> str:
    """
    Classify error response into:
    - request_error: bad request format, stop immediately
    - model_mismatch: model/input type incompatible, try next candidate
    - provider_rejection: provider-specific refusal, try next candidate
    - provider_failure: temporary provider issue, retry same candidate
    - timeout: request timeout, retry same candidate
    """
    text = resp.text.lower()
    status = resp.status_code

    # 429 is handled separately as rate limit
    if status == 429:
        return "rate_limit"

    # 401/403 handled separately as auth error
    if status in (401, 403):
        return "auth_error"

    # Client errors
    if status in (400, 404):
        # Model/input mismatch patterns
        mismatch_keywords = [
            "image", "vision", "multimodal", "unsupported",
            "model not found", "invalid model", "model mismatch",
            "content type", "message format", "does not support",
            "requires available credits", "account balance is too low",
            "paid models", "not found for account", "function '",
            "no longer available", "deprecated", "discontinued",
            "model is no longer free", "free period has ended", "model_not_found",
        ]
        # Request format error patterns (includes model field errors)
        request_error_keywords = [
            "missing required", "invalid parameter", "bad request",
            "validation error", "required field", "invalid json",
            "parse error", "schema validation", "model field is required",
        ]
        # Provider rejection patterns
        rejection_keywords = [
            "policy", "blocked", "prohibited", "not allowed",
            "content policy", "safety", "filtered",
        ]
        
        if any(k in text for k in rejection_keywords):
            return "provider_rejection"
        # A degraded upstream function is a model-health failure, not a
        # malformed caller request, even though its title says Bad Request.
        if "degraded function cannot be invoked" in text:
            return "model_mismatch"
        if any(k in text for k in request_error_keywords):
            return "request_error"
        if any(k in text for k in mismatch_keywords):
            return "model_mismatch"

        # Default for 400/404: treat as model_mismatch when input_type is image
        # and model doesn't support images, otherwise request_error
        if input_type == "image" and "image" not in (candidate.get("input_types") or ["text"]):
            return "model_mismatch"

        return "request_error"

    # Server errors
    if status in (500, 502, 503, 504):
        return "provider_failure"

    # Timeout
    if status == 408:
        return "timeout"

    # Unknown status
    return "provider_failure"


def _candidate_label(provider: str, model: str) -> str:
    """Return an unambiguous provider/model label for diagnostics."""
    # NVIDIA model IDs already contain the provider namespace. Do not render
    # them as ``nvidia/nvidia/...`` in logs and error messages.
    return f"provider={provider} model={model}"


def _validate_result(content: str, task_cfg: Dict = None) -> tuple[bool, str]:
    """
    Minimal technical validation for candidate result:
    - content exists
    - JSON object extractable from assistant message (only for task-specific requests)
    No business field validation here; that belongs to the application layer.
    """
    if not content or not content.strip():
        return False, "empty content"

    # Skip JSON validation for general chat requests (no task configured)
    if not task_cfg:
        return True, "ok"

    # Extract assistant message content from OpenAI-style response
    parsed = None
    try:
        outer = json.loads(content)
        if isinstance(outer, dict):
            choices = outer.get("choices") or []
            if choices:
                msg = choices[0].get("message") or {}
                parsed = msg.get("content")
    except (ValueError, json.JSONDecodeError):
        parsed = None

    if parsed is None:
        parsed = content

    if not parsed or not str(parsed).strip():
        return False, "empty content"

    # Content exists and is non-empty — pass it to the application layer.
    # The app layer (event_extractor) is responsible for JSON parsing and schema validation.
    # Rejecting at the proxy causes unnecessary 503 cascades for valid non-standard formats.
    return True, "ok"


def load_providers() -> Dict:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"providers.yaml not found: {CONFIG_PATH}")
    with open(CONFIG_PATH) as f:
        data = yaml.safe_load(f)
    providers = data.get("providers", {})
    routing = data.get("routing", {})
    global PROXY_POLICY, ADMISSION
    policy_path = HERMES_HOME / "config" / "routing_preference.yaml"
    if policy_path.exists():
        policy = yaml.safe_load(policy_path.read_text()) or {}
        PROXY_POLICY = policy.get("proxy", {})
        # keyring 2026-12-13: fallback.py reads common.PROXY_POLICY at call time.
        # 'global PROXY_POLICY' here only rebinds this module's copy, so the
        # attempt_timeout_seconds / max_attempts / deadline settings never
        # reached fallback and it silently used the 30s default (every
        # youtube_textbook failure was exactly 30s apart). Publish it.
        common.PROXY_POLICY = PROXY_POLICY
        if PROXY_POLICY:
            ADMISSION = RequestAdmission(
                limit=int(PROXY_POLICY.get("max_concurrent", 10)),
                reserved=int(PROXY_POLICY.get("interactive_reserved", 2)),
                max_waiting=int(PROXY_POLICY.get("max_waiting", 100)),
                wait_seconds=float(PROXY_POLICY.get("queue_timeout_seconds", 30)),
                background_token_budget=int(PROXY_POLICY.get("background_token_budget", 60000)),
                interactive_token_budget=int(PROXY_POLICY.get("interactive_token_budget", 160000)),
                lane_token_budgets={
                    str(k): int(v)
                    for k, v in (PROXY_POLICY.get("lane_token_budgets") or {}).items()
                },
            )
            # keyring 2026-12-13: llm_proxy.py imported ADMISSION by value
            # at import time, so the configured limit/wait/token budgets never
            # reached the request path (it kept running on 10 slots / 30s wait).
            common.ADMISSION = ADMISSION
            if "nvidia" in providers:
                # The policy is a preferred bounded order, not a second model
                # catalog. Replacing the catalog here silently removed vision
                # and textbook candidates declared in providers.yaml.
                preferred = list(PROXY_POLICY.get("models") or [])
                declared = list(providers["nvidia"].get("models") or [])
                providers["nvidia"]["models"] = list(dict.fromkeys(preferred + declared))
    log.info("loaded %d providers from %s", len(providers), CONFIG_PATH)
    return providers, routing

def load_env_keys() -> Dict[str, List[str]]:
    result = {}
    if not ENV_PATH.exists():
        log.warning("env file not found: %s", ENV_PATH)
        return result
    with open(ENV_PATH) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if key.startswith("HERMES_") and key.endswith("_KEYS"):
                provider = key.replace("HERMES_", "").replace("_KEYS", "").lower()
                keys = [k.strip() for k in value.split(",") if k.strip()]
                result[provider] = keys
                log.info("loaded %d keys for %s from %s", len(keys), provider, ENV_PATH)
    return result


def load_auth_json_keys() -> Dict[str, List[str]]:
    result = {}
    if not AUTH_JSON.exists():
        log.warning("auth.json not found: %s", AUTH_JSON)
        return result
    try:
        data = json.loads(AUTH_JSON.read_text())
        providers = data.get("providers", {})
        for name, cfg in providers.items():
            token = cfg.get("access_token")
            if token:
                result[name.lower()] = [token]
                log.info("loaded auth.json token for %s", name.lower())
    except Exception as e:
        log.warning("auth.json load failed: %s", e)
    return result

class ProviderState:
    def __init__(self, name: str, config: Dict, keys: List[str]):
        self.name = name
        self.config = config
        self.keys = keys
        self.disabled_keys = set()
        self.enabled = config.get("enabled", True)
        self.disabled = False
        self.disabled_reason = None
        self.disabled_at = None
        self.cooldown_seconds = config.get("cooldown_seconds", 300)
        self.error_count = 0
        self.last_error = None
        self.base_url = config.get("base_url", "").rstrip("/")
        self.api_mode = config.get("api_mode", "openai_chat")
        self.model_map = config.get("model_map", {})
        self.priority = config.get("priority", 0)
        # 모델 단위 회로차단기. 제공자 전체 장애로 확대하지 않는다.
        self.model_cooldown_seconds = float(config.get("model_cooldown_seconds", 60))
        # keyring 2026-12-13: 업스트림 DEGRADED 모델 전용 장기 격리(기본 30분)
        self.degraded_cooldown_seconds = float(config.get("degraded_cooldown_seconds", 1800))
        # 키 단위 회로차단기. 키 하나의 503/429/타임아웃이 모델 전체를 막지 않는다.
        self.key_cooldown_seconds = float(config.get("key_cooldown_seconds", KEY_COOLDOWN_SECONDS))
        self.model_failure_threshold = max(1, int(config.get("model_failure_threshold", 1)))
        self.model_states: Dict[str, Dict] = {}
        self._model_lock = threading.Lock()
        for model in config.get("models", []):
            self.model_states[str(model)] = {
                "failures": 0,
                "successes": 0,
                "cooldown_until": 0.0,
                "last_failure": 0.0,
                "last_error": None,
                "probe_in_flight": False,
            }
        # A controlled service restart must not erase a model quarantine and
        # immediately send traffic back to the backend that just failed.
        for saved in health_store.load_active().values():
            if saved.get("provider") != self.name:
                continue
            model = str(saved.get("model") or "")
            if not model:
                continue
            state = self.model_states.setdefault(model, {
                "failures": 0, "successes": 0, "cooldown_until": 0.0,
                "last_failure": 0.0, "last_error": None, "probe_in_flight": False,
            })
            state.update({
                "failures": int(saved.get("failures", 1) or 1),
                "cooldown_until": float(saved.get("cooldown_until", 0) or 0),
                "last_error": saved.get("last_error"),
            })
        
        # ─── KEY-STATE TRACKING (for health-based routing) ───
        # Tracks per-key statistics for intelligent load balancing
        # Structure: {key_prefix: {"concurrent": int, "last_429": float, "latency_ms": float, "successes": int, "failures": int}}
        self.key_states: Dict[str, Dict] = {}
        self._key_lock = threading.Lock()
        for key in keys:
            prefix = self.key_prefix(key)
            self.key_states[prefix] = {
                "concurrent": 0,
                "last_429": 0.0,
                "last_failure": 0.0,
                "latency_ms": 0.0,
                "successes": 0,
                "failures": 0,
                # 서킷 브레이커: retry_at 전까지 이 키는 선택되지 않는다.
                "retry_at": 0.0,
                "quarantined_at": 0.0,
                "circuit_reason": None,
                "circuit_opens": 0,
            }

    def _build_url(self, path: str) -> str:
        base = self.base_url
        if base.endswith("/v1"):
            return f"{base}/{path.lstrip('/')}"
        return f"{base}/v1/{path.lstrip('/')}"

    def disable(self, reason: str):
        if self.disabled:
            return
        self.disabled = True
        self.disabled_reason = reason
        self.disabled_at = time.time()
        PROVIDER_HEALTH.labels(provider=self.name).set(0)
        log.warning("provider %s disabled: %s", self.name, reason)
        log_change("provider_disabled", f"{self.name}: {reason}")
        # Self-healing: automatically schedule cooldown & probe recovery
        threading.Thread(target=self._auto_enable_after_cooldown_sync, daemon=True).start()

    def _auto_enable_after_cooldown_sync(self):
        time.sleep(self.cooldown_seconds)
        if self.disabled:
            self.enable()
            log.info("provider %s auto-re-enabled after %ds cooldown", self.name, self.cooldown_seconds)

    def enable(self):
        if self.disabled:
            if not self.keys:
                log.warning("provider %s remains disabled: no usable keys", self.name)
                return
            self.disabled = False
            self.disabled_reason = None
            self.disabled_at = None
            PROVIDER_HEALTH.labels(provider=self.name).set(1)
            log.info("provider %s re-enabled", self.name)
            log_change("provider_enabled", self.name)

    def record_error(self, status_code: Optional[int] = None, error: Optional[str] = None):
        self.error_count += 1
        self.last_error = error or f"HTTP {status_code}"
        if self.error_count >= 5 and status_code in (401, 403):
            self.disable(f"5 consecutive {status_code} errors")

    def model_available(self, model: str, *, claim_probe: bool = True) -> bool:
        """모델별 격리 상태를 확인하고, 만료 시 단 하나의 복구 시험만 허용한다.

        후보를 미리 살펴보는 호출은 ``claim_probe=False``를 사용한다. 그 조회가
        복구 시험 권한을 선점하면, 실제 전환 시점에는 같은 후보가 이미 시험 중인
        것처럼 보여 영구적으로 건너뛰어질 수 있다.
        """
        now = time.time()
        with self._model_lock:
            state = self.model_states.setdefault(model, {
                "failures": 0, "successes": 0, "cooldown_until": 0.0,
                "last_failure": 0.0, "last_error": None, "probe_in_flight": False,
            })
            cooldown_until = state.get("cooldown_until", 0.0)
            if cooldown_until <= now:
                if cooldown_until and state.get("probe_in_flight"):
                    return False
                if cooldown_until and claim_probe:
                    state["probe_in_flight"] = True
                MODEL_QUARANTINE.labels(provider=self.name, model=model).set(0)
                return True
            MODEL_QUARANTINE.labels(provider=self.name, model=model).set(1)
            return False

    def record_model_failure(self, model: str, status_code: Optional[int] = None,
                             error: Optional[str] = None) -> None:
        """실패한 모델만 잠시 격리한다. 키·제공자 상태와 독립적으로 관리한다."""
        now = time.time()
        with self._model_lock:
            state = self.model_states.setdefault(model, {
                "failures": 0, "successes": 0, "cooldown_until": 0.0,
                "last_failure": 0.0, "last_error": None, "probe_in_flight": False,
            })
            state["failures"] += 1
            state["last_failure"] = now
            state["last_error"] = error or (f"HTTP {status_code}" if status_code else "unknown failure")
            state["probe_in_flight"] = False
            # 일시적인 네트워크 지연/타임아웃은 즉시 장기 격리하지 않고 임계치를 높이고 짧은 쿨다운을 적용한다.
            is_timeout = bool(error and any(t in str(error).lower() for t in ("read operation timed out", "readtimeout", "connecttimeout", "timed out")))
            # keyring 2026-12-13: 업스트림이 "DEGRADED function cannot be invoked"(HTTP 400)로
            # 답하는 것은 일시 장애가 아니라 그 모델 자체가 꺼진 상태다. 180초 쿨다운으로는
            # 3분마다 같은 400 을 다시 맞고, 그 사이 매 요청이 한 후보씩 버린다.
            # 이런 경우만 길게(기본 1800초) 격리하고, 복구 시험도 그 주기로만 한다.
            err_txt = str(error or "").lower()
            is_degraded = ("degraded function" in err_txt) or ("degraded" in err_txt and "cannot be invoked" in err_txt)
            if is_degraded:
                threshold = 1
                cooldown_sec = float(getattr(self, "degraded_cooldown_seconds", 1800.0))
            elif os.getenv("PROXY_SPLIT_CIRCUIT", "1") != "0" and (
                    is_timeout or status_code in (502, 503, 504)):
                # 261221-NV01: 지연·업스트림 오류는 (provider,model) 3회 실패 시 600초 격리.
                # (기존 timeout 30초 쿨다운은 죽은 모델을 계속 찔러 실패율 80%대였음)
                threshold = 3
                cooldown_sec = 600.0
            else:
                threshold = (self.model_failure_threshold + 1) if is_timeout else self.model_failure_threshold
                cooldown_sec = min(30.0, self.model_cooldown_seconds) if is_timeout else self.model_cooldown_seconds
            if state["failures"] >= threshold:
                state["cooldown_until"] = now + cooldown_sec
                try:
                    health_store.quarantine(
                        self.name, model, cooldown_until=state["cooldown_until"],
                        failures=state["failures"], error=state["last_error"],
                    )
                except Exception as exc:
                    log.warning("health state persistence failed: %s", exc)
                try:
                    shared_health_quarantine(
                        self.name, model, seconds=cooldown_sec,
                        reason=state["last_error"],
                    )
                except Exception as exc:
                    log.warning("shared health state persistence failed: %s", exc)
                MODEL_QUARANTINE.labels(provider=self.name, model=model).set(1)
                log.warning("model quarantined: provider=%s model=%s cooldown=%ss reason=%s",
                            self.name, model, cooldown_sec, state["last_error"])
                log_change("model_quarantined",
                           f"{self.name}/{model}: {state['last_error']}; cooldown={cooldown_sec}s")

    def record_model_success(self, model: str) -> None:
        """정상 응답 또는 복구 시험 성공 시 모델을 즉시 정상화한다."""
        with self._model_lock:
            state = self.model_states.setdefault(model, {
                "failures": 0, "successes": 0, "cooldown_until": 0.0,
                "last_failure": 0.0, "last_error": None, "probe_in_flight": False,
            })
            state["successes"] += 1
            state["failures"] = 0
            state["cooldown_until"] = 0.0
            state["probe_in_flight"] = False
            try:
                health_store.clear(self.name, model)
            except Exception as exc:
                log.warning("health state cleanup failed: %s", exc)
            try:
                shared_health_clear(self.name, model)
            except Exception as exc:
                log.warning("shared health state cleanup failed: %s", exc)
            MODEL_QUARANTINE.labels(provider=self.name, model=model).set(0)

    def quarantined_models(self) -> Dict[str, Dict]:
        """운영자가 원인과 복구 예정 시각을 확인할 수 있는 읽기 전용 상태."""
        now = time.time()
        with self._model_lock:
            return {
                model: {
                    "until": state["cooldown_until"],
                    "remaining_seconds": max(0, int(state["cooldown_until"] - now)),
                    "failures": state["failures"],
                    "last_error": state["last_error"],
                    "probe_in_flight": state["probe_in_flight"],
                }
                for model, state in self.model_states.items()
                if state.get("cooldown_until", 0) > now
            }

    def key_prefix(self, key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()[:12]

    def healthy_key_count(self) -> int:
        return sum(1 for k in self.keys if k not in self.disabled_keys)

    def mark_key_dead(self, key: str):
        prefix = self.key_prefix(key)
        self.disabled_keys.add(key)
        KEY_STATUS.labels(provider=self.name, key_prefix=prefix).set(0)
        log.warning("key disabled for %s: %s", self.name, prefix)
        log_change("key_disabled", f"{self.name}: {prefix}")
        self.keys = [k for k in self.keys if k not in self.disabled_keys]
        if not self.keys:
            self.disable("all keys exhausted")
    
    def update_key_state(self, key: str, success: bool, latency_ms: float, status_code: int):
        """Update per-key state for intelligent routing decisions"""
        prefix = self.key_prefix(key)
        if prefix not in self.key_states:
            self.key_states[prefix] = {"concurrent": 0, "last_429": 0.0, "latency_ms": 0.0, "successes": 0, "failures": 0}
        
        state = self.key_states[prefix]
        
        if status_code == 429:
            state["last_429"] = time.time()
            state["failures"] += 1
        elif success:
            state["successes"] += 1
            state["latency_ms"] = latency_ms
            # 성공한 키는 회로를 닫는다 (반열림 프로브 성공 포함).
            state["retry_at"] = 0.0
            state["quarantined_at"] = 0.0
            state["circuit_reason"] = None
        else:
            state["failures"] += 1
            state["last_failure"] = time.time()
        
        # Update Prometheus gauge
        KEY_STATUS.labels(provider=self.name, key_prefix=prefix).set(1 if success or status_code == 429 else 0)
    
    # Thread-local lock for per-key atomic operations
    _key_lock = threading.Lock() if 'threading' in dir() else None
    
    def acquire_key(self, key: str) -> bool:
        """Acquire a key for concurrent use. Returns True if successful.
        
        Must be called with self._key_lock held for atomicity.
        """
        if self._key_lock is None:
            import threading
            self._key_lock = threading.Lock()
            
        with self._key_lock:
            prefix = self.key_prefix(key)
            state = self.key_states.get(prefix, {"concurrent": 0})
            if state["concurrent"] >= MAX_PER_KEY:  # max_concurrent_per_key
                return False
            state["concurrent"] += 1
            self.key_states[prefix] = state
            return True
    
    def try_acquire_best_key(self) -> tuple:
        """Atomically select and acquire the best available key.
        
        Returns (key, prefix) on success, or (None, None) if no key available.
        This is the atomic version of select_best_key + acquire_key.
        """
        if not self.keys:
            return None, None
        
        if self._key_lock is None:
            import threading
            self._key_lock = threading.Lock()
        
        with self._key_lock:
            now = time.time()
            cooldown_window = 60  # seconds — 429 recovery needs more headroom
            
            candidates = []
            for key in self.keys:
                prefix = self.key_prefix(key)
                state = self.key_states.get(prefix, {"concurrent": 0, "last_429": 0, "latency_ms": 0})
                
                # Skip keys in cooldown or at capacity
                if now < state.get("retry_at", 0):
                    continue
                last_429 = state.get("last_429", 0)
                if now - last_429 < cooldown_window:
                    continue
                if state.get("concurrent", 0) >= MAX_PER_KEY:
                    continue
                
                # Score: prefer low concurrency, good success rate, no recent 429
                failures = state.get("failures", 0)
                successes = state.get("successes", 0)
                total = successes + failures
                success_rate = successes / total if total > 0 else 1.0
                
                # Lower score = better (we'll pick min)
                score = (state.get("concurrent", 0) * 10) + ((1 - success_rate) * 100) + (state.get("latency_ms", 0) / 100)
                # Penalty for keys that have ever hit 429 — prefer cleaner keys
                if last_429 > 0:
                    score += 50
                candidates.append((score, key))
            
            if candidates:
                candidates.sort(key=lambda x: x[0])
                best_key = candidates[0][1]
                prefix = self.key_prefix(best_key)
                state = self.key_states.get(prefix, {"concurrent": 0})
                state["concurrent"] += 1
                self.key_states[prefix] = state
                return best_key, prefix

            # 모든 키가 회로 열림 상태: 반열림 프로브 하나만 허용한다.
            # 같은 순간에 여러 요청이 몰려도 가장 빨리 풀리는 키 1개로만 확인한다.
            probe = []
            for key in self.keys:
                prefix = self.key_prefix(key)
                state = self.key_states.get(prefix, {})
                if int(state.get("concurrent", 0)) >= MAX_PER_KEY:
                    continue
                quarantined_at = float(state.get("quarantined_at", 0.0) or 0.0)
                retry_at = float(state.get("retry_at", 0.0) or 0.0)
                if quarantined_at and now - quarantined_at >= KEY_HALF_OPEN_SECONDS:
                    probe.append((retry_at, key, prefix))
            if probe:
                probe.sort()
                _, best_key, prefix = probe[0]
                state = self.key_states.get(prefix, {"concurrent": 0})
                state["concurrent"] = int(state.get("concurrent", 0)) + 1
                self.key_states[prefix] = state
                log.warning("key circuit half-open probe: provider=%s key=%s", self.name, prefix)
                return best_key, prefix

        return None, None
    
    def release_key(self, key: str):
        """Release a key's concurrent counter. Safe to call even if not acquired."""
        if self._key_lock is None:
            import threading
            self._key_lock = threading.Lock()
        
        with self._key_lock:
            prefix = self.key_prefix(key)
            state = self.key_states.get(prefix, {"concurrent": 0})
            state["concurrent"] = max(0, state["concurrent"] - 1)
            self.key_states[prefix] = state

    def quarantine_key(self, key: str, reason: str = "failure", seconds: float = None) -> float:
        """키 하나의 회로를 연다. 이 키만 `seconds`(기본 60초) 동안 선택에서 빠지고
        나머지 키는 그대로 계속 서비스한다. 반환값은 실제 쿨다운 초."""
        cooldown = float(seconds if seconds is not None else self.key_cooldown_seconds)
        prefix = self.key_prefix(key)
        now = time.time()
        with self._key_lock:
            state = self.key_states.setdefault(prefix, {
                "concurrent": 0, "last_429": 0.0, "last_failure": 0.0,
                "latency_ms": 0.0, "successes": 0, "failures": 0,
                "retry_at": 0.0, "quarantined_at": 0.0,
                "circuit_reason": None, "circuit_opens": 0,
            })
            state["retry_at"] = max(float(state.get("retry_at", 0.0) or 0.0), now + cooldown)
            state["quarantined_at"] = now
            state["circuit_reason"] = reason
            state["circuit_opens"] = int(state.get("circuit_opens", 0)) + 1
            state["failures"] = int(state.get("failures", 0)) + 1
        KEY_STATUS.labels(provider=self.name, key_prefix=prefix).set(0)
        log.warning("key circuit open: provider=%s key=%s cooldown=%ss reason=%s",
                    self.name, prefix, int(cooldown), reason)
        log_change("key_circuit_open", f"{self.name}: {prefix} {int(cooldown)}s {reason}")
        return cooldown

    def clear_key_circuit(self, key: str) -> None:
        """성공한 키의 회로를 닫는다 (반열림 프로브 성공 포함)."""
        prefix = self.key_prefix(key)
        with self._key_lock:
            state = self.key_states.get(prefix)
            if not state:
                return
            state["retry_at"] = 0.0
            state["quarantined_at"] = 0.0
            state["circuit_reason"] = None
        KEY_STATUS.labels(provider=self.name, key_prefix=prefix).set(1)

    def available_key_count(self) -> int:
        """지금 바로 쓸 수 있는 키 수 (회로 열림·동시성 한도 제외)."""
        now = time.time()
        with self._key_lock:
            return sum(
                1 for key in self.keys
                if now >= float(self.key_states.get(self.key_prefix(key), {}).get("retry_at", 0.0) or 0.0)
                and int(self.key_states.get(self.key_prefix(key), {}).get("concurrent", 0)) < MAX_PER_KEY
            )

    def key_circuits(self) -> Dict[str, Dict]:
        """읽기 전용: 열려 있는 키 회로(마스킹된 prefix)와 남은 초."""
        now = time.time()
        with self._key_lock:
            return {
                prefix: {
                    "remaining_seconds": max(0, int(float(state.get("retry_at", 0.0) or 0.0) - now)),
                    "reason": state.get("circuit_reason"),
                    "opens": int(state.get("circuit_opens", 0)),
                }
                for prefix, state in self.key_states.items()
                if float(state.get("retry_at", 0.0) or 0.0) > now
            }

    def select_best_key(self) -> str:
        """Select the healthiest key based on status, concurrency, and recent failures.
        
        Note: This does NOT acquire the key. Use try_acquire_best_key() for atomic selection + acquisition.
        """
        if not self.keys:
            raise ValueError("No keys available")
        
        # Filter out recently rate-limited keys (cooldown)
        now = time.time()
        cooldown_window = 60  # seconds — 429 recovery needs more headroom
        
        candidates = []
        for key in self.keys:
            prefix = self.key_prefix(key)
            state = self.key_states.get(prefix, {"concurrent": 0, "last_429": 0, "latency_ms": 0})
            
            # Skip keys in cooldown or at capacity
            if now < state.get("retry_at", 0) or now - state.get("last_429", 0) < cooldown_window:
                continue
            if state.get("concurrent", 0) >= MAX_PER_KEY:
                continue
            
            # Score: prefer low concurrency, good success rate, low latency
            failures = state.get("failures", 0)
            successes = state.get("successes", 0)
            total = successes + failures
            success_rate = successes / total if total > 0 else 1.0
            
            # Lower score = better (we'll pick min)
            score = (state.get("concurrent", 0) * 10) + ((1 - success_rate) * 100) + (state.get("latency_ms", 0) / 100)
            # Penalty for keys that have ever hit 429 — prefer cleaner keys
            if state.get("last_429", 0) > 0:
                score += 50
            candidates.append((score, key))
        
        if candidates:
            candidates.sort(key=lambda x: x[0])
            return candidates[0][1]
        
        # Fallback to first key if all in cooldown
        return self.keys[0]

def verify_key(provider: ProviderState, key: str) -> bool:
    """Sync version: use httpx.Client to avoid AsyncClient socket leaks."""
    if not provider.base_url:
        return True
    try:
        with httpx.Client(timeout=10) as client:
            headers = {"Authorization": f"Bearer {key}"}
            url = provider._build_url("models")
            resp = client.get(url, headers=headers)
            prefix = provider.key_prefix(key)
            if resp.status_code == 200:
                KEY_STATUS.labels(provider=provider.name, key_prefix=prefix).set(1)
                return True
            elif resp.status_code in (401, 403):
                KEY_STATUS.labels(provider=provider.name, key_prefix=prefix).set(0)
                log.warning("key auth failed for %s: %s (%d)", provider.name, prefix, resp.status_code)
                return False
            return True
    except Exception as e:
        log.debug("key verify exception for %s: %s", provider.name, e)
        return True

def refresh_provider_keys(provider: ProviderState):
    """Sync version: iterate keys with sync httpx.Client."""
    verified = []
    for key in provider.keys:
        if verify_key(provider, key):
            verified.append(key)
    before = len(provider.keys)
    provider.keys = verified
    after = len(verified)
    if after != before:
        log.info("provider %s: keys %d -> %d after auth check", provider.name, before, after)
        log_change("key_refresh", f"{provider.name}: {before}->{after}")
    if after == 0 and before > 0:
        provider.disable("all keys failed auth check")
    return after > 0

