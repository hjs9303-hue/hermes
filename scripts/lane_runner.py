import json, os, random, re, subprocess, time
from pathlib import Path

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
        for ln in open(ENV, encoding="utf-8", errors="replace"):
            m = re.match(r"^([A-Z0-9_]+)=(.*)$", ln.strip())
            if m and m.group(2).strip():
                names.add(m.group(1))
    except OSError:
        pass
    return names


def _free_lanes():
    """llm_router.json 의 fast 역할 순서를 따르되 무료 4종만. enabled=false·키 없음은 제외."""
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
    out = []
    for p in order + FREE_PROVIDERS:
        if p not in FREE_PROVIDERS or p in out:
            continue
        if not enabled.get(p, True):
            continue
        if not any(k in names for k in FREE_KEY_ENVS.get(p, [])):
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

load1 = os.getloadavg()[1]  # 261224 GATEFIX: load5
# 261221-49: 레인 상한을 부하 구간에 연동한다(lane_cap.py).
#   <=6 전원(코어3 기준 적정 동시성 6) / 6~10 절반(3) / >10 0개(긴급 prio 0/1 은 선점 게이트가 통과)
try:
    import lane_cap
except Exception:
    class lane_cap:  # 모듈이 없어도 이전 동작으로 떨어지지 않게 인라인 폴백
        @staticmethod
        def cap(total=None, load1=None):
            l = float(load1 if load1 is not None else os.getloadavg()[1])  # 261225 LEGACY-RELIC: load5 정본
            n = int(total) if total is not None else 6
            if l <= 6:
                return {"load1": round(l, 2), "band": "full", "cap": n, "total": n}
            if l <= 10:
                return {"load1": round(l, 2), "band": "half", "cap": max(1, n // 2), "total": n}
            return {"load1": round(l, 2), "band": "off", "cap": 0, "total": n}
_base_total = min(6, len(lanes))
_c = lane_cap.cap(total=_base_total, load1=load1)
target = min(_c["cap"], len(lanes))
limit = "20" if _c["band"] == "full" else ("28" if _c["band"] == "half" else "12")

print(f"현재 부하={load1:.2f} {_c['band']} -> 동적 레인={target}개 (상한 {limit}) · 모드={'무료라운드로빈' if free_lanes else 'NVIDIA키'}")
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
            "--max-tickets", "10", "--budget-sec", "240", "--load-limit", limit,
        ]
        time.sleep((0.3 if load1 < 15 else 1.0) + random.uniform(0.0, 0.6))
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
            "--max-tickets", "10", "--budget-sec", "240", "--load-limit", limit,
        ]
        time.sleep((0.3 if load1 < 15 else 1.0) + random.uniform(0.0, 0.6))
        subprocess.Popen(cmd, env=env, stdout=open(f"/tmp/lane{i}.log", "w"), stderr=subprocess.STDOUT, start_new_session=True)
        print("레인", i, "시작", k)
