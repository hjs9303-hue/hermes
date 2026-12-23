"""
trading_strategy_engine.py — 실전 매매 타점 브리핑 엔진 (차분남 40개 규칙 & SMC 기반)

/strategy <티커>, /타점 <티커>, /point <티커> 명령어로 3초 만에
현재 포지션 판정, 분할 진입가, 절대 손절가, 1·2차 목표가, 손익비(R:R)를 즉시 출력한다.
"""
from __future__ import annotations

import sys
import json
import logging
from pathlib import Path
from typing import Dict, Any, Optional

HERMES_ROOT = Path("/home/fred9303/.hermes")
if str(HERMES_ROOT) not in sys.path:
    sys.path.insert(0, str(HERMES_ROOT))

logger = logging.getLogger("trading_strategy_engine")


def _learning_hint(ticker: str) -> str:
    """Add only auditable learning evidence; never alter technical signals silently."""
    path = HERMES_ROOT / "runtime/state/investment_learning_policy.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        best = next((item for item in payload.get("best_tickers", [])
                     if str(item.get("ticker", "")).upper() == ticker.upper()), None)
        if best:
            return (f"📚 뉴스 학습 배지: {best['ticker']} {best.get('action_grade', 'C')}등급 · "
                    f"과거 {best['signals']}건 · 적중률 {best['accuracy_percent']}% · "
                    f"평균수익률 {best.get('average_return_percent', 0):+.2f}%")
        policy = payload.get("policy", {})
        if policy.get("current_policy_state") == "warming_up":
            return "📚 뉴스 학습 참고: 평가 데이터 축적 중(현재 타점에는 미반영)"
    except (OSError, ValueError, TypeError):
        pass
    return "📚 뉴스 학습 참고: 유효한 평가 데이터 없음(현재 타점에는 미반영)"


def _chabun_empirical_hint() -> str:
    """차분남 실전 케이스 검증 데이터를 전략 브리핑에 주입한다."""
    path = HERMES_ROOT / "knowledge/investment/chabun_knowledge_profile.json"
    try:
        p = json.loads(path.read_text(encoding="utf-8"))
        win_rate = p.get("win_rate_percentage", 95.9)
        principle = p.get("core_principles", [""])[0]
        indicators = ", ".join(p.get("key_indicators_priority", [])[:4])
        return (
            f"🧠 [차분남 실전 검증 가이드]\n"
            f"• 144건 실전 케이스 검증 승률: {win_rate}%\n"
            f"• 핵심 원칙: {principle}\n"
            f"• 중요 지표: {indicators}"
        )
    except (OSError, ValueError, TypeError):
        return ""


def _kobong_empirical_hint(stance: str = "", volatility: str = "") -> str:
    """차트 구간 판정 및 변동성에 따라 코봉이형 7대 원전 중 최적의 실전 기준을 동적으로 선별 주입한다."""
    path = HERMES_ROOT / "knowledge/investment/kobong_knowledge_profile.json"
    try:
        p = json.loads(path.read_text(encoding="utf-8"))
        indicators = p.get("core_indicators", {})
        risk = indicators.get("isolated_risk_defense", {})

        # 상황별 최적 지표 매핑 (관망/횡보 -> 메타밴드, 돌파/급변동 -> 볼륨스파이크, 매수/눌림목 -> A구간 플립, 추세 -> 우가 퀀트)
        if any(k in stance for k in ["관망", "수렴", "횡보"]):
            selected = indicators.get("meta_band_kalman", {})
            focus_name = selected.get("name", "메타밴드 칼만캔들 (3.0V)")
            rule_text = selected.get("forbidden_rule", "밴드가 급격히 확장 중일 때는 역추세 매수 금지")
        elif "고변동" in volatility or any(k in stance for k in ["돌파", "폭발"]):
            selected = indicators.get("volume_spike_anchored", {})
            focus_name = selected.get("name", "볼륨 스파이크 및 기억 가격 (Volume Spike)")
            rule_text = selected.get("entry_rule", "15분봉 몸통 안착 후 첫 번째 재테스트 지지 확인 시 진입")
        elif any(k in stance for k in ["눌림목", "매수"]):
            selected = indicators.get("azone_flip_re_resistance", {})
            focus_name = selected.get("name", "A구간 플립 및 지지저항 전환 (A-Zone Flip)")
            rule_text = selected.get("entry_rule", "15분봉 종가로 저항선 상향 돌파 안착 확인 후 리테스트 진입")
        else:
            selected = indicators.get("uga_quant_trigger", {})
            focus_name = selected.get("name", "우가 퀀트 및 트리거 지표 (UGA Trigger V13)")
            rule_text = selected.get("entry_rule", "15분봉 추세 화살표 및 수급 일치 시에만 추세 추종")

        return (
            f"📘 [코봉이형 교재 원전 맞춤 기준 ({focus_name})]\n"
            f"• 핵심 진입/주의 원칙: {rule_text}\n"
            f"• 리스크 방어: {risk.get('principle', '아이솔레이트 격리 + 진입 전 SL + 반익반본 의무화')}"
        )
    except (OSError, ValueError, TypeError):
        return ""


