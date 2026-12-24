#!/usr/bin/env python3
"""load_thresholds.py — 부하 게이트 임계값 정본 (2026-12-21 갈래D 수리).

층위(목적이 달라 숫자가 다른 것은 정상, 단 한 곳에서만 정한다):
  깨우기(load_gate)      load1>=4.0 차단 / <=2.5 재개   — 새 일꾼을 깨우지 않음
  화면검수(pre_deploy)   load1>6.0(=코어3x2) 시작 금지  — 렌더 검수 자체가 무거움
  레인상한(lane_cap)     <=6 전원 / 6~10 절반 / >10 긴급만
  선점(queue_board)      load1>10 일반 선점 차단        — 레인상한 off 구간과 동일(옛 12 폐기: 레인상한에 가려 발동 불가였음)
  무거운작업(server_lock) load1>=10 신규 시작 연기       — 선점 상한과 동일선
  동적워커(dynamic)      base15를 메모리/iowait로 8~22 조정 — 이미 도는 워커의 주기 건너뜀(신규 깨우기와 다름)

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
RENDER_MAX = float(os.environ.get("LOAD_RENDER_MAX", "6.0"))      # 코어3 x2
LANE_FULL_MAX = float(os.environ.get("LANE_CAP_FULL_MAX", "6"))
LANE_HALF_MAX = float(os.environ.get("LANE_CAP_HALF_MAX", "10"))
CLAIM_MAX = float(os.environ.get("LOAD_CLAIM_MAX", "10"))         # = LANE_HALF_MAX
HEAVY_MIN = float(os.environ.get("LOAD_HEAVY_MIN", "10"))
DYNAMIC_BASE = 15.0
EVENTS = Path.home() / ".hermes/state/load_gate_events.jsonl"

def load1():
    """(값, 오류). 못 읽으면 (None, 사유) — 호출부는 차단 쪽으로 판정한다."""
    try:
        return float(os.getloadavg()[1]), ""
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
    """policy.metric(기본 load5)에 따른 현재 부하값. 못 읽으면 None."""
    metric = str(policy().get("metric") or "load5")
    try:
        vals = os.getloadavg()
    except Exception:
        return None
    return float({"load1": vals[0], "load5": vals[1], "load15": vals[2]}.get(metric, vals[1]))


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
        ("동적워커 dynamic_load_limit", f"base{DYNAMIC_BASE} 메모리/iowait 조정 8~22"),
    ]

if __name__ == "__main__":
    l, err = load1()
    print(f"load1={l} {err}")
    for k, v in table():
        print(f"- {k}: {v}")
