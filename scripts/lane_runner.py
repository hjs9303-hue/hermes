import json, os, random, re, subprocess, sys, time
from pathlib import Path

# 261226-321: 신규 FREE/NVIDIA 모델 레인 진입을 최신 정본 load_state(load_gate)의
# allowed·band·max_lanes 와 일치시킨다. (롤백: LANE_LOAD_ADMISSION_V1=0)
#   - fresh(기본 180초) load_state.json 만 신뢰. stale/missing/invalid → 0 (fail-closed)
#   - NORMAL → 정본 상한(lane_cap) 이내 / HIGH → 2 이내 / SURGE·NIGHT_IO → 0
#   - 긴급 무토큰 P0 는 별도 경로 그대로 — 여기서 우회를 새로 만들지 않는다.
LANE_LOAD_ADMISSION_V1 = os.environ.get("LANE_LOAD_ADMISSION_V1", "1") != "0"
LANE_LOAD_ADMISSION_FILE = Path(os.environ.get(
    "LANE_LOAD_ADMISSION_FILE", str(Path.home() / ".hermes" / "state" / "load_state.json")))
LANE_LOAD_ADMISSION_FRESH_SEC = int(os.environ.get("LANE_LOAD_ADMISSION_FRESH_SEC", "180"))


def _verified_adaptive_high(d, now):
    """Only an applied canonical healthy-HIGH receipt can authorize the bounded third lane."""
    if os.environ.get("LANE_ADAPTIVE_HIGH_V1", "1") != "1":
        return False
    import math
    a = d.get("adaptive_lane_v1")
    if not isinstance(a, dict) or type(a.get("version")) is not int or a["version"] != 1:
        return False
    if a.get("policy") != "healthy_high_step_v1" or a.get("applied") is not True or a.get("swap_sample_valid") is not True:
        return False
    if type(a.get("desired_max_lanes")) is not int or a["desired_max_lanes"] != 3:
        return False
    if type(d.get("max_lanes")) is not int or d["max_lanes"] != 3:
        return False
    if d.get("allowed") is not True or d.get("blocked") is not False or d.get("band") != "HIGH":
        return False
    if type(a.get("healthy_samples")) is not int or a["healthy_samples"] < 2:
        return False
    if not isinstance(a.get("reason"), str) or not a["reason"].strip():
        return False
    def number(x):
        return type(x) in (int, float) and math.isfinite(x) and x >= 0
    age = a.get("sample_ts")
    if not number(age) or not 0 <= now - age <= 15:
        return False
    for key, upper in (("cpu_some_avg10",15),("memory_full_avg10",1),("io_full_avg10",3),("cpu_busy_pct",70),("iowait_interval_pct",10)):
        value = a.get(key)
        if not number(value) or value >= upper:
            return False
    mem, ds, swap = d.get("mem_available_mb"), d.get("d_state"), d.get("swap_rate_per_s")
    return (number(mem) and mem >= 3000 and type(ds) is int and 0 <= ds <= 1
            and number(swap) and swap <= 200)


def _lane_ssot_v1():
    """롤백 스위치: 미설정/1 이면 ON, 0 이면 예전 이중 캡(min(ml, 2)) 그대로."""
    return os.environ.get("LANE_SSOT_V1", "1") != "0"


def _ssot_high_mem_healthy(d):
    """band HIGH 에서 정본 max_lanes 를 그대로 쓸 만큼 메모리가 건강한가. 모르면 False(안전)."""
    import math
    mem = d.get("mem_available_mb")
    if type(mem) not in (int, float) or isinstance(mem, bool) or not math.isfinite(mem):
        return False
    try:
        mem_floor = float(os.environ.get("LANE_SSOT_MEM_HEALTHY_MB", "3000"))
        swap_ceil = float(os.environ.get("LANE_SSOT_SWAP_HEALTHY_RATE", "200"))
    except (TypeError, ValueError):
        mem_floor, swap_ceil = 3000.0, 200.0
    if float(mem) < mem_floor:
        return False
    ds = d.get("d_state")
    if ds is not None and (type(ds) is not int or not 0 <= ds <= 1):
        return False
    sw = d.get("swap_rate_per_s")
    if sw is not None and (type(sw) not in (int, float) or not math.isfinite(sw) or float(sw) > swap_ceil):
        return False
    return True


