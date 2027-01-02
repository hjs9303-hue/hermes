# Ticket 261219-Z7331: silent failure detected (failed_units=1(timer-hub-core038-1h.service))
#!/usr/bin/env python3
"""load_thresholds.py — 부하 게이트 임계값 정본 (2026-12-21 갈래D 수리).

층위(목적이 달라 숫자가 다른 것은 정상, 단 한 곳에서만 정한다):
  깨우기(load_gate)      load1>=4.0 차단 / <=2.5 재개   — 새 일꾼을 깨우지 않음
  화면검수(pre_deploy)   load1>6.0(=코어3x2) 시작 금지  — 렌더 검수 자체가 무거움
  레인상한(lane_cap)     <=6 전원 / 6~10 절반 / >10 긴급만
  선점(queue_board)      load1>10 일반 선점 차단        — 레인상한 off 구간과 동일(옛 12 폐기: 레인상한에 가려 발동 불가였음)
  무거운작업(server_lock) load1>=10 신규 시작 연기       — 선점 상한과 동일선
  동적워커(dynamic)      base15를 메모리/iowait로 8~22 조정 — 이미 도는 워커의 주기 건너뜀(신규 깨우기와 다름)
  2027-01-02 TOP②: 동적 상한 정본 DYNAMIC_LIMIT_POLICY + 권장 동시 작업 수 모의 계산 simulate_recommended_concurrency()
  (롤백: LOAD_LIMIT_SIM_V1=0 → 정본 참조·모의 계산 비활성, dynamic_load_limit 은 옛 식 그대로)
  2027-01-02 SEC③: DYNAMIC_LIMIT_POLICY['hysteresis'] + dynamic_load_limit_hysteresis()
  — 부하 악화(상한 하락)는 즉시, 회복(상한 상승)은 여유 마진을 넘을 때만 허용
  (롤백: LOAD_HYST_V1=0 → prev_limit 가 있어도 기존 식 그대로)

발동 기록: ~/.hermes/state/load_gate_events.jsonl (전환·차단만, 매 검사마다 쌓지 않음)
fail-open 금지: 부하를 못 읽으면 통과가 아니라 차단 쪽으로 판정하고 기록한다.
"""
import json, os, time
from pathlib import Path

def _policy_high():
    """config/load_policy.json 이 load5 정본이면 그 상한(load5_max)을 쓴다."""
    try:
        p = json.loads((Path.home() / ".hermes/config/load_policy.json").read_text(encoding="utf-8"))
        if isinstance(p, dict) and str(p.get("metric") or "load5") == "load5" and p.get("load5_max"):
            return float(p["load5_max"])
    except Exception:
        pass
    return None

_POLICY_HIGH = _policy_high()
WAKE_HIGH = float(os.environ.get("LOAD_GATE_HIGH", str(_POLICY_HIGH if _POLICY_HIGH is not None else "6.5")))
WAKE_LOW = float(os.environ.get("LOAD_GATE_LOW", "5.0"))
D_HIGH = int(os.environ.get("LOAD_GATE_D_HIGH", "3"))
D_LOW = int(os.environ.get("LOAD_GATE_D_LOW", "1"))
RENDER_MAX = float(os.environ.get("LOAD_RENDER_MAX", "16.0"))      # 코어3 x2
LANE_FULL_MAX = float(os.environ.get("LANE_CAP_FULL_MAX", "22"))
LANE_HALF_MAX = float(os.environ.get("LANE_CAP_HALF_MAX", "28"))
CLAIM_MAX = float(os.environ.get("LOAD_CLAIM_MAX", "28"))         # = LANE_HALF_MAX
HEAVY_MIN = float(os.environ.get("LOAD_HEAVY_MIN", "24"))
DYNAMIC_BASE = 15.0
EVENTS = Path.home() / ".hermes/state/load_gate_events.jsonl"

