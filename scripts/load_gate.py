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

# 261227-222 PATCH_LOAD_GATE_AIMD_PSI_V1: 실시간 PSI(some avg10)+MemAvailable 기반 AIMD(+1/x0.5).
# 롤백: LOAD_GATE_AIMD_V1=0 → safe_baseline_wip(2) ROLLBACK_BASELINE 즉시 반환(대기열은 항상 열림).
try:
    from zr_modules.load_gate_aimd import LoadGateAIMD as _LoadGateAIMD, read_host_sample as _aimd_read_host_sample
except Exception:
    try:
        from load_gate_aimd import LoadGateAIMD as _LoadGateAIMD, read_host_sample as _aimd_read_host_sample
    except Exception as _aimd_import_exc:
        _LoadGateAIMD = None
        _aimd_read_host_sample = None
        sys.stderr.write(f"[load_gate] load_gate_aimd_import_failed: {_aimd_import_exc}\n")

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
BAND_HIGH_EXIT = float(os.environ.get("LOAD_GATE_BAND_HIGH_EXIT", "7.5"))
BAND_SURGE_EXIT = float(os.environ.get("LOAD_GATE_BAND_SURGE_EXIT", "12.5"))
# 261226 LANE_SSOT_V1: 순간 스왑 스파이크 하나로 HIGH 에 고착되지 않게 연속 표본으로 확인한다.
# 기본 ON(미설정/1). LANE_SSOT_V1=0 이면 예전 동작 그대로(스왑률 초과 즉시 HIGH).
SWAP_HIGH_CONFIRM_SAMPLES = int(os.environ.get("LOAD_GATE_SWAP_HIGH_CONFIRM_SAMPLES", "3"))
SWAP_HIGH_CONFIRM_WINDOW_S = float(os.environ.get("LOAD_GATE_SWAP_HIGH_CONFIRM_WINDOW_S", "600"))

# 261227 LOAD-GATE-STICKY: 부하 경계에서 티켓 문이 열렸다 닫혔다 하지 않게
# 밴드 전환은 후보 상태가 지속될 때만 확정하고, 레인 수는 한 칸씩 움직인다.
# 순간 스파이크/순간 회복으로는 상태가 바뀌지 않는다. 롤백: LOAD_GATE_STICKY_V1=0
STICKY_WORSEN_CONFIRM_S = float(os.environ.get("LOAD_GATE_STICKY_WORSEN_S", "120"))
STICKY_IMPROVE_CONFIRM_S = float(os.environ.get("LOAD_GATE_STICKY_IMPROVE_S", "60"))
STICKY_LANE_STEP_S = float(os.environ.get("LOAD_GATE_STICKY_LANE_STEP_S", "30"))
STICKY_EMERGENCY_LOAD = float(os.environ.get("LOAD_GATE_STICKY_EMERGENCY_LOAD", "15"))
_BAND_SEV = {"NORMAL": 0, "HIGH": 1, "NIGHT_IO": 2, "SURGE": 3}
_BAND_LANES = {"NORMAL": 10, "HIGH": 6, "NIGHT_IO": 3, "SURGE": 2}

# 261227 슬롯2 단일 AIMD 기준화: timer_hub·supervisor_core·zero_token_runner 가 함께 보는
# 백오프(초)와 비(非)티켓 레인 토큰. 실행기마다 따로 세던 동시 레인 상한을 load_gate 한 곳으로 모은다.
LOAD_GATE_BACKOFF_CONGESTED_S = float(os.environ.get("LOAD_GATE_BACKOFF_CONGESTED_S", "15"))
LOAD_GATE_BACKOFF_BLOCKED_S = float(os.environ.get("LOAD_GATE_BACKOFF_BLOCKED_S", "60"))
AIMD_LANE_DIR = os.path.expanduser("~/.hermes/state/aimd_lanes")
AIMD_LANE_STALE_S = float(os.environ.get("LOAD_GATE_LANE_STALE_S", "900"))

# 261227 GATE_NO_STALL_V1: 하드 1레인 80%/1500MB 완화 + Express·2차선(light/heavy) 분리.
# 롤백: GATE_NO_STALL_V1=0 → 직전 LOAD_GATE_PSI_TUNE_V1(65%/2.5GB) 기준·2차선 우회 꺼짐.
EXPRESS_KINDS = ("express", "light", "readonly", "recipe", "prep", "doc")
LIGHT_LANES = ("light", "express")
EXPRESS_OOM_GUARD_MB = 1000.0


def gate_no_stall_v1_enabled(env=None):
    _env = env if env is not None else os.environ
    return _env.get("GATE_NO_STALL_V1", "1") != "0"


def load_gate_10_20_v1_enabled(env=None):
    """261227 LOAD_GATE_10_20_V1(기본 ON): light 20/10/4/1칸·heavy 상한 10칸(HEAVY_20 기본 20칸)·허브 최소 2레인.
    0 이면 직전 8/8칸·허브 최소 1레인 복귀."""
    _env = env if env is not None else os.environ
    return _env.get("LOAD_GATE_10_20_V1", "1") != "0"


def load_gate_heavy_20_v1_enabled(env=None):
    """261228 LOAD_GATE_HEAVY_20_V1(기본 ON): heavy max_wip 상한 10→20칸. 0 이면 직전 10칸 복귀."""
    _env = env if env is not None else os.environ
    return _env.get("LOAD_GATE_HEAVY_20_V1", "1") != "0"


def resolve_lane(express=False, kind=None, tier=None, lane=None, env=None):
    """261227 GATE_NO_STALL_V1 2차선 선택: 'light'(경량·0토큰) 또는 'heavy'(기본·기존 호환)."""
    _env = env if env is not None else os.environ
    if not gate_no_stall_v1_enabled(_env):
        return "heavy"
    if express:
        return "light"
    _lane = str(lane or _env.get("LOAD_GATE_LANE") or "").strip().lower()
    if _lane in LIGHT_LANES:
        return "light"
    if _lane == "heavy":
        return "heavy"
    if str(_env.get("LOAD_GATE_EXPRESS", "")).strip().lower() in ("1", "true", "yes", "on"):
        return "light"
    for v in (kind, tier):
        if v is not None and str(v).strip().lower() in EXPRESS_KINDS:
            return "light"
    return "heavy"


def apply_light_lane(out, express_lanes, mem_available_mb=None, env=None):
    """261227 GATE_NO_STALL_V1 2차선(light/express): heavy CPU 스로틀과 독립인 1차선 판정.

    allowed=True·blocked=False·backoff_s=0·express=True·lane='light', lane_cap=express_lanes(20/10/4/1칸, 10_20=0 이면 8/4/2/1).
    MemAvailable < 1000MB 극단 OOM 위험만 최소 경고·보호(express_lanes=1, express_warn).
    """
    if not gate_no_stall_v1_enabled(env):
        return out
    n = int(express_lanes) if isinstance(express_lanes, (int, float)) else 0
    if n < 1:
        n = 1
    out["lane"] = "light"
    out["express"] = True
    out["express_lanes"] = n
    out["allowed_wip"] = n
    out["max_lanes"] = n
    out["queue_open"] = True
    out["allowed"] = True
    out["blocked"] = False
    out["backoff_s"] = 0.0
    out["reason"] = "express_lane:%d" % n
    out["hold_heavy"] = False
    try:
        mem = float(mem_available_mb) if mem_available_mb is not None else None
    except (TypeError, ValueError):
        mem = None
    if mem is not None and mem < EXPRESS_OOM_GUARD_MB:
        out["express_warn"] = "OOM_RISK_MEM_LT_1000MB"
    ra = out.get("resource_aimd_v1")
    if isinstance(ra, dict):
        ra = dict(ra)
        ra["budget"] = n
        ra["new_starts"] = max(0, n - int(ra.get("active_leases") or 0))
        ra["hard_blocked"] = False
        ra["express"] = True
        out["resource_aimd_v1"] = ra
    return out


def load_gate_cap_split_v1_enabled(env=None):
    """261227-09 LOAD_GATE_CAP_SPLIT_V1(기본 ON): summary 에 설정 상한·활성 작업권·실제 실행 수 분리 필드.
    0 이면 summary 가 예전처럼 admission 필드만 돌려준다(1초 롤백)."""
    _env = env if env is not None else os.environ
    return _env.get("LOAD_GATE_CAP_SPLIT_V1", "1") != "0"


def configured_max_lanes(env=None, lane=None):
    """설정 상한(정적): heavy 20칸(HEAVY_20 기본, 0 이면 10칸·10_20=0 이면 8칸), light 차선이면 20/8/0칸."""
    _env = env if env is not None else os.environ
    _nostall = gate_no_stall_v1_enabled(_env)
    _ten_twenty = _nostall and load_gate_10_20_v1_enabled(_env)
    if str(lane or "").strip().lower() in LIGHT_LANES:
        if not _nostall:
            return 0
        return 20 if _ten_twenty else 8
    if _ten_twenty:
        return 20 if load_gate_heavy_20_v1_enabled(_env) else 10
    return 8


# 261230 ADAPTIVE_RESOURCE_SCHED_V1 (적응형 자원 배정 1단계 shadow): 판정 필드는 그대로 두고
# 유형별 적응형 허용량과 기존 판정을 비교만 남긴다(zr_modules/adaptive_sched_v1.py).
# 롤백(0ms): ADAPTIVE_RESOURCE_SCHED_V1=0·ADAPTIVE_SLOT_MODE=off·ADAPTIVE_SLOT_V1=0·ENV=0 → 이 함수 미호출(원본 동등).
def _adaptive_sched_shadow_v1(out, prev_ls, now_ts, lane=None):
    if str(os.environ.get("ADAPTIVE_RESOURCE_SCHED_V1", "1")).strip() == "0":
        return None
    try:
        try:
            from zr_modules.adaptive_sched_v1 import attach_shadow as _as_attach, enabled as _as_enabled
        except Exception:
            from adaptive_sched_v1 import attach_shadow as _as_attach, enabled as _as_enabled
    except Exception:
        return None
    try:
        if not _as_enabled():
            return None
        return _as_attach(out, prev_ls, now_ts=now_ts, lane=lane)
    except Exception as exc:
        try:
            out["adaptive_sched_shadow_v1"] = {"enabled": True, "error": str(exc)[:120]}
        except Exception:
            pass
        return None


