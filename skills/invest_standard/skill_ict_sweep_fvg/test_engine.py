#!/usr/bin/env python3
"""skill_ict_sweep_fvg + veto_confluence 회귀 시험 (룩어헤드 0건 · 하드 거부권 · 실패 숨기기 방어)."""
import importlib.util
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


engine = load("sweep_engine", os.path.join(HERE, "engine.py"))

_veto_candidates = (
    os.path.join(HERE, "veto_confluence.py"),
    os.path.expanduser("~/.hermes/scripts/investment/veto_confluence.py"),
)
_veto_path = next((p for p in _veto_candidates if os.path.exists(p)), None)
if not _veto_path:
    raise SystemExit("veto_confluence.py not found in: %s" % (_veto_candidates,))
veto = load("veto_conf", _veto_path)

results = []


def check(name, cond, detail=""):
    results.append((bool(cond), name, detail))
    print(("PASS " if cond else "FAIL ") + name + ("  " + detail if detail else ""))


def bar(i, o, h, l, c, v=1000):
    return {"time": "2026-12-%02d" % (i + 1), "open": o, "high": h, "low": l, "close": c, "volume": v}


def bars_from(closes, gaps=None):
    out = []
    for i, c in enumerate(closes):
        h = round(c * 1.004, 2)
        lo = round(c * 0.996, 2)
        if gaps and i in gaps:
            lo = gaps[i]
        out.append(bar(i, c, h, lo, c))
    return out


# ---------- 1) 룩어헤드 0건: 마지막 right 봉을 바꿔도 확정 스윙이 변하지 않는다 ----------
base = bars_from([10, 9.8, 9.6, 9.4, 9.6, 9.9, 10.2, 10.5, 10.8, 11.0,
                  11.2, 11.1, 10.9, 10.7, 10.5, 10.3, 10.4, 10.6, 10.8, 11.0,
                  11.2, 11.4, 11.6, 11.8, 12.0])
sw_base = engine.find_swings_no_lookahead(base, 3, 3, "low")
mutated = [dict(b) for b in base]
for i in range(len(mutated) - 3, len(mutated)):  # 마지막 right 봉 변조
    mutated[i]["low"] = mutated[i]["low"] * 0.5
sw_mut = engine.find_swings_no_lookahead(mutated, 3, 3, "low")
cutoff = len(mutated) - 4
check("no_lookahead_swing_stable",
      [s for s in sw_base if s[1] <= cutoff] == [s for s in sw_mut if s[1] <= cutoff],
      "confirmed_idx<=%d" % cutoff)
check("swing_confirmed_offset", all(c == p + 3 for p, c, _ in sw_base), str(sw_base[:3]))

# ---------- 2) 합성 셋업: SSL 스윕 + 상승 FVG + R:R>=2 → bull ----------
# 마지막 확정 스윙 저점 = bar15(low 10.55). 스윕 봉은 bar22(아직 미확정 → 스스로 스윙이 되지 않는다).
# FVG = bar22.high 11.05 < bar24.low 11.10.
setup_bars = [
    bar(0, 10.60, 10.65, 10.55, 10.60),
    bar(1, 10.60, 10.62, 10.45, 10.50),
    bar(2, 10.50, 10.52, 10.30, 10.35),
    bar(3, 10.35, 10.40, 10.10, 10.15),
    bar(4, 10.15, 10.20, 10.02, 10.10),
    bar(5, 10.10, 10.30, 10.00, 10.25),   # 확정 스윙 저점(5,8,10.00)
    bar(6, 10.25, 10.45, 10.20, 10.40),
    bar(7, 10.40, 10.60, 10.35, 10.55),
    bar(8, 10.55, 10.70, 10.50, 10.65),
    bar(9, 10.65, 10.80, 10.60, 10.75),
    bar(10, 10.75, 10.90, 10.70, 10.85),
    bar(11, 10.85, 11.00, 10.80, 10.95),
    bar(12, 10.95, 11.05, 10.85, 10.90),
    bar(13, 10.90, 10.95, 10.75, 10.80),
    bar(14, 10.80, 10.85, 10.65, 10.70),
    bar(15, 10.70, 10.75, 10.55, 10.60),  # 확정 스윙 저점(15,18,10.55) = ref_low
    bar(16, 10.60, 10.70, 10.58, 10.65),
    bar(17, 10.65, 10.80, 10.70, 10.75),
    bar(18, 10.75, 10.90, 10.80, 10.85),
    bar(19, 10.85, 11.00, 10.90, 10.95),
    bar(20, 10.95, 11.02, 11.00, 10.98),
    bar(21, 10.98, 11.04, 11.05, 11.02),
    bar(22, 11.02, 11.05, 9.80, 10.95),   # 스윕: 저가 9.80 < 10.55, 종가 10.95 > 10.55
    bar(23, 10.95, 11.40, 10.90, 11.35),
    bar(24, 11.35, 14.20, 11.10, 14.00),  # FVG: bar22.high 11.05 < bar24.low 11.10
]
res = engine.evaluate_ict_sweep_fvg(setup_bars)
check("setup_signal_bull", res.get("signal") == "bull",
      json.dumps({k: res.get(k) for k in ("ok", "active", "signal", "score", "reason")}, ensure_ascii=False))