_LANE_SSOT_PRESSURE_REASONS = ("mem_available_low", "memory_swap_pressure_pending", "memory_swap_pressure")


def _high_band_cap(d, ml, now):
    """band HIGH 의 레인 상한. LANE_SSOT_V1=0 이면 예전 그대로(adaptive 3 아니면 min(ml, 2))."""
    if not _lane_ssot_v1():
        return 3 if _verified_adaptive_high(d, now) else min(ml, 2)
    # 261226 LANE_SSOT_V1: 정본 load_gate max_lanes 가 유일한 상한. min(ml, 2) 이중 캡은 뺀다.
    # 실제 메모리 압박(낮은 MemAvailable·압박 사유·d_state·스왑률)일 때만 <=2 로 조이고,
    # 모르는 값은 안전하게 <=2.
    if os.environ.get("LANE_ADAPTIVE_HIGH_V1", "1") != "1":
        return min(ml, 2)
    reason = str(d.get("reason") or "")
    if reason in _LANE_SSOT_PRESSURE_REASONS or not _ssot_high_mem_healthy(d):
        return min(ml, 2)
    try:
        max_sanity = int(os.environ.get("LANE_SSOT_MAX_LANES", "16"))
    except (TypeError, ValueError):
        max_sanity = 16
    if max_sanity < 1:
        max_sanity = 16
    return min(ml, max_sanity)


def _aimd_admission(d, now):
    """Consume current authoritative resource grant; never recalculate static lane cap."""
    import math
    a=d.get("resource_aimd_v1")
    if not isinstance(a,dict) or a.get("policy")!="psi_aimd_v1":return None
    if os.environ.get("LOAD_GATE_RESOURCE_AIMD_V1","1")=="0" or os.environ.get("LOAD_GATE_AIMD_V1","1")=="0":return (0,"aimd:disabled_safe_stop")
    if a.get("valid") is not True:return (0,"aimd:unknown")
    sample=a.get("sample_ts");budget=a.get("budget");grant=a.get("new_starts");active=a.get("active_leases");capacity=a.get("capacity")
    if type(sample) not in (int,float) or not math.isfinite(sample) or not 0<=now-sample<=15:return (0,"aimd:stale")
    if any(type(v) is not int or v<0 for v in (budget,grant,active,capacity)):return (0,"aimd:invalid")
    if budget>capacity or grant>max(0,budget-active) or d.get("max_lanes")!=budget:return (0,"aimd:invalid_grant")
    if d.get("blocked") is not False or d.get("allowed") is not True or a.get("hard_blocked") is True:return (0,"aimd:blocked")
    return (grant,"aimd:"+str(a.get("reason") or "current"))


def _load_admission(path=None, now=None, fresh_sec=None, band_cap=None):
    """(cap:int, why:str) — 지금 신규 모델 레인을 몇 개까지 띄울 수 있나."""
    p = Path(path) if path is not None else LANE_LOAD_ADMISSION_FILE
    now = time.time() if now is None else float(now)
    fs = LANE_LOAD_ADMISSION_FRESH_SEC if fresh_sec is None else float(fresh_sec)
    try:
        st = p.stat()
    except OSError:
        return 0, "missing"
    age = now - float(st.st_mtime)
    if age > fs or age < -5.0:
        return 0, "stale(age=%.0fs)" % age
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return 0, "invalid_json"
    if not isinstance(d, dict):
        return 0, "invalid_type"
    _aimd = _aimd_admission(d, now)
    if _aimd is not None:
        return _aimd
    band = str(d.get("band") or "").upper()
    if band not in ("NORMAL", "HIGH", "SURGE", "NIGHT_IO"):
        return 0, "invalid_band"
    if band in ("SURGE", "NIGHT_IO"):
        return 0, band
    if type(d.get("allowed")) is not bool:
        return 0, "invalid_allowed"
    if d.get("blocked") is True or d.get("allowed") is False:
        return 0, band + ":blocked"
    try:
        ml = int(d.get("max_lanes"))
    except Exception:
        return 0, "invalid_max_lanes"
    if ml < 0:
        return 0, "invalid_max_lanes"
    cap = _high_band_cap(d, ml, now) if band == "HIGH" else ml
    if band_cap is not None:
        try:
            cap = min(cap, int(band_cap))
        except Exception:
            return 0, "invalid_band_cap"
    return max(0, cap), band