# 261230 ADAPTIVE_SCHED_STAGGER_V1 (canary=1 전용): 회복 순간 allowed_wip 급증을 30초당 +1칸으로 제한.
# 261230 보물A-2: 기본 ON(ADAPTIVE_SCHED_CANARY 기본=1). 롤백(1초): ADAPTIVE_SCHED_CANARY=0 · ADAPTIVE_SCHED_STAGGER_V1=0 · ADAPTIVE_RESOURCE_SCHED_V1=0 · ENV=0 → 미호출(원본 동등).
def _adaptive_sched_stagger_apply(out, prev_ls, now_ts):
    try:
        if str(os.environ.get("ADAPTIVE_SCHED_CANARY", "1")).strip() != "1":
            return None
        if str(os.environ.get("ADAPTIVE_SCHED_STAGGER_V1", "1")).strip().lower() in ("0", "false", "off", "no"):
            return None
        if str(os.environ.get("ADAPTIVE_RESOURCE_SCHED_V1", "1")).strip() == "0":
            return None
        if str(os.environ.get("ENV", "")).strip() == "0":
            return None
        try:
            from zr_modules.adaptive_sched_v1 import stagger_step as _st_step, STAGGER_STEP_S as _st_step_s
        except Exception:
            from adaptive_sched_v1 import stagger_step as _st_step, STAGGER_STEP_S as _st_step_s
    except Exception:
        return None
    try:
        prev_b = prev_ls.get("allowed_wip") if isinstance(prev_ls, dict) else None
        cur_b = out.get("allowed_wip")
        if type(prev_b) is not int or type(cur_b) is not int:
            return None
        _pst = prev_ls.get("adaptive_sched_stagger_v1") if isinstance(prev_ls, dict) else None
        _pts = 0.0
        if isinstance(_pst, dict):
            try:
                _pts = float(_pst.get("step_ts") or 0.0)
            except (TypeError, ValueError):
                _pts = 0.0
        new_b, new_ts, capped = _st_step(prev_b, cur_b, float(now_ts), _pts)
        rec = {"canary": True, "prev": int(prev_b), "requested": int(cur_b), "allowed_wip": int(new_b),
               "step_ts": round(float(new_ts), 3), "step_s": float(_st_step_s), "capped": bool(capped),
               "applied": bool(capped and int(new_b) != int(cur_b))}
        if capped and int(new_b) != int(cur_b):
            out["allowed_wip"] = int(new_b)
            if type(out.get("max_lanes")) is int and out["max_lanes"] > int(new_b):
                out["max_lanes"] = int(new_b)
            _ra = out.get("resource_aimd_v1")
            if isinstance(_ra, dict):
                if type(_ra.get("budget")) is int and _ra["budget"] > int(new_b):
                    _ra["budget"] = int(new_b)
                if type(_ra.get("active_leases")) is int:
                    _ra["new_starts"] = max(0, int(new_b) - int(_ra["active_leases"]))
                _ra.setdefault("stagger_capped_from", int(cur_b))
        out["adaptive_sched_stagger_v1"] = rec
        return rec
    except Exception:
        return None


def _parse_cli_args(argv):
    """--express | --lane light|express|heavy | --kind/--tier express|light|readonly|recipe|prep|doc"""
    opt = {"express": False, "lane": None, "kind": None, "tier": None}
    i = 0
    while i < len(argv):
        a = str(argv[i])
        if a == "--express":
            opt["express"] = True
        elif a.startswith("--lane="):
            opt["lane"] = a.split("=", 1)[1]
        elif a == "--lane" and i + 1 < len(argv):
            i += 1
            opt["lane"] = argv[i]
        elif a.startswith("--kind="):
            opt["kind"] = a.split("=", 1)[1]
        elif a == "--kind" and i + 1 < len(argv):
            i += 1
            opt["kind"] = argv[i]
        elif a.startswith("--tier="):
            opt["tier"] = a.split("=", 1)[1]
        elif a == "--tier" and i + 1 < len(argv):
            i += 1
            opt["tier"] = argv[i]
        elif a.strip().lower() in EXPRESS_KINDS:
            opt["express"] = True
            opt["kind"] = a
        i += 1
    return opt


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
    if (load1 >= 10.5 or d_count >= 5) if os.environ.get('LOAD_GATE_RELAX_V1', '1') == '0' else (load1 >= 18.0 or d_count >= 8):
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
    # 261227-453 (2027-01-02 muse_1): SURGE/NIGHT_IO 회복은 한 단계씩(->HIGH->NORMAL).
    # sticky 층은 그렇게 설계됐으나 AIMD 적용 경로에서는 sticky 가 건너뛰어져
    # load<=BAND_SURGE_EXIT(12.5) 순간 NORMAL(레인10)로 점프했다. 진입 엄격·유지 관대:
    # 기존 작업은 막지 않되(blocked=False) 새 진입 레인은 HIGH(6)까지만 연다.
    # 롤백: LOAD_GATE_SURGE_STEPDOWN_V1=0
    if prev_band in ("SURGE", "NIGHT_IO") and load1 > BAND_HIGH_EXIT and os.environ.get("LOAD_GATE_SURGE_STEPDOWN_V1", "1") != "0":
        return "HIGH", False, "stepdown_hysteresis"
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
    # Restrictive state is authoritative in this tick; never mask a true block.
    hard_blocked = out.get("blocked") is not False or out.get("allowed") is not True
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

    # C1-INFRA: downshifts must be immediate; only upward changes are sticky.
    # LOAD_GATE_RESTRICTIVE_V1=0 safe-stop: keep downshifts/blocks, stop increases.
    target_lanes = min(target_lanes, desired_lanes)
    final_lanes = prev_lanes
    if target_lanes < prev_lanes:
        final_lanes = target_lanes
        lanes_changed = float(now_ts)
    elif target_lanes > prev_lanes and not hard_blocked and os.environ.get("LOAD_GATE_RESTRICTIVE_V1", "1") != "0":
        if emergency or lanes_changed is None or now_ts - lanes_changed >= STICKY_LANE_STEP_S:
            final_lanes = prev_lanes + 1
            lanes_changed = float(now_ts)
    if hard_blocked and desired_band in ("SURGE", "NIGHT_IO"):
        if final_band != desired_band:
            band_since = float(now_ts)
        final_band = desired_band
    out["band"] = final_band
    out["blocked"] = hard_blocked or final_band in ("SURGE", "NIGHT_IO")
    out["allowed"] = not out["blocked"]
    out["nas_freeze"] = final_band == "NIGHT_IO"
    out["emergency_p0_lanes"] = 1 if final_band == "SURGE" else 0
    out["max_lanes"] = max(1, int(final_lanes))
    out["band_since_ts"] = round(float(band_since if band_since is not None else now_ts), 3)
    out["lanes_changed_ts"] = round(float(lanes_changed if lanes_changed is not None else now_ts), 3)
    out["candidate_band"] = cand_band or None
    out["candidate_since_ts"] = round(float(cand_since), 3) if cand_since is not None else None
    return out


