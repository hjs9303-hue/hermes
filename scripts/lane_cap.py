#!/usr/bin/env python3
"""lane_cap.py — 레인(작업자 동시 실행) 상한 · 부하 연동 자동 축소 (261221-49).

261221-49: 레인별 동시 실행 상한을 정하고 load1 구간에 따라 자동 축소한다.
- load1 <= 6   : 전원  (코어 3개 기준 적정 동시성 6)
- 6 < load1 <= 10 : 절반 (6 -> 3)
- load1 > 10   : 0개  (총괄·긴급 prio 0/1 몫만 남긴다)

설계 원칙
- 이 모듈은 순수 판정만 한다(파일 쓰기·프로세스 시작 없음). 호출부(lane_runner.py,
  queue_board.py 선점 게이트)가 결과를 쓴다.
- 선점 입구 LOAD_GATE(261221 muse_4: load1>12 에 prio>1 차단)보다 먼저 걸리므로
  이 게이트가 통과시킨 티켓은 LOAD_GATE 통과 티켓의 부분집합이다.
- 부하가 내려가면 자동으로 다시 늘어난다(구간 표 그대로).

쓰는 법
  import lane_cap
  c = lane_cap.cap(total=10)       # {'load1':.., 'band':'full|half|off', 'cap':6, 'total':10}
  lane_cap.allows(prio, total=10)  # prio 0/1 은 off 구간에서도 통과
"""
import os

try:  # 20261221 갈래D: 임계값 정본 load_thresholds
    import load_thresholds as _lt
    FULL_MAX, HALF_MAX = _lt.LANE_FULL_MAX, _lt.LANE_HALF_MAX
except Exception:
    FULL_MAX = float(os.environ.get("LANE_CAP_FULL_MAX", "6"))
    HALF_MAX = float(os.environ.get("LANE_CAP_HALF_MAX", "10"))
BASE_TOTAL = int(os.environ.get("LANE_CAP_TOTAL", "6"))  # 코어 3개 기준 적정 동시성
MIN_HALF = 1


def _load1(load1=None):
    if load1 is not None:
        return float(load1)
    try:
        return float(os.getloadavg()[1])  # 261224 GATEFIX: load5
    except Exception:
        return HALF_MAX + 1  # fail-open 금지: 못 읽으면 off 구간 (20261221 갈래D)


def band(load1=None):
    """부하 구간: full(<=6) / half(6~10) / off(>10)"""
    l = _load1(load1)
    if l <= FULL_MAX:
        return "full"
    if l <= HALF_MAX:
        return "half"
    return "off"


def cap(total=None, load1=None):
    """지금 켜도 되는 레인 수. total 을 주면 그 안에서 제한한다."""
    l = _load1(load1)
    b = band(l)
    n = int(total) if total is not None else BASE_TOTAL
    n = max(0, n)
    if b == "full":
        c = n
    elif b == "half":
        c = max(MIN_HALF, n // 2) if n else 0
    else:
        c = 0
    return {"load1": round(l, 2), "band": b, "cap": c, "total": n}


def allows(prio, load1=None):
    """이 우선순위 티켓을 지금 선점해도 되나. prio 0/1 은 off 구간에서도 통과."""
    try:
        p = int(prio)
    except Exception:
        p = 2
    if p <= 1:
        return True
    return band(load1) != "off"


def summary(total=None, load1=None):
    c = cap(total=total, load1=load1)
    return "레인상한 %d/%d (부하 %.1f %s)" % (c["cap"], c["total"], c["load1"], c["band"])