def _admitted_target(base_target, adm_cap, on=None):
    """진입 상한을 적용한 실제 레인 수. on=False(롤백)면 옛 target 그대로."""
    if on is None:
        on = LANE_LOAD_ADMISSION_V1
    base = max(0, int(base_target))
    if not on:
        return base
    try:
        return max(0, min(base, int(adm_cap)))
    except Exception:
        return 0


def _selftest_load_admission():
    """격리 selftest — dotenv·지터·Popen 전에 돈다. 0=PASS, 1=FAIL."""
    import tempfile
    real_popen = subprocess.Popen

    def _no_popen(*a, **k):
        raise AssertionError("selftest 에서 Popen 호출 금지")

    subprocess.Popen = _no_popen
    try:
        try:
            import lane_cap
            _bc = int(lane_cap.cap(total=6, load1=0.1)["cap"])   # NORMAL 정본상한
        except Exception:
            _bc = 6
        d = Path(tempfile.mkdtemp(prefix="lane_adm_selftest_"))
        now = time.time()

        def _w(name, payload, age=0.0):
            fp = d / name
            if payload is None:
                return fp
            fp.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
            if age:
                os.utime(fp, (now - age, now - age))
            return fp

        cases = []
        f = _w("normal.json", {"band": "NORMAL", "allowed": True, "blocked": False, "max_lanes": 6})
        cases.append(("NORMAL<=정본상한", _load_admission(f, now, 180, _bc)[0], min(6, _bc)))
        f = _w("normal_capped.json", {"band": "NORMAL", "allowed": True, "blocked": False, "max_lanes": 6})
        cases.append(("NORMAL<=band_cap", _load_admission(f, now, 180, 2)[0], 2))
        f = _w("high.json", {"band": "HIGH", "allowed": True, "blocked": False, "max_lanes": 6})
        cases.append(("HIGH<=2", _load_admission(f, now, 180, _bc)[0], 2))
        # New contract cases: toggle only inside selftest; no worker/Popen allowed.
        prev_flag = os.environ.get("LANE_ADAPTIVE_HIGH_V1")
        _ssot = _lane_ssot_v1()
        _bad_receipt_cap = 3 if _ssot else 2
        _bad_maxlanes_cap = 6 if _ssot else 2
        a = {"version":1,"policy":"healthy_high_step_v1","applied":True,"desired_max_lanes":3,
             "sample_ts":now,"healthy_samples":2,"reason":"healthy_high_step","swap_sample_valid":True,
             "cpu_some_avg10":2,"memory_full_avg10":0.1,"io_full_avg10":1,
             "cpu_busy_pct":30,"iowait_interval_pct":2}
        high = {"band":"HIGH","allowed":True,"blocked":False,"max_lanes":3,
                "mem_available_mb":8000,"d_state":0,"swap_rate_per_s":100,"adaptive_lane_v1":a}
        try:
            os.environ["LANE_ADAPTIVE_HIGH_V1"]="1"
            cases.append(("adaptive_valid=3", _load_admission(_w("adaptive_ok.json",high),now,180,6)[0],3))
            cases.append(("adaptive_band_cap=2", _load_admission(_w("adaptive_cap.json",high),now,180,2)[0],2))
            for k,v in (("applied",False),("swap_sample_valid",False),("swap_sample_valid",1),("version",True),("desired_max_lanes",6),("sample_ts",now-16),
                        ("healthy_samples",1),("cpu_some_avg10",15),("memory_full_avg10",1),
                        ("io_full_avg10",3),("cpu_busy_pct",70),("iowait_interval_pct",10),
                        ("cpu_busy_pct","30")):
                bad=dict(high,adaptive_lane_v1=dict(a,**{k:v}))
                cases.append(("adaptive_bad_"+k, _load_admission(_w("adaptive_bad_"+k+".json",bad),now,180,6)[0],_bad_receipt_cap))
            for k,v in (("mem_available_mb",2999),("d_state",2),("swap_rate_per_s",201),("max_lanes",6)):
                bad=dict(high,**{k:v})
                _want = _bad_maxlanes_cap if k == "max_lanes" else 2
                cases.append(("adaptive_bad_"+k,_load_admission(_w("adaptive_bad_"+k+".json",bad),now,180,6)[0],_want))
            cases.append(("adaptive_surge=0",_load_admission(_w("adaptive_surge.json",dict(high,band="SURGE")),now,180,6)[0],0))
            os.environ["LANE_ADAPTIVE_HIGH_V1"]="0"
            cases.append(("adaptive_rollback=2",_load_admission(_w("adaptive_off.json",high),now,180,6)[0],2))
        finally:
            if prev_flag is None:
                os.environ.pop("LANE_ADAPTIVE_HIGH_V1",None)
            else:
                os.environ["LANE_ADAPTIVE_HIGH_V1"]=prev_flag
        # 261226 LANE_SSOT_V1: band HIGH 는 정본 max_lanes 를 따르고 실제 메모리 압박일 때만 <=2.
        prev_ssot = os.environ.get("LANE_SSOT_V1")
        try:
            ssot_high = {"band":"HIGH","allowed":True,"blocked":False,"max_lanes":4,
                         "mem_available_mb":6000,"d_state":0,"swap_rate_per_s":50,"reason":"high_band"}
            os.environ["LANE_SSOT_V1"] = "1"
            cases.append(("ssot_high_canonical=4", _load_admission(_w("ssot_high_ok.json", ssot_high), now, 180, 6)[0], 4))
            cases.append(("ssot_high_lowmem=2", _load_admission(_w("ssot_high_lowmem.json", dict(ssot_high, mem_available_mb=800)), now, 180, 6)[0], 2))
            cases.append(("ssot_high_pressure_reason=2", _load_admission(_w("ssot_high_reason.json", dict(ssot_high, reason="mem_available_low")), now, 180, 6)[0], 2))
            cases.append(("ssot_high_unknown_mem=2", _load_admission(_w("ssot_high_nomem.json", {k:v for k,v in ssot_high.items() if k != "mem_available_mb"}), now, 180, 6)[0], 2))
            cases.append(("ssot_high_swap=2", _load_admission(_w("ssot_high_swap.json", dict(ssot_high, swap_rate_per_s=500)), now, 180, 6)[0], 2))
            cases.append(("ssot_high_dstate=2", _load_admission(_w("ssot_high_dstate.json", dict(ssot_high, d_state=2)), now, 180, 6)[0], 2))
            cases.append(("ssot_high_bandcap=3", _load_admission(_w("ssot_high_bandcap.json", ssot_high), now, 180, 3)[0], 3))
            os.environ["LANE_SSOT_V1"] = "0"
            cases.append(("ssot_off_high=2", _load_admission(_w("ssot_off_high.json", ssot_high), now, 180, 6)[0], 2))
        finally:
            if prev_ssot is None:
                os.environ.pop("LANE_SSOT_V1", None)
            else:
                os.environ["LANE_SSOT_V1"] = prev_ssot
        f = _w("surge.json", {"band": "SURGE", "allowed": False, "blocked": True, "max_lanes": 1})
        cases.append(("SURGE=0", _load_admission(f, now, 180, _bc)[0], 0))
        f = _w("night.json", {"band": "NIGHT_IO", "allowed": False, "blocked": True, "max_lanes": 1})
        cases.append(("NIGHT_IO=0", _load_admission(f, now, 180, _bc)[0], 0))
        f = _w("bad.json", "{not json")
        cases.append(("invalid_json=0", _load_admission(f, now, 180, _bc)[0], 0))
        f = _w("badband.json", {"band": "WEIRD", "allowed": True, "max_lanes": 6})
        cases.append(("invalid_band=0", _load_admission(f, now, 180, _bc)[0], 0))
        f = _w("nofield.json", {"band": "NORMAL", "allowed": True})
        cases.append(("no_max_lanes=0", _load_admission(f, now, 180, _bc)[0], 0))
        f = _w("neg.json", {"band": "NORMAL", "allowed": True, "max_lanes": -1})
        cases.append(("neg_max_lanes=0", _load_admission(f, now, 180, _bc)[0], 0))
        f = _w("blocked.json", {"band": "NORMAL", "allowed": False, "blocked": True, "max_lanes": 6})
        cases.append(("blocked=0", _load_admission(f, now, 180, _bc)[0], 0))
        for _label, _payload in (("allowed_missing", {}), ("allowed_string_false", {"allowed": "false"}), ("allowed_string_true", {"allowed": "true"}), ("allowed_int", {"allowed": 1}), ("allowed_null", {"allowed": None}), ("allowed_false_without_blocked", {"allowed": False})):
            f = _w(_label + ".json", {"band": "NORMAL", "blocked": False, "max_lanes": 6, **_payload})
            cases.append((_label + "=0", _load_admission(f, now, 180, _bc)[0], 0))
        f = _w("stale.json", {"band": "NORMAL", "allowed": True, "blocked": False, "max_lanes": 6}, age=3600)
        cases.append(("stale=0", _load_admission(f, now, 180, _bc)[0], 0))
        cases.append(("missing=0", _load_admission(d / "nope.json", now, 180, _bc)[0], 0))
        cases.append(("rollback0=원래target", _admitted_target(4, 0, False), 4))
        cases.append(("applied=min", _admitted_target(4, 2, True), 2))
        cases.append(("applied0=0", _admitted_target(4, 0, True), 0))
        ok = True
        for name, got, want in cases:
            if int(got) != int(want):
                ok = False
                print("FAIL", name, "got", got, "want", want)
            else:
                print("ok", name, "=", got)
        print("selftest-load-admission", "PASS" if ok else "FAIL", "band_cap=%d" % _bc)
        return 0 if ok else 1
    finally:
        subprocess.Popen = real_popen


