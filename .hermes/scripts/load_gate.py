#!/usr/bin/env python3
"""load_gate.py — 부하 차단 게이트 · 히스테리시스 + D상태 감지 + 지터 (261220 v2 인수인계 1단계).

- 차단: load1 >= 4.0 또는 D(무중단 I/O 대기) 상태 프로세스 >= 3
- 재개: load1 <= 2.5 이고 D 상태 <= 1 일 때만 (히스테리시스)
- 상태는 ~/.hermes/state/load_gate.json 에 남긴다(프로세스 간 공유, 원자 쓰기).
- 허용 시 0~1초 지터를 돌려줘 호출부가 깨우기 시작 시각을 흩뿌린다.

쓰는 법
  import load_gate
  g = load_gate.check()          # {'allowed': bool, 'blocked': bool, 'load1': float,
                                  #  'd_state': int, 'reason': str, 'jitter_s': float, ...}
"""
import json
import os
import random
import time

STATE = os.path.expanduser("~/.hermes/state/load_gate.json")
try:  # 20261221 갈래D: 임계값 정본은 load_thresholds 한 곳
    import load_thresholds as _lt
    LOAD_HIGH, LOAD_LOW, D_HIGH, D_LOW = _lt.WAKE_HIGH, _lt.WAKE_LOW, _lt.D_HIGH, _lt.D_LOW
except Exception:
    _lt = None
    LOAD_HIGH = float(os.environ.get("LOAD_GATE_HIGH", "4.0"))
    LOAD_LOW = float(os.environ.get("LOAD_GATE_LOW", "2.5"))
    D_HIGH = int(os.environ.get("LOAD_GATE_D_HIGH", "3"))
    D_LOW = int(os.environ.get("LOAD_GATE_D_LOW", "1"))


def d_state_count():
    """D 상태(무중단 I/O 대기) 프로세스 수."""
    n = 0
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open("/proc/%s/stat" % pid, "r") as f:
                    s = f.read()
                i = s.rfind(")")
                if i >= 0 and len(s) > i + 2 and s[i + 2] == "D":
                    n += 1
            except Exception:
                continue
    except Exception:
        pass
    return n


def _read_state():
    try:
        with open(STATE, "r") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _write_state(d):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = "%s.tmp.%d" % (STATE, os.getpid())
        with open(tmp, "w") as f:
            json.dump(d, f)
        os.replace(tmp, STATE)
    except Exception:
        pass


def decide(load1, d_count, blocked):
    """순수 판정: 이전 blocked 상태에서 (새 blocked, reason) 반환."""
    if blocked:
        if load1 <= LOAD_LOW and d_count <= D_LOW:
            return False, "resume"
        return True, "hold_blocked"
    if load1 >= LOAD_HIGH or d_count >= D_HIGH:
        return True, "block"
    return False, "ok"


def check(persist=True, load1=None, d_count=None, rng=None):
    """게이트 판정. 반환 dict: allowed, blocked, load1, d_state, reason, jitter_s, updated"""
    if load1 is None or d_count is None:
        try:
            _l = float(os.getloadavg()[0])
        except Exception:
            _l = LOAD_HIGH  # fail-open 금지: 못 읽으면 차단 쪽 (20261221 갈래D)
            if _lt: _lt.log_event("load_gate", "load_read_fail_block", None, "getloadavg 실패")
        if load1 is None:
            load1 = _l
        if d_count is None:
            d_count = d_state_count()
    prev = bool(_read_state().get("blocked"))
    blocked, reason = decide(float(load1), int(d_count), prev)
    if _lt and blocked != prev:  # 발동 기록: 전환만 남긴다
        _lt.log_event("load_gate", "block" if blocked else "resume", round(float(load1),2), reason)
    r = rng or random
    jitter_s = round(r.uniform(0.0, 1.0), 2) if not blocked else 0.0
    out = {
        "allowed": not blocked,
        "blocked": blocked,
        "load1": round(float(load1), 2),
        "d_state": int(d_count),
        "reason": reason,
        "jitter_s": jitter_s,
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    if persist:
        _write_state(out)
    return out


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False))
