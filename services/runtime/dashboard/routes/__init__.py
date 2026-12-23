"""도메인별 라우터 믹스인 (261212-59 분리)."""


def standardize_api_envelope(data, status_code=200):
    """261219-484 (pickle_2): JSON 응답에 {ok, data, error} 표준 규격을 하위호환으로 덧붙인다.

    - 기존 최상위 키는 하나도 지우거나 바꾸지 않는다(기존 호출부 그대로 동작).
    - ok    : 원본 ok(bool) > success(bool) > status/error/HTTP 상태 순으로 판정한 bool
    - error : 원본 error 값(문자열로 정리), 없으면 null. ok=False 인데 사유가 없으면 기본 문구
    - data  : 원본에 data 가 있으면 그 값, 없으면 원본 최상위 필드 사본(ok/data/error 제외).
              150KB 를 넘는 큰 응답은 사본을 복제하지 않고 주요 필드 요약으로 대신한다.
    """
    if not isinstance(data, dict):
        return data  # dict 가 아닌 응답(리스트 등)은 그대로 — 기존 호출부 보호
    out = dict(data)  # 원본 불변
    if isinstance(out.get("ok"), bool) and "data" in out and "error" in out:
        return out  # 이미 규격 충족(멱등)
    ok = out.get("ok")
    if not isinstance(ok, bool):
        if isinstance(out.get("success"), bool):
            ok = out["success"]
        elif str(out.get("status") or "").lower() in ("error", "fail", "failed"):
            ok = False
        elif out.get("error"):
            ok = False
        else:
            ok = status_code < 400
    err = out.get("error") if "error" in out else None
    if err is not None and not isinstance(err, str):
        err = str(err)[:500]
    if ok and err is not None:
        err = None
    if not ok and not err:
        msg = out.get("message") or out.get("detail") or out.get("msg")
        err = str(msg)[:500] if msg else ("HTTP %d" % status_code if status_code >= 400 else "error")
    if "data" in out and out["data"] is not None:
        payload = out["data"]
    else:
        payload = {k: v for k, v in out.items() if k not in ("ok", "data", "error")}
    # 큰 응답은 사본을 복제해 응답이 두 배가 되지 않게 주요 필드만 요약
    try:
        import json as _j
        probe = _j.dumps(payload, ensure_ascii=False, default=str)
        probe_bytes = len(probe.encode("utf-8"))
        if probe_bytes > 150000:
            compact = {}
            for k, v in payload.items():
                if isinstance(v, (str, int, float, bool)) or v is None:
                    if isinstance(v, str) and len(v) > 300:
                        v = v[:300]
                    compact[k] = v
                elif isinstance(v, list):
                    compact[k] = {"type": "list", "count": len(v)}
                elif isinstance(v, dict):
                    compact[k] = {"type": "dict", "keys": list(v.keys())[:12]}
            compact["_original_bytes"] = probe_bytes
            payload = compact
    except Exception:
        pass
    out["ok"] = ok
    out["data"] = payload
    out["error"] = err
    return out