if "--selftest-load-admission" in sys.argv:
    sys.exit(_selftest_load_admission())

# 261225-P1-LOAD-DISTRIBUTE-0TOK: 레인 일괄 기동이 같은 순간에 몰리지 않도록 시작 2~8초 랜덤 지터
# (롤백: LANE_JITTER_V1=0)
if os.environ.get("LANE_JITTER_V1", "1") != "0":
    _ld_jitter = random.uniform(2.0, 8.0)
    print(f"시작 지터 {_ld_jitter:.1f}s 대기")
    time.sleep(_ld_jitter)

ENV = os.path.expanduser("~/.hermes/.env")
WRAP = os.path.expanduser("~/.hermes/scripts/hermes_backlog_worker_wrap.py")
ROUTER = Path.home() / ".hermes" / "state" / "llm_router.json"

# 261225 WORKER-503: NVIDIA 503 병목 해소 — 503 이 잦은 NVIDIA 레인 대신
# 무료 4종 라운드로빈(cerebras·groq·gemini·openrouter) 레인을 먼저 띄운다.
# 워커(backlog_worker_modules/exec_lanes.ask_llm)가 free_llm_helper.free_round_robin 을
# 먼저 타므로 레인마다 시작 제공자만 돌려 주면 라운드로빈이 자연스럽게 분산된다.
# WORKER_FREE_LANE_V1=0 이면 예전 NVIDIA 키·모델 레인으로 1초 롤백.
FREE_PROVIDERS = ["cerebras", "groq", "gemini", "openrouter"]
FREE_KEY_ENVS = {
    "cerebras": ["CEREBRAS_API_KEY"],
    "groq": ["GROQ_API_KEY"],
    "gemini": ["GEMINI_API_KEY"],
    "openrouter": ["OPENROUTER_API_KEY", "OPENROUTER_API_KEY_1"],
}
# 261228-ZERO-TOKEN-ALL-PICKLES: 레인 1순위를 주력 Cloudflare·NVIDIA 로 강제한다(정본 roles.fast).
#   죽은 cerebras·groq·openrouter 는 레인 목록에서 뺀다(재호출 0건).
#   1초 롤백: LANE_CFNV_V1=0 → 예전 무료 4종(cerebras·groq·gemini·openrouter) 그대로.
CFNV_LANE_PROVIDERS = ["cloudflare", "nvidia"]
CFNV_KEY_ENVS = {
    "cloudflare": ["CLOUDFLARE_API_TOKEN", "CF_API_TOKEN"],
    "nvidia": ["NVIDIA_API_KEY_1", "NVIDIA_API_KEY", "HERMES_NVIDIA_KEYS"],
}