check("setup_rr_ge_2", res.get("setup", {}).get("rr") is not None and float(res["setup"]["rr"]) >= 2.0,
      str(res.get("setup", {}).get("rr")))
check("setup_read_only_flag", res.get("read_only") is True)

# ---------- 3) 스윕은 있으나 FVG 없음 → score 10 / neutral ----------
no_fvg = [dict(b) for b in setup_bars]
for b in no_fvg[22:]:
    b["low"] = min(b["low"], 11.04)  # FVG 갭 제거(11.04 < 11.05)
r2 = engine.evaluate_ict_sweep_fvg(no_fvg)
check("sweep_only_no_fvg", r2.get("reason") == "sweep_only_no_fvg" and r2.get("score") == 10,
      "%s/%s" % (r2.get("reason"), r2.get("score")))

# ---------- 4) 짧은 입력 → active False (성공 위장 아님) ----------
short = engine.evaluate_ict_sweep_fvg(bars_from([10.0] * 10))
check("short_input_inactive",
      short.get("active") is False and str(short.get("reason", "")).startswith("short_input"),
      str(short.get("reason")))

# ---------- 5) 깨진 입력 → ok False 로 또렷이 실패 ----------
bad = engine.evaluate_ict_sweep_fvg([{"time": "x", "open": 1}])
check("bad_input_ok_false", bad.get("ok") is False, str(bad.get("reason")))

# ---------- 6) 킬 스위치 ----------
os.environ["SKILL_ICT_SWEEP_FVG_V1"] = "0"
off = engine.evaluate_ict_sweep_fvg(setup_bars)
check("kill_switch_off", off.get("active") is False and off.get("reason") == "kill_switch", str(off.get("reason")))
os.environ.pop("SKILL_ICT_SWEEP_FVG_V1")

os.environ["SKILL_ENGINE_V1"] = "0"
off2 = veto.evaluate_veto({"symbol": "TQQQ"}, [])
check("veto_kill_switch", off2.get("active") is False and off2.get("reason") == "kill_switch")
os.environ.pop("SKILL_ENGINE_V1")

# ---------- 7) PTP 하드 거부권 ----------
ptp = {"ok": True, "path": "x", "tickers": {"AB", "AGQ", "TQQQ"}}
v = veto.evaluate_veto({"symbol": "TQQQ", "strategy": "SWING_ICT", "weekly_trend": "UP"},
                       [{"skill_id": "skill_ict_sweep_fvg", "horizon": "short", "active": True,
                         "signal": "bull", "score": 30}], ptp=ptp)
codes = [h["code"] for h in v["hard_veto"]]
check("ptp_hard_veto", v["forced_hold"] is True and "VETO_PTP_TAX" in codes, str(codes))
check("ptp_forces_hold_verdict", "보류" in v["verdict"], v["verdict"])

v_ok = veto.evaluate_veto({"symbol": "AAPL", "strategy": "SWING_ICT", "weekly_trend": "UP"},
                          [{"skill_id": "skill_ict_sweep_fvg", "horizon": "short", "active": True,
                            "signal": "bull", "score": 30}], ptp=ptp)
