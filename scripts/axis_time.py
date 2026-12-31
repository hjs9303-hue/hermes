#!/usr/bin/env python3
"""axis_time.py — 역엔트로피 시간축 P1: 조사지도 색인 행에 시간 계약 필드를 더한다.

- verified_at : source_sha 가 마지막으로 확인된 시각 (기존 observed_at 재사용)
- event_at    : 항목 발생·수정 시각 (event_at/created_at/ts/mtime 정규화, 없으면 None)
- observed_at : 확인·관측 시각 (기존값 보존, 없으면 현재 시각; UNKNOWN 유지)
- revision    : source_sha 앞 12자
- valid_until : kind 별 TTL (코드/앱 30일 · 문서 90일 · 그 밖은 무기한 None)
- superseded_by / next_action : 자리만 (기본 null)
만료는 삭제하지 않는다 — 기본 조회에서만 뺀다(AXIS_TIME_V1=0 / AXIS_TIME_DUAL_V1=0 롤백).
사용: axis_time.py [--apply]   (없으면 미리보기만)
"""
import datetime, json, os, sys

H = os.path.expanduser("~/.hermes")
IDX = os.path.join(H, "data/auto_asset_index.json")
TTL_DAYS = {"app_html": 30, "core_script": 30, "core_module": 30, "doc": 90, "doc_md": 90}
ENABLED = os.environ.get("AXIS_TIME_V1", "1") != "0"
DUAL_ENABLED = os.environ.get("AXIS_TIME_DUAL_V1", "0").strip() == "1"


def _dual_enabled():
    return os.environ.get("AXIS_TIME_DUAL_V1", "0").strip() == "1"


def _now():
    return datetime.datetime.now().astimezone()


def _iso(dt):
    return dt.isoformat(timespec="seconds")


def _parse_iso(val, tz):
    if val is None or isinstance(val, bool) or val == "" or val == "UNKNOWN":
        return None
    if isinstance(val, (int, float)):
        try:
            return _iso(datetime.datetime.fromtimestamp(val, tz=tz))
        except Exception:
            return None
    if isinstance(val, str):
        s = val.strip()
        if not s or s == "UNKNOWN":
            return None
        if s.endswith(("Z", "z")):
            s = s[:-1] + "+00:00"
        try:
            dt = datetime.datetime.fromisoformat(s)
        except Exception:
            try:
                dt = datetime.datetime.strptime(s, "%Y-%m-%d %H:%M")
            except Exception:
                return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=tz)
        return _iso(dt)
    return None


def _classify_dual_time(ev_iso, obs_iso, tz):
    if obs_iso is None or obs_iso == "UNKNOWN":
        return None, "UNSEPARATED_UNKNOWN_OBS"
    if ev_iso is None:
        return None, "UNSEPARATED_NO_EVENT"
    try:
        ev_dt = datetime.datetime.fromisoformat(ev_iso)
        obs_dt = datetime.datetime.fromisoformat(obs_iso)
        if ev_dt.tzinfo is None:
            ev_dt = ev_dt.replace(tzinfo=tz)
        if obs_dt.tzinfo is None:
            obs_dt = obs_dt.replace(tzinfo=tz)
    except Exception:
        return None, "UNSEPARATED_INVALID"
    lag_sec = int(round((obs_dt - ev_dt).total_seconds()))
    if lag_sec < 0:
        return lag_sec, "CLOCK_SKEW"
    if lag_sec == 0:
        return 0, "UNSEPARATED_SAME_TS"
    return lag_sec, "SEPARATED"


def dual_times(it=None, now=None, event_at=None, observed_at=None):
    """발생시각(event_at)과 확인시각(observed_at)을 분리 반환한다. AXIS_TIME_DUAL_V1=0 이면 단일 observed_at만 반환."""
    now = now or _now()
    tz = now.tzinfo
    if isinstance(it, dict):
        raw_obs = observed_at if observed_at is not None else it.get("observed_at")
        obs_val = "UNKNOWN" if raw_obs == "UNKNOWN" else (_parse_iso(raw_obs, tz) if raw_obs is not None else _iso(now))
        raw_ev = event_at if event_at is not None else (
            it.get("event_at") or it.get("created_at") or it.get("ts") or it.get("mtime")
        )
        ev_val = _parse_iso(raw_ev, tz)
    else:
        obs_val = "UNKNOWN" if observed_at == "UNKNOWN" else (_parse_iso(observed_at, tz) if observed_at is not None else _iso(now))
        ev_val = _parse_iso(event_at, tz)
    if not _dual_enabled():
        return {"observed_at": obs_val}
    lag_sec, sep = _classify_dual_time(ev_val, obs_val, tz)
    return {
        "event_at": ev_val,
        "observed_at": obs_val,
        "observation_lag_sec": lag_sec,
        "time_separation": sep,
    }


