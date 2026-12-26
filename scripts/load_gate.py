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
# 261226 LANE_SSOT_V1: 순간 스왑 스파이크 하나로 HIGH 에 고착되지 않게 연속 표본으로 확인한다.
# 기본 ON(미설정/1). LANE_SSOT_V1=0 이면 예전 동작 그대로(스왑률 초과 즉시 HIGH).
SWAP_HIGH_CONFIRM_SAMPLES = int(os.environ.get("LOAD_GATE_SWAP_HIGH_CONFIRM_SAMPLES", "3"))
SWAP_HIGH_CONFIRM_WINDOW_S = float(os.environ.get("LOAD_GATE_SWAP_HIGH_CONFIRM_WINDOW_S", "600"))

# 261227 LOAD-GATE-STICKY: 부하 경계에서 티켓 문이 열렸다 닫혔다 하지 않게
# 밴드 전환은 후보 상태가 지속될 때만 확정하고, 레인 수는 한 칸씩 움직인다.
# 순간 스파이크/순간 회복으로는 상태가 바뀌지 않는다. 롤백: LOAD_GATE_STICKY_V1=0
STICKY_WORSEN_CONFIRM_S = float(os.environ.get("LOAD_GATE_STICKY_WORSEN_S", "120"))
STICKY_IMPROVE_CONFIRM_S = float(os.environ.get("LOAD_GATE_STICKY_IMPROVE_S", "300"))
STICKY_LANE_STEP_S = float(os.environ.get("LOAD_GATE_STICKY_LANE_STEP_S", "180"))
STICKY_EMERGENCY_LOAD = float(os.environ.get("LOAD_GATE_STICKY_EMERGENCY_LOAD", "15"))
_BAND_SEV = {"NORMAL": 0, "HIGH": 1, "NIGHT_IO": 2, "SURGE": 3}
_BAND_LANES = {"NORMAL": 6, "HIGH": 2, "NIGHT_IO": 1, "SURGE": 1}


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
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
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
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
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
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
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


def _lane_ssot_v1_enabled():
    return os.environ.get("LANE_SSOT_V1", "1") != "0"


def _swap_high_streak(prev_ls, swap_high_now, sample_ts):
    """연속으로 swap_rate > SWAP_RATE_HIGH 인 표본 수. 같은 표본을 다시 봐도 늘리지 않는다."""
    prev = prev_ls if isinstance(prev_ls, dict) else {}
    try:
        prev_streak = int(prev.get("swap_high_streak") or 0)
    except Exception:
        prev_streak = 0
    if prev_streak < 0:
        prev_streak = 0
    if not swap_high_now:
        return 0
    cur_ts = round(float(sample_ts), 3)
    try:
        prev_ts = prev.get("swap_high_streak_ts")
        prev_ts = round(float(prev_ts), 3) if prev_ts is not None else None
    except Exception:
        prev_ts = None
    if prev_streak > 0 and prev_ts is not None:
        if abs(cur_ts - prev_ts) < 1e-6:
            return prev_streak
        gap = cur_ts - prev_ts
        if 0.0 <= gap <= SWAP_HIGH_CONFIRM_WINDOW_S:
            return prev_streak + 1
    return 1


def decide_band(load1, d_count, iowait_pct=0.0, prev_band="NORMAL", hhmm=None, swap_rate_per_s=0.0, mem_available_mb=None, swap_sustained_s=None, swap_high_sustained=None):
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
    # 261226 LANE_SSOT_V1: MemAvailable 이 건강하면 스왑 스파이크 1번으로 HIGH 를 걸지 않는다.
    # 연속 3표본 이상 지속되거나 MemAvailable 이 낮을 때만 HIGH. MemAvailable 미상은 안전하게 HIGH.
    if swap_high and (not _lane_ssot_v1_enabled() or mem_available_mb is None or swap_high_sustained is True):
        return "HIGH", False, "swap_rate_high"
    if load1 >= LOAD_HIGH or iowait_pct >= 25.0 or d_count >= D_HIGH:
        return "HIGH", False, "high_band"
    if prev_band == "HIGH" and not (load1 <= BAND_HIGH_EXIT and iowait_pct < 18.0 and d_count <= D_LOW):
        return "HIGH", False, "high_hysteresis"
    return "NORMAL", False, "ok"