def _aimd_budget_step(prior, initial, sample_ts, capacity, active, waiting, congested, hard_blocked, timeout_event=False, healthy=None):
    """Measured concurrency window; never modifies queue eligibility."""
    import math
    uint=lambda v:type(v) is int and v>=0
    finite=lambda v:type(v) in (int,float) and math.isfinite(v)
    old=prior if isinstance(prior,dict) else {}
    if not (finite(sample_ts) and uint(capacity) and uint(active) and uint(waiting)):
        return {"valid":False,"budget":old.get("budget",initial),"new_starts":0,"reason":"unknown_authority"}
    pt=old.get("sample_ts")
    if finite(pt) and sample_ts<pt:return {"valid":False,"budget":old.get("budget",initial),"new_starts":0,"reason":"out_of_order"}
    distinct=not finite(pt) or sample_ts>pt
    budget=old.get("budget")
    if not uint(budget):budget=initial if uint(initial) else 1
    budget=min(max(1,budget),capacity) if capacity else 0
    halved=bool(old.get("halved")) and not distinct
    reason="hold_current"
    # PSI avg10 is a rolling physical signal; repeated callers within 5 seconds are not independent.
    last_clean=old.get("clean_sample_ts")
    last_cut=old.get("decrease_sample_ts")
    clean=old.get("clean_streak",0)
    if old.get("valid") is not True or not uint(clean) or not finite(last_clean):
        clean=0;last_clean=None
    if not finite(last_cut):last_cut=None
    if congested or hard_blocked or timeout_event:
        clean=0;last_clean=None
        if not halved and (timeout_event or last_cut is None or sample_ts-last_cut>=5):
            budget=max(1,budget//2) if budget else 0;halved=True;last_cut=float(sample_ts);reason="congestion_half"
        else:reason="congestion_hold"
    elif not distinct:reason="duplicate_sample"
    elif healthy is not False and capacity and waiting>0:
        if last_clean is None or sample_ts-last_clean>=5:
            clean=min(3,clean+1);last_clean=float(sample_ts)
            if clean>=3 and active>=budget and budget<capacity:
                budget=min(capacity,budget+1);clean=0;reason="headroom_plus_one"
            else:reason="recovering" if clean<3 else "hold_current"
        else:reason="recovering_sample_interval"
    else:clean=0;last_clean=None
    return {"valid":True,"budget":budget,"new_starts":0 if hard_blocked or waiting==0 else max(0,budget-active),
            "sample_ts":float(sample_ts),"halved":halved,"reason":reason,"clean_streak":clean,
            "clean_sample_ts":last_clean,"decrease_sample_ts":last_cut}


def _resource_aimd_authority(old,sample_ts,now_ts):
    from pathlib import Path
    from datetime import datetime as _dt
    h=Path.home()/".hermes"
    if old.get("sample_ts")==sample_ts and all(type(old.get(k)) is int for k in ("capacity","active_leases","waiting_hint")):
        return old["capacity"],old["active_leases"],old["waiting_hint"]
    try:
        workers=json.loads((h/"state/workers_registry.json").read_text(encoding="utf-8")).get("workers")
        if not isinstance(workers,dict):raise ValueError("registry")
        capacity=0
        for w in workers.values():
            if not isinstance(w,dict) or w.get("team_code") not in ("exec","support","hq") or w.get("dormant") is not False:continue
            st=w.get("status")
            if st not in (None,"active","temporary_active"):continue
            if st=="temporary_active":
                ex=w.get("expires_at")
                if not isinstance(ex,str):continue
                try:
                    if _dt.fromisoformat(ex).timestamp()<=now_ts:continue
                except Exception:continue
            capacity+=1
        try:
            from zr_modules import queue_ssot_view as _qsv
            _qc=_qsv.read_counts()
            waiting=int(_qc.get("대기") or 0)
        except Exception:
            # 261227 P0 + FW-003: read_counts 실패 시 정본 queue_ssot_view._count_db()(DB 실측)로 폴백
            # 직접 DB 연결 금지(FW-003) → 공용 허용 모듈 경유. 여기서도 실패하면 바깥 except가 이전값/floor(1레인)로 받는다.
            from zr_modules import queue_ssot_view as _qsv
            _qc=_qsv._count_db()
            waiting=int(_qc.get("대기") or 0)
        # 261227 LEASE_ACTIVE_SSOT_V1: 점유는 진행중 파일 수가 아니라 임대 유효성 정본으로 센다.
        # 만료·무신호 진행중이 budget을 먹어 new_starts=0 으로 굳는 중복 상한 제거. =0 롤백.
        if os.getenv("LEASE_ACTIVE_SSOT_V1", "1") != "0":
            active=int(_qsv.active_lease_count(now=now_ts))
        else:
            active=int(_qc.get("진행중") or 0)
        if capacity<=0 and os.getenv("LOAD_GATE_POOL_FLOOR_V1","1")!="0":
            capacity=max(int(old.get("capacity") or 0),1)
        return capacity,active,waiting
    except Exception:
        # 261227 P0: 권한 조회 실패 시 이전 정상값 → 최소 floor(1레인) 폴백. LOAD_GATE_POOL_FLOOR_V1=0 이면 옛 동작(0/0) 롤백.
        if os.getenv("LOAD_GATE_POOL_FLOOR_V1","1")!="0":
            pcap=old.get("capacity");pact=old.get("active_leases");pwait=old.get("waiting_hint")
            if type(pcap) is int and type(pact) is int and type(pwait) is int and pcap>=1:
                return pcap,pact,pwait
            return 1,0,1
        return None,None,None


def _resource_timeout_event(old,now_ts):
    from pathlib import Path
    from datetime import datetime as _dt
    base=Path.home()/".hermes/state/receipts";seen=dict(old.get("timeout_watermark") or {});fresh=False
    for group in ("3m","15m","1h"):
        p=base/("hub_core038_%s.json"%group)
        try:
            st=p.stat()
            if st.st_size>65536 or st.st_mtime<=float(seen.get(group,0)) or not 0<=now_ts-st.st_mtime<=180:continue
            data=json.loads(p.read_text(encoding="utf-8"));stamp=_dt.fromisoformat(data["ts"]).timestamp()
            if not 0<=now_ts-stamp<=180:continue
            seen[group]=st.st_mtime
            for item in data.get("results",[]):
                if not isinstance(item,dict):continue
                if type(item.get("rc")) is int and (item["rc"]==124 or (item["rc"]==1 and item.get("tail")=="TimeoutExpired")) and type(item.get("ms")) is int and item["ms"]>0:fresh=True
        except Exception:continue
    return fresh,seen


def _apply_c2_batch_cap(r, now_ts):
    """261228 묶음C(C2_BATCH_V1): 15초 이내 유효한 psi_aimd_v1 표본에서 남은 예산(budget-active)과
    신규 허용량(new_starts)의 작은 값을 동적 배치 상한으로 고정한다(과다 허용 방어).
    보류(None)·기존 경로 문자열이면 손대지 않는다. 롤백: C2_BATCH_V1=0."""
    try:
        from zr_modules import c2_lock_batch as _c2lb
        if _c2lb.batch_enabled():
            _c2cap = _c2lb.batch_cap("OPTIONAL_BATCH", r, now_ts)
            if type(_c2cap) is int:
                r["c2_batch_cap"] = int(_c2cap)
                if _c2cap < int(r["new_starts"]):
                    r["new_starts_before_c2"] = int(r["new_starts"])
                    r["new_starts"] = int(_c2cap)
    except Exception:
        pass
    return r


def _apply_resource_aimd_v1(out, prev, now_ts, adaptive):
    """261227 슬롯2 단일 AIMD 기준화: LoadGateAIMD(PSI+MemAvailable) 하나가 동시 레인 예산을 정한다.

    예전 _aimd_budget_step(두 번째 AIMD)을 없애고, allowed_wip 하나에서
    resource_aimd_v1(budget·new_starts·...), max_lanes, band, blocked 를 전부 파생 발행한다.
    소비자 계약(policy/valid/budget/new_starts/sample_ts/active_leases/capacity/hard_blocked)은 그대로다.
    """
    import math
    old = prev.get("resource_aimd_v1") if isinstance(prev, dict) else {}
    old = old if isinstance(old, dict) else {}
    finite = lambda v: type(v) in (int, float) and math.isfinite(v)
    a = adaptive if isinstance(adaptive, dict) else {}
    sample = a.get("sample_ts"); cpu = a.get("cpu_some_avg10"); mem_full = a.get("memory_full_avg10")
    io_full = a.get("io_full_avg10"); io_some = _adaptive_psi_avg10("/proc/pressure/io", "some")
    mem_some = _adaptive_psi_avg10("/proc/pressure/memory", "some"); available = out.get("mem_available_mb")
    if _LoadGateAIMD is None or _aimd_read_host_sample is None:
        out["resource_aimd_v1"] = {**old, "policy": "psi_aimd_v1", "valid": False, "new_starts": 0, "reason": "MODULE_UNAVAILABLE"}
        return False
    if not all(finite(v) for v in (sample, cpu, mem_full, io_full, io_some, mem_some, available)) or not 0 <= now_ts - sample <= 15:
        out["resource_aimd_v1"] = {**old, "policy": "psi_aimd_v1", "valid": False, "new_starts": 0, "reason": "unknown_fresh_psi"}
        return False
    capacity, active, waiting = _resource_aimd_authority(old, sample, now_ts)
    if any(v is None for v in (capacity, active, waiting)):
        out["resource_aimd_v1"] = {**old, "policy": "psi_aimd_v1", "valid": False, "new_starts": 0, "reason": "unknown_lease_authority"}
        return False
    timed_out, seen = _resource_timeout_event(old, now_ts)
    hard_mem = available < MEM_AVAILABLE_LOW_MB and mem_full >= 1
    hard_nas = out.get("nas_freeze") is True and (io_some >= 15 or out.get("d_state", 0) >= 2)
    hard = bool(hard_mem or hard_nas)
    rec = _apply_aimd_psi_v1(out, prev, queued=waiting, timeout_rc124=timed_out, now_ts=now_ts)
    allowed = rec.get("allowed_wip")
    if type(allowed) is not int or allowed < 0:
        allowed = 0
    valid = rec.get("reason") not in ("MODULE_UNAVAILABLE", "ERROR_FAILSAFE")
    if valid and capacity > 0 and allowed > 0:
        budget = max(1, min(allowed, capacity))
    else:
        budget = 0
    # 261227 슬롯1(PATCH_GATE_THRESHOLDS_NO_STALL_V1 G1/G2): 안전 구간
    # (MemAvailable >= 2000MB & CPU PSI avg60 < 75%) 에서는 '개방 레인' 최소 2칸을 항상 유지한다.
    # 상한(budget)이 이미 진행중인 수(active)에 눌려 아무도 새 작업을 못 잡는 자기잠금 해소:
    # budget 을 min(capacity, max_wip, active+2)까지 끌어올린다(용량 상한 안). 롤백: GATE_NO_STALL_V1=0.
    # 261227 슬롯2 수정: 예전엔 capacity(=활성 워커 수, 23)만 보고 min(capacity, active+2) 로 올려
    #   heavy 상한(max_wip 20칸, HEAVY_20=0 이면 10칸)을 넘어 23칸까지 부풀었다(active+2 자기증폭: active 22→budget 23).
    #   개방 바닥은 반드시 heavy 상한(max_wip: HEAVY_20=20, 10_20=10, 아니면 8) 안에서만 올린다.
    _open_floor = 0
    _floor_cap = int(rec.get("max_wip") or 8)
    if valid and budget > 0 and not hard and gate_no_stall_v1_enabled():
        _c60 = rec.get("cpu_psi60")
        if (_c60 is not None and available is not None
                and float(available) >= 2000.0 and float(_c60) < 75.0):
            _want = min(int(capacity), _floor_cap, int(active) + 2)
            if _want > budget:
                _open_floor = int(_want - budget)
                budget = _want
    # 261227-LOAD-CAP1 하한 보정: 동시작업 상한(budget)이 지금 진행중인 수(active)보다 낮아지지 않게.
    #   상한이 진행중 밑이면(active>budget) 아무도 새 작업을 못 잡는 POOL_FULL 자기잠금이 된다.
    #   budget 을 active 까지(용량 안에서) 올리되 신규 시작은 늘리지 않는다(new_starts=max(0,budget-active)=0).
    #   active+2 처럼 넘겨 부풀리지 않는다(자기증폭 금지). 롤백: GATE_NO_STALL_V1=0.
    _cap_floor = 0
    if valid and budget > 0 and not hard and gate_no_stall_v1_enabled() and int(active) > budget:
        _cap_floor = int(min(int(capacity), int(active)) - budget)
        budget = int(min(int(capacity), int(active)))
    new_starts = 0 if (hard or not valid or waiting <= 0) else max(0, budget - active)
    reason = str(rec.get("reason") or "")
    psi_high = reason.startswith(("PSI_HIGH", "MEM_LOW", "TIMEOUT_RC124"))
    healthy = bool(finite(cpu) and finite(mem_some) and finite(io_some) and finite(io_full)
                   and finite(mem_full) and available is not None
                   and cpu < 7.5 and mem_full < 0.5 and io_full < 1.5 and io_some < 7.5
                   and float(available) >= 2 * MEM_AVAILABLE_LOW_MB)
    max_wip = int(rec.get("max_wip") or 8)
    r = {
        "valid": bool(valid), "policy": "psi_aimd_v1", "budget": int(budget), "new_starts": int(new_starts),
        "sample_ts": float(sample), "halved": bool(rec.get("halved") is True), "reason": reason,
        "clean_streak": int(rec.get("clean_streak") or 0),
        "clean_sample_ts": rec.get("clean_sample_ts"), "decrease_sample_ts": rec.get("decrease_ts"),
        "capacity": int(capacity), "active_leases": int(active), "waiting_hint": int(waiting),
        "cpu_psi": cpu, "mem_full_psi": mem_full, "io_some_psi": io_some, "io_full_psi": io_full,
        "mem_available_mb": available, "pressure": bool(psi_high), "hard_blocked": hard,
        "timeout_new": bool(timed_out), "timeout_watermark": seen, "healthy": healthy,
        "single_aimd_v1": True, "open_floor": int(_open_floor), "open_floor_cap": int(_floor_cap),
        "cap_floor": int(_cap_floor),
        "express_lanes": int(rec.get("express_lanes") or 0), "hold_heavy": bool(rec.get("hold_heavy") is True),
    }
    if "sample_id" in rec:
        r["sample_id"] = rec.get("sample_id")
        r["sample_reused"] = bool(rec.get("sample_reused") is True)
    _apply_c2_batch_cap(r, now_ts)   # 261228 묶음C(C2_BATCH_V1) — 롤백 C2_BATCH_V1=0
    out["resource_aimd_v1"] = r
    if not valid:
        return False
    out["max_lanes"] = int(budget)
    out["allowed_wip"] = int(budget)
    if hard_nas:
        out["band"] = "NIGHT_IO"
    elif hard_mem:
        out["band"] = "SURGE"
    elif psi_high or budget < max_wip:
        out["band"] = "HIGH"
    else:
        out["band"] = "NORMAL"
    out["blocked"] = hard
    out["allowed"] = not hard
    out["nas_freeze"] = hard_nas
    out["emergency_p0_lanes"] = 1 if hard_mem else 0
    out["reason"] = "aimd:" + reason
    return True


def load_gate_sample_id_v1_enabled(env=None):
    """261227-05 LOAD_GATE_SAMPLE_ID_V1(기본 ON): 같은 자원 샘플(동일 스냅샷) 재사용과
    새 압력 측정을 구분한다. 0 이면 종전처럼 호출 시각마다 새 표본으로 판정(1초 롤백)."""
    _env = env if env is not None else os.environ
    return _env.get("LOAD_GATE_SAMPLE_ID_V1", "1") != "0"


def _host_sample_id(sample):
    """호스트 압력 스냅샷 지문 — PSI avg10/avg60 6값 + load5.
    MemAvailable 은 read 마다 kB 단위로 흔들려 스냅샷 지문에 넣지 않는다."""
    import hashlib as _hl
    vals = (getattr(sample, "cpu_psi", None), getattr(sample, "cpu_psi60", None),
            getattr(sample, "mem_psi", None), getattr(sample, "mem_psi60", None),
            getattr(sample, "io_psi", None), getattr(sample, "io_psi60", None),
            getattr(sample, "load5", None))
    key = "|".join("" if v is None else ("%.2f" % float(v)) for v in vals)
    return _hl.sha1(key.encode("utf-8")).hexdigest()[:16]


def _sample_reuse_window_s():
    try:
        return max(0.0, float(os.environ.get("LOAD_GATE_SAMPLE_REUSE_S", "5")))
    except Exception:
        return 5.0


def _apply_aimd_psi_v1(out, prev_ls, queued=0, timeout_rc124=False, now_ts=None):
    """261227-222 → 261227 슬롯2 단일 기준화: PSI + MemAvailable 기반 AIMD(+1/x0.5) 정본 판정.

    LoadGateAIMD 하나가 동시 레인 예산(allowed_wip)을 정한다. resource_aimd_v1·max_lanes 도
    이 판정에서 파생된다(_apply_resource_aimd_v1). 대기열은 항상 열려 있고(queue_open=True),
    활성 동시성만 조절한다. 롤백: LOAD_GATE_AIMD_V1=0 → ROLLBACK_BASELINE(safe_baseline_wip).
    """
    import math
    if _LoadGateAIMD is None or _aimd_read_host_sample is None:
        rec = {"policy": "psi_aimd_v1", "allowed_wip": 0, "reason": "MODULE_UNAVAILABLE",
               "queue_open": True, "clean_streak": 0}
        out["aimd_psi_v1"] = rec
        out["allowed_wip"] = 0
        out["queue_open"] = True
        return rec
    # 261228 LOAD_GATE_HEAVY_20_V1: heavy 차선 상한 10→20칸(0 이면 직전 10칸, 10_20=0 이면 8칸 복귀).
    # 완만 회복·하드 1칸 감속(80% PSI / 1.5GB RAM)·light 20·hub_allow 2는 기존 그대로.
    _heavy_max_fn = getattr(_LoadGateAIMD, "heavy_max_wip", None)
    _ten_twenty = load_gate_10_20_v1_enabled() and gate_no_stall_v1_enabled()
    _heavy_max = int(_heavy_max_fn()) if callable(_heavy_max_fn) else (10 if _ten_twenty else 8)
    gate = _LoadGateAIMD(max_wip=_heavy_max)
    prior = prev_ls.get("aimd_psi_v1") if isinstance(prev_ls, dict) else None
    prior_w = None
    if isinstance(prior, dict):
        try:
            w = prior.get("allowed_wip")
            if type(w) is int:
                prior_w = min(max(gate.min_wip, w), gate.max_wip)
                gate.allowed_wip = prior_w
            cs = prior.get("clean_streak")
            if type(cs) is int and 0 <= cs <= gate.recovery_samples:
                gate.clean_streak = cs
            dt = prior.get("decrease_ts")
            if type(dt) in (int, float) and math.isfinite(dt):
                gate.last_decrease_ts = float(dt)
            ct = prior.get("clean_sample_ts")
            if type(ct) in (int, float) and math.isfinite(ct):
                gate.clean_sample_ts = float(ct)
            _ds = prior.get("danger_since")
            if type(_ds) in (int, float) and math.isfinite(_ds):
                gate.danger_since = float(_ds)
        except Exception:
            pass
    now_val = float(now_ts) if now_ts is not None else time.time()
    _sid_v1 = load_gate_sample_id_v1_enabled()
    _sid = None
    _reused = False
    try:
        sample = _aimd_read_host_sample(
            load1=float(out.get("load1") or 0.0),
            swap_used_mb=0.0,
            queued=max(0, int(queued or 0)),
            timeout_rc124=bool(timeout_rc124),
            work_class=str(os.environ.get("LOAD_GATE_AIMD_CLASS", "LIGHT_DET")),
        )
        if _sid_v1:
            _sid = _host_sample_id(sample)
            if (isinstance(prior, dict) and prior.get("sample_id") == _sid
                    and prior.get("valid", True) is not False and not timeout_rc124):
                try:
                    _p_age = now_val - float(prior.get("sample_ts"))
                except Exception:
                    _p_age = None
                if _p_age is not None and 0.0 <= _p_age <= _sample_reuse_window_s():
                    _reused = True
        d = gate.step(sample, now=now_val)
        try:
            _express_lanes = int(gate.express_lanes(sample))
        except Exception:
            _express_lanes = 0
        rec = {"policy": "psi_aimd_v1", "allowed_wip": int(d.allowed_wip), "reason": str(d.reason),
               "queue_open": bool(d.queue_open), "clean_streak": int(d.clean_streak),
               "hold_heavy": bool(getattr(d, "hold_heavy", False)),
               "express_lanes": _express_lanes,
               "cpu_psi": sample.cpu_psi, "mem_psi": sample.mem_psi, "io_psi": sample.io_psi,
               "cpu_psi60": sample.cpu_psi60, "mem_psi60": sample.mem_psi60, "io_psi60": sample.io_psi60,
               "mem_available_mb": sample.mem_available_mb, "queued": int(sample.queued),
               "halved": bool(prior_w is not None and int(d.allowed_wip) < prior_w),
               "decrease_ts": gate.last_decrease_ts, "clean_sample_ts": gate.clean_sample_ts,
               "danger_since": getattr(d, "danger_since", None),
               "max_wip": gate.max_wip, "min_wip": gate.min_wip, "sample_ts": now_val}
        if _sid_v1:
            rec["sample_id"] = _sid
            rec["sample_reused"] = bool(_reused)
        if (_reused and type(prior.get("allowed_wip")) is int
                and int(d.allowed_wip) >= int(prior["allowed_wip"])):
            # 261227-05: 같은 자원 샘플 재사용 = 새 압력 측정이 아니다.
            # 같은 스냅샷을 새 표본으로 다시 세어 허용량이 또 깎이거나(급감) 건강 표본으로
            # 또 세지 않게, 직전 판정을 그대로 유지한다. 더 깎는 새 압력만 통과한다.
            _pcs = prior.get("clean_streak")
            rec.update({
                "allowed_wip": int(prior["allowed_wip"]),
                "reason": str(prior.get("reason") or d.reason),
                "queue_open": bool(prior.get("queue_open", True)),
                "clean_streak": int(_pcs) if type(_pcs) is int else 0,
                "hold_heavy": bool(prior.get("hold_heavy") is True),
                "halved": False,
                "decrease_ts": prior.get("decrease_ts"),
                "clean_sample_ts": prior.get("clean_sample_ts"),
                "danger_since": prior.get("danger_since"),
                "sample_ts": float(prior.get("sample_ts")),
            })
    except Exception as exc:
        rec = {"policy": "psi_aimd_v1", "allowed_wip": 0, "reason": "ERROR_FAILSAFE",
               "queue_open": True, "clean_streak": 0, "error": str(exc)[:120], "sample_ts": now_val}
    out["aimd_psi_v1"] = rec
    out["allowed_wip"] = rec["allowed_wip"]
    out["queue_open"] = rec["queue_open"]
    out["hold_heavy"] = bool(rec.get("hold_heavy") is True)
    out["express_lanes"] = int(rec.get("express_lanes") or 0)
    return rec


# ══════════════════ 261230 부품Top3: cpu_psi_brake → load_gate allowed 판정 ══════════════════
#  cpu_psi_brake.should_defer(heavy=True) 1줄 연결 — 3분 평균 CPU PSI(avg300) 히스테리시스 브레이크.
#  defer 면 heavy 차선 판정만 allowed=False·blocked=True 로 닫고 out['cpu_psi_brake'] 에 근거를 남긴다.
#  실패는 열린 쪽(기존 판정 그대로) · 경량(light) 차선과 합성 입력 시험은 건드리지 않는다.
#  롤백(1초): CPU_PSI_BRAKE_V1=0 (이 훅 기준 기본 ON — 미설정이면 켠 것으로 본다).
_CPU_PSI_BRAKE_HOOK_DEFAULT_ON = True


def cpu_psi_brake_hook_on(env=None):
    """이 훅의 스위치: CPU_PSI_BRAKE_V1=0/false/off/no 만 끔. 미설정 = ON."""
    _e = os.environ if env is None else env
    v = _e.get("CPU_PSI_BRAKE_V1")
    if v is None:
        return _CPU_PSI_BRAKE_HOOK_DEFAULT_ON
    return str(v).strip().lower() not in ("0", "false", "off", "no")


def _cpu_psi_brake_heavy(out, lane=None):
    """heavy 차선 allowed 판정부에 cpu_psi_brake.should_defer(heavy=True) 를 1줄로 얹는다."""
    try:
        if out.get("allowed") is False or out.get("blocked") is True:
            return None  # 이미 차단 — 기존 판정을 덮지 않는다
        if str(lane or "heavy").strip().lower() == "light":
            return None
        if not cpu_psi_brake_hook_on():
            return None
        import cpu_psi_brake as _cpb
        _prev = os.environ.get("CPU_PSI_BRAKE_V1")
        if _prev is None:
            os.environ["CPU_PSI_BRAKE_V1"] = "1"   # 훅 기본 ON(cpu_psi_brake 자체 기본은 0)
        try:
            defer, why = _cpb.should_defer(heavy=True)
        finally:
            if _prev is None:
                os.environ.pop("CPU_PSI_BRAKE_V1", None)
        rec = {"defer": bool(defer), "why": str(why)[:200]}
        out["cpu_psi_brake"] = rec
        if defer:
            out["allowed"] = False
            out["blocked"] = True
            out["reason"] = "psi_brake:" + str(out.get("reason") or "")
        return rec
    except Exception:
        return None


def _pressure_step(prev, now, sample, cpu300, load5, budget):
    """Two sustained entry and recovery thresholds. Never relax the existing gate."""
    hot = (cpu300 >= 30 or sample['cpu_psi60'] >= 40 or
           load5 >= 8 or sample['io_psi'] >= 25)
    severe = (cpu300 >= 50 or load5 >= 14 or
              (sample['cpu_psi60'] >= 65 and sample['cpu_psi'] >= 80))
    level = prev.get('level', 0)
    cool = (cpu300 <= 35 and sample['cpu_psi60'] <= 45 and load5 <= 10
            and sample['io_psi'] <= 15) if level == 2 else (
            cpu300 <= 20 and sample['cpu_psi60'] <= 25 and load5 <= 6
            and sample['io_psi'] <= 15)
    direction = 1 if level < 2 and (severe if level else hot) else (
        -1 if level and cool and not severe else 0)
    fresh = 0 <= now - prev.get('ts', now) <= 90
    since = prev['since'] if fresh and direction and direction == prev.get('dir') else now
    cap = prev.get('cap', budget)
    last = prev.get('changed', now)
    if now < last:
        last = now
    if direction and now - since >= (90 if direction > 0 else 180):
        level += direction
        if direction > 0:
            cap = max(1, min(cap, budget) // 2)
        else:
            cap += 1
        last, direction, since = now, 0, now
    elif not level and now - last >= 120:
        cap += 1
        last = now
    if not level and not prev.get('limited', False):
        cap = budget
    cap = min(cap, sample.get('max_wip') or budget)
    return dict(level=level, dir=direction, since=since, ts=now, changed=last,
                cap=cap, limited=bool(level or cap < budget), cpu300=cpu300, load5=load5)


def _pressure_apply(out, prev, now):
    if os.getenv('ADAPTIVE_SCHED_CANARY', '1') != '1':
        return
    try:
        sample = out['aimd_psi_v1']
        with open('/proc/pressure/cpu') as f:
            cpu300 = float(f.readline().split('avg300=')[1].split()[0])
        state = _pressure_step(prev.get('pressure_window') or {}, now, sample,
                               cpu300, os.getloadavg()[1], out['allowed_wip'])
        out['pressure_window'] = state
        if 0 <= (sample.get('mem_available_mb') if sample.get('mem_available_mb') is not None else 1500) < 1500:
            out['allowed_wip'] = 0
            return
        base = out['allowed_wip']
        out['allowed_wip'] = min(base, state['cap'])
        if state['level'] and 0 < out['allowed_wip'] < base:
            out['aged_wip'] = out['allowed_wip'] + 1
    except (OSError, ValueError, IndexError, TypeError, KeyError):
        return  # original gate remains authoritative


def _dynamic_load_step(prev, now, cores, load5, psi300):
    same_scope = prev.get("cores") == cores
    deferred = bool(prev.get("deferred"))
    since = prev.get("cool_since")
    gap = now - prev.get("ts", now)
    if load5 >= 1.5 * cores or psi300 >= 30:
        deferred, since = True, None
    elif deferred and load5 <= 0.75 * cores and psi300 <= 15:
        if since is None or not same_scope or not 0 <= gap <= 360 or now < since:
            since = now
        if now - since >= 300:
            deferred, since = False, None
    else:
        since = None
    return dict(deferred=deferred, cool_since=since, ts=now,
                cores=cores, load5=load5, cpu300=psi300)


def _dynamic_load_apply(out, prev, now):
    import math

    previous = prev.get("dynamic_load_v2") or {}
    try:
        with open("/sys/devices/system/cpu/online", encoding="ascii") as f:
            online = f.read().strip()
        cores = sum(int(last or first) - int(first) + 1
                    for span in online.split(",")
                    for first, _, last in [span.partition("-")])
        with open("/proc/pressure/cpu", encoding="ascii") as f:
            psi = float(f.readline().split("avg300=")[1].split()[0])
        load5 = os.getloadavg()[1]
        if cores <= 0 or not math.isfinite(load5) or load5 < 0 or not 0 <= psi <= 100:
            raise ValueError("invalid host sample")
        out["dynamic_load_v2"] = _dynamic_load_step(previous, now, cores, load5, psi)
    except (OSError, ValueError, IndexError, TypeError):
        out["dynamic_load_v2"] = dict(deferred=bool(previous.get("deferred")),
                                      cool_since=None, ts=now, sample_error=True)


def _aged_gate(g, meta, now):
    from datetime import datetime
    if not g or not g.get('aged_wip') or os.getenv('ADAPTIVE_SCHED_CANARY','1') != '1':
        return g
    try:
        start = max(datetime.fromisoformat(str(meta[k]).replace('Z','+00:00')).timestamp()
                    for k in ('created','returned_at','released_at','resume_after') if meta.get(k))
    except (ValueError, OSError, OverflowError):
        return g
    if now - start >= 1800 and not g.get('blocked') and g.get('queue_open', True):
        return dict(g, allowed_wip=g['aged_wip'], aging_boost=True)
    return g


def _check_inner(persist=True, load1=None, d_count=None, rng=None, iowait_pct=None, hhmm=None, swap_rate_per_s=None, mem_available_mb=None, swap_pressure_since=None, now_ts=None, express=False, kind=None, tier=None, lane=None):
    real_adaptive_input = all(v is None for v in (load1, d_count, iowait_pct, swap_rate_per_s, mem_available_mb, now_ts))
    _lane = resolve_lane(express=express, kind=kind, tier=tier, lane=lane)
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
        "max_lanes": 2 if band == "SURGE" else (3 if band == "NIGHT_IO" else (6 if band == "HIGH" else 10)),
        "reason": reason,
        "jitter_s": jitter_s,
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now_ts)),
    }
    if ssot_on:
        out["lane_ssot_v1"] = True
        out["swap_high_streak"] = swap_high_streak
        out["swap_high_sustained"] = bool(swap_high_sustained)
        out["swap_high_streak_ts"] = (round(float(sample_ts), 3) if swap_high_streak > 0 else None)
    # C1-AIMD → 261227 슬롯2: 단일 AIMD(LoadGateAIMD)가 동시 레인 예산을 정한다.
    # persist=False 호출도 같은 판정을 계산하되 상태는 쓰지 않는다(단일 기준 유지, 진동 방지).
    _aimd_on = os.environ.get("LOAD_GATE_RESOURCE_AIMD_V1", "1") != "0" and os.environ.get("LOAD_GATE_AIMD_V1", "1") != "0"
    adaptive = {}
    if _aimd_on or os.environ.get("LOAD_GATE_ADAPTIVE_LANES_V1", "1") == "1":
        adaptive = _adaptive_lane_cap_v1(out, prev_ls, now_ts, real_adaptive_input, swap_sample_valid)
        out["adaptive_lane_v1"] = adaptive
        if not _aimd_on and adaptive["applied"]:
            out["max_lanes"] = adaptive["desired_max_lanes"]
    _aimd_applied = False
    if _aimd_on and real_adaptive_input:
        _aimd_applied = _apply_resource_aimd_v1(out, prev_ls, now_ts, adaptive)
    if not _aimd_applied:
        _apply_sticky(out, prev_ls, now_ts, load1)
    if not _aimd_on:
        # Explicit rollback is safe-stop for new dispatch, not old fixed-cap bypass.
        out["resource_aimd_v1"]={"policy":"psi_aimd_v1","valid":False,"new_starts":0,"budget":0,"reason":"rollback_safe_stop","clean_streak":0}
        out["max_lanes"]=0
    if "allowed_wip" not in out:
        # AIMD 미적용(명시 입력·롤백·엔진 없음)일 때도 단일 판정 필드는 항상 발행한다.
        _ra = out.get("resource_aimd_v1") if isinstance(out.get("resource_aimd_v1"), dict) else {}
        if not _ra and isinstance(prev_ls.get("resource_aimd_v1"), dict):
            _ra = prev_ls.get("resource_aimd_v1")
        _queued_hint = _ra.get("waiting_hint")
        if type(_queued_hint) is not int or _queued_hint < 0:
            _queued_hint = 0
        _apply_aimd_psi_v1(out, prev_ls, queued=_queued_hint, timeout_rc124=(_ra.get("timeout_new") is True), now_ts=now_ts)
    # 261230 부품Top3: 실측 입력일 때만 heavy 차선에 PSI 브레이크 1줄(합성 입력 시험·기존 판정 무손상).
    if real_adaptive_input:
        _cpu_psi_brake_heavy(out, _lane)
    out["backoff_s"] = _compute_backoff_s(out)
    # 261229-223: AIMD 경로에서도 band/max_lanes 지속 시작 시각을 남긴다(회수 대기 몇 분째인지 관측).
    try:
        _prev_b = str(prev_ls.get("band") or "")
        _prev_bs = prev_ls.get("band_since_ts")
        _prev_bs = float(_prev_bs) if _prev_bs is not None else None
        if _prev_b == str(out.get("band") or "") and _prev_bs is not None and 0.0 <= now_ts - _prev_bs <= 86400.0:
            out.setdefault("band_since_ts", round(_prev_bs, 3))
        else:
            out.setdefault("band_since_ts", round(float(now_ts), 3))
        _prev_lanes = prev_ls.get("max_lanes")
        _prev_lc = prev_ls.get("lanes_changed_ts")
        _prev_lc = float(_prev_lc) if _prev_lc is not None else None
        if _prev_lanes == out.get("max_lanes") and _prev_lc is not None and 0.0 <= now_ts - _prev_lc <= 86400.0:
            out.setdefault("lanes_changed_ts", round(_prev_lc, 3))
        else:
            out.setdefault("lanes_changed_ts", round(float(now_ts), 3))
        _ra_obs = out.get("resource_aimd_v1") if isinstance(out.get("resource_aimd_v1"), dict) else {}
        if type(_ra_obs.get("active_leases")) is int and type(out.get("max_lanes")) is int:
            out.setdefault("aimd_over_subscribed", bool(_ra_obs["active_leases"] >= out["max_lanes"]))
    except Exception:
        pass
    if gate_no_stall_v1_enabled() and _lane == "heavy":
        out["lane"] = "heavy"
    if _lt and bool(out.get("blocked")) != prev_blocked:
        _lt.log_event("load_gate", "block" if out.get("blocked") else "resume",
                      round(float(load1), 2), f"{out.get('band')}:{out.get('reason')}")
    if real_adaptive_input and _aimd_applied and _lane != "light":
        _adaptive_sched_stagger_apply(out, prev_ls, now_ts)  # 261230 canary stagger — 보물A-2 기본 ON(롤백 ADAPTIVE_SCHED_CANARY=0 → no-op)
        _sh_v1 = _adaptive_sched_shadow_v1(out, prev_ls, now_ts, lane=_lane)
        if isinstance(_sh_v1, dict):
            out["adaptive_sched_shadow_v1"] = _sh_v1
        _pressure_apply(out, prev_ls, now_ts)
    elif prev_ls.get('pressure_window') and os.getenv('ADAPTIVE_SCHED_CANARY', '1') == '1':
        out['pressure_window'] = prev_ls['pressure_window']
    if real_adaptive_input and _lane != "light" and os.getenv("DYNAMIC_LOAD_GATE_V2", "0") == "1":
        _dynamic_load_apply(out, prev_ls, now_ts)
    if persist:
        _write_state_compat("load:state", LOAD_STATE_PATH, out)
        _write_state_compat("load:gate", STATE, out)
    if _lane == "light":
        apply_light_lane(out, out.get("express_lanes"), out.get("mem_available_mb"))
        if real_adaptive_input and _aimd_applied:
            _sh_l = _adaptive_sched_shadow_v1(out, prev_ls, now_ts, lane=_lane)
            if isinstance(_sh_l, dict):
                out["adaptive_sched_shadow_v1"] = _sh_l
    return out




