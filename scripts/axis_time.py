#!/usr/bin/env python3
"""axis_time.py — 역엔트로피 시간축 P1: 조사지도 색인 행에 시간 계약 필드를 더한다.

- verified_at : source_sha 가 마지막으로 확인된 시각 (기존 observed_at 재사용)
- revision    : source_sha 앞 12자
- valid_until : kind 별 TTL (코드/앱 30일 · 문서 90일 · 그 밖은 무기한 None)
- superseded_by / next_action : 자리만 (기본 null)
만료는 삭제하지 않는다 — 기본 조회에서만 뺀다(AXIS_TIME_V1=0 롤백).
사용: axis_time.py [--apply]   (없으면 미리보기만)
"""
import datetime, json, os, sys

H = os.path.expanduser("~/.hermes")
IDX = os.path.join(H, "data/auto_asset_index.json")
TTL_DAYS = {"app_html": 30, "core_script": 30, "core_module": 30, "doc": 90, "doc_md": 90}
ENABLED = os.environ.get("AXIS_TIME_V1", "1") != "0"


def _now():
    return datetime.datetime.now().astimezone()


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def enrich_item(it, now):
    sha = it.get("source_sha") or ""
    obs = it.get("observed_at")
    verified = obs if obs and obs != "UNKNOWN" else None
    it["verified_at"] = verified
    it["revision"] = (sha[:12] or None)
    days = TTL_DAYS.get(it.get("kind"))
    if days and verified:
        try:
            base = datetime.datetime.fromisoformat(verified)
            if base.tzinfo is None:
                base = base.replace(tzinfo=now.tzinfo)
            it["valid_until"] = _iso(base + datetime.timedelta(days=days))
        except Exception:
            it["valid_until"] = None
    else:
        it.setdefault("valid_until", None)
    it.setdefault("superseded_by", None)
    it.setdefault("next_action", None)
    return it


def is_expired(it, now=None):
    vu = it.get("valid_until")
    if not vu:
        return False
    now = now or _now()
    try:
        return datetime.datetime.fromisoformat(vu) < now
    except Exception:
        return False


def enrich_file(path=None):
    """JSON 파일 하나를 읽어 시간 필드를 채우고 원자적으로 다시 쓴다. (counts dict 반환)"""
    path = str(path or IDX)
    if not ENABLED:
        return {"skipped": True}
    d = json.load(open(path, encoding="utf-8"))
    items = d.get("items") or []
    now = _now()
    n_valid = n_exp = n_none = 0
    for it in items:
        enrich_item(it, now)
        if it.get("valid_until"):
            if is_expired(it, now):
                n_exp += 1
            else:
                n_valid += 1
        else:
            n_none += 1
    meta = {"schema": "AXIS_TIME_V1", "enriched_at": _iso(now),
            "valid": n_valid, "expired": n_exp, "no_expiry": n_none}
    prev = d.get("axis_time") if isinstance(d.get("axis_time"), dict) else {}
    if (prev.get("schema") == meta["schema"] and prev.get("valid") == n_valid
            and prev.get("expired") == n_exp and prev.get("no_expiry") == n_none
            and prev.get("enriched_at")):
        meta["enriched_at"] = prev["enriched_at"]   # 멱등: 같은 상태면 enriched_at 유지(바이트 동일)
    d["axis_time"] = meta
    tmp = path + ".tmp_axis"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, path)
    return {"items": len(items), "valid": n_valid, "expired": n_exp, "no_expiry": n_none}


def main():
    apply = "--apply" in sys.argv
    if not ENABLED:
        print("AXIS_TIME_V1=0 — no-op"); return 0
    d = json.load(open(IDX, encoding="utf-8"))
    items = d.get("items") or []
    now = _now()
    n_valid = n_exp = n_none = 0
    for it in items:
        enrich_item(it, now)
        if it.get("valid_until"):
            if is_expired(it, now):
                n_exp += 1
            else:
                n_valid += 1
        else:
            n_none += 1
    d["axis_time"] = {"schema": "AXIS_TIME_V1", "enriched_at": _iso(now),
                      "valid": n_valid, "expired": n_exp, "no_expiry": n_none}
    print("items", len(items), "valid", n_valid, "expired", n_exp, "no_expiry", n_none)
    if apply:
        tmp = IDX + ".tmp_axis"
        json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(tmp, IDX)
        print("APPLIED", IDX)
    return 0


if __name__ == "__main__":
    sys.exit(main())
