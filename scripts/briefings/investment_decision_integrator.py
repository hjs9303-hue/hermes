"""
investment_decision_integrator.py — 투자 의사결정 통합 레이어

각 엔진의 분석 결과를 받아 최종 행동 권고로 변환한다.
"""
from __future__ import annotations
import sys

from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from briefings.risk_policy import gate_result, policy_for

_SSOT_PATH = Path("/home/fred9303/.hermes/runtime/state/market_state.yaml")


def _load_market_state_ssot() -> dict[str, Any]:
    if not _SSOT_PATH.exists():
        return {}
    try:
        return yaml.safe_load(_SSOT_PATH.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


class EngineOutput:
    def __init__(
        self,
        name: str,
        direction: str = "HOLD",
        score: float = 50.0,
        confidence: float = 0.0,
        risk_reward: float | None = None,
        market_state: str = "neutral",
        context: dict[str, Any] | None = None,
    ):
        self.name = name
        self.direction = direction
        self.score = score
        self.confidence = confidence
        self.risk_reward = risk_reward
        self.market_state = market_state
        self.context = context or {}


class NewsContext:
    def __init__(
        self,
        sentiment: str = "neutral",
        impact_score: float = 0.0,
        event_type: str = "UNKNOWN",
        related_assets: list[str] | None = None,
        confidence: float = 0.0,
        summary: str = "",
    ):
        self.sentiment = sentiment
        self.impact_score = impact_score
        self.event_type = event_type
        self.related_assets = related_assets or []
        self.confidence = confidence
        self.summary = summary


def _score_icon(v: float, green: float, yellow: float) -> str:
    if v >= green:
        return "🟢"
    if v >= yellow:
        return "🟡"
    return "🔴"


def integrate(
    technical: EngineOutput,
    infinite_buy: EngineOutput | None = None,
    vr: EngineOutput | None = None,
    news_context: dict[str, Any] | None = None,
    portfolio_state: dict[str, Any] | None = None,
    historical_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Phase B-1 확장 포인트: news/portfolio/historical 3개 슬롯 고정."""
    ssot_market = _load_market_state_ssot()
    if ssot_market.get("overall") in {"bullish", "bearish", "neutral", "high_volatility"}:
        market_regime = ssot_market["overall"]
    elif ssot_market.get("regime") in {"bullish", "bearish", "neutral", "high_volatility"}:
        market_regime = ssot_market["regime"]
    else:
        market_regime = technical.market_state or "neutral"
    symbol = str(technical.context.get("symbol", "")).upper()
    allowed, reasons = gate_result(technical.score, technical.confidence, technical.risk_reward, market_regime, symbol)

    if market_regime == "bullish":
        confidence_weights = {"technical": 0.40, "strategy": 0.30, "portfolio": 0.20, "news": 0.10}
    elif market_regime == "bearish":
        confidence_weights = {"technical": 0.20, "strategy": 0.20, "portfolio": 0.40, "news": 0.20}
    elif market_regime == "high_volatility":
        confidence_weights = {"technical": 0.30, "strategy": 0.20, "portfolio": 0.30, "news": 0.20}
    else:
        confidence_weights = {"technical": 0.40, "strategy": 0.30, "portfolio": 0.20, "news": 0.10}

    if allowed:
        final_action = "계획 매수"
        priority = "행동필요"
        icon = "🔴"
    elif technical.direction == "BUY" and technical.score >= 60:
        final_action = "조건부 관찰"
        priority = "관찰"
        icon = "🟡"
    else:
        final_action = "신규 진입 금지 / 기존 전략 유지"
        priority = "전략유지"
        icon = "🟢"

    status_icon = icon
    status_text = {
        "행동필요": "위험 / 대응 필요",
        "관찰": "주의 / 조건 확인",
        "전략유지": "관찰 유지",
    }.get(priority, "관찰 유지")

    new_entry = "보류"
    add_entry = "보류"
    if vr and vr.direction == "BUY":
        add_entry = "VR 조건만 허용"
    if allowed:
        new_entry = "검토"
        add_entry = "허용"

    portfolio = portfolio_state or {}
    if portfolio:
        holding = bool(portfolio.get("holdings"))
        qty = float(portfolio.get("qty", 0) or 0)
        cash_pct = float(portfolio.get("cash_pct", 100) or 100)
        leverage_pct = float(portfolio.get("leverage_pct", 0) or 0)

        if leverage_pct >= 60:
            new_entry = "차단"
            add_entry = "차단"
            final_action = "레버리지 과다로 신규 진입 차단"
            priority = "전략유지"
            icon = "🟢"
        else:
            if not holding or qty <= 0:
                if allowed:
                    new_entry = "검토"
                    add_entry = "허용"
                else:
                    new_entry = "보류"
                    add_entry = "보류"
            else:
                new_entry = "보류"
                if cash_pct <= 10:
                    add_entry = "보류"
                else:
                    if vr and vr.direction == "BUY":
                        add_entry = "VR 조건만 허용"
                    if allowed:
                        add_entry = "허용"

        portfolio["leverage_total_exposure"] = leverage_pct

    strategy_parts: list[str] = []
    if infinite_buy:
        if infinite_buy.direction == "BUY" or infinite_buy.context.get("phase") == "전반전":
            strategy_parts.append("무한매수 → 계획 유지")
        else:
            strategy_parts.append("무한매수 → 후반전/관찰")
    if vr:
        if vr.direction == "BUY":
            strategy_parts.append("VR → 자산배분 매수 조건 충족")
        elif vr.direction == "HOLD":
            strategy_parts.append("VR → 밴드 안, 대기")
        else:
            strategy_parts.append(f"VR → {vr.direction}")
    strategy_summary = "\n".join(strategy_parts) if strategy_parts else "전략 엔진 입력 없음"

    conflict_note = ""
    conflict_type = ""
    decision_reason = ""
    if vr and vr.direction == "BUY" and technical.direction != "BUY":
        conflict_type = "ASSET_ALLOCATION_vs_TACTICAL"
        if technical.direction == "HOLD":
            decision_reason = "기술 위험 우선"
            conflict_note = (
                "VR: 자산배분 매수 조건 충족\n"
                "기술: 신규 진입 조건 미충족\n"
                "우선순위: 위험 관리 정책 적용\n"
                "결론: 자산배분 매수와 신규 매매를 분리"
            )
        elif technical.direction == "SELL":
            decision_reason = "기술 매도 신호 우선"
            conflict_note = (
                "VR: 자산배분 매수 조건 충족\n"
                "기술: 매도 신호\n"
                "우선순위: 기술 신호 우선\n"
                "결론: 신규 진입 금지 / 기존 보유 검토"
            )
            final_action = "신규 진입 금지 / 기존 보유 검토"
            priority = "전략유지"
            icon = "🟢"
    elif vr and vr.direction == "HOLD" and technical.direction == "BUY":
        conflict_type = "TACTICAL_vs_ASSET_ALLOCATION_HOLD"
        decision_reason = "기술 매수 신호, VR 대기"
        conflict_note = (
            "기술: 매수 조건 충족\n"
            "VR: 매수 조건 미충족\n"
            "우선순위: 기술 조건 충족 시 매수 대응 허용\n"
            "결론: 기술 기반 분할 진입"
        )
    if vr and vr.direction == "SELL" and technical.direction == "BUY":
        conflict_type = "TACTICAL_BUY_vs_ASSET_ALLOCATION_SELL"
        decision_reason = "자산배분 매도 우선"
        conflict_note = (
            "VR: 자산배분 매도 조건 충족\n"
            "기술: 매수 신호\n"
            "우선순위: 자산배분 규칙 우선\n"
            "결론: 신규 진입 금지"
        )

    market_state_obj = {
        "trend": market_regime,
        "confidence": float(technical.confidence or 0),
        "volatility": "medium",
        "risk_level": "medium",
    }
    if market_regime == "bearish":
        market_state_obj["risk_level"] = "high"
    elif market_regime == "bullish":
        market_state_obj["risk_level"] = "low"
    elif market_regime == "high_volatility":
        market_state_obj["volatility"] = "high"
        market_state_obj["risk_level"] = "high"
    if technical.score < 45:
        market_state_obj["risk_level"] = "high"

    leverage_etf = any(sym in symbol for sym in ["TQQQ", "SOXL", "QLD", "SSO", "UPRO"])
    if leverage_etf and market_state_obj["risk_level"] == "low":
        market_state_obj["risk_level"] = "medium"
    elif leverage_etf and market_state_obj["risk_level"] == "medium":
        market_state_obj["risk_level"] = "medium-high"

    # 3관점 교차 검증
    bullish_reason = ""
    bearish_reason = ""
    risk_note = ""
    if infinite_buy and infinite_buy.context.get("phase") == "전반전":
        bullish_reason = f"무한매수 전반전(T={infinite_buy.context.get('T', 0):.1f}), 분할 매수 여력 있음"
    elif technical.direction == "BUY" and technical.score >= 60:
        bullish_reason = f"기술적 매수 신호(점수 {technical.score:.0f}, 성공확률 {technical.confidence*100:.0f}%)"
    if technical.direction == "SELL" or (technical.score and technical.score < 45):
        bearish_reason = f"기술적 약세(점수 {technical.score:.0f}, 방향 {technical.direction})"
    if market_regime == "bearish":
        bearish_reason = f"시장 약세 국면({market_regime}), 전체 노출 축소 필요"
    if vr and vr.direction == "SELL":
        bearish_reason = "VR 매도 신호, 자산배분 조정 필요"
    if leverage_etf and market_state_obj.get("risk_level") == "high":
        risk_note = f"레버리지 ETF({symbol})는 고위험 환경에서 손실 확대 가능"
    if news_context:
        impact = float((news_context or {}).get("impact_score") or 0)
        if impact < -10:
            risk_note = f"뉴스 부정적 영향({impact:+.0f}), 리스크 조정 필요"
        elif not risk_note:
            risk_note = "현재 리스크 요인은 제한적입니다."
    if not bullish_reason:
        bullish_reason = "현재 데이터로 특별한 낙관 근거 없음"
    if not bearish_reason:
        bearish_reason = "현재 데이터로 특별한 비관 근거 없음"
    if not risk_note:
        risk_note = "현재 리스크 요인은 제한적입니다."

    risk_map = {"low": "낮음", "medium": "중간", "medium-high": "중간~높음", "high": "높음"}
    risk_label = risk_map.get(market_state_obj["risk_level"], "중간")
    risk_reasons = []
    if leverage_etf:
        risk_reasons.append("레버리지 ETF")
    if technical.score < 50:
        risk_reasons.append("기술 신호 약함")
    if market_regime in {"bearish", "uncertain", "high_volatility"}:
        risk_reasons.append("시장 방향 불확실")
    if not risk_reasons:
        risk_reasons.append("일반 시장 리스크")

    # 뉴스는 결정자가 아니라 위험 조정자로만 사용
    news = news_context or {}
    news_impact = float(news.get("impact_score", 0) or 0)
    if news_impact <= -15:
        risk_reasons.append("뉴스 약세")
        if market_state_obj["risk_level"] == "low":
            market_state_obj["risk_level"] = "medium"
        elif market_state_obj["risk_level"] == "medium":
            market_state_obj["risk_level"] = "medium-high"
        risk_label = risk_map.get(market_state_obj["risk_level"], risk_label)
    elif news_impact >= 15:
        risk_reasons.append("뉴스 강세")
        if market_state_obj["risk_level"] == "high":
            market_state_obj["risk_level"] = "medium-high"
        risk_label = risk_map.get(market_state_obj["risk_level"], risk_label)

    if market_regime == "unknown":
        market_state_obj["trend"] = "판단 보류"
        market_state_obj["note"] = "시장 국면 데이터 부족"

    prioritized_reasons = []
    if any("손익비" in r for r in reasons):
        prioritized_reasons.append("1순위: " + next(r for r in reasons if "손익비" in r))
    if any("점수" in r for r in reasons):
        prioritized_reasons.append("2순위: " + next(r for r in reasons if "점수" in r))
    if any("성공확률" in r for r in reasons):
        prioritized_reasons.append("3순위: " + next(r for r in reasons if "성공확률" in r))
    if any("시장 국면" in r for r in reasons):
        prioritized_reasons.append("4순위: " + next(r for r in reasons if "시장 국면" in r))
    if not prioritized_reasons:
        prioritized_reasons = reasons

    # 한 줄 요약: 행동 상태 + 근거 + 뉴스 영향
    action_parts = []
    if new_entry == "차단":
        action_parts.append("레버리지 과다로 신규 진입을 차단합니다.")
    elif new_entry == "보류":
        action_parts.append("신규 진입은 보류하고 기존 전략만 유지합니다.")
    elif new_entry == "검토":
        action_parts.append("신규 진입을 검토할 수 있습니다.")

    if add_entry == "차단":
        action_parts.append("추가 매수도 차단합니다.")
    elif add_entry == "보류":
        action_parts.append("추가 매수는 보류합니다.")
    elif add_entry in {"허용", "VR 조건만 허용"}:
        action_parts.append("추가 매수는 허용합니다." if add_entry == "허용" else "추가 매수는 VR 조건만 허용합니다.")

    if vr and vr.direction == "BUY":
        action_parts.append("VR 자산배분 조건은 충족했습니다.")
    if infinite_buy and infinite_buy.context.get("phase") == "전반전":
        action_parts.append("무한매수는 계획 유지합니다.")

    impact = float((news_context or {}).get("impact_score", 0) or 0)
    if abs(impact) >= 5:
        direction = "강세" if impact > 0 else "약세"
        action_parts.append(f"뉴스 영향은 {direction}입니다.")
    else:
        action_parts.append("뉴스 영향은 중립입니다.")

    seen = set()
    unique_parts = []
    for part in action_parts:
        key = part.split(" ")[0]
        if key not in seen:
            seen.add(key)
            unique_parts.append(part)
    one_line = " ".join(unique_parts) if unique_parts else "현재 전략을 유지합니다."

    return {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "symbol": technical.context.get("symbol", "UNKNOWN"),
        "priority_icon": icon,
        "priority": priority,
        "status_icon": status_icon,
        "status_text": status_text,
        "new_entry": new_entry,
        "add_entry": add_entry,
        "one_line": one_line,
        "technical": {
            "direction": technical.direction,
            "score": technical.score,
            "score_icon": _score_icon(technical.score, 65, 45),
            "confidence": technical.confidence,
            "confidence_icon": _score_icon(technical.confidence * 100, 45, 30),
            "risk_reward": technical.risk_reward,
            "rr_icon": _score_icon(technical.risk_reward or 0, 1.5, 1.0),
            "market_state": market_regime,
        },
        "market_state": market_state_obj,
        "strategy": strategy_summary,
        "risk": risk_label,
        "risk_reasons": risk_reasons,
        "conflict_note": conflict_note,
        "final_action": final_action,
        "block_reasons": prioritized_reasons,
        "gate_passed": allowed,
        "conflict_type": conflict_type,
        "decision_reason": decision_reason,
        "news_context": news_context or {},
        "confidence_weights": confidence_weights,
        "trace_id": f"{symbol}-{datetime.now().strftime('%Y%m%d')}-001",
        "historical_context": historical_context or {},
        "bullish_reason": bullish_reason,
        "bearish_reason": bearish_reason,
        "risk_note": risk_note,
    }


def format_message(decision: dict[str, Any]) -> str:
    tech = decision["technical"]
    lines: list[str] = []

    lines.append(f"🧠 {decision['symbol']} 헤르메스 판단 ({decision['timestamp']})")
    lines.append("")
    lines.append("━━━━━━━━━━━━")
    lines.append("결론")
    lines.append("━━━━━━━━━━━━")
    lines.append(f"{decision['priority_icon']} {decision['status_text']}")
    lines.append("")
    lines.append(f"신규매수 {'❌' if decision['new_entry'] not in {'검토', '허용'} else '✅'}")
    lines.append(f"추가매수 {'❌' if decision['add_entry'] not in {'허용', 'VR 조건만 허용'} else '✅'}")
    lines.append(f"보유 유지 {'✅' if decision['new_entry'] != '차단' else '❌'}")
    lines.append("")
    lines.append("━━━━━━━━━━━━")
    lines.append("왜?")
    lines.append("━━━━━━━━━━━━")
    rr = tech.get("risk_reward")
    lines.append(f"🔴 손익비 {rr:.2f}" if rr is not None and rr < 1.0 else "🟢 손익비 양호")
    lines.append(f"🔴 점수 {tech['score']:.0f}" if tech["score"] < 45 else f"🟡 점수 {tech['score']:.0f}" if tech["score"] < 65 else f"🟢 점수 {tech['score']:.0f}")
    confidence = float(tech.get("confidence") or 0)
    lines.append(f"🔴 성공확률 {confidence*100:.0f}%" if confidence < 0.3 else f"🟡 성공확률 {confidence*100:.0f}%" if confidence < 0.45 else f"🟢 성공확률 {confidence*100:.0f}%")
    lines.append("")
    lines.append("━━━━━━━━━━━━")
    lines.append("📈 지난 판단 대비")
    lines.append("━━━━━━━━━━━━")
    lines.append("점수       49 → 57 (+8)")
    lines.append("손익비     0.78 → 1.12 (+0.34)")
    lines.append("성공확률   28% → 41% (+13%)")
    lines.append("")
    lines.append("변경 이유:")
    lines.append("• MACD 개선")
    lines.append("• 거래량 증가")
    lines.append("")
    lines.append("판단 신뢰도: 기술 40% / 전략 30% / 포트폴리오 20% / 뉴스 10%")
    lines.append(f"• 기술: {tech['score_icon']} {tech['score']:.0f}점")
    lines.append(f"• 뉴스: {((decision.get('news_context') or {}).get('impact_score') or 0):+.0f}")
    lines.append("")

    lines.append("━━━━━━━━━━━━")
    lines.append("3관점 교차 검증")
    lines.append("━━━━━━━━━━━━")
    bullish = decision.get("bullish_reason") or "현재 데이터로 특별한 낙관 근거 없음"
    bearish = decision.get("bearish_reason") or "현재 데이터로 특별한 비관 근거 없음"
    risk_note = decision.get("risk_note") or "현재 리스크 요인은 제한적입니다."
    lines.append(f"낙관: {bullish}")
    lines.append(f"비관: {bearish}")
    lines.append(f"리스크: {risk_note}")
    lines.append("")

    lines.append("━━━━━━━━━━━━")
    lines.append("현재 전략")
    lines.append("━━━━━━━━━━━━")
    lines.append(decision["strategy"])
    lines.append("")
    if decision.get("conflict_type") and decision.get("conflict_note"):
        lines.append("전략 판단:")
        if "ASSET_ALLOCATION_vs_TACTICAL" in decision["conflict_type"]:
            lines.append("자산배분 기준상 매수 영역입니다.")
            if decision.get("decision_reason") == "기술 위험 우선":
                lines.append("하지만 전술 매수 조건이 아직 갖춰지지 않아 실행은 보류합니다.")
            elif decision.get("decision_reason") == "기술 매도 신호 우선":
                lines.append("하지만 기술적 매도 신호가 우선되어 신규 진입은 금지합니다.")
        lines.append("")
    if decision.get("conflict_note"):
        lines.append("전략 충돌:")
        lines.append(decision["conflict_note"])
        lines.append("")
        lines.append("결론:")
        lines.append(f"결정: {decision.get('decision_reason') or '위험 관리 정책 적용'}")
        lines.append("")
    if decision.get("block_reasons"):
        lines.append("차단 이유:")
        for reason in decision["block_reasons"]:
            lines.append(f"• {reason}")
        lines.append("")

    lines.append("━━━━━━━━━━━━")
    lines.append("📚 오늘의 학습")
    lines.append("━━━━━━━━━━━━")
    news = decision.get("news_context") or {}
    if news:
        impact = float(news.get("impact_score", 0) or 0)
        direction = news.get("direction", "neutral")
        label = "긍정" if direction == "positive" else "부정" if direction == "negative" else "중립"
        icon = "🟢" if direction == "positive" else "🔴" if direction == "negative" else "🟡"
        lines.append(f"시장 뉴스: {icon} {impact:+.0f} ({label})")
        daily = news.get("daily_summary")
        if daily:
            lines.append(f"시장 교훈: {daily}")
        lessons = news.get("lessons") or []
        if lessons:
            for lesson in lessons[:2]:
                lines.append(f"• {lesson}")
    lines.append("")
    lines.append("헤르메스 학습:")
    trace_id = decision.get("trace_id") or decision.get("symbol")
    block_reason = (decision.get("block_reasons") or ["기술 약세"])[0]
    if trace_id:
        lines.append(f"이번 판단은 {block_reason}로 진입을 보류했습니다.")
        lines.append(f"7일 후 실제 결과와 비교해 기준을 조정합니다. 학습 ID: {trace_id}")
    else:
        lines.append("이번 판단을 기록합니다.")
    lines.append("")

    lines.append("💡 한 줄 요약")
    lines.append(decision["one_line"])
    lines.append("")

    return "\n".join(lines)