def _adaptive_psi_avg10(path, category):
    try:
        with open(path, "r") as f:
            for line in f:
                fields = line.split()
                if fields and fields[0] == category:
                    for field in fields[1:]:
                        if field.startswith("avg10="):
                            return float(field.split("=", 1)[1])
    except (OSError, ValueError, IndexError):
        return None
    return None


def _adaptive_cpu_ticks():
    try:
        with open("/proc/stat", "r") as f:
            return [int(x) for x in f.readline().split()[1:9]]
    except (OSError, ValueError, IndexError):
        return None


def _adaptive_lane_cap_v1(out, prev, now, real_input=True, swap_sample_valid=False):
    """Bounded HIGH +1 after two distinct healthy interval samples; no force."""
    import math
    cap = int(out["max_lanes"])
    res = {"version": 1, "policy": "healthy_high_step_v1", "applied": False,
           "desired_max_lanes": cap, "sample_ts": None, "healthy_samples": 0,
           "reason": "legacy_band", "swap_sample_valid": swap_sample_valid is True, "cpu_some_avg10": None,
           "memory_full_avg10": None, "io_full_avg10": None,
           "cpu_busy_pct": None, "iowait_interval_pct": None, "cpu_ticks": None}
    def finite(x):
        return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    def numbers(xs):
        return isinstance(xs, list) and len(xs) == 8 and all(type(x) is int and x >= 0 for x in xs)
    if not real_input:
        res["reason"] = "explicit_input_not_live"
        return res
    ticks = _adaptive_cpu_ticks()
    cpu_psi = _adaptive_psi_avg10("/proc/pressure/cpu", "some")
    mem_psi = _adaptive_psi_avg10("/proc/pressure/memory", "full")
    io_psi = _adaptive_psi_avg10("/proc/pressure/io", "full")
    res.update(cpu_some_avg10=cpu_psi, memory_full_avg10=mem_psi, io_full_avg10=io_psi)
    if not numbers(ticks) or not finite(now):
        res["reason"] = "unknown_cpu_sample"
        return res
    res.update(sample_ts=float(now), cpu_ticks=ticks)
    prior = prev.get("adaptive_lane_v1")
    if not isinstance(prior, dict) or prior.get("version") != 1 or prior.get("policy") != res["policy"]:
        prior = {}
    pt = prior.get("sample_ts")
    old = prior.get("cpu_ticks")
    age = now - pt if finite(pt) else None
    if finite(age) and 0 <= age < 5.0 and numbers(old):
        # Fast calls cannot manufacture another sample. Re-use prior interval
        # only while its CPU ticks and live pressure remain trustworthy.
        res.update(sample_ts=pt, cpu_ticks=old,
                   cpu_busy_pct=prior.get("cpu_busy_pct"),
                   iowait_interval_pct=prior.get("iowait_interval_pct"))
        distinct = False
    elif finite(age) and 5.0 <= age <= 30.0 and numbers(old):
        delta = [a-b for a,b in zip(ticks, old)]
        total = sum(delta)
        if min(delta) < 0 or total <= 0:
            res["reason"] = "cpu_counter_reset"
            return res
        res.update(cpu_busy_pct=round(100*(total-delta[3]-delta[4])/total, 2),
                   iowait_interval_pct=round(100*delta[4]/total, 2))
        distinct = True
    else:
        res["reason"] = "need_distinct_cpu_sample"
        return res
    if out.get("band") != "HIGH" or out.get("blocked") is not False or out.get("allowed") is not True:
        return res
    vals = [cpu_psi, mem_psi, io_psi, res["cpu_busy_pct"], res["iowait_interval_pct"],
            out.get("mem_available_mb"), out.get("d_state"), out.get("swap_rate_per_s"),
            out.get("swap_sample_ts")]
    if not all(finite(v) for v in vals):
        res["reason"] = "unknown_pressure"
        return res
    swap_age = now - out["swap_sample_ts"]
    # Genuine, recent pressure always wins; don't infer capacity from free RAM alone.
    if not (swap_sample_valid is True and 0 <= swap_age <= 15
            and 0 <= cpu_psi < 15 and 0 <= mem_psi < 1 and 0 <= io_psi < 3
            and 0 <= res["cpu_busy_pct"] < 70 and 0 <= res["iowait_interval_pct"] < 10
            and out["mem_available_mb"] >= 2*MEM_AVAILABLE_LOW_MB
            and out["d_state"] <= D_LOW and 0 <= out["swap_rate_per_s"] <= SWAP_RATE_HIGH):
        res["reason"] = "pressure_or_stale_swap"
        return res
    if out.get("reason") not in ("high_hysteresis", "high_band", "swap_rate_high"):
        res["reason"] = "unsafe_high_reason"
        return res
    old_count = prior.get("healthy_samples", 0)
    if type(old_count) is not int or not 0 <= old_count <= 2 or prev.get("band") != "HIGH":
        old_count = 0
    res["healthy_samples"] = min(2, old_count + (1 if distinct else 0))
    res["reason"] = "need_two_healthy_samples"
    if res["healthy_samples"] >= 2:
        res.update(applied=True, desired_max_lanes=3, reason="two_distinct_healthy_high_samples")
    return res