def enrich_item(it, now=None):
    now = now or _now()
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
    if _dual_enabled():
        dt = dual_times(it, now)
        it["event_at"] = dt["event_at"]
        if "observed_at" not in it or it.get("observed_at") is None:
            it["observed_at"] = dt["observed_at"]
        it["observation_lag_sec"] = dt["observation_lag_sec"]
        it["time_separation"] = dt["time_separation"]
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
    dual_on = _dual_enabled()
    n_valid = n_exp = n_none = n_ev = n_unsep = n_skew = 0
    for it in items:
        enrich_item(it, now)
        if it.get("event_at"):
            n_ev += 1
        if dual_on:
            sep = it.get("time_separation") or ""
            if sep.startswith("UNSEPARATED"):
                n_unsep += 1
            elif sep == "CLOCK_SKEW":
                n_skew += 1
        if it.get("valid_until"):
            if is_expired(it, now):
                n_exp += 1
            else:
                n_valid += 1
        else:
            n_none += 1
    meta = {"schema": "AXIS_TIME_V1", "enriched_at": _iso(now),
            "valid": n_valid, "expired": n_exp, "no_expiry": n_none}
    if dual_on:
        meta["dual_time"] = True
        meta["with_event_at"] = n_ev
        meta["unseparated"] = n_unsep
        meta["clock_skew"] = n_skew
    prev = d.get("axis_time") if isinstance(d.get("axis_time"), dict) else {}
    if (prev.get("schema") == meta["schema"] and prev.get("valid") == n_valid
            and prev.get("expired") == n_exp and prev.get("no_expiry") == n_none
            and prev.get("dual_time") == meta.get("dual_time")
            and prev.get("with_event_at") == meta.get("with_event_at")
            and prev.get("unseparated") == meta.get("unseparated")
            and prev.get("clock_skew") == meta.get("clock_skew")
            and prev.get("enriched_at")):
        meta["enriched_at"] = prev["enriched_at"]   # 멱등: 같은 상태면 enriched_at 유지(바이트 동일)
    d["axis_time"] = meta
    tmp = path + ".tmp_axis"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False)
    os.replace(tmp, path)
    res = {"items": len(items), "valid": n_valid, "expired": n_exp, "no_expiry": n_none}
    if dual_on:
        res["with_event_at"] = n_ev
        res["unseparated"] = n_unsep
        res["clock_skew"] = n_skew
    return res


def main():
    apply = "--apply" in sys.argv
    if not ENABLED:
        print("AXIS_TIME_V1=0 — no-op"); return 0
    d = json.load(open(IDX, encoding="utf-8"))
    items = d.get("items") or []
    now = _now()
    dual_on = _dual_enabled()
    n_valid = n_exp = n_none = n_ev = n_unsep = n_skew = 0
    for it in items:
        enrich_item(it, now)
        if it.get("event_at"):
            n_ev += 1
        if dual_on:
            sep = it.get("time_separation") or ""
            if sep.startswith("UNSEPARATED"):
                n_unsep += 1
            elif sep == "CLOCK_SKEW":
                n_skew += 1
        if it.get("valid_until"):
            if is_expired(it, now):
                n_exp += 1
            else:
                n_valid += 1
        else:
            n_none += 1
    meta = {"schema": "AXIS_TIME_V1", "enriched_at": _iso(now),
            "valid": n_valid, "expired": n_exp, "no_expiry": n_none}
    if dual_on:
        meta["dual_time"] = True
        meta["with_event_at"] = n_ev
        meta["unseparated"] = n_unsep
        meta["clock_skew"] = n_skew
    d["axis_time"] = meta
    print("items", len(items), "valid", n_valid, "expired", n_exp, "no_expiry", n_none, "with_event_at", n_ev)
    if apply:
        tmp = IDX + ".tmp_axis"
        json.dump(d, open(tmp, "w", encoding="utf-8"), ensure_ascii=False)
        os.replace(tmp, IDX)
        print("APPLIED", IDX)
    return 0


if __name__ == "__main__":
    sys.exit(main())