def herd_cut_v1_enabled(env=None):
    """261231 HERD_CUT_V1(기본 꺼짐=0): 동시 기동 폭주 시 짧은 공유 스냅샷 + 지터 백오프.
    롤백(1초): HERD_CUT_V1=0 또는 ENV=0 → 기존 load_gate 동작 100% 유지."""
    _env = env if env is not None else os.environ
    if str(_env.get("ENV", "1")).strip() == "0":
        return False
    return str(_env.get("HERD_CUT_V1", "0")).strip().lower() in ("1", "true", "on", "yes")


def _herd_snap_path():
    p = str(os.environ.get("LOAD_GATE_HERD_SNAP_PATH") or "").strip()
    if p:
        return p
    if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK):
        return "/dev/shm/load_gate_herd_snap_v1.json"
    return os.path.join(os.path.expanduser("~/.hermes/state"), "load_gate_herd_snap_v1.json")


def _herd_ttl_s():
    try:
        v = float(os.environ.get("LOAD_GATE_HERD_TTL_S", "3.0"))
    except (TypeError, ValueError):
        v = 3.0
    return max(0.5, min(15.0, v))


def _herd_jitter_s(rng=None, now_ts=None):
    try:
        cap = float(os.environ.get("LOAD_GATE_HERD_JITTER_MAX_S", "2.0"))
    except (TypeError, ValueError):
        cap = 2.0
    cap = max(0.0, min(10.0, cap))
    if cap <= 0.0:
        return 0.0
    r = rng if rng is not None else random.Random(f"{os.getpid()}:{int((now_ts or time.time()) * 10)}")
    return round(r.uniform(min(0.05, cap), cap), 2)