check("non_ptp_no_veto", v_ok["forced_hold"] is False, str(v_ok["hard_veto"]))
check("same_direction_no_penalty", v_ok["penalty"] == 0 and v_ok["conflict"] is False, "penalty=%s" % v_ok["penalty"])

v_conf = veto.evaluate_veto({"symbol": "AAPL", "strategy": "SWING_ICT", "weekly_trend": "DOWN"},
                            [{"skill_id": "skill_ict_sweep_fvg", "horizon": "short", "active": True,
                              "signal": "bull", "score": 30}], ptp=ptp)
check("conflict_penalty_applied", v_conf["penalty"] == -15 and v_conf["conflict"] is True,
      "penalty=%s badge=%s" % (v_conf["penalty"], v_conf["badge"]))

# ---------- 8) PTP 명단 못 읽음 → 거부권 없음으로 넘기지 않고 보류 ----------
v_unk = veto.evaluate_veto({"symbol": "TSLA", "strategy": "SWING_ICT"},
                           [{"skill_id": "skill_ict_sweep_fvg", "horizon": "short", "active": True, "score": 30}],
                           ptp={"ok": False, "reason": "ptp_list_not_found", "tickers": set()})
codes_unk = [h["code"] for h in v_unk["hard_veto"]]
check("ptp_unknown_holds", v_unk["forced_hold"] is True and "VETO_PTP_UNKNOWN" in codes_unk, str(codes_unk))

# ---------- 9) 시간축 격리: VR 종목은 단기 ICT 신호가 메모로 접힌다 ----------
v_vr = veto.evaluate_veto({"symbol": "SOXL", "strategy": "VR_CORE", "weekly_trend": "DOWN"},
                          [{"skill_id": "skill_ict_sweep_fvg", "horizon": "short", "active": True,
                            "signal": "bear", "score": 15}], ptp=ptp)
check("vr_short_demoted", v_vr["demoted_memos"] == 1 and v_vr["conflict"] is False, str(v_vr["demoted_memos"]))

# ---------- 10) Layer2 커버리지 게이트 ----------
v_low = veto.evaluate_veto({"symbol": "AAPL", "strategy": "SWING_ICT", "weekly_trend": "NEUTRAL"},
                           [{"skill_id": "skill_ict_sweep_fvg", "horizon": "short", "active": True,
                             "signal": "bull", "score": 30}], ptp=ptp)
check("low_coverage_hides_score", v_low["show_score"] is False and v_low["score"] is None, str(v_low["badge"]))

v_full = veto.evaluate_veto({"symbol": "AAPL", "strategy": "SWING_ICT", "weekly_trend": "NEUTRAL"},
                            [{"skill_id": "a", "active": True, "score": 30},
                             {"skill_id": "b", "active": True, "score": 25}], ptp=ptp)
check("coverage_2_scored", v_full["show_score"] is True and v_full["verdict"].startswith("혼조"), str(v_full["score"]))

# ---------- 11) 실적 임박·비중 상한·풀 하한 ----------
v_all = veto.evaluate_veto({"symbol": "AAPL", "strategy": "SWING_ICT", "earnings_days_until": 0,
                            "max_position_pct": 20, "current_position_pct": 25,
                            "pool_floor_pct": 15, "pool_current_pct": 12},
                           [{"skill_id": "a", "active": True, "score": 30},
                            {"skill_id": "b", "active": True, "score": 25}], ptp=ptp)
codes_all = {h["code"] for h in v_all["hard_veto"]}
check("three_vetoes_fire",
      {"VETO_EARNINGS_IMMINENT", "VETO_WEIGHT_CAP", "VETO_POOL_FLOOR"} <= codes_all, str(sorted(codes_all)))

# ---------- 12) 빈값 덮기 방어: ok False 결과를 신호없음으로 덮지 않는다 ----------
v_bad = veto.evaluate_veto("not-a-dict", [])
check("bad_ctx_ok_false", v_bad.get("ok") is False, str(v_bad.get("reason")))

fails = [r for r in results if not r[0]]
print("\n== SUMMARY ==")
print("total=%d pass=%d fail=%d" % (len(results), len(results) - len(fails), len(fails)))
sys.exit(1 if fails else 0)
