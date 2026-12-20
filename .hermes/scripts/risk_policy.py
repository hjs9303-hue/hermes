"""
risk_policy.py — 시장 상태와 상품 특성에 따른 BUY 게이트 정책

고정 임계값 대신 시장 국면과 상품 유형에 따라 기준을 조정한다.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class MarketRegimePolicy:
    score_min: float
    confidence_min: float
    risk_reward_min: float
    allow_buy: bool


_POLICIES: dict[str, MarketRegimePolicy] = {
    "bullish": MarketRegimePolicy(score_min=60.0, confidence_min=0.40, risk_reward_min=1.0, allow_buy=True),
    "neutral": MarketRegimePolicy(score_min=65.0, confidence_min=0.45, risk_reward_min=1.2, allow_buy=True),
    "bearish": MarketRegimePolicy(score_min=75.0, confidence_min=0.55, risk_reward_min=1.5, allow_buy=False),
}


def policy_for(regime: str) -> MarketRegimePolicy:
    return _POLICIES.get(regime.lower(), _POLICIES["neutral"])


def adjust_for_leverage(policy: MarketRegimePolicy, symbol: str) -> MarketRegimePolicy:
    sym = str(symbol or "").upper()
    leverage_etf = any(x in sym for x in ["TQQQ", "SOXL", "QLD", "SSO", "UPRO"])
    if not leverage_etf or not policy.allow_buy:
        return policy
    return MarketRegimePolicy(
        score_min=policy.score_min + 10.0,
        confidence_min=policy.confidence_min,
        risk_reward_min=policy.risk_reward_min + 0.3,
        allow_buy=policy.allow_buy,
    )


def gate_result(score: float, confidence: float, risk_reward: float | None, regime: str, symbol: str = "") -> tuple[bool, list[str]]:
    p = adjust_for_leverage(policy_for(regime), symbol)
    reasons: list[str] = []
    if not p.allow_buy:
        reasons.append("시장 국면이 하락장이라 신규 매수를 금지합니다")
        return False, reasons
    if score < p.score_min:
        reasons.append(f"점수 부족 {score:.0f} < {p.score_min:.0f}")
    if confidence < p.confidence_min:
        reasons.append(f"성공확률 낮음 {confidence*100:.0f}% < {p.confidence_min*100:.0f}%")
    rr = risk_reward if risk_reward is not None else 0.0
    if rr < p.risk_reward_min:
        reasons.append(f"손익비 부족 {rr:.2f} < {p.risk_reward_min:.1f}")
    return (len(reasons) == 0, reasons)