def _herd_apply_jitter(payload, age_s, rng=None, now_ts=None):
    out = dict(payload)
    j = _herd_jitter_s(rng=rng, now_ts=now_ts)
    try:
        cur_j = float(out.get("jitter_s") or 0.0)
    except (TypeError, ValueError):
        cur_j = 0.0
    out["jitter_s"] = round(max(cur_j, j), 2)
    try:
        bo = float(out.get("backoff_s") or 0.0)
    except (TypeError, ValueError):
        bo = 0.0
    if out.get("blocked") is True or bo > 0.0:
        out["backoff_s"] = round(bo + j, 2)
    out["herd_cut_v1"] = {"hit": True, "age_s": round(max(0.0, float(age_s)), 3), "jitter_s": j}
    return out


def _herd_read_snap(now_ts, dyn_v2):
    try:
        with open(_herd_snap_path(), "r", encoding="utf-8") as f:
            rec = json.load(f)
        if not isinstance(rec, dict) or bool(rec.get("dyn_v2")) != bool(dyn_v2):
            return None, None
        ts = float(rec.get("snap_ts"))
        age = float(now_ts) - ts
        if age < 0.0 or age > _herd_ttl_s():
            return None, None
        payload = rec.get("payload")
        if not _is_valid_load_payload(payload):
            return None, None
        return payload, age
    except Exception:
        return None, None


