#!/usr/bin/env python3
"""
stress_30_scenarios.py — 30-Scenario Market Stress Test & Overfitting Divergence Auditor

- Evaluates all 3 built-in strategies across 30 deterministic market scenarios spanning 6 regimes:
    1. 급락장 (Crash / Bear)            : S01..S05
    2. 횡보장 (Sideways / Chop)         : S06..S10
    3. 상승장 (Bull / Breakout)         : S11..S15
    4. 변동성 폭발 (Volatility Shock)   : S16..S20
    5. 갭하락 / 갭충격 (Gap Down Shock) : S21..S25
    6. 복합 레짐 전환 (Regime Shift)    : S26..S30
- Splits each 420-bar scenario into In-Sample (IS: bars 0..239) vs Out-of-Sample (OOS: bars 240..419)
  with causal indicator warmup (zero OOS leakage into IS).
- Computes explicit IS vs OOS divergence (괴리율) and triggers OVERFIT_HIGH / OVERFIT_MODERATE warnings.
- 1-second rollback switch: ENV=0 or BACKTEST_V3_ENABLED=0.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backtest_engine_v3 import (
    Bar,
    CostConfig,
    D0,
    Q2,
    STRATEGIES,
    generate_synthetic_ohlcv,
    honest_ratio,
    is_engine_enabled,
    run_backtest,
)


@dataclass(frozen=True)
class ScenarioSpec:
    scenario_id: str
    regime: str
    name: str
    seed: int
    n_bars: int = 420
    drift: float = 0.0003
    volatility: float = 0.018
    gap_prob: float = 0.0
    gap_mean: float = -0.05
    gap_std: float = 0.02
    regime_schedule: Tuple[Tuple[int, int, float, float], ...] = ()
    shock_bars: Tuple[Tuple[int, float], ...] = ()


def build_30_scenarios() -> List[ScenarioSpec]:
    """Returns exactly 30 deterministic market stress scenarios (6 regimes x 5 scenarios)."""
    return [
        # 1. 급락장 (Crash / Bear)
        ScenarioSpec("S01", "급락장", "V자 급락 후 반등", 101, drift=0.0005, volatility=0.020,
                     regime_schedule=((130, 190, -0.0085, 0.032), (190, 270, 0.0060, 0.025))),
        ScenarioSpec("S02", "급락장", "장기 계단식 하락장", 102, drift=-0.0022, volatility=0.021),
        ScenarioSpec("S03", "급락장", "더블딥 불트랩 급락", 103, drift=-0.0010, volatility=0.022,
                     regime_schedule=((120, 175, -0.0055, 0.028), (175, 225, 0.0040, 0.020), (225, 310, -0.0060, 0.030))),
        ScenarioSpec("S04", "급락장", "유동성 경색 폭포수 하락", 104, drift=-0.0018, volatility=0.025,
                     regime_schedule=((200, 320, -0.0050, 0.042),)),
        ScenarioSpec("S05", "급락장", "버블 급등 후 붕괴", 105, drift=0.0030, volatility=0.020,
                     regime_schedule=((0, 180, 0.0035, 0.018), (180, 380, -0.0055, 0.035))),

        # 2. 횡보장 (Sideways / Chop)
        ScenarioSpec("S06", "횡보장", "초협소 박스권 휩쏘", 201, drift=0.0000, volatility=0.011),
        ScenarioSpec("S07", "횡보장", "광폭 박스권 가짜돌파", 202, drift=0.0000, volatility=0.024,
                     regime_schedule=((0, 100, 0.0018, 0.022), (100, 200, -0.0018, 0.022),
                                      (200, 300, 0.0018, 0.022), (300, 420, -0.0018, 0.022))),
        ScenarioSpec("S08", "횡보장", "급락 후 장기 바닥 횡보", 203, drift=0.0000, volatility=0.013,
                     regime_schedule=((0, 80, -0.0035, 0.024), (80, 420, 0.0000, 0.012))),
        ScenarioSpec("S09", "횡보장", "고빈도 평균회귀 노이즈", 204, drift=0.0001, volatility=0.026),
        ScenarioSpec("S10", "횡보장", "완만 우하향 지루한 횡보", 205, drift=-0.0004, volatility=0.015),

        # 3. 상승장 (Bull / Breakout)
        ScenarioSpec("S11", "상승장", "저변동성 완만 추세 상승", 301, drift=0.0016, volatility=0.012),
        ScenarioSpec("S12", "상승장", "건강한 눌림 동반 주도주 상승", 302, drift=0.0022, volatility=0.016,
                     regime_schedule=((140, 158, -0.0045, 0.018), (220, 238, -0.0045, 0.018), (310, 328, -0.0045, 0.018))),
        ScenarioSpec("S13", "상승장", "가속 포물선 랠리", 303, drift=0.0012, volatility=0.015,
                     regime_schedule=((200, 420, 0.0032, 0.022),)),
        ScenarioSpec("S14", "상승장", "112일선 장기 바닥 후 거래량 돌파", 304, drift=0.0000, volatility=0.013,
                     regime_schedule=((0, 145, -0.0005, 0.012), (145, 420, 0.0028, 0.019))),
        ScenarioSpec("S15", "상승장", "계단식 횡보·돌파 반복 상승", 305, drift=0.0014, volatility=0.015,
                     regime_schedule=((100, 160, 0.0000, 0.011), (160, 240, 0.0030, 0.018),
                                      (240, 310, 0.0000, 0.011), (310, 420, 0.0028, 0.018))),

        # 4. 변동성 폭발 (Volatility Explosion)
        ScenarioSpec("S16", "변동성폭발", "저변동→4배 변동성 충격 전환", 401, drift=0.0003, volatility=0.011,
                     regime_schedule=((210, 420, -0.0005, 0.044),)),
        ScenarioSpec("S17", "변동성폭발", "실적 시즌 주기적 휩쏘 폭풍", 402, drift=0.0002, volatility=0.025,
                     shock_bars=tuple((idx, 0.09 if idx % 40 == 0 else -0.09) for idx in range(120, 400, 20))),
        ScenarioSpec("S18", "변동성폭발", "금리 충격 리스크온·오프 교차", 403, drift=0.0000, volatility=0.036,
                     regime_schedule=((0, 140, 0.0020, 0.032), (140, 280, -0.0025, 0.042), (280, 420, 0.0022, 0.036))),
        ScenarioSpec("S19", "변동성폭발", "확산형 메가폰 변동성 확대", 404, drift=0.0001, volatility=0.015,
                     regime_schedule=((140, 280, 0.0000, 0.028), (280, 420, -0.0002, 0.045))),
        ScenarioSpec("S20", "변동성폭발", "초고변동 횡보 카오스", 405, drift=0.0000, volatility=0.046),

        # 5. 갭하락 / 갭충격 (Gap Down Shock)
        ScenarioSpec("S21", "갭하락", "단일 블랙스완 -18% 오버나이트 갭하락", 501, drift=0.0008, volatility=0.017,
                     shock_bars=((260, -0.18),)),
        ScenarioSpec("S22", "갭하락", "반복 야간 악재 갭하락 연속", 502, drift=0.0005, volatility=0.018,
                     gap_prob=0.05, gap_mean=-0.065, gap_std=0.02),
        ScenarioSpec("S23", "갭하락", "갭하락 충격 후 112일선 재탈환", 503, drift=0.0010, volatility=0.017,
                     shock_bars=((160, -0.13), (280, -0.10))),
        ScenarioSpec("S24", "갭하락", "3연속 하한가급 갭하락 연쇄", 504, drift=0.0004, volatility=0.019,
                     shock_bars=((250, -0.09), (251, -0.09), (252, -0.09))),
        ScenarioSpec("S25", "갭하락", "갭상승 후 장중 음봉 함정 반복", 505, drift=-0.0016, volatility=0.020,
                     gap_prob=0.06, gap_mean=0.055, gap_std=0.015),

        # 6. 복합 레짐 전환 (Regime Shift & Overfitting Traps)
        ScenarioSpec("S26", "레짐전환", "IS 강세장 → OOS 급락장 (과최적화 함정)", 601, drift=0.0020, volatility=0.015,
                     regime_schedule=((0, 240, 0.0032, 0.014), (240, 420, -0.0042, 0.030))),
        ScenarioSpec("S27", "레짐전환", "IS 약세장 → OOS 강세 전환", 602, drift=0.0000, volatility=0.018,
                     regime_schedule=((0, 240, -0.0025, 0.022), (240, 420, 0.0030, 0.016))),
        ScenarioSpec("S28", "레짐전환", "IS 평온 상승 → OOS 고변동 횡보", 603, drift=0.0010, volatility=0.012,
                     regime_schedule=((0, 240, 0.0022, 0.012), (240, 420, -0.0005, 0.038))),
        ScenarioSpec("S29", "레짐전환", "경기순환 호황·불황·회복 풀사이클", 604, drift=0.0005, volatility=0.019,
                     regime_schedule=((0, 140, 0.0022, 0.016), (140, 280, -0.0024, 0.024), (280, 420, 0.0020, 0.017))),
        ScenarioSpec("S30", "레짐전환", "테마주 +80% 급등 후 -60% 장기 소멸", 605, drift=0.0000, volatility=0.025,
                     regime_schedule=((0, 200, 0.0038, 0.026), (200, 420, -0.0040, 0.032))),
    ]


def generate_scenario_bars(spec: ScenarioSpec) -> List[Bar]:
    return generate_synthetic_ohlcv(
        n_bars=spec.n_bars,
        seed=spec.seed,
        drift=spec.drift,
        volatility=spec.volatility,
        gap_prob=spec.gap_prob,
        gap_mean=spec.gap_mean,
        gap_std=spec.gap_std,
        regime_schedule=list(spec.regime_schedule),
        shock_bars=dict(spec.shock_bars),
    )


def evaluate_overfit_divergence(
    is_result: Dict[str, Any],
    oos_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Computes IS vs OOS divergence (괴리율) and classifies overfitting warning level."""
    is_ret = Decimal(is_result["metrics"]["total_return"]["value"] or "0")
    oos_ret = Decimal(oos_result["metrics"]["total_return"]["value"] or "0")
    is_sharpe = Decimal(is_result["metrics"]["sharpe_ratio"]["value"] or "0")
    oos_sharpe = Decimal(oos_result["metrics"]["sharpe_ratio"]["value"] or "0")
    is_mdd = Decimal(is_result["metrics"]["mdd"]["value"] or "0")
    oos_mdd = Decimal(oos_result["metrics"]["mdd"]["value"] or "0")

    ret_gap_pp = (is_ret - oos_ret).quantize(Q2, rounding=ROUND_HALF_UP)
    mdd_worsen_pp = (oos_mdd - is_mdd).quantize(Q2, rounding=ROUND_HALF_UP)

    if is_ret > D0:
        ret_divergence_ratio = honest_ratio(is_ret - oos_ret, is_ret, as_percent=True)
    else:
        ret_divergence_ratio = honest_ratio(D0, D0, as_percent=True)

    if is_sharpe > D0:
        sharpe_drop_ratio = honest_ratio(is_sharpe - oos_sharpe, is_sharpe, as_percent=True)
    else:
        sharpe_drop_ratio = honest_ratio(D0, D0, as_percent=True)

    # Overfitting warning classification
    level = "OK"
    reasons: List[str] = []
    if is_ret > Decimal("5.00") and oos_ret < Decimal("-2.00"):
        level = "OVERFIT_HIGH"
        reasons.append(f"IS 수익({is_ret}%)→OOS 손실({oos_ret}%) 반전")
    elif ret_gap_pp >= Decimal("12.00"):
        level = "OVERFIT_HIGH"
        reasons.append(f"IS-OOS 수익률 괴리 {ret_gap_pp}pp ≥ 12pp")
    elif ret_gap_pp >= Decimal("6.00") or mdd_worsen_pp >= Decimal("10.00"):
        level = "OVERFIT_MODERATE"
        if ret_gap_pp >= Decimal("6.00"):
            reasons.append(f"IS-OOS 수익률 괴리 {ret_gap_pp}pp ≥ 6pp")
        if mdd_worsen_pp >= Decimal("10.00"):
            reasons.append(f"OOS MDD 악화 +{mdd_worsen_pp}pp ≥ 10pp")

    return {
        "is_return_pct": str(is_ret),
        "oos_return_pct": str(oos_ret),
        "return_gap_pp": str(ret_gap_pp),
        "return_divergence_ratio": ret_divergence_ratio,
        "is_sharpe": str(is_sharpe),
        "oos_sharpe": str(oos_sharpe),
        "sharpe_drop_ratio": sharpe_drop_ratio,
        "is_mdd_pct": str(is_mdd),
        "oos_mdd_pct": str(oos_mdd),
        "mdd_worsen_pp": str(mdd_worsen_pp),
        "warning_level": level,
        "reasons": reasons,
    }


