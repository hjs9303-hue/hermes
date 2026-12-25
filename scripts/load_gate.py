#!/usr/bin/env python3
"""load_gate.py — 261221-BN-BAND4 단일 4밴드 부하 모델(NORMAL/HIGH/SURGE/NIGHT_IO) 및 state/load_state.json 정본. 261221-N100-LOADBAND2: 스왑 변화율+MemAvailable 반영, SwapFree 절대값은 쓰지 않음."""
import json
import os
import random
import sys
import time

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

try:
    from kv_state import kv_get as _kv_get, kv_set as _kv_set
except Exception:
    _kv_get = None
    _kv_set = None

STATE = os.path.expanduser("~/.hermes/state/load_gate.json")
LOAD_STATE_PATH = os.path.expanduser("~/.hermes/state/load_state.json")

try:
    import load_thresholds as _lt
    LOAD_HIGH, LOAD_LOW, D_HIGH, D_LOW = _lt.WAKE_HIGH, _lt.WAKE_LOW, _lt.D_HIGH, _lt.D_LOW
except Exception:
    _lt = None
    LOAD_HIGH = float(os.environ.get("LOAD_GATE_HIGH", "6.5"))
    LOAD_LOW = float(os.environ.get("LOAD_GATE_LOW", "5.0"))
    D_HIGH = int(os.environ.get("LOAD_GATE_D_HIGH", "3"))
    D_LOW = int(os.environ.get("LOAD_GATE_D_LOW", "1"))

# 261221-N100-LOADBAND2 임계값(설계: HIGH 6.5/SURGE 10.5, 해제 4.5/6.5)
SWAP_RATE_HIGH = float(os.environ.get("LOAD_GATE_SWAP_RATE_HIGH", "200"))
MEM_AVAILABLE_LOW_MB = float(os.environ.get("LOAD_GATE_MEM_AVAILABLE_LOW_MB", "1500"))
SWAP_PRESSURE_SUSTAIN_S = float(os.environ.get("LOAD_GATE_SWAP_PRESSURE_SUSTAIN_S", "30"))
BAND_HIGH_EXIT = float(os.environ.get("LOAD_GATE_BAND_HIGH_EXIT", "4.5"))
BAND_SURGE_EXIT = float(os.environ.get("LOAD_GATE_BAND_SURGE_EXIT", "6.5"))


def d_state_count():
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


def read_iowait_pct():
    try:
        with open("/proc/stat", "r") as f:
            parts = f.readline().split()[1:]
        vals = [int(x) for x in parts[:8]]
        tot = sum(vals)
        return round((vals[4] / tot) * 100.0, 2) if tot > 0 and len(vals) > 4 else 0.0
    except Exception:
        return 0.0


def read_mem_available_mb():
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except Exception:
        pass
    return None


def read_swap_total_pages():
    vals = {}
    try:
        with open("/proc/vmstat", "r") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 2 and parts[0] in ("pswpin", "pswpout"):
                    vals[parts[0]] = int(parts[1])
        if len(vals) == 2:
            return vals["pswpin"] + vals["pswpout"]
    except Exception:
        pass
    return None


def _is_night_io_window(hhmm=None):
    if hhmm is None:
        hhmm = time.strftime("%H:%M")
    return ("01:55" <= hhmm <= "04:10")


def _is_valid_load_payload(d):
    return isinstance(d, dict) and bool(d) and "band" in d and "blocked" in d


def _atomic_write(path, d):
    if not _is_valid_load_payload(d):
        sys.stderr.write(f"[load_gate] empty_or_invalid_payload_blocked: {path}\n")
        return False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "%s.tmp.%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception as exc:
        sys.stderr.write(f"[load_gate] write_failed({path}): {exc}\n")
        return False


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _read_state_compat(kv_key, json_path):
    if _kv_get is not None:
        try:
            val = _kv_get(kv_key, default=None, fallback_json_path=json_path)
            if isinstance(val, dict):
                return val
        except Exception as exc:
            sys.stderr.write(f"[load_gate] kv_get_failed({kv_key}): {exc}\n")
    return _read_json(json_path)


