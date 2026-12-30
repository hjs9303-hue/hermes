#!/usr/bin/env python3
"""llm_proxy_guard.py — 261227-ABSORB-LLM-PROXY-GUARD.

IDEA_GOLDMINE_261227 #11/#18/#29/#30/#31 을 llm_proxy(:18081)·free_llm_helper 입구에
10~30줄 함수로 흡수한 가드 5종.

  1) ALLOWED_FREE_MODELS 화이트리스트(444) — 미등재/유료 모델은 네트워크 호출 전 FreeOnlyViolation
  2) RPD_EXHAUSTED — 30분 고정 격리 대신 제공사 일일 리셋(UTC 00:00 / KST 09:00 + 2분)에 자동 해제
  3) llm_router.json 5초 mtime 핫리로드 + 120초 응답 캐시 + 402/429 서킷브레이커(OPEN/HALF_OPEN)
  4) Heavy 입구 차단(대상파일 >5 · 아키텍처 키워드) + JSON 코드펜스/괄호 최소 복구
     + error_hash 3회 연속 중단
  5) 1초 롤백: LLM_PROXY_GUARD_V1=0 이면 모든 함수가 no-op (원래 동작 100% 동일)

상태 파일(신규 데몬·타이머 0개):
  ~/.hermes/state/allowed_free_models.json   (444 화이트리스트, 사람이 세운 잠금 설정)
  ~/.hermes/state/rpd_exhausted.json         (RPD_EXHAUSTED → until_ts = 다음 일일 리셋+2분)
  ~/.hermes/state/llm_proxy_guard_cb.json    (402/429 서킷브레이커 OPEN/HALF_OPEN)
  ~/.hermes/state/llm_proxy_error_loop.json  (error_hash 3회 연속 중단)
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from pathlib import Path

FLAG_ENV = "LLM_PROXY_GUARD_V1"
DEFAULT_BLOCKED_PAID = [
    "blockrun", "sambanova", "mistral", "openai", "anthropic", "cohere", "together",
]


# ───────────────────────── 공통 ─────────────────────────
def enabled() -> bool:
    """LLM_PROXY_GUARD_V1=0/false/off/no → 가드 5종 전부 1초 우회."""
    return os.getenv(FLAG_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _state_dir() -> Path:
    return Path(os.environ.get("LLM_PROXY_GUARD_STATE_DIR") or (Path.home() / ".hermes" / "state"))


def _allowed_path() -> Path:
    return Path(os.environ.get("ALLOWED_FREE_MODELS_PATH") or (_state_dir() / "allowed_free_models.json"))


def _cb_path() -> Path:
    return _state_dir() / "llm_proxy_guard_cb.json"


def _rpd_path() -> Path:
    return _state_dir() / "rpd_exhausted.json"


def _error_loop_path() -> Path:
    return _state_dir() / "llm_proxy_error_loop.json"


def _router_path() -> Path:
    return Path(os.environ.get("LLM_PROXY_GUARD_ROUTER_PATH") or (_state_dir() / "llm_router.json"))


def _norm_provider(p) -> str:
    x = str(p or "").strip().lower().replace("_", "-")
    return {"github": "github-models", "githubmodels": "github-models"}.get(x, x)


def _write_json_atomic(path: Path, data) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except Exception:  # noqa: BLE001 — 상태 저장 실패가 호출을 막지 않는다
        pass


_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|gsk_[A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{8,}|AIza[0-9A-Za-z_\-]{10,}"
    r"|nvapi-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,})"
)


def _mask(s) -> str:
    """상태 파일에 남기기 전 비밀값 패턴을 가린다."""
    return _SECRET_RE.sub("***", " ".join(str(s or "").split()))


# ───────────────────────── 1) ALLOWED_FREE_MODELS 화이트리스트 ─────────────────────────
class FreeOnlyViolation(Exception):
    """유료/미등재 모델 호출 시도 — 네트워크 호출 전에 차단."""
    status_code = 403


class HeavyBlocked(Exception):
    """Heavy(대형·아키텍처) 요청 — 무료 일꾼 입구에서 차단."""
    status_code = 409


class HourlyTokenCapExceeded(Exception):
    """1시간 호출자 토큰 상한 초과 — 폭주 차단(429)."""
    status_code = 429


_ALLOWED_LOCK = threading.RLock()
_ALLOWED_CACHE = {"path": None, "mtime": None, "data": None}


def load_allowed(force: bool = False):
    """allowed_free_models.json(444, mtime 캐시). 파일이 없으면 None."""
    path = _allowed_path()
    try:
        st = path.stat()
    except OSError:
        return None
    with _ALLOWED_LOCK:
        if (not force and _ALLOWED_CACHE["path"] == str(path)
                and _ALLOWED_CACHE["mtime"] == st.st_mtime):
            return _ALLOWED_CACHE["data"]
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = None
        except Exception:  # noqa: BLE001
            data = None
        _ALLOWED_CACHE.update(path=str(path), mtime=st.st_mtime, data=data)
        return data


def allowed_models_for(provider: str) -> set:
    data = load_allowed() or {}
    key = _norm_provider(provider)
    out = set()
    for k, v in (data.get("providers") or {}).items():
        if _norm_provider(k) == key and isinstance(v, list):
            out.update(str(m) for m in v)
    return out


def blocked_paid_provider(provider: str) -> bool:
    data = load_allowed() or {}
    blocked = {_norm_provider(x) for x in (data.get("blocked_paid") or [])}
    return _norm_provider(provider) in blocked


def is_model_allowed(provider: str, model: str) -> bool:
    """(provider, model)가 무료 화이트리스트에 있으면 True. 파일 부재 시 fail-open."""
    data = load_allowed()
    if data is None or not enabled():
        return True
    if blocked_paid_provider(provider):
        return False
    m = str(model or "").strip()
    if not m:
        return False
    vals = allowed_models_for(provider)
    if m in vals:
        return True
    if "/" in m:  # provider/model 표기 허용
        head, _, rest = m.partition("/")
        if _norm_provider(head) == _norm_provider(provider) and rest in vals:
            return True
    return False


def is_request_model_allowed(model: str) -> bool:
    """요청 model 문자열(provider 표기 없음)이 어느 무료 제공사 목록에라도 있으면 True."""
    data = load_allowed()
    if data is None or not enabled():
        return True
    m = str(model or "").strip()
    if not m or m.lower() == "auto" or m == "hermes-interactive":
        return True
    blocked = {_norm_provider(x) for x in (data.get("blocked_paid") or [])}
    for k, v in (data.get("providers") or {}).items():
        kk = _norm_provider(k)
        if kk in blocked or not isinstance(v, list):
            continue
        vals = {str(x) for x in v}
        if m in vals:
            return True
        if "/" in m:
            head, _, rest = m.partition("/")
            if _norm_provider(head) == kk and rest in vals:
                return True
    return False


def assert_allowed(provider: str, model: str) -> None:
    """미등재/유료면 FreeOnlyViolation — 반드시 네트워크 호출 전에 부른다."""
    if not enabled():
        return
    if not is_model_allowed(provider, model):
        raise FreeOnlyViolation(
            "model not in ALLOWED_FREE_MODELS: %s/%s" % (_norm_provider(provider), model))


def check_request_model(model: str) -> None:
    """llm_proxy 입구의 요청 model 문자열 검증(미등재면 FreeOnlyViolation)."""
    if not enabled():
        return
    if not is_request_model_allowed(model):
        raise FreeOnlyViolation("model not in ALLOWED_FREE_MODELS: %s" % model)


def write_allowed_file(providers: dict, blocked_paid=None, path=None) -> dict:
    """화이트리스트 파일 생성 + chmod 444 (기존 파일이 444면 먼저 644로 풀고 교체)."""
    p = Path(path) if path else _allowed_path()
    try:
        if p.exists():
            os.chmod(p, 0o644)
    except OSError:
        pass
    data = {
        "schema": "allowed_free_models_v1",
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "policy": "free_only",
        "providers": {str(k): sorted({str(m) for m in (v or []) if str(m).strip()})
                      for k, v in (providers or {}).items()},
        "blocked_paid": list(blocked_paid if blocked_paid is not None else DEFAULT_BLOCKED_PAID),
    }
    _write_json_atomic(p, data)
    try:
        os.chmod(p, 0o444)
    except OSError:
        pass
    try:
        _ALLOWED_CACHE.update(path=str(p), mtime=p.stat().st_mtime, data=data)
    except OSError:
        pass
    return data


# ───────────────────────── 2) RPD_EXHAUSTED → 일일 리셋 자동 해제 ─────────────────────────
_RPD_RE = re.compile(
    r"(rpd_exhausted|\brpd\b|requests?\s*per\s*day|requests/day|per[\s_-]?day"
    r"|daily[\s_-]?(limit|quota|requests?)|일일\s*한도|하루\s*한도)", re.I)
# 261228 SLOT3 LLM_PROXY_RPD_CF_ALLOC_V1: Cloudflare Workers AI 일일 무료 할당 소진 문구
#   "you have used up your daily free allocation of 10,000 neurons" → 일일 리셋(UTC 00:00)까지 잠금.
#   1초 롤백: =0 → 이 문구는 RPD로 보지 않는다(120초 쿨다운·2분마다 재프로브 반복 = 24h reopen 14회).
_RPD_CF_ALLOC_RE = re.compile(r"daily[\s_-]+free[\s_-]+allocation|used\s+up\s+your\s+daily", re.I)
_RPD_LOCK = threading.RLock()
_RPD_CACHE = {"path": None, "mtime": -1.0, "data": {}}
RPD_JITTER_DEFAULT = 120


def detect_rpd(status, detail: str = "") -> bool:
    """HTTP 응답이 '하루 요청 한도(RPD) 소진'을 뜻하면 True."""
    low = str(detail or "")
    _rpd_hit = bool(_RPD_RE.search(low))
    if not _rpd_hit and os.getenv("LLM_PROXY_RPD_CF_ALLOC_V1", "1").strip() != "0":
        _rpd_hit = bool(_RPD_CF_ALLOC_RE.search(low))
    if not _rpd_hit:
        return False
    if status is None:
        return True
    try:
        return int(status) in (400, 402, 403, 429, 503)
    except (TypeError, ValueError):
        return False


def daily_reset_epoch(now=None, jitter=None) -> int:
    """다음 UTC 00:00 (= KST 09:00) + 지터(기본 120초) epoch."""
    now = time.time() if now is None else float(now)
    if jitter is None:
        try:
            jitter = int(os.getenv("RPD_RESET_JITTER_SEC", str(RPD_JITTER_DEFAULT)))
        except (TypeError, ValueError):
            jitter = RPD_JITTER_DEFAULT
    return int((int(now) // 86400 + 1) * 86400 + max(0, int(jitter)))


def _rpd_read() -> dict:
    path = _rpd_path()
    try:
        st = path.stat()
    except OSError:
        return {}
    with _RPD_LOCK:
        if (_RPD_CACHE["path"] == str(path) and _RPD_CACHE["mtime"] == st.st_mtime
                and isinstance(_RPD_CACHE["data"], dict)):
            return _RPD_CACHE["data"]
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except Exception:  # noqa: BLE001
            data = {}
        _RPD_CACHE.update(path=str(path), mtime=st.st_mtime, data=data)
        return data


def _rpd_save(data: dict) -> None:
    path = _rpd_path()
    _write_json_atomic(path, data)
    try:
        _RPD_CACHE.update(path=str(path), mtime=path.stat().st_mtime, data=data)
    except OSError:
        pass


def rpd_lock_until(provider: str, model: str = "", now=None) -> float:
    """RPD_EXHAUSTED 잠금 중이면 해제 epoch, 아니면 0.0 (리셋 시각이 지나면 자동 해제)."""
    if not enabled():
        return 0.0
    now = time.time() if now is None else float(now)
    data = _rpd_read()
    keys = [_norm_provider(provider)]
    if model:
        keys.append("%s::%s" % (_norm_provider(provider), model))
    best = 0.0
    for k in keys:
        rec = data.get(k)
        if not isinstance(rec, dict):
            continue
        try:
            until = float(rec.get("until_ts", 0) or 0)
        except (TypeError, ValueError):
            until = 0.0
        if until > now and until > best:
            best = until
    return best


def rpd_blocked(provider: str, model: str = "", now=None) -> bool:
    return rpd_lock_until(provider, model, now=now) > 0


def record_rpd_exhausted(provider: str, model: str = "", detail: str = "", now=None) -> int:
    """RPD_EXHAUSTED 기록 → until_ts = 다음 일일 리셋(+2분). 반환: until_ts(가드 꺼짐=0)."""
    if not enabled():
        return 0
    key = _norm_provider(provider)
    if not key:
        return 0
    now = time.time() if now is None else float(now)
    until = daily_reset_epoch(now)
    with _RPD_LOCK:
        data = dict(_rpd_read() or {})
        prev = data.get(key) if isinstance(data.get(key), dict) else {}
        try:
            prev_until = float(prev.get("until_ts", 0) or 0)
        except (TypeError, ValueError):
            prev_until = 0.0
        data[key] = {
            "reason": "RPD_EXHAUSTED",
            "until_ts": until,
            "set_at": int(now),
            "strikes": (int(prev.get("strikes", 0) or 0) + 1) if prev_until > now else 1,
            "model": str(model or "")[:80],
            "detail": _mask(detail)[:120],
        }
        _rpd_save(data)
    return int(until)


def rpd_override_until(provider: str, status, detail: str, default_until, model: str = "",
                       now=None) -> float:
    """한도 잠금이 RPD_EXHAUSTED면 30분/6시간 같은 고정값 대신 일일 리셋(+2분)까지."""
    if not enabled():
        return float(default_until or 0)
    if not detect_rpd(status, detail):
        return float(default_until or 0)
    now = time.time() if now is None else float(now)
    until = record_rpd_exhausted(provider, model=model, detail=detail, now=now)
    return float(until) if until else float(default_until or 0)


def reset_rpd(provider: str = "") -> None:
    """테스트·진단용: RPD 잠금을 비운다."""
    if not provider:
        _rpd_save({})
        return
    with _RPD_LOCK:
        data = dict(_rpd_read() or {})
        data.pop(_norm_provider(provider), None)
        _rpd_save(data)


# ───────────────────────── 3) 핫리로드 · 120초 응답 캐시 · 402/429 CB ─────────────────────────
_ROUTER_LOCK = threading.RLock()
_ROUTER_CACHE = {"path": None, "mtime": None, "loaded_at": 0.0, "data": None}
ROUTER_TTL_SEC = 5.0


def router_config(force: bool = False) -> dict:
    """llm_router.json — mtime+5초 TTL 핫리로드 캐시. 깨지면 마지막 정상값 {}."""
    path = _router_path()
    try:
        st = path.stat()
    except OSError:
        return (_ROUTER_CACHE.get("data") or {}) if _ROUTER_CACHE.get("path") == str(path) else {}
    now = time.time()
    with _ROUTER_LOCK:
        if (not force and _ROUTER_CACHE["path"] == str(path) and _ROUTER_CACHE["data"] is not None
                and _ROUTER_CACHE["mtime"] == st.st_mtime
                and now - _ROUTER_CACHE["loaded_at"] < ROUTER_TTL_SEC):
            return _ROUTER_CACHE["data"]
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except Exception:  # noqa: BLE001
            prev = _ROUTER_CACHE.get("data")
            return prev if (_ROUTER_CACHE.get("path") == str(path) and isinstance(prev, dict)) else {}
        _ROUTER_CACHE.update(path=str(path), mtime=st.st_mtime, loaded_at=now, data=data)
        return data


_RESP_CACHE = {}
_RESP_CACHE_MAX = 400
_RESP_CACHE_LOCK = threading.Lock()
RESPONSE_CACHE_TTL_DEFAULT = 120.0


def response_cache_ttl() -> float:
    try:
        return float(os.getenv("LLM_PROXY_GUARD_CACHE_TTL", str(RESPONSE_CACHE_TTL_DEFAULT)))
    except (TypeError, ValueError):
        return RESPONSE_CACHE_TTL_DEFAULT


def response_cache_key(body: dict):
    """temperature==0 비스트림 요청만 해시. 아니면 None."""
    try:
        if not isinstance(body, dict) or body.get("stream"):
            return None
        t = body.get("temperature")
        if not (t == 0 or t == 0.0):
            return None
        core = {k: v for k, v in body.items()
                if k not in ("stream", "stream_options", "user", "metadata")}
        raw = json.dumps(core, ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()
    except Exception:  # noqa: BLE001
        return None


def response_cache_get(key, now=None):
    if not enabled() or not key:
        return None
    now = time.time() if now is None else float(now)
    with _RESP_CACHE_LOCK:
        it = _RESP_CACHE.get(key)
        if not it:
            return None
        ts, content, headers = it
        if now - ts > response_cache_ttl():
            _RESP_CACHE.pop(key, None)
            return None
        return content, dict(headers or {})


def response_cache_put(key, content, headers=None, now=None) -> None:
    if not enabled() or not key:
        return
    now = time.time() if now is None else float(now)
    with _RESP_CACHE_LOCK:
        if len(_RESP_CACHE) >= _RESP_CACHE_MAX:
            old = min(_RESP_CACHE.items(), key=lambda kv: kv[1][0])[0]
            _RESP_CACHE.pop(old, None)
        _RESP_CACHE[key] = (now, content, dict(headers or {}))


def response_cache_clear() -> None:
    with _RESP_CACHE_LOCK:
        _RESP_CACHE.clear()


_CB_LOCK = threading.RLock()
_CB_CACHE = {"path": None, "mtime": -1.0, "data": None}
CB_DEFAULT_402 = 86400.0
CB_DEFAULT_429 = 120.0


def _cb_read() -> dict:
    path = _cb_path()
    try:
        st = path.stat()
    except OSError:
        return {"providers": {}}
    with _CB_LOCK:
        if (_CB_CACHE["path"] == str(path) and _CB_CACHE["mtime"] == st.st_mtime
                and _CB_CACHE["data"] is not None):
            return _CB_CACHE["data"]
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            data = {}
        if not isinstance(data, dict):
            data = {}
        if not isinstance(data.get("providers"), dict):
            data["providers"] = {}
        _CB_CACHE.update(path=str(path), mtime=st.st_mtime, data=data)
        return data


def _cb_save(data: dict) -> None:
    path = _cb_path()
    _write_json_atomic(path, data)
    try:
        _CB_CACHE.update(path=str(path), mtime=path.stat().st_mtime, data=data)
    except OSError:
        pass


def _cb_policy() -> tuple:
    pol = (router_config() or {}).get("policy") or {}

    def _f(k, d):
        try:
            return float(pol.get(k, d))
        except (TypeError, ValueError):
            return float(d)

    return _f("on_402_cooldown_sec", CB_DEFAULT_402), _f("on_429_cooldown_sec", CB_DEFAULT_429)


def cb_state(provider: str, now=None) -> str:
    """CLOSED / OPEN / HALF_OPEN — OPEN 만료 시 자동 HALF_OPEN 전이."""
    if not enabled():
        return "CLOSED"
    key = _norm_provider(provider)
    now = time.time() if now is None else float(now)
    with _CB_LOCK:
        data = _cb_read()
        rec = (data.get("providers") or {}).get(key)
        if not isinstance(rec, dict):
            return "CLOSED"
        st = str(rec.get("state", "CLOSED") or "CLOSED")
        if st == "OPEN" and now >= float(rec.get("until", 0) or 0):
            rec.update({"state": "HALF_OPEN", "half_opened_at": now,
                        "probe_in_flight": False, "successes": 0,
                        "next_probe_at": 0.0})
            data["providers"][key] = rec
            _cb_save(data)
            return "HALF_OPEN"
        return st


def cb_allow(provider: str, now=None) -> bool:
    """CLOSED→True · OPEN→False · HALF_OPEN→프로브 1건만 True."""
    if not enabled():
        return True
    now = time.time() if now is None else float(now)
    st = cb_state(provider, now=now)
    if st == "CLOSED":
        return True
    if st == "OPEN":
        return False
    key = _norm_provider(provider)
    try:
        gap = float(os.getenv("LLM_PROXY_GUARD_CB_PROBE_GAP", "60") or 60)
    except (TypeError, ValueError):
        gap = 60.0
    with _CB_LOCK:
        data = _cb_read()
        rec = data["providers"].get(key) or {}
        claimed = float(rec.get("probe_claimed_at", 0) or 0)
        if rec.get("probe_in_flight") and now - claimed < gap:
            return False
        if now < float(rec.get("next_probe_at", 0) or 0):
            return False
        rec.update({"probe_in_flight": True, "probe_claimed_at": now,
                    "next_probe_at": now + gap})
        data["providers"][key] = rec
        _cb_save(data)
        return True


def cb_blocked(provider: str, now=None) -> bool:
    return not cb_allow(provider, now=now)


def cb_record(provider: str, status=None, ok=None, detail: str = "", now=None) -> str:
    """결과 반영: ok→CLOSED · 402→OPEN 24h · 429→OPEN 120s(RPD면 일일 리셋까지)."""
    if not enabled():
        return "CLOSED"
    key = _norm_provider(provider)
    if not key:
        return "CLOSED"
    now = time.time() if now is None else float(now)
    c402, c429 = _cb_policy()
    with _CB_LOCK:
        data = _cb_read()
        rec = dict((data.get("providers") or {}).get(key) or {})
        st_before = str(rec.get("state", "CLOSED") or "CLOSED")
        if ok is True:
            rec.update({"state": "CLOSED", "until": 0.0, "probe_in_flight": False,
                        "next_probe_at": 0.0, "last_ok_at": int(now),
                        "successes": int(rec.get("successes", 0) or 0) + 1})
            data["providers"][key] = rec
            _cb_save(data)
            return "CLOSED"
        try:
            status_i = int(status) if status is not None else None
        except (TypeError, ValueError):
            status_i = None
        if status_i not in (402, 429):
            return st_before
        if status_i == 402:
            cooldown = c402
        else:
            cooldown = c429
            if detect_rpd(status_i, detail):
                until_rpd = record_rpd_exhausted(provider, detail=detail, now=now)
                if until_rpd:
                    cooldown = max(1.0, float(until_rpd) - now)
        if st_before == "HALF_OPEN":
            rec["reopen_count"] = int(rec.get("reopen_count", 0) or 0) + 1
        rec.update({"state": "OPEN", "until": now + cooldown, "opened_at": int(now),
                    "last_status": status_i, "probe_in_flight": False, "next_probe_at": 0.0,
                    "last_detail": _mask(detail)[:100]})
        data["providers"][key] = rec
        _cb_save(data)
        return "OPEN"


def cb_filter(candidates: list) -> list:
    """후보 목록에서 OPEN(또는 HALF_OPEN 프로브 미획득) 제공사를 뺀다."""
    if not enabled():
        return list(candidates)
    keep = []
    for c in candidates or []:
        p = c.get("provider") if isinstance(c, dict) else ""
        if p and not cb_allow(p):
            continue
        keep.append(c)
    return keep


def cb_reset(provider: str = "") -> None:
    """테스트·진단용: 서킷브레이커 상태를 비운다."""
    if not provider:
        _cb_save({"providers": {}})
        return
    with _CB_LOCK:
        data = _cb_read()
        data.get("providers", {}).pop(_norm_provider(provider), None)
        _cb_save(data)


def cb_status() -> dict:
    """읽기 전용 서킷브레이커 요약(비밀값 0)."""
    if not enabled():
        return {"enabled": False, "cb": {}}
    out = {}
    for k, v in (_cb_read().get("providers") or {}).items():
        if not isinstance(v, dict):
            continue
        out[k] = {"state": cb_state(k), "until": float(v.get("until", 0) or 0),
                  "last_status": v.get("last_status"),
                  "reopen_count": int(v.get("reopen_count", 0) or 0)}
    return {"enabled": True, "cb": out}


# ───────────────────────── 4) Heavy · JSON 복구 · error_hash ─────────────────────────
_HEAVY_KEYWORDS = (
    "아키텍처", "architecture", "재설계", "redesign", "전면 개편", "전면개편",
    "마이그레이션", "migration", "대규모 리팩터", "구조 개편", "구조개편",
    "설계 자문", "설계자문", "아키텍처 자문", "전수 감사", "전사 감사",
)
_HEAVY_COMPLEXITY = ("heavy", "high", "대형", "고난도")
_FILE_KEYS = ("target_files", "files", "changed_files", "file_list", "paths", "affected_files")
HEAVY_FILE_LIMIT = 5


def _meta_layers(payload) -> list:
    meta = payload if isinstance(payload, dict) else {}
    layers = [meta]
    for k in ("ticket", "metadata", "meta", "task_meta", "task"):
        v = meta.get(k)
        if isinstance(v, dict):
            layers.append(v)
    return layers


def classify_heavy(payload, prompt_text: str = "") -> dict:
    """티켓 메타로 light/heavy 0토큰 태깅. 반환 {'tag','reasons','files'}."""
    if not enabled():
        return {"tag": "light", "reasons": [], "files": 0}
    layers = _meta_layers(payload)
    reasons = []
    nfiles = 0
    for m in layers:
        if m.get("heavy") is True or str(m.get("complexity", "")).lower() in _HEAVY_COMPLEXITY:
            reasons.append("complexity=heavy")
        tags = m.get("tags") or m.get("labels")
        if isinstance(tags, (list, tuple)) and any(
                str(t).strip().lower() in ("heavy", "architecture", "아키텍처") for t in tags):
            reasons.append("tag=heavy")
        for k in _FILE_KEYS:
            v = m.get(k)
            if isinstance(v, (list, tuple, set)):
                nfiles = max(nfiles, len(v))
            elif isinstance(v, dict):
                nfiles = max(nfiles, len(v))
    if nfiles > HEAVY_FILE_LIMIT:
        reasons.append("target_files=%d>%d" % (nfiles, HEAVY_FILE_LIMIT))
    texts = []
    for m in layers:
        for k in ("title", "subject", "summary", "task_tag", "goal", "description"):
            v = m.get(k)
            if isinstance(v, str):
                texts.append(v)
        tags = m.get("tags") or m.get("labels")
        if isinstance(tags, (list, tuple)):
            texts.extend(str(t) for t in tags)
    if prompt_text:
        texts.append(str(prompt_text)[:300])
    blob = " ".join(texts).lower()
    for kw in _HEAVY_KEYWORDS:
        if kw.lower() in blob:
            reasons.append("keyword=" + kw)
            break
    reasons = list(dict.fromkeys(reasons))
    return {"tag": "heavy" if reasons else "light", "reasons": reasons, "files": nfiles}


def heavy_gate(payload, prompt_text: str = "") -> dict:
    """heavy 태그면 HeavyBlocked(409). 가드 꺼짐/light면 classify 결과를 그대로 반환."""
    res = classify_heavy(payload, prompt_text=prompt_text)
    if res.get("tag") == "heavy":
        raise HeavyBlocked("heavy_blocked: " + ",".join(res.get("reasons") or []))
    return res


def proxy_request_meta(body, headers=None) -> dict:
    """llm_proxy 요청 body/헤더에서 Heavy 판정용 티켓 메타만 추출한다."""
    meta = {}
    if isinstance(body, dict):
        for k in ("ticket", "metadata", "meta", "task_meta", "target_files", "files",
                  "changed_files", "complexity", "tags", "labels", "title", "summary", "task_tag"):
            if k in body:
                meta[k] = body[k]
        if isinstance(body.get("task"), str) and body["task"].strip():
            meta.setdefault("task_tag", body["task"].strip())
    h = headers or {}

    def _h(name):
        try:
            return h.get(name) or h.get(name.lower()) or ""
        except Exception:  # noqa: BLE001
            return ""

    cplx = _h("x-hermes-complexity")
    if cplx:
        meta["complexity"] = cplx
    tf = str(_h("x-hermes-target-files") or "").strip()
    if tf:
        if tf.isdigit():
            meta["target_files"] = [("hdr-%d" % i) for i in range(int(tf))]
        else:
            meta["target_files"] = [x for x in tf.split(",") if x.strip()]
    tg = str(_h("x-hermes-tags") or "").strip()
    if tg:
        meta["tags"] = [x.strip() for x in tg.split(",") if x.strip()]
    return meta


_TRAILING_COMMA = re.compile(r",\s*([}\]])")


def strip_code_fence(text: str) -> str:
    """마크다운 코드 펜스를 벗긴다(내용 있는 첫 블록)."""
    s = str(text or "").strip().lstrip("\ufeff")
    if "```" in s:
        blocks = re.findall(r"```[a-zA-Z0-9_-]*\s*(.*?)```", s, re.S)
        for b in blocks:
            if "{" in b or "[" in b:
                return b.strip()
        s = s.replace("```", " ")
    return s.strip()


def close_unbalanced_json(s: str) -> str:
    """문자열 밖 괄호 스택을 추적해 닫히지 않은 따옴표·괄호를 보정한다."""
    stack, in_str, quote, esc = [], False, "", False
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
            in_str, quote = True, ch
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in "}]":
            if stack and stack[-1] == ch:
                stack.pop()
    out = s + (quote if in_str else "")
    while stack:
        out += stack.pop()
    return out


def repair_json_text(text: str) -> str:
    """코드펜스 제거 + 괄호/따옴표 닫기 + 꼬리 쉼표 제거의 최소 복구."""
    core = strip_code_fence(text)
    if not core:
        return core
    starts = [i for i, ch in enumerate(core) if ch in "{["]
    base = core[starts[0]:] if starts else core
    try:
        return _TRAILING_COMMA.sub(r"\1", close_unbalanced_json(base).strip())
    except Exception:  # noqa: BLE001
        return base


def parse_json_lenient(text):
    """최소 복구로 json.loads 성공하면 dict/list, 아니면 None."""
    if isinstance(text, (dict, list)):
        return text
    if text is None:
        return None
    raw = str(text).strip()
    try:
        val = json.loads(raw)
        if isinstance(val, (dict, list)):
            return val
    except Exception:  # noqa: BLE001
        pass
    for cand in (strip_code_fence(raw), repair_json_text(raw)):
        if not cand:
            continue
        cand = _TRAILING_COMMA.sub(r"\1", cand).strip()
        try:
            val = json.loads(cand)
            if isinstance(val, (dict, list)):
                return val
        except Exception:  # noqa: BLE001
            pass
        for i, ch in enumerate(cand):
            if ch in "{[":
                seg = _TRAILING_COMMA.sub(r"\1", close_unbalanced_json(cand[i:]).strip())
                try:
                    val = json.loads(seg)
                    if isinstance(val, (dict, list)):
                        return val
                except Exception:  # noqa: BLE001
                    pass
                break
    return None


def repair_response_content(content: str) -> tuple:
    """content가 깨진 JSON(코드펜스·괄호 미닫힘)이면 최소 복구 문자열. 반환 (text, mode)."""
    if not enabled() or not isinstance(content, str) or not content.strip():
        return content, ""
    s = content.strip()
    if "```" not in s and not (s.startswith("{") or s.startswith("[")):
        return content, ""
    try:
        json.loads(s)
        return content, ""  # 이미 정상 JSON
    except Exception:  # noqa: BLE001
        pass
    fixed = parse_json_lenient(s)
    if fixed is None:
        return content, ""
    return json.dumps(fixed, ensure_ascii=False), ("fence" if "```" in content else "brackets")


def repair_response_bytes(raw, media_type: str = "") -> tuple:
    """OpenAI chat 응답 bytes의 choices[0].message.content 깨진 JSON을 최소 복구."""
    if not enabled() or "json" not in str(media_type or ""):
        return raw, ""
    try:
        data = json.loads(raw.decode("utf-8", "ignore") if isinstance(raw, (bytes, bytearray)) else raw)
        choices = data.get("choices") or []
        c0 = choices[0] if choices and isinstance(choices[0], dict) else {}
        msg = c0.get("message") if isinstance(c0.get("message"), dict) else None
        if not isinstance(msg, dict) or not isinstance(msg.get("content"), str):
            return raw, ""
        fixed, mode = repair_response_content(msg["content"])
        if not mode:
            return raw, ""
        msg["content"] = fixed
        return json.dumps(data, ensure_ascii=False).encode("utf-8"), mode
    except Exception:  # noqa: BLE001
        return raw, ""


_ERR_LOCK = threading.RLock()
_ERR_CACHE = {"path": None, "mtime": -1.0, "data": None}
ERR_LOOP_TRIP = 3
ERR_LOOP_WINDOW_SEC = 600.0


def error_hash(text: str) -> str:
    """같은 오류 반복을 잡는 정규화 해시(숫자·타임스탬프 무시)."""
    s = " ".join(str(text or "").split()).lower()
    s = re.sub(r"\d+", "#", s)[:300]
    return hashlib.sha1(s.encode("utf-8", "ignore")).hexdigest()[:12]


def _err_read() -> dict:
    path = _error_loop_path()
    try:
        st = path.stat()
    except OSError:
        return {"callers": {}}
    with _ERR_LOCK:
        if (_ERR_CACHE["path"] == str(path) and _ERR_CACHE["mtime"] == st.st_mtime
                and _ERR_CACHE["data"] is not None):
            return _ERR_CACHE["data"]
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            data = {}
        if not isinstance(data, dict):
            data = {}
        if not isinstance(data.get("callers"), dict):
            data["callers"] = {}
        _ERR_CACHE.update(path=str(path), mtime=st.st_mtime, data=data)
        return data


def _err_save(data: dict) -> None:
    path = _error_loop_path()
    _write_json_atomic(path, data)
    try:
        _ERR_CACHE.update(path=str(path), mtime=path.stat().st_mtime, data=data)
    except OSError:
        pass


def note_error(caller: str, text: str, now=None) -> dict:
    """같은 error_hash 3회 연속이면 tripped=True. 가드 꺼짐=no-op."""
    if not enabled():
        return {"hash": "", "count": 0, "tripped": False}
    caller = str(caller or "unknown")[:80]
    h = error_hash(text)
    now = time.time() if now is None else float(now)
    with _ERR_LOCK:
        data = _err_read()
        callers = data.setdefault("callers", {})
        rec = dict(callers.get(caller) or {})
        if rec.get("hash") == h and now - float(rec.get("last_ts", 0) or 0) <= ERR_LOOP_WINDOW_SEC:
            rec["count"] = int(rec.get("count", 0) or 0) + 1
        else:
            rec = {"hash": h, "count": 1}
        rec["last_ts"] = now
        tripped = rec["count"] >= ERR_LOOP_TRIP
        rec["tripped"] = tripped
        if tripped and not rec.get("tripped_at"):
            rec["tripped_at"] = now
        callers[caller] = rec
        _err_save(data)
        return {"hash": h, "count": rec["count"], "tripped": tripped}


def error_loop_tripped(caller: str, now=None) -> bool:
    """연속 3회 같은 오류로 중단된 상태인지(cooldown 기본 300초 뒤 자동 해제)."""
    if not enabled():
        return False
    caller = str(caller or "unknown")[:80]
    now = time.time() if now is None else float(now)
    try:
        cooldown = float(os.getenv("LLM_PROXY_GUARD_ERR_LOOP_COOLDOWN", "300") or 300)
    except (TypeError, ValueError):
        cooldown = 300.0
    with _ERR_LOCK:
        rec = (_err_read().get("callers") or {}).get(caller)
        if not isinstance(rec, dict) or not rec.get("tripped"):
            return False
        tripped_at = float(rec.get("tripped_at", rec.get("last_ts", 0)) or 0)
        if now - tripped_at > cooldown:
            return False
        if now - float(rec.get("last_ts", 0) or 0) > ERR_LOOP_WINDOW_SEC:
            return False
        return True


def note_success(caller: str) -> None:
    """성공하면 그 호출자의 연속 오류 이력을 지운다."""
    if not enabled():
        return
    caller = str(caller or "unknown")[:80]
    with _ERR_LOCK:
        data = _err_read()
        callers = data.setdefault("callers", {})
        if caller in callers:
            callers.pop(caller, None)
            _err_save(data)


def reset_error_loop(caller: str = "") -> None:
    """테스트·진단용: error_hash 중단 상태를 비운다."""
    if not caller:
        _err_save({"callers": {}})
        return
    with _ERR_LOCK:
        data = _err_read()
        data.setdefault("callers", {}).pop(str(caller)[:80], None)
        _err_save(data)


# ───────────────────────── 6) OpenMeter 1:1 정산 & 1시간 폭주 상한 (261227-IDEA-4) ─────────────────────────
_OPENMETER_LOCK = threading.RLock()
_OPENMETER_SEEN: dict = {}
_OPENMETER_SEEN_MAX = 4096
_HOURLY_LOCK = threading.RLock()


def openmeter_enabled() -> bool:
    """OPENMETER_V1=0 이면 요청ID 1:1 정산·UNKNOWN 표기를 끈다."""
    return enabled() and os.getenv("OPENMETER_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def hourly_guard_enabled() -> bool:
    """HOURLY_TOKEN_GUARD_V1=0 이면 1시간 토큰 폭주 상한을 끈다."""
    return enabled() and os.getenv("HOURLY_TOKEN_GUARD_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _hourly_path() -> Path:
    return _state_dir() / "llm_proxy_hourly_tokens.json"


def _hourly_cap_for_caller(caller: str) -> int:
    c = str(caller or "").strip().lower()
    if "backlog_worker_k5" in c or "muse_4" in c or "muse4" in c:
        raw = os.getenv("LLM_HOURLY_TOKEN_CAP_K5", "18000")
    else:
        raw = os.getenv("LLM_HOURLY_TOKEN_CAP", "100000")
    try:
        return max(1000, int(raw))
    except (TypeError, ValueError):
        return 18000 if ("backlog_worker_k5" in c or "muse_4" in c) else 100000


def _hourly_read() -> dict:
    try:
        data = json.loads(_hourly_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {"callers": {}}
    except Exception:
        return {"callers": {}}


def _hourly_save(data: dict) -> None:
    _write_json_atomic(_hourly_path(), data)


def check_hourly_token_cap(caller: str, now=None) -> dict:
    """최근 3600초 동안 호출자별 토큰 합계가 상한 이상이면 HourlyTokenCapExceeded(429)."""
    if not hourly_guard_enabled():
        return {"allowed": True, "bypassed": True}
    caller_key = str(caller or "UNKNOWN").strip()[:80] or "UNKNOWN"
    cap = _hourly_cap_for_caller(caller_key)
    now_ts = time.time() if now is None else float(now)
    cutoff = now_ts - 3600.0
    with _HOURLY_LOCK:
        data = _hourly_read()
        callers = data.setdefault("callers", {})
        entries = [e for e in (callers.get(caller_key) or [])
                   if isinstance(e, dict) and float(e.get("ts", 0) or 0) > cutoff]
        used = sum(int(e.get("tokens", 0) or 0) for e in entries)
        if used >= cap:
            raise HourlyTokenCapExceeded(
                f"hourly_token_cap_exceeded: caller={caller_key} used={used} cap={cap} window=3600s"
            )
    return {"allowed": True, "caller": caller_key, "used": used, "cap": cap}


def record_hourly_tokens(caller: str, request_id: str, tokens: int, now=None) -> dict:
    """1:1 request_id 중복 제거 후 최근 3600초 호출자 토큰 사용량을 누적한다."""
    if not hourly_guard_enabled():
        return {"recorded": False, "bypassed": True}
    tok = max(0, int(tokens or 0))
    if tok <= 0:
        return {"recorded": False, "tokens": 0}
    caller_key = str(caller or "UNKNOWN").strip()[:80] or "UNKNOWN"
    rid = str(request_id or "").strip()[:80]
    now_ts = time.time() if now is None else float(now)
    cutoff = now_ts - 3600.0
    with _HOURLY_LOCK:
        data = _hourly_read()
        callers = data.setdefault("callers", {})
        entries = [e for e in (callers.get(caller_key) or [])
                   if isinstance(e, dict) and float(e.get("ts", 0) or 0) > cutoff]
        if rid and any(e.get("request_id") == rid for e in entries):
            return {"recorded": False, "duplicate": True, "request_id": rid}
        entries.append({"ts": now_ts, "request_id": rid, "tokens": tok})
        callers[caller_key] = entries[-2000:]
        _hourly_save(data)
        used = sum(int(e.get("tokens", 0) or 0) for e in callers[caller_key])
    return {"recorded": True, "caller": caller_key, "used": used, "tokens": tok}


def openmeter_settle_usage(
    request_id: str,
    caller: str,
    usage,
    *,
    cache_hit: bool = False,
    prompt_chars: int = 0,
    out_chars: int = 0,
    est_enabled: bool = True,
) -> dict:
    """OpenMeter 1:1 요청 정산: 실측0(TRUE_ZERO)·미계측(UNKNOWN)·추정(ESTIMATED)·중복(duplicate)을 구분한다."""
    rid = str(request_id or "").strip()[:80]
    raw_caller = str(caller or "").strip()
    caller_norm = "UNKNOWN" if raw_caller.upper() in ("", "EMPTY_AGENT", "UNKNOWN", "NONE", "NULL") else raw_caller[:80]

    duplicate = False
    if rid:
        with _OPENMETER_LOCK:
            if rid in _OPENMETER_SEEN:
                duplicate = True
            else:
                if len(_OPENMETER_SEEN) >= _OPENMETER_SEEN_MAX:
                    # 오래된 항목 절반 비우기
                    for _old_k in list(_OPENMETER_SEEN.keys())[: _OPENMETER_SEEN_MAX // 2]:
                        _OPENMETER_SEEN.pop(_old_k, None)
                _OPENMETER_SEEN[rid] = time.time()

    u = usage if isinstance(usage, dict) else {}
    if isinstance(u.get("usageMetadata"), dict):
        u = {**u, **u["usageMetadata"]}

    def _int_key(*keys):
        for k in keys:
            if k in u:
                v = u.get(k)
                if type(v) is int and v >= 0:
                    return v, True
                if isinstance(v, str) and v.isdigit():
                    return int(v), True
        return 0, False

    tokens_in, has_in = _int_key("prompt_tokens", "promptTokenCount", "input_tokens")
    tokens_out, has_out = _int_key("completion_tokens", "candidatesTokenCount", "output_tokens")
    has_provider_usage = has_in or has_out

    if cache_hit:
        return {
            "request_id": rid, "caller": caller_norm, "in": 0, "out": 0,
            "usage_state": "TRUE_ZERO", "est": False, "duplicate": duplicate,
        }
    if has_provider_usage and tokens_in == 0 and tokens_out == 0:
        return {
            "request_id": rid, "caller": caller_norm, "in": 0, "out": 0,
            "usage_state": "TRUE_ZERO", "est": False, "duplicate": duplicate,
        }
    if tokens_in > 0 or tokens_out > 0:
        return {
            "request_id": rid, "caller": caller_norm, "in": tokens_in, "out": tokens_out,
            "usage_state": "MEASURED", "est": False, "duplicate": duplicate,
        }
    if est_enabled and (prompt_chars > 0 or out_chars > 0):
        ei = max(1, prompt_chars // 4) if prompt_chars else 0
        eo = max(1, out_chars // 4) if out_chars else 0
        if ei > 0 or eo > 0:
            return {
                "request_id": rid, "caller": caller_norm, "in": ei, "out": eo,
                "usage_state": "ESTIMATED", "est": True, "duplicate": duplicate,
            }
    return {
        "request_id": rid, "caller": caller_norm, "in": 0, "out": 0,
        "usage_state": "UNKNOWN", "tokens_unknown": True, "est": False, "duplicate": duplicate,
    }


def reset_openmeter_state(caller: str = "") -> None:
    """테스트용: OpenMeter 중복 캐시 및 시간당 토큰 창 초기화."""
    with _OPENMETER_LOCK:
        _OPENMETER_SEEN.clear()
    with _HOURLY_LOCK:
        if not caller:
            _hourly_save({"callers": {}})
        else:
            data = _hourly_read()
            data.setdefault("callers", {}).pop(str(caller)[:80], None)
            _hourly_save(data)


# ───────────────────────── 진단 요약(비밀값 0) ─────────────────────────
def guard_status() -> dict:
    """whitelist 파일 상태·RPD 잠금 수·CB 상태·error_loop 수 요약(값에 비밀 없음)."""
    path = _allowed_path()
    try:
        st = path.stat()
        wl = {"exists": True, "mode": oct(st.st_mode & 0o777), "readonly_444": (st.st_mode & 0o777) == 0o444}
        data = load_allowed() or {}
        wl["providers"] = len(data.get("providers") or {})
        wl["blocked_paid"] = len(data.get("blocked_paid") or [])
    except OSError:
        wl = {"exists": False}
    now = time.time()
    rpd = {k: int(float(v.get("until_ts", 0) or 0)) for k, v in _rpd_read().items()
           if isinstance(v, dict) and float(v.get("until_ts", 0) or 0) > now}
    cb = {k: str((v or {}).get("state", "CLOSED"))
          for k, v in ((_cb_read().get("providers") or {}).items())}
    el = {k: int((v or {}).get("count", 0)) for k, v in (_err_read().get("callers") or {}).items()
          if isinstance(v, dict)}
    return {"enabled": enabled(), "whitelist": wl, "rpd_locked": rpd, "cb": cb,
            "error_loop": el, "response_cache": len(_RESP_CACHE)}


if __name__ == "__main__":
    print(json.dumps(guard_status(), ensure_ascii=False, indent=1))