def cfnv_lane_enabled() -> bool:
    return os.environ.get("LANE_CFNV_V1", "1").strip() != "0"
# queue_ops 의 NVIDIA 승격 게이트("lightning-30b"/"120b" 문자열 검사)에 걸리지 않는 중립 표시
FREE_LANE_MODEL_MARK = "free-rr"

# 261220-SCALE3: 연속 장애 모델 격리 게이트 (model_circuit 상태 재사용, 0토큰)
_CIRCUIT = Path.home() / ".hermes/runtime/model_circuit.json"
def _circuit_state(path=None):
    try:
        d = json.loads((path or _CIRCUIT).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}
def _pick_model(candidates, state, now=None):
    """격리(until>now) 안 된 첫 모델. 전부 격리면 None이라 레인을 쉬게 한다."""
    now = time.time() if now is None else now
    seen = []
    for m in candidates:
        if not isinstance(m, str) or not m or m in seen:
            continue
        seen.append(m)
        r = state.get(m) if isinstance(state, dict) else None
        until = r.get("until", 0) if isinstance(r, dict) else 0
        try:
            until = float(until)
        except (TypeError, ValueError):
            until = 0
        if until <= now:
            return m
    return None


def _env_key_names():
    """~/.hermes/.env 에 값이 있는 키 이름만 모은다(값은 읽지 않는다)."""
    names = set()
    try:
        with open(ENV, encoding="utf-8", errors="replace") as f:
            for ln in f:
                m = re.match(r"^([A-Z0-9_]+)=(.*)$", ln.strip())
                if m and m.group(2).strip():
                    names.add(m.group(1))
    except OSError as e:
        print(f"[lane_runner] _env_key_names skip: {e}", file=sys.stderr)
    return names