# ══════════════════════════════════════════════════════════════════════════════
# 270102 TOP② (LOAD_LIMIT_SIM_V1): 분산/하드코딩된 동적 부하 임계값을 이 한 곳으로 모은다.
#   - DYNAMIC_LIMIT_POLICY: dynamic_load_limit.get_load_limit 이 참조하는 정본
#   - SIM_CONCURRENCY_POLICY + simulate_recommended_concurrency(): CPU load·PSI·RAM 여유 기반
#     권장 동시 작업 수 모의 계산(읽기 전용·상태 무변경, CLI `--simulate`)
#   - 롤백: LOAD_LIMIT_SIM_V1=0 → dynamic_load_limit 이 옛 하드코딩 식 그대로 동작, 모의 계산 비활성
# ══════════════════════════════════════════════════════════════════════════════

def load_limit_sim_enabled(env=None):
    """270102 TOP② 스위치. LOAD_LIMIT_SIM_V1=0 이면 정본 참조·모의 계산을 끈다(1초 롤백)."""
    _env = env if env is not None else os.environ
    return str(_env.get("LOAD_LIMIT_SIM_V1", "1")).strip() != "0"

# 2027-01-02 이전 dynamic_load_limit.get_load_limit 식 그대로(순서대로 첫 일치 적용).
DYNAMIC_LIMIT_POLICY = {
    "base": DYNAMIC_BASE,
    "min": 8.0,
    "max": 22.0,
    "note": "mem/iowait 조건 순서대로 첫 일치 적용 · floor/ceil 적용 후 반환",
    "tiers": (
        {"name": "penalty_low", "match": "any", "mem_below_gb": 2.0, "iowait_above_pct": 30.0, "delta": -5.0, "floor": 8.0, "ceil": None},
        {"name": "penalty_mid", "match": "any", "mem_below_gb": 3.0, "iowait_above_pct": 20.0, "delta": -3.0, "floor": 10.0, "ceil": None},
        {"name": "bonus_high", "match": "all", "mem_at_least_gb": 5.0, "iowait_below_pct": 10.0, "delta": 6.0, "floor": None, "ceil": 22.0},
        {"name": "bonus_warm", "match": "all", "mem_at_least_gb": 4.0, "iowait_below_pct": 15.0, "delta": 4.0, "floor": None, "ceil": 20.0},
    ),
    # 270102 SEC③: 부하 상승(악화) vs 회복(완화) 임계값 분리.
    #   회복 판정은 메모리 여유를 recovery_mem_factor 만큼, iowait 를 recovery_iowait_factor 만큼 불리하게 본다.
    "hysteresis": {
        "enabled": True,
        "recovery_mem_factor": 0.80,
        "recovery_iowait_factor": 1.25,
        "note": "악화(하락)는 즉시 · 회복(상승)은 여유 마진을 넘을 때만 · LOAD_HYST_V1=0 롤백",
    },
}

SIM_CONCURRENCY_POLICY = {
    "max_concurrency": 10,      # load_gate NORMAL 밴드 레인 상한과 같은 눈금
    "psi_cpu_soft_pct": 30.0,
    "psi_cpu_hard_pct": 60.0,
    "psi_mem_soft_pct": 10.0,
    "psi_mem_hard_pct": 30.0,
    "mem_min_mb": 512.0,        # 바닥선(3트랙 가드 floor 와 동일)
    "mem_tight_mb": 1024.0,
    "mem_low_mb": 2048.0,
}


def _tier_matches(tier, mem_gb, iowait_pct):
    checks = []
    if tier.get("mem_below_gb") is not None:
        checks.append(mem_gb < float(tier["mem_below_gb"]))
    if tier.get("mem_at_least_gb") is not None:
        checks.append(mem_gb >= float(tier["mem_at_least_gb"]))
    if tier.get("iowait_above_pct") is not None:
        checks.append(iowait_pct > float(tier["iowait_above_pct"]))
    if tier.get("iowait_below_pct") is not None:
        checks.append(iowait_pct < float(tier["iowait_below_pct"]))
    if not checks:
        return False
    if str(tier.get("match") or "all") == "any":
        return any(checks)
    return all(checks)


def load_hyst_enabled(env=None):
    """270102 SEC③ 히스테리시스 스위치. LOAD_HYST_V1=0 이면 회복 마진 없이 기존 식 그대로(1초 롤백)."""
    _env = env if env is not None else os.environ
    return str(_env.get("LOAD_HYST_V1", "1")).strip() != "0"


