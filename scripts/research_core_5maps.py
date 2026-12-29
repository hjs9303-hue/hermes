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


def main():
    return _rcm.main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main() or 0)