def _free_lanes():
    """llm_router.json 의 fast 역할 순서를 따르되 무료 레인만. enabled=false·키 없음은 제외.

    261228: 기본은 주력 Cloudflare·NVIDIA(정본 roles.fast)만. LANE_CFNV_V1=0 이면 예전 4종.
    """
    names = _env_key_names()
    enabled = {}
    order = []
    try:
        data = json.loads(ROUTER.read_text(encoding="utf-8"))
        for p, cfg in (data.get("providers") or {}).items():
            if isinstance(cfg, dict):
                enabled[p] = bool(cfg.get("enabled", True))
        for p in ((data.get("roles") or {}).get("fast") or []):
            if isinstance(p, str) and p not in order:
                order.append(p)
    except Exception:
        pass
    if cfnv_lane_enabled():
        pool = list(dict.fromkeys(order + CFNV_LANE_PROVIDERS))
        pool = [p for p in pool if p in CFNV_KEY_ENVS]
        key_envs = CFNV_KEY_ENVS
    else:
        pool = FREE_PROVIDERS
        key_envs = FREE_KEY_ENVS
    out = []
    for p in order + pool:
        if p not in pool or p in out:
            continue
        if not enabled.get(p, True):
            continue
        if not any(k in names for k in key_envs.get(p, [])):
            continue
        out.append(p)
    # 261225-P1-ALL-WORKERS-RAIL: DuckDB 성적표 가중치 순서(없으면 기존 순서 그대로)
    try:
        from zr_modules import workers_rail as _wr_lr
        out = _wr_lr.order_free_lanes(out)
    except Exception:
        pass
    return out