def _sticky_enabled():
    return os.environ.get("LOAD_GATE_STICKY_V1", "1") != "0"


def _apply_sticky(out, prev, now_ts, load_value):
    """밴드 전환 확정 지연 + 레인 한 칸 이동. out 을 제자리에서 고친다.

    - 악화: 후보 밴드가 STICKY_WORSEN_CONFIRM_S 지속돼야 확정.
      단 load>=EMERGENCY(15) 인 진짜 비상은 즉시 SURGE 확정.
    - 회복: 후보 밴드가 STICKY_IMPROVE_CONFIRM_S 지속돼야 한 단계만 회복.
    - 레인 수: 목표와 달라도 STICKY_LANE_STEP_S 마다 한 칸씩만 이동.
      (6->2, 2->6 점프가 티켓 문을 여닫던 원인)
    """
    if not _sticky_enabled() or not isinstance(prev, dict):
        return out
    prev_band = str(prev.get("band") or "")
    if prev_band not in _BAND_SEV:
        out["band_since_ts"] = round(float(now_ts), 3)
        out["lanes_changed_ts"] = round(float(now_ts), 3)
        return out
    desired_band = str(out.get("band") or "NORMAL")
    desired_lanes = int(out.get("max_lanes") or _BAND_LANES.get(desired_band, 2))
    try:
        prev_lanes = int(prev.get("max_lanes"))
    except Exception:
        prev_lanes = _BAND_LANES[prev_band]
    out["desired_band"] = desired_band
    out["desired_max_lanes"] = desired_lanes
    out["sticky_v1"] = True

    def _ts(key):
        try:
            v = float(prev.get(key))
            return v if 0 <= now_ts - v <= 86400 else None
        except Exception:
            return None

    band_since = _ts("band_since_ts")
    lanes_changed = _ts("lanes_changed_ts")
    cand_band = str(prev.get("candidate_band") or "")
    cand_since = _ts("candidate_since_ts")

    emergency = desired_band == "SURGE" and float(load_value or 0) >= STICKY_EMERGENCY_LOAD
    final_band = prev_band
    if desired_band == prev_band:
        cand_band, cand_since = "", None
        final_band = prev_band
    elif emergency:
        final_band = desired_band
        cand_band, cand_since = "", None
        out["reason"] = str(out.get("reason") or "") + ":sticky_emergency"
    else:
        worsening = _BAND_SEV[desired_band] > _BAND_SEV[prev_band]
        need = STICKY_WORSEN_CONFIRM_S if worsening else STICKY_IMPROVE_CONFIRM_S
        if cand_band != desired_band or cand_since is None:
            cand_band, cand_since = desired_band, float(now_ts)
        if now_ts - cand_since >= need:
            if worsening:
                final_band = desired_band
            else:
                # 회복은 한 단계씩만 (SURGE->HIGH->NORMAL)
                final_band = {"SURGE": "HIGH", "NIGHT_IO": "HIGH", "HIGH": "NORMAL"}.get(prev_band, desired_band)
            cand_band, cand_since = "", None
            out["reason"] = str(out.get("reason") or "") + ":sticky_confirmed"
        else:
            out["reason"] = "sticky_hold:%s->%s(%.0f/%.0fs)" % (
                prev_band, desired_band, now_ts - cand_since, need)

    if final_band != prev_band:
        band_since = float(now_ts)
        # 확정된 밴드의 기본 레인 수를 목표로 삼되, 이동은 아래 한 칸 규칙으로
        target_lanes = desired_lanes if final_band == desired_band else _BAND_LANES[final_band]
    elif desired_band == prev_band:
        target_lanes = desired_lanes
    else:
        target_lanes = prev_lanes  # 후보 대기 중에는 레인도 그대로

    final_lanes = prev_lanes
    if target_lanes != prev_lanes:
        if emergency or lanes_changed is None or now_ts - lanes_changed >= STICKY_LANE_STEP_S:
            final_lanes = prev_lanes + (1 if target_lanes > prev_lanes else -1)
            if emergency:
                final_lanes = target_lanes
            lanes_changed = float(now_ts)
    out["band"] = final_band
    out["blocked"] = final_band in ("SURGE", "NIGHT_IO")
    out["allowed"] = not out["blocked"]
    out["nas_freeze"] = final_band == "NIGHT_IO"
    out["emergency_p0_lanes"] = 1 if final_band == "SURGE" else 0
    out["max_lanes"] = max(1, int(final_lanes))
    out["band_since_ts"] = round(float(band_since if band_since is not None else now_ts), 3)
    out["lanes_changed_ts"] = round(float(lanes_changed if lanes_changed is not None else now_ts), 3)
    out["candidate_band"] = cand_band or None
    out["candidate_since_ts"] = round(float(cand_since), 3) if cand_since is not None else None
    return out