def _herd_write_snap(now_ts, payload, dyn_v2):
    if not _is_valid_load_payload(payload):
        return False
    try:
        path = _herd_snap_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "%s.tmp.%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"snap_ts": round(float(now_ts), 3), "dyn_v2": bool(dyn_v2), "payload": payload},
                      f, ensure_ascii=False)
        os.replace(tmp, path)
        return True
    except Exception:
        return False




# ══════════════ 270102 PARALLEL_UNBLOCK_C_V1: 단일 동시성 읽기 경로(read-only) ══════════════
#   auto_assign(_intake_limit/_assign_budget) · ticket_wake_core(_wake_quota_from_gate) ·
#   gemini_worker_2(_aimd_allow_gw) · state_wake(drain width) · qb_claim(ONE_TICKET/차선) 이
#   각자 계산하던 '새로 시작할 칸'을 이 함수 하나로 읽는다. 새 모듈·새 파일·쓰기 0.
#   롤백(1초): PARALLEL_CONCURRENCY_VIEW_V1=0 → 소비자들이 옛 계산으로 그대로 돌아간다.
def concurrency_view(gate=None, who=None, state_dir=None, env=None):
    """동시성 정본 읽기(read-only). gate(dict)가 있으면 그 판정을, 없으면 state/load_state.json 을 읽는다.
    반환 키: ok, source, band, allowed, blocked, budget(=allowed_wip), active_leases, new_starts,
              ai_valid, ai_reason, capacity, waiting_hint, heavy_cap, express_lanes,
              adaptive_state, heavy_allow, worker, worker_cap, worker_cap_source. 예외 없음."""
    _env = env if env is not None else os.environ
    _sd = state_dir or os.path.expanduser("~/.hermes/state")
    out = {"ok": False, "source": "none", "band": None, "allowed": None, "blocked": None,
           "budget": 0, "active_leases": None, "new_starts": 0, "ai_valid": False, "ai_reason": "",
           "capacity": None, "waiting_hint": None, "heavy_cap": None, "express_lanes": None,
           "adaptive_state": None, "heavy_allow": None, "worker": who,
           "worker_cap": 1, "worker_cap_source": "default"}
    try:
        if isinstance(gate, dict) and gate:
            g = gate; out["source"] = "gate"
        else:
            with open(os.path.join(_sd, "load_state.json"), encoding="utf-8") as fh:
                g = json.load(fh)
            out["source"] = "load_state.json"
        ra = g.get("resource_aimd_v1") if isinstance(g.get("resource_aimd_v1"), dict) else {}
        out["band"] = g.get("band")
        out["allowed"] = g.get("allowed")
        out["blocked"] = g.get("blocked")
        _b = ra.get("budget") if type(ra.get("budget")) is int else g.get("allowed_wip")
        out["budget"] = int(_b) if type(_b) is int and _b >= 0 else 0
        out["active_leases"] = ra.get("active_leases") if type(ra.get("active_leases")) is int else None
        out["capacity"] = ra.get("capacity") if type(ra.get("capacity")) is int else None
        out["waiting_hint"] = ra.get("waiting_hint") if type(ra.get("waiting_hint")) is int else None
        out["ai_valid"] = ra.get("valid") is True
        out["hard_blocked"] = ra.get("hard_blocked") is True
        out["ai_reason"] = str(ra.get("reason") or "")
        _ns = ra.get("new_starts")
        out["new_starts"] = max(0, int(_ns)) if (out["ai_valid"] and type(_ns) is int and g.get("allowed") is not False) else 0
        out["heavy_cap"] = g.get("heavy_cap") if type(g.get("heavy_cap")) is int else None
        out["express_lanes"] = g.get("express_lanes") if type(g.get("express_lanes")) is int else None
        out["ok"] = True
    except Exception as exc:
        out["error"] = type(exc).__name__
        g = None
    try:
        if out["heavy_cap"] is None and isinstance(g, dict):
            import lane_cap as _lc_cv
            _caps = _lc_cv.two_lane_caps(g=g) or {}
            if _caps.get("enabled"):
                out["heavy_cap"] = _caps.get("heavy_cap")
                if out["express_lanes"] is None:
                    out["express_lanes"] = _caps.get("light_cap")
    except Exception:
        pass
    try:
        with open(os.path.join(_sd, "adaptive_sched_shadow.json"), encoding="utf-8") as fh:
            _st = json.load(fh)
        out["adaptive_state"] = _st.get("state")
        _al = _st.get("allow") if isinstance(_st.get("allow"), dict) else {}
        if _al:
            out["heavy_allow"] = {"heavy_cpu": int(_al.get("heavy_cpu") or 0), "heavy_io": int(_al.get("heavy_io") or 0)}
    except Exception:
        pass
    try:
        out["worker_cap"], out["worker_cap_source"] = worker_concurrency_cap(who, state_dir=_sd, env=_env)
    except Exception:
        pass
    return out


