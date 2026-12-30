#!/usr/bin/env python3
"""Aggregate today free LLM usage by provider and model into dashboard/free_llm_summary.json (0-token).
261227-ZERO-TOKEN-ALL-PICKLES: ms 기록이 있는 콜은 avg_ms 도 집계(교체 전 vs 후 속도 실측).
261228-FREE-LLM-HONEST-STATS: circuit_open·provider_circuit_open·error_hash_stop·rpd_exhausted·model_quarantined
  같은 '시도 전 차단(skipped)' 행을 실제 호출 실패와 분리한다 —
  calls = 실제 시도 수, skipped = 시도 전 차단 수, ok_pct = ok / calls, avg_ms = 실제 시도만 평균.
  롤백(1초): FREE_LLM_USAGE_HONEST_V1=0 → 예전처럼 모든 행을 calls·실패로 센다.
  옵션: --write-24h → state/zero_token_24h_report.json 도 같은 기준으로 다시 쓴다(--only-24h 면 일일 요약 생략).
"""
import json, collections, os, sys
from datetime import datetime, timedelta

log_path = "/home/fred9303/.hermes/logs/llm-usage.jsonl"
out_path = "/home/fred9303/.hermes/services/runtime/dashboard/free_llm_summary.json"
report_path = "/home/fred9303/.hermes/state/zero_token_24h_report.json"

# free_llm_helper._call_endpoint 가 실제 호출 전에 돌려주는 error 문자열 — 실패가 아니라 '시도 전 차단'.
SKIP_ERROR_PREFIXES = (
    "circuit_open", "provider_circuit_open", "provider_circuit_half_open",
    "error_hash_stop", "rpd_exhausted", "keyslot_cooldown", "model_quarantined",
    "disabled:", "public_data_only", "unknown_endpoint", "no_model", "missing_key:",
    "heavy_blocked", "FreeOnlyViolation", "recipe_not_found", "no_route",
)

DEAD_PROVIDERS = ("groq", "cerebras", "openrouter")

# 261230-64: 무료 AI 429 우회 라우터(free_ai_429_router) 실배선 — 오늘 로그의 429/한도소진 행을
# 라우터에 먹여 "지금 쓸 무료 레인"을 요약에 함께 싣는다. 읽기 전용·상태파일 쓰기 없음·fail-open.
# 롤백(즉시): FREE_LLM_USAGE_ROUTER_V1=0 → 이 블록 생략, FREE_AI_429_ROUTER_V1=0 → 라우터 자체 off.
ROUTER_MODULE_DIR = "/home/fred9303/.hermes/scripts/codepack_modules/wish4_missing6_ext/missing6"
ROUTER_ENV_KEY = "FREE_LLM_USAGE_ROUTER_V1"
ROUTER_LANE_BY_PROVIDER = {
    "gemini": "lane_gemini_free",
    "cloudflare": "lane_cloudflare_workers_ai",
    "groq": "lane_groq_free",
    "openrouter": "lane_openrouter_free",
}


def router_enabled():
    return os.getenv(ROUTER_ENV_KEY, "1").strip() != "0"


def _load_429_router():
    if ROUTER_MODULE_DIR not in sys.path:
        sys.path.insert(0, ROUTER_MODULE_DIR)
    import free_ai_429_router as _r
    return _r


def build_router_view(rows, now_ts=None):
    """429/한도소진 반례를 라우터에 재생해 다음에 고를 레인을 돌려준다. 실패해도 요약은 계속 쓴다."""
    if not router_enabled():
        return {"enabled": False, "reason": "rollback_env_disabled", "rollback_env": ROUTER_ENV_KEY}
    try:
        r = _load_429_router()
        router = r.FreeAIRouter()
        replay = 0
        for d in rows:
            lane = ROUTER_LANE_BY_PROVIDER.get(_prov_key(d))
            if not lane:
                continue
            err = str(d.get("error") or "")
            code = d.get("status_code") or d.get("http_status")
            is_429 = ("429" in err) or code == 429 or d.get("rate_limited") is True
            quota = ("quota" in err.lower()) or d.get("rpd_exhausted") is True
            if not (is_429 or quota):
                continue
            if d.get("ok") is True and not err:
                router.record_success(lane)
            else:
                router.record_error(lane, 429 if is_429 else 402,
                                    retry_after=d.get("retry_after"),
                                    reason=(err[:120] or "http_429_rate_limit"))
                replay += 1
        decision = router.select_lane(now_ts=now_ts)
        return {"enabled": True, "rollback_env": ROUTER_ENV_KEY, "replayed_429_rows": replay,
                "decision": decision, "lanes": router.to_dict()["lanes"]}
    except Exception as e:  # fail-open
        return {"enabled": False, "reason": "fail_open_error", "error": str(e)[:200],
                "rollback_env": ROUTER_ENV_KEY}