keys = {}
for ln in open(ENV, encoding="utf-8", errors="replace"):
    m = re.match(r"^([A-Z0-9_]+)=(.*)$", ln.strip())
    if m and m.group(1).startswith("NVIDIA_API_KEY") and m.group(2).strip():
        keys[m.group(1)] = m.group(2).strip()
nvidia_lanes = [k for k in sorted(keys) if k != "NVIDIA_API_KEY"]

free_lanes = [] if os.environ.get("WORKER_FREE_LANE_V1", "1") == "0" else _free_lanes()
lanes = free_lanes if free_lanes else nvidia_lanes

import load_gate as _lg_lr
load1 = float(_lg_lr.check(persist=True).get("load1") or 0.0)  # existing single-writer controller current sample
# 261221-49: 레인 상한을 부하 구간에 연동한다(lane_cap.py).
#   <=6 전원(코어3 기준 적정 동시성 6) / 6~10 절반(3) / >10 0개(긴급 prio 0/1 은 선점 게이트가 통과)
try:
    import lane_cap
except Exception:
    class lane_cap:  # 모듈이 없어도 이전 동작으로 떨어지지 않게 인라인 폴백
        @staticmethod
        def cap(total=None, load1=None):
            if load1 is None:
                import load_gate as _lg_lr2
                load1 = float(_lg_lr2.check(persist=False).get("load1") or 0.0)
            l = float(load1)  # 261227 load_gate 정본
            n = int(total) if total is not None else 6
            if l <= 6:
                return {"load1": round(l, 2), "band": "full", "cap": n, "total": n}
            if l <= 10:
                return {"load1": round(l, 2), "band": "half", "cap": max(1, n // 2), "total": n}
            return {"load1": round(l, 2), "band": "off", "cap": 0, "total": n}
# C1-AIMD: current producer grant is policy; provider count is physical availability.
_adm_cap, _adm_why = (None, "rollback")
if LANE_LOAD_ADMISSION_V1:
    _adm_cap, _adm_why = _load_admission()
_aimd_consumer = LANE_LOAD_ADMISSION_V1 and _adm_why.startswith("aimd:")
if _aimd_consumer:
    _base_total = len(lanes)
    target = min(_base_total, max(0,int(_adm_cap or 0)))
    _c = {"load1":round(load1,2),"band":"aimd","cap":target,"total":_base_total}
else:
    _base_total = min(6,len(lanes))
    _c = lane_cap.cap(total=_base_total, load1=load1)
    target = min(_c["cap"],len(lanes))
    if LANE_LOAD_ADMISSION_V1:
        target = _admitted_target(target,_adm_cap,True)
limit = "20" if _c["band"] == "full" else ("28" if _c["band"] == "half" else "12")

print(f"현재 부하={load1:.2f} {_c['band']} -> 동적 레인={target}개 (상한 {limit}) · 모드={'무료라운드로빈' if free_lanes else 'NVIDIA키'} · 진입상한={_adm_cap if _adm_cap is not None else 'off'}({_adm_why})")
try:
    from zr_modules import workers_rail as _wr_lr0
    if _wr_lr0.rail_on():
        print("입구 처방 레일 ON(WORKERS_RAIL_V1): claim 직후 find_part 상위3 + 완료 5줄 템플릿 자동")
except Exception:
    pass
try:
    import json as _j49, time as _t49
    _sf49 = Path.home() / ".hermes/state/lane_cap_last.json"
    _sf49.parent.mkdir(parents=True, exist_ok=True)
    _sf49.write_text(_j49.dumps({"ts": _t49.strftime("%Y-%m-%dT%H:%M:%S%z"), "load1": _c["load1"],
                                 "band": _c["band"], "cap": _c["cap"], "target": target,
                                 "total": _c["total"],
                                 "load_admission": {"v1": LANE_LOAD_ADMISSION_V1, "cap": _adm_cap, "why": _adm_why},
                                 "mode": "free_round_robin" if free_lanes else "nvidia_keys",
                                 "providers": free_lanes[:target]}, ensure_ascii=False), encoding="utf-8")
except Exception:
    pass

# [NV_STATS_0TOKEN] 직전 회차 /tmp/lane*.log 덮어쓰기 전에 429·503·타임아웃·성공 횟수 누적
try:
    import json as _json
    from datetime import datetime as _dt
    _sf = Path.home() / ".hermes/state/nvidia_usage_stats.json"
    _sf.parent.mkdir(parents=True, exist_ok=True)
    _st = _json.loads(_sf.read_text(encoding="utf-8")) if _sf.exists() else {}
    _day = _dt.now().strftime("%Y-%m-%d")
    _d = _st.setdefault(_day, {"runs": 0, "ok": 0, "e429": 0, "e503": 0, "timeout": 0})
    _d["runs"] += 1
    for _lf in Path("/tmp").glob("lane[0-9]*.log"):
        try:
            _lt = _lf.read_text(encoding="utf-8", errors="ignore")
            _d["ok"] += _lt.count("완료")
            _d["e429"] += _lt.count("429")
            _d["e503"] += _lt.count("503")
            _d["timeout"] += _lt.lower().count("timeout")
        except Exception:
            pass
    _sf.write_text(_json.dumps(_st, ensure_ascii=False, indent=2), encoding="utf-8")
except Exception:
    pass

if free_lanes and target > 0:
    # ── 무료 4종 라운드로빈 레인 (기본) ──
    for i in range(1, target + 1):
        provider = free_lanes[(i - 1) % len(free_lanes)]
        env = dict(os.environ)
        env.pop("NVIDIA_API_KEY", None)
        env["HERMES_WORKER_SLOT"] = str(20 + i)
        env["FREE_NVIDIA_MODEL"] = FREE_LANE_MODEL_MARK
        env["FREE_LANE_PROVIDER"] = provider
        env["FREE_ROUND_ROBIN_V1"] = "1"
        env["HERMES_AGENT_NAME"] = "backlog_worker_rr"
        cmd = [
            "/usr/bin/flock", "-n", "-E", "0", f"/tmp/hermes-lane{i}.lock",
            "/usr/bin/python3", WRAP,
            "--max-tickets", "10", "--budget-sec", "240",
        ]
        if not _aimd_consumer:
            cmd += ["--load-limit", limit]
        time.sleep((0.3 if _aimd_consumer or load1 < 15 else 1.0) + random.uniform(0.0, 0.6))
        subprocess.Popen(cmd, env=env, stdout=open(f"/tmp/lane{i}.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
        print("레인", i, "시작 무료라운드로빈", provider)
else:
    # ── 롤백: 예전 NVIDIA 키·모델 레인 ──
    for i, k in enumerate(nvidia_lanes[:target], start=1):
        env = dict(os.environ)
        env["NVIDIA_API_KEY"] = keys[k]
        env["HERMES_WORKER_SLOT"] = str(20 + i)
        _nv_tier_models = [
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3.5-ultra-550b-a55b",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "nvidia/nemotron-3.5-lightning-30b-a3b",
            "nvidia/nemotron-3-ultra-550b-a55b",
        ]
        _preferred = _nv_tier_models[(i - 1) % len(_nv_tier_models)]
        _picked = _pick_model([_preferred] + _nv_tier_models, _circuit_state())
        if _picked is None:
            print("레인", i, "쉼: 쓸 수 있는 모델이 전부 격리 중이에요")
            continue
        if _picked != _preferred:
            print("레인", i, "예비 모델로 우회:", _preferred, "->", _picked)
        env["FREE_NVIDIA_MODEL"] = _picked
        cmd = [
            "/usr/bin/flock", "-n", "-E", "0", f"/tmp/hermes-lane{i}.lock",
            "/usr/bin/python3", WRAP,
            "--max-tickets", "10", "--budget-sec", "240",
        ]
        if not _aimd_consumer:
            cmd += ["--load-limit", limit]
        time.sleep((0.3 if _aimd_consumer or load1 < 15 else 1.0) + random.uniform(0.0, 0.6))
        subprocess.Popen(cmd, env=env, stdout=open(f"/tmp/lane{i}.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
        print("레인", i, "시작", k)