def _check_inner(persist=True, load1=None, d_count=None, rng=None, iowait_pct=None, hhmm=None, swap_rate_per_s=None, mem_available_mb=None, swap_pressure_since=None, now_ts=None):
    real_adaptive_input = all(v is None for v in (load1, d_count, iowait_pct, swap_rate_per_s, mem_available_mb, now_ts))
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
    swap_sample_valid = False
    if swap_rate_per_s is None:
        swap_rate_per_s = 0.0
        try:
            dt = now_ts - float(prev_ls.get("swap_sample_ts"))
            delta = int(swap_total) - int(prev_ls.get("swap_total_pages"))
        except Exception:
            dt, delta = 0.0, -1
        if swap_total is not None and 1.0 <= dt <= 600.0 and delta >= 0:
            swap_rate_per_s = delta / dt
            swap_sample_valid = dt <= 30.0
        elif swap_total is not None and 0.0 <= dt < 1.0 and delta >= 0 and prev_ls.get("swap_rate_per_s") is not None:
            swap_rate_per_s = float(prev_ls.get("swap_rate_per_s") or 0.0)
            sample_total, sample_ts = prev_ls.get("swap_total_pages"), float(prev_ls.get("swap_sample_ts"))
            prev_adaptive = prev_ls.get("adaptive_lane_v1")
            if isinstance(prev_adaptive, dict) and prev_adaptive.get("swap_sample_valid") is True:
                swap_sample_valid = (0 <= now_ts-sample_ts <= 15.0)
    band_v2 = os.environ.get("LOAD_BAND_V2", "1") != "0"
    ssot_on = _lane_ssot_v1_enabled()
    if ssot_on:
        swap_high_streak = _swap_high_streak(prev_ls, float(swap_rate_per_s or 0.0) > SWAP_RATE_HIGH, sample_ts)
        swap_high_sustained = swap_high_streak >= SWAP_HIGH_CONFIRM_SAMPLES
    else:
        swap_high_streak, swap_high_sustained = 0, False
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
        band, blocked, reason = decide_band(float(load1), int(d_count), float(iowait_pct), prev_band, hhmm, swap_rate_per_s, mem_available_mb, sustained_s, swap_high_sustained)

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
    if ssot_on:
        out["lane_ssot_v1"] = True
        out["swap_high_streak"] = swap_high_streak
        out["swap_high_sustained"] = bool(swap_high_sustained)
        out["swap_high_streak_ts"] = (round(float(sample_ts), 3) if swap_high_streak > 0 else None)
    if os.environ.get("LOAD_GATE_ADAPTIVE_LANES_V1", "1") == "1":
        adaptive = _adaptive_lane_cap_v1(out, prev_ls, now_ts, real_adaptive_input, swap_sample_valid)
        out["adaptive_lane_v1"] = adaptive
        if adaptive["applied"]:
            out["max_lanes"] = adaptive["desired_max_lanes"]
    _apply_sticky(out, prev_ls, now_ts, load1)
    if _lt and bool(out.get("blocked")) != prev_blocked:
        _lt.log_event("load_gate", "block" if out.get("blocked") else "resume",
                      round(float(load1), 2), f"{out.get('band')}:{out.get('reason')}")
    if persist:
        _write_state_compat("load:state", LOAD_STATE_PATH, out)
        _write_state_compat("load:gate", STATE, out)
    return out