def honest_enabled():
    return os.getenv("FREE_LLM_USAGE_HONEST_V1", "1").strip() != "0"


def row_outcome(d):
    """(attempted, ok) — attempted=False 는 시도 전 차단(skipped). HONEST=0 이면 예전처럼 전부 시도로 센다."""
    err = str(d.get("error") or "")
    if honest_enabled():
        if d.get("skipped") is True:
            return False, False
        for pre in SKIP_ERROR_PREFIXES:
            if err.startswith(pre):
                return False, False
    return True, bool(d.get("ok", True) and not err)


def _avg(vals):
    return int(round(sum(vals) / len(vals))) if vals else None


def _agg(rows, keyfn):
    bucket = collections.defaultdict(lambda: {"rows": 0, "calls": 0, "ok": 0, "skipped": 0, "ms": []})
    for d in rows:
        k = keyfn(d)
        attempted, ok = row_outcome(d)
        s = bucket[k]
        s["rows"] += 1
        if not attempted:
            s["skipped"] += 1
            continue
        s["calls"] += 1
        if ok:
            s["ok"] += 1
        if d.get("ms") is not None:
            try:
                s["ms"].append(float(d.get("ms") or 0))
            except (TypeError, ValueError):
                pass
    out = {}
    for k, v in sorted(bucket.items(), key=lambda kv: (-kv[1]["calls"], -kv[1]["skipped"], str(kv[0]))):
        out[k] = {
            "calls": v["calls"], "ok": v["ok"],
            "ok_pct": round(100 * v["ok"] / v["calls"], 1) if v["calls"] else 0.0,
            "skipped": v["skipped"], "total_rows": v["rows"],
            "avg_ms": _avg(v["ms"]), "ms_samples": len(v["ms"]),
        }
    return out


def _prov_key(d):
    return d.get("provider") or d.get("route") or "unknown"


def _model_key(d):
    return "%s/%s" % (_prov_key(d), d.get("model") or "unknown")


def _read_rows():
    rows = []
    if os.path.exists(log_path):
        with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows


def write_daily():
    today = datetime.now().strftime("%Y-%m-%d")
    rows = [d for d in _read_rows() if str(d.get("ts") or "").startswith(today)]
    providers = _agg(rows, _prov_key)
    models = _agg(rows, _model_key)
    summary = {
        "date": today,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_calls": sum(v["calls"] for v in providers.values()),
        "total_skipped": sum(v["skipped"] for v in providers.values()),
        "total_rows": sum(v["total_rows"] for v in providers.values()),
        "honest_stats": honest_enabled(),
        "providers": dict(list(providers.items())[:12]),
        "models": dict(list(models.items())[:20]),
    }
    summary["router_429"] = build_router_view(rows)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    return summary


def _window(rows):
    prov = _agg(rows, _prov_key)
    return {
        "total_calls": sum(v["calls"] for v in prov.values()),
        "total_skipped": sum(v["skipped"] for v in prov.values()),
        "total_rows": sum(v["total_rows"] for v in prov.values()),
        "providers": prov,
    }


LEGACY_WINDOWS = (
    ("pre24_1226_1500_to_1227_1500", "2026-12-26T15:00:00", "2026-12-27T15:00:00"),
    ("post_clean_1227_1500_to_2059", "2026-12-27T15:00:00", "2026-12-27T21:00:00"),
    ("post_stable_1227_1500_to_2159", "2026-12-27T15:00:00", "2026-12-27T22:00:00"),
    ("post_all_since_1227_1500", "2026-12-27T15:00:00", None),
    ("today_1228", "2026-12-28T00:00:00", None),
)


