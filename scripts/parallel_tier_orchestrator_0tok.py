#!/usr/bin/env python3
"""parallel_tier_orchestrator_0tok.py — 0~3단 전 계층 병렬 5대 가속기 (2027-01-02).
포함 기능 (각각 ENV=0으로 1초 되돌리기):
  [1] LOAD_GATE_V1=1       : N100 로컬 작업만 load1 >= 12 -> 1, >= 8 -> 2, else 4 (클라우드 병렬 무제한)
  [2] TIER3_GATE_V1=1      : risk=='high' 또는 1·2단 불일치 시만 3단 승격
  [3] STREAM_NEXT_V1=1     : as_completed 기반 끝나는 즉시 다음 단 전달
  [4] COMPACT_HANDOFF_V1=1 : 핵심 필드(summary/evidence/risk) + 길이 제한 짧은 JSON 전달
  [5] DEDUP_CACHE_V1=1     : sha256(input+version+model) 0단 캐시 재사용
"""
import concurrent.futures, hashlib, json, os, sys, time

CACHE_PATH = "/home/fred9303/.hermes/state/tier_orchestrator_cache.json"

def _env_on(name: str) -> bool:
    """각 가속 스위치 1초 롤백 공통 검사: ENV=0/false/off/no → 끔."""
    return str(os.environ.get(name, "1")).strip().lower() not in ("0", "false", "off", "no", "")


def local_concurrency_limit() -> int:
    if not _env_on("LOAD_GATE_V1"):
        return 4
    l1 = None
    try:
        import load_gate as _lg
        l1 = float(_lg.raw_loads()[0])
    except Exception:
        try:
            l1 = float(os.getloadavg()[0])
        except Exception:
            return 2
    if l1 >= 12.0:
        return 1
    if l1 >= 8.0:
        return 2
    return 4

def should_escalate_tier3(risk: str, t1_ok: bool, t2_ok: bool, agreed: bool) -> bool:
    if not _env_on("TIER3_GATE_V1"):
        return True
    if risk == "high":
        return True
    return (not t1_ok) or (not t2_ok) or (not agreed)

def compact_handoff(summary: str, evidence: str = "", risk: str = "low") -> str:
    if not _env_on("COMPACT_HANDOFF_V1"):
        return json.dumps({"summary": summary, "evidence": evidence, "risk": risk}, ensure_ascii=False)
    return json.dumps({
        "summary": summary[:400],
        "evidence": evidence[:240],
        "risk": risk,
    }, ensure_ascii=False)

def _load_cache() -> dict:
    if not _env_on("DEDUP_CACHE_V1"):
        return {}
    if os.path.exists(CACHE_PATH):
        try:
            return json.load(open(CACHE_PATH, encoding="utf-8"))
        except Exception:
            pass
    return {}

def _save_cache(d: dict) -> None:
    if not _env_on("DEDUP_CACHE_V1"):
        return
    os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
    tmp = CACHE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CACHE_PATH)

def cache_key(text: str, version: str, model: str) -> str:
    return hashlib.sha256(f"{model}|{version}|{text}".encode("utf-8")).hexdigest()[:24]


def stream_next(futs: dict) -> list:
    """[3] STREAM_NEXT_V1: 끝나는 즉시 다음 단 전달(as_completed). ENV=0 이면 입력 순서(옛 동작)."""
    if not _env_on("STREAM_NEXT_V1"):
        concurrent.futures.wait(list(futs))
        return [futs[f] for f in futs]
    return [futs[f] for f in concurrent.futures.as_completed(futs)]

def selftest():
    l1 = os.getloadavg()[0]
    lim = local_concurrency_limit()
    # [2] 3단 절약 비율
    sample = [
        ("low", True, True, True),
        ("low", True, True, True),
        ("low", True, True, True),
        ("medium", True, True, True),
        ("high", True, True, True),
        ("low", True, True, False),
    ]
    esc = sum(1 for s in sample if should_escalate_tier3(*s))
    # [4] 압축 확인
    long_txt = "가" * 1200
    comp = compact_handoff(long_txt, "근거" * 200, "low")
    # [5] 캐시 재사용 테스트
    c = _load_cache()
    k = cache_key("selftest_input", "v1", "sonnet")
    c[k] = {"result": "OK", "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    _save_cache(c)
    hit = _load_cache().get(k) is not None
    # [3] as_completed 스트림 순서 확인
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
        futs = {ex.submit(lambda x: (time.sleep(x), x)[1], d): d for d in (0.05, 0.01, 0.03)}
        order = stream_next(futs)
    print(json.dumps({
        "ok": True,
        "load1": round(l1, 2),
        "local_limit": lim,
        "tier3_escalated": f"{esc}/{len(sample)}",
        "compact_len": len(comp),
        "orig_len": len(long_txt) + 400,
        "cache_hit": hit,
        "stream_order": order,
        "env_on": {k: _env_on(k) for k in ("LOAD_GATE_V1", "TIER3_GATE_V1", "STREAM_NEXT_V1", "COMPACT_HANDOFF_V1", "DEDUP_CACHE_V1")},
    }, ensure_ascii=False))

if __name__ == "__main__":
    selftest()