def run_stress_suite(
    strategies: Optional[Sequence[str]] = None,
    cost_config: Optional[CostConfig] = None,
    initial_capital: Decimal = Decimal("10000000"),
    is_split_idx: int = 240,
) -> Dict[str, Any]:
    """Runs all 30 scenarios for each requested strategy with full + IS/OOS evaluation."""
    enabled, reason = is_engine_enabled()
    if not enabled:
        return {
            "status": "DISABLED_ROLLBACK",
            "rollback": True,
            "reason": reason,
        }

    scenarios = build_30_scenarios()
    strat_list = list(strategies) if strategies else list(STRATEGIES.keys())
    cfg = cost_config or CostConfig()

    per_strategy_summary: Dict[str, Any] = {}
    scenario_records: List[Dict[str, Any]] = []

    for strat in strat_list:
        pos_full = 0
        pos_oos = 0
        overfit_high = 0
        overfit_mod = 0
        mdd_breach_20 = 0
        ret_sum = D0
        mdd_max = D0
        worst_scenario_id = ""

        for spec in scenarios:
            bars = generate_scenario_bars(spec)
            full_res = run_backtest(
                bars,
                strategy_name=strat,
                initial_capital=initial_capital,
                cost_config=cfg,
                start_eval_index=0,
                end_eval_index=len(bars) - 1,
            )
            # IS uses bars[0:is_split_idx] strictly (zero OOS data exists in slice)
            is_res = run_backtest(
                bars[:is_split_idx],
                strategy_name=strat,
                initial_capital=initial_capital,
                cost_config=cfg,
                start_eval_index=0,
                end_eval_index=is_split_idx - 1,
            )
            # OOS evaluates bars[is_split_idx:] with causal warmup from IS
            oos_res = run_backtest(
                bars,
                strategy_name=strat,
                initial_capital=initial_capital,
                cost_config=cfg,
                start_eval_index=is_split_idx,
                end_eval_index=len(bars) - 1,
            )

            overfit = evaluate_overfit_divergence(is_res, oos_res)
            full_ret = Decimal(full_res["metrics"]["total_return"]["value"] or "0")
            full_mdd = Decimal(full_res["metrics"]["mdd"]["value"] or "0")
            oos_ret = Decimal(overfit["oos_return_pct"])

            if full_ret > D0:
                pos_full += 1
            if oos_ret > D0:
                pos_oos += 1
            if overfit["warning_level"] == "OVERFIT_HIGH":
                overfit_high += 1
            elif overfit["warning_level"] == "OVERFIT_MODERATE":
                overfit_mod += 1
            if full_mdd >= Decimal("20.00"):
                mdd_breach_20 += 1

            ret_sum += full_ret
            if full_mdd > mdd_max:
                mdd_max = full_mdd
                worst_scenario_id = spec.scenario_id

            scenario_records.append(
                {
                    "strategy": strat,
                    "scenario_id": spec.scenario_id,
                    "regime": spec.regime,
                    "name": spec.name,
                    "full_return": full_res["metrics"]["total_return"]["display"],
                    "full_mdd": full_res["metrics"]["mdd"]["display"],
                    "full_sharpe": full_res["metrics"]["sharpe_ratio"]["display"],
                    "full_win_rate": full_res["metrics"]["win_rate"]["display"],
                    "full_pl_ratio": full_res["metrics"]["profit_loss_ratio"]["display"],
                    "total_cost": full_res["costs"]["total_transaction_cost"],
                    "overfit": overfit,
                }
            )

        n_scen = Decimal(str(len(scenarios)))
        avg_ret = (ret_sum / n_scen).quantize(Q2, rounding=ROUND_HALF_UP)
        per_strategy_summary[strat] = {
            "scenarios_tested": len(scenarios),
            "positive_full_ratio": honest_ratio(Decimal(str(pos_full)), n_scen, as_percent=True),
            "positive_oos_ratio": honest_ratio(Decimal(str(pos_oos)), n_scen, as_percent=True),
            "overfit_high_ratio": honest_ratio(Decimal(str(overfit_high)), n_scen, as_percent=True),
            "overfit_moderate_ratio": honest_ratio(Decimal(str(overfit_mod)), n_scen, as_percent=True),
            "mdd_over_20pct_ratio": honest_ratio(Decimal(str(mdd_breach_20)), n_scen, as_percent=True),
            "avg_full_return_pct": str(avg_ret),
            "worst_mdd_pct": str(mdd_max),
            "worst_mdd_scenario": worst_scenario_id,
        }

    return {
        "status": "OK",
        "total_scenarios": len(scenarios),
        "strategies_tested": strat_list,
        "is_split_index": is_split_idx,
        "summary_by_strategy": per_strategy_summary,
        "records": scenario_records,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="30-scenario investment backtest stress tester")
    parser.add_argument("--strategy", type=str, default=None, help="Single strategy name (default: all 3)")
    parser.add_argument("--json-out", type=str, default=None, help="Optional output JSON path")
    args = parser.parse_args(argv)

    strats = [args.strategy] if args.strategy else None
    report = run_stress_suite(strategies=strats)
    if args.json_out and report.get("status") == "OK":
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, ensure_ascii=False, indent=2)
    compact = {k: v for k, v in report.items() if k != "records"}
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
