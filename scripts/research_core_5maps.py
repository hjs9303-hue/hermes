#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""research_core_5maps.py — 조사코어 5지도 브리지 공용 CLI (261229 pickle_3_coregap3 · 0토큰 · 읽기 전용)

`zr_modules/research_core_maps_v1.py` 를 부르는 얇은 진입점(로직 0).
5지도(five_maps_guard) map1 조사조회·map4 의존성 판정 위에, 미연결 코드팩 `gem_top10`
모듈 4종(collector_freshness_sla · expiry_dday_radar · study_domain_isolation_guard ·
invest_readonly_decimal_guard)을 실사용 배선한다.

사용:
  python3 ~/.hermes/scripts/research_core_5maps.py brief "WIRED"
  python3 ~/.hermes/scripts/research_core_5maps.py freshness
  python3 ~/.hermes/scripts/research_core_5maps.py expiry
  python3 ~/.hermes/scripts/research_core_5maps.py selftest

롤백(1초): RESEARCH_CORE_MAPS_V1=0
"""
import os
import sys

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from zr_modules import research_core_maps_v1 as _rcm  # noqa: E402

# 코드팩 gem_top10 모듈 경로(문서용 상수): codepack_modules/gem_top10/gem_top10_modules/
GEM_TOP10 = os.path.join(_SCRIPTS, "codepack_modules", "gem_top10", "gem_top10_modules")


def _rcm_l6_envelope_on() -> bool:
    """261231 L6-SET2 design 02: brief 결과에 상태4값·관측시각을 붙이는 얇은 봉투.
    기본 OFF — RCM_L6_ENVELOPE_V1=1 일 때만 켜진다(1초 롤백: =0)."""
    return os.environ.get("RCM_L6_ENVELOPE_V1", "0").strip().lower() in ("1", "true", "on", "yes")


def _rcm_l6_status4(payload):
    """기존 brief 결과 → L6 4상태(FOUND/NOT_FOUND/STALE/ERROR)로 정규화(관측)."""
    if payload is None:
        return "ERROR"
    if not isinstance(payload, dict):
        return "ERROR"
    if str(payload.get("freshness") or "").upper() in ("STALE", "EXPIRED"):
        return "STALE"
    ms = str(payload.get("map1_status") or "").upper()
    if ms in ("ERROR", "FAIL", "FAILED"):
        return "ERROR"
    try:
        if payload.get("map1_items") is not None and int(payload.get("map1_items")) > 0:
            return "FOUND"
    except Exception:
        pass
    if ms in ("OK", "FOUND", "EMPTY") or payload.get("freshness"):
        return "NOT_FOUND"
    return "ERROR"


def main():
    a = sys.argv[1:]
    if a and a[0] == "brief" and _rcm_l6_envelope_on():
        import json as _json
        from datetime import datetime as _dt, timedelta as _td, timezone as _tz
        payload = _rcm.brief(" ".join(a[1:]) or "")
        if isinstance(payload, dict):
            payload = dict(payload)
            payload["l6_status4"] = _rcm_l6_status4(payload)
            payload["checked_at"] = _dt.now(_tz(_td(hours=9))).isoformat(timespec="seconds")
            payload["l6_env"] = "RCM_L6_ENVELOPE_V1"
        print(_json.dumps(payload, ensure_ascii=False))
        return 0
    return _rcm.main(a)


if __name__ == "__main__":
    sys.exit(main() or 0)