def worker_concurrency_cap(who, state_dir=None, env=None):
    """작업자 1명이 동시에 쥘 수 있는 '검증된 실행기' 수. workers_registry.json.concurrency_limit 만 믿는다.
    없음·1미만 → 1(직렬). 상한 PARALLEL_WORKER_CAP_MAX(기본 2)로 티켓 독점(hoarding)을 막는다."""
    _env = env if env is not None else os.environ
    w = str(who or "").strip().lower()
    if not w:
        return 1, "no_who"
    try:
        _p = os.path.join(state_dir or os.path.expanduser("~/.hermes/state"), "workers_registry.json")
        with open(_p, encoding="utf-8") as fh:
            reg = json.load(fh)
        workers = reg.get("workers") if isinstance(reg, dict) else {}
        ent = (workers or {}).get(w) or (workers or {}).get(str(who).strip())
        if not isinstance(ent, dict):
            for _nm, _e in (workers or {}).items():
                if isinstance(_e, dict) and w in [str(x).lower() for x in (_e.get("aliases") or [])]:
                    ent = _e; break
        cl = ent.get("concurrency_limit") if isinstance(ent, dict) else None
        if type(cl) is int and cl >= 1:
            try:
                mx = max(1, int(_env.get("PARALLEL_WORKER_CAP_MAX", "2")))
            except Exception:
                mx = 2
            return min(cl, mx), "registry.concurrency_limit"
    except Exception:
        pass
    return 1, "default"


def check(persist=True, load1=None, d_count=None, rng=None, iowait_pct=None, hhmm=None,
          swap_rate_per_s=None, mem_available_mb=None, swap_pressure_since=None, now_ts=None,
          express=False, kind=None, tier=None, lane=None):
    """단일 작성자 래퍼. 잠금을 못 잡으면 직전 확정 상태를 그대로 돌려준다
    (동시 호출이 각자 판정해 문을 여닫는 진동 방지). 롤백: LOAD_GATE_STICKY_V1=0
    261227 GATE_NO_STALL_V1: express/kind/tier/lane 이 경량·0토큰(1차선)이면 독립 light 차선 판정을 돌려준다."""
    # 261227 슬롯1: light/express 차선 판정은 정본(heavy) 상태를 덮어쓰지 않는다(읽기 전용 파생).
    _lane = resolve_lane(express=express, kind=kind, tier=tier, lane=lane)
    if _lane == "light":
        persist = False
    _herd_on = (herd_cut_v1_enabled()
                and all(v is None for v in (load1, d_count, iowait_pct, swap_rate_per_s, mem_available_mb, swap_pressure_since)))
    _herd_now = (float(now_ts) if now_ts is not None else time.time()) if _herd_on else 0.0
    _dyn_v2 = (os.getenv("DYNAMIC_LOAD_GATE_V2", "0") == "1") if _herd_on else False
    if _herd_on:
        _snap, _age = _herd_read_snap(_herd_now, _dyn_v2)
        if _snap is not None:
            _out = _herd_apply_jitter(_snap, _age, rng=rng, now_ts=_herd_now)
            if _lane == "light":
                apply_light_lane(_out, _out.get("express_lanes"), _out.get("mem_available_mb"))
            return _out
    if not persist or not _sticky_enabled():
        _res = _check_inner(persist, load1, d_count, rng, iowait_pct, hhmm,
                            swap_rate_per_s, mem_available_mb, swap_pressure_since, now_ts,
                            express=express, kind=kind, tier=tier, lane=lane)
        if _herd_on and _lane != "light":
            _herd_write_snap(_herd_now, _res, _dyn_v2)
        return _res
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
                prev = _herd_apply_jitter(prev, 0.0, rng=rng, now_ts=_herd_now) if _herd_on else dict(prev)
                prev["sticky_lock_busy"] = True
                if _lane == "light":
                    apply_light_lane(prev, prev.get("express_lanes"), prev.get("mem_available_mb"))
                return prev
            return _check_inner(False, load1, d_count, rng, iowait_pct, hhmm,
                                swap_rate_per_s, mem_available_mb, swap_pressure_since, now_ts,
                                express=express, kind=kind, tier=tier, lane=lane)
        try:
            _res = _check_inner(persist, load1, d_count, rng, iowait_pct, hhmm,
                                swap_rate_per_s, mem_available_mb, swap_pressure_since, now_ts,
                                express=express, kind=kind, tier=tier, lane=lane)
            if _herd_on and _lane != "light":
                _herd_write_snap(_herd_now, _res, _dyn_v2)
            return _res
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
            lf.close()
    except Exception:
        return _check_inner(persist, load1, d_count, rng, iowait_pct, hhmm,
                            swap_rate_per_s, mem_available_mb, swap_pressure_since, now_ts,
                            express=express, kind=kind, tier=tier, lane=lane)