def _write_state_compat(kv_key, json_path, payload):
    if not _is_valid_load_payload(payload):
        sys.stderr.write(f"[load_gate] empty_or_invalid_payload_blocked: {kv_key}\n")
        return False
    kv_ok = False
    if _kv_set is not None:
        try:
            kv_ok = bool(_kv_set(kv_key, payload))
        except Exception as exc:
            sys.stderr.write(f"[load_gate] kv_set_failed({kv_key}): {exc}\n")
    json_ok = _atomic_write(json_path, payload)
    return kv_ok or json_ok


def decide(load1, d_count, blocked):
    if blocked:
        if load1 <= LOAD_LOW and d_count <= D_LOW:
            return False, "resume"
        return True, "hold_blocked"
    if load1 >= LOAD_HIGH or d_count >= D_HIGH:
        return True, "block"
    return False, "ok"


def decide_band(load1, d_count, iowait_pct=0.0, prev_band="NORMAL", hhmm=None, swap_rate_per_s=0.0, mem_available_mb=None, swap_sustained_s=None):
    # SwapFree 절대값은 냉각 페이지 때문에 영구 SURGE 고착을 일으켜 쓰지 않는다.
    # SURGE 메모리 조건은 스왑 스래싱 속도 AND 가용 RAM 부족이 함께일 때만이다.
    mem_low = mem_available_mb is not None and float(mem_available_mb) < MEM_AVAILABLE_LOW_MB
    swap_high = float(swap_rate_per_s or 0.0) > SWAP_RATE_HIGH
    pressure = mem_low and swap_high
    _nio_hit = (d_count >= 2) if os.environ.get('LOAD_GATE_RELAX_V1', '1') == '0' else ((d_count >= 4) or (d_count >= 2 and load1 >= LOAD_HIGH))  # 261225 LEGACY-RELIC: 정본
    if _is_night_io_window(hhmm) and _nio_hit:
        return "NIGHT_IO", True, "night_io_window"
    if (load1 >= 10.5 or d_count >= 5) if os.environ.get('LOAD_GATE_RELAX_V1', '1') == '0' else (load1 >= 15.0 or d_count >= 6):
        return "SURGE", True, "surge_threshold"
    if pressure and (swap_sustained_s is None or float(swap_sustained_s) >= SWAP_PRESSURE_SUSTAIN_S):
        return "SURGE", True, "memory_swap_pressure"
    if prev_band == "SURGE" and not (load1 <= BAND_SURGE_EXIT and d_count <= 3 and not pressure):
        return "SURGE", True, "surge_hysteresis"
    if pressure:
        return "HIGH", False, "memory_swap_pressure_pending"
    if mem_low:
        return "HIGH", False, "mem_available_low"
    if swap_high:
        return "HIGH", False, "swap_rate_high"
    if load1 >= LOAD_HIGH or iowait_pct >= 25.0 or d_count >= D_HIGH:
        return "HIGH", False, "high_band"
    if prev_band == "HIGH" and not (load1 <= BAND_HIGH_EXIT and iowait_pct < 18.0 and d_count <= D_LOW):
        return "HIGH", False, "high_hysteresis"
    return "NORMAL", False, "ok"