def check(persist=True, load1=None, d_count=None, rng=None, iowait_pct=None, hhmm=None,
          swap_rate_per_s=None, mem_available_mb=None, swap_pressure_since=None, now_ts=None):
    """단일 작성자 래퍼. 잠금을 못 잡으면 직전 확정 상태를 그대로 돌려준다
    (동시 호출이 각자 판정해 문을 여닫는 진동 방지). 롤백: LOAD_GATE_STICKY_V1=0"""
    if not persist or not _sticky_enabled():
        return _check_inner(persist, load1, d_count, rng, iowait_pct, hhmm,
                            swap_rate_per_s, mem_available_mb, swap_pressure_since, now_ts)
    try:
        import fcntl
        lock_path = os.path.expanduser("~/.hermes/state/load_gate.lock")
        os.makedirs(os.path.dirname(lock_path), exist_ok=True)
        lf = open(lock_path, "a+")
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            prev = _read_state_compat("load:state", LOAD_STATE_PATH)
            lf.close()
            if _is_valid_load_payload(prev):
                prev = dict(prev)
                prev["sticky_lock_busy"] = True
                return prev
            return _check_inner(False, load1, d_count, rng, iowait_pct, hhmm,
                                swap_rate_per_s, mem_available_mb, swap_pressure_since, now_ts)
        try:
            return _check_inner(persist, load1, d_count, rng, iowait_pct, hhmm,
                                swap_rate_per_s, mem_available_mb, swap_pressure_since, now_ts)
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
            lf.close()
    except Exception:
        return _check_inner(persist, load1, d_count, rng, iowait_pct, hhmm,
                            swap_rate_per_s, mem_available_mb, swap_pressure_since, now_ts)


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False))