def load_gate_recover_v1_enabled(env=None):
    """261228 LOAD_GATE_RECOVER_V1 (#151, 기본 ON): 회수로 빈 슬롯(allowed_wip>active_leases)이 생겼으면
    압박 백오프(15초)를 건너뛴다. =0 이면 직전 동작 그대로(1초 롤백).
    하드 차단 60초·wip<=0·heavy 20 상한은 건드리지 않는다."""
    _env = env if env is not None else os.environ
    return str(_env.get("LOAD_GATE_RECOVER_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _recover_free_slot_v1(out):
    """회수 직후 빈 슬롯 판정: valid 예산(allowed_wip)보다 실제 점유(active_leases)가 작으면 빈 레인이 있다."""
    if not load_gate_recover_v1_enabled():
        return False
    wip = out.get("allowed_wip")
    ra = out.get("resource_aimd_v1")
    if type(wip) is not int or wip < 1 or not isinstance(ra, dict) or ra.get("valid") is not True:
        return False
    active = ra.get("active_leases")
    return type(active) is int and 0 <= active < wip


def _compute_backoff_s(out):
    """실행기(timer_hub·supervisor_core·zero_token_runner) 공용 백오프(초).

    차단(hard) 이면 60초, PSI 과압박·타임아웃·판정불가 이면 15초, 정상이면 0.
    261227 LOAD_GATE_PSI_TUNE_V1: 완화 모드에서 allowed_wip>=2로 여유 레인이 남은 PSI 압박
    (중간 단계)은 15초 백오프를 걸지 않는다. 진짜 과부하(allowed_wip=1)만 기존 15초 유지.
    실행기는 이 값이 0 보다 크면 새 작업을 그만큼 미룬다(단일 기준).
    """
    try:
        if out.get("blocked") is True or out.get("allowed") is False:
            return round(float(LOAD_GATE_BACKOFF_BLOCKED_S), 1)
        wip = out.get("allowed_wip")
        if type(wip) is int and wip <= 0:
            return round(float(LOAD_GATE_BACKOFF_BLOCKED_S), 1)
        r = str(out.get("reason") or "")
        _tune_ok = (os.environ.get("LOAD_GATE_PSI_TUNE_V1", "1") != "0"
                    and type(wip) is int and wip >= 2)
        for _p in ("aimd:PSI_HIGH", "aimd:MEM_LOW", "aimd:TIMEOUT_RC124", "aimd:UNKNOWN", "aimd:ERROR", "aimd:MODULE_UNAVAILABLE"):
            if r.startswith(_p):
                if _tune_ok and _p in ("aimd:PSI_HIGH", "aimd:MEM_LOW", "aimd:TIMEOUT_RC124"):
                    return 0.0
                # 261228 LOAD_GATE_RECOVER_V1 (#151): 회수 직후 빈 슬롯이 있으면 15초 과도 대기를 건너뛴다.
                if _p in ("aimd:PSI_HIGH", "aimd:MEM_LOW", "aimd:TIMEOUT_RC124") and _recover_free_slot_v1(out):
                    return 0.0
                return round(float(LOAD_GATE_BACKOFF_CONGESTED_S), 1)
        ra = out.get("resource_aimd_v1") if isinstance(out.get("resource_aimd_v1"), dict) else {}
        rr = str(ra.get("reason") or "")
        if ra and ra.get("valid") is not True and rr != "rollback_safe_stop":
            # PSI 판정 불가(unknown_fresh_psi 등) → 안전하게 짧은 백오프
            return round(float(LOAD_GATE_BACKOFF_CONGESTED_S), 1)
        return 0.0
    except Exception:
        return 0.0


def admission(g=None, now_ts=None):
    """모든 실행기가 보는 단일 입구 판정(load_gate.check() 결과 하나만 사용).

    - lane_cap      : AIMD 동시 레인 상한 (allowed_wip, max_lanes 중 작은 값)
    - active_leases : 지금 점유 중인 티켓 레인 수
    - free_lanes    : 새 티켓 작업을 시작해도 되는 여유(cap - active)
    - backoff_s     : 지금 새 작업을 미뤄야 할 초 (0 이면 정상)
    - blocked       : hard 차단(메모리·NAS 동결) 여부
    - allow         : 차단도 백오프도 아니고 free_lanes > 0
    """
    if not isinstance(g, dict) or "allowed_wip" not in g:
        g = check(persist=False)
    def _uint(v):
        return v if type(v) is int and v >= 0 else 0
    lane = str(g.get("lane") or ("light" if g.get("express") is True else "heavy")).strip().lower()
    is_light = lane in ("light", "express")
    wip = _uint(g.get("allowed_wip"))
    if is_light and _uint(g.get("express_lanes")) > 0:
        wip = _uint(g.get("express_lanes"))
    ml = g.get("max_lanes")
    cap = min(wip, ml) if type(ml) is int and ml >= 0 else wip
    ra = g.get("resource_aimd_v1") if isinstance(g.get("resource_aimd_v1"), dict) else {}
    # 261227 GATE_NO_STALL_V1 2차선: light 차선은 heavy 활성 레인 수와 독립이다.
    active = 0 if is_light else _uint(ra.get("active_leases"))
    blocked = bool(g.get("blocked")) or g.get("allowed") is False or g.get("queue_open") is False
    try:
        backoff = float(g.get("backoff_s") or 0.0)
    except Exception:
        backoff = 0.0
    live = live_lane_count(now_ts, lane=("light" if is_light else "heavy"))
    deferred = (not is_light and os.getenv("DYNAMIC_LOAD_GATE_V2", "0") == "1"
                and (g.get("dynamic_load_v2") or {}).get("deferred") is True)
    free = 0 if blocked or deferred or cap <= 0 else max(0, cap - active - live)
    try:
        jitter = float(g.get("jitter_s") or 0.0)
    except Exception:
        jitter = 0.0
    return {"allow": (not blocked) and backoff <= 0.0 and free > 0,
            "lane": lane, "express": bool(is_light),
            "lane_cap": cap, "allowed_wip": wip, "active_leases": active, "live_lanes": live,
            "free_lanes": free,
            **({"dynamic_deferred": True} if deferred else {}),
            "blocked": blocked, "backoff_s": backoff, "jitter_s": jitter,
            "band": g.get("band"), "reason": str(g.get("reason") or ""),
            "queue_open": bool(g.get("queue_open", True))}


def summary(g=None, now_ts=None, express=False, kind=None, tier=None, lane=None):
    """수용능력 한눈 요약: 기존 admission 필드는 그대로 두고 세 숫자를 분리해 싣는다.

    261227-09 LOAD_GATE_CAP_SPLIT_V1(기본 ON):
      - configured_max : 설정된 최대 레인 수(정적 상한: heavy 20칸(HEAVY_20=0 이면 10칸)/8칸, light 차선이면 20/8칸)
      - active_leases  : 지금 점유 중인 티켓 작업권 수(진행중 티켓 레인)
      - actual_running : 실제로 살아있는 실행 수 = active_leases + live_lanes(살아있는 PID 비티켓 레인)
    기존 필드(lane_cap·allowed_wip·active_leases·live_lanes·free_lanes·blocked·backoff_s·...)는 무손상.
    롤백: LOAD_GATE_CAP_SPLIT_V1=0 → admission 필드만 돌려준다.
    """
    if not isinstance(g, dict) or "allowed_wip" not in g:
        g = check(persist=False, express=express, kind=kind, tier=tier, lane=lane)
    adm = admission(g, now_ts=now_ts)
    if not load_gate_cap_split_v1_enabled():
        return adm
    out = dict(adm)
    ra = g.get("resource_aimd_v1") if isinstance(g.get("resource_aimd_v1"), dict) else {}
    active = adm.get("active_leases")
    if type(active) is not int or active < 0:
        active = int(ra.get("active_leases") or 0) if type(ra.get("active_leases")) is int else 0
    live = adm.get("live_lanes")
    if type(live) is not int or live < 0:
        live = 0
    out["configured_max"] = int(configured_max_lanes(lane=str(adm.get("lane") or "").strip().lower()))
    out["active_leases"] = int(active)
    out["actual_running"] = int(active) + int(live)
    out["cap_split_v1"] = True
    return out


def _lane_dir():
    return os.environ.get("LOAD_GATE_LANE_DIR") or AIMD_LANE_DIR


def _lane_path(name):
    return os.path.join(_lane_dir(), str(name) + ".json")


def _pid_alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def live_lane_count(now_ts=None, exclude="", lane=None):
    """지금 살아있는 비(非)티켓 레인 수(timer_hub 버킷·zero_token_runner 등). 죽은 pid·오래된 파일은 치운다.

    261227 슬롯1: 레인 기록의 "lane"("light"/"heavy") 으로 차선별 계산.
      lane="heavy" → 경량(light) 레인 파일은 빼고 센다(독립 차선 · Express 가 heavy 자리를 잡아먹지 않음).
      lane="light" → light 레인 파일만 센다. lane=None 이면 전부(기존 호환).
    """
    now = time.time() if now_ts is None else float(now_ts)
    d = _lane_dir()
    try:
        names = os.listdir(d)
    except Exception:
        return 0
    n = 0
    for fn in names:
        if not fn.endswith(".json") or fn.startswith("."):
            continue
        if exclude and fn == str(exclude) + ".json":
            continue
        p = os.path.join(d, fn)
        try:
            rec = _read_json(p)
            pid = rec.get("pid")
            ts = float(rec.get("ts") or 0)
            if not _pid_alive(pid) or now - ts > AIMD_LANE_STALE_S or now - ts < -60:
                try:
                    os.remove(p)
                except Exception:
                    pass
                continue
            _rk = str(rec.get("lane") or "heavy").lower()
            if lane == "heavy" and _rk == "light":
                continue
            if lane == "light" and _rk != "light":
                continue
            n += 1
        except Exception:
            continue
    return n


def lane_acquire(name, g=None, now_ts=None, lane=None):
    """timer_hub 버킷 같은 실행기가 AIMD 단일 기준으로 레인 1개를 점유한다.

    반환: granted(bool), why(str), backoff_s(float), lane_cap(int), live(int)
    g 를 안 주면 check(persist=True, lane=lane) 로 판정한다.
    261227 슬롯1: lane="light" 를 주면 경량·0토큰 Express 차선(heavy 스로틀 우회)으로 점유한다.
    """
    now = time.time() if now_ts is None else float(now_ts)
    try:
        if g is None:
            g = check(persist=True, lane=lane)
    except Exception as exc:
        return {"granted": False, "why": "load_gate_error:" + type(exc).__name__, "backoff_s": 0.0, "lane_cap": 0, "live": 0}
    adm = admission(g, now_ts=now)
    _lane_kind = str(adm.get("lane") or "heavy")
    live = live_lane_count(now, exclude=name, lane=_lane_kind)
    if adm["blocked"]:
        return {"granted": False, "why": "blocked:" + adm["reason"], "backoff_s": max(adm["backoff_s"], 1.0), "lane_cap": adm["lane_cap"], "live": live}
    if adm["backoff_s"] > 0:
        return {"granted": False, "why": "backoff:" + adm["reason"], "backoff_s": adm["backoff_s"], "lane_cap": adm["lane_cap"], "live": live}
    if adm.get("dynamic_deferred"):
        return {"granted": False, "why": "dynamic_load_v2", "backoff_s": 15.0,
                "lane_cap": adm["lane_cap"], "live": live}
    cap = int(adm["lane_cap"])
    # 비(非)티켓 레인(허브 버킷)은 AIMD 예산 안에서만: 261227 LOAD_GATE_10_20_V1 최소 2레인 보장(0 이면 직전 1).
    _hub_min = 2 if (load_gate_10_20_v1_enabled() and gate_no_stall_v1_enabled()) else 1
    hub_allow = max(_hub_min, cap - int(adm.get("active_leases") or 0)) if cap > 0 else 0
    if cap <= 0 or live >= hub_allow:
        return {"granted": False, "why": "lane_full:%d/%d" % (live, hub_allow), "backoff_s": 0.0, "lane_cap": cap, "live": live}
    try:
        os.makedirs(_lane_dir(), exist_ok=True)
        p = _lane_path(name)
        tmp = p + ".tmp.%d" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"name": name, "pid": os.getpid(), "ts": now, "reason": adm["reason"],
                       "lane": _lane_kind}, fh)
        os.replace(tmp, p)
    except Exception as exc:
        return {"granted": False, "why": "lane_reg_error:" + type(exc).__name__, "backoff_s": 0.0, "lane_cap": cap, "live": live}
    return {"granted": True, "why": "ok:" + adm["reason"], "backoff_s": 0.0, "lane_cap": cap, "live": live}


def lane_release(name):
    try:
        os.remove(_lane_path(name))
    except Exception:
        pass


def raw_loads():
    """측정 전용 원시 (load1, load5, load15). 부하 판단·차단은 check(persist=False) 정본을 쓴다. 261227."""
    return os.getloadavg()


if __name__ == "__main__":
    _cli = _parse_cli_args(sys.argv[1:])
    if "--summary" in sys.argv[1:]:
        print(json.dumps(summary(express=_cli["express"], kind=_cli["kind"], tier=_cli["tier"], lane=_cli["lane"]), ensure_ascii=False))
    else:
        print(json.dumps(check(express=_cli["express"], kind=_cli["kind"], tier=_cli["tier"], lane=_cli["lane"]), ensure_ascii=False))