def check(persist=True, load1=None, d_count=None, rng=None, iowait_pct=None, hhmm=None, swap_rate_per_s=None, mem_available_mb=None, swap_pressure_since=None, now_ts=None):
    load_metric = "load5"  # 261224 GATEFIX: load1 순간값 대신 policy(load5) 기준
    if load1 is None or d_count is None:
        try:
            _vals = os.getloadavg()
            try:
                _pol = json.loads(open(os.path.expanduser("~/.hermes/config/load_policy.json"), encoding="utf-8").read())
            except Exception:
                _pol = {}
            load_metric = str((_pol or {}).get("metric") or "load5")
            _l = float(_vals[1] if load_metric == "load5" else _vals[0])
        except Exception:
            _l = 10.5
            if _lt:
                _lt.log_event("load_gate", "load_read_fail_block", None, "getloadavg 실패")
        if load1 is None:
            load1 = _l
        if d_count is None:
            d_count = d_state_count()
    if iowait_pct is None:
        iowait_pct = read_iowait_pct()

    now_ts = float(now_ts) if now_ts is not None else time.time()
    prev_ls = _read_state_compat("load:state", LOAD_STATE_PATH)
    prev_band = str(prev_ls.get("band") or "NORMAL")
    prev_blocked = bool(_read_state_compat("load:gate", STATE).get("blocked"))
    if mem_available_mb is None:
        mem_available_mb = read_mem_available_mb()
    swap_total = read_swap_total_pages()
    sample_total, sample_ts = swap_total, now_ts
    if swap_rate_per_s is None:
        swap_rate_per_s = 0.0
        try:
            dt = now_ts - float(prev_ls.get("swap_sample_ts"))
            delta = int(swap_total) - int(prev_ls.get("swap_total_pages"))
        except Exception:
            dt, delta = 0.0, -1
        if swap_total is not None and 1.0 <= dt <= 600.0 and delta >= 0:
            swap_rate_per_s = delta / dt
        elif swap_total is not None and 0.0 <= dt < 1.0 and delta >= 0 and prev_ls.get("swap_rate_per_s") is not None:
            swap_rate_per_s = float(prev_ls.get("swap_rate_per_s") or 0.0)
            sample_total, sample_ts = prev_ls.get("swap_total_pages"), float(prev_ls.get("swap_sample_ts"))
    band_v2 = os.environ.get("LOAD_BAND_V2", "1") != "0"
    pressure = bool(band_v2 and mem_available_mb is not None and float(mem_available_mb) < MEM_AVAILABLE_LOW_MB and float(swap_rate_per_s or 0.0) > SWAP_RATE_HIGH)
    if pressure:
        if swap_pressure_since is None:
            try:
                prev_since = float(prev_ls.get("swap_pressure_since"))
            except Exception:
                prev_since = None
            swap_pressure_since = prev_since if (prev_since is not None and 0.0 <= now_ts - prev_since <= 3600.0) else now_ts
        sustained_s = max(0.0, now_ts - float(swap_pressure_since))
    else:
        swap_pressure_since, sustained_s = None, 0.0
    if not band_v2:
        blocked, reason = decide(float(load1), int(d_count), prev_blocked)
        band = "SURGE" if blocked else "NORMAL"
    else:
        band, blocked, reason = decide_band(float(load1), int(d_count), float(iowait_pct), prev_band, hhmm, swap_rate_per_s, mem_available_mb, sustained_s)

    if _lt and blocked != prev_blocked:
        _lt.log_event("load_gate", "block" if blocked else "resume", round(float(load1), 2), f"{band}:{reason}")

    r = rng or random
    jitter_s = round(r.uniform(0.0, 1.0), 2) if not blocked else 0.0
    out = {
        "band": band,
        "allowed": not blocked,
        "blocked": blocked,
        "load1": round(float(load1), 2),
        "load_metric": load_metric,
        "d_state": int(d_count),
        "iowait_pct": round(float(iowait_pct), 2),
        "mem_available_mb": (round(float(mem_available_mb), 1) if mem_available_mb is not None else None),
        "swap_rate_per_s": round(float(swap_rate_per_s or 0.0), 2),
        "swap_total_pages": sample_total,
        "swap_sample_ts": round(float(sample_ts), 3),
        "swap_pressure_since": (round(float(swap_pressure_since), 3) if swap_pressure_since is not None else None),
        "swap_pressure_sustained_s": round(float(sustained_s), 1),
        "load_band_v2": band_v2,
        "nas_freeze": (band == "NIGHT_IO"),
        "emergency_p0_lanes": 1 if band == "SURGE" else 0,
        "max_lanes": 1 if band == "SURGE" else (2 if band == "HIGH" else 6),
        "reason": reason,
        "jitter_s": jitter_s,
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now_ts)),
    }
    if persist:
        _write_state_compat("load:state", LOAD_STATE_PATH, out)
        _write_state_compat("load:gate", STATE, out)
    return out


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False))