def _dynamic_load_limit_raw(base=None, mem_gb=None, iowait_pct=None):
    """DYNAMIC_LIMIT_POLICY 단일 임계값 식(히스테리시스 없는 원 계산)."""
    pol = DYNAMIC_LIMIT_POLICY
    b = float(pol["base"] if base is None else base)
    if mem_gb is None or iowait_pct is None:
        return b
    for tier in pol["tiers"]:
        if _tier_matches(tier, float(mem_gb), float(iowait_pct)):
            v = round(b + float(tier["delta"]), 1)
            if tier.get("floor") is not None:
                v = max(float(tier["floor"]), v)
            if tier.get("ceil") is not None:
                v = min(float(tier["ceil"]), v)
            return float(v)
    return b


def dynamic_load_limit_hysteresis(base=None, mem_gb=None, iowait_pct=None, prev_limit=None):
    """히스테리시스(부하 상승 vs 회복 임계값 분리) — 읽기 전용 순수 계산.

    - 악화(계산값이 직전 상한보다 낮아짐)는 즉시 반영한다.
    - 회복(계산값이 직전 상한보다 높아짐)은 메모리/iowait 에 회복 마진을 적용해 한 번 더 계산하고,
      그 값도 직전 상한을 넘을 때만 올린다. 못 넘으면 직전 상한을 유지한다.
    - prev_limit 가 None 이면 상태가 없으므로 기존 식 그대로(첫 계산).
    - LOAD_HYST_V1=0 이면 prev_limit 가 있어도 기존 식 그대로(롤백).
    """
    raw = _dynamic_load_limit_raw(base=base, mem_gb=mem_gb, iowait_pct=iowait_pct)
    if prev_limit is None or mem_gb is None or iowait_pct is None or not load_hyst_enabled():
        return raw
    prev = float(prev_limit)
    if raw <= prev:
        return raw  # 악화·동일은 즉시 반영
    hyst = DYNAMIC_LIMIT_POLICY.get("hysteresis") or {}
    rec_mem = float(mem_gb) * float(hyst.get("recovery_mem_factor", 0.80))
    rec_iow = float(iowait_pct) * float(hyst.get("recovery_iowait_factor", 1.25))
    raw_on_recovery = _dynamic_load_limit_raw(base=base, mem_gb=rec_mem, iowait_pct=rec_iow)
    if raw_on_recovery > prev:
        return raw  # 회복 마진까지 통과해야 상한을 올린다
    return prev  # 회복 보류(직전 상한 유지)


def dynamic_load_limit_value(base=None, mem_gb=None, iowait_pct=None, prev_limit=None):
    """정본 DYNAMIC_LIMIT_POLICY 로 동적 부하 상한을 계산한다(2027-01-02 load 통일).
    dynamic_load_limit.get_load_limit 이 이 함수를 부른다. 못 계산하면 base.
    prev_limit 를 주면 히스테리시스(악화 즉시·회복 완만) 적용(LOAD_HYST_V1=0 롤백)."""
    return dynamic_load_limit_hysteresis(base=base, mem_gb=mem_gb, iowait_pct=iowait_pct, prev_limit=prev_limit)


def hysteresis_thresholds():
    """부하 상승(진입) vs 회복(해제) 임계값을 표로 돌려준다(진단·단위테스트용, 읽기 전용)."""
    hyst = DYNAMIC_LIMIT_POLICY.get("hysteresis") or {}
    mf = float(hyst.get("recovery_mem_factor", 0.80))
    wf = float(hyst.get("recovery_iowait_factor", 1.25))
    out = {}
    for t in DYNAMIC_LIMIT_POLICY["tiers"]:
        d = {}
        if t.get("mem_below_gb") is not None:
            d["enter_mem_below_gb"] = float(t["mem_below_gb"])
            d["exit_mem_at_least_gb"] = round(float(t["mem_below_gb"]) / mf, 2)
        if t.get("iowait_above_pct") is not None:
            d["enter_iowait_above_pct"] = float(t["iowait_above_pct"])
            d["exit_iowait_at_most_pct"] = round(float(t["iowait_above_pct"]) / wf, 2)
        if t.get("mem_at_least_gb") is not None:
            d["enter_mem_at_least_gb"] = float(t["mem_at_least_gb"])
            d["exit_mem_below_gb"] = round(float(t["mem_at_least_gb"]) * mf, 2)
        if t.get("iowait_below_pct") is not None:
            d["enter_iowait_below_pct"] = float(t["iowait_below_pct"])
            d["exit_iowait_at_least_pct"] = round(float(t["iowait_below_pct"]) * wf, 2)
        out[t["name"]] = d
    return out


