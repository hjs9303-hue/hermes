#!/usr/bin/env python3
"""
REQ_ID: ORDER_NEON_ONE_FOR_ALL_26908_261231
BASE_SHA: stats_core.py=7ce14d13 | router_core.py=3ac03690 | control_plane_v1.py=896dfa0e
KIND: OFA_DECISION_ENGINE_V1

N100 단일 0토큰 O(1) 메타 결정 엔진 (ONE-FOR-ALL 26,908).
- 전체 공간: 5대 코어(1..31) × 5지도(1..31) × 4상태(4) × 3축(1..7) = 26,908 조합
- 외부 의존 0, 결정론 100%, O(1) 시간/상수 메모리, 기존 stats_core/router_core import 전용.
- 롤백: OFA_ENGINE_V1=0 또는 ENV=0
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

# 코어 비트마스크 (5비트: 1..31)
CORE_OPS = 1 << 0       # 1: 관제
CORE_ROUTER = 1 << 1    # 2: 라우터
CORE_DATA = 1 << 2      # 4: 데이터
CORE_QUALITY = 1 << 3   # 8: 검사
CORE_APP = 1 << 4       # 16: 앱

# 지도 비트마스크 (5비트: 1..31)
MAP_RESEARCH = 1 << 0   # 1: 조사
MAP_CODE = 1 << 1       # 2: 코드
MAP_CE = 1 << 2         # 4: 반례
MAP_DEP = 1 << 3        # 8: 의존
MAP_OUTCOME = 1 << 4    # 16: 성과

# 축 비트마스크 (3비트: 1..7)
AXIS_TIME = 1 << 0      # 1: 시간
AXIS_SPACE = 1 << 1     # 2: 공간
AXIS_CAUSE = 1 << 2     # 4: 인과

VALID_STATES = ("FOUND", "NOT_FOUND", "STALE", "ERROR")
VALID_VERDICTS = ("ALLOW_FAST", "ALLOW_GUARDED", "NEEDS_APPROVAL", "BLOCK_AUTO")


def _bits_to_names(mask: int, table: Tuple[Tuple[int, str], ...]) -> List[str]:
    return [name for bit, name in table if mask & bit]


_CORE_NAMES = ((CORE_OPS, "관제"), (CORE_ROUTER, "라우터"), (CORE_DATA, "데이터"), (CORE_QUALITY, "검사"), (CORE_APP, "앱"))
_MAP_NAMES = ((MAP_RESEARCH, "조사"), (MAP_CODE, "코드"), (MAP_CE, "반례"), (MAP_DEP, "의존"), (MAP_OUTCOME, "성과"))


def decide(
    cores_mask: int,
    maps_mask: int,
    state: str,
    axes_mask: int,
    side_effect: bool = False,
    model_stats: Optional[Dict[str, Any]] = None,
    *,
    is_completion_report: bool = False,
    is_lock_change: bool = False,
    is_small_1line_edit: bool = False,
) -> Dict[str, Any]:
    """26,908 조합을 O(1)·0토큰·결정론적으로 4개 verdict 중 하나로 분류한다."""
    if os.getenv("OFA_ENGINE_V1", "0") != "1" or os.getenv("ENV") == "0":
        return _res("BLOCK_AUTO", "OFA_DISABLED", 0, 0, "P0_BLOCK",
                    "OFA_ENGINE_V1=0", "OFA 비활성 · 자동 실행 권한 없음")
    # 불변식 0: 불법 공집합 / 범위 초과 / 미지 상태 -> fail-closed BLOCK_AUTO
    if not (isinstance(cores_mask, int) and 1 <= cores_mask <= 31):
        return _res("BLOCK_AUTO", "INV0_INVALID_CORES_MASK", 0, 0, "P0_BLOCK", "ENV=0", "불법 코어 비트마스크 차단")
    if not (isinstance(maps_mask, int) and 1 <= maps_mask <= 31):
        return _res("BLOCK_AUTO", "INV0_INVALID_MAPS_MASK", 0, 0, "P0_BLOCK", "ENV=0", "불법 지도 비트마스크 차단")
    if not (isinstance(axes_mask, int) and 1 <= axes_mask <= 7):
        return _res("BLOCK_AUTO", "INV0_INVALID_AXES_MASK", 0, 0, "P0_BLOCK", "ENV=0", "불법 축 비트마스크 차단")
    if state not in VALID_STATES:
        return _res("BLOCK_AUTO", "INV0_UNKNOWN_STATE_FAIL_CLOSED", 0, 0, "P0_BLOCK", "ENV=0", f"알 수 없는 상태({state}) fail-closed 차단")

    # 불변식 1: ERROR 상태 -> 전면 BLOCK_AUTO (side_effect/조회 불문 자동 차단)
    if state == "ERROR":
        return _res("BLOCK_AUTO", "INV1_ERROR_STATE_BLOCK", 0, 0, "P0_BLOCK", "ENV=0", "ERROR 상태에서 실행/배포 자동 차단")

    # 불변식 2: STALE 상태에서 side_effect=True 또는 앱/관제 변경 -> BLOCK_AUTO
    if state == "STALE":
        if side_effect or (cores_mask & (CORE_APP | CORE_OPS)):
            return _res("BLOCK_AUTO", "INV2_STALE_MUTATION_BLOCK", 0, 0, "P0_BLOCK", "ENV=0", "STALE 데이터 기반 변경/배포 차단")
        return _res("ALLOW_GUARDED", "INV2_STALE_READONLY_WARN", 0, 0, "L2_GUARDED", "ENV=0", "STALE 읽기 전용 경고 동반 허용")

    # 불변식 3: NOT_FOUND 상태 -> 0건 성공 위장 차단 (side_effect 차단, 조회만 보수적 허용)
    if state == "NOT_FOUND":
        if side_effect or is_completion_report:
            return _res("BLOCK_AUTO", "INV3_NOT_FOUND_MUTATION_BLOCK", 0, 0, "P0_BLOCK", "ENV=0", "NOT_FOUND 상태에서 변경/완료 보고 차단")
        return _res("ALLOW_GUARDED", "INV3_NOT_FOUND_INVESTIGATE", 0, MAP_RESEARCH if not (maps_mask & MAP_RESEARCH) else 0,
                    "L2_GUARDED", "ENV=0", "NOT_FOUND 확인 불가 — 조사 보강 후 진행")

    # 이하 state == "FOUND"
    # 불변식 4: 앱 배포/변경인데 검사 코어 누락 -> BLOCK_AUTO
    if (cores_mask & CORE_APP) and not (cores_mask & CORE_QUALITY):
        if side_effect or (axes_mask & AXIS_SPACE):
            return _res("BLOCK_AUTO", "INV4_APP_WITHOUT_QUALITY", CORE_QUALITY, MAP_CE if not (maps_mask & MAP_CE) else 0,
                        "P0_BLOCK", "ENV=0", "앱 변경 시 검사 코어 누락 차단")

    # 불변식 5: 완료 보고인데 성과 지도 누락 -> BLOCK_AUTO
    if is_completion_report and not (maps_mask & MAP_OUTCOME):
        return _res("BLOCK_AUTO", "INV5_DONE_WITHOUT_OUTCOME_MAP", 0, MAP_OUTCOME, "P0_BLOCK", "ENV=0", "성과 지도 없는 완료 보고 차단")

    # 불변식 6: 동시성/락 변경인데 관제+의존 정본 결합 누락 -> BLOCK_AUTO
    if is_lock_change and not ((cores_mask & CORE_OPS) and (maps_mask & MAP_DEP)):
        return _res("BLOCK_AUTO", "INV6_LOCK_WITHOUT_OPS_DEP",
                    CORE_OPS if not (cores_mask & CORE_OPS) else 0,
                    MAP_DEP if not (maps_mask & MAP_DEP) else 0,
                    "P0_BLOCK", "ENV=0", "락 변경 시 관제+의존 결합 누락 차단")

    # 불변식 7: 검사 코어 수행인데 반례 지도 누락 -> BLOCK_AUTO (정본 결합 검사+반례)
    if (cores_mask & CORE_QUALITY) and not (maps_mask & MAP_CE):
        return _res("BLOCK_AUTO", "INV7_QUALITY_WITHOUT_CE_MAP", 0, MAP_CE, "P0_BLOCK", "ENV=0", "검사 수행 시 반례 지도 누락 차단")

    # 불변식 8: 작은 1줄 수정에 5지도 전체(31) 강제 과잉 조회 -> BLOCK_AUTO (역엔트로피 가속)
    if is_small_1line_edit and maps_mask == 31:
        return _res("BLOCK_AUTO", "INV8_OVERQUERY_5MAPS_ON_1LINE", 0, 0, "L1_FAST", "ENV=0", "1줄 수정에 5지도 전체 과잉 조회 차단")

    # 불변식 9: 사람 승인선 (side_effect=True & 관제+앱 동시 또는 4코어 이상 대공사)
    core_pop = cores_mask.bit_count()
    map_pop = maps_mask.bit_count()
    if side_effect or (core_pop >= 4 and (cores_mask & CORE_OPS) and (cores_mask & CORE_APP)):
        return _res("NEEDS_APPROVAL", "INV9_HUMAN_APPROVAL_GATE", 0, 0, "L3_APPROVAL", "ENV=0", "고위험/외부영향 작업 — 사람 승인선 필요")

    # 불변식 10: 라우터 포함인데 성과 지도 누락 -> ALLOW_GUARDED (정본 결합 라우터+성과 경고/폴백)
    if (cores_mask & CORE_ROUTER) and not (maps_mask & MAP_OUTCOME):
        return _res("ALLOW_GUARDED", "INV10_ROUTER_WITHOUT_OUTCOME_FALLBACK", 0, MAP_OUTCOME,
                    "L2_GUARDED", "ENV=0", "라우터 성과 지도 누락 — 정적 폴백 경고 실행")

    # 경량 고속 판정: 1~2코어 & 1~2지도 & 시간/공간 확정 -> ALLOW_FAST
    if core_pop <= 2 and map_pop <= 2 and (axes_mask & (AXIS_TIME | AXIS_SPACE)):
        return _res("ALLOW_FAST", "FAST_PATH_VERIFIED", 0, 0, "L1_FAST", "ENV=0", "경량 0토큰 즉시 실행 허용")

    # 그 외 복합 정상 조합 -> ALLOW_GUARDED
    return _res("ALLOW_GUARDED", "GUARDED_COMPOSITE_EXEC", 0, 0, "L2_GUARDED", "ENV=0", "복합 조합 — 검증/백업 동반 실행")


def _res(
    verdict: str,
    reason_code: str,
    req_cores: int,
    req_maps: int,
    latency_tier: str,
    rollback_mode: str,
    summary_ko: str,
) -> Dict[str, Any]:
    return {
        "verdict": verdict,
        "reason_code": reason_code,
        "required_cores_added": _bits_to_names(req_cores, _CORE_NAMES),
        "required_maps_added": _bits_to_names(req_maps, _MAP_NAMES),
        "max_latency_tier": latency_tier,
        "rollback_mode": rollback_mode,
        "human_summary_ko": summary_ko,
    }


def enumerate_all_26908() -> Dict[str, Any]:
    """26,908 전체 조합을 전수 판정하여 카테고리 분포와 소요 시간(ms)을 반환한다."""
    import time as _t
    t0 = _t.perf_counter()
    counts = {v: 0 for v in VALID_VERDICTS}
    total = 0
    for cm in range(1, 32):
        for mm in range(1, 32):
            for st in VALID_STATES:
                for am in range(1, 8):
                    v = decide(cm, mm, st, am)["verdict"]
                    counts[v] += 1
                    total += 1
    elapsed_ms = round((_t.perf_counter() - t0) * 1000.0, 2)
    return {"total": total, "counts": counts, "elapsed_ms": elapsed_ms}


if __name__ == "__main__":
    import json
    print(json.dumps(enumerate_all_26908(), ensure_ascii=False, indent=2))