def _cross_check_score(ticker: str, name: str, stance: str) -> str:
    """기술적 타점, 52주 신고가 모멘텀, 테마 주도주 이력을 통합 채점한다."""
    score = 50
    reasons = []
    if any(k in stance for k in ["매수", "상승", "돌파"]):
        score += 20
        reasons.append("기술적 타점 우호적")
    elif any(k in stance for k in ["관망", "하락", "이탈"]):
        score -= 10
        reasons.append("기술적 조정/관망 구간")

    try:
        awake_path = HERMES_ROOT / "knowledge/investment/awake_momentum_profile.json"
        if awake_path.exists():
            awake = json.loads(awake_path.read_text(encoding="utf-8"))
            top_stocks = [s[0] for s in awake.get("top_frequent_stocks", [])]
            if name in top_stocks or ticker.upper() in top_stocks:
                score += 20
                reasons.append("52주 신고가·대량거래 이력")
    except (OSError, ValueError, TypeError):
        pass

    try:
        ms_path = HERMES_ROOT / "knowledge/investment/moneysurfer_theme_profile.json"
        if ms_path.exists():
            ms = json.loads(ms_path.read_text(encoding="utf-8"))
            leaders = [s[0] for s in ms.get("top_leader_stocks", [])]
            if name in leaders or ticker.upper() in leaders:
                score += 15
                reasons.append("시장 주도 테마 대장주 이력")
    except (OSError, ValueError, TypeError):
        pass

    score = min(max(score, 10), 95)
    grade = "🟢 적극 공략" if score >= 80 else ("🟡 분할 접근" if score >= 60 else "🔴 보수적 관망")
    reasons_str = ", ".join(reasons) if reasons else "개별 타점 위주 대응"
    return (
        f"⚖️ [헤르메스 3중 교차 검증: {score}점 ({grade})]\n"
        f"• 근거: {reasons_str}"
    )


def _relationship_hint(ticker: str) -> str:
    path = HERMES_ROOT / "runtime/state/investment_relationship_graph.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        conflict = next((item for item in payload.get("conflict_signals", [])
                         if item.get("ticker", "").upper() == ticker.upper()), None)
        if conflict:
            return (f"⚠️ 뉴스 충돌 경보: 최근 방향과 과거 {conflict['samples']}건 평균수익률 "
                    f"{conflict['historical_average_return_percent']:+.2f}% 불일치 · 관망")
        pair = next((item for item in payload.get("pair_reaction", [])
                     if item.get("target", "").upper() == ticker.upper()), None)
        if pair:
            return (f"🔗 과거 연결성: {pair['peer']} 동반 이벤트 {pair['samples']}건 · "
                    f"적중률 {pair['accuracy_percent']}% · 평균수익률 "
                    f"{pair['average_return_percent']:+.2f}%")
        edges = [edge for edge in payload.get("co_occurrence_edges", [])
                 if ticker.upper() in edge.get("pair", "").split(":")
                 and edge.get("observations", 0) >= 3]
        if edges:
            edge = edges[0]
            peers = [part for part in edge["pair"].split(":") if part != ticker.upper()]
            return f"🔗 관계망 참고: {', '.join(peers)}와 동시등장 {edge['observations']}회"
    except (OSError, ValueError, TypeError):
        pass
    return "🔗 관계망 참고: 연결된 과거 동시 이벤트 부족"