def _read_psi_some_avg10(kind):
    """ /proc/pressure/{kind} 의 some avg10(%). 없거나 못 읽으면 None(읽기 전용). """
    try:
        with open("/proc/pressure/%s" % kind, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("some "):
                    for tok in line.split():
                        if tok.startswith("avg10="):
                            return float(tok.split("=", 1)[1])
    except Exception:
        return None
    return None


def simulate_recommended_concurrency(*, load=None, mem_mb=None, cpu_psi=None, mem_psi=None,
                                      io_psi=None, limit=None):
    """현재 CPU load·PSI·RAM 여유로 권장 동시 작업 수를 모의 계산한다(읽기 전용·상태 무변경).

    - 롤백: LOAD_LIMIT_SIM_V1=0 → 계산하지 않고 enabled=False 반환.
    - load/mem_mb/cpu_psi/mem_psi/io_psi 를 주면 그 값으로 계산(단위테스트용), None 이면 현재값 측정.
    - CPU load 는 정본 깨우기 상한 WAKE_HIGH 대비 비율로 축소, CPU·메모리 PSI 와 RAM 여유로 추가 축소.
    - 부하/메모리를 못 읽으면 fail-closed(권장 0). PSI 는 못 읽으면 그 항목만 건너뛴다.
    """
    if not load_limit_sim_enabled():
        return {"enabled": False, "ok": False, "read_only": True, "recommended": None,
                "reason": "LOAD_LIMIT_SIM_V1=0 (롤백)"}
    pol = SIM_CONCURRENCY_POLICY
    if load is None:
        load = load_value()
    if mem_mb is None:
        mem_mb = mem_available_mb()
    if cpu_psi is None:
        cpu_psi = _read_psi_some_avg10("cpu")
    if mem_psi is None:
        mem_psi = _read_psi_some_avg10("memory")
    if io_psi is None:
        io_psi = _read_psi_some_avg10("io")
    lim = float(WAKE_HIGH if limit is None else limit)
    steps = []
    out = {
        "enabled": True, "ok": False, "read_only": True, "recommended": None,
        "max_concurrency": int(pol["max_concurrency"]),
        "inputs": {
            "load": None if load is None else round(float(load), 2),
            "load_limit": round(lim, 2),
            "cpu_psi_avg10": cpu_psi, "mem_psi_avg10": mem_psi, "io_psi_avg10": io_psi,
            "mem_available_mb": mem_mb,
        },
        "steps": steps, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    if load is None or mem_mb is None:
        out["reason"] = "load_unreadable_fail_closed" if load is None else "mem_unreadable_fail_closed"
        out["recommended"] = 0
        return out
    load = float(load)
    mem_mb = float(mem_mb)
    cap = int(pol["max_concurrency"])
    steps.append("base=%d" % cap)
    if lim <= 0 or load >= lim:
        cap = 0
        steps.append("load %g>=%g -> 0" % (load, lim))
    else:
        scaled = int(round(pol["max_concurrency"] * (1.0 - load / lim)))
        cap = max(1, min(cap, scaled))
        steps.append("load %g/%g -> %d" % (load, lim, cap))
    if cpu_psi is not None:
        cpu_psi = float(cpu_psi)
        if cpu_psi >= float(pol["psi_cpu_hard_pct"]):
            cap = min(cap, 1)
            steps.append("cpu_psi %g>=%g -> %d" % (cpu_psi, pol["psi_cpu_hard_pct"], cap))
        elif cpu_psi >= float(pol["psi_cpu_soft_pct"]):
            cap = min(cap, max(1, cap // 2))
            steps.append("cpu_psi %g>=%g -> %d" % (cpu_psi, pol["psi_cpu_soft_pct"], cap))
    if mem_psi is not None:
        mem_psi = float(mem_psi)
        if mem_psi >= float(pol["psi_mem_hard_pct"]):
            cap = min(cap, 1)
            steps.append("mem_psi %g>=%g -> %d" % (mem_psi, pol["psi_mem_hard_pct"], cap))
        elif mem_psi >= float(pol["psi_mem_soft_pct"]):
            cap = min(cap, max(1, cap // 2))
            steps.append("mem_psi %g>=%g -> %d" % (mem_psi, pol["psi_mem_soft_pct"], cap))
    if mem_mb < float(pol["mem_min_mb"]):
        cap = 0
        steps.append("mem %g<%gMB -> 0" % (mem_mb, pol["mem_min_mb"]))
    elif mem_mb < float(pol["mem_tight_mb"]):
        cap = min(cap, 1)
        steps.append("mem %g<%gMB -> %d" % (mem_mb, pol["mem_tight_mb"], cap))
    elif mem_mb < float(pol["mem_low_mb"]):
        cap = min(cap, 2)
        steps.append("mem %g<%gMB -> %d" % (mem_mb, pol["mem_low_mb"], cap))
    out["ok"] = True
    out["recommended"] = max(0, min(int(pol["max_concurrency"]), int(cap)))
    out["reason"] = "ok"
    return out

def load1():
    """(값, 오류). 못 읽으면 (None, 사유) — 호출부는 차단 쪽으로 판정한다. 261227: load_gate 정본."""
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0), ""
    except Exception as e:
        return None, f"{type(e).__name__}:{e}"


def policy():
    """config/load_policy.json 정본 (metric=load5, load5_max, heavy_only, exempt_workers)."""
    try:
        p = Path.home() / ".hermes/config/load_policy.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def load_value():
    """policy.metric(기본 load5)에 따른 현재 부하값. 못 읽으면 None. 261227: load_gate 정본."""
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0)
    except Exception:
        return None


def is_exempt_worker(name):
    """경량 API/문서 일꾼(keyring* 등)은 부하 게이트에서 면제(policy.exempt_workers)."""
    pol = policy()
    if pol.get("heavy_only") is False:
        return True
    exempt = set(pol.get("exempt_workers") or []) | {"keyring", "keyring_2", "keyring_3", "keyring_5"}
    return str(name or "").strip() in exempt

def log_event(gate, action, load=None, detail=""):
    try:
        EVENTS.parent.mkdir(parents=True, exist_ok=True)
        with EVENTS.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                "gate": gate, "action": action,
                                "load1": load, "detail": str(detail)[:200]},
                               ensure_ascii=False) + "\n")
    except Exception:
        pass

def table():
    return [
        ("깨우기 load_gate", f">={WAKE_HIGH} 차단 / <={WAKE_LOW} 재개 (D>={D_HIGH})"),
        ("화면검수 pre_deploy", f">{RENDER_MAX} 시작 금지"),
        ("레인상한 lane_cap", f"<={LANE_FULL_MAX} 전원 / ~{LANE_HALF_MAX} 절반 / >{LANE_HALF_MAX} 긴급만"),
        ("선점 queue_board", f">{CLAIM_MAX} 일반 차단 (prio0/1 통과)"),
        ("무거운작업 server_lock", f">={HEAVY_MIN} 신규 시작 연기"),
        ("동적워커 dynamic_load_limit", f"base{DYNAMIC_BASE} 메모리/iowait 조정 {DYNAMIC_LIMIT_POLICY['min']:g}~{DYNAMIC_LIMIT_POLICY['max']:g}"),
    ]

# ══════════════════════════════════════════════════════════════════════════════
# 84탄-A (2026-12-25): 동적 3트랙 적응형 가드 — can_run(task_kind)
#   cloud_api : CPU 부하 면제, MemAvailable >= 512MB 바닥선, 전역 동시 캡 6(레인당 2)
#   light     : MemAvailable >= 768MB AND (여유 RAM >= 1GB OR CPU idle >= 15%), 전역 캡 3
#   heavy     : MemAvailable >= 1.5GB + 전역 flock 1개, 전역 캡 1, P0 자동통과 없음
#   1시간 이상 스킵된 티켓은 임계를 바닥선(512MB)까지 완화하되, 바닥선과 heavy flock=1 은
#   절대 완화하지 않는다.
#   롤백: ADAPTIVE_GUARD_V1=0 (옛 별칭 ENABLE_DYNAMIC_3TRACK=0) → 레거시(항상 허용)
# ══════════════════════════════════════════════════════════════════════════════

_GUARD_DEFAULTS = {
    "floor_mem_mb": 512.0,
    "relax_after_sec": 3600,
    "tracks": {
        "cloud_api": {"min_mem_mb": 512.0, "global_cap": 6, "lane_cap": 2, "cpu_exempt": True},
        "light": {"min_mem_mb": 768.0, "alt_mem_mb": 1024.0, "alt_cpu_idle_pct": 15.0, "global_cap": 3},
        "heavy": {"min_mem_mb": 1536.0, "global_cap": 1, "flock": 1},
    },
}
_GUARD_TRACKS = ("cloud_api", "light", "heavy")
_CPU_IDLE_CACHE = {"at": 0.0, "pct": None}


def guard_enabled():
    v = os.environ.get("ADAPTIVE_GUARD_V1")
    if v is None:
        v = os.environ.get("ENABLE_DYNAMIC_3TRACK", "1")
    return str(v).strip() != "0"


def guard_conf():
    """load_policy.json 의 adaptive_guard 설정(없으면 기본값)."""
    try:
        pol = policy()
        raw = pol.get("adaptive_guard") if isinstance(pol, dict) else None
    except Exception:
        raw = None
    conf = json.loads(json.dumps(_GUARD_DEFAULTS))
    if isinstance(raw, dict):
        for k in ("floor_mem_mb", "relax_after_sec"):
            if isinstance(raw.get(k), (int, float)):
                conf[k] = float(raw[k])
        for tr, d in (raw.get("tracks") or {}).items():
            if tr in conf["tracks"] and isinstance(d, dict):
                conf["tracks"][tr].update({k: v for k, v in d.items() if isinstance(v, (int, float, bool))})
    return conf


def guard_state_dir():
    p = os.environ.get("ADAPTIVE_GUARD_DIR")
    return Path(p) if p else (Path.home() / ".hermes/state/adaptive_guard")


def _slot_dir(track):
    return guard_state_dir() / "slots" / track


def _heavy_lock_path():
    return guard_state_dir() / "heavy.lock"


def mem_available_mb(meminfo="/proc/meminfo"):
    """MemAvailable(MB). 못 읽으면 None — 호출부는 차단 쪽(fail-closed)으로 판정한다."""
    try:
        with open(meminfo, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return round(float(line.split()[1]) / 1024.0, 1)
    except Exception:
        return None
    return None


def cpu_idle_pct(sample_sec=0.15, force=False):
    """직전 샘플 대비 CPU idle %. /proc/stat 을 못 읽으면 None. 5초 캐시."""
    now_t = time.time()
    if not force and _CPU_IDLE_CACHE["pct"] is not None and (now_t - _CPU_IDLE_CACHE["at"]) < 5.0:
        return _CPU_IDLE_CACHE["pct"]
    def _read():
        with open("/proc/stat", "r", encoding="utf-8") as fh:
            parts = fh.readline().split()
        vals = [float(x) for x in parts[1:]]
        idle = vals[3] + (vals[4] if len(vals) > 4 else 0.0)
        return idle, sum(vals)
    try:
        i1, t1 = _read()
        if sample_sec > 0:
            time.sleep(sample_sec)
        i2, t2 = _read()
        dt = t2 - t1
        if dt <= 0:
            pct = None
        else:
            pct = max(0.0, min(100.0, 100.0 * (i2 - i1) / dt))
    except Exception:
        pct = None
    _CPU_IDLE_CACHE["at"] = time.time()
    _CPU_IDLE_CACHE["pct"] = pct
    return pct


def _pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    return Path("/proc/%d" % pid).exists()


def _slot_count(track, prune=True):
    """살아있는 slot 파일 수(전역 동시 실행 캡). 죽은 PID slot 은 정리한다."""
    d = _slot_dir(track)
    if not d.is_dir():
        return 0
    n = 0
    for p in list(d.glob("*.slot")):
        try:
            pid = int(p.name.split("__")[1])
        except Exception:
            pid = 0
        if _pid_alive(pid):
            n += 1
        elif prune:
            try:
                p.unlink()
            except OSError:
                pass
    if prune and n == 0:
        try:
            if not any(d.iterdir()):
                d.rmdir()
        except OSError:
            pass
    return n


def acquire_slot(track, cap=None, pid=None, tag=None):
    """전역 동시 캡 slot 1개 예약. 꽉 찼으면 None."""
    if cap is not None and _slot_count(track) >= int(cap):
        return None
    d = _slot_dir(track)
    d.mkdir(parents=True, exist_ok=True)
    use_pid = os.getpid() if pid is None else int(pid)
    sp = d / ("%s__%d__%s.slot" % (track, use_pid, tag or (str(time.time_ns()) + "_" + str(os.urandom(2).hex()))))
    try:
        sp.write_text(json.dumps({"pid": use_pid, "track": track, "at": time.time()}), encoding="utf-8")
        return sp
    except OSError:
        return None


def release_slot(track, slot_path=None, pid=None):
    try:
        d = _slot_dir(track)
        if slot_path is not None:
            Path(slot_path).unlink(missing_ok=True)
            return True
        if pid is not None and d.is_dir():
            for p in d.glob("%s__%d__*.slot" % (track, int(pid))):
                p.unlink(missing_ok=True)
            return True
    except OSError:
        pass
    return False


def _heavy_lock_busy():
    """전역 heavy flock 1개가 다른 프로세스에 잡혀 있는지(Non-blocking 시험)."""
    import fcntl
    lp = _heavy_lock_path()
    try:
        lp.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lp, "a+")
    except OSError:
        return True  # 못 열면 보수적으로 막는다
    try:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        return False
    finally:
        fh.close()


def acquire_heavy_lock():
    """heavy 트랙 전역 flock 1개를 잡는다. 잡으면 열린 fd(해제용), 못 잡으면 None."""
    import fcntl
    lp = _heavy_lock_path()
    try:
        lp.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lp, "a+")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.write("%d %s\n" % (os.getpid(), time.strftime("%Y-%m-%dT%H:%M:%S")))
        fh.flush()
        return fh
    except OSError:
        try:
            fh.close()
        except Exception:
            pass
        return None


