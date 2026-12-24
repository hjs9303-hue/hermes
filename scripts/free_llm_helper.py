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
import json
import pathlib
import time
import urllib.error
import urllib.request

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
}

_LATEST_STATUS = {"total": 0, "ok": 0, "fail": 0}

_ENV_CACHE = {"mtime": 0.0, "data": {}}
_TABLE_CACHE = {"mtime": 0.0, "data": None, "cfg_order": []}
_RECIPE_CACHE = {"mtime": 0.0, "data": None}
_CIRCUIT = {}  # endpoint_id -> epoch seconds until which it is skipped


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


def _call_endpoint(eid: str, messages: list, model: str | None = None, max_tokens: int = 400,
                   timeout: int = DEFAULT_TIMEOUT, public_data: bool = False,
                   force: bool = False, temperature=None) -> dict:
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
    if not force and circuit_open(eid):
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "circuit_open"}
    model = model or (ep.get("models") or [""])[0]
    if not model:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "no_model"}
    key = "" if ep.get("keyless") else _load_env_key(str(ep.get("key_env") or ""))
    if not ep.get("keyless") and not key:
        return {"ok": False, "text": "", "status": None, "ms": 0, "error": "missing_key:" + str(ep.get("key_env") or "")}
    headers = {"Content-Type": "application/json", "User-Agent": "Hermes-Free/1.0"}
    if key and ep.get("kind") != "gemini":
        # Gemini 는 ?key= 쿼리 인증만 받는다(Authorization 헤더 동반 시 401).
        headers["Authorization"] = "Bearer " + key
    for k, v in (ep.get("extra_headers") or {}).items():
        headers[str(k)] = str(v)
    url = _build_url(ep, model, key)
    payload = _payload_for(ep, model, messages, max_tokens, temperature)
    try:
        req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                     headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", errors="ignore").strip()
        ms = int((time.time() - t0) * 1000)
        if not raw:
            _record_circuit(eid, None)
            _bump(False)
            return {"ok": False, "text": "", "status": 200, "ms": ms, "error": "empty_body"}
        data = json.loads(raw)
        text = _extract_text(ep, data)
        if not text:
            # 200이지만 본문이 비면 이 경로는 지금 쓸 수 없는 것으로 본다.
            _bump(False)
            return {"ok": False, "text": "", "status": 200, "ms": ms, "error": "empty_content"}
        _clear_circuit(eid)
        _bump(True)
        return {"ok": True, "text": text, "status": 200, "ms": ms, "error": ""}
    except urllib.error.HTTPError as exc:
        ms = int((time.time() - t0) * 1000)
        try:
            snippet = exc.read()[:120].decode("utf-8", "replace").replace("\n", " ")
        except Exception:
            snippet = ""
        _record_circuit(eid, exc.code)
        _bump(False)
        return {"ok": False, "text": "", "status": exc.code, "ms": ms,
                "error": f"HTTP {exc.code}: {snippet}"}
    except Exception as exc:  # noqa: BLE001 — 헬퍼는 절대 예외를 밖으로 던지지 않는다
        ms = int((time.time() - t0) * 1000)
        _record_circuit(eid, None)
        _bump(False)
        return {"ok": False, "text": "", "status": None, "ms": ms,
                "error": f"{type(exc).__name__}: {str(exc)[:100]}"}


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


_SUMMARY_STEPS = [
    ("cerebras", "gpt-oss-120b"),
    ("github-models", "openai/gpt-4o-mini"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
    ("groq", "openai/gpt-oss-120b"),
]
_SUMMARY_STEPS_PUBLIC = _SUMMARY_STEPS + [("ovhcloud", "Meta-Llama-3_3-70B-Instruct")]

_EXPLAIN_STEPS = [
    ("github-models", "openai/gpt-4o-mini"),
    ("cerebras", "gpt-oss-120b"),
    ("groq", "openai/gpt-oss-120b"),
    ("openrouter", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"),
]


def summarize_3lines(text: str, public_data: bool = False) -> str:
    """핵심 3줄 요약. Cerebras → GitHub Models → OpenRouter → Groq 순서로 자동 우회.

    public_data=True 이면 공개망(OVHcloud)까지 마지막 후보로 쓴다.
    """
    steps = _SUMMARY_STEPS_PUBLIC if public_data else _SUMMARY_STEPS
    messages = [
        {"role": "system", "content": "핵심만 쉬운 한글 3줄로 요약하라."},
        {"role": "user", "content": str(text or "")[:2000]},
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
        {"role": "user", "content": str(text or "")[:1800]},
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
    if "--probe" in _sys.argv:
        for row in probe_free_endpoints():
            print(json.dumps(row, ensure_ascii=False))
    elif "--roles" in _sys.argv:
        for row in list_roles():
            print(json.dumps(row, ensure_ascii=False))
    elif len(_sys.argv) > 2 and _sys.argv[1] == "--role":
        print(call_role(_sys.argv[2], " ".join(_sys.argv[3:]) or "한 줄로 인사해줘."))
    else:
        print("usage: free_llm_helper.py --probe | --roles | --role <역할> <질문>")