def build_24h(now=None):
    now = now or datetime.now()
    rows = _read_rows()
    windows = {}
    for name, a, b in LEGACY_WINDOWS:
        rs = [d for d in rows if str(d.get("ts") or "") >= a and (b is None or str(d.get("ts") or "") < b)]
        windows[name] = _window(rs)
    since24 = (now - timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%S")
    rolling = [d for d in rows if str(d.get("ts") or "") >= since24]
    windows["last24_rolling"] = _window(rolling)
    if os.getenv("ARCH_SURGERY_R1", "0") == "1":
        from v02_usage_context import work_identity
        counts = {"JOB": 0, "TICKET": 0, "UNKNOWN": 0, "TICKET_LINEAGE_COMPLETE": 0}
        for row in rolling:
            identity = work_identity(row)
            counts[identity["kind"]] += 1
            if identity.get("lineage_complete"):
                counts["TICKET_LINEAGE_COMPLETE"] += 1
        windows["last24_rolling"]["identity_rows"] = counts
    windows["last24_rolling"]["since"] = since24
    windows["today"] = _window([d for d in rows if str(d.get("ts") or "").startswith(now.strftime("%Y-%m-%d"))])

    def _dead(rs):
        return sum(1 for d in rs if (d.get("provider") in DEAD_PROVIDERS))

    l24 = windows["last24_rolling"]["providers"]

    def _pct(name):
        v = l24.get(name) or {}
        return "%s %d/%d=%.1f%%(시도 전 차단 %d)" % (
            name, v.get("ok", 0), v.get("calls", 0), v.get("ok_pct", 0.0), v.get("skipped", 0))

    report = {
        "ticket": "261227-ZERO-TOKEN-ALL-PICKLES",
        "generated_at": datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z"),
        "aggregation": {
            "version": "honest_v1" if honest_enabled() else "legacy_v0",
            "calls": "실제로 제공자에게 보낸 시도 수",
            "skipped": "시도 전 차단(provider_circuit_open·circuit_open·error_hash_stop·rpd_exhausted·model_quarantined 등)",
            "ok_pct": "ok / calls (skipped 제외)",
            "rollback": "FREE_LLM_USAGE_HONEST_V1=0",
        },
        "windows": windows,
        "dead_provider_calls_after_change": _dead([d for d in rows if str(d.get("ts") or "") >= "2026-12-27T15:00:00"]),
        "dead_provider_calls_since_0114": _dead([d for d in rows if str(d.get("ts") or "") >= "2026-12-28T01:14:00"]),
        "note": (
            "261228 정직 집계: calls=실제 시도, skipped=시도 전 차단(회로 열림·error_hash_stop 등)을 성공률 분모에서 뺐다. "
            "24h(rolling since %s) %s · %s · %s. "
            "원인 메모: ① 21:00~21:56 llm_router roles.fast 에 죽은 프로바이더가 남아 있던 구간 "
            "② 22:00~22:59 stage2_s01_draft.py(study_stage2) 폭주(600여 회)로 회로 개방·쿨다운 실패 "
            "③ 00:56 cloudflare 무료 일일 neuron(10,000) 소진 429 "
            "④ NVIDIA nemotron-3.5-lightning 은 reasoning 토큰이 max_tokens 를 다 먹어 content='' 로 잘림"
            "(실측 finish_reason=length, reasoning_tokens=1200) → reasoning_budget=512 로 수리"
            "(롤백 FREE_LLM_NVIDIA_THINK_BUDGET_V1=0, 마커 reasoning_only_truncated)."
            % (since24, _pct("cloudflare"), _pct("nvidia"), _pct("gemini"))
        ),
    }
    os.makedirs(os.path.dirname(report_path), exist_ok=True)
    tmp = report_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    os.replace(tmp, report_path)
    return report


if __name__ == "__main__":
    if "--write-24h" in sys.argv or "--only-24h" in sys.argv:
        rep = build_24h()
        print(json.dumps({"wrote_24h": report_path, "generated_at": rep["generated_at"],
                          "honest": honest_enabled()}, ensure_ascii=False))
        if "--only-24h" in sys.argv:
            sys.exit(0)
    print(json.dumps(write_daily(), ensure_ascii=False))
