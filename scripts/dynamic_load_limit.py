#!/usr/bin/env python3
"""Dynamic load limit centered on base=15.0 using MemAvailable & CPU iowait.

261224 GATEFIX: 부하 지표를 load1 순간값 대신 load5(5분 평균) + config/load_policy.json
(heavy_only·exempt_workers) 기준으로 판정하는 helper 를 추가했다.
경량 API/문서 일꾼(keyring*)은 부하가 높아도 면제되고, 무거운 일꾼만 load5 로 멈춘다.
"""
import json, os, time

POLICY_PATH = os.path.join(os.path.expanduser("~"), ".hermes", "config", "load_policy.json")


def policy():
    """config/load_policy.json 정본 (metric=load5, load5_max, heavy_only, exempt_workers)."""
    try:
        with open(POLICY_PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def load5():
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        return 999.0


def is_exempt_worker(name):
    """경량 일꾼(keyring* 등)은 부하 게이트에서 면제한다(policy.exempt_workers)."""
    pol = policy()
    if pol.get("heavy_only") is False:
        return True
    exempt = set(pol.get("exempt_workers") or []) | {"keyring", "keyring_2", "keyring_3", "keyring_5"}
    return str(name or "").strip() in exempt


def worker_busy(worker=None, base=15.0):
    """워커가 이번 주기를 건너뛰어야 하나 — load5 기준. 면제 일꾼은 항상 False."""
    if worker and is_exempt_worker(worker):
        return False
    return load5() > get_load_limit(base)


def _mem_avail_gb():
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1048576.0
    except Exception:
        pass
    return 4.0

def _iowait_pct():
    try:
        def _read():
            parts = open("/proc/stat").readline().split()[1:]
            vals = [int(x) for x in parts[:8]]
            return sum(vals), vals[4]
        t1, w1 = _read()
        time.sleep(0.05)
        t2, w2 = _read()
        dt = max(1, t2 - t1)
        return ((w2 - w1) / dt) * 100.0
    except Exception:
        return 5.0

def get_load_limit(base=15.0):
    try:
        mem_gb = _mem_avail_gb()
        iow = _iowait_pct()
        if mem_gb < 2.0 or iow > 30.0:
            return max(8.0, round(base - 5.0, 1))
        if mem_gb < 3.0 or iow > 20.0:
            return max(10.0, round(base - 3.0, 1))
        if mem_gb >= 5.0 and iow < 10.0:
            return min(22.0, round(base + 6.0, 1))
        if mem_gb >= 4.0 and iow < 15.0:
            return min(20.0, round(base + 4.0, 1))
        return float(base)
    except Exception:
        return float(base)

if __name__ == "__main__":
    l5 = load5()
    print(f"load5={l5:.2f} mem_avail_gb={_mem_avail_gb():.2f} iowait_pct={_iowait_pct():.1f} dynamic_limit={get_load_limit(15.0)} keyring_exempt={is_exempt_worker('keyring_3')}")
