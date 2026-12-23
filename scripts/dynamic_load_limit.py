#!/usr/bin/env python3
"""Dynamic load limit centered on base=15.0 using MemAvailable & CPU iowait."""
import os, time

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
    l1 = os.getloadavg()[0]
    print(f"load1={l1:.2f} mem_avail_gb={_mem_avail_gb():.2f} iowait_pct={_iowait_pct():.1f} dynamic_limit={get_load_limit(15.0)}")