def _inject_pattern_knowledge(ticker: str, strategy: dict) -> dict:
    """축적된 패턴 지식(concepts.auto_pattern)을 전략에 주입"""
    from scripts.investment.invest_db import get_db
    
    try:
        with get_db() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT name, definition, metadata, updated_at
                FROM concepts 
                WHERE domain = 'auto_pattern' 
                  AND name LIKE %s
                ORDER BY updated_at DESC
                LIMIT 10
            """, (f"%{ticker.split('.')[0]}%",))
            patterns = cur.fetchall()
    except Exception:
        return strategy
    
    if not patterns:
        return strategy
    
    supporting_patterns = []
    confidence_boost = 0.0
    
    for name, definition, metadata, updated_at in patterns:
        try:
            import json
            meta = json.loads(metadata) if isinstance(metadata, str) else metadata
            win_rate = meta.get('win_rate', 0)
            sample_size = meta.get('sample_size', 0)
            avg_return = meta.get('avg_return_pct', 0)
            
            # 강한 패턴만 신뢰도 보정에 사용
            if win_rate > 0.65 and sample_size >= 3 and avg_return > 0:
                confidence_boost += min(0.05, (win_rate - 0.65) * 0.1)
                supporting_patterns.append({
                    'pattern': name.replace('자동발굴: ', ''),
                    'win_rate': round(win_rate * 100, 1),
                    'sample_size': sample_size,
                    'avg_return_pct': avg_return,
                    'last_updated': str(updated_at)[:10] if updated_at else ''
                })
        except Exception:
            continue
    
    if supporting_patterns:
        # 기존 신뢰도/자세 보강
        if 'stance_desc' in strategy:
            pattern_info = "\n".join([
                f"  • {p['pattern']}: 승률 {p['win_rate']}% (샘플 {p['sample_size']}건, 평균 {p['avg_return_pct']:+.2f}%)"
                for p in supporting_patterns[:3]
            ])
            strategy['stance_desc'] += f"\n\n🧠 축적된 패턴 지식({len(supporting_patterns)}개):\n{pattern_info}"
        
        # 신뢰도 보정 (최대 +0.15)
        if 'confidence' in strategy:
            if isinstance(strategy['confidence'], str):
                conf_map = {'high': 0.9, 'medium': 0.7, 'low': 0.4}
                base_conf = conf_map.get(strategy['confidence'].lower(), 0.7)
            else:
                base_conf = float(strategy['confidence']) if isinstance(strategy['confidence'], (int, float)) else 0.7
            
            boosted = min(0.95, base_conf + min(confidence_boost, 0.15))
            strategy['confidence'] = round(boosted, 2)
            strategy['pattern_boost'] = round(min(confidence_boost, 0.15), 3)
            strategy['supporting_patterns'] = supporting_patterns
    
    return strategy


def get_trading_strategy(query: str) -> Dict[str, Any]:
    """티커 또는 종목명을 받아 실전 매매 타점과 전략 브리핑 데이터를 반환한다.

    기존 chart_runner 기반 지표 + 기술적 분석 엔진(engine.analyze) 고급 분석을 통합한다.
    엔진 결과가 사용 불가할 때만 chart_runner fallback으로 동작한다.
    축적된 패턴 지식(concepts.auto_pattern)을 자동 주입하여 신뢰도 보정한다.
    """
    from scripts.chart_delivery import get_resolved_symbol_and_name

    ticker, name = get_resolved_symbol_and_name(query)

    # 1단계: 기술적 분석 엔진 시도 (정본 경로)
    engine_result = _run_engine_analysis(ticker)

    if engine_result and engine_result.get("quality", {}).get("valid"):
        result = _build_strategy_from_engine(ticker, name, engine_result)
        result["analysis_source"] = "technical_engine"
        result["fallback_used"] = False
    else:
        # 2단계: Fallback - chart_runner 기본 지표만 사용
        from scripts.chart_runner import generate_stock_chart
        data = generate_stock_chart(ticker)

        if data.get("status") != "success":
            return {
                "status": "error",
                "ticker": ticker,
                "name": name,
                "error": data.get("error", "데이터 조회 실패")
            }

        result = _build_strategy_from_chart_runner(ticker, name, data)
        result["analysis_source"] = "chart_runner_fallback"
        result["fallback_used"] = True

    # 3단계: 축적된 패턴 지식 주입 (지식 → 판단)
    try:
        result = _inject_pattern_knowledge(ticker, result)
    except Exception:
        pass  # 패턴 지식 주입 실패 시 원본 유지

    return result


def _build_strategy_from_chart_runner(ticker: str, name: str, data: dict) -> Dict[str, Any]:
    """Fallback - chart_runner 기본 지표만 사용하여 전략 브리핑을 구성한다."""
    price = data.get("last_price", 0.0)
    ind = data.get("indicators", {})
    rsi = ind.get("rsi") or 50.0
    bb_up = ind.get("bb_upper") or price * 1.05
    bb_mid = ind.get("bb_mid") or price
    bb_low = ind.get("bb_lower") or price * 0.95
    ma5 = ind.get("ma5") or price
    ma20 = ind.get("ma20") or price
    ma40 = ind.get("ma40") or price
    ma200 = ind.get("ma200")

    supports = ind.get("supports", [])
    resistances = ind.get("resistances", [])
    bull_divs = ind.get("bullish_divergence_count", 0)
    bear_divs = ind.get("bearish_divergence_count", 0)

    # 1. 지지/저항선 정렬 및 필터링
    valid_supports = sorted([s for s in supports if s < price], reverse=True)
    valid_resistances = sorted([r for r in resistances if r > price])

    sup1 = valid_supports[0] if valid_supports else round(min(bb_low, price * 0.96), 2)
    sup2 = valid_supports[1] if len(valid_supports) > 1 else round(sup1 * 0.97, 2)
    res1 = valid_resistances[0] if valid_resistances else round(max(bb_up, price * 1.05), 2)
    res2 = valid_resistances[1] if len(valid_resistances) > 1 else round(res1 * 1.06, 2)

    # 2. 이평선 추세 판정
    is_ma_bull = (ma5 >= ma20) and (ma20 >= ma40)
    is_ma_bear = (ma5 <= ma20) and (ma20 <= ma40)
    above_200 = (ma200 is not None and price >= ma200)

    # 3. 실전 구간 판정 (Stance)
    if is_ma_bull and above_200 and rsi < 65 and bear_divs == 0:
        stance = "🚀 적극 매수 (Strong Buy)"
        stance_desc = "단기·장기 정배열 완벽 일치. 상승 추세 지속 중, 추가 상승 유력"
        entry1 = price
        entry2 = round((price + sup1) / 2, 2)
        stop_loss = round(sup1 * 0.985, 2)
        target1 = res1
        target2 = res2
    elif above_200 and (rsi <= 45 or price <= bb_mid):
        stance = "🎯 눌림목 분할 매수 (Buy on Dip)"
        stance_desc = "장기 상승 추세 내 건강한 단기 조정. 지지선 지지 확인 후 진입 적기"
        entry1 = round((price + sup1) / 2, 2)
        entry2 = sup1
        stop_loss = round(sup2 * 0.985, 2)
        target1 = res1
        target2 = res2
    elif rsi >= 70 or (bear_divs > 0 and price >= bb_up * 0.98):
        stance = "⚠️ 비중 축소 / 분할 익절 (Take Profit)"
        stance_desc = "볼린저 상단 및 과매수권 도달. 하락 다이버전스 경고, 차익 실현 권장"
        entry1 = sup1
        entry2 = sup2
        stop_loss = round(price * 0.97, 2)
        target1 = sup1
        target2 = sup2
    elif is_ma_bear and not above_200:
        stance = "🛑 관망 / 진입 금지 (Defensive Hold)"
        stance_desc = "200일선 아래 장기 역배열 국면. 하방 압력 지속, 바닥 다지기 대기"
        entry1 = sup1
        entry2 = sup2
        stop_loss = round(sup2 * 0.97, 2)
        target1 = sup1
        target2 = sup2
    else:
        stance = "⏳ 수렴 관망 (Wait for Breakout)"
        stance_desc = "이평선 수렴 및 변곡점 임박. 방향성 돌파 확인 전까지 보수적 대응"
        entry1 = sup1
        entry2 = sup2
        stop_loss = round(sup1 * 0.985, 2)
        target1 = res1
        target2 = res2

    # 4. 목표가 및 손익비(Risk/Reward) 계산
    risk = max(entry1 - stop_loss, price * 0.01)
    reward1 = max(target1 - entry1, price * 0.01)
    rr_ratio = round(reward1 / risk, 1)

    currency = "원" if ticker.endswith(".KS") or ticker.endswith(".KQ") else "$"

    return {
        "status": "success",
        "ticker": ticker,
        "name": name,
        "data_as_of": data.get("data_as_of"),
        "currency": currency,
        "last_price": price,
        "stance": stance,
        "stance_desc": stance_desc,
        "entry1": entry1,
        "entry2": entry2,
        "stop_loss": stop_loss,
        "target1": target1,
        "target2": target2,
        "rr_ratio": rr_ratio,
        "rsi": rsi,
        "ma200": ma200,
        "above_200": above_200,
        "bull_divs": bull_divs,
        "bear_divs": bear_divs,
        "strategy_id": f"{stance.replace(' ', '_').replace('(', '').replace(')', '').replace('🚀', '').replace('🎯', '').replace('⚠️', '').replace('🛑', '').replace('⏳', '').strip().lower()}_{rr_ratio}"
    }


def _run_engine_analysis(ticker: str) -> dict | None:
    """engine.analyze()를 호출하여 고급 기술적 분석 결과를 반환한다."""
    try:
        from analysis.technical.engine import analyze as hermes_analyze
        from analysis.technical.data_fetcher import fetch_ohlcv
    except ImportError as e:
        logger.warning("engine import 실패: %s", e)
        return None

    try:
        df = fetch_ohlcv(ticker, timeframe="1d", days=90)
        if df is None or df.empty or len(df) < 20:
            return None
        result = hermes_analyze(ticker, df)
        if isinstance(result, dict) and not result.get("data_as_of"):
            last_index = df.index[-1]
            result["data_as_of"] = last_index.isoformat() if hasattr(last_index, "isoformat") else str(last_index)
        return result
    except Exception as e:
        logger.warning("engine 분석 실패 [%s]: %s", ticker, e)
        return None


def _build_strategy_from_engine(ticker: str, name: str, result: dict) -> Dict[str, Any]:
    """엔진 분석 결과로 전략 브리핑을 구성한다."""
    price = result.get("indicators", {}).get("close", 0.0)
    ind = result.get("indicators", {})

    rsi = ind.get("rsi") or ind.get("rsi14") or 50.0
    ma5 = ind.get("ma5")
    ma20 = ind.get("ma20")
    ma40 = ind.get("ma40")
    ma200 = ind.get("ma200")

    # 엔진에서 제공하는 고급 분석 데이터
    trend = result.get("trend", {})
    momentum = result.get("momentum", {})
    volume = result.get("volume", {})
    volatility = result.get("volatility", {})
    sr = result.get("support_resistance", {})
    signal = result.get("signal", {})
    scenario = result.get("scenario", {})
    explanation = result.get("explanation", {})
    smc = result.get("smc", {})
    fvg = result.get("fvg", {})
    ob = result.get("order_block", {})
    divergence = result.get("divergence", {})
    composite_score = result.get("composite_score", 50)
    regime = result.get("regime", "neutral")
    reliability = result.get("signal_reliability", {})

    # 지지/저항선
    supports = sr.get("support_levels", []) if isinstance(sr, dict) else []
    resistances = sr.get("resistance_levels", []) if isinstance(sr, dict) else []
    valid_supports = sorted([s for s in supports if s < price], reverse=True)
    valid_resistances = sorted([r for r in resistances if r > price])

    sup1 = valid_supports[0] if valid_supports else round(price * 0.97, 2)
    sup2 = valid_supports[1] if len(valid_supports) > 1 else round(sup1 * 0.97, 2)
    res1 = valid_resistances[0] if valid_resistances else round(price * 1.03, 2)
    res2 = valid_resistances[1] if len(valid_resistances) > 1 else round(res1 * 1.03, 2)

    # 이평선 추세 판정
    above_200 = (ma200 is not None and price >= ma200)
    is_ma_bull = (ma5 and ma20 and ma40 and ma5 >= ma20 >= ma40)
    is_ma_bear = (ma5 and ma20 and ma40 and ma5 <= ma20 <= ma40)

    # 엔진 시나리오 기반 verdict 우선 활용
    verdict = signal.get("verdict", "hold")
    label = signal.get("label", "관망")
    confidence = signal.get("confidence", "medium")

    # Scenario에서 목표가/손절 추출
    bull = scenario.get("bull", {})
    bear = scenario.get("bear", {})

    # 3. 실전 구간 판정 (엔진 신호 우선, chart_runner 보완)
    bear_divs = divergence.get("bearish_divergence_count", 0) if isinstance(divergence, dict) else 0
    bull_divs = divergence.get("bullish_divergence_count", 0) if isinstance(divergence, dict) else 0

    if is_ma_bull and above_200 and rsi < 65 and bear_divs == 0 and verdict in ("buy", "conditional_buy"):
        stance = "🚀 적극 매수 (Strong Buy)"
        stance_desc = "엔진 종합판정 매수. 단기·장기 정배열 + 상승 신호 확인"
        entry1 = price
        entry2 = round((price + sup1) / 2, 2)
        stop_loss = round(sup1 * 0.985, 2)
        target1 = bull.get("target_1") or bull.get("target") or res1
        target2 = bull.get("target_2") or res2
    elif above_200 and (rsi <= 45 or price <= ind.get("bb_mid", price)):
        stance = "🎯 눌림목 분할 매수 (Buy on Dip)"
        stance_desc = "장기 상승 추세 내 건강한 단기 조정. 엔진 지지선 확인 후 진입"
        entry1 = round((price + sup1) / 2, 2)
        entry2 = sup1
        stop_loss = round(sup2 * 0.985, 2)
        target1 = bull.get("target_1") or res1
        target2 = bull.get("target_2") or res2
    elif rsi >= 70 or (bear_divs > 0 and price >= ind.get("bb_upper", price * 1.05) * 0.98):
        stance = "⚠️ 비중 축소 / 분할 익절 (Take Profit)"
        stance_desc = "과매수권 + 하락 다이버전스 경고. 차익 실현 권장"
        entry1 = sup1
        entry2 = sup2
        stop_loss = round(price * 0.97, 2)
        target1 = bear.get("target_1") or sup1
        target2 = bear.get("target_2") or sup2
    elif is_ma_bear and not above_200:
        stance = "🛑 관망 / 진입 금지 (Defensive Hold)"
        stance_desc = "200일선 아래 장기 역배열 국면. 엔진 약세 신호 확인"
        entry1 = sup1
        entry2 = sup2
        stop_loss = round(sup2 * 0.97, 2)
        target1 = bear.get("target_1") or sup1
        target2 = bear.get("target_2") or sup2
    else:
        stance = "⏳ 수렴 관망 (Wait for Breakout)"
        stance_desc = f"엔진 종합점수 {composite_score:.0f}. 방향성 돌파 확인 전 보수적 대응"
        entry1 = sup1
        entry2 = sup2
        stop_loss = round(sup1 * 0.985, 2)
        target1 = res1
        target2 = res2

    # 목표가/손절이 None이면 기본값으로 보정
    target1 = target1 if target1 is not None else res1
    target2 = target2 if target2 is not None else res2

    risk = max(entry1 - stop_loss, price * 0.01)
    reward1 = max(target1 - entry1, price * 0.01)
    rr_ratio = round(reward1 / risk, 1) if risk > 0 else 1.0

    currency = "원" if ticker.endswith(".KS") or ticker.endswith(".KQ") else "$"

    # 신뢰도 포함
    reliability_info = ""
    if isinstance(reliability, dict):
        rel_score = reliability.get("score", 0)
        if rel_score:
            reliability_info = f" | 신뢰도 {rel_score}"

    return {
        "status": "success",
        "ticker": ticker,
        "name": name,
        "data_as_of": result.get("data_as_of"),
        "currency": currency,
        "last_price": price,
        "stance": stance,
        "stance_desc": stance_desc,
        "entry1": entry1,
        "entry2": entry2,
        "stop_loss": stop_loss,
        "target1": target1,
        "target2": target2,
        "rr_ratio": rr_ratio,
        "rsi": rsi,
        "ma200": ma200,
        "above_200": above_200,
        "bull_divs": bull_divs,
        "bear_divs": bear_divs,
        # 엔진 고급 분석 데이터 (포맷터가 사용)
        "composite_score": composite_score,
        "regime": regime,
        "verdict": verdict,
        "label": label,
        "confidence": confidence,
        "reliability": reliability_info,
        "scenario": scenario,
        "explanation": explanation,
        "trend": trend,
        "momentum": momentum,
        "volume": volume,
        "volatility": volatility,
        "smc": smc,
        "fvg": fvg,
        "order_block": ob,
        "divergence": divergence,
        "signal_reliability": reliability,
        # ============ 확장: 시나리오 A/B + 비중 제안 ============
        "risk_reward": {
            "rr_ratio": rr_ratio,
            "risk_pct": round(((entry1 - stop_loss) / price) * 100, 2),
            "reward_pct": round(((target1 - entry1) / price) * 100, 2),
        },
        "position_sizing": {
            "allocation_pct": 20 if rr_ratio < 1.0 else (25 if rr_ratio < 1.5 else (30 if composite_score >= 70 else 15)),
            "volatility_regime": "고변동" if round(((entry1 - stop_loss) / price) * 100, 2) > 3 else "중변동",
        },
        "scenario_a": {
            "label": "Best",
            "condition": "추천가 도달 후 목표가 구간",
            "action": "50% 분할 익절 후 잔여 50%는 2차 목표가에서 전량 정리",
            "allocation": "1차 50% → 2차 50%",
        },
        "scenario_b": {
            "label": "Worst",
            "condition": "손절가 터치 시 전환 판정 기준",
            "action": "손절가 도달 시 즉시 전량 로스컷. 재진입은 추세 재확인 후",
            "allocation": "전량 보류",
        },
        "strategy_id": f"{verdict}_{regime}_{label}".lower().replace(" ", "_").replace("(", "").replace(")", "")
    }


def _format_price_label(val: Any, currency: str) -> str:
    """원132000원 대신 132,000원, $185.50 등으로 자연스럽게 일상어 포맷팅"""
    try:
        f = float(val)
    except (TypeError, ValueError):
        return f"{val}{currency}" if currency == "원" else f"{currency}{val}"

    if currency == "원":
        if f.is_integer() or abs(f - round(f)) < 1e-4:
            return f"{int(round(f)):,}원"
        return f"{f:,.1f}원"
    else:
        if f.is_integer() or abs(f - round(f)) < 1e-4:
            return f"{currency}{int(round(f)):,}"
        return f"{currency}{f:,.2f}"


def format_strategy_report(data: Dict[str, Any]) -> str:
    """실전 매매 타점 텍스트 브리핑 생성"""
    if data.get("status") != "success":
        return f"❌ [{data.get('name', '')} ({data.get('ticker', '')})] 전략 산출 실패: {data.get('error')}"

    c = data["currency"]
    name = data["name"]
    ticker = data["ticker"]
    price = data["last_price"]
    stance = data["stance"]
    desc = data["stance_desc"]
    e1 = data["entry1"]
    e2 = data["entry2"]
    sl = data["stop_loss"]
    t1 = data["target1"]
    t2 = data["target2"]
    rr = data["rr_ratio"]

    # 가격 문자열 정밀 포맷
    p_str = _format_price_label(price, c)
    e1_str = _format_price_label(e1, c)
    e2_str = _format_price_label(e2, c)
    sl_str = _format_price_label(sl, c)
    t1_str = _format_price_label(t1, c)
    t2_str = _format_price_label(t2, c)

    # 기대 수익률 / 리스크 비율 계산
    sl_pct = round(((sl - price) / price) * 100, 2)
    t1_pct = round(((t1 - price) / price) * 100, 2)
    t2_pct = round(((t2 - price) / price) * 100, 2)

    div_text = ""
    if data["bull_divs"] > 0:
        div_text += f" | 🚀 상승 다이버전스 {data['bull_divs']}건"
    if data["bear_divs"] > 0:
        div_text += f" | ⚠️ 하락 다이버전스 {data['bear_divs']}건"

    # 내부 용어(엔진 종합점수 등)를 일상어로 정제
    clean_desc = desc
    if "엔진 종합점수" in clean_desc:
        clean_desc = clean_desc.replace("엔진 종합점수", "종합 기술 분석")

    rsi_val = data['rsi']
    rsi_str = f"{float(rsi_val):.1f}" if isinstance(rsi_val, (int, float)) else str(rsi_val)

    # 진입가/손절가 괴리율 안내 (장기 스윙 저점인 경우 표기)
    e1_diff_pct = round(((e1 - price) / price) * 100, 1)
    e1_note = f" (현재가 대비 {e1_diff_pct:+.1f}%, 6개월 최저 스윙 지지선 기준)" if e1_diff_pct < -15 else ""

    lines = [
        f"🎯 [{name} ({ticker})] 실전 매매 타점 브리핑",
        f"• 현재가: {p_str}",
        f"",
        f"⚡ [현재 구간 판정]",
        f"▶ {stance}",
        f"  └ {clean_desc}",
        f"",
        f"🧮 [리스크 정리]",
        f"• 리스크 비율: {data.get('risk_reward',{}).get('risk_pct', sl_pct):+.2f}% | 기대수익: {data.get('risk_reward',{}).get('reward_pct', t1_pct):+.2f}%",
        f"• 추천 비중: {data.get('position_sizing',{}).get('allocation_pct', 20)}% 자본",
        f"  └ 변동성: {data.get('position_sizing',{}).get('volatility_regime', 'N/A')}",
        f"",
        f"📋 [시나리오 A — {data.get('scenario_a',{}).get('label', 'Best')}]",
        f"• 조건: {data.get('scenario_a',{}).get('condition', '')}",
        f"• 행동: {data.get('scenario_a',{}).get('action', '')}",
        f"  └ 비중: {data.get('scenario_a',{}).get('allocation', '')}",
        f"",
        f"📋 [시나리오 B — {data.get('scenario_b',{}).get('label', 'Worst')}]",
        f"• 조건: {data.get('scenario_b',{}).get('condition', '')}",
        f"• 행동: {data.get('scenario_b',{}).get('action', '')}",
        f"  └ 비중: {data.get('scenario_b',{}).get('allocation', '')}",
        f"",
        f"📍 [실전 진입 밴드 (분할 매수)]",
        f"• 1차 매수가: {e1_str}{e1_note} (비중 40~50%)",
        f"• 2차 매수가: {e2_str} (비중 50~60%, 눌림목 지지선)",
        f"",
        f"🛑 [절대 손절선 (Stop-Loss)]",
        f"• 손절 기준: {sl_str} ({sl_pct:+.2f}%)",
        f"  └ 원칙: 수평 지지선 하향 이탈 확정 시 무조건 로스컷",
        f"",
        f"🎯 [목표가 및 손익비]",
        f"• 1차 목표가: {t1_str} ({t1_pct:+.2f}%) — 분할 익절 구간",
        f"• 2차 목표가: {t2_str} ({t2_pct:+.2f}%) — 전고점 매물대",
        f"• 기대 손익비(Risk/Reward): 1 : {rr} (위험 대비 기대수익)",
        f"",
        f"📊 [핵심 지표 요약]",
        f"• RSI: {rsi_str}{div_text}",
        f"• 200일선: {'상회 (장기 상승장)' if data['above_200'] else '하회 (장기 약세장)'}",
        f"",
        _learning_hint(ticker),
        _relationship_hint(ticker),
        _chabun_empirical_hint(),
        _kobong_empirical_hint(stance, data.get('position_sizing', {}).get('volatility_regime', '')),
        _cross_check_score(ticker, name, stance),
        f"",
        f"💡 아래 버튼을 누르면 주봉·일봉·4H 멀티 차트와 6P PDF 리포트가 즉시 전송됩니다."
    ]

    # 인라인 버튼 (차분남 관점 분석 + 원전 교재 핵심 지식) 추가
    from hermes_message_blocks import buttons, to_telegram_markup
    action_btns = buttons([
        {"label": "📊 차분남 관점 분석", "value": f"chabun:{ticker}"},
        {"label": "📘 원전 교재 핵심", "value": f"kbcore:{ticker}"},
    ])
    markup = to_telegram_markup([action_btns])
    data["_chabun_markup"] = markup

    return "\n".join(lines)


def _calc_position_sizing(risk_pct: float, rr_ratio: float, stance: str, composite_score: float) -> dict:
    """리스크 프로필에 따라 투입 비중을 계산한다."""
    base_allocation = 20  # 기본 투입 비중 (%)
    if rr_ratio >= 2.0 and composite_score >= 70 and "적극" in stance:
        allocation = 35
    elif rr_ratio >= 1.5 and composite_score >= 55:
        allocation = 25
    elif rr_ratio >= 1.0:
        allocation = 15
    else:
        allocation = 5  # RR 불리하거나 점수 낮으면 최소 투입

    vol_regime = "고변동" if risk_pct > 3 else "중변동" if risk_pct > 1.5 else "저변동"
    return {
        "allocation_pct": allocation,
        "volatility_regime": vol_regime,
        "note": f"자본의 {allocation}% 이내 투입 권장" if allocation <= 20 else f"분할 진입 권장 (1차 {allocation}%, 2차 보충)",
    }


def _build_scenario(entry1: float, target1: float, stop_loss: float, currency: str, label: str, condition: str) -> dict:
    """시나리오 A(Best) / B(Worst) 행동 플랜을 구성한다."""
    if label == "Best":
        action = f"추천가 → 목표가 도달 시 50% 분할 익절, 잔여 50%는 2차 목표가에서 전량 정리"
        allocation = "1차 50% → 2차 50%"
    else:
        action = f"손절가 도달 시 즉시 전량 로스컷. 이후 재진입은 추세 재확인 후"
        allocation = "전량 보류"
    return {
        "label": label,
        "condition": condition,
        "action": action,
        "allocation": allocation,
    }


def build_trading_strategy_briefing(query: str) -> str:
    """티커/종목명으로 데이터 조회 및 브리핑 텍스트 완성"""
    data = get_trading_strategy(query)
    report = format_strategy_report(data)
    # 인라인 버튼 마크업이 있으면 데이터에 추가하여 전달
    if data.get("_chabun_markup"):
        data["_chabun_markup"] = data.get("_chabun_markup")
    return report

def run_chabun_summary(query: str) -> Dict[str, Any]:
    """차분남 모듈을 경로 호출하여 크로스 분석을 수행한다. 본체는 모듈을 import만 한다."""
    from scripts.investment.chabun_analyzer import ChabunVerdictEngine
    from scripts.chart_delivery import get_resolved_symbol_and_name

    ticker, name = get_resolved_symbol_and_name(query)

    try:
        from analysis.technical.data_fetcher import fetch_ohlcv
        df = fetch_ohlcv(ticker, timeframe="1d", days=90)
        if df is None or df.empty:
            return {"status": "error", "error": "OHLCV 조회 실패"}
        
        # Minimal data for summary: last price, simple supports/resistances
        last_price = float(df["close"].iloc[-1])
        supports = sorted([s for s in df.get("support", []) if s < last_price], reverse=True)[:2]
        resistances = sorted([r for r in df.get("resistance", []) if r > last_price])[:2]
        
        result = ChabunVerdictEngine().get_verdict(df, {}, supports, resistances)
        result["ticker"] = ticker
        result["name"] = name
        return result
    except Exception as e:
        logger.warning("chabun 분석 실패 [%s]: %s", ticker, e)
        return {"status": "error", "error": str(e)}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Trading Strategy Engine")
    parser.add_argument("--ticker", default="NVDA", help="Ticker or name")
    args = parser.parse_args()
    print(build_trading_strategy_briefing(args.ticker))


def generate_briefing_for_ticker(ticker: str) -> dict | None:
    """티커별 구조화된 타점 브리핑 딕셔너리 반환 (API용)"""
    try:
        data = get_trading_strategy(ticker)
        if not data or data.get("status") == "error":
            return None
        
        # 핵심 타점 정보 추출
        entry_prices = data.get("entry_prices", [])
        stop_loss = data.get("stop_loss")
        targets = data.get("targets", [])
        stance = data.get("stance", "")
        composite_score = data.get("composite_score", 0)
        risk_reward = data.get("risk_reward", 0)
        
        return {
            "ticker": ticker,
            "name": data.get("name", ticker),
            "stance": stance,
            "composite_score": composite_score,
            "risk_reward": risk_reward,
            "entry_prices": entry_prices,
            "stop_loss": stop_loss,
            "targets": targets,
            "current_price": data.get("current_price"),
            "analysis_summary": {
                "chabun": data.get("chabun_summary", ""),
                "kobong": data.get("kobong_hint", ""),
                "cross_check": data.get("cross_check", ""),
                "relationship": data.get("relationship_hint", ""),
                "learning": data.get("learning_hint", "")
            },
            "full_report": format_strategy_report(data)
        }
    except Exception as e:
        logger.warning("브리핑 생성 실패 [%s]: %s", ticker, e)
        return None