def release_heavy_lock(fh):
    try:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        fh.close()
        return True
    except Exception:
        return False


def _ts_of(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("Z", "+00:00")
    try:
        from datetime import datetime as _dt
        d = _dt.fromisoformat(s)
        if d.tzinfo is None:
            d = d.astimezone()
        return d.timestamp()
    except Exception:
        return None


def _is_relaxed(skipped_since, now_ts, conf):
    ts = _ts_of(skipped_since)
    if ts is None:
        return False
    return (now_ts - ts) >= float(conf.get("relax_after_sec", 3600))


def can_run(task_kind="light", *, ticket=None, priority=None, skipped_since=None, now=None,
            reserve=False, mem_mb=None, idle_pct=None):
    """동적 3트랙 가드. 반환 dict: {allowed, track, reason, mem_available_mb, cpu_idle_pct,
    active, cap, relaxed, legacy, floor_mem_mb, slot?}

    ADAPTIVE_GUARD_V1=0 이면 legacy=True, allowed=True (예전 동작 그대로 · 1초 롤백).
    메모리를 못 읽으면 fail-closed(allowed=False).
    """
    kind = str(task_kind or "light").strip().lower().replace("-", "_")
    if kind in ("cloud", "api", "cloudapi"):
        kind = "cloud_api"
    if kind not in _GUARD_TRACKS:
        kind = "light"
    out = {"allowed": False, "track": kind, "reason": "", "legacy": False, "relaxed": False,
           "mem_available_mb": None, "cpu_idle_pct": None, "active": None, "cap": None,
           "floor_mem_mb": 512.0, "ticket": str(ticket or ""), "priority": priority}
    if not guard_enabled():
        out.update(allowed=True, legacy=True, reason="ADAPTIVE_GUARD_V1=0 레거시")
        return out
    conf = guard_conf()
    floor = float(conf.get("floor_mem_mb", 512.0))
    out["floor_mem_mb"] = floor
    tconf = conf["tracks"].get(kind) or {}
    mem = mem_available_mb() if mem_mb is None else float(mem_mb)
    out["mem_available_mb"] = None if mem is None else round(mem, 1)
    if mem is None:
        out["reason"] = "mem_unreadable_fail_closed"
        return out
    now_ts = time.time() if now is None else float(now)
    relaxed = _is_relaxed(skipped_since, now_ts, conf)
    out["relaxed"] = relaxed
    if mem < floor:  # 바닥선 512MB 는 어떤 트랙도 완화하지 않는다
        out["reason"] = "mem_below_floor(%d<%dMB)" % (int(mem), int(floor))
        return out
    cap = int(tconf.get("global_cap", 1))
    if kind == "cloud_api":
        pass  # CPU 부하 면제
    elif kind == "light":
        need = float(tconf.get("min_mem_mb", 768.0))
        if relaxed:
            need = floor
        idle = cpu_idle_pct() if idle_pct is None else float(idle_pct)
        out["cpu_idle_pct"] = None if idle is None else round(idle, 1)
        alt_mem = float(tconf.get("alt_mem_mb", 1024.0))
        alt_idle = float(tconf.get("alt_cpu_idle_pct", 15.0))
        if mem < need:
            out["reason"] = "light_mem(%d<%dMB)" % (int(mem), int(need))
            return out
        alt_ok = (mem >= alt_mem) or (idle is not None and idle >= alt_idle)
        if not alt_ok and not relaxed:  # 1시간 스킵 완화 시엔 바닥선만 본다
            out["reason"] = "light_alt_fail(mem< %dMB & idle< %d%%)" % (int(alt_mem), int(alt_idle))
            return out
    else:  # heavy
        need = float(tconf.get("min_mem_mb", 1536.0))
        if relaxed:
            need = floor
        if mem < need:
            out["reason"] = "heavy_mem(%d<%dMB)" % (int(mem), int(need))
            return out
        cap = 1  # heavy flock=1 은 완화 금지
        if _heavy_lock_busy():
            out["reason"] = "heavy_flock_busy"
            return out
    active = _slot_count(kind)
    out["active"], out["cap"] = active, cap
    if active >= cap:
        out["reason"] = "global_cap(%d/%d)" % (active, cap)
        return out
    if reserve:
        sp = acquire_slot(kind, cap=cap)
        if sp is None:
            out["reason"] = "global_cap(%d/%d)" % (_slot_count(kind), cap)
            return out
        out["slot"] = str(sp)
    out["allowed"] = True
    out["reason"] = "ok"
    return out


def guard_status():
    """현재 3트랙 판정 요약(진단용, slot 예약 없음)."""
    return {"enabled": guard_enabled(), "mem_available_mb": mem_available_mb(),
            "tracks": {k: can_run(k) for k in _GUARD_TRACKS}}


if __name__ == "__main__":
    import sys
    if "--simulate" in sys.argv:
        print(json.dumps(simulate_recommended_concurrency(), ensure_ascii=False, indent=2))
        raise SystemExit(0)
    l, err = load1()
    print(f"load1={l} {err}")
    for k, v in table():
        print(f"- {k}: {v}")
    print(f"- 3트랙 가드: ADAPTIVE_GUARD_V1={'0(레거시)' if not guard_enabled() else '1'} · MemAvailable={mem_available_mb()}MB")
    for _tk, _res in guard_status()["tracks"].items():
        print(f"    {_tk}: allowed={_res['allowed']} reason={_res['reason']} cap={_res['cap']} active={_res['active']}")
